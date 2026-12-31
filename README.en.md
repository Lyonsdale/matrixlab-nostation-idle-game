[繁體中文](README.md) | [简体中文](README.zh-CN.md) | **English**

# NOSTATION Idle Game

Turns the small screen on the Matrix Lab NOSTATION (a 30-key macropad) into a pixel animation that fights monsters on its own. Press a key to cast a skill, press it twice to unleash the ultimate.

![Idle game](docs/images/hero.gif)

> [!WARNING]
> **This firmware runs successfully on the author's own NOSTATION, but there is no guarantee that it will work on every unit.**
> It has been tried on that one keyboard only. Other hardware batches or stock firmware versions may differ. Flashing firmware carries risk, so decide for yourself. Before you start, read [how to recover](docs/manual.en.md#8-troubleshooting) and have the stock firmware ready.
>
> Checking things with an AI assistant can lower the risk: have it read [AGENTS.md](AGENTS.md) first, then let it verify your files and your keyboard. [Here is a prompt you can paste](docs/manual.en.md#9-appendix-have-an-ai-check-before-you-flash).

The NOSTATION has an ESP32-C3 on board that ships empty. This project puts it to work: it draws the screen at 30 frames per second and handles WiFi, time sync and the info display. The stock firmware stays, so typing, lighting and the official keymap page keep working.

## Features
- **An idle game just to look at**: a witch walks on and fights by herself. No stats, no losing. 128x56, monochrome, pixels are either on or off.
- **Seven skill keys**: tap for a skill, hold to repeat it, press twice within 0.25 seconds for the ultimate.
- **Timer**: the witch dozes by a campfire, from 1 to 99 minutes.
- **Clock page**: date, time, temperature and humidity above a sea that splashes when you press keys. It can also show two numbers of your own, such as CPU and disk usage. You pick the names and send them from a web page or with one command.
- **Keep awake**: stops the computer from turning its screen off. Toggle it with a key, or set a duration or an end time on the web page.
- **Settings page**: set up WiFi from your phone, no app needed.
- **Not tied to a device**: no signature and no shared password. The same file works on any NOSTATION.

## Do I need WiFi?
**No.** WiFi only adds a few extras. Everything else works without it.

| Works without WiFi | Needs WiFi |
|---|---|
| Stock features such as typing, lighting and remapping | Automatic time sync |
| Idle game, skills, timer | The settings page on your phone or computer |
| The keep-awake key | Setting a keep-awake duration from the web page or with a command |
| Temperature and humidity | Your own numbers on the clock page |
| Clock (set the time on the official keymap page, again after each power loss) | |

## Keys
![Game keys: skills on the bottom row, timer in the second column from the right, keep awake second from the left on the top row](docs/images/keys.en.png)

| Set where | What |
|---|---|
| **Fixed in the firmware, cannot be moved** | The seven skills, the three timer keys, keep awake |
| **Official keymap page** | What each key types; where the page, `ESP BOOT`, `BOOT`, layer and macro keys go; lighting, time sync |
| **The keyboard's own settings page** (needs WiFi) | WiFi, `nostation.local` on/off, how long keep awake stays on, your own numbers on the clock page |

The fixed keys go by **position**, no matter what you mapped to them on the keymap page, so the computer still receives whatever they normally type. We suggest setting them to empty keys. The game works all the same.

## Skills
| Skill (tap) | Ultimate (press twice) |
|---|---|
| **Ice Spikes**<br>![Ice Spikes](docs/images/skill_1.gif) | **Blizzard**<br>![Blizzard](docs/images/ult_1.gif) |
| **Fireball**<br>![Fireball](docs/images/skill_2.gif) | **Meteor**<br>![Meteor](docs/images/ult_2.gif) |
| **Lightning**<br>![Lightning](docs/images/skill_3.gif) | **Thunderstorm**<br>![Thunderstorm](docs/images/ult_3.gif) |
| **Crescent Wave**<br>![Crescent Wave](docs/images/skill_4.gif) | **Beam**<br>![Beam](docs/images/ult_4.gif) |
| **Greatsword**<br>![Greatsword](docs/images/skill_5.gif) | **Sword Rain**<br>![Sword Rain](docs/images/ult_5.gif) |
| **Trapdoor**<br>![Trapdoor](docs/images/skill_6.gif) | **Black Hole**<br>![Black Hole](docs/images/ult_6.gif) |
| **Light Bow**<br>![Light Bow](docs/images/skill_7.gif) | **Road Roller**<br>![Road Roller](docs/images/ult_7.gif) |

## Twelve scenes
Snowfield, desert, forest and town, each by day, at dusk or in bad weather, and at night. The scene changes after every 100 monsters.

![Scenes](docs/images/scenes.gif)

## Timer and clock
| Timer | Clock page |
|---|---|
| ![Timer](docs/images/timer.gif) | ![Clock](docs/images/clock.gif) |

## Do the stock features still work?
Mostly, yes. The screen has five pages and only the first two are replaced:

![The five screen pages: stock on top, after flashing below](docs/images/pages.en.gif)

| Stock feature | After flashing |
|---|---|
| Typing, remapping, layers, macros, lighting, USB ports | Works as before |
| Temperature/humidity, USB and overview pages | Work as before |
| `Screen DISK` | Works as before |
| Custom image page (page 1) | **Not available**: replaced by the idle game. Images you upload are not shown |
| Stock "Time" page (page 2) | **Replaced** by the new clock page. Two stock pages show the time and **only this one is replaced**. The other one, "Overview" (page 5), is untouched and still shows the stock time |

### Does the official keymap page still work?
Yes. Open https://config.matrix-lab.com/ as usual:

| On that page | Works? |
|---|---|
| Remapping, placing the `ESP BOOT` key | Yes |
| Lighting settings | Yes |
| Time sync | Yes |
| Saving and loading keymaps | Yes |
| Uploading a custom image | It uploads, but the screen does not show it |
| Firmware import/update (「导入／更新」) | **Better not**: there is currently no update file for the NOSTATION. Always update by dragging a file onto `BOOT`. If the keyboard stops responding after pressing it, enter `BOOT` and flash it again |

To get everything back, flash the stock firmware again. The [user manual](docs/manual.en.md#what-was-changed-in-the-main-chip-firmware) lists what was changed in the main chip firmware.

## Documentation
Apart from the quick start and the user manual, the documents are in Traditional Chinese only for now.

| | |
|---|---|
| **[Quick start](docs/quickstart.en.md)** | Drag two files, about 5 minutes. Get the files from the [release page](https://github.com/Lyonsdale/matrixlab-nostation-idle-game/releases/latest) |
| [User manual](docs/manual.en.md) | Every step in detail, keys, settings, troubleshooting |
| [AGENTS.md](AGENTS.md) | For AI assistants. If you want to modify or build it yourself, have your AI read this first |
| [Build from source](docs/build.md) | From source code to the keyboard, step by step |
| [Recovery](docs/recovery.md) | How to bring it back when something breaks |
| [Hardware and protocol](docs/hardware.md), [plugin](docs/plugin.md) | Pins, addresses, how the keyboard talks to the ESP32 |
| [ESP BOOT](docs/esp-boot.md) | How updating the ESP32 by dragging a file works, and what has been verified |
| [Lessons learned](docs/lessons.md) | What this project taught us |
| [Architecture](docs/architecture.md) | Which file does what and how the parts fit together |

## Please note
- [AGENTS.md](AGENTS.md) lists what was tested on hardware and what was only simulated.
- The stock firmware is not included. Download it from Matrix Lab. This is not an official Matrix Lab project.

## License
The stock firmware is built on Vial/QMK, so this project uses a license from the same family: [GPL-3.0-or-later](LICENSE). The character close-up in the ultimates is the author's artwork and is not covered by the GPL. Other components and their licenses are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
