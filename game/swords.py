"""第五招的畫法：小招「大劍劈砍」與它的大招「劍雨連射」。
這裡只有形狀、時間和畫法，不知道遊戲的狀態；怪物、傷害、亂數都在 idle.py（Game.volley、Game.key、Game.step）。
那兩個測試檔留著沒刪，但遊戲不用它們。
大招：主角身後同一面牆上開出十個門（位置錯落、大小不一），每個門連射 4 把劍，平平地射向怪物；最後牆的正中央開出大波紋，射出一把巨劍，
落地的那一點發出聖光（ult.holy），往外擴散蓋住全部。小招：一把大劍憑空由小變大，劍柄沿弧線揮下來，劈到底時劍身是水平的。"""
import math
from tempo import K, beat, fr, tick

GROUND = 54                                    # 地面列（要和 idle.py 的 G 相同）


# 劍的形狀，座標都是（沿著劍的距離 u、往旁邊的距離 v），u=0 是劍柄末端。
# 連射的劍（17 點長）：握柄 3 點、護手一橫 7 點、劍身 12 點長 3 點寬、劍尖 1 點；每把一樣長。太小，不加花紋
SWORD = [(u, 0) for u in range(0, 3)] + [(3, v) for v in range(-3, 4)] + [(u, v) for u in range(4, 16) for v in (-1, 0, 1)] + [(16, 0)]
SHAPES = {"sword": (SWORD, 17)}
# 劍身上的小符文，3x5
MINI = [["#..", "##.", "#.#", "##.", "#.."], ["#.#", "##.", "#..", "##.", "#.#"], [".#.", "###", ".#.", ".#.", ".#."], ["#.#", "###", "#.#", "#.#", "#.#"],
        ["##.", "#.#", "##.", "#.#", "#.#"], ["#..", "#.#", "###", "#.#", "..#"], [".#.", "#.#", ".#.", ".#.", "#.#"]]


def moonblade(L, hw):
    """劍身根部一顆圓寶石；劍身平直，亮邊、暗的血槽、中間一排發亮的符文，最前面收尖。L＝全長、hw＝劍身半寬。回傳 {(u, v): 亮或暗}"""
    P = {}
    for u in range(0, 7):                      # 劍首
        for v in range(-3, 4):
            d = math.hypot(u - 3, v)
            if d <= 3.3: P[u, v] = int(d > 2.2 or d < .9)
    for u in range(6, 13):                     # 握柄
        for v in range(-2, 3): P[u, v] = int((u + v) % 3 != 0 or abs(v) == 2)
    R = hw + 6                                 # 月牙護手：開口朝劍尖
    for u in range(8, 38):
        for v in range(-R, R + 1):
            if math.hypot(u - 9 - R, v) <= R and math.hypot(u - 13.5 - R, v) > R - .4: P[u, v] = 1
    for u in range(20, L):                     # 劍身
        e = min(hw, (L - 1 - u) * hw / 14)
        for v in range(-hw, hw + 1):
            if abs(v) <= e: P[u, v] = int(abs(v) > e - 2 or u > L - 12)
    for n, u in enumerate(range(28, L - 17, 5)):      # 符文
        for a in range(3):
            for b in range(5):
                if MINI[n % len(MINI)][b][a] == "#": P[u + a, b - 2] = 1
    for u in range(17, 27):                    # 寶石
        for v in range(-3, 4):
            d = math.hypot(u - 22, v)
            if d <= 3.6: P[u, v] = int(d <= 2.4)
    return P


GIANT = moonblade(54, 5)                        # 大招收尾的巨劍（小招的大劍在 greatsword.py）
SHAPES["giant"] = (GIANT, 54)


def etched(put, P, hx, hy, c, s, sc, floor):
    """畫一把有花紋的劍：劍柄末端在 (hx, hy)、方向 (c, s)、大小 sc。反過來查——畫面上每一點對應到劍上的哪一格，轉了角度花紋才不會有洞；
    外面留 1 點暗邊和背景分開。floor 那一列以下不畫"""
    L = max(u for u, v in P); lit = {}
    xs = [hx + (c * u - s * v) * sc for u in (0, L + 2) for v in (-20, 20)]; ys = [hy + (s * u + c * v) * sc for u in (0, L + 2) for v in (-20, 20)]
    for y in range(max(-2, int(min(ys)) - 1), min(floor, int(max(ys)) + 2)):
        for x in range(max(-2, int(min(xs)) - 1), min(130, int(max(xs)) + 2)):
            a, b = (x - hx) / sc, (y - hy) / sc; q = P.get((round(a * c + b * s), round(b * c - a * s)))
            if q is not None: lit[x, y] = q
    for x, y in lit:
        for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (x + u, y + v) not in lit and y + v < floor: put(x + u, y + v, 0)
    for (x, y), v in lit.items(): put(x, y, v)


def blade(put, kind, cx, cy, c, s, out, floor=None):
    """畫一把劍：劍尖在（門的中心＋方向×out）。還在門後面的部分不畫；floor＝地面列，插進地面以下的不畫"""
    pts, L = SHAPES[kind]
    if kind == "giant":
        P = {q: v for q, v in pts.items() if out - L + q[0] >= 0}
        if P: etched(put, P, cx + c * (out - L), cy + s * (out - L), c, s, 1, floor or 60)
        return
    for u, v in pts:
        for du in (0, .5):                     # 每點多取半點，轉了角度才不會有洞
            for dv in (0, .5) if v else (0,):
                a = out - L + u + du
                if a < 0: continue
                x, y = cx + c * a - s * (v + dv), cy + s * a + c * (v + dv)
                if floor is None or y < floor: put(x, y, 1)


def ripple(put, cx, cy, c, s, R, t, life=1.0, kick=0):
    """門：一個斜著看的圓環（長軸垂直於射出的方向），裡面是暗的、劍從中間出來；外面有一圈往外擴開、越來越淡的水波。
    life 0..1 是打開的程度；kick＝剛射出一把劍，外圈多震一下"""
    R *= life; b = R * .42
    if R < 1.5: return
    def ring(k, step, keep):
        for n, d in enumerate(range(0, 360, step)):
            a = math.radians(d)
            if (n + t) % keep[1] < keep[0]: put(cx - s * R * k * math.cos(a) + c * b * k * math.sin(a), cy + c * R * k * math.cos(a) + s * b * k * math.sin(a), 1)
    ring(1, 5, (1, 1))
    k = (beat(t) * .11) % 1
    ring(1.25 + .45 * k, 9, (2, 3) if k < .5 else (1, 3))
    if kick: ring(1.2, 12, (1, 1))


# ---------------------------------------------------------------- 大招：劍雨連射。c＝大招效果開始後第幾格（和其他大招一樣從集氣結束算起）
SPEED, PEEK, STUCK, MAXA = 12, 9, 15, 24       # 劍飛行每格幾點、還沒發射時探出門幾點、插在地上停幾格、飛行方向和水平的夾角最多幾度
# 十個門：（中心欄、中心列、半徑）。
# 畫面上主角左右都有門；不要那麼規則）。主角佔第 6–40 欄、第 16–53 列
GATES = [(2, 9, 5), (14, 3, 7), (45, 2, 6), (59, 10, 8), (50, 21, 4), (63, 27, 6), (47, 35, 6), (1, 25, 6), (5, 40, 4), (57, 40, 4)]
OPENS = [5, 0, 3, 7, 9, 1, 8, 4, 6, 2]         # 每個門第幾個打開（不照位置的順序）
SEQ = [3, 7, 1, 9, 5, 2, 8, 0, 6, 4]           # 輪到哪個門射（不照位置的順序，看起來才像亂射）
FACE = (math.cos(math.radians(12)), math.sin(math.radians(12)))      # 這面牆朝向哪裡（所有門的橢圓都用這個方向）
FIRE0, SHOTS = 36, 4                           # 第一把發射的格、每個門射幾把（每 1.5 格射一把，共 40 把）
PLAN = sorted((FIRE0 + fr(SEQ.index(i) + k * len(GATES)), i) for i in range(len(GATES)) for k in range(SHOTS))      # 每一把：（第幾格發射、哪個門）
FIRST = [min(f for f, j in PLAN if j == i) for i in range(len(GATES))]; LAST = [max(f for f, j in PLAN if j == i) for i in range(len(GATES))]
BIG = FIRE0 + fr(len(PLAN) + 4)                  # 大波紋打開的格
BIGP, BX = (28, 14), 112                       # 大波紋的中心（同一面牆的正中央，在主角頭的後面）、巨劍的落點
_d = math.hypot(BX - BIGP[0], GROUND - 1 - BIGP[1]); BC, BS = (BX - BIGP[0]) / _d, (GROUND - 1 - BIGP[1]) / _d; BD = (GROUND - 1 - BIGP[1]) / BS      # 巨劍的方向（約 25 度）、從門到地面的距離
BSPEED = 16; BFIRE = BIG + 30; BHIT = BFIRE + math.ceil((BD - 20) / BSPEED)      # 巨劍每格飛幾點、射出的格、落地的格
TOTAL = BHIT + 39                              # 整段效果的格數：落地後聖光擴散 9 格、蓋滿停 8 格、變淡 12 格，再留一點
SPIN0, SPIN1, TURNS = BIG, BFIRE - 2, 4          # 巨劍射出前法杖旋轉：從第幾格轉到第幾格（接著往前一指）、總共轉幾圈


def spin(c):
    """第 c 格杖頭朝哪裡（度，90＝朝上）：從直立開始往前倒著轉，越轉越快，最後停在往前指的角度"""
    u = min(1, max(0, (c - SPIN0) / (SPIN1 - SPIN0))); f = u * u / .7 if u < .35 else .175 + (u - .35) * (1 - .175) / .65; return 90 - (64 + 360 * TURNS) * f


def back(put, c, fly, stuck, sparks):
    """這一格除了聖光以外的全部（畫在主角後面）：門與探出來的劍尖、飛行中的劍（fly：每把的門中心、角度、劍尖離門多遠）和拖在後面的虛線、
    插在地上的劍（stuck：門中心、角度、多遠、第幾格插的）、打中怪的火花（sparks：位置、第幾格）、大波紋與巨劍"""
    for i, (x, y, R) in enumerate(GATES):
        op = fr(int(OPENS[i] * 1.5)); life = min(1, (c - op) / 7.5) if c < LAST[i] + 6 else max(0, 1 - (c - LAST[i] - 6) / 6)
        if c >= op and life > 0: ripple(put, x, y, *FACE, R, c + 6 + x * 3 + y, life, any(f == c and j == i for f, j in PLAN))
        if op + 6 <= c < FIRST[i]: blade(put, "sword", x, y, *FACE, min(PEEK, c - op - 6))
    if c >= BIG:
        life = min(1, (c - BIG) / 9) if c < BFIRE + 6 else max(0, 1 - (c - BFIRE - 6) / 7.5)
        if life > 0: ripple(put, *BIGP, *FACE, 17, c + 6, life, 0 <= c - BFIRE < 2)
        if BIG + 9 <= c < BFIRE: blade(put, "giant", *BIGP, BC, BS, min(20, (c - BIG - 9) * 1.2))
    L = SHAPES["sword"][1]
    for x, y, ang, out in fly:
        cs, sn = math.cos(math.radians(ang)), math.sin(math.radians(ang)); blade(put, "sword", x, y, cs, sn, out)
        for a in range(0, int(out - L) - 2, 2): put(x + cs * a, y + sn * a, 1)
    for x, y, ang, out, f in stuck:            # 插在地上的劍：停一下就消失（最後 4 格閃爍）
        k = c - f
        if 0 < k < STUCK and (k < STUCK - 4 or k % 2): blade(put, "sword", x, y, math.cos(math.radians(ang)), math.sin(math.radians(ang)), out, GROUND)
    for x, y, f in sparks:                     # 打中怪的火花：一顆小星
        k = c - f
        for r in range(1, 5 - tick(k)) if 0 <= k < 5 else ():
            put(x + r, y, 1); put(x - r, y, 1); put(x, y + r, 1); put(x, y - r, 1)
    if BFIRE <= c < BHIT: blade(put, "giant", *BIGP, BC, BS, 20 + BSPEED * (c - BFIRE + 1))
    elif BHIT <= c <= BHIT + 9: blade(put, "giant", *BIGP, BC, BS, BD + 5, GROUND)      # 巨劍插在地上，被擴散的聖光蓋過去之後就不在了
