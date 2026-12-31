**繁體中文** | [简体中文](README.zh-CN.md) | [English](README.en.md)

# NOSTATION 掛機打怪

把 Matrix Lab NOSTATION（30 鍵 macropad）上的小螢幕，變成一個會自己打怪的像素動畫。按鍵就放招，連按兩下放大招。

![掛機打怪](docs/images/hero.gif)

> [!WARNING]
> **這套韌體已經在作者自己的 NOSTATION 上成功執行，但不保證每一台都能成功。**
> 目前只在這一把鍵盤上試過，不同批次的硬體或原廠韌體版本可能不一樣。刷韌體有風險，請自行評估；動手前先看[怎麼救回來](docs/manual.md#8-疑難排解)，並準備好原廠韌體。
>
> 搭配 AI 助理查驗可以降低風險：請它先讀 [AGENTS.md](AGENTS.md)，再幫你核對檔案和鍵盤是否符合。[這裡有一段話可以直接貼給它](docs/quickstart.md#刷之前可以請-ai-幫忙查驗)。

NOSTATION 板上有一顆 ESP32-C3，出廠時裡面是空的。這個專案把它用起來：由它畫出每秒 30 格的畫面，並負責 WiFi、對時和資訊顯示。原廠韌體保留，打字、燈光、改鍵網頁都照常使用。

## 功能
- **純觀賞的掛機畫面**：魔女自動前進打怪，沒有數值、不會輸。128x56、單色、只有亮和不亮。
- **七顆招式鍵**：按一下放小招，按住連發，0.25 秒內連按兩下放大招。
- **計時器**：營火旁打瞌睡的魔女，1 到 99 分鐘。
- **時鐘頁**：日期時間、溫濕度，下面是一片會因按鍵濺起水花的海。還能顯示兩個你自己的數字，例如 CPU、硬碟用量，名稱自己取，用網頁或一行指令送。
- **持續喚醒**：不讓電腦螢幕自動關閉。按一顆鍵開關，也能從網頁設定開多久或開到幾點。
- **設定網頁**：手機就能設定 WiFi，不用裝程式。
- **不綁裝置**：沒有簽章、沒有共用密碼，同一個檔案可以燒到任何一把。

## 招式
| 小招（按一下） | 大招（連按兩下） |
|---|---|
| **冰刺**<br>![冰刺](docs/images/skill_1.gif) | **暴風雪**<br>![暴風雪](docs/images/ult_1.gif) |
| **火球**<br>![火球](docs/images/skill_2.gif) | **隕石**<br>![隕石](docs/images/ult_2.gif) |
| **閃電**<br>![閃電](docs/images/skill_3.gif) | **雷雲落雷**<br>![雷雲落雷](docs/images/ult_3.gif) |
| **月牙波**<br>![月牙波](docs/images/skill_4.gif) | **光束**<br>![光束](docs/images/ult_4.gif) |
| **大劍劈砍**<br>![大劍劈砍](docs/images/skill_5.gif) | **劍雨連射**<br>![劍雨連射](docs/images/ult_5.gif) |
| **地面打開**<br>![地面打開](docs/images/skill_6.gif) | **黑洞**<br>![黑洞](docs/images/ult_6.gif) |
| **光弓**<br>![光弓](docs/images/skill_7.gif) | **壓路機**<br>![壓路機](docs/images/ult_7.gif) |

## 十二種場景
雪地、沙漠、森林、城鎮，各有白天、天氣或傍晚、晚上。每打倒 100 隻換一個。

![場景](docs/images/scenes.gif)

## 計時器與時鐘
| 計時器 | 時鐘頁 |
|---|---|
| ![計時器](docs/images/timer.gif) | ![時鐘](docs/images/clock.gif) |

## 原廠功能還能用嗎
大部分都照舊。螢幕共五頁，只換掉前兩頁：

![五個螢幕頁：上排是原廠，下排是刷了之後](docs/images/pages.gif)

| 原廠功能 | 刷了之後 |
|---|---|
| 打字、改鍵、換層、巨集、燈光、USB 孔 | 照常 |
| 溫濕度、USB、總覽三頁 | 照常 |
| `Screen DISK` | 照常 |
| 自訂圖頁（第 1 頁） | **不能用**：換成掛機打怪，上傳的圖不會顯示 |
| 原廠「時間」頁（第 2 頁） | **被取代**：換成新的時鐘頁。原廠有兩頁會顯示時間，**只換掉這一頁**；另一頁「總覽」（第 5 頁）沒有動，照樣看得到原廠的時間 |
| 官方網頁的韌體更新 | **不要用**：可能抹掉執行中的韌體 |

想全部恢復，把原廠韌體刷回去就好。主晶片韌體實際改了哪些地方，寫在[操作說明](docs/manual.md#主晶片韌體改了什麼)。

## 文件
| | |
|---|---|
| **[快速部署](docs/quickstart.md)** | 拖兩個檔案、用手機設定 WiFi，約 5 分鐘。檔案在 [release 頁面](https://github.com/Lyonsdale/matrixlab-nostation-idle-game/releases/latest) |
| [操作說明](docs/manual.md) | 每一步的細節、按鍵、設定、疑難排解 |
| [AGENTS.md](AGENTS.md) | 給 AI 助理的說明。想自己改或自己編譯，叫你的 AI 先讀這份 |
| [從原始碼編譯](docs/build.md) | 從原始碼編譯，一步一步裝到鍵盤 |
| [救援](docs/recovery.md) | 壞了怎麼救回來 |
| [硬體與協議](docs/hardware.md)、[外掛](docs/plugin.md) | 腳位、位址、鍵盤和 ESP32 怎麼溝通 |
| [ESP BOOT](docs/esp-boot.md) | 用拖檔案更新 ESP32 的做法與驗證進度 |
| [經驗與踩過的坑](docs/lessons.md) | 做這個專案學到的事 |
| [程式架構](docs/architecture.md) | 每個功能在哪個檔案、各部分怎麼接在一起 |

## 注意
- 哪些在實機試過、哪些只有模擬，寫在 [AGENTS.md](AGENTS.md)。
- 這裡不附原廠韌體，要自己從 Matrix Lab 官方下載。這不是 Matrix Lab 的官方專案。

## 授權
原廠韌體以 Vial／QMK 為核心，所以本專案採用相同體系的授權：[GPL-3.0-or-later](LICENSE)。大招的人物特寫是作者的美術，不在 GPL 範圍內。用到的其他程式、美術與各自的授權列在 [THIRD_PARTY.md](THIRD_PARTY.md)。
