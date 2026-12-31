**繁體中文** | [简体中文](quickstart.zh-CN.md) | [English](quickstart.en.md)

# 快速部署

拖兩個檔案、用手機設定 WiFi，大約 5 分鐘。不用裝任何工具。每一步的細節和疑難排解在[操作說明](manual.md)。

## 準備
- 鍵盤直接接在電腦上，全程不要拔線（除了第 2 步）、不要切換 USB 切換器。
- 從 [release 頁面](https://github.com/Lyonsdale/matrixlab-nostation-idle-game/releases/latest)下載兩個檔案：
  - **主晶片檔**：`nostation-main-….uf2`
  - **ESP32 檔**：`nostation-esp32-….uf2`
- 一支手機，和 2.4 GHz 的 WiFi。
- 建議先從[官方說明書](https://matrixlab.notion.site/nostation-manual)下載原廠韌體 `nostation_20251117.uf2` 收好，想換回原廠時用。

> 這套韌體在作者自己的鍵盤上成功執行，但**不保證每一台都能成功**，請自行評估風險。
>
> 只能用在 NOSTATION。不要拖來路不明的 `.uf2`：錯的檔案可能讓鍵盤救不回來。

## 刷之前，可以請 AI 幫忙查驗
能在你電腦上執行指令的 AI 助理（例如 Claude Code），可以先幫你核對，降低刷錯檔案的風險。把下面這段貼給它：

```text
我想把這個專案的韌體刷到我的 Matrix Lab NOSTATION 鍵盤。
請先讀專案的 AGENTS.md、docs/quickstart.md 和 docs/recovery.md，然後只做檢查，不要刷機，也不要寫入任何東西：
1. 核對我下載的兩個 .uf2：SHA-256 和 release 頁面寫的相同；主晶片檔的寫入位址全部在 0x08020000 之後，識別碼是 0x57755A57；ESP32 檔的識別碼是 0xD42BA06C。
2. 確認接在電腦上的是 NOSTATION（USB 4D58:5748），並列出其他 Matrix 鍵盤，提醒我不要弄混。
3. 確認我已經備份鍵位與燈光，也有原廠韌體 nostation_20251117.uf2。
4. 告訴我哪裡不符合、壞了要怎麼救。有任何一項不確定，就請我先停下來。
```

AI 也可能出錯，查驗能降低風險，不能保證成功。真正要刷的時候，由你自己動手。

## 1. 存下鍵位與燈光
打開 https://config.matrix-lab.com/ ，選「File」→「Save current layout...」存下鍵位，燈光拍照記下，然後關掉網頁。

**下一步一進 `BOOT`，鍵位和燈光就會被清掉。**

## 2. 刷主晶片
1. 拔線，**按住左上角 `ESC` 再插線**。
2. 電腦出現 `BOOT` 磁碟，把**主晶片檔**拖進去。這時鍵盤螢幕全黑是正常的。
3. 約 10 秒後 `BOOT` 自己消失，鍵盤重新啟動。

約 12 秒後，螢幕顯示 `ESP32 NOT RUNNING`。這是正常的，因為下一步才要刷 ESP32。

## 3. 刷 ESP32
1. **按住右下角的鍵，再按左邊中間那顆**，然後放開。
2. 電腦出現 `ESP BOOT` 磁碟。等螢幕顯示 `DRAG THE ESP32 .UF2`，把 **ESP32 檔**拖進去。
3. 螢幕會走百分比，約 1 分鐘。顯示 `DONE, RESTARTING` 就完成了，鍵盤會自己重新啟動。

![刷 ESP32 時鍵盤螢幕的變化](images/esp-boot.gif)

失敗的話，重做這一步就好。

## 4. 設定 WiFi
1. 鍵盤螢幕會顯示熱點名稱 `Matrix Nostation` 和密碼，用手機連上它。
2. 手機瀏覽器開 `http://192.168.4.1`。
3. 按「搜尋」，選家裡的 WiFi，輸入密碼，按「儲存並重新開機」。

時鐘頁的時間變正確，就代表連上了。

## 5. 還原鍵位
1. 回到 https://config.matrix-lab.com/ ，選「File」→「Load saved layout...」載入第 1 步存的檔案，再照照片設回燈光。
2. 舊的鍵位檔裡沒有 `ESP BOOT` 這顆鍵，要自己放回去，**以後更新要用到**：

![在改鍵網頁放 ESP BOOT 鍵](images/keymap-esp-boot.png)

點層 `1` → 點要放的位置 → 選「User/自定义按键」分頁 → 按 `ESP BOOT`。立即生效，不用儲存。

## 完成，試試看
| 做什麼 | 按哪裡 |
|---|---|
| 換螢幕頁 | 換頁鍵（預設右上角） |
| 放招 | 最下排第 2 到第 8 顆：按一下放小招，連按兩下放大招 |
| 計時器 | 右邊數來第二欄的三顆 |
| 持續喚醒（電腦螢幕不自動關） | 最上排、左邊數來第二顆 |

- 這些鍵同時還是會打字到電腦，建議在改鍵網頁設成空鍵，功能不受影響。
- 之後要改設定，在同一個 WiFi 開 `http://nostation.local`；打不開就換到時鐘頁看 IP，會顯示 5 秒。

## 之後更新
- **只更新 ESP32**：做第 3 步，按你自己放 `ESP BOOT` 的位置。WiFi、鍵位、燈光都會保留。
- **更新主晶片**：做第 1、2、5 步。

## 換回原廠
做第 1、2 步，拖的檔案換成 `nostation_20251117.uf2`，再還原鍵位。
