#include "status_display.h"

#include <inttypes.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "lcd.h"
#include "sdkconfig.h"
#include "wave_view.h"

static const char *TAG = "display";

#define REFRESH_MS   250
#define FONT         16
#define CHAR_W       (FONT / 2)
#define LOG_TOP      130          /* 8 rows of 12 px log text fit exactly below this */
#define Y_CONFIG     22
#define Y_STATUS     40
#define Y_RATE       58
#define Y_COLHEAD    80
#define Y_CH1        94
#define Y_CH2        112
#define VREF_UV      2420000.0f
#define SAT_FRACTION 0.95f

static bool s_ready;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

/* Shared state, written by producers under s_mux and copied by the drawing task. */
static display_stats_t s_stats;
static uint32_t s_stats_seq;
static uint8_t s_chip_id;
static uint32_t s_rate;
static int s_gain;
static char s_input[8];
static bool s_rld;
static uint32_t s_dev_seq;
static char s_fault[40];
static uint32_t s_fault_seq;
static char s_link[6];
static uint32_t s_link_seq;

static void draw_header(uint8_t chip_id)
{
    lcd_fill(0, 0, LCD_WIDTH - 1, 19, LCD_BLUE);
    lcd_set_back_color(LCD_BLUE);
    lcd_show_string(4, 2, "EMGInsight sEMG", FONT, LCD_WHITE);
    if (chip_id) {
        lcd_printf(LCD_WIDTH - 4 - 13 * CHAR_W, 2, FONT, LCD_WHITE, "%s 0x%02X",
                   chip_id == 0x73 ? "ADS1292R" : "ADS1292 ", chip_id);
    }
    lcd_set_back_color(LCD_BLACK);
}

static void draw_config(uint32_t rate, int gain, const char *input, bool rld)
{
    lcd_printf(4, Y_CONFIG, FONT, LCD_CYAN, "%4" PRIu32 " SPS  PGA %-2d  %-5s  RLD %-3s",
               rate, gain, input, rld ? "on" : "off");
}

static void draw_column_heads(void)
{
    static const char *heads[] = {"min", "max", "mean", "p-p"};
    lcd_show_string(4, Y_COLHEAD, "uV", 12, LCD_GRAY);
    for (int k = 0; k < 4; k++) {
        /* right-align 12 px labels with the 16 px value columns "CHn" + 4 x "%9.0f" */
        const int right = CHAR_W * (3 + 9 * (k + 1));
        lcd_show_string(right - 6 * (int)strlen(heads[k]), Y_COLHEAD, heads[k], 12, LCD_GRAY);
    }
}

static void draw_channels(const display_stats_t *st)
{
    for (int c = 0; c < 2; c++) {
        const bool empty = st->sps == 0;
        lcd_printf(0, c == 0 ? Y_CH1 : Y_CH2, FONT, empty ? LCD_GRAY : LCD_WHITE,
                   "CH%d%9.0f%9.0f%9.0f%9.0f", c + 1,
                   empty ? 0.0f : st->min_uv[c], empty ? 0.0f : st->max_uv[c],
                   empty ? 0.0f : st->mean_uv[c], empty ? 0.0f : st->max_uv[c] - st->min_uv[c]);
    }
}

static void draw_status(const char *word, uint16_t color)
{
    /* 27 characters end before the uptime field on the right */
    lcd_printf(4, Y_STATUS, FONT, color, "%-27.27s", word);
}

static void display_task(void *arg)
{
    uint32_t shown_stats = 0, shown_dev = 0, shown_fault = 0, shown_link = 0;
    display_stats_t prev = {0};
    bool have_prev = false;
    char loff_word[32];

    for (;;) {
        display_stats_t st;
        uint32_t stats_seq, dev_seq, fault_seq, rate;
        uint8_t chip_id;
        int gain;
        bool rld;
        char input[sizeof(s_input)], fault[sizeof(s_fault)], link[sizeof(s_link)];
        uint32_t link_seq;

        portENTER_CRITICAL(&s_mux);
        st = s_stats;
        stats_seq = s_stats_seq;
        dev_seq = s_dev_seq;
        fault_seq = s_fault_seq;
        chip_id = s_chip_id;
        rate = s_rate;
        gain = s_gain;
        rld = s_rld;
        memcpy(input, s_input, sizeof(input));
        memcpy(fault, s_fault, sizeof(fault));
        memcpy(link, s_link, sizeof(link));
        link_seq = s_link_seq;
        portEXIT_CRITICAL(&s_mux);

        if (dev_seq != shown_dev) {
            draw_header(chip_id);
            draw_config(rate, gain, input, rld);
            shown_dev = dev_seq;
            shown_link = 0; /* redraw the link field after the settings line */
        }
        if (link_seq != shown_link) {
            lcd_printf(LCD_WIDTH - 4 - 4 * CHAR_W, Y_CONFIG, FONT,
                       strcmp(link, "IDLE") ? LCD_GREEN : LCD_GRAY, "%-4.4s", link);
            shown_link = link_seq;
        }

        if (fault[0]) {
            if (fault_seq != shown_fault) {
                draw_status(fault, LCD_RED);
                shown_fault = fault_seq;
            }
        } else if (stats_seq != shown_stats || fault_seq != shown_fault) {
            const char *word = "OK";
            uint16_t color = LCD_GREEN;
            const float full_scale = gain > 0 ? VREF_UV / (float)gain : VREF_UV;
            const bool saturated = st.sps > 0 &&
                (st.max_uv[0] > SAT_FRACTION * full_scale || st.min_uv[0] < -SAT_FRACTION * full_scale ||
                 st.max_uv[1] > SAT_FRACTION * full_scale || st.min_uv[1] < -SAT_FRACTION * full_scale);
            if (st.sps == 0) {
                word = "NO DRDY";
                color = LCD_RED;
            } else if (have_prev && (st.dropped_total != prev.dropped_total || st.bad_total != prev.bad_total)) {
                word = "DROP / BAD FRAME";
                color = LCD_YELLOW;
            } else if (st.lead_off_checked && st.lead_off_bits) {
                /* e.g. "LEAD OFF 1P 1N RLD": which electrode to press or re-gel */
                static const char *names[] = {" 1P", " 1N", " 2P", " 2N", " RLD"};
                strlcpy(loff_word, "LEAD OFF", sizeof(loff_word));
                for (int b = 0; b < 5; b++) {
                    if (st.lead_off_bits & (1u << b)) strlcat(loff_word, names[b], sizeof(loff_word));
                }
                word = loff_word;
                color = LCD_ORANGE;
            } else if (saturated) {
                word = "SATURATED";
                color = LCD_ORANGE;
            }
            draw_status(word, color);
            lcd_printf(4, Y_RATE, FONT, LCD_WHITE,
                       "%4" PRIu32 " sps drop %-6" PRIu32 "bad %-5" PRIu32 "tmo %-3" PRIu32,
                       st.sps, st.dropped_total, st.bad_total, st.timeouts_total);
            draw_channels(&st);
            prev = st;
            have_prev = true;
            shown_stats = stats_seq;
            shown_fault = fault_seq;
        }

        /* uptime, right of the status word */
        lcd_printf(LCD_WIDTH - 4 - 11 * CHAR_W, Y_STATUS, FONT, LCD_GRAY, "up %6" PRIu32 "s",
                   (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS / 1000));
        vTaskDelay(pdMS_TO_TICKS(REFRESH_MS));
    }
}

bool display_init(void)
{
    esp_err_t err = lcd_init();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "LCD not available (%s), serial log only", esp_err_to_name(err));
        return false;
    }
    lcd_draw_hline(0, LOG_TOP - 2, LCD_WIDTH, LCD_GRAY);
    draw_header(0);
    draw_column_heads();
    draw_status("starting...", LCD_GRAY);
#if CONFIG_SCREEN_LOWER_WAVEFORM
    if (!wave_view_start(LOG_TOP, LCD_HEIGHT - LOG_TOP)) {
        ESP_LOGW(TAG, "waveform view disabled");
    }
#else
    err = lcd_log_start(LOG_TOP);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "screen log disabled (%s)", esp_err_to_name(err));
    }
#endif
    /* core 0, below the acquisition task (core 1) */
    if (xTaskCreatePinnedToCore(display_task, "display", 4096, NULL, 3, NULL, 0) != pdPASS) {
        ESP_LOGW(TAG, "no memory for display task");
        return false;
    }
    s_ready = true;
    return true;
}

void display_set_device(uint8_t chip_id, uint32_t rate_sps, int pga_gain,
                        const char *input_name, bool rld_on)
{
    if (!s_ready) return;
    portENTER_CRITICAL(&s_mux);
    s_chip_id = chip_id;
    s_rate = rate_sps;
    s_gain = pga_gain;
    strlcpy(s_input, input_name ? input_name : "", sizeof(s_input));
    s_rld = rld_on;
    s_dev_seq++;
    portEXIT_CRITICAL(&s_mux);
}

void display_set_link(const char *state)
{
    if (!s_ready) return;
    portENTER_CRITICAL(&s_mux);
    strlcpy(s_link, state ? state : "", sizeof(s_link));
    s_link_seq++;
    portEXIT_CRITICAL(&s_mux);
}

void display_publish(const display_stats_t *stats)
{
    if (!s_ready || !stats) return;
    portENTER_CRITICAL(&s_mux);
    s_stats = *stats;
    s_stats_seq++;
    portEXIT_CRITICAL(&s_mux);
}

void display_fault(const char *message)
{
    if (!s_ready) return;
    portENTER_CRITICAL(&s_mux);
    strlcpy(s_fault, message ? message : "", sizeof(s_fault));
    s_fault_seq++;
    portEXIT_CRITICAL(&s_mux);
}
