/**
 * 與鍵盤主晶片的通訊，走內建 USB 序列埠。封包格式見 plugin/link.h：
 *   A5 5A 類型 長度(2) 內容 CRC16(2)
 * 鍵盤送 'R'（溫度、濕度、頁碼）才回一張畫面，所以不會塞車。頁碼 0 畫掛機打怪、其他畫時鐘。
 * 時間有兩個來源，網路優先：從網路對時之後，每 10 秒用 'T' 送給鍵盤，由鍵盤決定要不要寫入時鐘晶片；在那之前用鍵盤送來的 'D'（時鐘晶片的時間，可用官方網頁設定），
 * 而且不送 'T'，免得把時間又寫回去，蓋掉使用者剛設定的。
 * 訊息文字與封包共用同一條線，用互斥鎖避免文字插進封包中間。
 */
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>
#include "esp_log.h"
#include "esp_system.h"
#include "esp_random.h"
#include "esp_sntp.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "sdkconfig.h"
#include "app.h"
#include "draw.h"
#include "game.h"

#if CONFIG_NOSTATION_NET_QEMU
#include "driver/uart.h"
static esp_err_t port_open(void) { return uart_driver_install(UART_NUM_0, 512, 4096, 0, NULL, 0); }
static int  port_read(uint8_t *b, size_t n, TickType_t t) { return uart_read_bytes(UART_NUM_0, b, n, t); }
static void port_write(const void *b, size_t n) { uart_write_bytes(UART_NUM_0, b, n); uart_wait_tx_done(UART_NUM_0, pdMS_TO_TICKS(50)); }
static bool s_sim_off;                      // 只有模擬器：測試用單字元 'O'／'o' 假裝鍵盤離線／回來（實機看的是 USB 有沒有主機）
static bool port_ready(void) { return !s_sim_off; }
#else
#include "driver/usb_serial_jtag.h"
static esp_err_t port_open(void)
{
    usb_serial_jtag_driver_config_t c = {.tx_buffer_size = 4096, .rx_buffer_size = 256};
    return usb_serial_jtag_driver_install(&c);
}
static int  port_read(uint8_t *b, size_t n, TickType_t t) { return usb_serial_jtag_read_bytes(b, n, t); }
static bool port_ready(void) { return usb_serial_jtag_is_connected(); }         // 沒有主機時不寫，避免卡住
static void port_write(const void *b, size_t n) { if (port_ready()) usb_serial_jtag_write_bytes(b, n, pdMS_TO_TICKS(50)); }
#endif

static const char *TAG = "link";
static SemaphoreHandle_t s_lock;
static uint32_t s_frames;
static int s_temp = -1, s_hum = -1;
static volatile bool s_ntp;                 // 從網路對過時
static uint32_t s_clocks;                   // 收到幾次鍵盤時鐘的有效時間（診斷用）
static int s_clock_diff;                    // 最近一次比我們的時間快幾秒
static uint8_t s_page;                      // 鍵盤現在顯示哪一頁（'R' 的第 3 個 byte）：0=自訂圖頁，畫掛機打怪；1=時間頁，畫時鐘。舊外掛不送頁碼，當作 0
static int64_t s_game_at = -1000000, s_drawn_at = -1000000;     // 上次畫遊戲畫面、上次畫任何一頁的時間
static int64_t s_clock_at = -10000000;      // 上次換到時鐘頁的時間
#define IP_SHOW_MS 5000                     // 剛連上 WiFi、以及每次換到時鐘頁，在時鐘頁顯示網頁位址多久
#define HOTSPOT_MS 15000                    // 沒連上 WiFi 但有時間時，每次換到時鐘頁先顯示設定熱點的資訊多久；有手機連著熱點就一直顯示
#define PAGE_GAP_US 1000000                 // 停這麼久沒要畫面，再來要就當作從原廠的其他頁換回來
#define GAME_RSSI_STRONG (-67)              // 遊戲畫面的 WiFi 圖示：訊號比這個強（dBm）畫兩道弧，否則一道

uint32_t link_frames(void) { return s_frames; }
bool link_game_on(void) { return esp_timer_get_time() - s_game_at < 500000; }      // 遊戲畫面正在螢幕上（半秒內畫過）

bool link_screen_on(void) { return esp_timer_get_time() - s_drawn_at < 500000; }

// 診斷：收到的要求數、CRC 錯誤、畫一張與送一張花的時間（us，取最大）、兩次要求的間隔、最後一個要求的內容
static struct { uint32_t req, bad, draw_us, send_us, rssi_us, gap_us, lit; uint8_t body[16], n; } s_dbg;
static bool     s_game_new = true;          // 下一次畫遊戲前先重新開始（開機後第一次，以及鍵盤重新連上之後）
static uint32_t s_games, s_offs;            // 遊戲開過幾局、鍵盤離線夠久又回來的次數（診斷與測試用）
static bool     s_has_state;                // 鍵盤的外掛會用 'S' 回報睡眠與開機（有的話就不必靠「離線多久」來猜）
static uint32_t s_sleeps, s_boots;          // 收到幾次「電腦睡眠」、幾次「外掛開機後第一次回報」
static bool    s_can_contrast;              // 鍵盤的外掛收不收 'B'（'R' 有第 4 個 byte）
static uint8_t s_kb_contrast = OLED_CONTRAST_STOCK;     // 鍵盤回報螢幕目前的對比
int link_debug(char *b, size_t len)
{
    int p = snprintf(b, len, "{\"req\":%lu,\"bad\":%lu,\"rssi_us\":%lu,\"draw_us\":%lu,\"send_us\":%lu,\"gap_us\":%lu,\"lit\":%lu,\"games\":%lu,\"offs\":%lu,\"sleeps\":%lu,\"boots\":%lu,\"timer\":%d,\"hold\":%d,\"ntp\":%d,\"clocks\":%lu,\"clock_diff\":%d,\"body\":[", (unsigned long)s_dbg.req, (unsigned long)s_dbg.bad,
                     (unsigned long)s_dbg.rssi_us, (unsigned long)s_dbg.draw_us, (unsigned long)s_dbg.send_us, (unsigned long)s_dbg.gap_us, (unsigned long)s_dbg.lit, (unsigned long)s_games, (unsigned long)s_offs, (unsigned long)s_sleeps, (unsigned long)s_boots, game_timer(), game_held(), s_ntp, (unsigned long)s_clocks, s_clock_diff);
    for (int i = 0; i < s_dbg.n; i++) p += snprintf(b + p, len - p, "%s%u", i ? "," : "", s_dbg.body[i]);
    s_dbg.rssi_us = s_dbg.draw_us = s_dbg.send_us = 0;
    return p + snprintf(b + p, len - p, "]}");
}
#define KEEP_MAX(v, x) do { const uint32_t x_ = (x); if (x_ > (v)) (v) = x_; } while (0)

static int log_out(const char *fmt, va_list ap)
{
    static char b[320];
    if (xSemaphoreTake(s_lock, pdMS_TO_TICKS(50)) != pdTRUE) return 0;
    int n = vsnprintf(b, sizeof(b), fmt, ap);
    if (n > (int)sizeof(b) - 1) n = sizeof(b) - 1;
    if (n > 0) port_write(b, n);
    xSemaphoreGive(s_lock);
    return n;
}

static uint16_t crc16(uint16_t c, const uint8_t *p, size_t n)
{
    while (n--) {
        c ^= (uint16_t)*p++ << 8;
        for (int i = 0; i < 8; i++) c = c & 0x8000 ? c << 1 ^ 0x1021 : c << 1;
    }
    return c;
}

static void send_packet(char type, const void *body, uint16_t n)
{
    static uint8_t b[1024 + 7];
    if (n > 1024 || xSemaphoreTake(s_lock, pdMS_TO_TICKS(200)) != pdTRUE) return;
    b[0] = 0xA5; b[1] = 0x5A; b[2] = type; b[3] = n; b[4] = n >> 8;
    memcpy(b + 5, body, n);
    const uint16_t c = crc16(0xFFFF, b + 2, n + 3);
    b[5 + n] = c; b[6 + n] = c >> 8;
    port_write(b, n + 7);
    xSemaphoreGive(s_lock);
}

void link_ntp_synced(void) { s_ntp = true; }
bool link_ntp(void) { return s_ntp; }

// 鍵盤時鐘晶片的時間：年 月 日 星期 時 分 秒。只有秒的精度，所以差不到 2 秒就不動，免得秒數忽快忽慢
static void clock_packet(const uint8_t *b)
{
    struct tm t = {.tm_year = (b[0] << 8 | b[1]) - 1900, .tm_mon = b[2] - 1, .tm_mday = b[3], .tm_hour = b[5], .tm_min = b[6], .tm_sec = b[7], .tm_isdst = -1};
    if (t.tm_year < 124 || t.tm_year > 199 || b[2] < 1 || b[2] > 12 || b[3] < 1 || b[3] > 31 || b[5] > 23 || b[6] > 59 || b[7] > 59) return;
    const time_t v = mktime(&t), now = time(NULL);
    if (v < 0) return;
    const int64_t d = (int64_t)v - now;
    s_clocks++;
    s_clock_diff = d > 999999 ? 999999 : d < -999999 ? -999999 : (int)d;
    if (s_ntp || (d < 2 && d > -2)) return;
    const struct timeval tv = {.tv_sec = v};
    settimeofday(&tv, NULL);
    if (s_ntp) esp_sntp_restart();                              // 剛好同時從網路對到時：剛才蓋掉了，再問一次
}

bool link_time_valid(time_t t) { return t > 1700000000; }

static void send_time(void)
{
    struct tm t;
    const time_t now = time(NULL);
    if (!s_ntp || !link_time_valid(now)) return;
    localtime_r(&now, &t);
    const uint16_t y = t.tm_year + 1900;
    const uint8_t b[8] = {y >> 8, y, t.tm_mon + 1, t.tm_mday, t.tm_wday ? t.tm_wday : 7, t.tm_hour, t.tm_min, t.tm_sec};
    send_packet('T', b, sizeof(b));
}

static void send_frame(void)
{
    static uint8_t fb[1024];
    const int64_t t0 = esp_timer_get_time();
    draw_info_t in = {.ms = esp_timer_get_time() / 1000, .connected = net_connected(), .rssi = net_rssi(),
                      .temp = s_temp, .hum = s_hum, .day = awake_day()};
    usage_t u;
    usage_get(&u);
    in.usage_n = u.n;
    for (int i = 0; i < u.n; i++) { in.usage[i].name = u.item[i].name; in.usage[i].pct = u.item[i].value; }
    char ip[16];
    const int online = net_online_ms();
    if (online >= 0 && (online < IP_SHOW_MS || t0 - s_clock_at < IP_SHOW_MS * 1000)) { net_ip(ip, sizeof(ip)); in.ip = ip; }
    const time_t now = time(NULL);
    in.synced = link_time_valid(now);
    localtime_r(&now, &in.tm);
    in.setup = s_page && net_setup_mode() && !in.connected && (!in.synced || t0 - s_clock_at < HOTSPOT_MS * 1000 || net_setup_clients() > 0);
#if CONFIG_NOSTATION_SOLO
    static char pass[16];                                       // 每台不同的熱點密碼：開著熱點時顯示在螢幕上
    if (in.setup && (pass[0] || hotspot_password(pass, sizeof(pass)))) in.pass = pass;
#endif
    keys_splashes(in.splash_col, in.splash_age);
    const int64_t t1 = esp_timer_get_time();
    if (oled_pattern(fb)) {}                                    // 螢幕對比的試驗：電腦要求時改畫測試圖案
    else if (s_page == 0) {                                     // 有沒有連上 WiFi 都照常玩。WiFi 圖示：沒連上、弱、強；分界 -67 dBm 是設計端暫定的，使用者沒指定
        if (s_game_new) { game_init(esp_random()); s_game_new = false; s_games++; }      // 新的一局，怪物順序每次不同
        game_frame(fb, t1 / 1e6, &in.tm, in.synced, !in.connected ? 0 : in.rssi > GAME_RSSI_STRONG ? 2 : 1, awake_on()); s_game_at = t1;
    }
    else draw_frame(fb, &in);
    const int64_t t2 = esp_timer_get_time();
    s_drawn_at = t1;
    s_dbg.lit = oled_lit(fb);
    const uint8_t c = oled_contrast();                          // 對比排在畫面前面送，鍵盤會在顯示這一張之前套用。鍵盤 2 秒沒收到就回原廠的值，所以不是原廠的值時每張都送
    if (s_can_contrast && (c != OLED_CONTRAST_STOCK || s_kb_contrast != c)) send_packet('B', &c, 1);
    send_packet('F', fb, sizeof(fb));
    const int64_t t3 = esp_timer_get_time();
    KEEP_MAX(s_dbg.rssi_us, t1 - t0);
    KEEP_MAX(s_dbg.draw_us, t2 - t1);
    KEEP_MAX(s_dbg.send_us, t3 - t2);
    s_frames++;
}

_Static_assert(sizeof(((draw_info_t *)0)->splash_col) == KEY_SPLASHES, "splash count");

static void on_packet(char type, const uint8_t *b, size_t n)
{
    if (type == 'K' && n == 2 * KEY_ROWS) {
        uint16_t rows[KEY_ROWS];
        for (int r = 0; r < KEY_ROWS; r++) rows[r] = b[2 * r] | b[2 * r + 1] << 8;
        keys_update(rows);
        return;
    }
    if (type == 'p') { awake_reply(b, n); return; }
    if (type == 'D' && n == 8) { clock_packet(b); return; }
    if (type == 'S' && n == 1) {                                // 鍵盤的狀態：bit0 電腦睡眠中、bit1 外掛開機後第一次回報
        s_has_state = true;                                     // 電腦睡過、或主晶片重新開機過，回來都是新的一局
        if (b[0] & 1) { s_sleeps++; s_game_new = true; }
        if (b[0] & 2) { s_boots++; s_game_new = true; }
        return;
    }
    if (type != 'R') return;
    static int64_t last;
    const int64_t now = esp_timer_get_time();
    s_dbg.gap_us = now - last;
    last = now;
    s_dbg.req++;
    s_dbg.n = n;
    memcpy(s_dbg.body, b, n);
    const uint8_t page = n >= 3 ? b[2] : 0;                     // 2 bytes＝舊外掛，沒有頁碼
    if (page && (!s_page || s_dbg.gap_us > PAGE_GAP_US)) s_clock_at = now;
    s_page = page;
    s_can_contrast = n >= 4;                                    // 4 bytes＝外掛會收對比，第 4 個是螢幕目前的對比
    if (n >= 4) s_kb_contrast = b[3];
    if (n >= 2) {                                               // 鍵盤上的溫濕度感測器
        s_temp = b[0] == 255 ? -1 : b[0];
        s_hum  = b[1] == 255 ? -1 : b[1];
    }
    send_frame();
}

static void link_loop(void *arg)
{
    uint8_t buf[64], pkt[7 + 16];
    size_t got = 0;
    time_t last = 0;
    for (;;) {
        const int n = port_read(buf, sizeof(buf), pdMS_TO_TICKS(20));
        for (int i = 0; i < n; i++) {
#if CONFIG_NOSTATION_NET_QEMU
            if (got == 0 && (buf[i] == 'O' || buf[i] == 'o')) { s_sim_off = buf[i] == 'O'; continue; }
            if (got == 0 && strchr("NnHCc", buf[i])) { net_sim(buf[i]); continue; }
#endif
            if (got == 0 && buf[i] == 'W') {                    // 單字元指令：解除網路停用並重開機
                guard_set(0);
                ESP_LOGW(TAG, "network guard cleared, restarting");
                vTaskDelay(pdMS_TO_TICKS(100));
                esp_restart();
            }
            pkt[got++] = buf[i];
            const size_t len = got >= 5 ? pkt[3] | pkt[4] << 8 : 0;
            if ((got == 1 && pkt[0] != 0xA5) || (got == 2 && pkt[1] != 0x5A) || len > 16) got = 0;
            if (got < 7 || got < 7 + len) continue;
            got = 0;
            if ((pkt[5 + len] | pkt[6 + len] << 8) == crc16(0xFFFF, pkt + 2, 3 + len)) on_packet(pkt[2], pkt + 5, len);
            else s_dbg.bad++;
        }
        // 鍵盤離線：不留下按住的鍵。舊外掛不會回報狀態（沒有 'S'），只能用猜的：離線夠久又回來＝主晶片重新開機過，遊戲從頭開始。
        // 外掛重試連線時的短暫中斷不到 1 秒，不算；主晶片重開機至少 3 秒收不到主機。新外掛自己會回報，就不用這個猜法
        static int64_t off_since;
        if (!port_ready()) {
            keys_release_all();
            if (!off_since) off_since = esp_timer_get_time() | 1;
        } else if (off_since) {
            if (!s_has_state && esp_timer_get_time() - off_since >= (int64_t)CONFIG_NOSTATION_LINK_OFF_MS * 1000) { s_game_new = true; s_offs++; }
            off_since = 0;
        }
        uint8_t key[AWAKE_PACKET];
        if (awake_poll(port_ready(), key)) send_packet('P', key, sizeof(key));
        const time_t now = time(NULL);
        if (now != last && now % 10 == 0) send_time();          // 剛跨到整秒時送，誤差最小
        last = now;
    }
}

esp_err_t link_start(void)
{
    setenv("TZ", CONFIG_NOSTATION_TZ, 1);
    tzset();
    s_lock = xSemaphoreCreateMutex();
    esp_err_t e = port_open();
    if (e != ESP_OK || !s_lock) return e == ESP_OK ? ESP_ERR_NO_MEM : e;
    esp_log_set_vprintf(log_out);
    return xTaskCreate(link_loop, "link", 4096, NULL, 6, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}
