#!/bin/bash
# 沒有 WiFi 更新的版本（CONFIG_NOSTATION_SOLO）：編模擬器用韌體，測換過去與換回來，再跑原本五段與沒有 WiFi 的三段（WSL）。用法: bash tools/test_solo.sh [--no-build]
# 前提：work/esp32_build/qemu-1.0.0、1.0.1、1.0.4 已編好（tools/test_esp32.sh 會編）
set -eo pipefail
P="$(cd "$(dirname "$0")/.." && pwd)"; W="${NOSTATION_BUILD:-$HOME/nostation-build}/esp"; D="$P/work/esp32_build"; F="CONFIG_NOSTATION_NET_DELAY_MS=1000;CONFIG_NOSTATION_USAGE_MAX_AGE=12;CONFIG_NOSTATION_AWAKE_S=4;CONFIG_NOSTATION_AWAKE_TTL=20"
[ "$1" = --no-build ] || { bash "$P/tools/build_esp32.sh" qemusolo 1.0.0 "$F"; bash "$P/tools/build_esp32.sh" qemusolo 1.0.6 "$F;CONFIG_NOSTATION_TEST_FIRST_USE=y"; }      # 1.0.6＝全新裝置：沒設定過 WiFi 就開熱點
. "$W/env.sh" > /dev/null 2>&1; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0
python "$P/tools/test_esp32_qemu.py" "$D" "$P/work/esp32_secret" "$T" solo > "$T/solo.txt" 2>&1 & pid=($!)
for x in api guard switch awake timer first drop same; do SOLO=1 python "$P/tools/test_esp32_qemu.py" "$D" "$P/work/esp32_secret" "$T" $x > "$T/$x.txt" 2>&1 & pid+=($!); done
for i in "${pid[@]}"; do wait $i || bad=1; done
cat "$T"/{solo,api,guard,switch,awake,timer,first,drop,same}.txt; [ $bad = 0 ] && echo "九段都通過" || { echo "有測試失敗"; exit 1; }
