#!/bin/bash
# 在電腦上編譯 esp32/main/game.c，和 game/ 的示意動畫逐點比對（WSL 或 Linux；要有 gcc、python3、Pillow）。
# 用法: bash tools/test_game.sh [情境名稱的一部分...]    不給名稱就全部跑，約半分鐘；有任何一點不同就失敗
#       bash tools/test_game.sh stat     統計「場景遠景改用整數算」和原版示意程式差多少（約一分鐘）
#       bash tools/test_game.sh rv32     改編成 ESP32-C3 的指令集（RV32IMC、軟體浮點），用模擬器跑同樣的比對
#       bash tools/test_game.sh count    數 ESP32-C3 上每張畫面用幾道指令（很慢，約二十分鐘）
# rv32 與 count 要先裝: sudo apt install gcc-riscv64-unknown-elf picolibc-riscv64-unknown-elf qemu-user
set -e
P="$(cd "$(dirname "$0")/.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
# game_data.h 有沒有跟上 game/：重產一份來比，和編譯、比對同時做。sync_game.sh 剛剛才產生過，會設 GAME_DATA_FRESH=1 跳過
fresh() {
    [ "$GAME_DATA_FRESH" = 1 ] && return
    python3 "$P/tools/gen_game_data.py" "$T/fresh.h" 2> "$T/fresh.txt" && cmp -s "$T/fresh.h" "$P/esp32/main/game_data.h" && return
    tail -3 "$T/fresh.txt"; echo "esp32/main/game_data.h 和 game/ 的示意程式對不上，請先跑: python3 tools/gen_game_data.py"; return 1
}
if [ "$1" = stat ] || [ "$1" = rv32 ] || [ "$1" = count ]; then fresh || exit 1; else fresh > "$T/0.txt" & f=$!; fi
if [ "$1" = stat ]; then exec python3 "$P/tools/game_check.py" stat; fi
if [ "$1" = rv32 ] || [ "$1" = count ]; then
    L=/usr/lib/picolibc/riscv64-unknown-elf
    riscv64-unknown-elf-gcc -march=rv32imc -mabi=ilp32 -Os -Wall -Wextra -Werror -ffp-contract=off -mno-relax -DGAME_TEST -isystem $L/include -nostdlib -static \
        -I"$P/esp32/main" "$P/tools/game_test_rv32.c" "$P/esp32/main/game.c" -L$L/lib/rv32imac/ilp32 -lm -lc -lgcc -Wl,--no-warn-rwx-segments -o "$T/game_rv32"
    printf '#!/bin/sh\nexec qemu-riscv32 %s "$@"\n' "$T/game_rv32" > "$T/run"; chmod +x "$T/run"
    if [ "$1" = rv32 ]; then shift; exec python3 "$P/tools/game_check.py" "$T/run" "$@"; fi
    A=$(riscv64-unknown-elf-nm "$T/game_rv32" | awk '$3 == "frame_begin" { print $1 }')      # 每張畫面開始前會經過這個位址
    echo "情境 | 幾張畫面 | 平均每張幾道指令 | 最多"
    python3 "$P/tools/game_check.py" scripts "$T" | while IFS='|' read -r file name; do
        qemu-riscv32 -d exec,nochain -one-insn-per-tb -D /dev/stderr "$T/game_rv32" "$file" 2>&1 > /dev/null |
            awk -v mark="/00000000$A/" -v name="$name" 'index($0, mark) { if (seen) { c++; sum += n; if (n > max) max = n } seen = 1; n = 0 } { n++ }
                END { printf "%s | %d | %d | %d\n", name, c, sum / c, max }'
    done
    exit 0
fi
# 編兩種：一種加上記憶體與未定義行為的檢查，並核對所有走捷徑算的座標；一種和實機一樣（-Os、不核對）
gcc -O1 -Wall -Wextra -Werror -fsanitize=undefined,address -fno-sanitize-recover=all -ffp-contract=off -DGAME_TEST -DGAME_SELFCHECK -I"$P/esp32/main" "$P/tools/game_test.c" "$P/esp32/main/game.c" -lm -o "$T/game_check"
gcc -Os -Wall -Wextra -Werror -ffp-contract=off -DGAME_TEST -I"$P/esp32/main" "$P/tools/game_test.c" "$P/esp32/main/game.c" -lm -o "$T/game_test"
# 兩種同時跑（最長的情境只用一個核心，先後跑會白等），都跑完才印；有一個失敗就算失敗
python3 "$P/tools/game_check.py" "$T/game_check" "$@" > "$T/1.txt" 2>&1 & a=$!
python3 "$P/tools/game_check.py" "$T/game_test" "$@" > "$T/2.txt" 2>&1 & b=$!
bad=0; wait $a || bad=1; wait $b || bad=1; wait $f || bad=1
cat "$T/0.txt"
echo "== 加上檢查的版本"; cat "$T/1.txt"; echo "== 和實機相同的版本"; cat "$T/2.txt"; exit $bad
