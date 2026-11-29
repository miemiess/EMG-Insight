idf_component_register(SRCS "main.c" "status_display.c"
                       PRIV_REQUIRES ads1292 dnesp32s3_lcd esp_driver_spi esp_driver_gpio
                       INCLUDE_DIRS ".")
