"""壓路機。
座標 128x56。怪怎麼被壓在 idle.py 的 Roller。車身是一張不動的圖（上下抖 1 點），兩個滾筒各只有 12 種轉法，所以實機可以事先存好。"""
import math

G, W = 54, 128
CAR, NOSE, REAR = 158, 129, 25                  # 車長、前輪與後輪中心離車尾幾點
SPEED = 7.0                                     # 每格開幾點
LEG = int((W + CAR + 6) / SPEED) + 1; GAP = 15  # 開過畫面一趟幾格、兩趟之間隔幾格（怪補進來）
STARTS = [4 + i * (LEG + GAP) for i in range(4)]; ROLL = STARTS[3] + LEG + 14      # 四趟（去、回、去、回）各從第幾格出發、整段效果幾格
BEAT = 7                                        # 跳舞每幾格換一個舞步
# 先算每一點有多亮（0 暗、1 全白；光從前上方來），再依材質用不同手法填：滾筒漸層網點、車架與擋板斜線、其餘四階平塗。
THICK = 11                                      # 前滾筒看得到的圓柱面厚度（稍微轉一點角度，才像實心的鋼滾筒）
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]
TEN = ["#.###.###", "#.#.#..#.", "#.#.#..#.", "#.#.#..#.", "#.###..#."]      # 引擎蓋銘牌上的 10T


def fill(kind, t, x, y):
    """這一點亮不亮。kind＝drum 漸層網點、hatch 斜線、flat 四階平塗（全白、半網、疏點、全黑）；中間調整體壓暗，減少亮點"""
    if .03 < t < .99: t = max(0.0, min(1.0, t)) ** 2.1 * .85
    if t >= .97 or t <= .03: return int(t >= .97)
    if kind == "drum": return int(t > (BAYER[y % 4][x % 4] + .5) / 16)
    if kind == "hatch": return int(t > .74 or t > .5 and (x - y) % 4 != 0 or t > .32 and (x - y) % 2 == 0 or t > .14 and (x - y) % 4 == 0)
    return int(t > .72 or t > .40 and (x + y) % 2 == 0 or t > .2 and x % 2 == 0 and (y + x) % 4 == 0)


def drum(P, cx, cy, R, turn, bolts, thick):
    """實心鋼滾筒：右邊看得到的圓柱面（上段一道窄的反光，往下漸暗）＋封閉的側板（外圈鋼板、中間凹下去）。只有一圈螺栓跟著轉"""
    for x in range(cx, cx + R + thick + 2):
        for y in range(cy - R, cy + R + 1):
            dy = (y - cy) / R; e = math.sqrt(1 - dy * dy) * R; far = cx + thick + e
            if cx + e - 1 < x <= far + .3: a = math.degrees(math.asin(dy)); P[x, y] = fill("drum", 1.0 if x > far - .9 or 38 < a < 50 else .95 - abs(a - 43) * .0125 + (.18 if a < -60 else 0), x, y)
    B = [(cx + math.cos(turn + k * 2 * math.pi / bolts) * R * .73, cy + math.sin(turn + k * 2 * math.pi / bolts) * R * .73) for k in range(bolts)]
    for x in range(cx - R - 1, cx + R + 2):
        for y in range(cy - R - 1, cy + R + 2):
            dx, dy = x - cx, y - cy; r = math.hypot(dx, dy); l = (dx * .5 + dy * .87) / R      # l＝朝著光多少
            if r > R + .3: continue
            if r > R - 2.4: t = 1.0 if r > R - 1.2 and l > -.55 or r > R - .9 else 0.0      # 輪緣
            elif r > R - 3.4: t = 0.0
            elif r > R * .56: t = .50 + .55 * l          # 外圈鋼板：上亮下暗
            elif r > R * .56 - 1.2: t = 0.0 if l > -.1 else 1.0      # 凹下去的邊：上緣是陰影、下緣受光
            else: t = .42 - .5 * l                       # 凹面：明暗和外圈相反
            q = min(math.hypot(x - a, y - b) for a, b in B)
            if R * .56 < r < R - 3.4 and q <= 1.5: t = 0.0 if q > .8 or t < .5 else 1.0
            P[x, y] = fill("drum", t, x, y)


def spin(turn, bolts):
    """轉到第幾步：每轉過一顆螺栓分成 12 步，所以每個滾筒只有 12 種圖（實機可以事先存好）"""
    step = 2 * math.pi / bolts / 12; return round(turn / step) % 12 * step


BODY = {}


def body():
    """車身（不會轉的部分）；座標 (x, 離地高度)，高過螢幕的部分自然看不到"""
    if BODY: return BODY
    def rect(kind, x0, y0, x1, y1, f):
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                t = f(x, y)
                if t is not None: BODY[x, y] = fill(kind, t, x, y)
    rect("flat", 1, 32, 62, 62, lambda x, y: None if x < 1 + max(0, y - 46) * .5 else (1 if y == 52 or x >= 61 else .3) if y >= 52 or x >= 61 else 0 if y == 51 else .88 - (51 - y) * .034 - max(0, 14 - x) * .03)      # 引擎蓋：肩部一條受光的邊，往下漸暗
    rect("flat", 9, 38, 30, 48, lambda x, y: (0, .5, 1, 0)[(y - 38) % 4] if 10 <= x <= 29 else 0)      # 百葉
    rect("flat", 38, 39, 54, 48, lambda x, y: int(39 <= x <= 53 and 40 <= y <= 47 and (x in (39, 53) or y in (40, 47))))      # 銘牌
    for j, r in enumerate(TEN):
        for i, q in enumerate(r):
            if q == "#": BODY[42 + i, 46 - j] = 1
    rect("flat", 66, 42, 98, 62, lambda x, y: 1 if (x + y) % 30 in (0, 1, 2, 3, 7) else .16)      # 玻璃：兩道斜的反光
    rect("flat", 73, 42, 80, 55, lambda x, y: int(x >= 79 and y < 55 or y == 55 and x > 74))      # 座椅
    for k in range(9): rect("flat", 90 + k // 3, 42 + k, 91 + k // 3, 42 + k, lambda x, y: 1)      # 方向盤的桿子
    for x0 in (62, 97): rect("flat", x0, 41, x0 + 6, 62, lambda x, y: (0, 1, .4, .5, .5, .2, 0)[x - x0])      # 駕駛艙前後的粗柱子
    rect("flat", 60, 30, 106, 41, lambda x, y: 1 if y >= 41 else 0 if y >= 39 or x in (60, 84) else .8 - (39 - y) * .06)      # 門
    rect("flat", 88, 34, 93, 35, lambda x, y: 0)
    rect("hatch", 46, 8, 108, 29, lambda x, y: 0 if y == 29 else 1 if y == 28 else .62 - (28 - y) * .05)      # 車架：兩個滾筒之間整塊厚鋼板，底下收進陰影
    rect("flat", 50, 12, 108, 21, lambda x, y: int(y not in (12, 21) and (x + y) % 12 < 4))      # 警示斜紋
    for x in range(54, 106, 10):
        for i in (0, 1): BODY[x + i, 25] = 0; BODY[x + i, 26] = 1
    for x in range(-6, REAR + 44):               # 後滾筒的擋板：沿著滾筒的外緣，中間留一道暗縫
        for y in range(26, 54):
            r = min(math.hypot(x - REAR - d, y - 22) for d in range(10))
            if 22.3 < r <= 29.5: BODY[x, y] = fill("hatch", 0 if r <= 24.6 or r > 28.6 else 1 if r > 27.6 else .3, x, y)
    return BODY


def yoke(P):
    """叉架：從車身伸出來，往下抓住前滾筒的輪軸。P 裡只有滾筒，旁邊的暗縫只切在滾筒上"""
    for x in range(98, NOSE + 10):
        for y in range(16, 51):
            r = math.hypot(x - NOSE, y - 25); bar = 98 <= x <= NOSE + 5 and 38 <= y <= 47; leg = NOSE - 5 <= x <= NOSE + 5 and 25 <= y <= 47
            if r <= 7.4: P[x, y] = fill("flat", 1.0 if r > 5.2 else 0.0 if r > 4.0 else 1.0 if r <= 1.6 else .5, x, y)
            elif (bar or leg) and x - NOSE + y <= 48: P[x, y] = fill("flat", 1.0 if bar and y >= 46 or leg and x >= NOSE + 4 else 0.0 if bar and y == 38 and x < NOSE - 5 or leg and x == NOSE - 5 else .5 if bar and y > 40 or leg and x > NOSE - 2 else .28, x, y)
            elif (98 <= x <= NOSE + 6 and 37 <= y <= 48 or NOSE - 6 <= x <= NOSE + 6 and 25 <= y <= 48 or r <= 8.6) and (x, y) in P: P[x, y] = 0


def car(turn, c):
    """一整台壓路機（車頭朝右）；車身上下抖 1 點，滾筒不抖"""
    up = c // 2 % 2; P = {(x, y + up): v for (x, y), v in body().items()}
    for x in range(NOSE - 29, NOSE):             # 前滾筒和車身之間的暗縫
        for y in range(56):
            if 25 < math.hypot(x - NOSE, y - 25) <= 27.5: P[x, y] = 0
    D = {}; drum(D, REAR, 22, 22, spin(turn * 25 / 22, 8), 8, 9); drum(D, NOSE, 25, 25, spin(turn, 10), 10, THICK); yoke(D); return {**P, **D}


def show(put, x0, c, left=False):
    """x0＝車的左緣；left＝車頭朝左"""
    P = car(-x0 / 25 if not left else x0 / 25, c)
    Q = {(x0 + (CAR - 1 - x if left else x), G - 1 - y): v for (x, y), v in P.items()}
    for (x, y) in Q:
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            if (x + a, y + b) not in Q and y + b < G: put(x + a, y + b, 0)      # 外圍一圈暗邊
    for (x, y), v in Q.items(): put(x, y, v)
    d = 1 if left else -1; nose = x0 + (CAR - 1 - NOSE if left else NOSE); tail = x0 + (CAR - 1 - REAR if left else REAR)
    for k in range(10): put(round(nose - d * (14 + (c * 3 + k * 5) % 13)), G - 1 - (k * 7 + c * 2) % 9, 1)      # 前輪前面濺起的碎石
    for k in range(14):                                          # 後輪後面揚起的塵土
        a = (c * 2 + k * 5) % 26; put(round(tail + d * (18 + a)), G - 1 - round((k * 5 % 11) * a / 26 + (k % 3)), 1)


def at(c):
    """第 c 格車在哪裡：（左緣、車頭是否朝左）；不在畫面上時 None"""
    for i, s in enumerate(STARTS):
        if s <= c < s + LEG: return (round(W + 4 - (c - s) * SPEED), True) if i % 2 else (round(-CAR - 4 + (c - s) * SPEED), False)
    return None


def refill(c):
    """這一格怪要不要補進來：每一趟快開完、到下一趟剛出發為止（往左開的那趟，車尾離開右邊就可以開始補）"""
    return any(s + LEG - (16 if i % 2 else 1) <= c < s + LEG + GAP + 2 for i, s in enumerate(STARTS[:3]))


NOTE = [["..##", "..#.", "..#.", "###.", "##.."], [".####", ".#..#", ".#..#", "##.##", "##.##"]]


def notes(put, c):
    """三個小音符輪流從頭上飄起來"""
    for n in range(3):
        a = (c + n * 14) % 42; x = 14 + n * 17 + round(2 * math.sin(a * .3 + n)); y = 14 - a // 3
        for j, r in enumerate(NOTE[n % 2]) if a < 30 and y > -4 else ():
            for i in range(-1, len(r) + 1): put(x + i, y + j, 0)
            for i, q in enumerate(r): put(x + i, y + j, 1) if q == "#" else None
