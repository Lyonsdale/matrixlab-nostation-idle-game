# 給 AI 助理的說明（先讀這份）

這個專案讓 Matrix Lab NOSTATION（30 鍵 macropad、128x64 單色 OLED、板上有一顆原廠沒用到的 ESP32-C3）的螢幕改由 ESP32 畫：掛機打怪、計時器，以及可以顯示自訂數字的時鐘頁。原廠韌體保留，只在後面附加一段外掛。

你的工作多半是「幫使用者裝到他自己的鍵盤」或「改畫面」。使用者可能不懂韌體：用他的語言說清楚接下來要動什麼、壞了怎麼救，再動手。

## 不能違反的規則
1. **寫入任何晶片之前，先說明並取得使用者明確同意。** 編譯、模擬、讀取不用問。
2. **絕不寫入或抹除主晶片的 `0x08000000–0x0801FFFF`。** bootloader 在那裡，壞了沒有已知的救法。App 從 `0x08020000` 開始。
3. **只適用原廠 `nostation_20251117.uf2`**（SHA-256 `349020EC…CB4F`）。外掛用的位址全部是這一版的；版本不同就停下來，不要猜位址。
4. **刷機前核對 bootloader 序號。** 同廠其他鍵盤在刷機模式的 VID:PID 相同（`4D58:4266`）。一律用 `tools/flash_uf2.ps1`，不要自己複製檔案到磁碟：bootloader **不檢查寫入位址**，位址不對的檔案會把它自己蓋掉，這個工具會先擋下。
5. **新功能第一次上實機，先刷會自動返回的試用版**（`trial`，約 33 秒後回到刷機模式），正常才刷正式版。
6. 不要解除主晶片的讀取保護（RDP，會整顆清除）；不要燒 ESP32 的 eFuse；不要開 AMK 的 `EECONFIG_FLASH`（會寫到 bootloader 所在的範圍）；不要用官方網頁的「韌體更新」；不要把同廠其他鍵盤的韌體刷進來。
7. `work/` 裡的金鑰、ESP32 備份、讀出來的 bootloader、WiFi 密碼與 WiFi 名稱不可上傳、不可貼到對話裡。**原廠韌體與套用外掛後的韌體不要放進版本控制。**
8. 沒做過的就說沒做過。模擬通過不等於實機可用。

## 從哪裡開始
| 要做什麼 | 看哪裡 |
|---|---|
| 自己編譯並裝到鍵盤上 | [docs/build.md](docs/build.md)，從頭照順序做 |
| 用現成檔案安裝 | [docs/quickstart.md](docs/quickstart.md) |
| 按鍵、網頁、API 範例、疑難排解 | [docs/manual.md](docs/manual.md) |
| 壞了、沒反應 | [docs/recovery.md](docs/recovery.md) |
| 腳位、晶片、通訊協議 | [docs/hardware.md](docs/hardware.md) |
| 外掛怎麼掛上去、原廠程式的位址、鍵盤與 ESP32 的封包 | [docs/plugin.md](docs/plugin.md) |
| 用拖檔案更新 ESP32 | [docs/esp-boot.md](docs/esp-boot.md) |
| 踩過的坑 | [docs/lessons.md](docs/lessons.md) |
| 哪個功能在哪個檔案、程式怎麼接在一起 | [docs/architecture.md](docs/architecture.md) |
| 每個工具做什麼 | [tools/README.md](tools/README.md) |

## 程式在哪裡
```
plugin/              主晶片的外掛（附加在原廠韌體後面）
  plugin.c             進入點、救援檢查、當掉恢復、換頁
  link.c link.h        和 ESP32 的連線；封包格式寫在 link.h
  remote.c             讓 ESP32 經由鍵盤對電腦按鍵
  espdisk.c loader.c   ESP BOOT：假磁碟、寫入 ESP32
  stock.h              原廠函式與變數的位址
keyboards/nostation/ 自編的最小版韌體與各種試用版（查硬體、備份與寫入 ESP32）
esp32/               ESP32-C3 韌體（ESP-IDF v5.5.7）
  main/game.c          掛機打怪與計時器；game_data.h 由工具產生，不要手改
  main/draw.c          時鐘頁與設定畫面
  main/link.c keys.c   和主晶片的連線、按鍵
  main/net.c web.c     WiFi、網頁與 API
  main/awake.c         持續喚醒
  main/usage.c         時鐘頁的自訂數字
  main/guard.c         供電保護
game/                畫面的設計原稿（Python）。C 程式要和它逐點相同
tools/               編譯、模擬、刷機、測試
```
資料流：主晶片掃描按鍵 → 經內部 USB 把**按鍵位置**送給 ESP32 → ESP32 畫好 1024 bytes 的畫面 → 主晶片送到 OLED，每秒約 30 張。

## 正式版與舊版
ESP32 只有 `solo` 是正式版：一份韌體、沒有簽章、沒有 WiFi 更新、API 都不用密碼。`wifi`、`safe`、`qemu` 是舊版，只留來救援還在跑舊版的裝置與測試換版，不要拿來安裝新的鍵盤。

## 驗證到什麼程度（2026-12-31，只在一把鍵盤上試過）
| 項目 | 狀態 |
|---|---|
| 進刷機模式、刷回原廠韌體、讀出主晶片容量與 bootloader | 實機成功 |
| 經主晶片備份與寫入 ESP32（舊配置）、還原成空白 | 實機成功 |
| 外掛 0.15.1（含 ESP BOOT、把時鐘送給 ESP32） | 實機成功 |
| ESP BOOT 的磁碟：Windows 認得、收檔 3.4 MB 花 7.3 秒 | 實機成功（只收檔，沒有寫入 ESP32） |
| 用 ESP BOOT 寫入 ESP32（舊版 0.14.0，約 47 秒，WiFi 設定與鍵位都保留） | 實機成功 |
| ESP32 韌體 0.15.1（`solo`），用 ESP BOOT 更新，WiFi 設定保留 | 實機成功，每秒約 28 張 |
| 沒有 WiFi 時的遊戲、招式、計時器、喚醒鍵、時鐘頁；在官方網頁對時 | 實機成功 |
| 用手機連熱點設定 WiFi | 實機成功 |
| 用 `esp_flash.py` 寫入 `solo` | 只有模擬 |
| 官方改鍵網頁出現 `ESP BOOT` 按鈕，並放進鍵位 | 實機成功 |
| 連續當掉後停用外掛、App 壞掉時按住 ESC 救援 | 只有模擬與反組譯 |
| Linux、macOS 上的刷機與設定工具 | 沒試過（這些工具只有 Windows 版） |

## 改完要跑什麼
- 外掛：`bash tools/build_plugin.sh`、`trial`、`disktrial`，再 `bash tools/test_all.sh`。
- ESP32：`bash tools/test_esp32.sh`（舊版），再跑 `bash tools/test_solo.sh`（正式版；要用到前一個編好的檔案，所以順序不能反）。一次只能跑一份，要先跑過 `esp_secrets.sh`，理由見 [docs/build.md](docs/build.md) 第 3 步。
- 遊戲：`python3 tools/gen_game_data.py` 後 `bash tools/test_game.sh`，不同的點數要是 0。在 WSL 的資料夾裡約一分鐘，在 `/mnt/c` 或電腦很忙時會久很多。
