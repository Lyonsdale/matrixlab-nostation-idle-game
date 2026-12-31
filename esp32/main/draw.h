#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <time.h>
#define SETUP_SSID "Matrix Nostation"       // 設定熱點的名稱（net.c 與畫面共用）；一行最多 16 個 ASCII 字
_Static_assert(sizeof(SETUP_SSID) - 1 <= 16, "hotspot name too long for the screen");
// 畫面 128x64，每 byte 直向 8 點、最低位在上。看得到的內容只放第 0–55 行，背景畫滿 64 行
typedef struct {
    uint32_t  ms;               // 動畫時間
    bool      synced;           // 時間已校正
    struct tm tm;
    bool      connected, setup; // 已連上 WiFi／畫設定熱點的資訊（要不要畫由 link.c 決定，不是只要開著熱點就畫）
    const char *pass;           // 熱點密碼；不是 NULL 就顯示在設定熱點的畫面上
    int       rssi;
    int       temp, hum;        // 攝氏與相對濕度，-1=未知
    int       usage_n;          // 有幾列用量（0–2），由上到下；0＝開機後還沒收過，換成大時間的布局
    struct { const char *name; int pct; } usage[2];     // 名稱最多 6 個字，只有大寫、數字與 % - : . ；百分比 -1=未知
    const char *ip;             // 不是 NULL 就在用量那兩列的位置顯示網頁位址（剛連上 WiFi 與換到時鐘頁時）
    uint8_t   day;              // 0=夜晚到 100=白天，中間是切換過程
    int8_t    splash_col[8];    // 按鍵水花：欄 0–9，-1=沒有
    uint16_t  splash_age[8];    // 按下後的毫秒數
} draw_info_t;
void draw_frame(uint8_t *fb, const draw_info_t *in);
