/** 時鐘畫面。不依賴 ESP-IDF，可在電腦上編譯預覽（tools/preview_draw.sh）。 */
#include <stdio.h>
#include <string.h>
#include "draw.h"
#include "glcdfont.c"           // 6x8 字型，編譯時由 AMK/QMK 複製過來

static uint8_t *s_fb;

static void px(int x, int y)
{
    if ((unsigned)x < 128 && (unsigned)y < 64) s_fb[(y >> 3) * 128 + x] |= 1u << (y & 7);
}
static void box(int x, int y, int w, int h)
{
    for (int j = y; j < y + h; j++)
        for (int i = x; i < x + w; i++) px(i, j);
}
static void text(int x, int y, const char *s)               // 只能用 ASCII，字型沒有其他符號
{
    for (; *s; s++, x += 6)
        for (int c = 0; c < 6; c++)
            for (int r = 0; r < 8; r++)
                if (font[(*s & 127) * 6 + c] >> r & 1) px(x + c, y + r);
}

// 小一號的字：4x6，每字佔 5 點（原本 5x7，佔 6 點）。只有大寫、數字與 % - : . ；每列 4 點，高位在左
#define SMALL_W 5
static void small(int x, int y, const char *s)
{
    static const uint8_t digit[10][6] = {{6,9,9,9,9,6}, {2,6,2,2,2,7}, {6,9,1,2,4,15}, {14,1,6,1,1,14}, {2,6,10,10,15,2}, {15,8,14,1,1,14}, {6,8,14,9,9,6}, {15,1,2,2,4,4}, {6,9,6,9,9,6}, {6,9,9,7,1,6}};
    static const uint8_t alpha[26][6] = {{6,9,9,15,9,9}, {14,9,14,9,9,14}, {6,9,8,8,9,6}, {14,9,9,9,9,14}, {15,8,14,8,8,15}, {15,8,14,8,8,8}, {6,9,8,11,9,6}, {9,9,15,9,9,9}, {7,2,2,2,2,7},
        {1,1,1,1,9,6}, {9,10,12,12,10,9}, {8,8,8,8,8,15}, {9,15,15,9,9,9}, {9,13,13,11,11,9}, {6,9,9,9,9,6}, {14,9,9,14,8,8}, {6,9,9,9,10,5}, {14,9,9,14,10,9}, {7,8,6,1,1,14}, {7,2,2,2,2,2},
        {9,9,9,9,9,6}, {9,9,9,9,10,4}, {9,9,9,15,15,9}, {9,9,6,6,9,9}, {5,5,5,2,2,2}, {15,1,2,4,8,15}};
    static const uint8_t sign[4][6] = {{13,13,2,4,11,11}, {0,0,14,0,0,0}, {0,4,0,0,4,0}, {0,0,0,0,0,4}};
    for (char last = 0; *s; last = *s++, x += SMALL_W) {
        const char *k = strchr("%-:.", *s);
        if (*s == '%' && last >= '0' && last <= '9') x++;     // % 筆畫多，與數字多隔一點
        const uint8_t *g = *s >= '0' && *s <= '9' ? digit[*s - '0'] : *s >= 'A' && *s <= 'Z' ? alpha[*s - 'A'] : k ? sign[k - "%-:."] : NULL;
        for (int j = 0; g && j < 6; j++)
            for (int i = 0; i < 4; i++)
                if (g[j] >> (3 - i) & 1) px(x + i, y + j);
    }
}

// 0–90 度的 sin * 256
static const uint16_t sin_q[65] = {0,6,13,19,25,31,38,44,50,56,62,68,74,80,86,92,98,104,109,115,121,126,132,137,142,147,152,157,162,167,172,177,181,185,190,194,198,202,206,209,213,216,220,223,226,229,231,234,237,239,241,243,245,247,248,250,251,252,253,254,255,255,256,256,256};
static int isin(int a)
{
    a &= 255;
    if (a < 64)  return sin_q[a];
    if (a < 128) return sin_q[128 - a];
    if (a < 192) return -sin_q[a - 128];
    return -sin_q[256 - a];
}

static int wave_y(uint32_t ms, int x)
{
    const int t = ms / 18;
    return 49 + (isin(x * 2 + t) * 5 + isin(x * 5 - t * 2) * 3) / 512;
}

// 圖案：每列一個 16 位元，最高位在左
static void sprite(int x, int y, const uint16_t *rows, int n, bool flip)
{
    for (int r = 0; r < n; r++)
        for (int c = 0; c < 16; c++)
            if (rows[r] >> (flip ? c : 15 - c) & 1) px(x + c, y + r);
}

// 把圖案的範圍（含內部與外圍 1 點）清空，讓它遮住後面的東西
static void erase(int x, int y, const uint16_t *rows, int n, bool flip)
{
    for (int r = -1; r <= n; r++) {
        int lo = 99, hi = -1;
        for (int k = r - 1; k <= r + 1; k++)
            for (int c = 0; k >= 0 && k < n && c < 16; c++)
                if (rows[k] >> (flip ? c : 15 - c) & 1) { if (c < lo) lo = c; if (c > hi) hi = c; }
        for (int i = x + lo - 1; i <= x + hi + 1; i++)
            if ((unsigned)i < 128 && (unsigned)(y + r) < 64 && y + r > 31) s_fb[((y + r) >> 3) * 128 + i] &= ~(1u << ((y + r) & 7));
    }
}

static void moon(int cx, int cy)
{
    for (int y = -5; y <= 5; y++)
        for (int x = -5; x <= 5; x++)
            if (x * x + y * y <= 27 && (x - 3) * (x - 3) + (y + 2) * (y + 2) > 20) px(cx + x, cy + y);
}

// 太陽：實心圓加八道光芒，光芒長短交替
static void sun(int cx, int cy, uint32_t ms)
{
    static const int8_t dir[8][2] = {{1, 0}, {1, 1}, {0, 1}, {-1, 1}, {-1, 0}, {-1, -1}, {0, -1}, {1, -1}};
    for (int y = -3; y <= 3; y++)
        for (int x = -3; x <= 3; x++)
            if (x * x + y * y <= 12) px(cx + x, cy + y);
    for (int i = 0; i < 8; i++) {
        const int from = i & 1 ? 4 : 5, len = (ms / 600 + i) & 1 ? 2 : 1;
        for (int k = from; k < from + len; k++) px(cx + dir[i][0] * k, cy + dir[i][1] * k);
    }
}

// 海面：day 0=夜晚（月亮、星星），100=白天（太陽、雲、海鷗）；切換時日月從海面升起與落下
static void sea(uint32_t ms, int day)
{
    static const uint16_t boat[15] = {0x0100, 0x0180, 0x01C0, 0x05E0, 0x0DF0, 0x1DF8, 0x3DFC, 0x7DFE, 0x0100, 0x0100, 0xFFFF, 0x8001, 0x7FFE, 0x3FFC, 0x1FF8};
    static const uint16_t fish[5]  = {0x8E00, 0xDF80, 0xFEC0, 0xDF80, 0x8E00};
    static const uint16_t cloud[5] = {0x0700, 0x18B0, 0x2048, 0x4004, 0x7FFC};
    static const uint16_t gull[2][3] = {{0x8800, 0x5000, 0x2000}, {0x0000, 0xD800, 0x2000}};
    static const uint8_t  star[9][2] = {{6, 34}, {19, 38}, {30, 33}, {44, 36}, {58, 33}, {71, 37}, {84, 33}, {95, 39}, {122, 42}};

    if (day < 50) {
        for (int i = 0; i < 9; i++)
            if ((ms / 350 + i * 5) % 9) px(star[i][0], star[i][1]);
        moon(112, 38 + day * 40 / 100);
    } else {
        // 由後到前：太陽、海鷗、雲。前面的會遮住後面的，周圍留 1 點空隙；雲的中間不透明
        sun(112, 39 + (100 - day) * 40 / 100, ms);
        for (int i = 0; i < 2; i++) {
            const uint16_t *g = gull[(ms / 280 + i) & 1];
            const int x = (int)((ms / 90 + i * 9) % 200) - 12, y = 34 + i * 3 + isin(ms / 25 + i * 60) / 200;
            erase(x, y, g, 3, false);
            sprite(x, y, g, 3, false);
        }
        for (int i = 0; i < 2; i++) {
            const int x = 127 - (int)((ms / 260 + i * 74) % 148), y = 32 + i * 3;
            erase(x, y, cloud, 5, i);
            sprite(x, y, cloud, 5, i);
        }
    }

    for (int x = 0; x < 128; x++) {
        const int y = wave_y(ms, x);
        for (int k = y; k < 64; k++) s_fb[(k >> 3) * 128 + x] &= ~(1u << (k & 7));          // 海面遮住落下的日月
        px(x, y);
        for (int k = y + 1; k < 64; k++)
            if ((x + k) & 1 && (k < y + 4 || !(k & 1))) px(x, k);
    }

    const int f = ms / 45 % 230;                                // 每約 10 秒跳一次
    if (f < 32 && day < 50) {                                   // 白天沒有魚
        const int fx = 88 - f, fy = 50 - isin(f * 4) * 13 / 256;
        sprite(fx, fy, fish, 5, true);
    }

    const int p = ms / 110 % 176, bx = 3 + (p < 88 ? p : 176 - p), by = wave_y(ms, bx + 8) - 13;
    if (day >= 50) erase(bx, by, boat, 10, p >= 88);            // 船帆遮住雲和海鷗
    for (int r = 10; r < 15; r++)                               // 船身蓋住後面的海浪
        for (int c = 0; c < 16; c++) {
            const int x = bx + c, y = by + r;
            if (boat[r] >> (15 - c) & 1 && y < 64 && y >= 0) s_fb[(y >> 3) * 128 + x] &= ~(1u << (y & 7));
        }
    sprite(bx, by, boat, 15, p >= 88);
}

// 按鍵水花：水珠往兩側拋出再落下，位置對應按鍵的欄
static void splashes(const draw_info_t *in)
{
    static const int8_t vx[6] = {-9, -5, -2, 2, 5, 9}, vy[6] = {26, 36, 42, 42, 36, 26};
    for (int i = 0; i < 8; i++) {
        const int t = in->splash_age[i];
        if (in->splash_col[i] < 0 || t >= 700) continue;
        const int x0 = 10 + in->splash_col[i] * 12, y0 = wave_y(in->ms, x0);
        for (int k = 0; k < 6; k++) {
            const int x = x0 + vx[k] * t / 500, y = y0 - vy[k] * t / 1000 + 62 * t / 1000 * t / 1000;
            if (y <= y0 && y > 31) box(x, y, t < 350 ? 2 : 1, 1);
        }
    }
}

// 一列用量：名稱、兩端圓的長條、百分比。不做動畫
#define BAR_X 39
#define BAR_W 29
#define BAR_H 6
static void usage(int y, const char *name, int pct)
{
    char b[8];
    small(5, y, name);
    if (pct > 100) pct = 100;
    const int w = pct <= 0 ? 0 : 1 + pct * (BAR_W - 3) / 100, top = y + (6 - BAR_H) / 2;
    for (int r = 0; r < BAR_H; r++) {
        const int e = r < BAR_H - 1 - r ? r : BAR_H - 1 - r, in = e == 0 ? 2 : e == 1 ? 1 : 0;       // 這一列兩端往內縮幾點
        for (int i = in; i < BAR_W - in; i++) {
            const bool edge = e == 0 || i == in || i == BAR_W - 1 - in;
            if (edge || i <= w) px(BAR_X + i, top + r);
        }
    }
    if (pct < 0) snprintf(b, sizeof(b), "--");
    else snprintf(b, sizeof(b), "%d%%", pct);
    small(91 - SMALL_W * (int)strlen(b) - (pct >= 0), y, b);
}

static const uint8_t thermometer[5] = {0x00, 0x60, 0x7F, 0x60, 0x15}, drop[5] = {0x30, 0x4C, 0x43, 0x4C, 0x30};
static void climate_icon(int x, int y, const uint8_t icon[5])
{
    for (int c = 0; c < 5; c++)
        for (int r = 0; r < 8; r++)
            if (icon[c] >> r & 1) px(x + c, y + r);
}

static void degree(int x, int y)                                // 度數的小圈
{
    px(x + 1, y); px(x, y + 1); px(x + 2, y + 1); px(x + 1, y + 2);
}

// 溫度計或水滴圖示加上數值
static void climate(int x, int y, const uint8_t icon[5], int v, bool percent)
{
    char b[8];
    climate_icon(x, y - 1, icon);
    if (v < 0) snprintf(b, sizeof(b), "--");
    else snprintf(b, sizeof(b), "%d%s", percent && v >= 100 ? 100 : v % 100, percent && (v < 100 || x < 100) ? "%" : "");      // 熱點頁少 4 點，100 後面放不下 %
    small(x + 8, y, b);
    if (v >= 0 && !percent) degree(x + 8 + SMALL_W * (int)strlen(b), y);
}

// 七段數字，w x h 點、筆畫 2 點粗；可以有 : 與 -。回傳下一個字的位置
static int big(int x, int y, const char *s, int w, int h)
{
    static const uint8_t on[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};     // 位元 0–6＝上、右上、右下、下、左下、左上、中
    const int k = 2, g = (h - k) / 2, low = h - g - 1 - k / 2;
    for (; *s; s++) {
        if (*s == ':') { box(x + 1, y + h / 3 - 1, k, k); box(x + 1, y + h * 2 / 3, k, k); x += k + 4; continue; }
        const uint8_t m = *s >= '0' && *s <= '9' ? on[*s - '0'] : *s == '-' ? 0x40 : 0;
        if (m & 0x01) box(x + 1, y, w - 2, k);
        if (m & 0x02) box(x + w - k, y + 1, k, g + k / 2);
        if (m & 0x04) box(x + w - k, y + g + k / 2, k, low);
        if (m & 0x08) box(x + 1, y + h - k, w - 2, k);
        if (m & 0x10) box(x, y + g + k / 2, k, low);
        if (m & 0x20) box(x, y + 1, k, g + k / 2);
        if (m & 0x40) box(x + 1, y + g, w - 2, k);
        x += w + 2;
    }
    return x;
}

static void wifi_icon(int x, int y, const draw_info_t *in)
{
    const int bars = !in->connected ? 0 : in->rssi > -55 ? 4 : in->rssi > -65 ? 3 : in->rssi > -75 ? 2 : 1;
    for (int i = 0; i < 4; i++) box(x + i * 3, y + (i < bars ? 6 - i * 2 : 7), 2, i < bars ? 2 + i * 2 : 1);
}

// 開機後還沒收過用量：大時間在左，日期與秒在下面，溫濕度放大在右
static void big_clock(const draw_info_t *in, const char *date, const char *hms)
{
    char b[12];
    snprintf(b, sizeof(b), "%.5s", hms);
    big(4, 3, b, 11, 19);
    small(4, 25, date);
    small(54, 25, hms + 6);
    for (int y = 3; y < 31; y += 2) px(70, y);
    climate_icon(77, 5, thermometer);
    if (in->temp < 0) big(85, 3, "--", 7, 12);
    else { snprintf(b, sizeof(b), "%d", in->temp % 100); degree(big(85, 3, b, 7, 12), 3); }
    climate_icon(77, 21, drop);
    if (in->hum < 0) big(85, 19, "--", 7, 12);
    else { snprintf(b, sizeof(b), "%d", in->hum > 100 ? 100 : in->hum); small(big(85, 19, b, 7, 12), 25, "%"); }
}

void draw_frame(uint8_t *fb, const draw_info_t *in)
{
    static const char wd[7][4] = {"SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"};
    char b[48], d[24];
    s_fb = fb;
    memset(fb, 0, 1024);
    sea(in->ms, in->day);
    splashes(in);

    if (in->setup) {
        text(4, 4, in->pass ? SETUP_SSID : "WIFI HOTSPOT:");    // 三列：熱點名稱、密碼、網址。不寫 PASS:
        text(4, 14, in->pass ? in->pass : SETUP_SSID);
        text(4, 24, "192.168.4.1");
        climate(103, 15, thermometer, in->temp, false);         // 不需要網路的資訊不能被熱點資訊蓋住
        climate(103, 25, drop, in->hum, true);
        return;
    }
    if (in->synced) {
        const struct tm *t = &in->tm;
        snprintf(d, sizeof(d), "%02d-%02d %s", (t->tm_mon + 1) % 100, t->tm_mday % 100, wd[t->tm_wday % 7]);
        snprintf(b, sizeof(b), "%02d:%02d:%02d", t->tm_hour % 100, t->tm_min % 100, t->tm_sec % 100);
        if (!in->usage_n && !in->ip) { wifi_icon(113, 3, in); big_clock(in, d, b); return; }
        small(5, 4, d);
        small(62, 4, b);
    } else {
        small(5, 4, in->connected ? "SYNCING TIME" : "CONNECTING WIFI");
    }
    wifi_icon(113, 3, in);
    for (int x = 4; x < 124; x += 2) px(x, 12);                 // 虛線分隔
    box(95, 15, 1, 15);
    climate(99, 15, thermometer, in->temp, false);
    climate(99, 24, drop, in->hum, true);
    if (in->ip) {                                               // 畫法以 work/crescent_preview/ippage.py 的 new() 為準；IP 最長 15 個字，到第 79 欄
        small(5, 15, "WEB ADDRESS");
        small(5, 24, in->ip);
        return;
    }
    for (int i = 0; i < in->usage_n && i < 2; i++) usage(15 + i * 9, in->usage[i].name, in->usage[i].pct);
}
