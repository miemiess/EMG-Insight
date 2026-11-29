/*
 * Debug dashboard on the DNESP32S3 on-board ST7789 (320x240, landscape).
 *
 *   y   0-127  dashboard: chip, settings, status, rate/drops/bad, per-channel min/max/mean/p-p
 *   y 130-239  scrolling ESP_LOG lines (boot messages, warnings, errors)
 *
 * All drawing happens in a low-priority task; display_publish() only copies a snapshot,
 * so the acquisition task never waits for the screen. If the LCD fails to initialise,
 * every function becomes a no-op and the firmware keeps running on the serial log alone.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t sps;            /* samples counted in the last period, 0 when DRDY is missing */
    uint32_t dropped_total;  /* cumulative, from ads1292_dropped_samples() */
    uint32_t bad_total;      /* cumulative frames with a wrong status header */
    uint32_t timeouts_total; /* cumulative 100 ms periods without DRDY */
    bool lead_off_checked;   /* lead-off detection enabled */
    uint8_t lead_off_bits;   /* OR of ADS1292_LOFF_* over the period */
    float min_uv[2], max_uv[2], mean_uv[2];
    uint32_t lat_max_us;     /* DRDY edge to end of SPI read, worst case in the period */
    uint32_t lat_mean_us;
    uint8_t cpu_load[2];     /* % busy per core over the period (filled in by the report task) */
} display_stats_t;

/* Initialise the LCD and start the drawing task. Returns false if the screen is unavailable. */
bool display_init(void);

/* Show chip and settings in the header. input_name e.g. "TEST", "SHORT", "ELEC". */
void display_set_device(uint8_t chip_id, uint32_t rate_sps, int pga_gain,
                        const char *input_name, bool rld_on);

/* Host-link stream state shown at the right of the settings line, e.g. "IDLE", "RAW", "FLT". */
void display_set_link(const char *state);

/* Publish one statistics period (called from the acquisition task, non-blocking). */
void display_publish(const display_stats_t *stats);

/* Show a fatal/blocking problem in the status area (e.g. chip not found). NULL clears it. */
void display_fault(const char *message);

#ifdef __cplusplus
}
#endif
