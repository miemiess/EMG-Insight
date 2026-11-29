/*
 * 正点原子 DNESP32S3 板载 ST7789（RGB565，默认横屏 320x240）。
 *
 * SPI2：SCLK/MOSI/MISO = GPIO12/11/13，CS/DC = GPIO21/40，需由本组件初始化。
 * I2C0：SDA/SCL = GPIO41/42，需由本组件初始化。
 * XL9555（0x20）的 P12/P13 控制复位/背光。
 *
 * 在 app_main 中先调用 lcd_init()。初始化成功后，可从任务调用绘图函数。
 * 坐标原点位于屏幕左上角，x 向右、y 向下。
 *
 * 作为 ESP-IDF 组件使用时，在调用方的 PRIV_REQUIRES 中加入 dnesp32s3_lcd。
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* 默认（横屏）分辨率；切换方向后以 lcd_get_width() / lcd_get_height() 为准 */
#define LCD_WIDTH       320
#define LCD_HEIGHT      240

/* 常用颜色（RGB565） */
#define LCD_WHITE       0xFFFF
#define LCD_BLACK       0x0000
#define LCD_RED         0xF800
#define LCD_GREEN       0x07E0
#define LCD_BLUE        0x001F
#define LCD_YELLOW      0xFFE0
#define LCD_CYAN        0x07FF
#define LCD_MAGENTA     0xF81F
#define LCD_GRAY        0x8430
#define LCD_ORANGE      0xFD20

/* 由 8 位 R/G/B 分量合成 RGB565 颜色 */
#define LCD_RGB565(r, g, b) \
    ((uint16_t)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3)))

/* ---------------- 初始化与显示控制 ---------------- */

/* 初始化 LCD：黑色清屏、横屏、打开显示和背光。重复调用直接返回 ESP_OK */
esp_err_t lcd_init(void);

/* 打开 / 关闭显示（同时控制背光） */
void lcd_display_on(void);
void lcd_display_off(void);

/* 单独控制背光：true 亮，false 灭 */
void lcd_set_backlight(bool on);

/* 设置屏幕方向：0 竖屏（240x320），1 横屏（320x240）。切换后需要重新绘制 */
void lcd_display_dir(uint8_t dir);

/* 当前方向下的屏幕宽度 / 高度（像素） */
uint16_t lcd_get_width(void);
uint16_t lcd_get_height(void);

/* ---------------- 绘图 ---------------- */

/* 用 color 清屏，并把它设为文字背景色 */
void lcd_clear(uint16_t color);

/* 填充矩形区域，(sx, sy) 和 (ex, ey) 为对角坐标，均包含在内 */
void lcd_fill(uint16_t sx, uint16_t sy, uint16_t ex, uint16_t ey, uint16_t color);

/* 画点 */
void lcd_draw_point(uint16_t x, uint16_t y, uint16_t color);

/* 画线：任意直线 / 水平线 / 垂直线（len 为像素长度） */
void lcd_draw_line(uint16_t x1, uint16_t y1, uint16_t x2, uint16_t y2, uint16_t color);
void lcd_draw_hline(uint16_t x, uint16_t y, uint16_t len, uint16_t color);
void lcd_draw_vline(uint16_t x, uint16_t y, uint16_t len, uint16_t color);

/* 画矩形边框，(x0, y0) 和 (x1, y1) 为对角坐标 */
void lcd_draw_rectangle(uint16_t x0, uint16_t y0, uint16_t x1, uint16_t y1, uint16_t color);

/* 画圆 / 实心圆，(x0, y0) 为圆心，r 为半径 */
void lcd_draw_circle(uint16_t x0, uint16_t y0, uint16_t r, uint16_t color);
void lcd_fill_circle(uint16_t x0, uint16_t y0, uint16_t r, uint16_t color);

/* 显示图片：pixels 为逐行排列的 RGB565 数据（如 0xF800 为红色），
 * 共 width * height 个。图片必须完整落在屏幕内，否则不显示 */
void lcd_show_picture(uint16_t x, uint16_t y, uint16_t width, uint16_t height,
                      const uint16_t *pixels);

/* 直接把已是屏幕字节序（RGB565 大端）的像素用 DMA 发到屏幕，不做逐像素转换。
 * pixels 必须在可 DMA 的片内内存中；函数等发送完成后返回。用于波形等需要频繁局部刷新的场合 */
void lcd_draw_bitmap_raw(uint16_t x, uint16_t y, uint16_t width, uint16_t height,
                         const void *pixels);

/* ---------------- 文字 ----------------
 * size 为字符高度，可选 12 / 16 / 24 / 32，字符宽度为 size / 2。
 * 只支持 ASCII 可见字符；文字带背景色（见 lcd_set_back_color），会覆盖原有内容。
 * (x, y) 为文字左上角坐标。
 */

/* 设置文字背景色（lcd_clear 会自动把它设为清屏颜色） */
void lcd_set_back_color(uint16_t color);

/* 显示一个字符 */
void lcd_show_char(uint16_t x, uint16_t y, char chr, uint8_t size, uint16_t color);

/* 显示字符串：遇到 '\n' 或屏幕右边缘自动换行，超出屏幕底部的部分不显示 */
void lcd_show_string(uint16_t x, uint16_t y, const char *str, uint8_t size, uint16_t color);

/* 显示无符号整数：占 len 个字符宽度并右对齐，高位用空格补齐（len 最大 10）。
 * 数字位数超过 len 时完整显示。适合在固定位置刷新数值 */
void lcd_show_num(uint16_t x, uint16_t y, uint32_t num, uint8_t len, uint8_t size,
                  uint16_t color);

/* 按 printf 格式显示，例如 lcd_printf(0, 0, 16, LCD_WHITE, "HR: %3d", hr);
 * 单次最多显示 127 个字符 */
void lcd_printf(uint16_t x, uint16_t y, uint8_t size, uint16_t color, const char *fmt, ...)
    __attribute__((format(printf, 5, 6)));

/* 可选：在 y = top 开始的区域滚动显示最近最多 8 行 ESP_LOGx 文本。
 * 例如 lcd_log_start(118) 将横屏的上半区留给自己的界面。
 * 使用 ESP-IDF Log V1 文本模式，继续调用原日志输出函数（通常是串口）。
 * 在 lcd_init() 成功后启动一次，持续到重启。相同 top 的重复调用成功，
 * 若 top 太靠近屏幕底部、日志模式不受支持或无法创建任务，会返回错误。
 */
esp_err_t lcd_log_start(uint16_t top);

#ifdef __cplusplus
}
#endif
