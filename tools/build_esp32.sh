#!/bin/bash
# 編譯 ESP32 韌體（WSL）。用法: bash tools/build_esp32.sh <種類> [版本] [額外設定，用 ; 隔開]
#   solo      正式版：沒有 WiFi 更新、沒有簽章、只有一份韌體。不需要任何金鑰或密碼，同一個檔案可以燒到任何一台
#   qemusolo  solo 的模擬器測試版
# 以下是舊版（有 WiFi 更新、要簽章），只為了救援還在跑舊版的裝置而保留，不再發行。要先有 work/esp32_secret/signing_key.pem（tools/esp_secrets.sh），或用 SIGN_KEY 指定別的金鑰：
#   wifi      舊的正式版　　safe  舊的「不開 WiFi」版（第一次寫入用）　　qemu  舊版的模擬器測試版
#   環境變數 LAYOUT=big（只給舊版）：用加大的分割表 esp32/partitions_big.csv 檢查大小並產生 partition-table.bin（App 本身不綁位址，兩種配置通用）
# 產物: work/esp32_build/<種類>-<版本>/ 的 bootloader.bin partition-table.bin app.bin（舊版的 app.bin 已簽章）
set -eo pipefail
K="${1:?solo 或 qemusolo（舊版：wifi、safe、qemu）}"; V="${2:-dev}"; X="${3:-}"
case "$K" in solo|qemusolo) OLD= ;; wifi|safe|qemu) OLD=1 ;; *) echo "不認得: $K"; exit 1 ;; esac
P="$(cd "$(dirname "$0")/.." && pwd)"; W="${NOSTATION_BUILD:-$HOME/nostation-build}/esp"; S="$W/app-$K$([ -n "$X" ] && echo "-$(echo "$X" | md5sum | cut -c1-6)" || true)"      # 每種設定各用一個資料夾，只需重編有改的部分
KEY="${SIGN_KEY:-$P/work/esp32_secret/signing_key.pem}"; C="sdkconfig.defaults"
if [ "$OLD" ]; then C="$C;sdkconfig.signed"; [ -f "$KEY" ] || { echo "$K 是要簽章的舊版，找不到金鑰。請先執行 tools/esp_secrets.sh；正式版請編 solo，不用金鑰"; exit 1; }; fi
if [ -n "$LAYOUT" ] && { [ "$LAYOUT" != big ] || [ -z "$OLD" ]; }; then echo "不認得的 LAYOUT: $LAYOUT（big 只給舊版用）"; exit 1; fi
. "$W/env.sh" > /dev/null 2>&1
mkdir -p "$S"; rm -rf "$S/main"; rm -f "$S"/sdkconfig* "$S"/partitions*.csv "$S/signing_key.pem"; cp -r "$P/esp32/." "$S/"
if [ "$LAYOUT" = big ]; then cp "$S/partitions_big.csv" "$S/partitions.csv"; fi
cp "$W/../amk/libs/qmk/vial-qmk/drivers/oled/glcdfont.c" "$S/main/"; printf '#pragma once\n#define PROGMEM\n' > "$S/main/progmem.h"
if [ "$OLD" ]; then trap 'rm -f "$S/signing_key.pem"' EXIT; install -m 600 "$KEY" "$S/signing_key.pem"; fi
echo "$V" > "$S/version.txt"; echo "$X" | tr ';' '\n' > "$S/sdkconfig.extra"
cd "$S"
O="$P/work/esp32_build/$K-$V"; rm -f "$O/app.bin"                       # 失敗時不留舊檔，免得誤用
if [ -d build ] && [ ! -f build/build.ninja ]; then rm -rf build; fi    # 上次編譯中途被中斷，重新來過
idf.py -D SDKCONFIG_DEFAULTS="$C;sdkconfig.$K;sdkconfig.extra" build > build.log 2>&1 || { grep -aE "error|Error|FAILED" build.log | head -20; tail -5 build.log; exit 1; }
if [ -z "$OLD" ] && grep -E "^CONFIG_SECURE_(SIGNED_APPS|BOOT)[A-Z_]*=y|^CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y" sdkconfig; then echo "停止：$K 不該有簽章或退回的設定（見上一行）"; exit 1; fi
mkdir -p "$O"
cp build/bootloader/bootloader.bin "$O/"; cp build/partition_table/partition-table.bin "$O/"; cp build/nostation_esp.bin "$O/app.bin"; cp build/nostation_esp.elf "$O/app.elf"; [ -z "$OLD" ] || cp build/nostation_esp-unsigned.bin "$O/app-unsigned.bin"
[ "$OLD" ] || python "$P/tools/make_esp_uf2.py" --check "$O" || { rm -f "$O"/*.bin; exit 1; }      # 確認沒有簽章、密碼，也沒有編譯電腦的路徑
ls -l "$O" | awk 'NR>1{print $5,$9}'; grep -aE "bytes. Smallest|% free|warning:" build.log | sort | uniq | head -5
