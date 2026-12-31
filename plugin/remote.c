/**
 * 讓 ESP32 按鍵（遙控）。格式見 link.h 的 'P'、'p'。
 * ESP32 每次送「目前按住哪些鍵」的完整狀態，這裡比較前後差異，再呼叫原廠的按下／放開。
 * 沒有開關，也不限制能按哪些鍵：官方網頁能設定的鍵碼都收，包含換層、巨集、燈光、進刷機模式（0x7C00）
 * 。只保留避免出錯的處理：
 *   - 超過 1 秒沒收到 ESP32 的狀態或連線中斷時，全部放開，不會有鍵卡住
 *   - 原廠的送鍵佇列滿了會直接覆蓋，所以要先看剩餘空間
 */
#include <string.h>
#include "link.h"
#include "stock.h"

#define T_LOST   1000                           // 多久沒收到狀態就全部放開
#define T_STALL  1000                           // 電腦多久不收（例如睡眠）就丟棄排隊中的，避免喚醒後才打出來
#define T_STEP   5                              // 兩個狀態之間至少隔多久
#define ROOM     512                            // 原廠佇列（2048 bytes）超過這個用量就先等
#define QLEN     16

typedef struct { uint16_t mods, key[REMOTE_KEYS]; } keys_t;
static keys_t   cur, q[QLEN];
static uint8_t  head, num, seq;
static bool     have_seq, dirty;
static uint32_t t_rx, t_step, t_wait;

static void press(uint16_t k, bool down)
{
    if (k < 0x100) (down ? stock_key_down : stock_key_up)(k);
    else (down ? stock_code_down : stock_code_up)(k);           // 組合鍵與鍵盤內部功能
}

static bool has(const keys_t *s, uint16_t k)
{
    for (int i = 0; i < REMOTE_KEYS; i++) if (s->key[i] == k) return true;
    return false;
}

static bool holding(void)
{
    static const keys_t none;
    return memcmp(&cur, &none, sizeof(cur)) != 0;
}

// 先放開再按下：修飾鍵在一般鍵之前按、之後放
static void apply(const keys_t *n)
{
    for (int i = 0; i < REMOTE_KEYS; i++) if (cur.key[i] && !has(n, cur.key[i])) press(cur.key[i], false);
    for (int i = 0; i < 8; i++) if (cur.mods & ~n->mods & 1 << i) stock_key_up(0xE0 + i);
    for (int i = 0; i < 8; i++) if (n->mods & ~cur.mods & 1 << i) stock_key_down(0xE0 + i);
    for (int i = 0; i < REMOTE_KEYS; i++) if (n->key[i] && !has(&cur, n->key[i])) press(n->key[i], true);
    cur   = *n;
    dirty = true;                               // 狀態或空位變了，補送一次回覆
}

static void release_all(void)
{
    static const keys_t none;
    num = 0;
    if (holding()) apply(&none);
}

void remote_packet(const uint8_t *b, uint16_t n)
{
    if (n != REMOTE_LEN) return;
    dirty = true;                               // 一定回覆，讓 ESP32 知道收下沒有
    keys_t s = {.mods = b[1]};
    for (int i = 0; i < REMOTE_KEYS; i++) {
        const uint16_t k = b[2 + 2 * i] | b[3 + 2 * i] << 8;
        if (!has(&s, k)) s.key[i] = k;
    }
    if (!have_seq || b[0] != seq) {
        if (num == QLEN) return;                // 滿了：不收，ESP32 依回覆重送
        if (!num) t_wait = stock_millis();
        q[(head + num++) % QLEN] = s;
        seq      = b[0];
        have_seq = true;
    }
    t_rx = stock_millis();                      // 序號相同＝仍按住，只延長時間
}

bool remote_reply(uint8_t b[REMOTE_REPLY])
{
    if (!dirty) return false;
    b[0] = holding() | have_seq << 1;
    b[1] = seq;
    b[2] = QLEN - num;
    return true;
}

void remote_replied(void) { dirty = false; }

void remote_link_down(void)
{
    release_all();
    have_seq = false;
}

void remote_task(void)
{
    const uint32_t now = stock_millis();
    if ((num || holding()) && now - t_rx > T_LOST) release_all();
    if (!num || now - t_step < T_STEP) return;
    if (stock_report_used(STOCK_REPORTS) > ROOM) {
        if (now - t_wait > T_STALL) release_all();
        return;
    }
    apply(&q[head]);
    head   = (head + 1) % QLEN;
    num--;
    t_step = t_wait = now;
}
