#!/bin/bash
# 組出換配置用的資料夾（WSL）：分割表照 esp32/partitions_big.csv（或 partitions.csv）產生，開機程式與 App 用現成的。
# 用法: bash tools/make_layout.sh <big|old> <App 來源資料夾> <輸出資料夾>
# 開機程式固定用 wifi-0.1.1 那一份：實機第一次寫入之後就沒換過，在實機跑過最久
set -eo pipefail
P="$(cd "$(dirname "$0")/.." && pwd)"; . "${NOSTATION_BUILD:-$HOME/nostation-build}/esp/env.sh" > /dev/null 2>&1; B="$P/work/esp32_build"
case "$1" in big) C=partitions_big.csv ;; old) C=partitions.csv ;; *) echo "big 或 old"; exit 1 ;; esac
O="$B/$3"; mkdir -p "$O"; python "$IDF_PATH/components/partition_table/gen_esp32part.py" -q --flash-size 4MB "$P/esp32/$C" "$O/partition-table.bin"
cp "$B/wifi-0.1.1/bootloader.bin" "$O/"; cp "$B/$2/app.bin" "$O/"; ls -l "$O" | awk 'NR>1{print $5,$9}'; python "$IDF_PATH/components/partition_table/gen_esp32part.py" -q "$O/partition-table.bin"
