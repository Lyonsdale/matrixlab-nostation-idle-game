"""產生按鍵圖 docs/images/keys*.png（三種語言）。python -X utf8 tools/keys_image.py　需要 Pillow 與 Windows 的字型"""
import os
from PIL import Image, ImageDraw, ImageFont
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "images")
CX, CY, S = (150, 379, 515, 651, 787, 1211, 1347, 1483, 1619, 1848), (130, 266, 402), 128      # 每一欄、每一列的中心，鍵的大小
C = {"skill": "#ffd98a", "time": "#a8d8ff", "wake": "#b9e8b0", "page": "#ffffff", "": "#e4e4e4"}
L = {"": ("msjhbd.ttc", ["冰刺", "火球", "閃電", "月牙波", "大劍\n劈砍", "地面\n打開", "光弓"], ["暴風雪", "隕石", "雷雲落雷", "光束", "劍雨連射", "黑洞", "壓路機"], ["+", "開始\n暫停", "−"], "持續\n喚醒", "換頁*",
          ["招式：按一下放小招，按住連發", "×2　0.25 秒內連按兩下放大招", "計時器：加、開始／暫停、減", "持續喚醒：開／關", "* 原廠的換螢幕頁鍵，這是預設位置，會跟著你的鍵位設定改變"]),
     ".zh-CN": ("msyhbd.ttc", ["冰刺", "火球", "闪电", "月牙波", "大剑\n劈砍", "地面\n打开", "光弓"], ["暴风雪", "陨石", "雷云落雷", "光束", "剑雨连射", "黑洞", "压路机"], ["+", "开始\n暂停", "−"], "持续\n唤醒", "换页*",
                ["招式：按一下放小招，按住连发", "×2　0.25 秒内连按两下放大招", "计时器：加、开始／暂停、减", "持续唤醒：开／关", "* 原厂的换屏幕页键，这是默认位置，会跟着你的键位设置改变"]),
     ".en": ("segoeuib.ttf", ["Ice\nSpikes", "Fire-\nball", "Light-\nning", "Crescent\nWave", "Great-\nsword", "Trap-\ndoor", "Light\nBow"], ["Blizzard", "Meteor", "Thunderstorm", "Beam", "Sword Rain", "Black Hole", "Road Roller"], ["+", "Start\nPause", "−"], "Keep\nawake", "Page*",
             ["Skills: tap once, or hold to repeat", "×2  press twice within 0.25 s for the ultimate", "Timer: add, start/pause, remove", "Keep awake: on/off", "* Stock key that switches screen pages. Shown at its default position; it follows your keymap"])}
for lang, (fn, sk, ul, tm, wake, page, leg) in L.items():
    F = lambda n: ImageFont.truetype("C:/Windows/Fonts/" + fn, n); im = Image.new("RGB", (2000, 696), "white"); d = ImageDraw.Draw(im)
    K = {(2, i + 1): (t, "skill") for i, t in enumerate(sk)}; K.update({(r, 8): (t, "time") for r, t in enumerate(tm)}); K[0, 1] = (wake, "wake"); K[0, 9] = (page, "page")
    fit = lambda ts, w, n: next(k for k in range(n, 8, -1) if max(d.textlength(q, F(k)) for t in ts for q in t.split("\n")) <= w)
    nk = fit([t for t, _ in K.values()], 98, 36); nu = fit(ul if lang == ".en" else ["×2 " + t for t in ul], 134, 26); two = lang == ".en"
    for r in range(3):
        for c in range(10):
            t, k = K.get((r, c), ("", "")); x, y = CX[c], CY[r]; d.rounded_rectangle((x - S // 2, y - S // 2, x + S // 2, y + S // 2), 12, fill=C[k], outline="#777" if k == "page" else "#000" if t else "#b8b8b8", width=10)
            if t in ("+", "−"): d.rectangle((x - 22, y - 4, x + 22, y + 4), fill="#111"); t == "+" and d.rectangle((x - 4, y - 22, x + 4, y + 22), fill="#111")
            elif t: d.multiline_text((x, y), t, font=F(nk), fill="#111", anchor="mm", align="center", spacing=4)
    for i, t in enumerate(ul):
        d.multiline_text((CX[i + 1], 500 if two else 488), ("×2\n" if two else "×2 ") + t, font=F(nu), fill="#a65a00", anchor="mm", align="center", spacing=2)
    x, y = 90, 564
    for j, (k, t) in enumerate(zip(("skill", None, "time", "wake", "note"), leg)):
        if j == 2: x, y = 90, 610
        if k == "note": d.text((90, 656), t, font=F(27), fill="#555", anchor="lm"); continue
        if k: d.rounded_rectangle((x, y - 14, x + 28, y + 14), 6, fill=C[k], outline="#000", width=3); x += 40
        d.text((x, y), t, font=F(27), fill="#a65a00" if not k else "#222", anchor="lm"); x += d.textlength(t, F(27)) + 60
    im.quantize(48, dither=0).save(os.path.join(OUT, "keys%s.png" % lang), optimize=True)
