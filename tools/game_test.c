// 在電腦上跑 esp32/main/game.c，把每次 game_frame() 的畫面（各 1024 bytes）寫到標準輸出。由 tools/game_check.py 呼叫。
// 用法: game_test <劇本檔>
// 劇本檔第一行: 亂數種子 起始場景 已打倒隻數 地面已經捲了多遠；之後每行是一次呼叫（前進一格）: 開機後幾微秒、這段時間按下的小招（數字＝按一下就放開、g–m＝按下第 0–6 招不放、r–x＝放開第 0–6 招，沒有就寫 .）；字母 a–f＝左上角的圖示換成第 0–5 種（WiFi * 2 + 持續喚醒），沒寫就是 f；
//   計時器的鍵：U/V、M/N、D/E＝增加、主鍵、減少的按下／放開（發生在這一格的 11 ms 之前）；P、Q＝當作已經多打瞌睡 3500、800 格
#include <stdio.h>
#include <string.h>
#include "game.h"

int main(int argc, char **argv)
{
    static uint8_t fb[1024];
    static char line[256];
    const struct tm now = {.tm_hour = 14, .tm_min = 58};
    unsigned seed, stage, kills, icons = 5;
    unsigned long long us;
    double scroll;
    char keys[64];
    FILE *f = argc > 1 ? fopen(argv[1], "r") : NULL;
    if (!f || !fgets(line, sizeof(line), f) || sscanf(line, "%u %u %u %lf", &seed, &stage, &kills, &scroll) != 4) return 2;
    game_init(seed);
    game_test_set(stage, kills, scroll);
    while (fgets(line, sizeof(line), f)) {
        if (sscanf(line, "%llu %63s", &us, keys) != 2) return 2;
        for (const char *c = keys; *c; c++)
            if (*c >= '0' && *c <= '9') { game_key(*c - '0'); game_release(*c - '0'); }       // 按一下就放開
            else if (*c >= 'g' && *c <= 'm') game_key(*c - 'g');                               // 按下不放、放開
            else if (*c >= 'r' && *c <= 'x') game_release(*c - 'r');
            else if (*c >= 'a' && *c <= 'f') icons = (unsigned)(*c - 'a');
            else if (*c == 'P' || *c == 'Q') game_test_doze(*c == 'P' ? 3500 : 800);
            else if (strchr("UVMNDE", *c)) game_timer_key((*c == 'M' || *c == 'N') ? 1 : (*c == 'D' || *c == 'E') ? 2 : 0, *c == 'U' || *c == 'M' || *c == 'D', (double)(us - 11000) / 1e6);
        game_frame(fb, (double)us / 1e6, &now, true, (int)(icons / 2), icons & 1);
        fwrite(fb, 1, sizeof(fb), stdout);
    }
    if (game_test_dropped()) { fprintf(stderr, "dropped %u\n", (unsigned)game_test_dropped()); return 1; }
    return 0;
}
