#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <time.h>
// 掛機打怪畫面（純觀賞）。畫面與 game/ 的示意動畫逐點相同（tools/test_game.sh）。
// 這些函式要在同一個工作裡呼叫（目前都在 link 的工作），沒有鎖。
void game_init(uint32_t seed);              // 重新開始。seed＝亂數種子，示意動畫用 3；沒呼叫過就用 3
int  game_skills(void);                     // 小招有幾種（由示意程式決定，目前 7 種）。鍵盤最下排由左數第 2 顆起，一顆一招
void game_key(int skill);                   // 按下小招：0 冰刺、1 火球、2 閃電、3 月牙波、4 大劍劈砍、5 地面打開、6 光弓…（0 到 game_skills() - 1）；其他值不理會。下一格生效。按住會連發，所以放開一定要呼叫 game_release()
int  game_held(void);                       // 現在按住幾招（診斷與測試用）
void game_release(int skill);               // 放開小招的鍵（換頁、放大招、計時器進行中也照樣呼叫）
// 計時器的三顆鍵：k＝0 增加、1 主鍵、2 減少；down＝按下或放開（長按、連續觸發都靠它，所以放開一定要送）。打怪時按任何一顆都進計時器。立刻生效
// now＝開機後的秒數，要和 game_frame() 的 sec 同一個時鐘，而且不會被網路對時改動
void game_timer_key(int k, bool down, double now);
int  game_timer(void);                      // 計時器在哪一段：0 沒有在計時、1 衝擊波、2 搭營地、3 設定、4 倒數、5 暫停、6 時間到、7 收場
// 前進一格，再把畫面寫到 fb（1024 bytes，128x64，每 byte 直向 8 點、最低位在上；只用第 0–55 列）。
// 不看時間：動作照每秒 30 格設計，鍵盤每秒約要 29.9 張，要一張就前進一格；慢了不補格。sec＝開機後的秒數，只有計時器用。now 與 synced＝左上角的時間，synced 為 false 時顯示 --:--
// wifi＝時間右邊的 WiFi 圖示：0 沒連上、1 訊號弱、2 訊號強；awake＝持續喚醒圖示：開或關。圖案由示意程式決定，在 game_data.h
void game_frame(uint8_t *fb, double sec, const struct tm *now, bool synced, int wifi, bool awake);

#ifdef GAME_TEST                            // 只給電腦上的測試用。另外定義 GAME_SELFCHECK 的話，走捷徑算的座標都會拿示意程式的算法核對
void     game_test_set(uint32_t stage, uint32_t kills, double scroll);      // 從第幾個場景開始、已經打倒幾隻、地面已經捲了多遠（game_init 之後呼叫）
void     game_test_doze(uint32_t frames);   // 計時器：當作已經多倒數了幾格（只影響打瞌睡與探頭的動畫）
uint32_t game_test_dropped(void);           // 表格放不下而丟掉的東西，加上核對不符的座標，一共幾個（應該是 0）
#endif
