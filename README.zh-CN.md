[繁體中文](README.md) | **简体中文** | [English](README.en.md)

# NOSTATION 挂机打怪

把 Matrix Lab NOSTATION（30 键 macropad）上的小屏幕，变成一个会自己打怪的像素动画。按键就放招，连按两下放大招。

![挂机打怪](docs/images/hero.gif)

> [!WARNING]
> **这套固件已经在作者自己的 NOSTATION 上成功执行，但不保证每一台都能成功。**
> 目前只在这一把键盘上试过，不同批次的硬件或原厂固件版本可能不一样。刷固件有风险，请自行评估；动手前先看[怎么救回来](docs/manual.zh-CN.md#8-故障排除)，并准备好原厂固件。
>
> 搭配 AI 助手查验可以降低风险：请它先读 [AGENTS.md](AGENTS.md)，再帮你核对文件和键盘是否符合。[这里有一段话可以直接粘贴给它](docs/quickstart.zh-CN.md#刷之前可以请-ai-帮忙查验)。

NOSTATION 板上有一颗 ESP32-C3，出厂时里面是空的。这个项目把它用起来：由它画出每秒 30 格的画面，并负责 WiFi、对时和信息显示。原厂固件保留，打字、灯光、改键网页都照常使用。

## 功能
- **纯观赏的挂机画面**：魔女自动前进打怪，没有数值、不会输。128x56、单色、只有亮和不亮。
- **七颗招式键**：按一下放小招，按住连发，0.25 秒内连按两下放大招。
- **计时器**：营火旁打瞌睡的魔女，1 到 99 分钟。
- **时钟页**：日期时间、温湿度，下面是一片会因按键溅起水花的海。还能显示两个你自己的数字，例如 CPU、硬盘用量，名称自己取，用网页或一行指令送。
- **持续唤醒**：不让电脑屏幕自动关闭。按一颗键开关，也能从网页设置开多久或开到几点。
- **设置网页**：手机就能设置 WiFi，不用装程序。
- **不绑设备**：没有签名、没有共用密码，同一个文件可以烧到任何一把。

## 招式
| 小招（按一下） | 大招（连按两下） |
|---|---|
| **冰刺**<br>![冰刺](docs/images/skill_1.gif) | **暴风雪**<br>![暴风雪](docs/images/ult_1.gif) |
| **火球**<br>![火球](docs/images/skill_2.gif) | **陨石**<br>![陨石](docs/images/ult_2.gif) |
| **闪电**<br>![闪电](docs/images/skill_3.gif) | **雷云落雷**<br>![雷云落雷](docs/images/ult_3.gif) |
| **月牙波**<br>![月牙波](docs/images/skill_4.gif) | **光束**<br>![光束](docs/images/ult_4.gif) |
| **大剑劈砍**<br>![大剑劈砍](docs/images/skill_5.gif) | **剑雨连射**<br>![剑雨连射](docs/images/ult_5.gif) |
| **地面打开**<br>![地面打开](docs/images/skill_6.gif) | **黑洞**<br>![黑洞](docs/images/ult_6.gif) |
| **光弓**<br>![光弓](docs/images/skill_7.gif) | **压路机**<br>![压路机](docs/images/ult_7.gif) |

## 十二种场景
雪地、沙漠、森林、城镇，各有白天、天气或傍晚、晚上。每打倒 100 只换一个。

![场景](docs/images/scenes.gif)

## 计时器与时钟
| 计时器 | 时钟页 |
|---|---|
| ![计时器](docs/images/timer.gif) | ![时钟](docs/images/clock.gif) |

## 原厂功能还能用吗
大部分都照旧。屏幕共五页，只换掉前两页：

![五个屏幕页：上排是原厂，下排是刷了之后](docs/images/pages.zh-CN.gif)

| 原厂功能 | 刷了之后 |
|---|---|
| 打字、改键、切层、宏、灯光、USB 孔 | 照常 |
| 温湿度、USB、总览三页 | 照常 |
| `Screen DISK` | 照常 |
| 自定义图页（第 1 页） | **不能用**：换成挂机打怪，上传的图不会显示 |
| 原厂“时间”页（第 2 页） | **被取代**：换成新的时钟页。原厂有两页会显示时间，**只换掉这一页**；另一页“总览”（第 5 页）没有动，照样看得到原厂的时间 |
| 官方网页的固件更新 | **不要用**：可能抹掉运行中的固件 |

想全部恢复，把原厂固件刷回去就好。主芯片固件实际改了哪些地方，写在[操作说明](docs/manual.zh-CN.md#主芯片固件改了什么)。

## 文档
除快速部署和操作说明外，其他文档目前只有繁体中文。

| | |
|---|---|
| **[快速部署](docs/quickstart.zh-CN.md)** | 拖两个文件、用手机设置 WiFi，约 5 分钟。文件在 [release 页面](https://github.com/Lyonsdale/matrixlab-nostation-idle-game/releases/latest) |
| [操作说明](docs/manual.zh-CN.md) | 每一步的细节、按键、设置、故障排除 |
| [AGENTS.md](AGENTS.md) | 给 AI 助手的说明。想自己改或自己编译，叫你的 AI 先读这份 |
| [从源代码编译](docs/build.md) | 从源代码编译，一步一步装到键盘 |
| [救援](docs/recovery.md) | 坏了怎么救回来 |
| [硬件与协议](docs/hardware.md)、[插件](docs/plugin.md) | 引脚、地址、键盘和 ESP32 怎么通信 |
| [ESP BOOT](docs/esp-boot.md) | 用拖文件更新 ESP32 的做法与验证进度 |
| [经验与踩过的坑](docs/lessons.md) | 做这个项目学到的事 |
| [程序架构](docs/architecture.md) | 每个功能在哪个文件、各部分怎么接在一起 |

## 注意
- 哪些在实机试过、哪些只有模拟，写在 [AGENTS.md](AGENTS.md)。
- 这里不附原厂固件，要自己从 Matrix Lab 官方下载。这不是 Matrix Lab 的官方项目。

## 授权
原厂固件以 Vial／QMK 为核心，所以本项目采用相同体系的授权：[GPL-3.0-or-later](LICENSE)。大招的人物特写是作者的美术，不在 GPL 范围内。用到的其他程序、美术与各自的授权列在 [THIRD_PARTY.md](THIRD_PARTY.md)。
