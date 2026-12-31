"""光弓。
座標 128x56。整段只跟第幾格與手的位置有關。打到誰在 idle.py 的 Roller。"""
import math
from tempo import smooth

W, H = 128, 56
GROW, PULL, SHOOT, REST, LIFE = 6, 6, 17, 25, 32      # 弓長滿、開始拉、放箭、收姿勢（法杖回來）、全部結束各在第幾格
SPEED, LONG = 24, 60                            # 光箭每格飛幾點、射出去之後多長
ARM = 6                                         # 握弓的手臂比原圖再往前伸幾點
CYB, HALF, BULGE = 39, 27, 13                   # 光弓的中心在第幾列、半高、往前鼓出幾點（弓可以超出下緣；中央正好在手上）


def limb(u):
    """反曲弓的弓身：u＝-1（上端）到 1（下端），回傳往前幾點。中間鼓出去，靠近兩端收回來，最末端再往前翹"""
    return BULGE * (1 - 1.95 * u * u + 1.75 * u ** 6)


U = [u / 100 for u in range(-100, 101)]


def limbs(stroke, has, c):
    """弓身：兩條細線夾著挖空的弓身，往兩端收成一點，再往前翹；中間有光往兩端流。has(u)＝這一段現在有沒有長出來"""
    d = lambda u: 2.6 * max(0, 1 - (abs(u) / .72) ** 1.7)
    stroke([(limb(u), u * HALF, d(u) + .3) for u in U if has(u)], 1.3, 0)
    for sg in (-1, 1): stroke([(limb(u) + sg * d(u), u * HALF, .45) for u in U if has(u)], 0)
    stroke([(limb(u), u * HALF, .5) for u in U if has(u) and .1 < abs(u) < .55 and (abs(u) * 30 - c * .7) % 5 < 2.2], 0)
    stroke([(limb(0) + a, b, .3) for a, b in ((-2, 0), (2, 0), (0, -3), (0, 3))], 0) if has(0) else None


def pose(c): return 0 if c < PULL else 1 if c < SHOOT else 3 if c < SHOOT + 2 else 2      # 第 c 格用 girl.POSES["bow"] 的第幾個


def draw(put, c, hand, fly=None):
    """第 c 格的手臂、弦、弓、箭；hand＝手的位置"""
    hx = hand[0] + ARM - BULGE; k = c - SHOOT; grow = min(1, (c + 1) / GROW)
    def dot(x, y, v=1): put(round(x), round(y), v) if 0 <= round(y) < H and (v or round(y) != 54) else None      # 弓可以伸到地面以下，但暗邊不擦掉地面線
    def at(x, y): return hx + x, CYB + y      # 弓自己的座標（x 往箭的方向、y 沿著弓）→ 畫面
    def stroke(pts, extra=1.2, lit=1):
        """粗細會變的線：先把整條的外圍塗暗，再畫亮的"""
        for e, v in ((extra, 0), (0, lit)):
            for x, y, r in pts:
                X, Y = at(x, y); q = int(r + e + 1)
                for b in range(-q, q + 1):
                    for a in range(-q, q + 1):
                        if a * a + b * b <= (r + e) ** 2: dot(round(X) + a, round(Y) + b, v)
    if c < REST:                                             # 往前伸直的手臂，手握在弓的中央
        for a in range(ARM + 1):
            X = hand[0] + a; dot(X, hand[1] - 1, 0); dot(X, hand[1] + 2, 0); dot(X, hand[1]); dot(X, hand[1] + 1, int(a >= ARM - 1))
    pull = smooth((c - PULL) / 8) * 12 + (c % 2 if 14 <= c < SHOOT else 0)
    if GROW - 2 <= c < SHOOT + 5:                            # 弦：放箭之後彈回來抖一抖
        nock = 1 - pull if k < 0 else (2, -2, 1, -1, 0)[k]
        for u in (-.8, .8):
            for q in range(41): X, Y = at(limb(u) + (nock - limb(u)) * q / 40, u * HALF * (1 - q / 40)); dot(X + 1, Y, 0); dot(X - 1, Y, 0); dot(X, Y)
    a, b = 1 - pull, BULGE + 15 - pull * .5; fat = .3 + 1.1 * smooth((c - 4) / 11); light = [(a + (b - a) * q / 60, 0, fat * math.sin(math.pi * (q / 60) ** .8) ** .7) for q in range(1, 60)]
    if GROW - 2 <= c < SHOOT: stroke(light, 1.5)             # 先畫箭的暗邊，再畫弓身，最後再畫一次箭，弓身才不會被切斷
    if k < 7:                                                # 光弓：從中央往兩端長出來；中間最粗、兩端細；放箭後從兩端開始散掉
        top = grow if k < 0 else 1.1 - k * .15
        limbs(stroke, lambda v: abs(v) <= top and not (k > 2 and int(v * 80 + c) % 3 == 0), c)
    if GROW - 2 <= c < SHOOT:                                # 光箭：一道光，兩端收細、中間最亮，越拉越亮
        stroke(light, 0)
        for q in range(9):                                   # 光點往弓的中央集中
            z = q * .698 + c * .12; rr = 20 - (c * 1.6 + q * 5) % 16; X, Y = at(BULGE + math.cos(z) * rr, math.sin(z) * rr); dot(X, Y)
    k = -1 if fly is None else fly                           # 飛出去的箭：和弓拉到哪裡無關
    if k >= 0:
        head = BULGE + 20 + (k + 1) * SPEED; tail = max(BULGE, head - LONG); end = W - hx + 4
        if tail < end and k < 9:
            stroke([(x, 0, 1.7 * math.sin(math.pi * min(1, max(0, (x - tail) / (head - tail))) ** 1.5) ** .7) for x in (tail + q * .8 for q in range(int((min(head, end) - tail) / .8)))])
        for x in range(BULGE, int(min(tail, end))):          # 後面留下一條光痕，慢慢斷成虛線
            if k <= 10 and (k < 3 or (x + c * 3) % max(2, k - 1) <= 1): dot(*at(x, 0))
        for n, rx in enumerate((8, 34, 64)):                 # 光箭穿過去的地方炸開一圈一圈的氣環
            a = k - n * 1.2
            if 0 <= a < 9:
                for q in range(0, 360, 8):
                    z = math.radians(q)
                    if (q // 8 + int(a)) % 4 or a < 3: dot(*at(BULGE + rx + math.cos(z) * (1.5 + a * .7), math.sin(z) * (5 + a * 2.1)))
