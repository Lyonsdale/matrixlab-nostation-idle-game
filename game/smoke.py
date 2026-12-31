"""小招火球的爆炸：在空中炸開，以煙為主。
煙是一整塊連續的體積：許多大小不同的起伏疊成一個高度，邊緣與表面用雜訊弄碎，再打光（光從左上來）；只有凹處是暗的，沒有一顆一顆的外框。
消散時從雜訊低的地方撕開，不是每團縮小。"""
import math
G, LIFE = 54, 24
ease = lambda u, p=3: 1 - (1 - min(1, max(0, u))) ** p


def _h(i, j): n = (i * 374761393 + j * 668265263) & 0xffffffff; n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff; return ((n ^ (n >> 16)) & 1023) / 1023


def noise(x, y):
    """平滑的雜訊 0..1"""
    i, j = math.floor(x), math.floor(y); u, v = x - i, y - j; u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    return (_h(i, j) * (1 - u) + _h(i + 1, j) * u) * (1 - v) + (_h(i, j + 1) * (1 - u) + _h(i + 1, j + 1) * u) * v


CY = 32                                         # 在空中炸開：中心在第幾列
# 起伏：（離中心, 往上, 半徑, 前後）。往四面八方，大小差很多、左右上下都不對稱，彼此大半重疊
LUMP = [(-1, 1, 13, 0), (10, 5, 10, -2), (-12, -2, 9, 1), (4, 12, 8, -3), (-8, 9, 8, -2), (16, -4, 8, 1), (13, 13, 5, -4), (-20, 3, 6, 0), (23, 3, 5, 1), (5, -8, 8, 4), (-8, -11, 7, 3), (13, -13, 5, 3), (-16, 12, 4, 0), (21, 10, 4, -1), (-17, -11, 4, 3), (0, -16, 5, 4)]
ROCK = [(-10.5, -5.4, 1), (4.6, -9.0, 2), (11.5, -2.4, 1), (-5.6, 5.0, 2)]      # 碎石：第一格往旁邊、往下飛幾點、第幾格竄出來


SAVED = {}


def smoke(put, cx, c):
    """第 c 格。cx＝中心在第幾欄（整數）；雜訊與網點都以中心為準，所以整張圖只跟第幾格有關，擺到哪裡都一樣（實機可以事先存好），這裡算過一次就記起來"""
    if c not in SAVED: P = {}; _make(lambda x, y, v=1: P.__setitem__((x, y), v), 0, c); SAVED[c] = P if c > 1 else {(x, y): v and (x + y) % 2 for (x, y), v in P.items()}      # 炸開的瞬間整團用半網格，不全白
    for (x, y), v in SAVED[c].items(): put(cx + x, y, v)


def _make(put, cx, c):
    def dot(x, y, v=1):
        if y < G: put(x, y, v)
    for n, (vx, vy, late) in enumerate(ROCK):                    # 碎石先畫，煙蓋在上面，所以是從煙裡竄出來；尾巴短、跟著它走，慢下來就沒有尾巴
        a = c - late
        if not 0 <= a < 13: continue
        at = lambda t: (cx + 1 + vx * 5.2 * (1 - math.exp(-t / 4.2)), CY + vy * 5.2 * (1 - math.exp(-t / 4.2)) + .13 * t * t)
        (x, y), (x1, y1) = at(a + 1.4), at(max(0, a + 1.4 - (1.2 if a < 3 else .7 if a < 5 else 0))); L = math.hypot(x - x1, y - y1); P = set()
        for q in range(int(L * 2)):
            u = q / (L * 2); w = 1.7 * u
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    if math.hypot(i, j) <= w: P.add((round(x1 + (x - x1) * u) + i, round(y1 + (y - y1) * u) + j))
        P |= {(round(x) + i, round(y) + j) for i, j in ((-1, 0), (0, 0), (1, 0), (0, -1), (1, -1), (-1, 1), (0, 1), (1, 1)) + (((2, 0), (2, 1), (0, 2), (1, 2)) if n != 1 else ())}
        for X, Y in P:
            for i in (-1, 0, 1):
                for j in (-1, 0, 1): dot(X + i, Y + j, 0) if (X + i, Y + j) not in P else None
        for X, Y in P: dot(X, Y)
    size = (.50, .88, 1.04, 1.08, 1.06)[c] if c < 5 else 1.06 + (c - 4) * .008      # 三格就衝到最大、稍微過頭，之後只慢慢脹
    rise = max(0, c - 6) * .35; heat = 1 if c < 2 else 0; torn = max(0, (c - 9) / (LIFE - 9)); wide = 1.0 + ease(c / 12) * .12
    P = {}; churn = c * .16
    for Y in range(0, G):
        for X in range(int(cx - 40), int(cx + 42)):
            best = None
            jx = (noise((X - cx) * .23 + 7, Y * .23 + churn) - .5) * 5.5; jy = (noise((X - cx) * .23 + 31, Y * .23 + 9 + churn) - .5) * 5.5      # 先把座標弄皺，圓的起伏就不圓了
            for lx, ly, r, z in LUMP:
                rr = r * size; x0 = cx + lx * size * wide; y0 = CY - ly * size * (1 + (wide - 1) * .5) - rise * (.6 + ly / 40); p, q = (X + jx - x0) / rr, (Y + jy - y0) / rr; d = p * p + q * q
                if d < 1:
                    k = math.sqrt(1 - d); h = k * rr + z
                    if best is None or h > best[0]: best = (h, p, q, k)
            if best is None: continue
            h, p, q, k = best; f = noise((X - cx) * .5 + 3, Y * .5 + churn * 1.5); wisp = noise((X - cx) * .17 + 50 - c * .02, Y * .24 + c * .10) * .75 + f * .25
            if torn and wisp < torn * 1.05 + (1 - k) * .30 * min(1, torn * 3) - .12: continue      # 從薄的地方撕開
            t = .34 + (-p * .42 - q * .62) * .80 + (k - .5) * .55 + (f - .5) * .42      # 朝左上的面亮，起伏交界的凹處（k 小）暗
            if heat: core = 1 - math.hypot((X - cx) / 30, (Y - CY) / 25); t += heat * (1.4 if c < 2 else .9 * max(0, core) + .25)      # 剛炸開時裡面是白熱的
            t -= torn * .15
            P[X, Y] = 1 if t > .80 else int((X - cx + Y) % 2 == 0) if t > .50 else int((X - cx) % 2 == 0 and Y % 2 == 0) if t > .24 else 0      # 四階：全亮、半網、疏點、全黑；只有朝左上最突出的地方全亮
    for X, Y in P:
        for i in (-1, 0, 1):
            for j in (-1, 0, 1): dot(X + i, Y + j, 0) if (X + i, Y + j) not in P else None
    for (X, Y), v in P.items(): dot(X, Y, v)
    if c == 1:                                                   # 最亮的那一格：整團往外炸出幾個粗的尖角，和煙連成一塊
        for a, l in ((8, 36), (47, 30), (98, 27), (140, 33), (184, 37), (221, 36), (256, 34), (293, 30), (325, 40)):
            z = math.radians(a)
            for q in range(16, l * 2):
                r = q / 2; w = 7.5 * (1 - r / l) ** 1.1
                for j in range(-int(w * 2), int(w * 2) + 1): dot(round(cx + math.cos(z) * r - math.sin(z) * j / 2), round(CY + math.sin(z) * r * .9 + math.cos(z) * j / 2))
