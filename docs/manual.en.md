[繁體中文](manual.md) | [简体中文](manual.zh-CN.md) | **English**

> Both firmware files run on the author's keyboard. **Parts marked ⚠ have not been confirmed on hardware**. They are based on the code or on simulation.

# NOSTATION Idle Game Firmware: User Manual

This firmware turns the small screen of the Matrix Lab NOSTATION into a pixel animation that fights monsters on its own. It also adds a timer, a clock and a keep-awake function. Typing, lighting and the official keymap page work as before.

To install it you drag files and press keys. No programming needed, and WiFi is optional.

A release has two files. Go by the names on the download page:

| Called here | What it is for | Drag it to |
|---|---|---|
| **Main chip file** (`.uf2`) | The keyboard itself | `BOOT` |
| **ESP32 file** (`.uf2`) | Screen and WiFi | `ESP BOOT` |

---

If you just want to get it installed, the [quick start](quickstart.en.md) page is enough.

---

## 1. Before you start

### What gets changed
- **Main chip**: replaced with "stock firmware 2025-11-17 plus a plugin". The next two sections explain what was changed and what that means for the stock features.
- **ESP32** (the small chip inside the keyboard that handles the screen and WiFi): this firmware is written to it. The author's keyboard shipped with this chip empty. If yours contains something, the files here cannot bring it back after it is overwritten.

### Do the stock features still work?
**Mostly, yes. Only the first two of the five screen pages are replaced.**

![The five screen pages: stock on top, after flashing below](images/pages.en.gif)

The top row shows the five stock pages, the bottom row shows them after flashing. The picture comes from a simulator, with sample time and temperature values.

| Stock feature | After flashing |
|---|---|
| Typing, remapping, layers, macros, lighting, USB ports | Works as before |
| Temperature/humidity, USB and overview pages | Work as before |
| `Screen DISK` | Works as before |
| Custom image page (page 1) | **Not available**: replaced by the idle game. Images uploaded on the web page are not shown, but the image file is still there |
| Stock "Time" page (page 2) | **Replaced** by the new clock page. Two stock pages show the time and **only this one is replaced**. The other one, "Overview" (page 5), is untouched and still shows the stock time |
| Firmware import/update buttons (「导入／更新」) on the official keymap page | **Better not to press them**: they update the main chip through the web page, and there is currently no update file for the NOSTATION. Always update by dragging a file onto `BOOT`. If the keyboard stops responding after pressing them, enter `BOOT` and flash it again. Remapping, lighting and time sync on the same page are safe to use |

What works differently:
- Once WiFi is set up, the time is corrected automatically. You no longer need to sync it on the web page.
- When you press a key in a skill, timer or keep-awake position, whatever that key normally does happens too (see section 4).

To get everything back, flash the stock firmware again (see section 7).

⚠ "Works as before" has not been checked item by item on hardware. That the three pages are unchanged was verified pixel by pixel in a simulator.

### What was changed in the main chip firmware
The main chip file is **stock firmware version `20251117` with a plugin attached to the end**. It is not a rewrite, which is why most stock features stay the same.

| What changed | What it is for |
|---|---|
| The plugin draws the first and second screen pages | Shows the game and the clock sent by the ESP32. The other three pages are still drawn by the stock code |
| Connects to the ESP32 on the board | Receives the picture, and tells the ESP32 the key positions, temperature, humidity and whether the computer is asleep |
| One more key, `ESP BOOT` | Added to the list on the keymap page. By default it sits on layer 1, right below `BOOT` |
| One more drive, `ESP BOOT` | Takes the file you drag in and writes it to the ESP32 |
| A few extra checks at startup | Holding `ESC` enters `BOOT`, and a stuck sensor is released automatically |
| Recovers from crashes | Restarts by itself after about 30 seconds. After 3 crashes in a row the plugin turns itself off and the keyboard works like stock |
| Keeps the time in sync | With WiFi, the ESP32 gets the time from the network and sets the keyboard's clock. Without WiFi, the keyboard's clock is sent to the ESP32 to be shown |

The stock code is about 177 KB, and less than 2 KB of it was changed. Almost all of that is the key list used by the keymap page. In the program itself only 36 bytes were changed, to route a few places to the plugin. The plugin is about 15 KB and sits in the empty space after the stock code.

**About privacy:**
- The ESP32 only learns which key position was pressed, **not what you type**. It does not record which keys, only counts how many presses there were.
- The ESP32 can ask the keyboard to press keys. Right now this is **only used to send the "wake" signal** for keep awake. Neither the web page nor the commands can use it to type.

**Not touched:** the `BOOT` flashing program, how the keymap and lighting are stored, and the stock code for typing, lighting and the USB ports.

To see exactly where each change is, read the [technical notes on the plugin](plugin.md) (Traditional Chinese).

### Risks
- This is not official Matrix Lab firmware. Flashing carries risk, and so far this has been used on one keyboard only.
- **It is only for the NOSTATION.** Do not flash it to any other keyboard from the same maker.
- If other Matrix keyboards are connected, put only the NOSTATION into flashing mode.
- **Only drag files from the release, or the official stock firmware.** Never drag `.uf2` files meant for other keyboards or from unknown sources. `BOOT` does not check where a file wants to be written. A wrong file can overwrite the flashing function itself, and then the keyboard cannot be recovered.
- If flashing goes wrong, holding ESC while plugging in usually gets you back. Whether this works when the firmware is badly damaged has not been verified.

### Get the stock firmware (for going back)
1. Open the official manual: https://matrixlab.notion.site/nostation-manual .
2. Under "固件更新" (firmware update), download `nostation_20251117.uf2`.
3. Keep this file.

This firmware is based on version `20251117`. If your keyboard already runs a newer stock version, installing this takes you back to the features of `20251117`.

### Save your keymap and lighting
**Entering `BOOT` resets the keymap and the lighting to defaults.** They are erased before you drag any file. Save them **before** you enter `BOOT`:

1. ⚠ Open https://config.matrix-lab.com/ in Chrome or Edge and connect the keyboard.
2. ⚠ Choose "File" → "Save current layout..." and save the keymap file (`.vil`).
3. Photograph or write down the lighting settings page by page.
4. Close the web page.

---

## 2. First installation

Order: main chip → ESP32 → restore the keymap.

**While flashing**, do not unplug the keyboard and do not switch a USB switch.

### Step 1: flash the main chip

Make sure you have saved your keymap and lighting as described in section 1.

1. Unplug the keyboard's USB cable.
2. Hold down `ESC` at the top left.
3. Keep holding it and plug the cable in. A drive named `BOOT` appears on the computer. Release `ESC`.
   - The keyboard screen is completely black at this point. That is normal.
4. Drag the **main chip file** onto `BOOT`. Only one file at a time.
5. Wait about 10 seconds. `BOOT` disappears by itself and the keyboard restarts.

The computer may complain that the device was not ejected properly. That is normal.

⚠ The keyboard screen then shows `WAIT FOR ESP32` or `ESP32 READY..`. About 12 seconds after starting it shows `ESP32 NOT RUNNING` and a small picture of the keyboard. That is normal, because the ESP32 has no firmware yet.

⚠ If you drag the ESP32 file onto `BOOT` by mistake, nothing is written. Just drag the main chip file instead.

### Step 2: flash the ESP32

The freshly flashed main chip uses the default keymap, which already includes the `ESP BOOT` key, so you do not need to place it. **Do not restore your keymap yet**, or the key will be gone.

1. Hold down the **bottom-right** key (`MO(1)`).
2. While holding it, press the **middle key on the left edge** (`ESP BOOT`, right below `ESC`). Release both keys.
   - In the small picture on the screen, the dotted key is the one to hold and the filled key is the one to press.
3. The keyboard restarts and a drive named `ESP BOOT` appears on the computer.
4. Wait until the screen changes from `CONNECTING ESP32..` to `DRAG THE ESP32 .UF2`.
5. Drag the **ESP32 file** onto `ESP BOOT`.
6. The screen shows a percentage and `DO NOT UNPLUG`. **Do not unplug the keyboard now.** It takes about 1 minute.
   - The copy window on the computer may seem to hang. Go by the keyboard screen.
7. The screen shows `DONE, RESTARTING`, the drive disappears and the keyboard restarts by itself.

To leave without flashing (before you drag a file): press `ESP BOOT` again (hold `MO(1)` as before), or unplug and replug the USB cable.

If it fails or the connection drops, just repeat step 2.

### Step 3: set up WiFi (optional)

Follow the next section if you want WiFi, or skip it.

### Step 4: ⚠ restore your keymap and lighting

1. Open https://config.matrix-lab.com/ and connect the keyboard.
2. Choose "File" → "Load saved layout..." and pick the `.vil` file you saved.
3. Set the lighting again from your photos.
4. Your old keymap file has no `ESP BOOT` key, so the key is gone after loading. Click layer `1` → click the key position you want → open the "User/自定义按键" tab → click `ESP BOOT`. It takes effect at once, there is nothing to save. **You need it for future updates.**
   - If it is not in the list, use "Any" and enter `0x7E09`.

![Placing the ESP BOOT key on the keymap page](images/keymap-esp-boot.png)

---

## 3. Set up WiFi (optional)

**You can use the keyboard without WiFi.** WiFi only adds a few extras:

| Works without WiFi | Needs WiFi |
|---|---|
| Stock features such as typing, lighting and remapping | Automatic time sync |
| Idle game, skills, timer | The settings page on your phone or computer |
| The keep-awake key | Setting a keep-awake duration from the web page or with a command |
| Temperature and humidity | Your own numbers on the clock page |
| Clock (set the time on the official keymap page, again after each power loss) | |

If you do not want it, go on to section 4. Without WiFi, switching to the clock page first shows the hotspot name and password for 15 seconds, then the clock. If the time has never been set, the hotspot information stays.

Only **2.4 GHz** WiFi is supported.

1. Switch the keyboard screen to the clock page. It shows three lines:
   - Line 1 is the hotspot name: `Matrix Nostation`
   - **Line 2 is the password**, 10 characters. It is different on every keyboard and uses only lowercase letters and digits, never `0`, `o`, `1`, `l` or `i`.
   - Line 3 is the address you will open next: `192.168.4.1`

   ![The clock page showing the hotspot name, password and address](images/hotspot.png)

   The password `abcdefgh23` in the picture is an example. Temperature and humidity are on the right.

2. On your phone, join the WiFi network `Matrix Nostation` with the password on the screen.
   - If the phone says there is no internet, choose to stay connected.
3. While the phone is still on `Matrix Nostation`, open `http://192.168.4.1` in its browser. This address belongs to the hotspot and does not open over your home WiFi or mobile data.
4. Press 「搜尋」 (Search).
5. Pick your home WiFi from the menu.
6. Enter the password of **your home WiFi**.
7. Press 「儲存並重新開機」 (Save and restart).

When it works, the hotspot disappears and the clock page shows the correct time.

The clock page first shows `WEB ADDRESS` and the keyboard's IP address for 5 seconds. You need it to open the web page.

- The WiFi password is stored only in the keyboard.
- Automatic time sync always uses Taiwan time (UTC+8).
- If it cannot connect for about 60 seconds, the hotspot opens again. The game is not affected.

---

## 4. Everyday use

### Switching screen pages
Press the page key (`SCR_MOD`, top right by default). There are five pages: **game** → **clock** → temperature/humidity → USB → overview.

![The five screen pages: stock on top, after flashing below](images/pages.en.gif)

### Key positions
![Game keys: skills on the bottom row, timer in the second column from the right, keep awake second from the left on the top row](images/keys.en.png)

The table runs left to right like the keyboard. The light grid sits between columns 5 and 6.

| | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| **Top** | ESC | Keep awake | | | | | | | Timer ＋ | Page |
| **Middle** | (with `MO(1)`: `ESP BOOT`) | | | | | | | | Timer main | |
| **Bottom** | | Ice Spikes | Fireball | Lightning | Crescent Wave | Greatsword | Trapdoor | Light Bow | Timer － | `MO(1)` |

| Set where | What |
|---|---|
| **Fixed in the firmware, cannot be moved** | The seven skills, the three timer keys, keep awake |
| **Official keymap page** | What each key types; where the page, `ESP BOOT`, `BOOT`, layer and macro keys go; lighting, time sync |
| **The keyboard's own settings page** (needs WiFi) | WiFi, `nostation.local` on/off, how long keep awake stays on, your own numbers on the clock page |

Skills, timer and keep awake go by **position**, no matter what you mapped to those keys. The page key, `MO(1)` and `ESP BOOT` follow your keymap.

**These keys still type on the computer as well.** With the default keymap they send:

| Function | Default keymap |
|---|---|
| Skills (bottom row, 2–8) | `F9`, `F10`, `F11`, `F12`, numpad `1`, `2`, `3` |
| Timer ＋ / main / － | Numpad `0`, `.`, `Enter` |
| Keep awake (top row, 2) | `F1` (opens a help window in many programs) |

We suggest setting these positions to an empty key (`KC_NO`) on the official keymap page (https://config.matrix-lab.com/ ). Skills, timer and keep awake still work.

### Skills (game page)

| How you press | What happens |
|---|---|
| Tap | One skill |
| Hold | The skill repeats |
| Twice within 0.25 seconds | The ultimate |

| Column | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|
| Skill | Ice Spikes | Fireball | Lightning | Crescent Wave | Greatsword | Trapdoor | Light Bow |
| Ultimate | Blizzard | Meteor | Thunderstorm | Beam | Sword Rain | Black Hole | Road Roller |

If you press nothing, the witch walks on and fights by herself. The number at the top right is how many monsters she has defeated.

### Timer (game page)

It uses the three keys in column 9. You can set 1 to 99 minutes.

1. Press any of the three keys to enter the timer. An opening animation plays for about 4 seconds.
2. Press ＋ or － to change the minutes (hold to keep changing). The first time it starts at 10 minutes.
3. Press the main key to start the countdown.

| During the countdown | How |
|---|---|
| Pause, resume | Tap the main key |
| Add or remove 1 minute | Press ＋ or － |
| Stop the timer | Hold the main key for 1 second |

When time is up the screen shows `--:--`. Press any of the three keys to return to the game, or wait 30 seconds and it returns by itself.

- There is no sound. You have to look at the screen.
- The countdown continues while you are on another screen page.
- The timer is cancelled when the computer sleeps or the keyboard is unplugged.
- Skill keys do nothing while the timer is running.

### Clock page
Shows the date, time, WiFi signal, temperature and humidity above a sea. Pressing any key makes a splash.

There are two layouts:

| When | What you see |
|---|---|
| No numbers received since the keyboard started | Large time on the left with the date and seconds below. Large temperature and humidity on the right |
| After receiving numbers (see section 6) | Date and time at the top. Names and percentages at the lower left, temperature and humidity at the lower right |

**Finding the keyboard's IP address:** switch to the clock page. `WEB ADDRESS` and the IP address appear on the left for 5 seconds. To see them again, switch away and back with the page key. Nothing is shown while WiFi is not connected.

### Keep awake
Stops the computer from turning its screen off when nobody is using it. The keyboard sends a wake signal every 60 seconds. Putting the computer to sleep yourself still works. It may not work on every computer.

Use the second key from the left in the top row. It only works on the game page and the clock page.

| Now | Press once |
|---|---|
| Off | On, **with no time limit**, until you press again, change it from the web page or with a command, or unplug the keyboard |
| On | Off. Any end time set from the web page or with a command is cancelled too |

There are only two states, on and off. The key, the web page and commands can all change it, and **the last action wins**.

It is off after the keyboard restarts.

With the default keymap, pressing this key also sends `F1` to the computer. If you do not want that, set the key to empty.

| State | Top left of the game page | Clock page |
|---|---|---|
| On | Coffee cup | Day |
| Off | Nothing | Night |

### After the computer sleeps
The screen turns off with the computer. After waking up, the game starts over.

---

## 5. Web settings

Your phone or computer must be on the **same WiFi** as the keyboard. The settings page itself is in Traditional Chinese only for now, so the button names below are given as shown, with a translation.

Open `http://nostation.local` . If it does not open (some phones do not support this kind of name), use the keyboard's IP address, for example `http://192.168.1.23`. The clock page shows it for 5 seconds when you switch to it.

The top of the page shows the current status (version, IP address, WiFi signal, keep awake and so on). Below it are three sections: 「WiFi 設定」 (WiFi settings), 「網址」 (Address) and 「測試」 (Test).

**WiFi settings**
1. Press 「搜尋」 (Search).
2. Pick a network and enter its password.
3. Press 「儲存並重新開機」 (Save and restart).

**Address**

This section shows the current name and IP address. If your office or school network does not want devices to broadcast their names, you can turn off `nostation.local`.
1. **Write down the IP address first.**
2. Press 「關閉 nostation.local」 (Turn off nostation.local). It takes effect at once, and from then on the page only opens by IP address.

To turn it back on, press 「重新開啟 nostation.local」 (Turn nostation.local back on). If you forgot the IP address or it changed, look at the clock page.

**Test → Keep awake** (「持續喚醒」)
- Enter a number under 「開幾分鐘（1–1440）」 (On for how many minutes) and press 「開啟」 (Turn on).
- Or pick a time under 「開到幾點」 (On until) and press 「開啟」 (Turn on).
- To stop, press 「關閉持續喚醒」 (Turn off keep awake).

Turning it on with the key has no time limit. The key and the web page can override each other, and the last action wins.

**Test → Numbers** (「用量」): send your own numbers to the clock page, see section 6.

**The web page and the commands have no password.** Anyone on the same WiFi can view the status, change settings and send commands. Only use it on a WiFi network you trust.

---

## 6. Show your own numbers (optional)

The clock page can show up to two percentages of your own, such as CPU usage, disk usage or download progress. Once you send them, the clock page switches layout and shows bars on the left.

Rules:

- At most 2 items, shown top to bottom in the order you send them.
- Names have 1 to 6 characters: letters, digits and `- . : %`. No spaces. Lowercase becomes uppercase.
- Values go from 0 to 100. For an unknown value, which is shown as `--`, leave the field empty on the web page or send `null` in a command.
- The two names must be different.
- If nothing new arrives for 30 minutes, the values turn into `--` and the names stay.
- They are kept in memory only. After unplugging, the clock page goes back to the large-time layout and you have to send them again.

### From the web page
1. Open the keyboard's web page (see section 5) and find 「用量」 (Numbers) in the 「測試」 (Test) section.
2. Enter a name and a value in the first row. The second row is optional.
3. Press 「送出用量」 (Send).

### With a command
Use this when you want another program to update the numbers regularly. Commands need no password, only an `X-Nostation` header (already in the examples below).

**Windows**: open PowerShell, paste this line and press Enter. Replace `CPU`, `DISK` and the numbers with your own:

```powershell
Invoke-RestMethod -Method Post -Uri http://nostation.local/api/usage -Headers @{'X-Nostation'='1'} -Body '{"CPU":42,"DISK":73}'
```

It worked if you see `True` in the response.

**macOS, Linux**

```bash
curl -X POST http://nostation.local/api/usage -H "X-Nostation: 1" -d '{"CPU":42,"DISK":73}'
```

If `nostation.local` does not work, use the keyboard's IP address instead.

### Control keep awake with a command
Just replace the last part.

```powershell
Invoke-RestMethod -Method Post -Uri http://nostation.local/api/awake -Headers @{'X-Nostation'='1'} -Body '{"on":true,"minutes":90}'
```

| Content | Meaning |
|---|---|
| `{"on":true,"minutes":90}` | On for 90 minutes (1 to 1440) |
| `{"on":true,"until":"18:30"}` | On until the next 18:30 (the keyboard must have synced its time) |
| `{"on":true}` | On for 5 minutes |
| `{"on":false}` | Off |

A reply of `on` or `off` means it worked. A new command replaces the current state and time. The key can override commands at any moment.

### ⚠ Helper app for the computer (optional)
The project source contains a small Windows app that sits in the system tray. The two release files do not need it. It is an example that sends Claude usage to the clock page, and it can also control keep awake. It needs Python and Claude Code on the computer.

Run this in the project folder:

```powershell
pythonw tools\usage_tray.py
```

- If keep awake is off when it starts, it **turns it on automatically**.
- If you turned off `nostation.local`, choose 「編輯設定」 (Edit settings) in its menu and change the address to the keyboard's IP address.
- You can limit it to a specific WiFi: tick 「只在目前的 WiFi 啟動」 (Only run on the current WiFi) in its menu. When you are not on that network, the icon turns gray and it does nothing. A computer that uses a network cable will not start it with this option set.

---

## 7. Updating and going back to stock

### Updating to a new version
The release notes say which files to update. If both, do the main chip first, then the ESP32.

**Main chip**
1. ⚠ **First** save your keymap to a file on the keymap page and note down the lighting (see section 1). Entering `BOOT` erases them.
2. Hold `MO(1)` and press the `ESC` key at the top left (while `MO(1)` is held, it is `BOOT`). If you changed your keymap, use your own positions.
3. Drag the new main chip file onto `BOOT`.
4. ⚠ Restore your keymap and lighting (section 2, step 4). If you are also updating the ESP32, do that first.

**ESP32**
1. Press `ESP BOOT` and drag the new ESP32 file onto the drive that appears (section 2, step 2).

Your WiFi settings are kept. A bad version does not roll back by itself. Drag the old file the same way to go back.

Use `BOOT` and drag files, both for updating and for going back to stock. The firmware import/update function (「导入／更新」) on the official web page is not recommended.

### Going back to the stock firmware
1. ⚠ Save your keymap and note down the lighting (see section 1).
2. Enter `BOOT`: hold `MO(1)` and press the `BOOT` key, or unplug the keyboard and plug it in while holding `ESC`.
3. Drag `nostation_20251117.uf2` (downloaded in section 1) onto `BOOT`.
4. ⚠ Restore your keymap and lighting.

Afterwards:
- The screen looks like stock again and the keyboard no longer talks to the ESP32.
- The firmware in the ESP32 is still there and still joins your WiFi. If WiFi was never set up, it opens its hotspot.

---

## 8. Troubleshooting

| Symptom | What to do |
|---|---|
| The keyboard screen is black after entering `BOOT` | Normal |
| No `BOOT` drive appears | Unplug, hold `ESC` at the top left and plug in again. Try another USB cable or plug directly into the computer |
| Keymap and lighting changed after entering `BOOT` | Normal. Entering `BOOT` erases them, even if you drag nothing. Restore them as in section 2, step 4 |
| ⚠ You dragged a file onto the wrong drive | Nothing is written. Drag the right file. If you entered `BOOT`, you still have to restore the keymap and lighting |
| ⚠ The screen shows `ESP32 NOT RUNNING` | The ESP32 has no firmware or it is damaged. Flash it again as in section 2, step 2 |
| ⚠ That screen asks you to add an `ESP BOOT` key | Put `ESP BOOT` on any key on the keymap page, then press it |
| ⚠ `ESP32 NOT FOUND` | Unplug and replug the USB cable, then press `ESP BOOT` again |
| ⚠ `ESP32 .UF2 ONLY` or `WRONG FILE` | Wrong file. Use the ESP32 file |
| ⚠ `THAT GOES TO BOOT` | That was the main chip file. Use the ESP32 file |
| ⚠ `DRAG IT AGAIN` | Drag the same file once more |
| The screen stays at `WAIT FOR ESP32` | Unplug and replug the USB cable. If that does not help, flash the ESP32 again |
| You cannot see the hotspot password | Wait about 1 minute, then switch to the clock page. It is shown for 15 seconds. Switch away and back to see it again |
| Without WiFi, the time shows `--:--` | Set the time on the official keymap page. It appears after about 10 seconds. Set it again after each power loss |
| The time is wrong, or it stays at `CONNECTING WIFI` | Check that the WiFi is 2.4 GHz and the password is correct. If needed, set it up again through the hotspot |
| `nostation.local` does not open | Use the IP address. If you just plugged the keyboard in, wait 1 minute. Check that it was not turned off |
| Skill keys do nothing | The screen must be on the game page. They do nothing while the timer is running |
| Typing is slow and temperature and humidity stay at `--` | Unplug and replug the USB cable once |
| The game and clock pages are gone and only stock pages remain | After crashing 3 times in a row the plugin disables itself, and typing still works. Unplug and replug the USB cable to enable it again. If it keeps happening, go back to the stock firmware |
| The game started over | Normal after the computer slept or the keyboard was replugged |

---

## 9. Appendix: have an AI check before you flash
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
