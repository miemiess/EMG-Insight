/*
 * Host link: framing from the vendor protocol (ADS1292模块-通信协议 20251029.docx),
 * extended for lossless recording. Full description: hardware/docs/通信协议.md.
 *
 *   host -> device  AA | len | cmd | addr | [content] | xor | BB
 *                   len = 3 + N, xor over len..content, cmd 0x80 write / 0x81 read
 *   device -> host  A5 | len | addr | hxor | [content] | 5A
 *                   len = 2 + N, hxor = len ^ addr
 *
 * Transport (menuconfig -> EMG link): USB Serial/JTAG ("USB" Type-C port, default) or UART0
 * (the CH340 port; normal logs are then silenced on UART0 and only shown on the LCD).
 *
 * Received commands are posted to the queue given to emg_link_init(). Frames are sent with
 * emg_link_send(), which never blocks: when the TX buffer is full the frame is dropped and
 * counted (the host sees a gap in the raw-sample sequence numbers).
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"

#ifdef __cplusplus
extern "C" {
#endif

#define EMG_LINK_CMD_WRITE           0x80
#define EMG_LINK_CMD_READ            0x81

/* Vendor addresses */
#define EMG_LINK_ADDR_HW_VERSION     0x01 /* R  string */
#define EMG_LINK_ADDR_SW_VERSION     0x02 /* R  string */
#define EMG_LINK_ADDR_SAMPLE_CONTROL 0x11 /* W  1 byte; device->host: vendor float stream */
#define EMG_LINK_ADDR_SAMPLE_PAR     0x12 /* RW 3 bytes: rate idx, range idx, input idx */
/* Extensions */
#define EMG_LINK_ADDR_RAW_SAMPLES    0x13 /* device->host: seq + raw 24-bit codes + CRC16 */
#define EMG_LINK_ADDR_DEVICE_INFO    0x14 /* R  device info, also sent when streaming starts */
#define EMG_LINK_ADDR_LINK_STATS     0x15 /* device->host once per second while streaming */

/* SAMPLE_CONTROL values */
#define EMG_LINK_STREAM_OFF          0x00
#define EMG_LINK_STREAM_FLOAT        0x01 /* vendor-compatible: float uV, addr 0x11 */
#define EMG_LINK_STREAM_RAW          0x02 /* lossless: addr 0x13 */

#define EMG_LINK_MAX_CONTENT         253  /* len byte = 2 + N <= 255 */
#define EMG_LINK_MAX_CMD_CONTENT     16

typedef struct {
    uint8_t cmd;  /* EMG_LINK_CMD_WRITE / _READ */
    uint8_t addr;
    uint8_t len;  /* content bytes */
    uint8_t data[EMG_LINK_MAX_CMD_CONTENT];
} emg_link_cmd_t;

/* Install the transport and start RX/TX tasks. Parsed commands go to cmd_queue (emg_link_cmd_t). */
esp_err_t emg_link_init(QueueHandle_t cmd_queue);

/* Queue one device->host frame (non-blocking). Returns false if it was dropped. */
bool emg_link_send(uint8_t addr, const void *content, size_t len);

/* True when the link uses the console UART (then do not printf to it). */
bool emg_link_uses_console(void);

uint32_t emg_link_tx_overflows(void); /* frames dropped because the TX buffer was full */
uint32_t emg_link_rx_errors(void);    /* command frames with a bad length, tail or checksum */

/* CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF), used in RAW_SAMPLES frames. */
uint16_t emg_link_crc16(const uint8_t *data, size_t len);

#ifdef __cplusplus
}
#endif
