"""小招冰刺的圖：主角頭上射出一支冰錐，落地的地方長出一叢冰刺。座標 128x56。
冰錐穿過怪沒有傷害，冰刺竄出來才有；前、中、後三個落點隨機、不連續兩次同一處，三叢可以同時存在。打到誰在 idle.py 的 Thorns。
冰錐只跟落點（三種）與第幾格有關，冰刺只跟第幾格有關，實機都可以事先存好。"""
import math

G = 54
SPOTS, SKY = (66, 88, 110), (32, 8)              # 前、中、後三個落點；冰錐在主角頭上成形時中心的位置
FORM, SPEED = 4, 12                              # 成形幾格、每格飛幾點
# ---- 冰錐：尾端是六角平面、往尖端收細；三個看得到的面用三種明暗，稜線是暗的
CONE_L, CONE_R = 19, 4.6


def cone(put, tx, ty, ang, sc=1.0):
    """尖端在 (tx, ty)、朝 ang 方向（度，0＝右、90＝下）的冰錐"""
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang)); L, R = CONE_L * sc, CONE_R * sc; cap = R * .55; lit = {}
    for y in range(int(ty - L - R - 3), int(ty + R + 4)):
        for x in range(int(tx - L - R - 3), int(tx + R + 4)):
            dx, dy = x - tx, y - ty; u, v = -(dx * c + dy * s), dx * s - dy * c      # u＝從尖端往尾端、v＝往上那一側
            e = abs(v) / R if R else 9; hexa = abs(u - L) / cap + e * .5 <= 1 and e <= 1 or abs(u - L) / cap <= .62 and e <= .92      # 尾端的六角面
            if hexa:                             # 尾端：亮的六角外框、裡面全暗只留一道反光，和斜面分得開
                k = max(abs(u - L) / cap + e * .5, e); lit[x, y] = 1 if k > .74 else int(v > 0 and (x + y) % 2 == 0)
            elif 0 <= u < L:
                w = R * u / L + .6
                if abs(v) > w: continue
                q = v / w; edge = abs(v) > w - 1.0          # 上面的面全亮、中間的面網點、下面的面全暗，外框一律亮
                lit[x, y] = 1 if q > .08 or w < 1.3 else int((x + y) % 2 == 0)      # 上半邊全亮、下半邊半網格陰影
    for (x, y) in lit:
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                if (x + i, y + j) not in lit and y + j < G: put(x + i, y + j, 0)
    for (x, y), v in lit.items():
        if y < G: put(x, y, v)


def way(x):
    """落在 x 的冰錐：（角度, 飛幾格, 成形時尖端的位置）"""
    a = math.atan2(G - 2 - SKY[1], x - SKY[0]); tx, ty = SKY[0] + math.cos(a) * 13, SKY[1] + math.sin(a) * 13
    return math.degrees(a), math.ceil(math.hypot(x - tx, G - 1 - ty) / SPEED), (tx, ty)


def shot(put, x, c):
    """落在 x 的冰錐的第 c 格"""
    a, n, (tx, ty) = way(x); u = max(0, c - FORM + 1) / n; X, Y = tx + (x - tx) * u, ty + (G - 1 - ty) * u; ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
    if c < FORM:                                 # 在頭上由小長大，旁邊幾點冰晶聚過來
        for k in range(5): z = k * 1.257 + .6; rr = (FORM + 1 - c) * 3.2 + 3; put(round(SKY[0] + math.cos(z) * rr * 1.4), round(SKY[1] + 2 + math.sin(z) * rr), 1)
    else:                                        # 飛的時候尾端拖兩道短線
        for v in (-3, 3):
            for q in range(3, 15):
                if q < 9 or q % 2: put(round(X - ca * (CONE_L + q) + sa * v), round(Y - sa * (CONE_L + q) - ca * v), 1)
    cone(put, X, Y, a, min(1, (c + 1) / FORM))


# ---- 地上的冰刺
# 每根：（根部離落點幾點, 往右斜幾度, 多長, 根部半寬, 晚幾格竄出來）；排在後面的蓋住前面的
SPINES = [(-5, 12, 20, 2.3, 1), (0, 20, 36, 3.1, 0), (5, 33, 31, 2.8, 1), (9, 47, 25, 2.5, 2), (-9, 6, 10, 1.8, 3), (12, 63, 17, 2.0, 3), (2, 27, 15, 2.2, 2)]
SPINE_LIFE, SPINE_BREAK = 44, 37                 # 一叢總共留幾格、第幾格開始碎


def spines(put, fx, c):
    def dot(x, y, v=1):
        if y < G: put(x, y, v)
    if c < SPINE_BREAK:
        for off, lean, long, half, late in SPINES:
            u = (0, .35, .75, 1.06, 1)[max(0, min(4, c - late))]
            if u <= 0: continue
            z = math.radians(lean); s, k = math.sin(z), math.cos(z); L = long * u; bx, by = fx + off, G; P = {}
            for y in range(int(by - k * L - 3), G):
                for x in range(int(bx - 5), int(bx + s * L + 5)):
                    p = (x - bx) * s + (by - y) * k; q = (x - bx) * k - (by - y) * s      # p＝沿著冰刺、q＝往右下那一側
                    if not -1 <= p <= L: continue
                    w = half * (1 - p / L) + .35
                    if abs(q) <= w: P[x, y] = 1 if q <= -w * .2 or w < 1.0 else int((x - round(fx) + y) % 2 == 0)      # 受光的半邊全亮、另外半邊半網格陰影
            for x, y in P:
                for i in (-1, 0, 1):
                    for j in (-1, 0, 1):
                        if (x + i, y + j) not in P: dot(x + i, y + j, 0)
            for (x, y), v in P.items(): dot(x, y, v)
        w = min(1, (c + 1) / 4)                  # 底下那灘冰
        for x in range(round(fx - 13 * w), round(fx + 17 * w) + 1):
            h = 2 + ((x - fx) * 7 % 5 == 0) if abs(x - fx - 2) < 10 * w else 1
            for q in range(h): dot(x, G - 1 - q, int(q == h - 1 or (x - fx + q) % 2 == 0))
    else:                                        # 碎掉：每根斷成幾截往上散開
        a = c - SPINE_BREAK
        for n, (off, lean, long, half, late) in enumerate(SPINES):
            z = math.radians(lean)
            for q in range(3 if long > 18 else 1):
                p = long * (.25 + .3 * q) + a * (1.5 + q * .6); x, y = round(fx + off + math.sin(z) * p + a * .6), round(G - math.cos(z) * p + .12 * a * a)
                if (a + n) % 7 < 6 - a // 2: dot(x, y); dot(x + 1, y - 1); dot(x + 1, y) if a < 3 else None
