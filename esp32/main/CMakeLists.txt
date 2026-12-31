idf_component_register(SRCS "main.c" "guard.c" "net.c" "web.c" "link.c" "draw.c" "game.c" "usage.c" "keys.c" "awake.c" "oledtest.c"
    INCLUDE_DIRS "."
    PRIV_REQUIRES nvs_flash app_update esp_wifi esp_http_server esp_netif esp_eth esp_timer esp_driver_uart esp_driver_usb_serial_jtag json esp_app_format bootloader_support
    EMBED_TXTFILES "index.html")
# game.c 的畫面要和電腦上的示意動畫逐點相同：浮點運算不可合併成乘加
set_source_files_properties(game.c PROPERTIES COMPILE_OPTIONS "-ffp-contract=off")
