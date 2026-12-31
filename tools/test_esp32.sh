#!/bin/bash
# 編譯測試用韌體並在模擬器跑完整測試（WSL）。用法: bash tools/test_esp32.sh [--no-build]
set -eo pipefail
P="$(cd "$(dirname "$0")/.." && pwd)"; W="${NOSTATION_BUILD:-$HOME/nostation-build}/esp"; D="$P/work/esp32_build"; F="CONFIG_NOSTATION_NET_DELAY_MS=1000;CONFIG_NOSTATION_USAGE_MAX_AGE=12;CONFIG_NOSTATION_AWAKE_S=4;CONFIG_NOSTATION_AWAKE_TTL=20"
if [ "$1" != --no-build ]; then
    b() { bash "$P/tools/build_esp32.sh" qemu "$1" "$2" > /dev/null && echo "已編譯 $1"; }
    (b 1.0.0 "$F" && b 1.0.1 "$F" && b 1.0.4 "$F") & p1=$!
    b 1.0.2 "$F;CONFIG_NOSTATION_TEST_CRASH=y" & p2=$!
    b 1.0.3 "$F;CONFIG_NOSTATION_TEST_FAIL=y" & p3=$!
    for x in $p1 $p2 $p3; do wait $x || { echo "編譯失敗，不進行測試"; exit 1; }; done
fi
. "$W/env.sh" > /dev/null 2>&1; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
python -m espsecure generate_signing_key --version 2 --scheme rsa3072 "$T/other.pem" > /dev/null 2>&1
python -m espsecure sign_data --version 2 --keyfile "$T/other.pem" --output "$T/otherkey.bin" "$D/qemu-1.0.1/app-unsigned.bin" > /dev/null 2>&1
bad=0; for x in ota api guard switch awake timer; do python "$P/tools/test_esp32_qemu.py" "$D" "$P/work/esp32_secret" "$T" $x > "$T/$x.txt" 2>&1 & pid[${#pid[@]}]=$!; done
for i in 0 1 2 3 4 5; do wait ${pid[$i]} || bad=1; done
cat "$T/ota.txt" "$T/api.txt" "$T/guard.txt" "$T/switch.txt" "$T/awake.txt" "$T/timer.txt"; [ $bad = 0 ] && echo "六段都通過" || { echo "有測試失敗"; exit 1; }
