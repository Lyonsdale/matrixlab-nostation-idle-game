#!/bin/bash
# 加大的分割表（esp32/partitions_big.csv）：編譯測試用韌體，在模擬器跑「換配置」，再用新分割表跑完整六段（WSL）。
# 用法: bash tools/test_big_layout.sh [migrate|six]    migrate＝編大韌體並測換配置；six＝新配置下的六段；不加＝兩個都跑
set -eo pipefail
P="$(cd "$(dirname "$0")/.." && pwd)"; W="${NOSTATION_BUILD:-$HOME/nostation-build}/esp"; D="$P/work/esp32_build"; F="CONFIG_NOSTATION_NET_DELAY_MS=1000;CONFIG_NOSTATION_USAGE_MAX_AGE=12;CONFIG_NOSTATION_AWAKE_S=4;CONFIG_NOSTATION_AWAKE_TTL=20"
if [ "$1" != six ]; then
    LAYOUT=big bash "$P/tools/build_esp32.sh" qemu 1.0.5 "$F;CONFIG_NOSTATION_TEST_PAD_KB=${PAD:-576}"
    ( . "$W/env.sh" > /dev/null 2>&1; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; python "$P/tools/test_esp32_qemu.py" "$D" "$P/work/esp32_secret" "$T" migrate )
fi
if [ "$1" != migrate ]; then PTFILE="$D/big-0.14.0/partition-table.bin" bash "$P/tools/test_esp32.sh" --no-build; fi
