/**
 * 螢幕對比的試驗（docs/lessons.md）：電腦用 /api/oled 指定「對比」與「測試圖案」，用眼睛比亮的點數不同時的亮度落差。
 * 只在有人要求時作用；超過指定的時間沒續（最多 10 秒）就回到平常的畫面與原廠的對比。0.5.3 起可以要求到 0xFF（高於原廠的 0xCF），鍵盤端不設上限。
 */
#include <string.h>
#include "esp_timer.h"
#include "app.h"

static volatile int64_t s_until;
static volatile uint8_t s_contrast = OLED_CONTRAST_STOCK, s_label, s_mode;
static volatile int8_t  s_fill = -1;

void oled_set(int contrast, int fill, int label, int hold_ms, int mode)
{
    s_mode = mode == 1 || mode == 2 ? mode : 0;
    s_contrast = contrast < 0 ? 0 : contrast > OLED_CONTRAST_MAX ? OLED_CONTRAST_MAX : contrast;
    s_fill  = fill < 0 ? -1 : fill > OLED_FILL_MAX ? OLED_FILL_MAX : fill;
    s_label = label < 0 ? 0 : label > 9 ? 9 : label;
    s_until = esp_timer_get_time() + (int64_t)(hold_ms < 100 ? 100 : hold_ms > 10000 ? 10000 : hold_ms) * 1000;
}

static bool active(void) { return esp_timer_get_time() < s_until; }
uint8_t oled_contrast(void) { return active() ? s_contrast : OLED_CONTRAST_STOCK; }

static void fill(uint8_t *fb, int x, int y, int w, int h)
{
    for (int j = y; j < y + h; j++)
        for (int i = x; i < x + w; i++)
            if (i >= 0 && i < 128 && j >= 0 && j < 56) fb[(j >> 3) * 128 + i] |= 1 << (j & 7);
}

// 兩種畫面共用左邊的方塊、數字與橫條（共約 1190 點，和平常的遊戲畫面差不多），只差右邊填滿幾欄；眼睛比的是左邊那個方塊
bool oled_pattern(uint8_t *fb)
{
    static const uint16_t DIGIT[10] = {075557, 022222, 071747, 071717, 055711, 074717, 074757, 071111, 075757, 075717};     // 3x5，八進位每位一列
    if (!active() || s_fill < 0) return false;
    memset(fb, 0, 1024);
    if (s_mode) {                               // 上下兩半各一個一樣的方塊（24x24），其中一半的右邊填滿 fill 欄：同一張畫面裡直接比兩個方塊
        fill(fb, 4, 2, 24, 24);
        fill(fb, 4, 30, 24, 24);
        fill(fb, 128 - s_fill, s_mode == 1 ? 2 : 30, s_fill, 24);
        return true;
    }
    fill(fb, 4, 4, 24, 24);
    const uint16_t d = DIGIT[s_label];
    for (int r = 0; r < 5; r++)
        for (int c = 0; c < 3; c++)
            if (d >> ((4 - r) * 3 + (2 - c)) & 1) fill(fb, 36 + c * 4, 6 + r * 4, 4, 4);
    fill(fb, 4, 36, 52, 8);
    const int f = s_fill > 72 ? 72 : s_fill;
    fill(fb, 128 - f, 0, f, 56);
    return true;
}

int oled_lit(const uint8_t *fb)                 // 第 0–55 列亮的點數（看得到的範圍，共 7168 點）
{
    int n = 0;
    for (int i = 0; i < 7 * 128; i++) n += __builtin_popcount(fb[i]);
    return n;
}
