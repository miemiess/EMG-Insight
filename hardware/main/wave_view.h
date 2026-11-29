/*
 * Live two-channel sweep waveform in the lower part of the LCD (no LVGL, see wave_view.c).
 *
 * The acquisition task (core 1) only reduces samples to min/max pairs (wave_decimator_*) and
 * posts 50 pairs per second with wave_view_push(), which never blocks. Rendering,
 * auto-scaling and the SPI transfer run in the "wave" task on core 0.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float lo[2], hi[2];   /* per channel, uV after DC removal */
} wave_point_t;

/* Start the waveform task; the view occupies rows y_top .. y_top+height-1. */
bool wave_view_start(uint16_t y_top, uint16_t height);

/* Non-blocking; safe from any task. Drops the point if the queue is full. */
void wave_view_push(const wave_point_t *p);

/* Per-sample reducer used on the acquisition side (no allocation, a few float ops). */
typedef struct {
    float a;              /* DC-removal high-pass coefficient */
    float x_prev[2], y[2];
    float lo[2], hi[2];
    uint32_t n, per_point;
} wave_decimator_t;

void wave_decimator_reset(wave_decimator_t *d, uint32_t rate_sps);
void wave_decimator_add(wave_decimator_t *d, float uv1, float uv2);

#ifdef __cplusplus
}
#endif
