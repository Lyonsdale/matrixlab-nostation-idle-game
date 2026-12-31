"""產生 README 用的預覽圖（docs/images/）。需要 Pillow：python -X utf8 tools/readme_preview.py [hero|skill|ult|scene|timer]
畫面由 game/ 的示意程式畫出，和 ESP32 上的 C 程式逐點相同。大招只取集氣之後的部分（前面的特寫是擁有者的美術，不放進 README）。"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "game"))
from PIL import Image
import camp, idle, ult
from tempo import GIF
OUT = os.path.join(HERE, "..", "docs", "images"); os.makedirs(OUT, exist_ok=True)
INK, DARK = (190, 228, 255), (8, 12, 20)


def pic(f, z):
    a = Image.new("P", (128, 56)); a.putpalette([*DARK, *INK] + [0] * 762); a.putdata([1 if v else 0 for r in f[:56] for v in r])
    return a.resize((128 * z, 56 * z), Image.NEAREST)


def gif(name, frames, z):
    ims = [pic(f, z) for f in frames]; p = os.path.join(OUT, name + ".gif")
    ims[0].save(p, save_all=True, append_images=ims[1:], duration=[GIF[i % 3] for i in range(len(ims))], loop=0, optimize=False)
    print(name, len(ims), "格", os.path.getsize(p) // 1024, "KB")


def hero():
    k = {60: (0,), 105: (1,), 150: (2,), 195: (3,), 240: (4,), 290: (5,), 350: (6,)}; g = idle.Game(stage=6); fr = [g.step(k.get(i, ())) for i in range(430)]; gif("hero", fr[20:], 5)


def skill():
    for n, mv in enumerate(idle.MOVES):
        g = idle.Game(stage=(0, 6, 2, 9, 3, 6, 11)[n]); fr = [g.step((n,) if i == 40 else ()) for i in range(110)]; gif("skill_" + str(n + 1), fr[28:], 3)


def ults():
    for n, kind in enumerate(idle.ULT_OF):
        g = idle.Game(stage=(0, 6, 2, 9, 3, 6, 11)[n]); a = 9 + ult.T2; fr = [g.step((n,) if i in (3, 8) else ()) for i in range(9 + ult.total(kind) + 25)]; gif("ult_" + str(n + 1), fr[a:], 3)


def scene():
    fr = []
    for n in range(12):                          # 十二種場景輪播，每種 1.2 秒
        g = idle.Game(stage=n); g.s = 40.0; fr += [g.step() for _ in range(42)][6:]
    gif("scenes", fr, 4)


def timer():
    g = idle.Game(stage=2); now, fr = 100.0, []

    def go(n):
        nonlocal now
        for _ in range(n): now += 1 / 30; fr.append(g.step((), now))

    def tap(k): g.timer_key(k, True, now); go(3); g.timer_key(k, False, now); go(6)
    go(25); tap(camp.MAIN); go(120); tap(camp.UP); tap(camp.UP); tap(camp.DOWN); go(15); tap(camp.MAIN); go(100)
    now = g.camp.end - 4; go(4 * 30 + 130)
    gif("timer", fr, 4)


if __name__ == "__main__":
    for t in sys.argv[1:] or ("hero", "skill", "ult", "scene", "timer"): {"hero": hero, "skill": skill, "ult": ults, "scene": scene, "timer": timer}[t]()
