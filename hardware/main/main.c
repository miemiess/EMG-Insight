/*
 * EMGInsight hardware bring-up firmware: initializes the ADS1292, prints its registers,
 * then reports one line of statistics per second (rate, drops, bad frames,
 * per-channel min/max/mean in microvolts) on the serial port and on the on-board LCD.
 *
 * Expected with "Internal test signal": min about -1000 uV, max about +1000 uV.
 *
 * The LCD (status_display.c) is optional: if it fails to start, everything still runs and
 * logs to the serial port. If the ADS1292 is not found, the error stays on screen and the
 * firmware retries every 2 s instead of rebooting.
 */
#include <inttypes.h>
#include <float.h>
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "driver/spi_master.h"
#include "esp_log.h"
#include "sdkconfig.h"
#include "ads1292.h"
#include "status_display.h"

static const char *TAG = "main";

#define ADS_HOST SPI3_HOST
#define RETRY_MS 2000

#if CONFIG_ADS1292_INPUT_TEST
#define ADS_INPUT ADS1292_INPUT_TEST
#define ADS_INPUT_NAME "TEST"
#elif CONFIG_ADS1292_INPUT_SHORTED
#define ADS_INPUT ADS1292_INPUT_SHORTED
#define ADS_INPUT_NAME "SHORT"
#else
#define ADS_INPUT ADS1292_INPUT_NORMAL
#define ADS_INPUT_NAME "ELEC"
#endif

typedef struct {
    float min, max;
    double sum;
} channel_stats_t;

static void stats_reset(channel_stats_t *s)
{
    s->min = FLT_MAX;
    s->max = -FLT_MAX;
    s->sum = 0;
}

static void stats_add(channel_stats_t *s, float v)
{
    if (v < s->min) s->min = v;
    if (v > s->max) s->max = v;
    s->sum += v;
}

static void dump_registers(ads1292_handle_t dev)
{
    uint8_t regs[ADS1292_REG_COUNT];
    if (ads1292_read_regs(dev, 0, regs, sizeof(regs)) != ESP_OK) {
        ESP_LOGE(TAG, "register read failed");
        return;
    }
    for (int i = 0; i < ADS1292_REG_COUNT; i++) {
        ESP_LOGI(TAG, "reg 0x%02X = 0x%02X", i, regs[i]);
    }
}

/*
 * Acquisition never prints or draws: a ~150-character line at 115200 baud overflows the
 * 128-byte UART FIFO and blocks printf for several ms, which loses samples at 2000 SPS.
 * It hands one snapshot per second to report_task through this queue instead.
 */
static QueueHandle_t s_report_q;

static void report_task(void *arg)
{
    display_stats_t r;
    while (true) {
        if (xQueueReceive(s_report_q, &r, portMAX_DELAY) != pdTRUE) continue;
        display_publish(&r);
        if (r.sps == 0) {
            ESP_LOGW(TAG, "no DRDY for 100 ms, check DRDY/START (timeouts %" PRIu32 ")", r.timeouts_total);
            continue;
        }
        char loff_text[16] = "";
        if (r.lead_off_checked) {
            snprintf(loff_text, sizeof(loff_text), " | loff 0x%02X", r.lead_off_bits);
        }
        /* printf, not ESP_LOGI: the per-second line stays on the serial port and does not
         * flood the on-screen log, which is kept for warnings and errors. */
        printf("I (%" PRIu32 ") %s: %" PRIu32 " sps, dropped %" PRIu32 ", bad %" PRIu32
               " | CH1 min %.1f max %.1f mean %.1f uV | CH2 min %.1f max %.1f mean %.1f uV%s\n",
               esp_log_timestamp(), TAG, r.sps, r.dropped_total, r.bad_total,
               r.min_uv[0], r.max_uv[0], r.mean_uv[0], r.min_uv[1], r.max_uv[1], r.mean_uv[1], loff_text);
    }
}

static void acquisition_task(void *arg)
{
    ads1292_handle_t dev = arg;
    const ads1292_pga_t pga = (ads1292_pga_t)CONFIG_ADS1292_GAIN_CODE;
    const uint32_t rate = ads1292_rate_hz((ads1292_rate_t)CONFIG_ADS1292_RATE_CODE);
#if CONFIG_ADS1292_LEAD_OFF
    const bool lead_off_on = true;
#else
    const bool lead_off_on = false;
#endif
    channel_stats_t st[2];
    uint32_t n = 0, bad = 0, timeouts = 0;
    uint8_t loff = 0; /* OR of lead-off flags over the current second */
    stats_reset(&st[0]);
    stats_reset(&st[1]);

    ESP_ERROR_CHECK(ads1292_start(dev));
    while (true) {
        ads1292_sample_t s;
        esp_err_t err = ads1292_wait_sample(dev, &s, 100);
        if (err == ESP_ERR_TIMEOUT) {
            timeouts++;
            display_stats_t r = {
                .dropped_total = ads1292_dropped_samples(dev),
                .bad_total = bad,
                .timeouts_total = timeouts,
            };
            xQueueSend(s_report_q, &r, 0); /* sps = 0 means "NO DRDY" */
            continue;
        }
        if (err != ESP_OK) {
            bad++;
        } else if (lead_off_on) {
            loff |= ads1292_lead_off_bits(&s);
        }
        stats_add(&st[0], ads1292_code_to_uv(s.ch[0], pga));
        stats_add(&st[1], ads1292_code_to_uv(s.ch[1], pga));
        if (++n >= rate) {
            display_stats_t r = {
                .sps = n,
                .dropped_total = ads1292_dropped_samples(dev),
                .bad_total = bad,
                .timeouts_total = timeouts,
                .lead_off_checked = lead_off_on,
                .lead_off_bits = loff,
                .min_uv = {st[0].min, st[1].min},
                .max_uv = {st[0].max, st[1].max},
                .mean_uv = {(float)(st[0].sum / n), (float)(st[1].sum / n)},
            };
            xQueueSend(s_report_q, &r, 0); /* never wait: if the reporter lags, skip a report */
            n = 0;
            loff = 0;
            stats_reset(&st[0]);
            stats_reset(&st[1]);
        }
    }
}

void app_main(void)
{
    display_init();

    spi_bus_config_t bus = {
        .sclk_io_num = CONFIG_ADS1292_PIN_SCLK,
        .mosi_io_num = CONFIG_ADS1292_PIN_MOSI,
        .miso_io_num = CONFIG_ADS1292_PIN_MISO,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = 32,
    };
    ESP_ERROR_CHECK(spi_bus_initialize(ADS_HOST, &bus, SPI_DMA_DISABLED));

    ads1292_config_t cfg = {
        .host = ADS_HOST,
        .clock_hz = CONFIG_ADS1292_SPI_CLOCK_KHZ * 1000,
        .data_clock_hz = CONFIG_ADS1292_SPI_DATA_CLOCK_KHZ * 1000,
        .cs = (gpio_num_t)CONFIG_ADS1292_PIN_CS,
        .drdy = (gpio_num_t)CONFIG_ADS1292_PIN_DRDY,
        .start = (gpio_num_t)CONFIG_ADS1292_PIN_START,
        .pwdn = (gpio_num_t)CONFIG_ADS1292_PIN_PWDN,
        .clksel = (gpio_num_t)CONFIG_ADS1292_PIN_CLKSEL,
    };
    ads1292_settings_t settings = {
        .rate = (ads1292_rate_t)CONFIG_ADS1292_RATE_CODE,
        .pga = (ads1292_pga_t)CONFIG_ADS1292_GAIN_CODE,
        .input = ADS_INPUT,
#if CONFIG_ADS1292_RLD_ENABLE
        .rld_enable = true,
#else
        .rld_enable = false,
#endif
#if CONFIG_ADS1292_LEAD_OFF
        .lead_off = true,
#else
        .lead_off = false,
#endif
    };
    display_set_device(0, ads1292_rate_hz(settings.rate), ads1292_pga_gain(settings.pga),
                       ADS_INPUT_NAME, settings.rld_enable);

    /* Keep retrying instead of rebooting, so a wiring problem stays visible on the screen. */
    ads1292_handle_t dev = NULL;
    uint8_t id = 0;
    while (true) {
        esp_err_t err = ads1292_init(&cfg, &dev);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "ADS1292 init failed (%s), retry in 2 s", esp_err_to_name(err));
            display_fault("ADS1292 not found: wiring?");
            vTaskDelay(pdMS_TO_TICKS(RETRY_MS));
            continue;
        }
        ads1292_read_id(dev, &id);
        err = ads1292_configure(dev, &settings);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "ADS1292 configure failed (%s), retry in 2 s", esp_err_to_name(err));
            display_fault("ADS1292 config readback bad");
            ads1292_deinit(dev);
            dev = NULL;
            vTaskDelay(pdMS_TO_TICKS(RETRY_MS));
            continue;
        }
        break;
    }
    display_fault(NULL);
    display_set_device(id, ads1292_rate_hz(settings.rate), ads1292_pga_gain(settings.pga),
                       ADS_INPUT_NAME, settings.rld_enable);

    dump_registers(dev);
    ESP_LOGI(TAG, "rate %" PRIu32 " SPS, PGA %d, input %s, RLD %s, lead-off %s, SPI %d/%d kHz",
             ads1292_rate_hz(settings.rate), ads1292_pga_gain(settings.pga), ADS_INPUT_NAME,
             settings.rld_enable ? "on" : "off", settings.lead_off ? "on" : "off",
             CONFIG_ADS1292_SPI_CLOCK_KHZ, CONFIG_ADS1292_SPI_DATA_CLOCK_KHZ);

    s_report_q = xQueueCreate(4, sizeof(display_stats_t));
    ESP_ERROR_CHECK(s_report_q ? ESP_OK : ESP_ERR_NO_MEM);
    xTaskCreatePinnedToCore(report_task, "report", 4096, NULL, 4, NULL, 0);
    xTaskCreatePinnedToCore(acquisition_task, "ads1292", 4096, dev, configMAX_PRIORITIES - 2, NULL, 1);
}
