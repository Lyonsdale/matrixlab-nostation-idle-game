/** 全螢幕測試動畫：邊界標記、波浪、旋轉立方體，每 7 秒換一段 */
#include <string.h>
#include "espdisk.h"
#include "stock.h"
#include "glcdfont.c"                           // QMK 附的 6x8 字型

// 0–90 度的 sin * 256，每格 360/256 度
static const uint16_t sin_q[65] = {0,6,13,19,25,31,38,44,50,56,62,68,74,80,86,92,98,104,109,115,121,126,132,137,142,147,152,157,162,167,172,177,181,185,190,194,198,202,206,209,213,216,220,223,226,229,231,234,237,239,241,243,245,247,248,250,251,252,253,254,255,255,256,256,256};
static int isin(int a)
{
    a &= 255;
    if (a < 64)  return sin_q[a];
    if (a < 128) return sin_q[128 - a];
    if (a < 192) return -sin_q[a - 128];
    return -sin_q[256 - a];
}
static int icos(int a) { return isin(a + 64); }

static void px(int x, int y)
{
    if ((unsigned)x < 128 && (unsigned)y < 64) STOCK_FB[(y >> 3) * 128 + x] |= 1u << (y & 7);
}
static void hline(int x0, int x1, int y) { for (; x0 <= x1; x0++) px(x0, y); }
static void vline(int x, int y0, int y1) { for (; y0 <= y1; y0++) px(x, y0); }
static void line(int x0, int y0, int x1, int y1)
{
    int dx = x1 > x0 ? x1 - x0 : x0 - x1, dy = y1 > y0 ? y0 - y1 : y1 - y0, sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1, e = dx + dy;
    for (;;) {
        px(x0, y0);
        if (x0 == x1 && y0 == y1) return;
        const int e2 = 2 * e;
        if (e2 >= dy) { e += dy; x0 += sx; }
        if (e2 <= dx) { e += dx; y0 += sy; }
    }
}
static void text(int x, int y, const char *s)
{
    for (; *s; s++, x += 6)
        for (int c = 0; c < 6; c++)
            for (int r = 0; r < 8; r++)
                if (font[(uint8_t)*s * 6 + c] >> r & 1) px(x + c, y + r);
}
static void number(int x, int y, uint32_t v, const char *unit)
{
    char b[16];
    int  n = 15;
    b[n] = 0;
    do b[--n] = '0' + v % 10; while (v /= 10);
    text(x, y, b + n);
    text(x + (15 - n) * 6, y, unit);
}

#ifndef DEMO
// 還沒收到 ESP32 畫面時的備用畫面
// 鍵盤的 3x10 小圖，把某一顆鍵塗滿；要先按住的換層鍵畫成網點
static void keymap(int x, int y, int row, int col, int hold_row, int hold_col)
{
    for (int r = 0; r < 3; r++)
        for (int c = 0; c < 10; c++) {
            const bool on = r == row && c == col, dots = r == hold_row && c == hold_col;
            const int  a = x + c * 7, b = y + r * 6;
            for (int j = 0; j < 5; j++)
                for (int i = 0; i < 6; i++)
                    if (on || !i || !j || i == 5 || j == 4 || (dots && (i + j) % 2)) px(a + i, b + j);
        }
}

// ESP32 沒有回應：告訴使用者按哪顆鍵重燒。鍵位可能被改過，所以現場找
static void draw_hint(void)
{
    int l, r = 0, c = 0, hr = -1, hc = -1;
    for (l = 0; l < STOCK_LAYERS; l++)
        for (r = 0; r < 3; r++)
            for (c = 0; c < 10; c++)
                if (stock_keycode(l, r, c) == ESPDISK_KEYCODE) goto found;
found:
    text(13, 1, "ESP32 NOT RUNNING");
    if (l == STOCK_LAYERS) {
        text(10, 18, "ADD A KEY NAMED");
        text(10, 28, "ESP BOOT IN VIAL,");
        text(10, 38, "THEN PRESS IT");
        return;
    }
    for (int i = 0; l && i < 30 && hr < 0; i++)
        if (stock_keycode(0, i / 10, i % 10) == (0x5220 | l)) { hr = i / 10; hc = i % 10; }        // MO(層)
    text(l ? 4 : 22, 12, l ? "HOLD DOTS, PRESS BOX" : "PRESS ESP BOOT");
    keymap(29, 24, r, c, hr, hc);
    text(4, 47, "THEN DRAG THE .UF2");
}

void draw_espdisk(uint8_t state, uint8_t percent, uint8_t reason)
{
    static const char *const why[] = {"", "WRONG FILE", "FILE OUT OF ORDER", "ESP32 NOT FOUND", "WRITE ERROR", "MAIN CHIP FILE"};
    text(40, 1, "ESP BOOT");
    hline(0, 127, 11);
    switch (state) {
    case ED_CONNECT: text(13, 26, "CONNECTING ESP32.."); break;
    case ED_READY:
        text(7, 18, "DRAG THE ESP32 .UF2");
        text(16, 28, "FILE TO THE DISK");
        text(4, 44, "PRESS AGAIN TO EXIT");
        break;
    case ED_WRITE: case ED_DONE:
        number(52, 17, percent, "%");
        hline(8, 119, 28); hline(8, 119, 37); vline(8, 28, 37); vline(119, 28, 37);
        for (int y = 30; y <= 35; y++) hline(10, 10 + 107 * percent / 100, y);
        if (state == ED_DONE) text(19, 44, "DONE, RESTARTING");
        else text(22, 44, "DO NOT UNPLUG");
        break;
    default:
        text((128 - 6 * (int)strlen(why[reason])) / 2, 18, why[reason]);
        text(13, 30, reason == EF_ESP ? "UNPLUG AND RETRY" : reason == EF_MAIN ? "THAT GOES TO BOOT" : reason == EF_FILE ? "ESP32 .UF2 ONLY" : "DRAG IT AGAIN");
        text(4, 44, "PRESS AGAIN TO EXIT");
    }
}

void draw_waiting(uint8_t state, bool hint)
{
    static uint32_t n;
    n++;
    if (hint) { draw_hint(); return; }
    hline(0, 127, VIEW_TOP);
    hline(0, 127, VIEW_BOTTOM);
    vline(0, VIEW_TOP, VIEW_BOTTOM);
    vline(127, VIEW_TOP, VIEW_BOTTOM);
    text(37, 14, "NOSTATION");
    text(state == 2 ? 25 : 22, 28, state == 2 ? "ESP32 READY.." : "WAIT FOR ESP32");
    for (uint32_t i = 0; i < 5; i++)
        for (int x = 0; x < 4; x++)
            for (int y = 0; y < (i == n % 5 ? 4 : 1); y++) px(48 + i * 7 + x, 44 - y);
}
#else
// 四邊與第 56 行的記號：看得到哪一條，就知道可視範圍到哪裡
static void scene_border(uint32_t ms, uint32_t send_ms, uint32_t fps)
{
    hline(0, 127, 0);
    vline(0, 0, 63);
    vline(127, 0, 63);
    hline(0, 127, 63);
    for (int x = 0; x < 128; x += 4) px(x, 55);
    text(4, 3, "FULL SCREEN 128x64");
    number(4, 13, fps, " FPS");
    number(64, 13, send_ms, " ms/frame");
    text(22, 56, "ROW 56-63 HERE");
    const int x = (ms / 12) % 232, y = (ms / 23) % 48;
    const int bx = 5 + (x < 116 ? x : 232 - x), by = 27 + (y < 24 ? y : 48 - y);
    for (int j = -3; j <= 3; j++)
        for (int i = -3; i <= 3; i++)
            if (i * i + j * j <= 10) px(bx + i, by + j);
}

static void scene_wave(uint32_t ms)
{
    const int t = ms / 12;
    for (int x = 0; x < 128; x++) {
        const int y = 32 + (isin(x * 3 + t) * 14 + isin(x * 5 - t * 2) * 9) / 256;
        for (int k = y; k < 64; k++)
            if (k < y + 2 || ((x ^ k) & 1 && k < y + 12) || (!(x & 3) && !(k & 3))) px(x, k);
    }
    for (int i = 0; i < 40; i++) {               // 上方的星星
        const int x = 127 - (int)((i * 37 + ms / (20 + i % 3 * 15)) % 128), y = (i * 29) % 26;
        px(x, y);
    }
}

static void scene_cube(uint32_t ms)
{
    static const int8_t v[8][3] = {{-1,-1,-1},{1,-1,-1},{1,1,-1},{-1,1,-1},{-1,-1,1},{1,-1,1},{1,1,1},{-1,1,1}};
    static const uint8_t e[12][2] = {{0,1},{1,2},{2,3},{3,0},{4,5},{5,6},{6,7},{7,4},{0,4},{1,5},{2,6},{3,7}};
    const int a = ms / 18, b = ms / 27;
    int p[8][2];
    for (int i = 0; i < 8; i++) {
        const int x = v[i][0] * 256, y = v[i][1] * 256, z = v[i][2] * 256;
        const int x1 = (x * icos(a) - z * isin(a)) / 256, z1 = (x * isin(a) + z * icos(a)) / 256;
        const int y1 = (y * icos(b) - z1 * isin(b)) / 256, z2 = (y * isin(b) + z1 * icos(b)) / 256 + 1100;
        p[i][0] = 64 + x1 * 70 / z2;
        p[i][1] = 32 + y1 * 70 / z2;
    }
    for (int i = 0; i < 12; i++) line(p[e[i][0]][0], p[e[i][0]][1], p[e[i][1]][0], p[e[i][1]][1]);
    for (int i = 0; i < 24; i++) {               // 環繞的粒子
        const int g = i * 256 / 24 + ms / 20;
        px(64 + icos(g) * 60 / 256, 32 + isin(g) * 30 / 256);
        px(64 + icos(-g) * 48 / 256, 32 + isin(-g) * 24 / 256);
    }
}

#ifdef CALIBRATE
// 校準圖：上面第 0–9 行、下面第 54–63 行各畫一小段橫線，上排標 0–9，下排標 A–J
static void scene_calibrate(void)
{
    for (int n = 0; n < 10; n++) {
        const int x = 4 + n * 12;
        hline(x, x + 9, n);
        number(x + 2, 13, n, "");
        hline(x, x + 9, 54 + n);
        const char c[2] = {'A' + n, 0};            // A=第 54 行 … J=第 63 行
        text(x + 2, 42, c);
    }
    text(22, 27, "WHICH LINES SHOW?");
}
#endif

void draw_frame(uint32_t dt, uint32_t send_ms, uint32_t fps)
{
#ifdef CALIBRATE
    (void)dt; (void)send_ms; (void)fps;
    scene_calibrate();
    return;
#endif
    static uint32_t t;
    t += dt < 200 ? dt : 200;
    switch (t / 7000 % 3) {
    case 0: scene_border(t, send_ms, fps); break;
    case 1: scene_wave(t); break;
    case 2: scene_cube(t); break;
    }
}
#endif
