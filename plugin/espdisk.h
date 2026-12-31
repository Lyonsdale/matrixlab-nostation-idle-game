#pragma once
#include <stdbool.h>
#include <stdint.h>
/**
 * ESP BOOT：電腦看到一個磁碟，把 ESP32 的 .uf2 拖進去就直接燒進 ESP32。計畫與格式見 docs/esp-boot.md。
 * 進入：按鍵碼 7E09（espdisk_key）→ 留記號後重開機 → plugin_reset 看到記號就設 espdisk_on。記號一看到就清掉，所以再重開機就回平常模式。
 * 這個模式下不向 ESP32 要畫面；螢幕由 draw_espdisk() 畫。
 */
#define ESPDISK_KEYCODE 0x7E09                  // 接在原廠自訂鍵 7E00–7E08 之後
extern bool espdisk_on;
void espdisk_task(void);                        // ESP BOOT 模式下每圈主迴圈呼叫，取代平常的工作
void espdisk_leave(void);                       // 回平常模式（重開機）
void plugin_beat(void);                         // 延長看門狗並記心跳（plugin.c）。長時間的工作中途要自己呼叫
void plugin_enter_disk(bool on);                // 留下或清掉記號並重開機（plugin.c）

enum { ED_CONNECT, ED_READY, ED_WRITE, ED_DONE, ED_FAIL };
enum { EF_NONE, EF_FILE, EF_ORDER, EF_ESP, EF_WRITE, EF_MAIN };  // 失敗原因（EF_MAIN＝拖成主晶片的檔案）：不是 ESP32 的檔案、順序太亂、找不到 ESP32、寫入核對不符
void draw_espdisk(uint8_t state, uint8_t percent, uint8_t reason);

// ---- loader.c：讓 ESP32 進下載模式並寫快閃 ----
enum { LD_BUSY, LD_READY, LD_OFF };
uint8_t loader_task(void);                      // 推進連線；回傳目前狀態。LD_OFF＝這台的 USB 主機起不來或 ESP32 不接受
bool    loader_write(uint32_t addr, const uint8_t *d);  // 寫 4096 bytes 並核對；內容相同就略過。會等，最久約 1 分鐘，中途延長看門狗
void    loader_run(void);                       // 讓 ESP32 正常開機
uint32_t loader_size(void);                     // 快閃容量；還沒連上時是 0
