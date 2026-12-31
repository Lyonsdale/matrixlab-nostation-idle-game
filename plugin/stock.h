// 原廠韌體 nostation_20251117 的位址（反組譯得出）。只適用於該版本，tools/make_plugin.py 會核對。
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define STOCK_RESET      ((void (*)(void))0x0802234D)
#define stock_millis     ((uint32_t (*)(void))0x0802B03B)
#define stock_screen     ((void (*)(void))0x08023025)           // 每圈主迴圈呼叫一次的螢幕工作
#define stock_page0      ((void (*)(void))0x08022B51)           // 原廠的「自訂圖」頁
#define stock_page1      ((void (*)(void))0x08022D25)           // 原廠的「時間」頁
#define stock_oled_send  ((void (*)(void *))0x0802958B)         // u8g2_SendBuffer：送出整張畫面
#define STOCK_U8G2       ((void *)0x20001D4C)
#define STOCK_OLED_CB    0x0802A37Du                           // u8g2 的顯示回呼（SSD1306 128x64）；螢幕初始化後 u8g2 結構偏移 8 會是這個值
#define stock_oled_cb    ((uint8_t (*)(void *, uint8_t, uint8_t, void *))STOCK_OLED_CB)   // 訊息 14＝設定對比（送 81 xx）；原廠自己從不呼叫
#define STOCK_CONTRAST   0xCF                                  // 原廠初始化設定的對比；沒人指定時用這個值。外掛本身不設上限，上限由 ESP32 把關
#define stock_protocol   ((void (*)(uint8_t *, uint8_t))0x08023F85)   // 處理一個 FD 開頭的電腦指令
#define STOCK_I2C        (*(void *const *)0x20001DE8)           // 時鐘晶片所在的 I2C（原廠初始化後才有值）
#define stock_i2c_read   ((uint32_t (*)(void *, uint8_t, uint8_t, uint8_t *, uint16_t, uint32_t))0x0802749D)     // (I2C, 8 位元位址, 暫存器, 內容, 長度, 逾時 ms)，0＝成功
#define STOCK_FB         ((uint8_t *)0x20004D50)                // 128x64，每 byte 為直向 8 點，最低位在上
// 畫面範圍與原廠相同（128x56）；實機看得到第 0–56 行
#define VIEW_TOP         0
#define VIEW_BOTTOM      55
#define STOCK_ROWS       3
#define STOCK_KEYS       ((volatile const uint16_t *)0x20006C5C)     // 去彈跳後的按鍵狀態，每列一個，bit n=第 n 欄
#define stock_key_down   ((void (*)(uint8_t))0x0803179F)         // register_code：鍵盤、系統、媒體、滑鼠鍵
#define stock_key_up     ((void (*)(uint8_t))0x0803183D)         // unregister_code
#define stock_code_down  ((void (*)(uint16_t))0x080352B9)        // vial_keycode_down：任何 16 位元鍵碼，含組合鍵與鍵盤內部功能
#define stock_code_up    ((void (*)(uint16_t))0x08035301)        // vial_keycode_up
#define stock_report_used ((uint32_t (*)(void *))0x08023F39)     // 送往電腦的佇列已用幾 bytes。滿了會直接覆蓋，不檢查
#define STOCK_REPORTS    ((void *)0x20005B74)
#define STOCK_TEMP       (*(volatile uint8_t *)0x20001DE1)      // 攝氏；原廠每 10 秒更新，任何頁面都會更新
#define STOCK_HUM        (*(volatile uint8_t *)0x20001DE0)      // %；尚未讀到時兩者為初值 16、33
#define STOCK_ASLEEP     (*(volatile uint8_t *)0x20000420)      // 1=電腦睡眠中：原廠已清空並關閉螢幕（0x0802329C 設、0x080232C4 清），螢幕工作直接返回
#define stock_disk_mode  ((void (*)(uint32_t))0x080223DD)       // 寫備份暫存器 1 號（1＝開機進磁碟模式、0＝平常）後重開機
#define stock_keycode    ((uint16_t (*)(uint8_t, uint8_t, uint8_t))0x0803444B)      // 目前的鍵位：(層, 列, 欄) → 鍵碼。共 4 層
#define STOCK_LAYERS     4
#define STOCK_MODE       (*(volatile uint8_t *)0x2000041C)      // 0=自訂圖 1=時間 2=溫濕度 3=USB 4=總覽
