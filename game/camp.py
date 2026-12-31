"""計時器：魔女用衝擊波把怪推出畫面，立一塊禁止牌子、點起篝火，坐在旁邊打瞌睡，右上方倒數。
流程：wave 衝擊波 → build 牌子與篝火落下、坐下 → set 設定 → run 倒數 ⇄ pause 暫停 → ring 時間到 → out 收場 → 回去打怪。
按鍵三顆（鍵盤右邊數來第二欄，由上到下）：UP 增加、MAIN 主鍵、DOWN 減少。打怪時按任何一顆都會進來（那一下只進來，不加減）。
時間一律用外面給的 now（秒，實際時間）：切到別的頁就不會要畫面、格數會停，倒數不能跟著停。動畫才用格數。
這裡不碰遊戲的規則；怪物、換場、擊殺數由 idle.py 的 Game 處理，畫怪物與資訊列的函式由 idle.py 填進 ui。"""
import math
import stage
import girl as witch
from mock import px, box, W
import mock as m

G, HX = 54, 6                                    # 地面列、主角左緣（和 idle.py 相同）
UP, MAIN, DOWN = 0, 1, 2
ui = {}                                          # idle.py 填：mob、info、burst、orb、shift、KINDS、FACES
sin, cos, pi = math.sin, math.cos, math.pi

# ---- 時間與按鍵的規則
FIRST = 10                                       # 預設幾分鐘；之後從上次設定的時間開始
LONG, HOLD, REPEAT = 1.0, .4, .1                 # 主鍵長按幾秒＝停止；增減鍵按住幾秒開始連續、每隔幾秒一次
MOST = 99                                        # 最多幾分鐘
RING = 30                                        # 時間到之後幾秒沒人按就自動回去打怪
# ---- 各段的格數
WAVE, BUILD, OUT = 42, 84, 40
HIT, CX = 9, HX + 22                             # 衝擊波在第幾格放出、中心在第幾欄
PEEK, PEEK_AT, PEEK_LEN = 3600, 900, 86          # 倒數中每隔幾格有怪探頭（2 分鐘）、第一次在第幾格（30 秒）、一次幾格


# ================================================================ 圖案 ================================================================
def halo(pts):
    """畫一組點 {(x, y): 亮暗}，外圍留 1 點暗邊，地面線以上才畫"""
    for x, y in pts:
        for u in (-1, 0, 1):
            for v in (-1, 0, 1):
                if (x + u, y + v) not in pts and y + v < G: px(x + u, y + v, 0)
    for (x, y), v in pts.items():
        if y < G: px(x, y, v)


BAN = ["..###..", ".#####.", "###..##", "####.##", "#.###.#", "#..####", "##..###", ".#####.", "..###.."]      # 禁止符號


def _board():
    """木牌：整片亮的木板釘在木樁上，符號是暗點。只在一個軸上轉（繞著木樁左右轉），左邊近、比較高，右邊遠、比較矮，所以是梯形；不畫側面的厚度。
    回傳 {(x, 離地高度): 亮暗}，x=0 是木樁"""
    P = {}; mid = 10
    for y in range(0, 8): P[-2, y] = P[1, y] = 0; P[-1, y] = P[0, y] = 1
    for u in range(13):
        h = round(7 - 2 * u / 12)
        for v in range(-h, h + 1): P[u - 6, mid + v] = 1
    for r, row in enumerate(BAN):
        for c, q in enumerate(row):
            if q == "#": P[c - 3, mid + 4 - r] = 0
    return P


BOARD, SX = _board(), 101                        # 木牌、木樁在第幾欄（右邊留一隻怪的寬度給探頭的怪）


def sign(y=0, ang=0.0):
    """y＝離地幾點、ang＝往右倒幾度（以木樁底為軸）"""
    c, s = cos(math.radians(ang)), sin(math.radians(ang)); out = {}
    for X in range(-16, 40):
        for Y in range(-3, 40):
            q = BOARD.get((round(X * c - Y * s), round(X * s + Y * c)))
            if q is not None: out[SX + X, G - 1 - Y - y] = q
    halo(out)


FX, LEVELS, LOOP = 59, 6, 48                     # 篝火在第幾欄、火勢分幾級、火焰幾格一輪（實機可以事先畫好 LEVELS x LOOP 張，加上沒有火的一張）


def bonfire(t, level):
    """篝火。t＝第幾格（每 LOOP 格重複）、level＝火勢 0..LEVELS，0＝沒有火。回傳 {(x, 離地高度): 亮暗}"""
    P = {}; size = level / LEVELS; a1 = 2 * pi * (t % LOOP) / LOOP
    def stone(x, y, a, b, k):
        for u in range(-a - 1, a + 2):
            for v in range(-b - 1, b + 2):
                e = (abs(u) / (a + .4)) ** 2.4 + (abs(v) / (b + .4)) ** 2.4
                if y + v < 0: continue
                if e <= 1: P[x + u, y + v] = int(not (u + k > 0 and v < 0 and (u + v + k) % 2 == 0))      # 右下是陰影
                elif e <= 2.3: P[x + u, y + v] = 0
    def log(x0, y0, x1, y1):
        n = int(max(abs(x1 - x0), abs(y1 - y0)) * 3); C, E = set(), set()
        for i in range(n + 1):
            cx, cy = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
            for a in range(-3, 4):
                for b in range(-3, 4):
                    X, Y = round(cx) + a, round(cy) + b; d = math.hypot(X - cx, Y - cy)
                    if d <= 1.05: C.add((X, Y))
                    elif d <= 2.0: E.add((X, Y))
        for q in E - C: P[q] = 1
        for q in C: P[q] = int((q[0] * 3 + q[1] * 5) % 11 == 0)
    for x, y in ((-7, 7), (0, 8), (7, 7)): stone(x, y, 3, 1, 0)                # 後面的石頭
    log(-8, 5, 4, 14); log(8, 5, -4, 14)                                       # 後面兩根木柴
    if level > 0:
        k = .35 + .65 * size
        def flame(c, H, w, ph, y0):
            """一道火舌：回傳一個函式，給離地高度，回答（中線、半寬）"""
            H = H * k * (1 + .10 * sin(3 * a1 + ph * 2)); w = w * (.5 + .5 * size)
            def f(y):
                q = (y - y0) / H
                if not 0 <= q <= 1: return None
                return c * (.5 + .5 * size) + (2.6 * sin(2 * a1 + ph + q * 3.4) + .8 * sin(5 * a1 + q * 7)) * q ** 1.3, w * (min(1, (q + .12) * 4.2) ** .5) * (1 - q) ** .8 + .25
            return f
        F = [flame(0, 25, 6.4, 0, 5), flame(-5.5, 14, 3.1, 2.1, 6), flame(5.5, 16, 3.1, 4.4, 6)]; I = flame(.3, 15, 3.4, .7, 6); K = flame(0, 6, 1.7, 1.5, 6)
        for y in range(4, 34):
            for x in range(-13, 14):
                on = [f(y) for f in F]
                if not any(o and abs(x - o[0]) <= o[1] for o in on): continue
                i, c = I(y), K(y); v = 1
                if i and abs(x - i[0]) <= i[1]: v = int((x + y) % 2 == 0)      # 火裡面一層網點、最裡面再亮
                if c and abs(x - c[0]) <= c[1]: v = 1
                P[x, y] = v
    log(-9, 4, 6, 8); log(9, 4, -6, 8)                                         # 前面交叉的兩根
    for x, y, a, b, q in ((-13, 4, 2, 2, 1), (13, 4, 2, 2, 0), (-9, 2, 3, 2, 0), (9, 2, 3, 2, 1), (-3, 1, 3, 2, 1), (4, 1, 3, 2, 0)): stone(x, y, a, b, q)      # 前面的石頭
    return P


def fire(t, level, y=0):
    halo({(FX + a, G - 1 - b - y): v for (a, b), v in bonfire(t, level).items()})
    for k in range(5) if level > 0 else ():      # 往上飄的火星
        a = (t * .8 + k * 7) % 35; x = FX + 7 * sin(k * 2.3 + a * .2); yy = G - 14 - a * .7
        if a < 30 * level / LEVELS + 5 and yy > 30: px(x, yy)


SEG = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}
DW, DH, ST = 12, 22, 3                           # 數字的寬、高、筆畫粗
TX, TY = 64, 4                                   # 數字的左上角：右上方整塊給數字


def digit(x, y, c):
    w, h, k = DW, DH, ST; g = (h - k) // 2
    R = {"a": (1, 0, w - 2, k), "b": (w - k, 1, k, g + 1), "c": (w - k, g + 1, k, h - g - 2), "d": (1, h - k, w - 2, k), "e": (0, g + 1, k, h - g - 2), "f": (0, 1, k, g + 1), "g": (1, g, w - 2, k)}
    for q in SEG[c]: box(x + R[q][0], y + R[q][1], *R[q][2:])


def blank(): box(TX - 2, TY - 2, 128 - TX + 2, DH + 4, 0)


def clock(sec, dy=0, colon=True):
    """倒數的數字（分:秒）。畫完之後火要再畫一次：火焰可以碰到數字，火在前面"""
    blank()
    for i, c in enumerate("%02d%02d" % (sec // 60, sec % 60)): digit(TX + (0, 14, 35, 49)[i], TY + dy, c)
    if colon: box(TX + 29, TY + dy + 6, 3, 3); box(TX + 29, TY + dy + 13, 3, 3)


def dashes():
    """時間到顯示的「--:--」。不清整塊底色，只在每個字周圍留 2 點暗邊，一亮一滅時後面的星空才不會跟著變黑"""
    R = [(TX + 29, TY + 6, 3, 3), (TX + 29, TY + 13, 3, 3)] + [(TX + x + 2, TY + 10, 8, 3) for x in (0, 14, 35, 49)]
    for x, y, w, h in R: box(x - 2, y - 2, w + 4, h + 4, 0)
    for r in R: box(*r)


def bars(): blank(); box(TX + 20, TY + 2, 6, 18); box(TX + 34, TY + 2, 6, 18)      # 暫停符號


ZS, ZL = ["###", ".#.", "###"], ["#####", "...#.", "..#..", ".#...", "#####"]


# 打盹的節奏：12 秒一輪，點一下，隔 5 秒再連點兩下
NAP, NODS = 360, ((130, 148), (290, 300), (308, 326))


def zzz(t):
    """三個 Z 輪流從帽子旁邊往上飄，小的變大的；每 78 格一輪"""
    for k in range(3):
        a = (t + k * 26) % 78
        if a > 70: continue
        x, y = round(37 + a * .05 + 2 * sin(a * .13 + k)), round(22 - a * .17)
        halo({(x + i, y + j): 1 for j, r in enumerate(ZS if a < 26 else ZL) for i, c in enumerate(r) if c == "#"})


def bubble(x, y, r):
    """鼻子前的泡泡，r＝1.5 或 2.5（3 點或 5 點寬）"""
    P = {}
    for i in range(-3, 4):
        for j in range(-3, 4):
            d = math.hypot(i, j)
            if d <= r + .3: P[round(x) + i, round(y) + j] = int(d > r - .8)
    halo(P)


def pop(x, y, k):
    """泡泡破掉的第 k 格"""
    for n in range(8):
        for d in (4, 5): px(x + cos(n * pi / 4) * (k + d), y + sin(n * pi / 4) * (k + d))


def sparkle(x, y, k):
    """一圈往外散的光點（法杖收掉與出現、數字出現時）"""
    for n in range(7) if k < 10 else ():
        a = n * 2 * pi / 7 + .3; r = 2 + k * 1.3; X, Y = x + cos(a) * r, y + sin(a) * r; px(X, Y)
        if k < 5: px(X + 1, Y); px(X - 1, Y); px(X, Y + 1); px(X, Y - 1)


def bang(x, y): box(x, y, 5, 10, 0); box(x + 1, y + 1, 3, 5); box(x + 1, y + 7, 3, 2)      # 怪物頭上的驚嘆號


def flip(rows): w = max(map(len, rows)); return [r.ljust(w)[::-1] for r in rows]           # 左右翻面＝轉身


# ================================================================ 狀態與畫面 ================================================================
class Camp:
    def __init__(self):
        self.state, self.c = None, 0             # 現在在哪一段（None＝在打怪）、這一段的第幾格
        self.mins, self.left, self.total = FIRST, 0.0, 1.0      # 設定的分鐘、暫停時還剩幾秒、這次倒數總共幾秒（算火勢用）
        self.end = 0.0                           # 倒數到什麼時候（now）
        self.down = {}                           # 按住的鍵 → 下一次該觸發的時間；主鍵＝什麼時候算長按
        self.bump, self.slept, self.rang, self.sat = -99, 0, 0.0, False
        self.want = False                        # 打怪時按了計時器鍵，等這一格開始處理（放大招時要等大招放完）
        self.fly, self.props = [], []            # 被吹走的怪物與場景小物

    # ---- 按鍵。k＝UP、MAIN、DOWN；down＝按下或放開
    def key(self, k, down, now):
        if self.state is None:
            if down: self.want = True
            return
        if not down:
            if self.down.pop(k, None) is not None and k == MAIN: self.press(now)      # 主鍵放開時才動作，因為長按是停止
            return
        if self.state == "ring": self.go("out"); return
        if self.state in ("wave", "build") and k == MAIN: self.down[k] = now + LONG      # 開場時就按住主鍵：先記著，一直按到設定時間就算長按
        if self.state not in ("set", "run", "pause"): return
        self.down[k] = now + (LONG if k == MAIN else HOLD)
        if k != MAIN: self.add(1 if k == UP else -1, now)

    def press(self, now):
        """主鍵短按：開始、暫停、繼續"""
        if self.state == "set": self.total = self.left = self.mins * 60.0; self.end = now + self.left; self.slept = 0; self.go("run")
        elif self.state == "run": self.left = max(0.0, self.end - now); self.go("pause")
        elif self.state == "pause": self.end = now + self.left; self.go("run")

    def add(self, d, now):
        """加減 1 分鐘。設定時改的是分鐘；倒數與暫停時改剩餘時間，剩不到 1 分鐘就不能再減"""
        if self.state == "set": self.mins = min(MOST, max(1, self.mins + d))
        else:
            left = self.end - now if self.state == "run" else self.left; to = left + d * 60
            if 0 < to <= MOST * 60 + 59:
                if self.state == "run": self.end += d * 60
                else: self.left = to
                self.total = max(self.total, to)
        self.bump = self.c

    def go(self, state):
        self.sat = self.state in ("set", "run", "pause")      # 收場時是不是還坐著
        self.state, self.c, self.bump = state, -1, -99
        if state not in ("build", "set"): self.down = {}         # 開場的兩段之間按著的主鍵要留著

    def hold(self, now):
        """按住的鍵：主鍵滿 1 秒就停止；增減鍵連續觸發"""
        if self.state in ("set", "run", "pause") and self.down.get(MAIN, now + 1) <= now: self.go("out"); return
        for k in (UP, DOWN):
            while k in self.down and self.down[k] <= now: self.down[k] += REPEAT; self.add(1 if k == UP else -1, now)

    # ---- 每一格
    def start(self, g):
        """進計時器：記下畫面上的怪物與小物，準備吹走"""
        self.go("wave"); self.want = False
        self.fly = [{"k": e["k"], "x": e["x"], "y": 0.0, "v": 7.5 + i * 5 % 7 * .2, "vy": 2.6 + i * 3 % 5 * .35, "hit": False} for i, e in enumerate(g.mobs) if e["x"] < W + 4]
        self.props = [{"rows": stage.SPRITES[n], "x": float(x), "y": 0.0, "v": 0.0, "vy": 3.4, "hit": False} for n, x in stage.items(stage.combo(g.scene)[0], g.s)]

    def step(self, g, now):
        """往前一格。回傳 False＝這一格結束計時器、回去打怪"""
        self.hold(now); self.c += 1; c = self.c
        if self.state == "wave" and c >= WAVE: self.go("build"); self.c = 0
        elif self.state == "build" and c >= BUILD: self.go("set"); self.c = 0
        elif self.state == "run":
            self.slept += 1
            if now >= self.end: self.go("ring"); self.c = 0; self.rang = now
        elif self.state == "ring" and now - self.rang >= RING: self.go("out"); self.c = 0
        elif self.state == "out" and c >= OUT: self.state = None; return False
        if self.state == "wave": self.blow()
        return True

    def blow(self):
        """衝擊波掃到的怪物往右飛；小物往兩邊飛"""
        front = (self.c - HIT) * 7
        for e in self.fly:
            if not e["hit"] and front > 0 and CX + front >= e["x"] + len(ui["KINDS"][e["k"]][0][0]) / 2: e["hit"] = True
            if e["hit"]: e["x"] += e["v"]; e["y"] = max(0.0, e["y"] + e["vy"]); e["vy"] -= .32
        for e in self.props:
            mid = e["x"] + len(e["rows"][0]) / 2
            if not e["hit"] and front > 0 and abs(mid - CX) <= front: e["hit"] = True; e["v"] = 8.5 if mid > CX else -8.5
            if e["hit"]: e["x"] += e["v"]; e["y"] += e["vy"]; e["vy"] -= .25

    def level(self, now):
        """火勢：剩越少越小，最後還留一點，時間到才熄"""
        left = self.left if self.state == "pause" else self.end - now
        return max(1, min(LEVELS, round(LEVELS * (.25 + .75 * left / self.total))))

    def draw(self, g, now):
        c, st = self.c, self.state; t = g.t; tip = witch.tip(HX, G - witch.H, "rest", 0, 0)
        if st == "wave": return self.draw_wave(g)
        if st == "out": return self.draw_out(g)
        m.clear(); stage.camp(px, g.s, t, g.scene); shake = 0
        if st == "build":
            if c >= 4:                           # 牌子掉下來，彈一下、左右晃幾下站穩
                k = c - 4; y = max(0, 58 - .75 * k * k); b = k - 9
                if b >= 0: y = max(0, 5 * sin(min(1, b / 7) * pi)) if b < 7 else 0
                sign(int(y), 7 * sin(b * .9) * math.exp(-b * .13) if b >= 7 else 0)
                for i in range(3) if 0 <= b < 6 else (): px(SX - 4 - b * 2 - i * 2, G - 1 - (i * 3 + b) % 4); px(SX + 4 + b * 2 + i * 2, G - 1 - (i * 3 + b) % 4)
                if b in (0, 1): shake = 2 - b
            if c >= 24:                          # 篝火落下、點燃
                k = c - 24; b = k - 9; fire(t, max(0, min(LEVELS, round((b - 8) / 10 * LEVELS))) if b >= 8 else 0, int(max(0, 50 - .7 * k * k)))
                if b in (0, 1): shake = 1
            if c < 56: witch.paint(px, HX, G - witch.H, "rest", 0, 0)
            else: witch.sit(px, HX, G); sparkle(*tip, c - 56)      # 法杖化成光點，她坐下
        elif st == "set":
            fire(t, LEVELS)
            clock(self.mins * 60, -2 if c - self.bump < 3 else 0); fire(t, LEVELS)      # 設定時數字和冒號都不閃
            sign(); witch.sit(px, HX, G); sparkle(TX + 30, TY + 11, c)
        elif st == "run":
            f = self.level(now); clock(math.ceil(self.end - now), 0, (c // 15) % 2 == 0); fire(t, f); sign(); self.doze(self.slept, self.peek(now))
        elif st == "pause":
            if (c // 10) % 2 == 0 or c - self.bump < 14: clock(math.ceil(self.left))
            else: bars()
            fire(t, self.level(now)); sign(); ox, oy = witch.sit(px, HX, G)
            if c < 4: pop(ox + 32, oy + 15, c)
        elif st == "ring":
            if c < 12 or (c // 15) % 2 == 0: dashes()                       # 時間到：「--:--」一亮一滅
            fire(t, 0); sign()
            for k in range(6) if c < 80 else ():                            # 熄掉的煙
                a = (c + k * 7) % 42
                if a < 34: px(FX + 2 * sin(a * .2 + k), G - 14 - a * .5)
            if c < 5: ox, oy = witch.sit(px, HX, G); pop(ox + 32, oy + 15, c)
            elif c < 12: witch.sit(px, HX, G, None, (c - 4) // 2)
            else: witch.paint(px, HX, G - witch.H - (max(0, int(5 * sin((c - 12) / 9 * pi))) if c < 21 else 0), "rest", 0, 0)      # 驚醒跳起來
            if c < 3: ui["shift"](m.fb, 2 - c, 0)
        if shake: ui["shift"](m.fb, 0, shake)
        ui["info"](g, False); return [r[:] for r in m.fb]

    def doze(self, t, sound):
        """打盹：身體不動，偶爾點一下頭；sound＝有怪在探頭，這時不點頭。泡泡跟著呼吸變大變小，也跟著頭移動"""
        c = t % NAP; k = 0
        for a, b in () if sound else NODS:
            if a <= c < b: k = 2 if a + 2 <= c < b - 2 else 1      # 帽簷前緣慢 2 格才到底，回來時先抬
        ox, oy = witch.sit(px, HX, G, k); d = int(k > 0)
        r = 1.5 if cos(t * 2 * pi / 60) > 0 else 2.5; bubble(ox + 28 + r + d, oy + 15 + d, r); zzz(t)

    def peek(self, now):
        """偶爾有怪從右邊探頭：走出來、看到牌子跳一下、發抖、轉身走回去。回傳現在是不是正在探頭"""
        n, k = divmod(self.slept - PEEK_AT, PEEK)
        if self.slept < PEEK_AT or k >= PEEK_LEN or self.end - now < 5: return False
        face, back = ui["FACES"][n % len(ui["FACES"])]; w = len(face[0][0]); x = float(W - min(w, k * .75)); hop = 0
        if 26 <= k < 34: hop = max(0, round(4 * sin((k - 26) / 8 * pi)))
        if 38 <= k < 52: x += 1 if k // 2 % 2 == 0 else -1
        if k >= 52: x = W - w + max(0, k - 56) * 1.1; hop = max(0, round(3 * sin((k - 52) / 6 * pi))) if k < 58 else 0      # 小跳一下轉身
        art = (back if k >= 54 else face); rows = art[k // 7 % len(art) if not 26 <= k < 58 else 0]
        ui["mob"](x, G - len(rows) - hop, rows)
        if 26 <= k < 48: bang(W - w // 2 - 3, max(TY + DH + 1, G - len(rows) - 13))      # 不碰到上面的數字
        return True

    def mix(self, g, q, swept):
        """白天和計時器的夜空之間的過渡：依固定的順序一點一點換。q＝換了幾成"""
        m.clear()
        if q >= 1: stage.camp(px, g.s, g.t, g.scene); return
        stage.draw(px, g.s, g.t, g.scene, swept)
        if q <= 0: return
        a = [r[:] for r in m.fb]; m.clear(); stage.camp(px, g.s, g.t, g.scene)
        for y in range(G + 2):
            for x in range(W):
                if (x * 7 + y * 13 + x * y) % 17 >= q * 17: m.fb[y][x] = a[y][x]

    def draw_wave(self, g):
        c = self.c; w = c - HIT; front = max(0, w * 7); self.mix(g, (c - 14) / 26, (CX, front))
        if w >= 0:
            for j, (lag, gap) in enumerate(((0, 1), (3, 2), (6, 3))):       # 貼著地面往外擴的橢圓：前緣兩點粗，後面兩圈越來越疏
                rr = (w - lag) * 7
                for n in range(720) if 0 < rr < 190 else ():
                    a = n * pi / 360; X, Y = CX + rr * cos(a), G - 3 + rr * .20 * sin(a)
                    if n % gap == 0 and Y < G:
                        px(X, Y)
                        if j == 0: px(X, Y - 1)
            for side in (-1, 1):                                            # 前緣捲起的塵
                for i in range(9):
                    X = CX + side * (front - i * 1.5); h = int(max(0, (7 - abs(i - 2) * 1.2) * min(1, w / 4)))
                    for d in range(h):
                        if (int(X) + d) % 2 == 0 or d == h - 1: px(X, G - 1 - d)
        for e in self.props:
            for j, q in enumerate(e["rows"]):
                y = G - len(e["rows"]) + j - int(e["y"])
                for i, z in enumerate(q):
                    if z != " " and y < G: px(e["x"] + i, y, int(z == "#"))
        for e in reversed(self.fly):
            if e["x"] < W: rows, lift, _ = ui["KINDS"][e["k"]]; ui["mob"](e["x"], G - len(rows) - lift - int(e["y"]), rows)
        if c < 30: tip = witch.paint(px, HX, G - witch.H, "raise", c // 3 % 2 if c < HIT - 1 else 0, 0)
        else: witch.paint(px, HX, G - witch.H, "rest", 0, 0)
        if c < HIT - 1: ui["orb"](px, *tip, 2 + c * .5, c * .7)
        if w in (0, 1): ui["burst"](px, CX, G - 4)
        if w in (1, 2, 3, 4): ui["shift"](m.fb, 2 if w % 2 == 0 else -2, 0)
        ui["info"](g, True); return [r[:] for r in m.fb]

    def draw_out(self, g):
        """收場：牌子往右倒下，篝火閃幾下消失，天色變回來；g.mobs 已經換成一批新的怪，從右邊走進來"""
        c = self.c; self.mix(g, 1 - c / 30, None)
        if c < 19: sign(0, min(95, .28 * c * c))
        if c < 14 and c % 4 < 3: fire(g.t, 0)
        if self.sat and c < 6: witch.sit(px, HX, G)
        else:
            tip = witch.paint(px, HX, G - witch.H, "rest", 0, 0)
            if self.sat: sparkle(*tip, c - 6)
        for e in reversed(g.mobs):
            if e["x"] < W: rows, lift, _ = ui["KINDS"][e["k"]]; ui["mob"](e["x"], G - len(rows) - lift, rows)
        ui["info"](g, True); return [r[:] for r in m.fb]
