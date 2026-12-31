# 授權與第三方程式 / Licenses and third-party code

本專案自己寫的程式以 **GPL-3.0-or-later** 授權，全文在 [LICENSE](LICENSE)。
Code written for this project is licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE).

**美術不在 GPL 範圍內 / Artwork is not covered by the GPL**
大招開頭的人物特寫（`game/art3.txt`、`game/art3_shut.txt`，以及 `esp32/main/game_data.h` 裡的 `GD_ART`、`GD_SHUT`）著作權屬於本專案作者，保留所有權利，只授權隨本專案一起使用與散布，不可單獨取用或用在別的作品。
想完全照 GPL 使用的人，刪掉那兩個 `.txt` 再執行 `python3 tools/gen_game_data.py`：程式照常運作，特寫的位置會是空的；也可以放自己的 256x112 點陣圖。
The character close-up shown at the start of an ultimate (the files and tables above) is copyrighted by the project author, all rights reserved. It may only be used and distributed as part of this project. To use everything under the GPL, delete the two `.txt` files and run `python3 tools/gen_game_data.py`. The program still works, and the close-up is simply empty.

選 GPL 是因為主晶片的韌體以 Vial／QMK 為核心，它們是 GPL-2.0-or-later；選第 3 版是因為 ESP32 端用到的 ESP-IDF 是 Apache-2.0，和第 3 版相容，和第 2 版不相容。

| 用到什麼 / Component | 授權 / License | 用在哪裡 / Used in | 在倉庫裡嗎 / Included here |
|---|---|---|---|
| [vial-qmk](https://github.com/vial-kb/vial-qmk)（Vial、QMK、TMK） | GPL-2.0-or-later | 原廠韌體與最小版韌體的鍵盤核心；兩端畫面用的 `glcdfont.c` 字型 | 否，編譯時下載 |
| [AMK](https://github.com/yulei/amk) | BSD-3-Clause | 最小版與工具韌體的底層；向量表與刷機記號的做法 | 否，編譯時下載 |
| [TinyUSB](https://github.com/hathach/tinyusb) | MIT | 原廠韌體與最小版韌體的 USB | 否，編譯時下載 |
| [ESP-IDF](https://github.com/espressif/esp-idf) | Apache-2.0 | ESP32 韌體 | 否，編譯時下載 |
| [espressif/mdns](https://components.espressif.com/components/espressif/mdns) | Apache-2.0 | `nostation.local` | 否，編譯時下載 |
| Matrix Lab NOSTATION 原廠韌體 | Matrix Lab 所有 | 外掛附加在它後面 | 否，自己從官方下載 |

NOSTATION 是 Matrix Lab 的產品。這不是 Matrix Lab 的官方專案。
NOSTATION is a product of Matrix Lab. This is not an official Matrix Lab project.
