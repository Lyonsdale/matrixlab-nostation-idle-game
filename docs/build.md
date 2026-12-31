# 從原始碼編譯

這份是給**要自己編譯**的人或 AI 看的。只想安裝的人看[快速部署](quickstart.md)：拖兩個檔案、用手機設定 WiFi，不用裝任何工具。

先讀 [AGENTS.md](../AGENTS.md) 的規則。標「**寫入**」的步驟，每一步做之前都要先取得使用者同意。

需要：Windows（刷機與讀寫設定的工具用 Windows API）、WSL Ubuntu（編譯）、鍵盤直接接在這台電腦、2.4 GHz WiFi。磁碟約需幾 GB。
指令除非另外註明，都在倉庫根目錄執行；`bash …` 在 WSL，`python …` 與 PowerShell 在 Windows。編譯放在 WSL 的 `~/nostation-build`（可用環境變數 `NOSTATION_BUILD` 改）。

## 0. 要改成自己的東西
- `esp32/main/Kconfig.projbuild` 的 `NOSTATION_TZ`：時區，預設台灣（`CST-8`）。
- `esp32/main/draw.h` 的 `SETUP_SSID`：設定 WiFi 時熱點的名稱，最多 20 個英數字。不改也能用。
- 大招開頭的人物特寫是作者的美術，不在 GPL 範圍內（見 [THIRD_PARTY.md](../THIRD_PARTY.md)）。想換成自己的，改 `game/art3.txt`、`art3_shut.txt`（256x112 點陣，`#` 是亮）；刪掉就是不放。之後重跑 `tools/gen_game_data.py`。

不需要金鑰或密碼：正式版 `solo` 沒有簽章，同一個檔案可以燒到任何一台；熱點密碼由每台第一次開機時自己產生，顯示在鍵盤螢幕上。

## 1. 準備原廠韌體
倉庫不附原廠韌體。從官方說明書 https://matrixlab.notion.site/nostation-manual 的「固件更新」下載 `nostation_20251117.uf2`，再執行：
```
python -X utf8 tools/get_stock.py <下載的檔案>
```
它會核對 SHA-256，不符就停止。如果官方只剩更新的版本，**不能**直接用，所有位址要重新反組譯（`tools/disasm.py`；方法見 [plugin.md](plugin.md)）。

## 2. 安裝工具
```
sudo apt install git make gcc python3 python3-pil openssl    # WSL；要輸入 sudo 密碼，請使用者自己執行。沒裝 python3-pil 時，遊戲的比對會誤報 game_data.h 對不上
bash tools/setup_amk.sh                                 # AMK 原始碼，並試編同廠的 Corsa 8K（產物不可刷進 NOSTATION）
bash tools/setup_esp.sh                                 # ESP-IDF v5.5.7 與模擬器
pip install unicorn pillow                              # Windows 的 Python，跑主晶片的模擬測試與出圖
```
`setup_amk.sh` 需要 `arm-none-eabi-gcc`，**要先裝好**。作者用 14.2.Rel1：從 https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads 下載 Linux x86_64 的 `arm-none-eabi` 壓縮檔，解壓縮到 `~/nostation-build/toolchain/`（裡面要是 `arm-gnu-toolchain-…/bin/`）。版本不同也能編，只是第 3 步的雜湊會不一樣。

## 3. 編譯
```
bash tools/build_nostation.sh espinfo      # 查 ESP32 狀態（只讀）
bash tools/build_nostation.sh espdump      # 讀出 ESP32 有內容的部分（只讀）
bash tools/build_nostation.sh espflash     # 寫入 ESP32 用
bash tools/build_plugin.sh trial           # 外掛試用版，約 33 秒自動返回
bash tools/build_plugin.sh disktrial       # 測試 ESP BOOT 用
bash tools/build_plugin.sh                 # 外掛正式版
bash tools/build_esp32.sh solo <版本>      # ESP32 正式版
```
主晶片的產物在 `work/build/*.bin`，每個都要轉成刷機檔（PowerShell）：
```powershell
foreach ($n in 'espinfo','espdump','espflash','plugin_trial','plugin_disktrial','plugin') { python -X utf8 tools/make_uf2.py work/build/nostation_$n.bin work/flash/nostation_$n.uf2 }
```
它會印出每個檔案的 SHA-256，刷機時要用。

同一份原始碼與工具版本編出來的外掛是固定的，可以用來確認環境正確（SHA-256 開頭）：正式版 `1532a021f35a0ad1`、`trial` `6e44cce79dd11d15`、`disktrial` `d799a40c66c51caf`。改過程式或編譯器版本不同就會不一樣。

接著跑模擬測試，全部通過才繼續。測試會拿舊版（有簽章、有 WiFi 更新）來測「換過去再換回來」，所以要先產生測試用的金鑰並編一份舊版；這些只用在測試，不會進到 `solo`：
```
bash tools/esp_secrets.sh                    # WSL；存在 work/esp32_secret/，不可上傳
bash tools/build_esp32.sh wifi 0.14.0        # WSL；名稱要剛好是 0.14.0
bash tools/preview_draw.sh work/frames.bin   # WSL；測試要用的假畫面
PY=python bash tools/test_all.sh             # 在 Git Bash 執行；PY 要是有裝 unicorn 的 Python（Windows 的 python3 常是商店的空殼，不能用）
bash tools/test_esp32.sh                     # WSL
bash tools/test_solo.sh                      # WSL；要用到前一個編好的檔案，順序不能反
```
模擬器測試固定使用 18080–18087 埠，**一次只能跑一份**；電腦很忙時會因逾時誤判，沒過先單獨重跑一次。

## 4. 認識鍵盤（只讀）
```
python -X utf8 tools/nostation_read.py --app      # 讀出 App 前 128 KB，和原廠檔比對
python -X utf8 tools/settings_backup.py           # 備份鍵位與燈光，存到 work/settings/
```
- 要顯示「不同的位元組: 0」才繼續。有不同代表鍵盤上是別的版本：先在原廠網頁確認，並把官方檔刷回去（第 5 步）。
- **一進刷機模式，鍵位與燈光就會被清回預設**，所以一定要先備份。使用官方網頁時先關掉它，否則會搶同一個通道。

## 5. 先證明救得回來（**寫入**：把原廠韌體刷回原廠韌體）
1. 進刷機模式：拔線，按住左上角的 ESC 再插線。電腦會出現名為 `BOOT` 的磁碟。
2. 查自己鍵盤的序號：執行下面第 3 步的指令，但**先不要加 `-Serial`**，它會列出目前接著的刷機裝置然後停止。**這時只能接一把 Matrix 鍵盤在刷機模式。**
3. 先檢查、再寫入：
```
powershell -ExecutionPolicy Bypass -File tools\flash_uf2.ps1 -File firmware\nostation_20251117.uf2 -Sha256 349020EC124B5B724A98C6AEC115B9DEE9C6C72AEBF4D925AF31A0C37436CB4F -Serial <序號>
```
   沒有 `-Go` 只檢查。都對了再加 `-Go`。約 3 秒寫完，8 秒內鍵盤自動回來。
4. 再跑一次 `nostation_read.py --app`，不同的位元組要是 0。

**這一步沒成功就不要往下做。** 刷機期間不可拔線，也不要動 USB 切換器。

## 6. 備份 ESP32（刷主晶片，**只讀取 ESP32**）
這幾個工具韌體會暫時取代鍵盤韌體，結束後自動回到刷機模式。每刷一個都照第 5 步的方式。
**時間很短，所以要先啟動 Python 指令，再刷機**：指令會等鍵盤出現（最多 120 秒）；`espinfo`、`espdump` 約 25–33 秒就結束，`espflash` 閒置 10 秒就結束。要開兩個視窗。
1. 刷 `espinfo`，執行 `python -X utf8 tools/esp_backup.py info`：看保護狀態、快閃容量、是不是空白。作者那把出廠時是空的，沒有任何保護。**若你的 ESP32 有內容或有啟用保護，停下來和使用者討論**，它可能已有原廠韌體。
2. 刷 `espdump`，執行 `python -X utf8 tools/esp_backup.py used`，把有內容的磁區存到 `work/esp32_backup/used_<時間>/`。
3. 組成整顆備份，並核對印出的 8 段 MD5 和第 1 步顯示的相同：
```
python -X utf8 tools/make_flash_backup.py work/esp32_backup/used_<時間>
```

## 7. 寫入 ESP32（**寫入**）
兩種方法，擇一。寫入時都由 ESP32 自己算 MD5 核對，WiFi 設定區不會動到；開機程式最後才寫，中斷了重做一次就好。

| | 甲：`esp_flash.py` | 乙：ESP BOOT |
|---|---|---|
| 做法 | 主晶片刷 `espflash`，由電腦程式寫 | 先做第 8 步刷好外掛，按 `ESP BOOT` 鍵，把 `.uf2` 拖進去 |
| 驗證程度 | 寫舊版在實機用過很多次；寫 `solo` 只有模擬 | 在實機寫入舊版成功（約 47 秒）；寫 `solo` 只有模擬 |

還沒刷外掛時用甲：
```
python -X utf8 tools/esp_flash.py write=work/esp32_build/solo-<版本> log=15
```
約 1–2 分鐘，期間不可拔線、不可動 USB 切換器。看到開機訊息正常後，把原廠韌體刷回去或接著做第 8 步。
**停止條件**：反覆重開機，或重置原因是電壓過低（brownout）。第一次開 WiFi 時不要在鍵盤的 USB 孔接隨身碟。

乙的檔案這樣產生，步驟見[操作說明](manual.md)：
```
python -X utf8 tools/make_esp_uf2.py work/esp32_build/solo-<版本> work/espdisk/nostation-esp32.uf2
```

## 8. 外掛（**寫入**）
1. 刷 `nostation_plugin_trial.uf2`（試用版）。約 33 秒內按螢幕換頁鍵（預設在右上角；鍵位此時已回到預設）切到「自訂圖」與「時間」頁，應該看到遊戲與時鐘；按幾顆鍵確認能打字。時間到會自動回到刷機模式。
2. 刷之前就先在電腦上開好 `http://nostation.local/api/status`，刷完重新整理看 `link`：`gap_us` 約 35000（每秒約 29–30 張）、壞封包 0。
3. 都正常才刷正式版 `nostation_plugin.uf2`。它**不會**自動返回；當掉約 30 秒後自動重開機，連續 3 次就停用外掛、照原廠運作。
4. 用**第 4 步的那份備份**還原鍵位與燈光（不要用進過刷機模式之後才備份的，那已經是預設值），先看預演再寫：
```
python -X utf8 tools/settings_restore.py work/settings/<備份>.json
python -X utf8 tools/settings_restore.py work/settings/<備份>.json --go
```

這一版（含 ESP BOOT）2026-12-31 起在作者的鍵盤上執行。第 1 步的試用版仍不可省略。

還原的是你備份時的鍵位，裡面沒有 `ESP BOOT` 這顆鍵。要在官方改鍵網頁的自訂鍵清單找到它並放上去；找不到就用「Any」輸入 `0x7E09`。

## 9. 設定 WiFi
1. 鍵盤螢幕（遊戲頁或時鐘頁）會顯示熱點名稱、密碼與 `192.168.4.1`。
2. 用手機連上那個熱點，開 `http://192.168.4.1`，選 WiFi、輸入密碼。只支援 2.4 GHz。WiFi 密碼只存在 ESP32。
3. 電腦執行 `python -X utf8 tools/esp_ota.py status`，有回應就成功。之後查 IP：把螢幕換到時鐘頁，會顯示 5 秒。

## 10. 選用：在時鐘頁顯示自己的數字
任何程式都能送，名稱自己取：
```
python -X utf8 tools/esp_usage.py push CPU=42 DISK=73
```
不用 Python 的寫法見[操作說明](manual.md)。從沒收到數字時，時鐘頁是大時間的布局。

`pythonw tools/usage_tray.py` 是一個現成的例子：在右下角常駐，每 5 分鐘用官方 `claude -p "/usage"` 讀 Claude 用量送過去，也能控制持續喚醒。它不讀登入權杖，偵測到真的呼叫了模型就永久停止。名稱、ESP32 的位址、只在哪些 WiFi 執行，都在 `work/usage_agent/config.json`。不用 Claude 的人不需要它。

## 每把鍵盤要不同的東西
兩把同時在一個網路時，`nostation.local` 會重複，用環境變數 `ESP_HOST=<IP>` 指定。
