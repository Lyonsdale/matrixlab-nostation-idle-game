// 把 game.c 整個包進來，單獨畫某一格的天空：標準輸入每行「場地 時段 格數」，每個輸出 128x56 bytes
#define GAME_TEST
#include "game.c"
#include <stdio.h>
int main(void) { int p, d; unsigned t; memset(s_sky, 55, sizeof(s_sky)); for (int x = 0; x < W; x++) s_xd[x] = x;
    while (scanf("%d %d %u", &p, &d, &t) == 3) { memset(s_fbw, 0, sizeof(s_fbw)); sky(p, d, t); for (int y = 0; y < H; y++) fwrite(s_fb[y], 1, W, stdout); } return 0; }
