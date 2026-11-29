/*
 * Sweep-mode oscilloscope on the lower part of the LCD, drawn directly with the LCD
 * component (no LVGL).
 *
 * Why not LVGL: measured on this board (2026-11-29, 160 MHz, 2000 SPS raw stream over USB),
 * an LVGL 8.4 lv_chart with 300 min/max points needed about 54 ms of CPU per frame, because
 * every min/max segment is a tall slanted line that LVGL rasterises through its generic
 * line mask. It used about 50 % of core 0 and, through the shared cache and memory bus,
 * raised the acquisition latency on core 1 from 77 to 130-190 us and lost a sample.
 *
 * Here each 20 ms bucket is one screen column: a vertical span from min to max. Only the new
 * columns (plus a small erase gap ahead of the cursor) are rendered and sent, about 5 columns
 * x 110 rows every 100 ms, so the cost is a fraction of a percent of core 0.
 */
#include "wave_view.h"

#include <math.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "lcd.h"

static const char *TAG = "wave";

#define PAIRS_PER_SEC  50          /* one column per 20 ms: 320 columns = 6.4 s on screen */
#define DC_CUTOFF_HZ   1.5f
#define PERIOD_MS      100         /* 10 updates per second */
#define LABEL_H        12          /* 12 px font row above each trace */
#define GAP_COLS       6           /* erased columns ahead of the cursor */
#define MAX_COLS       16          /* columns rendered per transfer */
#define SWAP16(c)      ((uint16_t)(((c) << 8) | ((c) >> 8)))

static QueueHandle_t s_queue;
static uint16_t s_y0, s_w, s_h, s_strip, s_trace_h;
static uint16_t *s_buf;            /* MAX_COLS x s_h, DMA-capable, screen byte order */
static wave_point_t *s_hist;       /* one point per column, indexed by column */
static uint16_t s_cursor;          /* next column to write */
static float s_scale[2] = {100, 100};
static float s_peak_window[2];     /* largest |value| seen since the last scale check */
static uint32_t s_points_since_check;

static const uint16_t COLOR[2] = {0x4E1E /* light blue */, 0xFDA9 /* orange */};
static const uint16_t COLOR_ZERO = 0x2945; /* dim grey */

/* ---------------- acquisition side (core 1) ---------------- */

void wave_decimator_reset(wave_decimator_t *d, uint32_t rate_sps)
{
    *d = (wave_decimator_t){0};
    d->a = expf(-2.0f * (float)M_PI * DC_CUTOFF_HZ / (float)rate_sps);
    d->per_point = rate_sps / PAIRS_PER_SEC ? rate_sps / PAIRS_PER_SEC : 1;
}

void wave_decimator_add(wave_decimator_t *d, float uv1, float uv2)
{
    const float x[2] = {uv1, uv2};
    for (int c = 0; c < 2; c++) {
        /* first-order DC blocker: removes electrode offsets of hundreds of mV */
        d->y[c] = d->a * (d->y[c] + x[c] - d->x_prev[c]);
        d->x_prev[c] = x[c];
        if (d->n == 0 || d->y[c] < d->lo[c]) d->lo[c] = d->y[c];
        if (d->n == 0 || d->y[c] > d->hi[c]) d->hi[c] = d->y[c];
    }
    if (++d->n >= d->per_point) {
        wave_point_t p = {.lo = {d->lo[0], d->lo[1]}, .hi = {d->hi[0], d->hi[1]}};
        wave_view_push(&p);
        d->n = 0;
    }
}

void wave_view_push(const wave_point_t *p)
{
    if (s_queue) xQueueSend(s_queue, p, 0);
}

/* ---------------- drawing side (core 0) ---------------- */

static float nice_scale(float peak)
{
    static const float steps[] = {20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000};
    for (size_t i = 0; i < sizeof(steps) / sizeof(steps[0]); i++) {
        if (peak <= steps[i]) return steps[i];
    }
    return steps[sizeof(steps) / sizeof(steps[0]) - 1];
}

/* Row (inside the trace area of one strip) for a value, clipped. */
static int value_row(float v, int c)
{
    const float half = (s_trace_h - 1) / 2.0f;
    float r = half - v / s_scale[c] * half;
    return r < 0 ? 0 : r > s_trace_h - 1 ? s_trace_h - 1 : (int)lroundf(r);
}

/* Render columns [x, x+n) into s_buf (row-major, n wide) and send them. blank: erase only. */
static void render_columns(uint16_t x, uint16_t n, bool blank)
{
    memset(s_buf, 0, (size_t)n * s_h * sizeof(uint16_t));
    for (uint16_t k = 0; k < n; k++) {
        const uint16_t col = x + k;
        for (int c = 0; c < 2; c++) {
            const int top = c * s_strip + LABEL_H;
            const int zero = top + (s_trace_h - 1) / 2;
            s_buf[zero * n + k] = SWAP16(COLOR_ZERO);
            if (blank) continue;
            int r0 = value_row(s_hist[col].hi[c], c);
            int r1 = value_row(s_hist[col].lo[c], c);
            for (int r = r0; r <= r1; r++) s_buf[(top + r) * n + k] = SWAP16(COLOR[c]);
        }
    }
    lcd_draw_bitmap_raw(x, s_y0, n, s_h, s_buf);
}

static void draw_span(uint16_t from, uint16_t count, bool blank)
{
    while (count) {
        uint16_t n = count < MAX_COLS ? count : MAX_COLS;
        if (from + n > s_w) n = s_w - from;
        render_columns(from, n, blank);
        from = (from + n) % s_w;
        count -= n;
    }
}

static void draw_labels(void)
{
    for (int c = 0; c < 2; c++) {
        const float s = s_scale[c];
        lcd_printf(2, s_y0 + c * s_strip, 12, COLOR[c], s >= 1000 ? "CH%d +/-%.0f mV      " : "CH%d +/-%.0f uV      ",
                   c + 1, s >= 1000 ? s / 1000 : s);
    }
}

/* Re-scale when the signal outgrows the range, or stays below a quarter of it for a full sweep. */
static bool update_scales(void)
{
    bool changed = false;
    for (int c = 0; c < 2; c++) {
        const float peak = s_peak_window[c];
        if (peak > s_scale[c] || (s_points_since_check >= s_w && peak < s_scale[c] / 4)) {
            const float next = nice_scale(peak * 1.2f);
            if (next != s_scale[c]) {
                s_scale[c] = next;
                changed = true;
            }
        }
    }
    if (s_points_since_check >= s_w) {
        s_points_since_check = 0;
        s_peak_window[0] = s_peak_window[1] = 0;
    }
    return changed;
}

static void wave_task(void *arg)
{
    draw_labels();
    draw_span(0, s_w, true);
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(PERIOD_MS));
        const uint16_t start = s_cursor;
        uint16_t added = 0;
        wave_point_t p;
        while (added < s_w - GAP_COLS && xQueueReceive(s_queue, &p, 0) == pdTRUE) {
            s_hist[s_cursor] = p;
            for (int c = 0; c < 2; c++) {
                s_peak_window[c] = fmaxf(s_peak_window[c], fmaxf(fabsf(p.lo[c]), fabsf(p.hi[c])));
            }
            s_cursor = (s_cursor + 1) % s_w;
            added++;
            s_points_since_check++;
        }
        if (!added) continue;
        if (update_scales()) {
            /* rare: redraw the whole sweep with the new range */
            draw_labels();
            draw_span((s_cursor + GAP_COLS) % s_w, s_w - GAP_COLS, false); /* oldest column first */
        } else {
            draw_span(start, added, false);
        }
        draw_span(s_cursor, GAP_COLS, true); /* erase ahead of the cursor */
    }
}

bool wave_view_start(uint16_t y_top, uint16_t height)
{
    s_y0 = y_top;
    s_w = lcd_get_width();
    s_h = height;
    s_strip = height / 2;
    s_trace_h = s_strip - LABEL_H;
    s_buf = heap_caps_malloc((size_t)MAX_COLS * s_h * sizeof(uint16_t), MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    s_hist = heap_caps_calloc(s_w, sizeof(wave_point_t), MALLOC_CAP_DEFAULT); /* may live in PSRAM */
    s_queue = xQueueCreate(64, sizeof(wave_point_t));
    if (!s_buf || !s_hist || !s_queue) {
        ESP_LOGE(TAG, "no memory for the waveform view");
        return false;
    }
    /* core 0, same priority as the text dashboard; never on the acquisition core */
    if (xTaskCreatePinnedToCore(wave_task, "wave", 3072, NULL, 3, NULL, 0) != pdPASS) {
        ESP_LOGE(TAG, "no memory for the waveform task");
        return false;
    }
    ESP_LOGI(TAG, "sweep waveform %ux%u at y=%u, %d columns/s", s_w, s_h, s_y0, PAIRS_PER_SEC);
    return true;
}
