/** 以 A11/A12 的 USB 連上 ESP32，收畫面與時間。USB 主機程式與試用版相同（keyboards/nostation/usbh_cdc.h）。 */
#include "usbh_cdc.h"
#include "link.h"
#include "stock.h"

#define T_START   3000                          // 等原廠開機完成
#define T_ALIVE   2000                          // 多久沒收到畫面算失聯
#define T_RTC     3600000u                      // 對時間隔，避免太常寫時鐘晶片
#define T_CLOCK   10000                         // 多久把時鐘晶片的時間送給 ESP32 一次
#define MAX_BODY  1024
#define PKTS      4                             // 每圈最多收幾個 USB 封包，避免拖慢按鍵掃描

enum { L_WAIT, L_SETTLE, L_FORCE, L_CONNECT, L_DEBOUNCE, L_RESET, L_ENABLE, L_RECOVER, L_SETUP, L_UP, L_PAUSE, L_OFF };

static uint8_t  ph, fails;
static uint32_t t_ph, t_frame, t_rtc, t_req;
static bool     have_frame, fresh, rtc_done, waiting;
static uint8_t  want_contrast = STOCK_CONTRAST;  // ESP32 用 'B' 指定的螢幕對比
static uint32_t t_contrast;
static uint8_t  req_page, frame_page;           // 最近一次要畫面時的頁碼、手上這張畫面是給哪一頁的
static uint8_t  body[MAX_BODY], frame[1024];
static uint8_t  st, type;
static uint16_t need, pos, crc, rxcrc;

static void go(uint8_t p) { ph = p; t_ph = stock_millis(); }

static uint16_t crc16(uint16_t c, uint8_t b)
{
    c ^= (uint16_t)b << 8;
    for (int i = 0; i < 8; i++) c = c & 0x8000 ? c << 1 ^ 0x1021 : c << 1;
    return c;
}

// 內容：年 月 日 星期(1=一..7=日) 時 分 秒。交給原廠自己的「設定時間」指令，並先檢查合理範圍
static void set_time(const uint8_t *b, uint16_t n)
{
    if (n != 8) return;
    const uint16_t y = b[0] << 8 | b[1];
    if (y < 2024 || y > 2099 || b[2] < 1 || b[2] > 12 || b[3] < 1 || b[3] > 31 || b[4] < 1 || b[4] > 7 || b[5] > 23 || b[6] > 59 || b[7] > 59) return;
    if (rtc_done && stock_millis() - t_rtc < T_RTC) return;
    uint8_t p[32] = {0xFD, 0x37, b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]};
    stock_protocol(p, sizeof(p));
    if (p[2] == 0xAA) {
        rtc_done = true;
        t_rtc    = stock_millis();
    }
}

static void on_packet(void)
{
    if (type == 'F' && need == 1024) {
        memcpy(frame, body, 1024);
        fresh = have_frame = true;
        frame_page = req_page;
        waiting = false;
        t_frame = stock_millis();
    } else if (type == 'T') {
        set_time(body, need);
    } else if (type == 'P') {
        remote_packet(body, need);
    } else if (type == 'B' && need == 1) {
        want_contrast = body[0];
        t_contrast = stock_millis();
    }
}

// 逐 byte 解析；中間夾雜的文字會被略過
static void on_byte(uint8_t c)
{
    switch (st) {
    case 0: st = c == 0xA5; break;
    case 1: st = c == 0x5A ? 2 : c == 0xA5; break;
    case 2: type = c; crc = crc16(0xFFFF, c); st = 3; break;
    case 3: need = c; crc = crc16(crc, c); st = 4; break;
    case 4:
        need |= c << 8;
        crc = crc16(crc, c);
        pos = 0;
        st  = need > MAX_BODY ? 0 : need ? 5 : 6;
        break;
    case 5:
        body[pos++] = c;
        crc = crc16(crc, c);
        if (pos == need) st = 6;
        break;
    case 6: rxcrc = c; st = 7; break;
    case 7:
        st = 0;
        if ((rxcrc | c << 8) == crc) on_packet();
        break;
    }
}

static void pump(void)
{
    static uint8_t p[64];
    for (uint32_t k = 0; k < PKTS; k++) {
        uint32_t n = 0;
        const uint8_t x = transact(lk.ep_in, 2, in_pid, true, p, sizeof(p), &n, 0);
        if (x == X_TOGGLE) continue;            // 這包被丟棄，CRC 會擋掉不完整的封包
        if (x != X_OK) return;
        in_pid = in_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
        for (uint32_t i = 0; i < n; i++) on_byte(p[i]);
    }
}

static void failed(void)
{
    st = 0;
    waiting = false;
    go(++fails % 8 ? L_CONNECT : L_PAUSE);      // 連續失敗就休息一下再試
}

void link_task(void)
{
    const uint32_t el = stock_millis() - t_ph;
    switch (ph) {
    case L_WAIT:
        if (el < T_START) break;
        go(core_reset() ? L_SETTLE : L_OFF);
        break;
    case L_SETTLE:                              // 重置後要先等，太早設定會被忽略
        if (el < 100) break;
        force_host();
        go(L_FORCE);
        break;
    case L_FORCE:
        if (el < 60) break;
        if (!(FS->GINTSTS & USB_OTG_GINTSTS_CMOD)) { if (el > 500) go(L_OFF); break; }
        go(host_start() ? L_CONNECT : L_OFF);
        break;
    case L_CONNECT:
        if (FS_HPRT & USB_OTG_HPRT_PCSTS) go(L_DEBOUNCE);
        break;
    case L_DEBOUNCE:
        if (!(FS_HPRT & USB_OTG_HPRT_PCSTS)) { go(L_CONNECT); break; }
        if (el < 100) break;
        hprt_modify(0, USB_OTG_HPRT_PRST);
        go(L_RESET);
        break;
    case L_RESET:
        if (el < 60) break;
        hprt_modify(USB_OTG_HPRT_PRST, 0);
        go(L_ENABLE);
        break;
    case L_ENABLE:
        if (FS_HPRT & USB_OTG_HPRT_PENA) {
            if ((FS_HPRT >> 17 & 3) != 1) { failed(); break; }
            FS_HOST->HCFG = USB_OTG_HCFG_FSLSPCS_0;
            FS_HOST->HFIR = 48000;
            hprt_modify(0, USB_OTG_HPRT_PENCHNG | USB_OTG_HPRT_PCDET);
            go(L_RECOVER);
        } else if (el > 200) failed();
        break;
    case L_RECOVER:
        if (el < 50) break;
        go(L_SETUP);
        break;
    case L_SETUP:
        if (setup_device()) { fails = 0; st = 0; waiting = false; go(L_UP); }
        else failed();
        break;
    case L_UP:
        if (!port_up()) { failed(); break; }
        pump();
        break;
    case L_PAUSE:
        if (el > 5000) go(L_CONNECT);
        break;
    default:
        break;                                  // L_OFF：USB 核心沒有啟動，只用備用畫面
    }
}

const uint8_t *link_take_frame(uint8_t page)
{
    if (!fresh) return 0;
    fresh = false;
    return frame_page == page ? frame : 0;
}

bool    link_ever(void) { return have_frame; }
bool    link_alive(void) { return have_frame && stock_millis() - t_frame < T_ALIVE; }
uint8_t link_contrast(void) { return ph == L_UP && link_alive() && stock_millis() - t_contrast < T_ALIVE ? want_contrast : STOCK_CONTRAST; }
uint8_t link_state(void) { return ph == L_UP ? 2 : ph > L_FORCE && ph < L_PAUSE ? 1 : 0; }

// 送一個封包（內容最多 16 bytes）。成功代表 ESP32 的 USB 已收下
static bool send(uint8_t t, const uint8_t *b, uint8_t len)
{
    static uint8_t p[7 + 16];
    p[0] = 0xA5; p[1] = 0x5A; p[2] = t; p[3] = len; p[4] = 0;
    memcpy(p + 5, b, len);
    uint16_t c = 0xFFFF;
    for (int i = 2; i < 5 + len; i++) c = crc16(c, p[i]);
    p[5 + len] = c;
    p[6 + len] = c >> 8;
    uint32_t n;
    if (transact(lk.ep_out, 2, out_pid, false, p, 7 + len, &n, 1000) != X_OK) return false;
    out_pid = out_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
    return true;
}

void link_request_frame(uint8_t page)
{
    if (ph != L_UP || (waiting && stock_millis() - t_req < 300)) return;      // 已要過、還沒收到
    const uint8_t temp = STOCK_TEMP, hum = STOCK_HUM;
    const bool known = !(temp == 16 && hum == 33);              // 原廠的初值，代表還沒讀到感測器
    const uint8_t b[4] = {known ? temp : 255, known ? hum : 255, page, plugin_contrast()};
    if (!send('R', b, 4)) return;
    waiting  = true;
    req_page = page;
    t_req    = stock_millis();
}

/**
 * 每圈比較一次按鍵狀態，有變化就排進佇列，讓快速按放也不會漏。送不出去就留著下一圈再送。
 * 佇列滿時改寫最後一筆：中間過程可能少一段，但最後的狀態一定正確，不會有按鍵卡住。
 */
#define KEYQ 16
void link_keys(void)
{
    static uint16_t q[KEYQ][STOCK_ROWS], last[STOCK_ROWS];
    static uint8_t head, num;
    static bool up;
    uint16_t cur[STOCK_ROWS];
    for (int r = 0; r < STOCK_ROWS; r++) cur[r] = STOCK_KEYS[r] & 0x3FF;

    if (ph != L_UP) {
        up = false;
        return;
    }
    const bool fresh_link = !up;
    if (fresh_link) head = num = 0;                             // 剛連上：只送目前狀態，離線期間的按鍵不補送
    up = true;
    if (fresh_link || memcmp(cur, last, sizeof(cur))) {
        if (num == KEYQ) num--;
        memcpy(q[(head + num++) % KEYQ], cur, sizeof(cur));
        memcpy(last, cur, sizeof(cur));
    }
    if (num && send('K', (const uint8_t *)q[head], sizeof(cur))) {
        head = (head + 1) % KEYQ;
        num--;
    }
}

// 睡眠與開機狀態：有變化才送，剛連上時也送一次；送不出去就下一圈再送。「開機後第一次」那一位元在成功送出一次之後就不再帶
void link_status(void)
{
    static uint8_t last;
    static bool up, told;
    if (ph != L_UP) {
        up = false;
        return;
    }
    const uint8_t now = (STOCK_ASLEEP ? 1 : 0) | (told ? 0 : 2);
    if (up && now == last) return;
    if (!send('S', &now, 1)) return;
    last = now & 1;
    up = told = true;
}

// 讀時鐘晶片（RTC8563）的 7 個暫存器送給 ESP32。時鐘沒有備用電源，斷過電就無效：秒的最高位元（VL）會是 1，寫入時間後才清掉。
// 原廠的讀取函式會丟掉這個位元，所以直接讀暫存器。正常約 0.3 ms；逾時設短一點，晶片沒回應時不拖慢按鍵掃描
void link_clock(void)
{
    static const uint8_t mask[7] = {0x7F, 0x7F, 0x3F, 0x3F, 0x07, 0x1F, 0xFF}, lo[7] = {0, 0, 0, 1, 0, 1, 0x24}, hi[7] = {0x59, 0x59, 0x23, 0x31, 0x07, 0x12, 0x99};      // 秒 分 時 日 星期 月 年（BCD）
    static uint32_t t;
    static bool up;
    const uint32_t now = stock_millis();
    if (ph != L_UP) { up = false; return; }
    if (STOCK_ASLEEP || !STOCK_I2C || (up && now - t < T_CLOCK)) return;
    up = true;
    t  = now;
    uint8_t r[7];
    if (stock_i2c_read(STOCK_I2C, 0xA2, 2, r, 7, 5) || r[0] & 0x80) return;
    for (int i = 0; i < 7; i++) {
        r[i] &= mask[i];
        if (r[i] < lo[i] || r[i] > hi[i] || (r[i] & 15) > 9) return;
        r[i] = (r[i] >> 4) * 10 + (r[i] & 15);
    }
    const uint16_t y = 2000 + r[6];
    const uint8_t b[8] = {y >> 8, y, r[5], r[3], r[4] ? r[4] : 7, r[2], r[1], r[0]};
    if (!send('D', b, 8)) t = now - T_CLOCK + 500;              // ESP32 正忙，半秒後再試
}

void link_remote(void)
{
    uint8_t b[REMOTE_REPLY];
    if (ph != L_UP) remote_link_down();
    else if (remote_reply(b) && send('p', b, sizeof(b))) remote_replied();
}
