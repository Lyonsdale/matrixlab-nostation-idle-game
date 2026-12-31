#pragma once
#include <stdbool.h>
#include <stdint.h>
/**
 * 鍵盤與 ESP32 之間的封包（兩端相同，見 esp32/main/link.c）：
 *   A5 5A 類型 長度(2) 內容 CRC16(2)     CRC-16/CCITT，涵蓋類型到內容
 * ESP32 -> 鍵盤：'F' 整張畫面 1024 bytes；'T' 時間；'L' 文字訊息；'H' 版本；'B' 螢幕對比 1 byte（00–FF 都照做，上限由 ESP32 把關；2 秒沒再收到就回到原廠的 CF）
 * 鍵盤 -> ESP32：'R' 要下一張畫面，內容為溫度、濕度（255=未知）、頁碼（0=自訂圖頁 1=時間頁；舊版沒有這個 byte）、
 *                 螢幕目前的對比（有這個 byte＝這版外掛收 'B'）；'W' 解除網路停用
 *                 'K' 按鍵狀態，6 bytes：3 列各一個 uint16，bit n=第 n 欄按下。有變化才送，剛連上時也送一次
 *                 'S' 鍵盤的狀態 1 byte：bit0＝電腦睡眠中（原廠關了螢幕）、bit1＝外掛開機後第一次回報。有變化才送，剛連上時也送一次
 *                     ESP32 用它讓掛機遊戲從頭開始：電腦睡過、或鍵盤的主晶片重新開機過，回來都是新的一局
 *                 'D' 時鐘晶片現在的時間 8 bytes，格式同 'T'（年高 年低 月 日 星期 時 分 秒）。剛連上時、之後每 10 秒一次；時鐘斷過電（無效）就不送。
 *                     ESP32 還沒從網路對時之前用它，所以沒有 WiFi 時也能用官方網頁對時
 * 'K' 只傳按鍵的位置，不傳鍵碼、層或打出來的字。
 *
 * 遙控（ESP32 按鍵，plugin/remote.c）：
 * ESP32 -> 鍵盤 'P' 14 bytes：序號、修飾鍵、6 個 uint16 鍵碼（低位元組在前，0=空）。內容是「目前按住哪些」，全 0 就是全部放開
 *     修飾鍵：bit0 左Ctrl 1 左Shift 2 左Alt 3 左Win 4 右Ctrl 5 右Shift 6 右Alt 7 右Win
 *     鍵碼與官方網頁（Vial／QMK）相同，不限制：0004–00A4 標準 USB 鍵碼；00A5–00A7 關機、睡眠、喚醒；00A8–00C2 媒體鍵；
 *     00CD–00DF 滑鼠；0100–1FFF 帶修飾鍵的組合；其餘為鍵盤內部功能（換層、巨集 7700 起、燈光、7C00 進刷機模式）
 *     狀態改變就換序號；按住不放時用同一序號每 300 ms 重送，超過 1 秒沒收到就全部放開
 * 鍵盤 -> ESP32 'p' 3 bytes：旗標（bit0 有鍵按住、bit1 序號有效）、最後收下的序號、佇列空位
 *     每收到一個 'P'、以及實際按放之後都會回；序號沒變成剛送的那個＝沒收下（佇列滿）
 */
#define REMOTE_KEYS  6
#define REMOTE_LEN   14
#define REMOTE_REPLY 3
void           remote_task(void);               // 每圈主迴圈呼叫
void           remote_packet(const uint8_t *b, uint16_t n);
bool           remote_reply(uint8_t b[REMOTE_REPLY]);   // 有回覆要送時回傳 true；送成功後呼叫 remote_replied
void           remote_replied(void);
void           remote_link_down(void);
void           link_clock(void);                // 每圈主迴圈呼叫：定時把時鐘晶片的時間送給 ESP32
void           link_remote(void);               // 每圈主迴圈呼叫：送出 'p'
void           link_task(void);                 // 每圈主迴圈呼叫
void           link_keys(void);                 // 每圈主迴圈呼叫：把按鍵變化送給 ESP32
void           link_status(void);               // 每圈主迴圈呼叫：把睡眠與開機狀態送給 ESP32
const uint8_t *link_take_frame(uint8_t page);   // 有給這一頁的新畫面時回傳 1024 bytes，否則 NULL（給別頁的直接丟掉）
void           link_request_frame(uint8_t page); // 向 ESP32 要下一張；page＝螢幕現在是第幾頁
bool           link_ever(void);                 // 開機後收到過畫面
bool           link_alive(void);                // 最近有收到畫面
uint8_t        link_state(void);                // 0=尚未連線 1=連線中 2=已連線
uint8_t        link_contrast(void);             // ESP32 要的螢幕對比；沒指定、太久沒更新或失聯時是原廠的值
uint8_t        plugin_contrast(void);           // 螢幕目前實際設定的對比（plugin.c）
