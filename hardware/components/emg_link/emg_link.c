#include "emg_link.h"

#include <stdarg.h>
#include <string.h>
#include "freertos/task.h"
#include "freertos/ringbuf.h"
#include "esp_check.h"
#include "esp_log.h"
#include "sdkconfig.h"

#if CONFIG_EMG_LINK_UART0
#include "driver/uart.h"
#else
#include "driver/usb_serial_jtag.h"
#endif

static const char *TAG = "emg_link";

#define CMD_HEAD      0xAA
#define CMD_TAIL      0xBB
#define DATA_HEAD     0xA5
#define DATA_TAIL     0x5A
#define TX_RING_BYTES 16384 /* about 1 s of raw 2000 SPS stream */
#define RX_CHUNK      64

static QueueHandle_t s_cmd_queue;
static RingbufHandle_t s_tx_ring;
static volatile uint32_t s_tx_overflows;
static volatile uint32_t s_rx_errors;

/* ---------------- transport ---------------- */

#if CONFIG_EMG_LINK_UART0
#define LINK_UART UART_NUM_0

static int discard_vprintf(const char *fmt, va_list args)
{
    (void)fmt;
    (void)args;
    return 0;
}

static esp_err_t transport_init(void)
{
    ESP_RETURN_ON_ERROR(uart_driver_install(LINK_UART, 1024, 4096, 0, NULL, 0), TAG, "uart install");
    ESP_RETURN_ON_ERROR(uart_set_baudrate(LINK_UART, CONFIG_EMG_LINK_UART_BAUD), TAG, "baud");
    /* Keep the binary stream clean. The LCD log hook (installed later) still captures logs. */
    esp_log_set_vprintf(discard_vprintf);
    return ESP_OK;
}

static int transport_write(const uint8_t *buf, size_t len)
{
    return uart_write_bytes(LINK_UART, buf, len);
}

static int transport_read(uint8_t *buf, size_t len, TickType_t timeout)
{
    return uart_read_bytes(LINK_UART, buf, len, timeout);
}

#else

static esp_err_t transport_init(void)
{
    usb_serial_jtag_driver_config_t cfg = {
        .tx_buffer_size = 4096,
        .rx_buffer_size = 512,
    };
    return usb_serial_jtag_driver_install(&cfg);
}

static int transport_write(const uint8_t *buf, size_t len)
{
    /* Short timeout: if no host is reading, frames are dropped instead of stalling the link. */
    return usb_serial_jtag_write_bytes(buf, len, pdMS_TO_TICKS(20));
}

static int transport_read(uint8_t *buf, size_t len, TickType_t timeout)
{
    return usb_serial_jtag_read_bytes(buf, len, timeout);
}

#endif

bool emg_link_uses_console(void)
{
#if CONFIG_EMG_LINK_UART0
    return true;
#else
    return false;
#endif
}

/* ---------------- TX ---------------- */

bool emg_link_send(uint8_t addr, const void *content, size_t len)
{
    if (!s_tx_ring || len > EMG_LINK_MAX_CONTENT) return false;
    uint8_t frame[EMG_LINK_MAX_CONTENT + 5];
    frame[0] = DATA_HEAD;
    frame[1] = (uint8_t)(2 + len);
    frame[2] = addr;
    frame[3] = frame[1] ^ frame[2];
    if (len) memcpy(frame + 4, content, len);
    frame[4 + len] = DATA_TAIL;
    if (xRingbufferSend(s_tx_ring, frame, len + 5, 0) != pdTRUE) {
        s_tx_overflows++;
        return false;
    }
    return true;
}

static void tx_task(void *arg)
{
    for (;;) {
        size_t size = 0;
        uint8_t *item = xRingbufferReceive(s_tx_ring, &size, portMAX_DELAY);
        if (!item) continue;
        transport_write(item, size);
        vRingbufferReturnItem(s_tx_ring, item);
    }
}

/* ---------------- RX ---------------- */

static void handle_frame(const uint8_t *f)
{
    /* f[0]=AA f[1]=len f[2]=cmd f[3]=addr f[4..]=content f[len+1]=xor f[len+2]=BB */
    const uint8_t len = f[1];
    uint8_t x = 0;
    for (int i = 1; i <= len; i++) x ^= f[i];
    if (x != f[len + 1]) {
        s_rx_errors++;
        return;
    }
    emg_link_cmd_t cmd = {
        .cmd = f[2],
        .addr = f[3],
        .len = (uint8_t)(len - 3),
    };
    if (cmd.len > sizeof(cmd.data)) {
        s_rx_errors++;
        return;
    }
    memcpy(cmd.data, f + 4, cmd.len);
    if (xQueueSend(s_cmd_queue, &cmd, 0) != pdTRUE) {
        ESP_LOGW(TAG, "command queue full, addr 0x%02X dropped", cmd.addr);
    }
}

static void rx_task(void *arg)
{
    /* Frame assembler: [AA][len][...len+1 more bytes]; resynchronises on the next AA. */
    uint8_t frame[EMG_LINK_MAX_CMD_CONTENT + 6];
    size_t have = 0;
    uint8_t chunk[RX_CHUNK];
    for (;;) {
        int n = transport_read(chunk, sizeof(chunk), pdMS_TO_TICKS(100));
        for (int i = 0; i < n; i++) {
            const uint8_t b = chunk[i];
            if (have == 0) {
                if (b == CMD_HEAD) frame[have++] = b;
                continue;
            }
            frame[have++] = b;
            if (have == 2 && (b < 3 || b + 3 > sizeof(frame))) {
                s_rx_errors++;
                have = 0;
                continue;
            }
            if (have >= 2 && have == (size_t)frame[1] + 3) {
                if (frame[have - 1] == CMD_TAIL) {
                    handle_frame(frame);
                } else {
                    s_rx_errors++;
                }
                have = 0;
            }
        }
    }
}

/* ---------------- public ---------------- */

uint16_t emg_link_crc16(const uint8_t *data, size_t len)
{
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++) {
            crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

uint32_t emg_link_tx_overflows(void)
{
    return s_tx_overflows;
}

uint32_t emg_link_rx_errors(void)
{
    return s_rx_errors;
}

esp_err_t emg_link_init(QueueHandle_t cmd_queue)
{
    ESP_RETURN_ON_FALSE(cmd_queue, ESP_ERR_INVALID_ARG, TAG, "command queue required");
    ESP_RETURN_ON_FALSE(!s_tx_ring, ESP_ERR_INVALID_STATE, TAG, "already initialised");
    s_cmd_queue = cmd_queue;
    s_tx_ring = xRingbufferCreate(TX_RING_BYTES, RINGBUF_TYPE_NOSPLIT);
    ESP_RETURN_ON_FALSE(s_tx_ring, ESP_ERR_NO_MEM, TAG, "tx ring");
    ESP_RETURN_ON_ERROR(transport_init(), TAG, "transport");
    /* core 0, above the display (3) and report (4) tasks, below acquisition (core 1) */
    ESP_RETURN_ON_FALSE(xTaskCreatePinnedToCore(tx_task, "link_tx", 3072, NULL, 6, NULL, 0) == pdPASS,
                        ESP_ERR_NO_MEM, TAG, "tx task");
    ESP_RETURN_ON_FALSE(xTaskCreatePinnedToCore(rx_task, "link_rx", 3072, NULL, 5, NULL, 0) == pdPASS,
                        ESP_ERR_NO_MEM, TAG, "rx task");
    ESP_LOGI(TAG, "link on %s", emg_link_uses_console() ? "UART0" : "USB Serial/JTAG");
    return ESP_OK;
}
