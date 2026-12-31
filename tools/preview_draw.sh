#!/bin/bash
# 在電腦上編譯 esp32/main/draw.c 並輸出畫面（WSL）。用法: bash tools/preview_draw.sh <輸出.bin>   每張 1024 bytes
set -e
P="$(cd "$(dirname "$0")/.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
cp "$P"/esp32/main/draw.[ch] "$T/"; cp "${NOSTATION_BUILD:-$HOME/nostation-build}/amk/libs/qmk/vial-qmk/drivers/oled/glcdfont.c" "$T/"; printf '#pragma once\n#define PROGMEM\n' > "$T/progmem.h"
cat > "$T/m.c" <<'C'
#include <stdio.h>
#include "draw.h"
int main(void)
{
    static uint8_t fb[1024];
    static const struct tm t[] = {{.tm_year = 126, .tm_mon = 11, .tm_mday = 24, .tm_wday = 4, .tm_hour = 15, .tm_min = 42, .tm_sec = 36},
                                  {.tm_year = 126, .tm_mon = 11, .tm_mday = 25, .tm_wday = 5, .tm_hour = 9, .tm_min = 8, .tm_sec = 7},
                                  {.tm_year = 127, .tm_mon = 0, .tm_mday = 1, .tm_wday = 5, .tm_hour = 23, .tm_min = 56, .tm_sec = 0}};
    for (int i = 0; i < 120; i++) {
        draw_info_t in = {.ms = i * 210, .synced = i < 110, .tm = t[i % 3], .connected = i < 112, .setup = i >= 116, .rssi = -36 - i / 3, .splash_col = {i < 60 ? i / 4 % 10 : -1, i >= 20 && i < 24 ? 9 : -1, i >= 20 && i < 24 ? 4 : -1, -1, -1, -1, -1, -1}, .splash_age = {i % 4 * 170, i % 4 * 170, i % 4 * 170}, .temp = i < 100 ? 24 : -1, .hum = i < 100 ? 56 : -1, .usage_n = 2, .usage = {{"CLAUDE", i < 40 ? 42 : i - 5}, {"FABLE", i == 2 ? 100 : i == 1 ? -1 : 67}}};
        draw_frame(fb, &in);
        fwrite(fb, 1, 1024, stdout);
    }
    return 0;
}
C
gcc -O1 -Wall -Wextra -Werror -fsanitize=undefined,address -fno-sanitize-recover=all -I"$T" "$T/m.c" "$T/draw.c" -o "$T/m"; "$T/m" > "$1"; ls -l "$1" | awk '{print $5}'
