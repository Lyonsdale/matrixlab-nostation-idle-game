#!/bin/bash
# 編譯最小版 NOSTATION 韌體（Linux 或 WSL）。只編譯，不刷機，也不產生 UF2。
# 用法: bash tools/build_nostation.sh          最小版   -> work/build/nostation.*
#       bash tools/build_nostation.sh espflash 寫入 ESP32 用（會寫入 ESP32） -> work/build/nostation_espflash.*
#       bash tools/build_nostation.sh espdump  讀出 ESP32 有內容的磁區用試用版 -> work/build/nostation_espdump.*
#       bash tools/build_nostation.sh espinfo  查 ESP32 狀態與整顆 MD5 用試用版 -> work/build/nostation_espinfo.*
#       bash tools/build_nostation.sh esplog   讀 ESP32 開機訊息用試用版 -> work/build/nostation_esplog.*
#       bash tools/build_nostation.sh usbid    USB 識別用試用版   -> work/build/nostation_usbid.*
#       bash tools/build_nostation.sh survey   腳位偵測用試用版   -> work/build/nostation_survey.*
#       bash tools/build_nostation.sh mcuprobe 讀主晶片容量與快閃內容用試用版 -> work/build/nostation_mcuprobe.*
#       bash tools/build_nostation.sh probe    ESP32 詢問用試用版 -> work/build/nostation_probe.*
# 專案路徑含空格，make 無法處理，所以 AMK 放在 $NOSTATION_BUILD（預設 ~/nostation-build）。
set -e
case "${1:-}" in
    '')    OUT=nostation;       OPT= ;;
    probe) OUT=nostation_probe; OPT=TRIAL=esp_probe ;;
    espflash) OUT=nostation_espflash; OPT=TRIAL=esp_flash ;;
    espdump) OUT=nostation_espdump; OPT=TRIAL=esp_dump ;;
    espinfo) OUT=nostation_espinfo; OPT=TRIAL=esp_query ;;
    esplog) OUT=nostation_esplog; OPT=TRIAL=esp_link ;;
    usbid) OUT=nostation_usbid; OPT=TRIAL=usb_ident ;;
    mcuprobe) OUT=nostation_mcuprobe; OPT=TRIAL=mcu_probe ;;
    survey) OUT=nostation_survey; OPT=TRIAL=pin_survey ;;
    *)     echo "不認得的參數: $1"; exit 1 ;;
esac
P="$(cd "$(dirname "$0")/.." && pwd)"
W="${NOSTATION_BUILD:-$HOME/nostation-build}"
[ -d "$W/amk" ] || { echo "找不到 $W/amk，請先執行: bash tools/setup_amk.sh"; exit 1; }
for d in "$W"/toolchain/*/bin; do [ -x "$d/arm-none-eabi-gcc" ] && export PATH="$d:$PATH"; done
K="$W/amk/keyboards/nostation"
rm -rf "$K" "$W/amk/build/nostation" "$W"/amk/build/nostation.*
mkdir -p "$K"
cp "$P"/keyboards/nostation/* "$K/"
cp "$P/firmware/vial.json" "$K/"     # 只有試用版用到
# 連結腳本與 TinyUSB 設定直接沿用範本
cp "$W/amk/keyboards/corsa_8k/STM32F405RGTx_FLASH.ld" "$W/amk/keyboards/corsa_8k/tusb_def.h" "$K/"
cd "$W/amk"
# 向量表第 13 格改指向型號資料（原廠格式）。用弱符號，其他鍵盤沒定義時仍為 0。
python3 - libs/vendor/st/device_f4/Source/Templates/gcc/startup_stm32f405xx.s <<'PY'
import re, sys
p = sys.argv[1]; s = open(p, newline='').read()
if 'nostation_info' not in s:
    s, n = re.subn(r'(\.word\s+DebugMon_Handler[ \t]*\r?\n\s*\.word\s+)0\b', r'\1nostation_info', s)
    assert n == 1, '啟動檔格式不符，找不到向量表第 13 格'
    s, n = re.subn(r'(?m)^(g_pfnVectors:)', r'  .weak nostation_info\n\1', s)
    assert n == 1, '啟動檔格式不符，找不到 g_pfnVectors'
    open(p, 'w', newline='').write(s)
# 設好堆疊後立刻做救援檢查。弱符號：其他鍵盤沒定義時，連結器會換成 NOP。
if 'nostation_early_boot' not in s:
    s, n = re.subn(r'(?m)^(Reset_Handler:[^\n]*\n\s*ldr\s+sp, =_estack[^\n]*\n)', r'\1  .weak nostation_early_boot\n  bl nostation_early_boot\n', s)
    assert n == 1, '啟動檔格式不符，找不到 Reset_Handler'
    open(p, 'w', newline='').write(s)
PY
make nostation $OPT -j"$(nproc)"
mkdir -p "$P/work/build"
arm-none-eabi-nm build/nostation.elf > "$P/work/build/$OUT.sym"
for e in elf bin map; do cp "build/nostation.$e" "$P/work/build/$OUT.$e"; done
ls -la "$P/work/build"
