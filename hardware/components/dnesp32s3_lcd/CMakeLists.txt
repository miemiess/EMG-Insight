idf_component_register(SRCS "lcd.c"
                       INCLUDE_DIRS "include"
                       PRIV_REQUIRES esp_driver_i2c esp_driver_spi esp_lcd freertos heap log)
