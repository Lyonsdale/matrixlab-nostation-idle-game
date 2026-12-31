# 工具

都在倉庫根目錄執行。用法寫在每個檔案開頭。「動到實機」欄空白的只在電腦上執行。

## 部署會用到
| 工具 | 用途 | 動到實機 |
|---|---|---|
| `get_stock.py` | 從你下載的原廠韌體取出編譯要用的檔案 | |
| `setup_amk.sh`、`setup_esp.sh` | 安裝主晶片與 ESP32 的編譯環境 | |
| `esp_secrets.sh` | 產生測試舊版用的金鑰與密碼；正式版不需要 | |
| `build_nostation.sh` | 編譯最小版韌體與各種試用版 | |
| `build_plugin.sh` | 編譯外掛並接到原廠韌體後面（呼叫 `make_plugin.py`） | |
| `build_esp32.sh` | 編譯 ESP32 韌體 | |
| `make_uf2.py`、`make_esp_uf2.py` | 做成主晶片、ESP32 的 UF2 | |
| `make_flash_backup.py` | 把讀出的磁區組成整顆 ESP32 備份 | |
| `nostation_read.py` | 讀鍵盤狀態，和原廠檔比對 | 只讀 |
| `settings_backup.py` | 備份鍵位與燈光 | 只讀 |
| `settings_restore.py` | 還原鍵位與燈光，加 `--go` 才寫 | **寫入設定** |
| `flash_uf2.ps1` | 核對後刷主晶片，加 `-Go` 才寫 | **寫入主晶片** |
| `esp_backup.py` | 查 ESP32 狀態、備份、看開機訊息 | 只讀 |
| `esp_flash.py` | 經主晶片寫入、比對、還原 ESP32 | **寫入 ESP32** |
| `esp_ota.py` | 用 WiFi 查狀態；`update` 只給舊版用 | `update` 會**寫入 ESP32** |

## 測試與模擬
| 工具 | 用途 |
|---|---|
| `test_all.sh` | 外掛與 ESP BOOT 的全部模擬測試（`test_plugin.py`、`test_espdisk.py`） |
| `test_esp32.sh`、`test_solo.sh` | 在 QEMU 測 ESP32 韌體（`test_esp32_qemu.py`） |
| `test_game.sh` | 遊戲的 C 程式和 `game/` 逐點比對（`game_check.py`、`game_ref.py`、`game_test*.c`、`detmath.py`） |
| `sky_t.py`、`sky_t.c` | 連續開好幾天時的天空比對 |
| `test_esp_flash.py`、`test_mcu_probe.py`、`test_usage_agent.py` | 各個工具自己的測試 |
| `emu_boot.py`、`emu_oled.py`、`emu_usbh.py` | 主晶片模擬器、螢幕、假的 ESP32 |

## 畫面
| 工具 | 用途 |
|---|---|
| `gen_game_data.py` | 由 `game/` 產生 `esp32/main/game_data.h` |
| `readme_preview.py` | 產生首頁的 GIF |
| `preview_draw.sh`、`preview_web.py` | 在電腦上看時鐘頁、設定網頁 |

## 時鐘頁的自訂數字（選用）
`esp_usage.py`：送任何名稱與數字，例如 `push CPU=42 DISK=73`。
`usage_tray.py`（右下角圖示）、`usage_agent.py`（背景程式）：一個現成的例子，定時把 Claude 用量送到時鐘頁，並控制持續喚醒；可以限定只在指定的 WiFi 執行。

## 當初查硬體用的，部署不需要
`disasm.py`、`uf2bin.py`（反組譯）；`esp_probe.py`、`pin_survey.py`、`usb_ident.py`（找 ESP32 的接線，讀對應試用版的結果）；`mcu_probe.py`（讀主晶片容量與 bootloader，2026-12-31 在實機用過）；`make_layout.sh`、`test_big_layout.sh`（加大更新分割區的方案，沒有採用）。
