/**
 * 鍵盤送來的按鍵狀態。只有位置（列、欄），沒有鍵碼；只放在記憶體，不記錄、不從網路提供是哪些鍵。
 * 要讓 ESP32 對按鍵做事，就加在 on_key()。所有函式都在 link 的工作中執行，不需要鎖。
 */
#include <string.h>
#include "esp_timer.h"
#include "app.h"
#include "game.h"

static uint16_t s_rows[KEY_ROWS];
static volatile uint32_t s_presses;
static struct { int8_t col; int64_t at; } s_splash[KEY_SPLASHES];
static uint8_t s_next;

#define TIMER_COL 8                         // 計時器的三顆鍵：右邊數來第二欄，由上到下＝增加、主鍵、減少
#define AWAKE_ROW 0                         // 持續喚醒的鍵：最上排、左邊數來第二顆
#define AWAKE_COL 1

static void on_key(int row, int col, bool down)
{
    if (row == AWAKE_ROW && col == AWAKE_COL && down && link_screen_on()) awake_toggle();       // 螢幕上是我們的畫面時才算
    // 遊戲畫面不在螢幕上時不理會「按下」；「放開」一律要送：按著鍵換頁的話，沒收到放開會被當成一直按著（主鍵長按＝停止計時）
    if (col == TIMER_COL && row < 3 && (!down || link_game_on())) game_timer_key(row, down, esp_timer_get_time() / 1e6);
    if (row == 2 && col >= 1 && col <= game_skills() && !down) game_release(col - 1);          // 招式鍵按住會連發，放開同樣一律要送
    if (!down) return;
    s_presses++;
    s_splash[s_next].col = col;                                 // 海面濺起水花
    s_splash[s_next].at  = esp_timer_get_time();
    s_next = (s_next + 1) % KEY_SPLASHES;
    // 掛機打怪畫面的小招：最下排由左到右第 2–8 顆＝冰刺、火球、閃電、月牙波、大劍、地面打開、光弓；同一顆連按兩下放大招。畫面不在螢幕上時不算，免得切回來時一次放出一堆
    if (row == 2 && col >= 1 && col <= game_skills() && link_game_on()) game_key(col - 1);      // 第 2 顆起一顆一招，有幾招由遊戲決定（加招不必改這裡）
}

void keys_update(const uint16_t rows[KEY_ROWS])
{
    for (int r = 0; r < KEY_ROWS; r++) {
        const uint16_t now = rows[r] & 0x3FF, diff = now ^ s_rows[r];
        s_rows[r] = now;
        for (int c = 0; c < KEY_COLS; c++)
            if (diff >> c & 1) on_key(r, c, now >> c & 1);
    }
}

void keys_release_all(void)
{
    static const uint16_t none[KEY_ROWS];
    keys_update(none);
}

uint32_t keys_presses(void) { return s_presses; }

int keys_held(void)
{
    int n = 0;
    for (int r = 0; r < KEY_ROWS; r++) n += __builtin_popcount(s_rows[r]);
    return n;
}

void keys_splashes(int8_t col[KEY_SPLASHES], uint16_t age[KEY_SPLASHES])
{
    const int64_t now = esp_timer_get_time();
    for (int i = 0; i < KEY_SPLASHES; i++) {
        const int64_t ms = (now - s_splash[i].at) / 1000;
        col[i] = s_splash[i].at && ms < 1000 ? s_splash[i].col : -1;
        age[i] = ms < 1000 ? ms : 1000;
    }
}
