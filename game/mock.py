"""放置打怪遊戲的示意圖（128x56）。只畫圖，不是遊戲程式。python -X utf8 work/game/mock.py"""
import math, os, re
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "../esp32/main/draw.c"), encoding="utf-8").read()


def table(name):                                 # 直接取用 draw.c 的 4x6 小字
    body = re.search(name + r"\[\d+\]\[6\] = \{(.*?)\};", SRC, re.S).group(1)
    return [[int(v) for v in g.split(",")] for g in re.findall(r"\{([\d,]+)\}", body)]


DIGIT, ALPHA, SIGN = table("digit"), table("alpha"), table("sign")
W, H = 128, 56
fb = []


def clear():
    global fb
    fb = [[0] * W for _ in range(H)]


def px(x, y, v=1):
    x, y = int(x), int(y)
    if 0 <= x < W and 0 <= y < H: fb[y][x] = v


def box(x, y, w, h, v=1):
    for j in range(h):
        for i in range(w): px(x + i, y + j, v)


def small(x, y, s):
    for c in s:
        g = DIGIT[int(c)] if c.isdigit() else ALPHA[ord(c) - 65] if c.isalpha() else SIGN["%-:.".index(c)] if c in "%-:." else [0] * 6
        for j in range(6):
            for i in range(4):
                if g[j] >> (3 - i) & 1: px(x + i, y + j)
        x += 5


def right(x, y, s): small(x - 5 * len(s) + 1, y, s)


HERO = [["......###.......", "....######......", "...########.....", "...###....#.....", "...###.#.##.....", "...########.....", "....######......", "..##.####.......", ".####.###.##....", ".####.######....", ".####.###.......", "..##.####.......", "....##.##.......", "....##.##.......", "...##...##......", "...###..###....."],
        ["......###.......", "....######......", "...########.....", "...###....#.....", "...###.#.##.....", "...########.....", "....######......", "..##.####.......", ".####.###.##....", ".####.######....", ".####.###.......", "..##.####.......", ".....####.......", ".....###........", "......##........", "......###......."]]
SLIME = ["......####......", "....########....", "...###....###...", "..##........##..", "..#..##..##..#..", ".#...##..##...#.", ".#............#.", "#.....####.....#", "#..............#", "##............##", ".##############."]
BAT = [["#......#..#......#", "##.....####.....##", "####..######..####", "######.####.######", "##################", "#.##..######..##.#", "...#...####...#...", "........##........"],
       [".......#..#.......", ".......####.......", "......######......", "...####.##.####...", ".################.", "######.####.######", "###.....##.....###", "#................#"]]
SHROOM = [".....######.....", "...###..#####...", "..####..######..", ".#######..#####.", "########..######", "##..############", "################", "...#........#...", "...#.#....#.#...", "...#.#....#.#...", "...#........#...", "...#...##...#...", "....########...."]
HALF = ["#...........", "##..........", "###....#####", "####.#######", ".###########", "..##########", "..###..#####", "..###...####", "..####..####", "..##########", "..#####.....", "..####.#.#.#", "...###......", "...####.#.#.", "....########", "..##########", ".###########", "####.#######", "###..#######", "###..###.###", "##...#######", ".....####...", ".....####...", "....#####..."]
BOSS = [r + r[::-1] for r in HALF]
CHEST = [".##########.", "#..........#", "#..........#", "############", "#....##....#", "#....##....#", "#..........#", "############"]
HEART = [".#.#.", "#####", "#####", ".###.", "..#.."]
BOLT = ["..##", ".##.", "####", ".##.", "##.."]
COIN = [".##.", "#..#", "#..#", ".##."]


def spr(x, y, rows, halo=True, flash=False):
    x, y = int(x), int(y)
    if halo:                                     # 外圍 1 點與內部清空，和背景分開
        for r, row in enumerate(rows):
            lo, hi = row.find("#"), row.rfind("#")
            if lo >= 0: box(x + lo - 1, y + r - 1, hi - lo + 3, 3, 0)
    for r, row in enumerate(rows):
        lo, hi = row.find("#"), row.rfind("#")
        for c, v in enumerate(row):
            if v == "#" or (flash and lo <= c <= hi): px(x + c, y + r)


def bar(x, y, w, pct):
    box(x + 1, y, w - 2, 1); box(x + 1, y + 4, w - 2, 1); box(x, y + 1, 1, 3); box(x + w - 1, y + 1, 1, 3)
    box(x + 2, y + 2, round((w - 4) * pct / 100), 1)
    if pct > 0: box(x + 1, y + 1, round((w - 2) * pct / 100), 3)


GROUND = 46


def scene(scroll, chapter=1):
    for x in range(W):
        if chapter == 1:                         # 草原：遠山用虛點，樹在中景
            h = 27 + 5 * math.sin((x + scroll * .25) / 13) + 3 * math.sin((x + scroll * .25) / 5.3)
            if x % 2 == 0: px(x, h)
        else:                                    # 洞窟：上方鐘乳石
            u = (x + scroll * .25) % 23
            h = 10 + (7 - abs(u - 7) if u < 14 else 0)
            for y in range(9, int(h)):
                if (x + y) % 2: px(x, y)
        px(x, GROUND)
        u = int(x + scroll)
        if u % 11 in (3, 4): px(x, GROUND + 1)
        if u % 17 == 9 and chapter == 1: px(x, GROUND - 1); px(x + 1, GROUND - 2)
    if chapter == 1:
        for k in range(4):
            x = int((k * 47 - scroll * .5) % 188) - 20
            for r in range(9):
                for i in range(-(r // 2), r // 2 + 1):
                    if (i + r) % 2 == 0: px(x + i, 32 + r)
            box(x, 41, 1, 5)


def hud(lv, stage, clock, use, xp, hp, en, gold):
    small(1, 1, f"LV{lv}"); small(27, 1, stage); small(53, 1, clock); right(127, 1, use)
    for x in range(0, W, 3): px(x, 8)
    box(0, 8, round(W * xp / 100), 1)
    spr(1, 50, HEART, False); bar(8, 50, 38, hp)
    spr(50, 50, BOLT, False); bar(56, 50, 30, en)
    right(127, 49, gold); spr(127 - 5 * len(gold) - 5, 50, COIN, False)


def hero(x, step, sword="up"):
    y = GROUND - 16
    spr(x, y, HERO[step])
    if sword == "up":
        for i in range(8): px(x + 12 + i // 3, y + 8 - i); px(x + 13 + i // 3, y + 8 - i)
    elif sword == "hit":
        box(x + 12, y + 8, 11, 2); px(x + 23, y + 8)
        for a in range(-60, 50, 9): px(x + 11 + 15 * math.cos(math.radians(a)), y + 7 + 13 * math.sin(math.radians(a)))


def mob(x, rows, hp, lift=0, flash=False):
    y = GROUND - len(rows) - lift
    spr(x, y, rows, True, flash)
    w = len(rows[0])
    box(x - 1, y - 5, w + 2, 4, 0)
    box(x, y - 4, w, 1); box(x, y - 2, w, 1); px(x, y - 3); px(x + w - 1, y - 3); box(x, y - 3, round(w * hp / 100), 1)


def slash(x, k):                                 # 必殺：半月形劍氣
    for a in range(-70, 71, 3):
        for r in range(11, 15):
            t = abs(a) / 70
            if r - 11 >= t * 3: px(x + r * math.cos(math.radians(a)) - 4, 33 + r * math.sin(math.radians(a)))
    for i in range(5): box(x - 12 - i * 5 - k % 3, 27 + i * 3, 4, 1)


def banner(s, y=20):
    w = 5 * len(s) + 7
    x = (W - w) // 2
    box(x - 1, y - 1, w + 2, 14, 0); box(x, y, w, 1); box(x, y + 11, w, 1); box(x, y, 1, 12); box(x + w - 1, y, 1, 12)
    small(x + 4, y + 3, s)


C, U = "14:58", "C73 F70"


def still(name):
    clear()
    if name == "walk":
        scene(30); hero(24, 0); mob(108, SLIME, 100); hud(12, "1-4", C, U, 40, 82, 35, "1.2K")
    elif name == "fight":
        scene(75); hero(40, 0, "hit"); mob(66, SHROOM, 55, flash=False); small(70, 20, "24"); hud(12, "1-7", C, U, 62, 64, 70, "1.3K")
    elif name == "skill":
        scene(90); hero(26, 0, "hit"); slash(66, 1); mob(88, BAT[0], 20, 9); small(90, 17, "288"); hud(13, "1-8", C, U, 8, 58, 0, "1.4K")
    elif name == "boss":
        scene(60, 2); hero(34, 0, "hit"); mob(72, BOSS, 71); hud(27, "2-10", C, U, 77, 41, 88, "38K")
    elif name == "chest":
        scene(130); hero(40, 0); spr(68, GROUND - 8, CHEST); banner("SWORD LV15", 12); hud(14, "1-9", C, U, 20, 90, 12, "0")
    elif name == "back":
        scene(10); hero(12, 0); banner("AWAY 7H  GOLD 52K", 14); hud(31, "3-4", "09:02", "C75 F71", 55, 100, 100, "61K")
    return [r[:] for r in fb]


def movie():
    out, scroll, gold = [], 0, 1200
    def add(): out.append([r[:] for r in fb])
    def go(rows, lift, start, end, n, en):
        nonlocal scroll
        for i in range(n):
            clear(); scroll += 1.6; scene(scroll); hero(30, i // 4 % 2)
            r = rows(i); mob(start + (end - start) * i / n, r, 100, lift(i)); hud(12, "1-7", C, U, 40 + len(out) // 8, 80, min(100, en + i // 2), f"{gold/1000:.1f}K"); add()
    def fight(rows, lift, x, hits, dmg, en):
        for h in range(hits):
            for i in range(16):
                clear(); scene(scroll); hp = 100 - 100 * (h + (i >= 6)) / hits
                hero(30 + (4 if 5 <= i < 10 else 0), 0, "hit" if 5 <= i < 10 else "up")
                r = rows(i); mob(x + (2 if 6 <= i < 9 else -3 if 12 <= i < 15 else 0), r, max(0, hp), lift(i), i in (6, 7))
                if i >= 6: small(x + 3, GROUND - len(r) - lift(i) - 12 - (i - 6) // 2, str(dmg))
                hud(12, "1-7", C, U, 40 + len(out) // 8, 80 - h * 3 - (3 if i > 12 else 0), min(100, en + (h * 16 + i) // 2), f"{gold/1000:.1f}K"); add()
    def die(x):
        nonlocal gold
        for i in range(14):
            clear(); scene(scroll); hero(30, 0)
            for k in range(8):
                a = k * math.pi / 4; box(x + 8 + math.cos(a) * i * 1.3, 38 + math.sin(a) * i * .8, 2 if i < 7 else 1, 1)
            for k in range(3): spr(x + 6 + (60 - 6) * (i / 14) ** 2 * (1 + k * .1) - k * 3, 36 - 14 * math.sin(i / 14 * math.pi) + 12 * i / 14 + k, COIN, False)
            hud(12, "1-7", C, U, 40 + len(out) // 8, 74, min(100, 55 + i), f"{gold/1000:.1f}K"); add()
        gold += 100
    s = lambda i: SLIME if i // 5 % 2 else SLIME[:3] + SLIME[4:]
    z = lambda i: 0
    go(s, z, 128, 54, 40, 10); fight(s, z, 54, 3, 24, 30); die(54)
    b = lambda i: BAT[i // 4 % 2]
    l = lambda i: 9 + (i // 3 % 4 in (1, 2))
    go(b, l, 128, 84, 34, 69)
    for i in range(20):                          # 能量集滿，放必殺
        clear(); scene(scroll); hero(30, 0, "hit" if i > 5 else "up")
        x = 50 + (i - 6) * 6
        if i <= 5 and i % 2: box(29, 26, 20, 1); box(29, 23, 20, 1)
        mob(84, b(i), 100 if i < 11 else 0, l(i), i in (11, 12, 13))
        if 6 <= i < 14: slash(x, i)
        if i >= 11: small(86, 16 - (i - 11) // 3, "288")
        hud(12, "1-7", C, U, 62, 71, 100 if i < 6 else 0, f"{gold/1000:.1f}K"); add()
    die(84)
    for i in range(26):
        clear(); scene(scroll); hero(30, 0); hud(13, "1-8", C, U, 3, 100, 6 + i // 3, f"{gold/1000:.1f}K"); banner("LEVEL UP"); add()
    return out


def image(f, z):
    a = Image.new("P", (W, H)); a.putpalette([8, 12, 20, 190, 228, 255] + [0] * 762)
    a.putdata([v for r in f for v in r]); return a.resize((W * z, H * z), Image.NEAREST)


if __name__ == "__main__":
    z, font = 5, ImageFont.truetype("C:/Windows/Fonts/msjh.ttc", 22)
    names = [("walk", "前進：遇到下一隻怪"), ("fight", "普通攻擊"), ("skill", "打字集滿能量，放必殺"), ("boss", "每 10 關一隻魔王"), ("chest", "金幣足夠時自動升級裝備"), ("back", "離開後回來，補發收益")]
    sheet = Image.new("RGB", (2 * W * z + 60, 3 * (H * z + 50) + 20), (32, 34, 38)); d = ImageDraw.Draw(sheet)
    for i, (n, t) in enumerate(names):
        x, y = 20 + i % 2 * (W * z + 20), 10 + i // 2 * (H * z + 50)
        d.text((x, y), t, font=font, fill=(230, 230, 230)); sheet.paste(image(still(n), z).convert("RGB"), (x, y + 34))
    sheet.save(os.path.join(HERE, "mock.png"))
    g = [image(f, 6) for f in movie()]
    g[0].save(os.path.join(HERE, "mock.gif"), save_all=True, append_images=g[1:], duration=50, loop=0)
    print(len(g), "frames")
