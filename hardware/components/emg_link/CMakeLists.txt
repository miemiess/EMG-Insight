idf_component_register(SRCS "emg_link.c"
                       INCLUDE_DIRS "include"
                       REQUIRES freertos
                       PRIV_REQUIRES esp_driver_uart esp_driver_usb_serial_jtag esp_ringbuf log)
