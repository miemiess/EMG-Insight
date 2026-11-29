idf_component_register(SRCS "main.c" "status_display.c" "wave_view.c"
                       PRIV_REQUIRES ads1292 dnesp32s3_lcd emg_link esp_app_format esp_driver_spi esp_driver_gpio esp_timer
                       INCLUDE_DIRS ".")
# lvgl/lvgl comes from main/idf_component.yml (component manager)
