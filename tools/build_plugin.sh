#!/bin/bash
# 編譯原廠韌體的外掛（WSL）。用法: bash tools/build_plugin.sh [trial|disktrial|demo|calib]
#   不加參數=正式版（沒有自動返回）；trial=約 33 秒後自動返回 bootloader；disktrial=同 trial 但一開機就是 ESP BOOT，只收檔案、不寫 ESP32；demo=同 trial 但播放內建動畫；calib=可視範圍校準圖
# 產物: work/build/nostation_plugin[_trial].bin/.sym
set -e
P="$(cd "$(dirname "$0")/.." && pwd)"; W="${NOSTATION_BUILD:-$HOME/nostation-build}"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
for d in "$W"/toolchain/*/bin; do PATH="$d:$PATH"; done
N=nostation_plugin; D=; [ "$1" = trial ] && { N=nostation_plugin_trial; D=-DAUTO_RETURN; }; case "$1" in
    disktrial) N=nostation_plugin_disktrial; D="-DAUTO_RETURN -DESPDISK_TRIAL -DESPDISK_DRY" ;;
    demo)  N=nostation_plugin_demo;  D="-DAUTO_RETURN -DDEMO" ;;
    calib) N=nostation_plugin_calib; D="-DAUTO_RETURN -DDEMO -DCALIBRATE" ;;
esac
cp -r "$P"/plugin/. "$T/"; cp "$P/keyboards/nostation/usbh_cdc.h" "$T/"; cp "$W/amk/libs/qmk/vial-qmk/drivers/oled/glcdfont.c" "$T/"; cd "$T"; A="$W/amk/libs"
arm-none-eabi-gcc -mcpu=cortex-m4 -mthumb -mfloat-abi=soft -Os -Wall -Wextra -Werror -ffreestanding -ffunction-sections -fdata-sections $D -Wno-unused-function -Wno-unused-parameter -DSTM32F405xx -I. -Ishim -isystem "$A/vendor/st/device_f4/Include" -isystem "$A/cmsis_6/CMSIS/Core/Include" plugin.c demo.c link.c remote.c espdisk.c loader.c -T plugin.ld -nostartfiles -Wl,--gc-sections,-u,screen_hook,-u,page0,-u,page1,-u,msc_capacity,-u,msc_inquiry,-u,msc_read,-u,msc_write,-u,key_hook --specs=nano.specs -o p.elf
arm-none-eabi-size p.elf; arm-none-eabi-objcopy -O binary p.elf p.bin; arm-none-eabi-nm p.elf > p.sym
cd "$P"; python3 tools/make_plugin.py "$T/p.bin" "$T/p.sym" "work/build/$N.bin"; cp "$T/p.sym" "work/build/$N.sym"
