/*
 * EMGInsight hardware firmware: ADS1292 acquisition, on-board LCD status and the host link.
 *
 *   acquisition_task (core 1, high priority)  owns the ADS1292: reads every sample, executes
 *                                             host commands between samples, packs stream frames
 *   report_task (core 0)                      per-second statistics -> serial log and LCD
 *   emg_link tasks (core 0)                   host protocol, see hardware/docs/通信协议.md
 *
 * Start-up settings come from menuconfig (ADS1292 Configuration); the host can change rate,
 * range and input at run time (address 0x12) and start a stream (address 0x11).
 *
 * The LCD is optional. If the ADS1292 is not found, the error stays on screen and the firmware
 * retries every 2 s instead of rebooting.
 */
#include <inttypes.h>
#include <float.h>
#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "driver/spi_master.h"
#include "esp_app_desc.h"
#include "esp_check.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "sdkconfig.h"
#include "ads1292.h"
#include "emg_link.h"
#include "status_display.h"
#include "wave_view.h"

static const char *TAG = "main";

#define ADS_HOST        SPI3_HOST
#define RETRY_MS        2000
#define VREF_UV         2420000u
#define FLOAT_PER_FRAME 30 /* vendor stream: 30 samples x 2 ch x float = 240 bytes */
#define RAW_MAX_PER_FRAME 40
#define RAW_HEADER      6  /* seq u32, n u8, flags u8 */
#define RAW_FLAG_BAD    0x20

#if CONFIG_ADS1292_INPUT_TEST
#define ADS_INPUT ADS1292_INPUT_TEST
#elif CONFIG_ADS1292_INPUT_SHORTED
#define ADS_INPUT ADS1292_INPUT_SHORTED
#else
#define ADS_INPUT ADS1292_INPUT_NORMAL
#endif

/* Vendor protocol index tables (address 0x12) */
static const ads1292_pga_t RANGE_TO_PGA[] = {
    ADS1292_PGA_1, ADS1292_PGA_2, ADS1292_PGA_3, ADS1292_PGA_4, ADS1292_PGA_6, ADS1292_PGA_8, ADS1292_PGA_12,
};
static const ads1292_input_t INPUT_FROM_INDEX[] = {
    ADS1292_INPUT_NORMAL, ADS1292_INPUT_SHORTED, ADS1292_INPUT_TEST,
};

static ads1292_handle_t s_dev;
static ads1292_settings_t s_settings;
static uint8_t s_chip_id;
static QueueHandle_t s_report_q;
static QueueHandle_t s_cmd_q;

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

/* ---------------- settings ---------------- */

static const char *input_name(ads1292_input_t in)
{
    return in == ADS1292_INPUT_TEST ? "TEST" : in == ADS1292_INPUT_SHORTED ? "SHORT" : "ELEC";
}

static uint8_t range_index(ads1292_pga_t pga)
{
    for (uint8_t i = 0; i < sizeof(RANGE_TO_PGA) / sizeof(RANGE_TO_PGA[0]); i++) {
        if (RANGE_TO_PGA[i] == pga) return i;
    }
    return 4; /* PGA 6 */
}

static uint8_t input_index(ads1292_input_t in)
{
    for (uint8_t i = 0; i < sizeof(INPUT_FROM_INDEX) / sizeof(INPUT_FROM_INDEX[0]); i++) {
        if (INPUT_FROM_INDEX[i] == in) return i;
    }
    return 2;
}

/* Lead-off detection only makes sense with electrodes. */
static void settings_fix_lead_off(ads1292_settings_t *s)
{
#if CONFIG_ADS1292_LEAD_OFF
    s->lead_off = s->input == ADS1292_INPUT_NORMAL;
#else
    s->lead_off = false;
#endif
}

static uint32_t samples_per_raw_frame(uint32_t rate)
{
    uint32_t n = rate / 100; /* about 10 ms per frame */
    return n < 1 ? 1 : n > RAW_MAX_PER_FRAME ? RAW_MAX_PER_FRAME : n;
}

static void show_device(void)
{
    display_set_device(s_chip_id, ads1292_rate_hz(s_settings.rate), ads1292_pga_gain(s_settings.pga),
                       input_name(s_settings.input), s_settings.rld_enable);
}

static void log_settings(void)
{
    ESP_LOGI(TAG, "rate %" PRIu32 " SPS, PGA %d, input %s, RLD %s, lead-off %s",
             ads1292_rate_hz(s_settings.rate), ads1292_pga_gain(s_settings.pga), input_name(s_settings.input),
             s_settings.rld_enable ? "on" : "off", s_settings.lead_off ? "on" : "off");
}

/* Stop, reconfigure and restart. On failure the previous settings are restored. */
static esp_err_t apply_settings(const ads1292_settings_t *next)
{
    ads1292_settings_t old = s_settings;
    ESP_RETURN_ON_ERROR(ads1292_stop(s_dev), TAG, "stop");
    esp_err_t err = ads1292_configure(s_dev, next);
    if (err == ESP_OK) {
        s_settings = *next;
    } else {
        ESP_LOGE(TAG, "configure failed (%s), restoring previous settings", esp_err_to_name(err));
        ads1292_configure(s_dev, &old);
    }
    ESP_ERROR_CHECK(ads1292_start(s_dev));
    show_device();
    log_settings();
    return err;
}

/* ---------------- link replies ---------------- */

static void send_params(void)
{
    const uint8_t p[3] = {(uint8_t)s_settings.rate, range_index(s_settings.pga), input_index(s_settings.input)};
    emg_link_send(EMG_LINK_ADDR_SAMPLE_PAR, p, sizeof(p));
}

static void send_device_info(void)
{
    const uint32_t rate = ads1292_rate_hz(s_settings.rate);
    const uint8_t info[14] = {
        1,                                   /* info format version */
        s_chip_id,
        (uint8_t)(rate & 0xFF), (uint8_t)(rate >> 8),
        (uint8_t)ads1292_pga_gain(s_settings.pga),
        range_index(s_settings.pga),
        input_index(s_settings.input),
        s_settings.lead_off,
        s_settings.rld_enable,
        (uint8_t)(VREF_UV & 0xFF), (uint8_t)(VREF_UV >> 8), (uint8_t)(VREF_UV >> 16), (uint8_t)(VREF_UV >> 24),
        (uint8_t)samples_per_raw_frame(rate),
    };
    emg_link_send(EMG_LINK_ADDR_DEVICE_INFO, info, sizeof(info));
}

static void put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

/* ---------------- report task ---------------- */

/*
 * Acquisition never prints or draws: a ~150-character line at 115200 baud overflows the
 * 128-byte UART FIFO and blocks printf for several ms, which loses samples at 2000 SPS.
 * It hands one snapshot per second to this task through s_report_q instead.
 */
/* Per-core load from the idle tasks' run time (CONFIG_FREERTOS_GENERATE_RUN_TIME_STATS). */
static void cpu_load_update(uint8_t load[2])
{
    static uint32_t last_idle[2], last_time;
    const uint32_t now = (uint32_t)esp_timer_get_time();
    const uint32_t elapsed = now - last_time;
    for (int c = 0; c < 2; c++) {
        const uint32_t idle = (uint32_t)ulTaskGetIdleRunTimeCounterForCore(c);
        const uint32_t d = idle - last_idle[c];
        last_idle[c] = idle;
        load[c] = (last_time && elapsed) ? (uint8_t)(d >= elapsed ? 0 : 100 - (uint64_t)d * 100 / elapsed) : 0;
    }
    last_time = now;
}

/* Every 10 s: CPU share of each task since the previous call (busy tasks only). */
static void task_top_print(void)
{
    enum { MAX_TASKS = 32 };
    static TaskHandle_t handles[MAX_TASKS];
    static uint32_t last_rt[MAX_TASKS];
    static uint32_t last_total;
    static TaskStatus_t st[MAX_TASKS];
    uint32_t total = 0;
    const UBaseType_t n = uxTaskGetSystemState(st, MAX_TASKS, &total);
    const uint32_t span = total - last_total;
    last_total = total;
    if (!span) return;
    char line[256];
    int len = snprintf(line, sizeof(line), "I (%" PRIu32 ") %s: tasks", esp_log_timestamp(), TAG);
    for (UBaseType_t i = 0; i < n; i++) {
        uint32_t prev = 0;
        int slot = -1;
        for (int k = 0; k < MAX_TASKS; k++) {
            if (handles[k] == st[i].xHandle) { slot = k; break; }
            if (slot < 0 && handles[k] == NULL) slot = k;
        }
        if (slot < 0) continue;
        if (handles[slot] == st[i].xHandle) prev = last_rt[slot];
        handles[slot] = st[i].xHandle;
        const uint32_t d = (uint32_t)st[i].ulRunTimeCounter - prev;
        last_rt[slot] = (uint32_t)st[i].ulRunTimeCounter;
        const uint32_t pct10 = (uint32_t)((uint64_t)d * 1000 / span); /* per mille of one core */
        if (pct10 >= 5 && strncmp(st[i].pcTaskName, "IDLE", 4) && len < (int)sizeof(line) - 24) {
            const BaseType_t core = xTaskGetCoreID(st[i].xHandle);
            len += snprintf(line + len, sizeof(line) - len, " %s@%c %" PRIu32 ".%" PRIu32 "%%", st[i].pcTaskName,
                            core == tskNO_AFFINITY ? '*' : (char)('0' + core), pct10 / 10, pct10 % 10);
        }
    }
    puts(line);
}

static void report_task(void *arg)
{
    uint32_t reports = 0;
    display_stats_t r;
    while (true) {
        if (xQueueReceive(s_report_q, &r, portMAX_DELAY) != pdTRUE) continue;
        if (r.sps) cpu_load_update(r.cpu_load);
        display_publish(&r);
        if (r.sps == 0) {
            ESP_LOGW(TAG, "no DRDY for 100 ms, check DRDY/START (timeouts %" PRIu32 ")", r.timeouts_total);
            continue;
        }
        if (emg_link_uses_console()) continue; /* UART0 carries the binary stream */
        char loff_text[16] = "";
        if (r.lead_off_checked) {
            snprintf(loff_text, sizeof(loff_text), " | loff 0x%02X", r.lead_off_bits);
        }
        /* printf, not ESP_LOGI: the per-second line stays on the serial port and does not
         * flood the on-screen log, which is kept for warnings and errors. */
        printf("I (%" PRIu32 ") %s: %" PRIu32 " sps, dropped %" PRIu32 ", bad %" PRIu32
               " | CH1 min %.1f max %.1f mean %.1f uV | CH2 min %.1f max %.1f mean %.1f uV%s"
               " | lat %" PRIu32 "/%" PRIu32 " us | cpu %u/%u %%\n",
               esp_log_timestamp(), TAG, r.sps, r.dropped_total, r.bad_total,
               r.min_uv[0], r.max_uv[0], r.mean_uv[0], r.min_uv[1], r.max_uv[1], r.mean_uv[1], loff_text,
               r.lat_mean_us, r.lat_max_us, r.cpu_load[0], r.cpu_load[1]);
        if (++reports % 10 == 0) task_top_print();
    }
}

/* ---------------- acquisition task ---------------- */

typedef struct {
    uint8_t mode;          /* EMG_LINK_STREAM_* */
    /* raw stream */
    uint8_t raw[RAW_HEADER + RAW_MAX_PER_FRAME * 6 + 2];
    uint32_t raw_seq;
    uint32_t raw_n;
    uint32_t raw_max;
    /* vendor float stream */
    float flt[FLOAT_PER_FRAME * 2];
    uint32_t flt_n;
} stream_t;

static void raw_flush(stream_t *st)
{
    if (st->raw_n == 0) return;
    put_u32(st->raw, st->raw_seq);
    st->raw[4] = (uint8_t)st->raw_n;
    const size_t body = RAW_HEADER + st->raw_n * 6;
    const uint16_t crc = emg_link_crc16(st->raw, body);
    st->raw[body] = (uint8_t)crc;
    st->raw[body + 1] = (uint8_t)(crc >> 8);
    emg_link_send(EMG_LINK_ADDR_RAW_SAMPLES, st->raw, body + 2);
    st->raw_n = 0;
}

static void raw_add(stream_t *st, uint32_t index, const ads1292_sample_t *s, uint8_t flags)
{
    /* A frame holds consecutive samples only: a gap (missed DRDY) starts a new frame. */
    if (st->raw_n && index != st->raw_seq + st->raw_n) raw_flush(st);
    if (st->raw_n == 0) {
        st->raw_seq = index;
        st->raw[5] = 0;
    }
    uint8_t *p = st->raw + RAW_HEADER + st->raw_n * 6;
    for (int c = 0; c < 2; c++) { /* 24-bit two's complement, big-endian as read from the chip */
        p[3 * c] = (uint8_t)(s->ch[c] >> 16);
        p[3 * c + 1] = (uint8_t)(s->ch[c] >> 8);
        p[3 * c + 2] = (uint8_t)s->ch[c];
    }
    st->raw[5] |= flags;
    if (++st->raw_n >= st->raw_max) raw_flush(st);
}

static void float_add(stream_t *st, float ch1, float ch2)
{
    st->flt[2 * st->flt_n] = ch1;
    st->flt[2 * st->flt_n + 1] = ch2;
    if (++st->flt_n >= FLOAT_PER_FRAME) {
        emg_link_send(EMG_LINK_ADDR_SAMPLE_CONTROL, st->flt, sizeof(st->flt)); /* little-endian floats */
        st->flt_n = 0;
    }
}

static void stream_set(stream_t *st, uint8_t mode)
{
    raw_flush(st);
    st->flt_n = 0;
    st->mode = mode;
    st->raw_max = samples_per_raw_frame(ads1292_rate_hz(s_settings.rate));
    if (mode != EMG_LINK_STREAM_OFF) send_device_info();
    display_set_link(mode == EMG_LINK_STREAM_RAW ? "RAW" : mode == EMG_LINK_STREAM_FLOAT ? "FLT" : "IDLE");
    ESP_LOGI(TAG, "stream %s", mode == EMG_LINK_STREAM_RAW ? "raw" : mode == EMG_LINK_STREAM_FLOAT ? "float" : "off");
}

/* Returns true when the ADC was restarted (statistics must be reset). */
static bool handle_command(const emg_link_cmd_t *c, stream_t *st)
{
    const bool write = c->cmd == EMG_LINK_CMD_WRITE;
    switch (c->addr) {
    case EMG_LINK_ADDR_HW_VERSION: {
        const char *hw = s_chip_id == ADS1292_ID_ADS1292R ? "DNESP32S3+ADS1292R" : "DNESP32S3+ADS1292";
        emg_link_send(c->addr, hw, strlen(hw));
        return false;
    }
    case EMG_LINK_ADDR_SW_VERSION: {
        const char *sw = esp_app_get_description()->version;
        emg_link_send(c->addr, sw, strnlen(sw, 32));
        return false;
    }
    case EMG_LINK_ADDR_SAMPLE_CONTROL:
        if (write && c->len >= 1) {
            stream_set(st, c->data[0] > EMG_LINK_STREAM_RAW ? EMG_LINK_STREAM_RAW : c->data[0]);
        }
        return false;
    case EMG_LINK_ADDR_SAMPLE_PAR:
        if (write && c->len >= 3 && c->data[0] <= 5 && c->data[1] <= 6 && c->data[2] <= 2) {
            ads1292_settings_t next = s_settings;
            next.rate = (ads1292_rate_t)c->data[0];
            next.pga = RANGE_TO_PGA[c->data[1]];
            next.input = INPUT_FROM_INDEX[c->data[2]];
            settings_fix_lead_off(&next);
            raw_flush(st);
            st->flt_n = 0;
            apply_settings(&next);
            st->raw_max = samples_per_raw_frame(ads1292_rate_hz(s_settings.rate));
            send_params();
            if (st->mode != EMG_LINK_STREAM_OFF) send_device_info();
            return true;
        }
        send_params(); /* read, or invalid write: report the current values */
        return false;
    case EMG_LINK_ADDR_DEVICE_INFO:
        send_device_info();
        return false;
    default:
        ESP_LOGW(TAG, "unknown address 0x%02X", c->addr);
        return false;
    }
}

static void ads_bringup(void);

static void acquisition_task(void *arg)
{
    ads_bringup(); /* on this core: DRDY ISR lands on core 1 too */
    static stream_t st; /* large buffers: keep off the task stack */
    channel_stats_t cs[2];
    uint32_t n = 0, bad = 0, timeouts = 0;
    uint32_t lat_max = 0;
    uint64_t lat_sum = 0;
    uint32_t dropped_prev = 0, dropped_total = 0;
    uint32_t next_index = 0; /* sample index: counts every DRDY, read or missed */
    uint8_t loff = 0;        /* OR of lead-off flags over the current second */
#if CONFIG_SCREEN_LOWER_WAVEFORM
    static wave_decimator_t wave;
    wave_decimator_reset(&wave, ads1292_rate_hz(s_settings.rate));
#endif
    stats_reset(&cs[0]);
    stats_reset(&cs[1]);
    stream_set(&st, EMG_LINK_STREAM_OFF);

    ESP_ERROR_CHECK(ads1292_start(s_dev));
    while (true) {
        emg_link_cmd_t cmd;
        while (xQueueReceive(s_cmd_q, &cmd, 0) == pdTRUE) {
            if (handle_command(&cmd, &st)) {
                /* ADC restarted: its drop counter starts again from zero */
                n = 0;
                loff = 0;
                dropped_prev = 0;
                stats_reset(&cs[0]);
                stats_reset(&cs[1]);
#if CONFIG_SCREEN_LOWER_WAVEFORM
                wave_decimator_reset(&wave, ads1292_rate_hz(s_settings.rate));
#endif
            }
        }

        ads1292_sample_t s;
        esp_err_t err = ads1292_wait_sample(s_dev, &s, 100);
        if (err == ESP_ERR_TIMEOUT) {
            timeouts++;
            display_stats_t r = {.dropped_total = dropped_total, .bad_total = bad, .timeouts_total = timeouts};
            xQueueSend(s_report_q, &r, 0); /* sps = 0 means "NO DRDY" */
            continue;
        }

        const uint32_t dropped_now = ads1292_dropped_samples(s_dev);
        const uint32_t gap = dropped_now - dropped_prev;
        dropped_prev = dropped_now;
        dropped_total += gap;
        const uint32_t index = next_index + gap;
        next_index = index + 1;

        uint8_t flags = 0;
        if (err != ESP_OK) {
            bad++;
            flags |= RAW_FLAG_BAD;
        } else if (s_settings.lead_off) {
            flags |= ads1292_lead_off_bits(&s);
            loff |= flags;
        }

        if (s.latency_us > lat_max) lat_max = s.latency_us;
        lat_sum += s.latency_us;

        const float uv1 = ads1292_code_to_uv(s.ch[0], s_settings.pga);
        const float uv2 = ads1292_code_to_uv(s.ch[1], s_settings.pga);
        stats_add(&cs[0], uv1);
        stats_add(&cs[1], uv2);
#if CONFIG_SCREEN_LOWER_WAVEFORM
        wave_decimator_add(&wave, uv1, uv2); /* a few float ops; a queue post every 20 ms */
#endif
        if (st.mode == EMG_LINK_STREAM_RAW) {
            raw_add(&st, index, &s, flags);
        } else if (st.mode == EMG_LINK_STREAM_FLOAT) {
            float_add(&st, uv1, uv2);
        }

        if (++n >= ads1292_rate_hz(s_settings.rate)) {
            display_stats_t r = {
                .sps = n,
                .dropped_total = dropped_total,
                .bad_total = bad,
                .timeouts_total = timeouts,
                .lead_off_checked = s_settings.lead_off,
                .lead_off_bits = loff,
                .min_uv = {cs[0].min, cs[1].min},
                .max_uv = {cs[0].max, cs[1].max},
                .mean_uv = {(float)(cs[0].sum / n), (float)(cs[1].sum / n)},
                .lat_max_us = lat_max,
                .lat_mean_us = (uint32_t)(lat_sum / n),
            };
            xQueueSend(s_report_q, &r, 0); /* never wait: if the reporter lags, skip a report */
            lat_max = 0;
            lat_sum = 0;
            if (st.mode == EMG_LINK_STREAM_RAW) {
                uint8_t ls[20];
                put_u32(ls, dropped_total);
                put_u32(ls + 4, bad);
                put_u32(ls + 8, emg_link_tx_overflows());
                put_u32(ls + 12, emg_link_rx_errors());
                put_u32(ls + 16, esp_log_timestamp());
                emg_link_send(EMG_LINK_ADDR_LINK_STATS, ls, sizeof(ls));
            }
            n = 0;
            loff = 0;
            stats_reset(&cs[0]);
            stats_reset(&cs[1]);
        }
    }
}

/* ---------------- start-up ---------------- */

static void dump_registers(void)
{
    uint8_t regs[ADS1292_REG_COUNT];
    if (ads1292_read_regs(s_dev, 0, regs, sizeof(regs)) != ESP_OK) {
        ESP_LOGE(TAG, "register read failed");
        return;
    }
    for (int i = 0; i < ADS1292_REG_COUNT; i++) {
        ESP_LOGI(TAG, "reg 0x%02X = 0x%02X", i, regs[i]);
    }
}

/* Bring up SPI3 and the ADS1292 from the calling task (core 1); retries until the chip answers. */
static void ads_bringup(void)
{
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
    s_settings = (ads1292_settings_t){
        .rate = (ads1292_rate_t)CONFIG_ADS1292_RATE_CODE,
        .pga = (ads1292_pga_t)CONFIG_ADS1292_GAIN_CODE,
        .input = ADS_INPUT,
#if CONFIG_ADS1292_RLD_ENABLE
        .rld_enable = true,
#endif
    };
    settings_fix_lead_off(&s_settings);
    show_device();

    /* Keep retrying instead of rebooting, so a wiring problem stays visible on the screen. */
    while (true) {
        esp_err_t err = ads1292_init(&cfg, &s_dev);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "ADS1292 init failed (%s), retry in 2 s", esp_err_to_name(err));
            display_fault("ADS1292 not found: wiring?");
            vTaskDelay(pdMS_TO_TICKS(RETRY_MS));
            continue;
        }
        ads1292_read_id(s_dev, &s_chip_id);
        err = ads1292_configure(s_dev, &s_settings);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "ADS1292 configure failed (%s), retry in 2 s", esp_err_to_name(err));
            display_fault("ADS1292 config readback bad");
            ads1292_deinit(s_dev);
            s_dev = NULL;
            vTaskDelay(pdMS_TO_TICKS(RETRY_MS));
            continue;
        }
        break;
    }
    display_fault(NULL);
    show_device();
    dump_registers();
    log_settings();
    ESP_LOGI(TAG, "SPI %d/%d kHz, DRDY ISR and acquisition on core %d",
             CONFIG_ADS1292_SPI_CLOCK_KHZ, CONFIG_ADS1292_SPI_DATA_CLOCK_KHZ, xPortGetCoreID());
}

/*
 * Core partitioning
 *   core 1 (real-time): DRDY ISR + acquisition_task, nothing else. The SPI3 bus and the GPIO
 *                       ISR service are initialised from this task, so their interrupts are
 *                       allocated on core 1 and a DRDY never waits for core-0 work.
 *   core 0 (services):  USB/UART link (6, 5), report (4), screen (3), screen log (2),
 *                       esp_timer, main task, Wi-Fi/USB interrupts.
 */
void app_main(void)
{
    /* Link first: in UART0 mode it silences the console before the LCD log hook is installed. */
    s_cmd_q = xQueueCreate(8, sizeof(emg_link_cmd_t));
    s_report_q = xQueueCreate(4, sizeof(display_stats_t));
    ESP_ERROR_CHECK(s_cmd_q && s_report_q ? ESP_OK : ESP_ERR_NO_MEM);
    esp_err_t link_err = emg_link_init(s_cmd_q);
    display_init();
    if (link_err != ESP_OK) {
        ESP_LOGE(TAG, "host link failed (%s), running without it", esp_err_to_name(link_err));
    }
    display_set_link("IDLE");

    xTaskCreatePinnedToCore(report_task, "report", 4096, NULL, 4, NULL, 0);
    xTaskCreatePinnedToCore(acquisition_task, "ads1292", 4096, NULL, configMAX_PRIORITIES - 2, NULL, 1);
}
