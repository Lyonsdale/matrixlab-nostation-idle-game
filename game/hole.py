"""黑洞。
座標 128x56。怪怎麼被吸走在 idle.py 的 Hole。"""
import math, random
from tempo import beat, smooth

G, W = 54, 128
CX, CY, RS = 95, 14, 14                         # 黑洞的中心與黑色圓心的半徑
TILT, ARM = 14, 56                              # 光盤往右上斜幾度、橫的光盤從中心往兩邊各伸多長
OPEN, SUCK, GULP, SHUT, HOLE = 12, 14, 150, 172, 190      # 打開花幾格、第幾格開始吸、第幾格起一次吸光、第幾格縮成一點、效果總長
FLY = 9                                         # 一隻飛進去花幾格


def grabs():
    """第幾格各吸走最前面的一隻：一開始隔 7 格，越來越快，最後隔 3 格"""
    out, c, gap = [], SUCK, 7.0
    while c < GULP: out.append(int(c)); c += gap; gap = max(3, gap * .88)
    return set(out)


GRAB = grabs()


def size(c):
    """第 c 格黑洞的大小 0..1（吸光那一口會脹縮幾下，最後縮成一點）"""
    return smooth(c / OPEN) * (1.0 if c < GULP else 1 + .12 * math.sin((c - GULP) * 1.1)) * (1 - smooth((c - SHUT + 10) / 10))


def disk(put, c):
    """黑洞本體，黑色圓心最大最顯眼 → 貼著它的細光環 → 一圈空隙 → 上下彎起來的光盤（上面厚、靠近兩側時順著往外撇，下面薄） → 橫過前面的光盤，整體微微右高左低"""
    s = size(c)
    if s <= 0: return
    R = RS * s; z = s * RS / 10; g0, g1 = R + 1.2, R + 3.0 * z; cs, sn = math.cos(math.radians(TILT)), math.sin(math.radians(TILT))      # g0、g1＝空隙的內外緣
    for Y in range(G):
        for X in range(max(0, int(CX - ARM - 4)), W):
            x0, y0 = X - CX, Y - CY; x, y = x0 * cs - y0 * sn, x0 * sn + y0 * cs      # 轉成光盤自己的座標：x 沿著光盤、y 垂直光盤
            yd = y - 2 * z; r = math.hypot(x, y); v = None; q = abs(x) / max(ARM * s, 1)
            up = yd < 0; thick = (4.6 if up else 2.6) * z
            skirt = max(0, 1 + yd / (7 * z)) ** 2 * 7 * z if up else 0      # 上面的光盤在貼近橫光盤的地方往外撇
            if r < R: v = 0
            elif r <= g0: v = 1
            elif r < g1: v = 0
            elif r < g1 + thick + skirt:
                v = 1
                a = math.atan2(y, x)
                if up and s > .7 and g1 + 2.4 < r < g1 + 3.5 and math.sin(a * 7 - c * math.pi / 6) > .35: v = 0      # 光盤裡流動的暗紋
                if not up and r > g1 + 2.2 and math.sin(a * 9 + c * math.pi / 6) > .75: v = 0
            elif r < g1 + thick + skirt + 1.2: v = 0             # 外圍暗邊
            th = z * (1.6 * (1 - q) ** .7 + .2) if q < 1 else -9
            if abs(yd) <= th:                                    # 橫的光盤：中間厚、兩端越來越細碎，光點往右流
                v = 1 if q < .62 or (round(x) * 2 - c * 3 + round(yd) * 7) % 9 < 8 - (q - .62) * 14 else 0
            elif abs(yd) <= th + 1.4 and r < g1 + 2: v = 0       # 和後面的光環之間留暗縫
            if v is not None: put(X, Y, v)


def sky(put, c):
    """黑洞後面：稀疏的星星，和地上一條一條被捲上去的沙塵"""
    r = random.Random(5)
    for k in range(13): put(r.randrange(W), r.randrange(2, 34), 1)      # 稀疏的星星
    if OPEN <= c < SHUT - 4:                                 # 地上的沙塵一條一條被捲上去
        for k in range(16):
            life = (beat(c) / 13 + k * .618) % 1; x0 = 50 + k * 29 % 78; u = life ** 1.7; a0 = math.atan2(G - 2 - CY, x0 - CX); r0 = math.hypot(G - 2 - CY, x0 - CX)
            for q in range(3):
                v = max(0, u - q * .025); rr = r0 * (1 - v); a = a0 + v * 2.2
                if rr > RS + 5: put(round(CX + math.cos(a) * rr), min(G - 1, round(CY + math.sin(a) * rr)), 1)


def path(x, y, u):
    """從 (x, y) 被吸到第 u 成（0..1）時的位置與已經走了幾成：越來越快，繞著黑洞往裡轉"""
    v = u * u * .6 + u * .4; a = math.atan2(y - CY, x - CX) + 3.0 * v * v; r = math.hypot(x - CX, y - CY) * (1 - v); return CX + math.cos(a) * r, CY + math.sin(a) * r, v


def blast(put, c):
    """縮成一點之後炸開的一圈"""
    k = c - SHUT
    for a in range(0, 360, 3) if 0 <= k < 14 else ():
        rr = 4 + k * 5; X, Y = round(CX + math.cos(math.radians(a)) * rr * 1.3), min(G - 1, round(CY + math.sin(math.radians(a)) * rr))
        if (a // 3 + k) % 4 and Y > 2: put(X, Y, 1)
