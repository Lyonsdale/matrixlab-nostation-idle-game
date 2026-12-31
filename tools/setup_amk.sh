#!/bin/bash
# 取得 AMK 原始碼並試編同廠的 Corsa 8K（需要 git、make、python3、arm-none-eabi-gcc）
set -e
# 專案路徑含空格，make 無法處理，所以放在家目錄（可用 NOSTATION_BUILD 改位置）
W="${NOSTATION_BUILD:-$HOME/nostation-build}"
mkdir -p "$W" && cd "$W"
for d in "$W"/toolchain/*/bin; do [ -x "$d/arm-none-eabi-gcc" ] && export PATH="$d:$PATH"; done
[ -d amk ] || git clone --filter=blob:none -b qmk https://github.com/yulei/amk.git
cd amk && git checkout -q 02b4c71
git submodule update --init --depth 1 libs/printf libs/vendor libs/tinyusb libs/qmk libs/cmsis_6 libs/cmsis_compiler libs/arm2d libs/cmsis_freertos
(cd libs/qmk && git submodule update --init --depth 1)
(cd libs/vendor && git submodule update --init --depth 1 st/device_f4 st/driver_f4)
make corsa_8k -j"$(nproc)" UF2="python3 util/uf2conv.py"   # WSL 只有 python3
ls -la build/corsa_8k.uf2
