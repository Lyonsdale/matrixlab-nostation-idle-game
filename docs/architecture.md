# 程式架構

## 全貌
```
按鍵 ─→ 主晶片（原廠韌體＋外掛）──內部 USB──→ ESP32-C3 ──WiFi──→ 設定網頁、API、對時
          │  ↑                                  │
電腦 ←─USB┘  └──────── 畫面 1024 bytes ─────────┘
          └─→ OLED
```
- 主晶片負責打字、燈光、掃描按鍵，並把畫面送到螢幕。
- ESP32 負責產生前兩頁的畫面、WiFi 與網頁。
- 鍵盤要一張、ESP32 才畫一張，每秒約 30 張。封包格式在 [`plugin/link.h`](../plugin/link.h)。
- ESP32 沒有回應時，鍵盤顯示備用畫面，打字不受影響。

## 功能在哪個檔案
| 功能 | 檔案 |
|---|---|
| 掛機打怪、招式、計時器 | `esp32/main/game.c`、`game.h`；圖資 `game_data.h`（工具產生，不要手改） |
| 時鐘頁、自訂數字的長條、設定 WiFi 的畫面 | `esp32/main/draw.c` |
| 自訂數字的儲存 | `esp32/main/usage.c` |
| 持續喚醒 | `esp32/main/awake.c` |
| 按鍵位置對應到哪個功能 | `esp32/main/keys.c` 的 `on_key()` |
| 決定哪一頁畫什麼、和鍵盤收送封包 | `esp32/main/link.c`，鍵盤端 `plugin/link.c` |
| WiFi、熱點、`nostation.local` | `esp32/main/net.c` |
| 設定網頁、API | `esp32/main/index.html`、`web.c` |
| 供電保護 | `esp32/main/guard.c`；開機流程在 `main.c` |
| 外掛的進入點、換頁、當掉恢復 | `plugin/plugin.c` |
| 鍵盤自己畫的備用畫面、`ESP BOOT` 畫面 | `plugin/demo.c` |
| `ESP BOOT` 磁碟、寫入 ESP32 | `plugin/espdisk.c`、`plugin/loader.c` |
| ESP32 請鍵盤按鍵 | `plugin/remote.c` |
| 原廠函式與變數的位址 | `plugin/stock.h` |

## ESP32 內部
- `link` 工作：收封包、處理按鍵、畫圖、送出。遊戲、計時器、持續喚醒都在這個工作裡執行，所以不用鎖。
- 網頁工作：處理 HTTP，只透過各檔案提供的函式改變狀態。
- 設定存在 nvs：WiFi、熱點密碼、`nostation.local` 開關。自訂數字與持續喚醒只在記憶體，重開機就清掉。

## 遊戲程式
`game/` 是 Python 版，`esp32/main/game.c` 是 C 版，兩邊的畫面逐點相同。
```
game/*.py ──tools/gen_game_data.py──→ esp32/main/game_data.h ─→ game.c ─→ 畫面
    └──────────────── tools/test_game.sh 逐點比對 ─────────────────┘
```
| `game/` 的檔案 | 內容 |
|---|---|
| `idle.py` | 主程式：`class Game`（怪物、場景、按鍵、每一格的流程）與招式表 `MOVES` |
| `girl.py`、`sheet/` | 主角的姿勢與點陣圖 |
| `mobs.py` | 怪物的圖 |
| `stage.py` | 四個場地、天氣與日夜 |
| `camp.py` | 計時器 |
| `ult.py` | 大招共用的部分：特寫、集氣、閃光；光束、隕石、暴風雪、雷雲 |
| `icicle.py`、`smoke.py`、`wave.py`、`greatsword.py`、`bow.py` | 冰刺、火球爆炸、月牙波、大劍、光弓 |
| `swords.py`、`hole.py`、`roller.py` | 劍雨、黑洞、壓路機 |
| `title.py` | 招式名稱的符文 |
| `tempo.py` | 時間單位的換算（每秒 30 格） |
| `mock.py` | 畫點、小字等共用函式 |
| `witch.py` | 舊的主角，沒有使用 |

每一招是 `idle.py` 裡 `Move` 的一個子類別，`game.c` 對應 `SKILL[]` 的一筆。
只跟「第幾格」有關的圖事先算好存在 `game_data.h`；會隨狀態改變的（怪物位置、捲動、閃電）由 `game.c` 即時計算。

## 要改東西時
| 想改 | 動哪裡 | 之後要跑 |
|---|---|---|
| 遊戲畫面或招式 | `game/`，邏輯有變再改 `game.c` | `gen_game_data.py`、`test_game.sh` |
| 時鐘頁 | `draw.c` | `preview_draw.sh`、`test_solo.sh` |
| 網頁 | `index.html` | `python tools/preview_web.py 8099` 在電腦上看 |
| API | `web.c` | `test_solo.sh` |
| 按鍵位置 | `keys.c` | `test_solo.sh` |
| 外掛 | `plugin/` | `test_all.sh` |
