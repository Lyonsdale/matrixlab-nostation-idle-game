[繁體中文](quickstart.md) | [简体中文](quickstart.zh-CN.md) | **English**

# Quick start

Drag two files and set up WiFi on your phone. It takes about 5 minutes and needs no tools. For details and troubleshooting, see the [user manual](manual.en.md).

## What you need
- The keyboard plugged directly into the computer. Do not unplug it (except in step 2) or switch a USB switch along the way.
- Two files from the [release page](https://github.com/Lyonsdale/matrixlab-nostation-idle-game/releases/latest):
  - **Main chip file**: `nostation-main-….uf2`
  - **ESP32 file**: `nostation-esp32-….uf2`
- A phone and a 2.4 GHz WiFi network.
- We suggest downloading the stock firmware `nostation_20251117.uf2` from the [official manual](https://matrixlab.notion.site/nostation-manual) first, in case you want to go back.

> This firmware runs successfully on the author's own keyboard, but **there is no guarantee that it will work on every unit**. Flash at your own risk.
>
> For the NOSTATION only. Never drag `.uf2` files from unknown sources: a wrong file can leave the keyboard beyond recovery.

## Have an AI check before you flash
An AI assistant that can run commands on your computer (Claude Code, for example) can check things first and lower the risk of flashing the wrong file. Paste this:

```text
I want to flash this project's firmware to my Matrix Lab NOSTATION keyboard.
Read the project's AGENTS.md, docs/quickstart.en.md and docs/recovery.md first. Then only check things. Do not flash and do not write anything:
1. Check the two .uf2 files I downloaded: the SHA-256 matches the release page; in the main chip file, every write address is at or above 0x08020000 and the family ID is 0x57755A57; in the ESP32 file, the family ID is 0xD42BA06C.
2. Confirm that the connected keyboard is a NOSTATION (USB 4D58:5748), and list any other Matrix keyboards so I do not mix them up.
3. Confirm that I have backed up my keymap and lighting, and that I have the stock firmware nostation_20251117.uf2.
4. Tell me what does not match and how to recover if something breaks. If anything is uncertain, ask me to stop.
```

An AI can be wrong too. Checking lowers the risk but does not guarantee success. When it is time to flash, do it yourself.

## 1. Save your keymap and lighting
Open https://config.matrix-lab.com/ , choose "File" → "Save current layout..." to save your keymap, take photos of the lighting settings, then close the page.

**The next step erases the keymap and the lighting as soon as you enter `BOOT`.**

## 2. Flash the main chip
1. Unplug the keyboard, then **hold `ESC` (top left) while plugging it back in**.
2. A `BOOT` drive appears on the computer. Drag the **main chip file** onto it. The keyboard screen is black at this point, which is normal.
3. After about 10 seconds `BOOT` disappears by itself and the keyboard restarts.

About 12 seconds later the screen shows `ESP32 NOT RUNNING`. That is normal, because the ESP32 comes next.

## 3. Flash the ESP32
1. **Hold the bottom-right key and press the middle key on the left edge**, then release both.
2. An `ESP BOOT` drive appears on the computer. Wait until the screen shows `DRAG THE ESP32 .UF2`, then drag the **ESP32 file** onto it.
3. The screen counts up to 100% in about 1 minute. When it shows `DONE, RESTARTING` you are finished, and the keyboard restarts by itself.

![What the keyboard screen shows while flashing the ESP32](images/esp-boot.gif)

If it fails, just repeat this step.

## 4. Set up WiFi
1. The keyboard screen shows the hotspot name `Matrix Nostation` and its password. Join it with your phone.
2. Open `http://192.168.4.1` in the phone's browser.
3. Press 「搜尋」 (Search), pick your home WiFi, enter its password and press 「儲存並重新開機」 (Save and restart).

When the clock page shows the correct time, you are connected.

## 5. Restore your keymap
1. Go back to https://config.matrix-lab.com/ , choose "File" → "Load saved layout..." and load the file from step 1. Then set the lighting again from your photos.
2. Your old keymap file has no `ESP BOOT` key, so put it back yourself. **You need it for future updates:**

![Placing the ESP BOOT key on the keymap page](images/keymap-esp-boot.png)

Click layer `1` → click the key position you want → open the "User/自定义按键" tab → click `ESP BOOT`. It takes effect at once, there is nothing to save.

## Done, try it out
| What | Where |
|---|---|
| Switch screen pages | The page key (top right by default) |
| Cast skills | Bottom row, keys 2 to 8: tap for a skill, press twice for the ultimate |
| Timer | The three keys in the second column from the right |
| Keep awake (the computer screen stays on) | Top row, second key from the left |

- These keys still type on the computer as well. We suggest setting them to empty keys on the keymap page. The functions keep working.
- To change settings later, open `http://nostation.local` on the same WiFi. If it does not open, switch to the clock page, which shows the IP address for 5 seconds.

## Updating later
- **ESP32 only**: do step 3, using the position where you placed `ESP BOOT`. WiFi, keymap and lighting are kept.
- **Main chip**: do steps 1, 2 and 5.

## Going back to stock
Do steps 1 and 2 with `nostation_20251117.uf2` instead, then restore your keymap.
