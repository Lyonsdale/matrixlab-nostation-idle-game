"""場景：雪地、沙漠、森林、城鎮 × 白天、傍晚、晚上，每打倒 100 隻怪換下一個。
場地 4 種、時段 3 種各自輪流，所以 12 種組合都會出現，1200 隻一輪。畫滿整個畫面（第 0–55 列）；左上角的時間由遊戲另外蓋上去。"""
import math
from tempo import beat, tick

PLACES, TIMES, PER = ["snow", "desert", "forest", "town"], ["day", "dusk", "night"], 100
NAMES = {"snow": "雪地", "desert": "沙漠", "forest": "森林", "town": "城鎮", "day": "白天", "dusk": "傍晚", "night": "晚上"}
G, W = 54, 128                                             # 地面列、畫面寬


def combo(idx): return PLACES[idx % len(PLACES)], TIMES[idx % len(TIMES)]


def tri(u, period): return 1 - abs((u / period) % 1 * 2 - 1)         # 0→1→0 的三角波


def house(u):
    """城鎮的遠景：每 18 點一棟，回傳（在這棟的第幾點、這棟的編號、牆高）"""
    n = int(u // 18); return int(u % 18), n, 9 + (n * 7 % 3) * 3


def skyline(place, u):
    """遠景的輪廓線在這一欄的高度（u=畫面欄加上捲動量）"""
    if place == "forest": return 29 + 6 * math.sin(u / 13) + 3 * math.sin(u / 5.3)
    if place == "snow": return 37 - max(19 * tri(u, 46) ** 1.2, 10 * tri(u + 19, 29) + 2)
    if place == "desert":
        y = 35 + 3 * math.sin(u / 21) + 1.5 * math.sin(u / 8); p = abs(u % 170 - 60)
        return min(y, 25 + p) if p < 12 else y                         # 偶爾一座金字塔
    o, n, h = house(u)
    return 38 - h - (6.5 - abs(o - 8.5)) * .8 if 2 <= o <= 15 else 38


# 白天的太陽、晚上的月亮的中心，和白天的兩朵雲。
# 雲是兩塊 9x3，其中一朵的高度和上面的資訊列重疊
ORB = (106, 20)
CLOUD_BIG = [".......#####.........", ".....##.....##.###...", "...##.........#...#..", "..#................#.", ".#..................#", "#...................#", "#####################"]
CLOUD_SMALL = ["....####.....", "..##....###..", ".#.........#.", "#...........#", "#############"]
CLOUDS = [(CLOUD_BIG, 98, 8, .06), (CLOUD_SMALL, 68, 10, .09)]      # 每朵：（形狀、起始的位置差、最上面一列、每拍往左飄幾點）；都放在資訊列下面、遠景上面


def clouds(px, t):
    """t＝第幾拍（帶小數）。壞天氣的烏雲：螢幕上緣一排下緣起伏、慢慢飄的雲，裡面是稀疏的網點（左上的時間與右上的擊殺數會各蓋掉一段）"""
    for x in range(W):
        u = x + t * .05; h = 4 + int(2.2 * math.sin(u / 7.0) + 1.3 * math.sin(u / 2.9) + 1.0 * math.sin(u / 17.0))
        for y in range(0, h + 1):
            if y == h or (y == h - 1 and int(u) % 3 == 0) or ((x + y) % 2 == 0 and y % 2 == 0): px(x, y)


def rain(px, t):
    """下雨：烏雲、往左下斜落的雨絲、地上零星的水花。沒有太陽"""
    n, t = tick(t), beat(t); clouds(px, t)
    for i in range(52):                                  # 雨絲：每道 6 點長，往左下斜，每拍落 5 點
        x0 = (i * 37 + 11) % 160; y = (i * 29 + t * 5) % 70 - 8
        for k in range(6):
            if 7 <= y + k < G: px(x0 - (y + k) * .45, y + k)
    for i in range(10):                                  # 地上的水花：一閃一閃的小 V
        if (n // 2 + i * 3) % 5 == 0:
            x = (i * 53 + (n // 10) * 29) % W; px(x - 1, G - 2); px(x + 1, G - 2)
            if (n // 2) % 2: px(x - 2, G - 3); px(x + 2, G - 3)


def snowfall(px, t):
    """下大雪：烏雲；雪片又多又大、被風往左吹；幾道橫的風痕，和平常輕輕飄的雪分開"""
    n, t = tick(t), beat(t); clouds(px, t)
    for i in range(70):                                  # 雪片：三種大小，大的落得快；都往左飄
        size = i % 3; x = (i * 37 + 5 - t * (1.0 + size * .5)) % 140 - 6; y = (i * 29 + t * (1.2 + size * .7)) % 60 - 4
        if not 7 <= y < G - 1: continue
        px(x, y)
        if size >= 1: px(x + 1, y)
        if size == 2: px(x, y + 1); px(x + 1, y + 1)
    for i in range(5):                                   # 風痕：幾道往左掃過去的短橫線
        x = (i * 61 - t * 6) % 170 - 20; y = 12 + i * 8 + (i * 5) % 4
        for k in range(8 + i % 3 * 3):
            if (k + n) % 5: px(x + k, y)


WEATHER = {"snow": snowfall, "forest": rain, "town": rain}     # 傍晚那一個時段，各場地改成什麼天氣；沙漠不在裡面＝維持夕陽
WEATHER_NAMES = {"snow": "大雪", "forest": "下雨", "town": "下雨"}


def label(idx):
    """第 idx 個場景的名稱（示意圖上的標題用）"""
    place, time = combo(idx); return f"{NAMES[place]}・{WEATHER_NAMES.get(place, NAMES[time]) if time == 'dusk' else NAMES[time]}"


def sky(px, time, t, top, place=None):
    """太陽、月亮、星星；top(x)=遠景輪廓的高度，天上的東西只畫在它上面"""
    if time == "dusk" and place in WEATHER: return WEATHER[place](px, t)
    def dot(x, y, v=1):
        if y < top(x) - 1: px(x, y, v)
    n, t = tick(t), beat(t)
    cx, cy = ORB                                                       # 太陽與月亮的中心
    if time == "day":
        for y in range(-6, 7):
            for x in range(-6, 7):
                if x * x + y * y <= 29: dot(cx + x, cy + y)           # 太陽：直徑 11 點
        for i in range(8):                                             # 光芒：八道短線，輪流伸縮
            a = i * math.pi / 4
            for k in range(2 + (n // 12 + i) % 2): dot(round(cx + (7.5 + k) * math.cos(a)), round(cy + (7.5 + k) * math.sin(a)))
        for rows, k, y0, sp in CLOUDS:                                 # 兩朵慢慢飄的雲：空心，只有輪廓；裡面塗暗，飄到太陽前面會擋住太陽
            x0 = int(150 - (t * sp + k) % 190)
            for j, r in enumerate(rows):
                for i in range(r.find("#"), r.rfind("#") + 1): dot(x0 + i, y0 + j, int(r[i] == "#"))
    elif time == "dusk":
        for y in range(-8, 9):                                         # 夕陽沉到遠景後面
            for x in range(-8, 9):
                if x * x + y * y <= 66 and not (y > 1 and (y % 3 == 0)): dot(98 + x, 33 + y)
        for y, gap in ((31, 4), (27, 7), (23, 12), (18, 19)):                     # 越往上越疏的晚霞
            for x in range((y * 5) % gap, W, gap):
                if (x - 98) ** 2 + (y - 33) ** 2 > 110: dot(x, y)
        for k in range(3):                                             # 歸鳥
            x, y = int(40 + k * 9 + t * .15) % 150 - 10, 7 + k * 3 + (n // 6 + k) % 2
            dot(x, y); dot(x + 1, y + 1); dot(x + 2, y)
    else:
        for y in range(-8, 9):
            for x in range(-8, 9):
                if x * x + y * y <= 54 and (x - 4) ** 2 + (y + 2.7) ** 2 > 38: dot(cx + x, cy + y)      # 月亮：和太陽同一個位置，直徑 15 點
        stars(dot, n)


def stars(dot, n):
    """閃爍的星星。n＝第幾拍"""
    for i, (x, y) in enumerate(((38, 3), (23, 14), (52, 10), (69, 5), (84, 15), (97, 4), (60, 19), (15, 21), (44, 16), (33, 9), (76, 22), (8, 12), (90, 24))):
        if (n // 7 + i * 5) % 9: dot(x, y)


def far(px, place, time, s):
    for x in range(W):
        u = x + s; y = round(skyline(place, u))
        if place == "forest":
            if x % 2 == 0: px(x, y)
        elif place == "snow":
            px(x, y)
            if tri(u, 46) > .68:                                       # 山頂的積雪
                for q in range(1, 3 + (int(u) % 3 == 0)): px(x, y + q)
        elif place == "desert":
            p = abs(u % 170 - 60)
            if p < 12:
                px(x, y)
                if u % 170 > 60:                                       # 金字塔背光的一面
                    for q in range(y + 1, 37):
                        if (x + q) % 2 == 0: px(x, q)
            elif x % 2 == 0: px(x, y)
            if p >= 12 and math.cos(u / 21) < -.3 and int(u) % 3 == 0: px(x, y + 2)      # 沙丘的陰影
        else:                                                          # 城鎮：房子的屋頂、牆、房子之間的底線隔點亮，
            o, n, h = house(u)                                         # 橫的線看欄（偶數欄才亮）、直的線看列（偶數列才亮），固定在螢幕的格子上，和森林、沙丘的遠景同一種做法
            if 2 <= o <= 15:
                if x % 2 == 0: px(x, y)
                if o in (2, 15):
                    for q in range(y, 39):
                        if q % 2 == 0: px(x, q)
                lit = time == "night" or (time == "dusk" and n % 2 == 0)
                if o in (5, 6, 7) and lit:                             # 一扇窗：晚上亮燈，實心
                    for q in (38 - h + 2, 38 - h + 3): px(x, q)
            elif x % 2 == 0: px(x, 38)


SPRITES = {
    "pine": ["    #    ", "   # #   ", "  # # #  ", "  # # #  ", " # # # # ", " # # # # ", "# # # # #", "# # # # #", "    #    ", "    #    ", "    #    ", "    #    ", "    #    "],
    "snowpine": ["    #    ", "   ###   ", "  #####  ", "  # # #  ", " ####### ", " # # # # ", "#########", "# # # # #", "    #    ", "    #    ", "    #    ", "    #    ", "    #    "],
    "snowman": ["  ###  ", " #...# ", " #.#.# ", "  ###  ", " ##### ", "#.....#", "#..#..#", "#.....#", " ##### "],
    "cactus": ["  ##   ", "  ##   ", "  ## # ", "# ## # ", "# #### ", "####   ", "  ##   ", "  ##   ", "  ##   ", "  ##   ", "  ##   "],
    "rock": ["  ###  ", " #...# ", "#.....#"],
    "lamp": [" ### ", "#...#", "#...#", " ### ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "lamp_on": [" ### ", "#####", "#####", " ### ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "fence": ["#  #  #  #  #", "#############", "#  #  #  #  #", "#############", "#  #  #  #  #"],
}
MID = {"forest": ("pine", "pine"), "snow": ("snowpine", "snowman"), "desert": ("cactus", "rock"), "town": ("lamp", "fence")}


def items(place, s):
    """近景的小物（樹、雪人、仙人掌、路燈……）現在在哪裡：（名稱、左緣的欄）"""
    return [(MID[place][k % 2], int((k * 47 - s * .5) % 188) - 20) for k in range(4)]


def mid(px, place, time, s, t):
    for name, x in items(place, s):
        if name == "lamp" and time != "day":
            name = "lamp_on"
            for a, b in ((-2, 1), (6, 1), (-1, -2), (5, -2), (2, -3)):               # 燈光
                if (tick(t) // 5 + a) % 3: px(x + a, G - 14 + b + 1)
        rows = SPRITES[name]; y = G - len(rows)
        for j, r in enumerate(rows):
            for i, c in enumerate(r):
                if c != " ": px(x + i, y + j, int(c == "#"))


def ground(px, place, s, t):
    """地面線與地上的東西。沙漠因此只剩地面線"""
    for x in range(W):
        u = int(x + s); px(x, G)
        if place == "forest":
            if u % 17 == 9: px(x, G - 1); px(x + 1, G - 2)
        elif place == "snow":
            if u % 23 < 6: px(x, G - 1 if 1 <= u % 23 <= 4 else G)      # 雪堆
        elif place == "town":                                          # 石板路：每 8 點一道縫
            if u % 8 == 0: px(x, G + 1)
    if place == "snow":                                                # 飄雪
        t = beat(t)
        for i in range(16):
            x = (i * 37 - t * (.3 + i % 3 * .15)) % W; y = (i * 23 + t * (.5 + i % 4 * .12)) % 51
            px(x, y)


def camp(px, s, t, idx):
    """計時器的背景：同一個場地的遠景、只有星星的夜空、地面線。沒有月亮（右上方留給數字）、沒有天氣、沒有小物"""
    place = combo(idx)[0]; top = lambda x: skyline(place, x + s * .25)
    stars(lambda x, y: px(x, y) if y < top(x) - 1 else None, tick(t)); far(px, place, "night", s * .25)
    for x in range(W): px(x, G)


def draw(px, s, t, idx, swept=None):
    """畫第 idx 個場景的背景。s=地面捲動量、t=遊戲格數。swept=（中心欄、半徑）：計時器的衝擊波掃過的範圍，那裡面地上的小草、雪堆不畫；近景的小物由計時器自己畫（要飛走）"""
    place, time = combo(idx)
    if swept is not None:
        sky(px, time, t, lambda x: skyline(place, x + s * .25), place); far(px, place, time, s * .25)
        ground(lambda x, y, v=1: px(x, y, v) if y == G or abs(x - swept[0]) > swept[1] else None, place, s, t); return
    sky(px, time, t, lambda x: skyline(place, x + s * .25), place)
    far(px, place, time, s * .25); mid(px, place, time, s, t); ground(px, place, s, t)
