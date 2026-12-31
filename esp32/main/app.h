#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>
#include "esp_err.h"
#include "sdkconfig.h"

// guard.c：網路啟動保護。開 WiFi 前先記一筆，穩定運作後才清掉；
// 連續 GUARD_MAX 次沒撐到穩定就不再開 WiFi。電壓驟降時重置原因不一定是 brownout，
// 所以用「有沒有撐到穩定」判斷，不只看重置原因。
#define GUARD_MAX 3
uint8_t   guard_tries(void);
bool      guard_allows(void);
esp_err_t guard_set(uint8_t tries);

// net.c
esp_err_t net_start(void);
bool      net_connected(void);          // 已連上使用者的網路並取得 IP
bool      net_setup_mode(void);         // 正在開設定熱點
int       net_setup_clients(void);      // 有幾台裝置連著設定熱點
#if CONFIG_NOSTATION_NET_QEMU
void      net_sim(char c);              // 只有模擬器：改變網路狀態，見 net.c
#endif
void      net_ip(char *buf, size_t len);
int       net_rssi(void);               // 沒連線時為 0
int       net_scan_json(char *buf, size_t len);
esp_err_t net_save_wifi(const char *ssid, const char *pass);
uint8_t   net_tx_power(void);           // 單位 0.25 dBm
esp_err_t net_set_tx_power(uint8_t quarter_dbm);

bool      net_mdns(void);               // nostation.local 有沒有開（存在 nvs，預設開）
esp_err_t net_set_mdns(bool on);        // 立即生效
int       net_online_ms(void);          // 這次連上多久了，沒連線時為 -1

// usage.c：電腦送來的百分比，名稱由使用者自己決定
#define USAGE_MAX  2                    // 螢幕只有兩列
#define USAGE_NAME 6                    // 名稱最多幾個字
typedef struct { int n; struct { char name[USAGE_NAME + 1]; int value; } item[USAGE_MAX]; } usage_t;       // value -1=未知
void      usage_set(const usage_t *u);
int       usage_get(usage_t *u);        // 回傳距上次更新的秒數，-1=還沒收過（n 為 0）
bool      usage_name(char out[USAGE_NAME + 1], const char *in);     // 檢查名稱並轉成大寫

// web.c
esp_err_t web_start(void);
bool      web_running(void);

// link.c：與鍵盤主晶片的通訊（畫面、時間、訊息）
esp_err_t link_start(void);
uint32_t  link_frames(void);            // 已送出的畫面數
bool      link_game_on(void);           // 掛機打怪畫面正在螢幕上
bool      link_screen_on(void);         // 螢幕上是 ESP32 畫的兩頁之一（遊戲或時鐘）
bool      link_time_valid(time_t t);    // 這個時間是不是對時過的（網路或鍵盤的時鐘都算）
void      link_ntp_synced(void);        // 從網路對時成功；之後不再採用鍵盤時鐘的時間
bool      link_ntp(void);
int       link_debug(char *b, size_t len);

// oledtest.c：螢幕對比的試驗（電腦用 /api/oled 指定對比與測試圖案）
#define OLED_CONTRAST_STOCK 0xCF        // 原廠的對比；沒人指定時用這個值
#define OLED_CONTRAST_MAX   0xCF        // 試驗可以要求到多高。0.5.3 曾放寬到 0xFF 來試，結果亮點多時調高沒有用，所以收回原廠的值；鍵盤的外掛本身不設上限
#define OLED_FILL_MAX       96          // 測試圖案右邊最多填滿幾欄（整張同一種圖案時最多 72，免得蓋到數字）
void    oled_set(int contrast, int fill, int label, int hold_ms, int mode);   // fill＝右邊填滿幾欄，-1＝不畫測試圖案；hold_ms 內沒再呼叫就恢復平常
                                        // mode 0＝整張同一種圖案；1、2＝上下兩半各一個方塊，只有上半（1）或下半（2）的右邊填滿，用來看「同一列亮點多」會不會讓那幾列變暗
uint8_t oled_contrast(void);            // 現在要鍵盤用的對比
bool    oled_pattern(uint8_t *fb);      // 有要求測試圖案時畫上去並回傳 true
int     oled_lit(const uint8_t *fb);    // 看得到的範圍裡亮的點數

// keys.c：鍵盤送來的按鍵位置
#define KEY_ROWS     3
#define KEY_COLS     10
#define KEY_SPLASHES 8
void     keys_update(const uint16_t rows[KEY_ROWS]);
void     keys_release_all(void);
uint32_t keys_presses(void);            // 開機後的按下次數
int      keys_held(void);
void     keys_splashes(int8_t col[KEY_SPLASHES], uint16_t age[KEY_SPLASHES]);

// awake.c：持續喚醒，開啟時定時按一下喚醒鍵
#define AWAKE_PACKET 14
#define AWAKE_MAX_S (1440 * 60)         // API 一次最多開多久
void     awake_set(bool on, uint32_t secs);     // 開 secs 秒（0＝沒有期限）或關；取代目前的狀態與期限
void     awake_toggle(void);            // 專用的那顆鍵：開關對調，打開的沒有期限
bool     awake_on(void);
bool     awake_expired(void);           // 目前的關閉是因為時間到
int      awake_left(void);              // 還有幾秒會自動關閉，關閉時為 0，沒有期限為 -1
uint32_t awake_count(void);             // 鍵盤確認收到的次數
int      awake_day(void);               // 畫面用：0=夜晚（關閉）到 100=白天（開啟）
bool     awake_poll(bool ready, uint8_t b[AWAKE_PACKET]);
void     awake_reply(const uint8_t *b, size_t n);

// main.c
bool        hotspot_password(char *buf, size_t len);    // 設定熱點的密碼（至少 11 bytes 的空間）
bool        secret_get(const char *key, char *buf, size_t len);
const char *reset_reason(void);
bool        update_pending(void);       // 剛更新，尚未確認可用
