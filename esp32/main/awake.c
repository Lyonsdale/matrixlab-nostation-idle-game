/**
 * 持續喚醒：開啟時每隔一段時間替鍵盤按一下「喚醒」鍵（HID System Wake Up），讓電腦以為有人在用。
 * 預設關閉、只放在記憶體，斷電就恢復關閉。只有開與關兩種狀態，開的時候可以有期限；最後一次操作算數：
 *   按鍵  按一下＝開關對調；打開的沒有期限，關掉時先前的期限一併取消
 *   API   開一段時間或關；沒指定多久就是 CONFIG_NOSTATION_AWAKE_TTL 秒，電腦上的小程式會定時續
 * 封包格式見 docs/remote-keys.md 的 'P'、'p'。
 * awake_set 由網頁的工作呼叫，按鍵與到期由 link 的工作處理，所以狀態用鎖保護。
 */
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "sdkconfig.h"
#include "app.h"

#define KEY_WAKE   0x00A7
#define T_RESEND   200                  // 沒收到回覆，隔多久用同一序號重送
#define T_HOLD     50                   // 按下後至少多久才放開
#define T_GIVE_UP  1000                 // 一直沒回覆就放棄；鍵盤自己也會在 1 秒後放開
#define T_FADE     1500                 // 畫面日夜切換的時間

static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
static volatile bool     s_on, s_kick, s_expired;
static volatile uint32_t s_count, s_changed, s_from, s_for;     // 開啟的起點與長度（毫秒），長度 0＝沒有期限；最長 1440 分鐘，32 位元夠用
static enum { IDLE, PRESS, RELEASE } s_step;
static uint8_t  s_seq;
static uint32_t s_last, s_begun, s_sent;

static uint32_t now_ms(void) { return esp_timer_get_time() / 1000; }

static void change(bool on)             // 呼叫前要先鎖住
{
    if (on == s_on) return;
    s_changed = now_ms() | 1;
    s_on = on;
    s_kick = on;                        // 打開時立刻送第一次
}

static void set(bool on, uint32_t secs) // 呼叫前要先鎖住
{
    s_from = now_ms();                  // 已經開著時就是換成新的期限
    s_for  = on ? secs * 1000 : 0;
    s_expired = false;
    change(on);
}

void awake_set(bool on, uint32_t secs)
{
    portENTER_CRITICAL(&s_mux);
    set(on, secs);
    portEXIT_CRITICAL(&s_mux);
}

void awake_toggle(void)
{
    portENTER_CRITICAL(&s_mux);
    set(!s_on, 0);
    portEXIT_CRITICAL(&s_mux);
}

bool awake_on(void)      { return s_on; }
bool awake_expired(void) { return s_expired; }
int  awake_left(void)
{
    portENTER_CRITICAL(&s_mux);
    const bool on = s_on;
    const uint32_t t = now_ms() - s_from, len = s_for;
    portEXIT_CRITICAL(&s_mux);
    return !on ? 0 : !len ? -1 : t >= len ? 0 : (int)((len - t + 999) / 1000);
}
uint32_t awake_count(void) { return s_count; }

int awake_day(void)
{
    const uint32_t t = now_ms() - s_changed;
    const int p = !s_changed || t >= T_FADE ? 100 : t * 100 / T_FADE;
    return s_on ? p : 100 - p;
}

static void begin(int step, uint32_t now, uint32_t delay)
{
    s_step  = step;
    s_seq++;
    s_begun = now;
    s_sent  = now - T_RESEND + delay;
}

// 有封包要送時填好 14 bytes 並回傳 true
bool awake_poll(bool ready, uint8_t b[AWAKE_PACKET])
{
    portENTER_CRITICAL(&s_mux);
    const uint32_t now = now_ms();
    if (s_on && s_for && now - s_from >= s_for) {
        s_expired = true;
        change(false);
    }
    portEXIT_CRITICAL(&s_mux);
    if (!ready) { s_step = IDLE; return false; }
    if (s_step == IDLE) {
        if (!s_on || (!s_kick && now - s_last < CONFIG_NOSTATION_AWAKE_S * 1000)) return false;
        s_kick = false;
        s_last = now;
        begin(PRESS, now, 0);
    }
    if (now - s_begun > T_GIVE_UP) { s_step = IDLE; return false; }
    if ((int32_t)(now - s_sent) < T_RESEND) return false;
    s_sent = now;
    for (int i = 0; i < AWAKE_PACKET; i++) b[i] = 0;
    b[0] = s_seq;
    if (s_step == PRESS) { b[2] = KEY_WAKE & 255; b[3] = KEY_WAKE >> 8; }
    return true;
}

void awake_reply(const uint8_t *b, size_t n)
{
    if (n != 3 || !(b[0] & 2) || b[1] != s_seq) return;
    if (s_step == PRESS) begin(RELEASE, now_ms(), T_HOLD);
    else if (s_step == RELEASE) { s_step = IDLE; s_count++; }
}
