"""月牙波：由法杖下劈、上撈輪流揮出。
中間由 4 點加厚到 8 點。"""
import math
G = 54; HIT, SPEED = 2, 6                       # 第幾格揮到底（月牙波同時離手）、每格飛幾點
BORN = 59                                       # 離手那一格的位置：月牙的外緣在欄 68，和揮擊的白痕重疊，看起來就是從那道弧飛出去的
OUT, THICK, SPAN = 15, 8, 70                    # 外緣半徑、中間多厚、上下各到幾度
MOON = {(x, y) for x in range(0, 18) for y in range(-18, 19) for r, a in ((math.hypot(x, y), abs(math.degrees(math.atan2(y, x)))),)
        if a <= SPAN and OUT + .5 - 1 - (THICK - 1) * (1 - a / SPAN) <= r <= OUT + .5}


def draw(put, x, side, n):
    x = round(x) - 6; y0 = G - 14
    for a, b in MOON:                            # 周圍 1 點暗邊，和怪、背景分開
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                if (a + i, b + j) not in MOON and y0 + b + j < G: put(x + a + i, y0 + b + j, 0)
    for a, b in MOON:
        if y0 + b < G: put(x + a, y0 + b, 1)


PASS, FADE = 7, 10                              # 打到第幾隻就散掉、散掉花幾格
_h = lambda a, b: ((a * 73856093 ^ b * 19349663 ^ 0x5bd1e995) >> 3) % 97 / 97


def fade(put, x, c):
    """（說明略）"""
    x = round(x + SPEED * c * (1 - c / 26)) - 6; y0 = G - 14; u = ((c + 1) / (FADE + 1)) ** 1.35; L = set()
    for a, b in MOON:
        q = _h(a // 2, b // 2 + 40)                      # 兩點見方一塊一起動，看起來是碎片不是雜點
        if q * .75 + (1 - abs(b) / 15) * .25 < u: continue
        d = -c * 1.5 * _h(b // 2 + 9, a // 2); L.add((round(x + a + d), round(y0 + b + (b / 15) * c * .9 - c * .25)))
    for X, Y in L:
        if c < 5:
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    if (X + i, Y + j) not in L and Y + j < G: put(X + i, Y + j, 0)
    for X, Y in L:
        if Y < G: put(X, Y, 1)
