"""整個人約 38 點高（帽子 11 點、帽子以下 27 點）、寬約 30 點。動作表上沒有法杖，月牙法杖是程式接到手上的。
和背景的隔離：每個亮點外面留 1 點暗邊，帽子、身體這些被線條圍起來的內部也塗暗，背景不會透進來。
介面和舊的 witch.py 相同（paint、clear、tip、trail、H、POSES），idle.py 不必知道裡面是哪一種主角。舊的 witch.py 留著沒刪，已不使用。"""
import math, os
import greatsword
from tempo import smooth
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sheet")


def _load(name, crop=None, eyes=None):
    g = open(os.path.join(HERE, name + ".txt")).read().split()
    while g and g[-1].count("#") > .7 * len(g[-1]): g.pop()               # 圖上畫的地面線不要
    while g and "#" not in g[-1]: g.pop()
    if crop: g = [r[:crop] for r in g]                                    # 右邊畫在圖裡的特效切掉，特效由程式另外畫
    g = [list(r) for r in g]
    for bar, top, *wide in eyes or ():                                    # 眼睛照原圖修正：取圖時格子差一點就會變形
        for b in range(top - 1, top + 4):                                 # 先把這隻眼睛附近取到的暗點清掉
            for a in (bar - 1, bar) + ((bar + 1,) if wide else ()):
                if g[b][a] == ".": g[b][a] = "#"
        for a, b in ((bar, top), (bar - 1, top + 1), (bar, top + 1), (bar - 1, top + 2), (bar, top + 2)): g[b][a] = "."      # 每隻眼睛 5 點：直的 3 點，左邊貼下面 2 點；兩隻一樣大
    g = ["".join(r) for r in g]
    return _image({(i, j) for j, r in enumerate(g) for i, c in enumerate(r) if c == "#"}, len(g))


def _image(lit, h):
    """由亮點算出一張圖要用的東西：亮點、要塗暗的範圍（亮點外 1 點與被圍起來的內部）、高度、臉的右緣"""
    w = max(i for i, j in lit) + 1
    near = {(i + u, j + v) for i, j in lit for u in (-1, 0, 1) for v in (-1, 0, 1)}             # 亮點外面 1 點的暗邊
    seen, todo = set(), [(-2, -2)]                                        # 從外面灌進去，灌不到的就是被圍起來的內部
    while todo:
        q = todo.pop()
        if q in seen or q in near or not (-2 <= q[0] <= w + 1 and -2 <= q[1] <= h + 1): continue
        seen.add(q); todo += [(q[0] + 1, q[1]), (q[0] - 1, q[1]), (q[0], q[1] + 1), (q[0], q[1] - 1)]
    solid = {(i, j) for i in range(-1, w + 1) for j in range(-1, h + 1) if (i, j) not in seen}
    face = max(max(i for i, j in lit if j == r) for r in range(12, 17))    # 臉的右緣：各格用它對齊，頭才不會左右晃
    return {"lit": lit, "solid": solid, "h": h, "face": face}


def _hat(body, hat):
    """換帽子：body 這張圖的帽子（第 0–9 列，加上帽簷右端垂下來的一點、左邊垂下來的帽尖）換成 hat 那張的，臉對齊臉"""
    ishat = lambda a, b, f: b <= 9 or (b == 10 and a + FACE - f["face"] >= 26) or (b <= 17 and a + FACE - f["face"] <= 9)
    k = body["face"] - hat["face"]
    return _image({q for q in body["lit"] if not ishat(*q, body)} | {(a + k, b) for a, b in hat["lit"] if ishat(a, b, hat)}, body["h"])


# 每格兩隻眼睛的位置（直的那一條在第幾欄、最上面在第幾列），對照原圖放大後定的
EYES = {"walk0": ((19, 14, 1), (23, 14)), "walk1": ((18, 15, 1), (22, 15)), "walk2": ((17, 14, 1), (21, 14)), "walk3": ((23, 13, 1), (27, 13)), "cast0": ((17, 14, 1), (21, 14))}      # 第三個數字 1＝取圖時這隻眼睛比較寬，要多清掉右邊一欄
WALK = [_load("walk%d" % i, None, EYES["walk%d" % i]) for i in range(4)]
# 不為了輪廓完整加大橫線，不自己補線）。HOLD＝舉杖與蓄勢、REACH＝往前指與劈到底、SWEEP＝側揮、CAPE＝走路 4 格（只用在直劈剛開始蓄勢的兩格）
HOLD, REACH, SWEEP = _load("act_hold"), _load("act_reach"), _load("act_low")
CAPE = [_load("cape%d" % i) for i in range(4)]
for _f in CAPE + [HOLD, REACH, SWEEP]: _f["drop"] = (9, 11, 13)      # 新斗篷壓低時抽掉腰部的列，不動到後擺；跨步已經畫在圖裡，所以姿勢的跨步都是 0
SHOULDER = (25, 21)                             # 肩膀的位置（對齊臉之後的欄、列）
H, FACE = 38, 24                                # 高度（腳在最下面一列）、臉的右緣擺在第幾欄
# 側揮是走路那張的帽簷右端本來就鈍；法杖一律完整畫在帽子前面）
WIND_H = _hat(WALK[0], SWEEP); WIND_H["brim"] = True
HELD, HAND = (30, 26), (25, 23)      # 舉杖時、往前指時手的位置（對齊臉之後的欄、列）
GRIP = (25, 27)                                 # 走路時握法杖的位置：垂在身體前面的那隻手
# 法杖握在中段偏下，不握底端。動作表上沒有法杖，是程式接上去的
# 月牙法杖。
# 杖身筆直；杖頭是一彎開口朝前的細月牙，凹口裡一顆圓寶石。座標是（沿著杖身、超過杖身頂端幾點；往前幾點），每半點取一次，轉了角度才不會有洞。
MOON_AT, MOON_R, MOON_CUT, MOON_IN, GEM_R = 6, 6.5, 1.6, 5.8, 1.9      # 月牙外圓的圓心離杖身頂端幾點、外圓半徑、挖掉的內圓往前偏幾點、內圓半徑、寶石半徑
GEM = (MOON_AT, MOON_CUT + .3)                                          # 寶石的中心；特效（集氣的光球、光束、閃光）都從這裡出來
HEAD = [(a / 2, b / 2) for a in range(-2, 27) for b in range(-14, 15)
        if (math.hypot(a / 2 - MOON_AT, b / 2) <= MOON_R and math.hypot(a / 2 - MOON_AT, b / 2 - MOON_CUT) > MOON_IN) or math.hypot(a / 2 - GEM[0], b / 2 - GEM[1]) <= GEM_R]
# 每一格：（用哪張圖，握的位置，法杖角度 0=朝前 90=朝上，手以上的長度，手以下的長度，整個人往前幾點，上半身前傾(+)後仰(-)幾點，壓低幾點，跨步幾點）。
# 圖是 None＝走路的 4 格輪流。身體的動作是把同一張圖逐列位移做出來的
# 法杖的長度固定：走路、直劈、放招、高舉、集氣、射光束都在畫面的平面上，
# 一律手以上 UP 點、手以下 DOWN 點，只有握的位置和角度會變。
# 側揮例外：法杖繞著身體橫掃，會朝向或背向畫面，看起來本來就會變短，所以維持 12＋4
UP, DOWN = 16, 10
REST = (None, GRIP, 66, UP, DOWN, 0, 0, 0, 0)     # 走路：法杖斜拄在身前，杖頭在帽簷前面
LOW = (26, 26)                                  # 側揮時握的位置：手垂在腰旁，法杖繞著腰的高度掃
# 兩種揮法隨機出現。程式裡的名稱沿用 v（劈）、h（側揮）。
# 關鍵姿勢（白痕照這幾個姿勢畫，中間的過渡由 _swing() 算出來）：
# 劈：往後收、舉過頭頂（只給白痕用）、一格劈到底（跨大步、前傾、壓低身體，法杖斜指地面、杖頭貼近地面）。
# 少點力道，前期慢點後期快點——所以從蓄勢直接打到底，中間沒有過渡的姿勢
V_BACK, V_UP, V_HIT = (HOLD, HELD, 112, UP, DOWN, 0, -3, 0, 0), (HOLD, HELD, 88, UP, DOWN, 1, -2, 0, 0), (REACH, HAND, -20, UP, DOWN, 7, 8, 2, 0)
# 側揮多跨 2 點（7 → 9），怪物停的位置往後 3 點（idle.py 的 FRONT），兩招的月牙都落在第一隻怪身上、不碰到第二隻
# 側揮：法杖先甩到身後斜上方，再從身側由後上往前下掃過去，跨步壓低，
# 掃到前面斜指地面。手一直在腰的高度（LOW），和從頭頂劈下來的「劈」分得出來
H_BACK, H_HIT = (SWEEP, LOW, 162, 12, 4, 1, -3, 1, 0), (SWEEP, LOW, -18, 12, 4, 9, 5, 2, 0)
# 過渡：
# 蓄勢 7 格由走路的姿勢慢慢帶到最後面、越接近越慢；打到底停 5 格；收招 3 格，最後接上下一次蓄勢
WIND = [u * u * (3 - 2 * u) for u in (n / 7 for n in range(1, 8))]      # 蓄勢每一格走到幾成


def _mix(a, b, u, img, lift=0):
    """兩個姿勢之間的過渡：握的位置、角度、長度、身體各自漸變。lift＝中途把手抬高幾點（側揮時法杖從帽子上面繞到身後，不從臉上掃過）"""
    (ax, ay), (bx, by) = a[1], b[1]; ang, *rest = (p + (q - p) * u for p, q in zip(a[2:], b[2:]))
    return (img, (round(ax + (bx - ax) * u), round(ay + (by - ay) * u - lift * 6.75 * u * u * (1 - u))), round(ang, 1), *map(round, rest))


def _swing(back, hit, home, imgs, lift=0):
    """一次揮擊的所有姿勢：蓄勢 7 個、打到底 1 個、收招 3 個（home）。imgs＝這 11 個姿勢各用哪張圖"""
    return [(g, *p[1:]) for g, p in zip(imgs, [_mix(REST, back, u, None, lift) for u in WIND] + [hit] + home)]


# 收招的三格：
# 劈＝杖頭壓低、貼著地面往回拖到身邊才抬起；側揮＝順著橫掃的方向轉過身前，法杖一時朝向畫面外、看起來變短，貼著身體收回
V_HOME = [(None, (22, 25), -9, UP, DOWN, 6, 5, 1, 0), (None, (22, 27), 8, UP, DOWN, 2, 2, 0, 0), (None, (24, 27), 38, UP, DOWN, 0, 0, 0, 0)]
H_HOME = [(None, (26, 25), 2, 5, 11, 5, 3, 1, 0), (None, (25, 26), 40, 7, 10, 2, 1, 0, 0), (None, (25, 27), 58, 12, 10, 1, 0, 0, 0)]
V_IMGS = ["cape"] * 2 + [HOLD] * 5 + [REACH] * 2 + [None] * 2
H_IMGS = [None] * 2 + [WIND_H] * 3 + [SWEEP] * 4 + [None] * 2
POSES = {"rest": [REST], "v": _swing(V_BACK, V_HIT, V_HOME, V_IMGS), "h": _swing(H_BACK, H_HIT, H_HOME, H_IMGS, 11),
         "cast": [(REACH, HAND, 26, UP, DOWN, 5, 3, 0, 0)],                                                                                    # 按鍵放招：前傾、小跨一步，法杖指向前
         "raise": [(HOLD, HELD, 84, UP, DOWN, 0, -1, 0, 0), (HOLD, HELD, 80, UP, DOWN, 0, -1, 1, 0)],                                           # 高舉向天（隕石、暴風雪、雷雲落雷，以及劍雨連射召喚門的時候）：微微後仰，一上一下
         "charge": [(REACH, HAND, 0, UP, DOWN, 5, 2, 1, 0), (REACH, HAND, 2, UP, DOWN, 5, 2, 2, 0)],      # 光束集氣：法杖往前略朝下
         "spin": [(HOLD, HELD, 90, UP, DOWN, 0, -1, 0, 0), (HOLD, HELD, 90, UP, DOWN, 0, -2, 0, 0)],      # 劍雨連射：法杖在身前旋轉（whirl）
         "bow": [(HOLD, HELD, 90, UP, DOWN, 0, -1, 0, 0), (HOLD, HELD, 90, UP, DOWN, 0, -3, 0, 0), (HOLD, HELD, 90, UP, DOWN, 1, 1, 0, 0)],      # 光弓：展開、拉弓時微微後仰、放箭後回正；法杖不畫（_parts）
         "aim": [(REACH, HAND, -3, UP, DOWN, 5, 3, 0, 0)]}                                                    # 射出光束：法杖往前略朝下，杖頭大約在第 40 列。
# 一次揮擊的時間表：揮擊開始後第幾格用 POSES 裡的第幾個姿勢。共 15 格（0.5 秒），和 idle.py 的 BEAT 一樣長，連續揮的時候收招直接接下一次蓄勢。
# 之後再說少點力道、前期慢點後期快點——所以前段蓄勢拉長，然後一格就打到底、停住讓白痕留著
SWING = [0, 1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 14, 8, 9, 10]
SWING_HIT, TRAIL = 7, 6                         # 第幾格打中（SWING 裡第一次出現「打到底」的那一格）、白痕從打中起留幾格
# 計時器的坐姿。
# 坐下和開始睡的時候整個人都會往下降一下
SIT = _load("sit1")


def _shut(f):
    """閉眼：兩隻眼睛的暗點填亮，改成兩條橫的短線"""
    return {**f, "lit": (f["lit"] | {(x, y) for x in (21, 22, 25, 26) for y in (14, 15, 16)}) - {(x, 16) for x in (20, 21, 22, 24, 25, 26)}}


def _nod(f, front):
    """點頭：頭和帽子（第 17 列以上）往前 1 點、往下 1 點，帽簷前緣往下 front 點，脖子以下完全不動"""
    def dy(a, b): return front if a >= 25 and (b <= 6 or 30 <= a and b <= 10) else 1
    head = lambda S: {(a + 1, b + dy(a, b)) for a, b in S if b <= 17}; body = lambda S: {(a, b) for a, b in S if b > 17}
    return {**f, "lit": (body(f["lit"]) - head(f["solid"])) | head(f["lit"]), "solid": body(f["solid"]) | head(f["solid"])}


SHUT = [_shut(SIT)]                          # 睡著：0 平常、1 點頭（整顆頭 1 點）、2 點到底（帽簷前緣再多 1 點）
SHUT += [_nod(SHUT[0], 1), _nod(SHUT[0], 2)]


def sit(px, x, foot, nod=None, dy=0):
    """坐在地上的主角：x＝主角左緣（和 paint 的 x 相同）、foot＝地面列、nod＝None 睜眼醒著、0–2 閉眼睡著（SHUT：點頭到哪裡）、dy＝往上幾點（驚醒時彈起來）。回傳圖的左上角（畫面座標），泡泡用"""
    f = SIT if nod is None else SHUT[nod]; ox, oy = x + FACE - f["face"], foot - f["h"] - dy
    for a, b in f["solid"]:
        if oy + b < foot: px(ox + a - 1, oy + b, 0); px(ox + a, oy + b, 0); px(ox + a + 1, oy + b, 0)
    for a, b in f["lit"]:
        if oy + b < foot: px(ox + a, oy + b, 1)
    return ox, oy


DROP = (3, 7, 11)                                 # 壓低時從腳往上數第幾列不畫（膝蓋彎下去）；新斗篷的圖另外設（圖的 drop）


HIP, LEGS, SPLIT = 13, 12, 18                   # 從腳往上數第 13 列是臀部；臀部以下第 12 欄起是裙子和腿（再左邊是頭髮），第 18 欄起算前腳。欄是對齊臉之後的位置


BEND, STEP, NECK = 3.5, .35, 21                 # 前傾後仰最多彎幾點、超過的部分有幾成改成往前踏、從腳往上數第幾列起（下巴）不再彎


AXIS = 21                                       # 身體的中線在第幾欄（轉的時候前面往下、後面往上，以這一欄為準）


def _turn(r, tilt):
    """從腳往上數第 r 列，身體轉了 tilt 度（往前為正）時：（這一列往前幾點, 每往前 1 欄要往下幾點）。
    腳不動，越往上轉得越多，到下巴轉滿；頭和帽子整塊照這個角度轉"""
    k = math.tan(math.radians(tilt)); return k * (r * r / 2 / NECK if r < NECK else r - NECK / 2), k * min(1, max(0, r) / NECK)


def _press(r, tilt):
    """往前壓的時候，從腳往上數第 r 列另外再（往前, 往下）幾點：腳不動，越往上越多，頭整塊往前 9 點、往下 4 點，肩膀大約是頭的六成"""
    u = min(1, max(0, r - 3) / (NECK - 3)); k = max(0, tilt) / 24; return 9 * k * u ** 1.2, 4 * k * u


def _tilted(f, tilt):
    """圖 f 轉了 tilt 度的樣子。反過來查（畫面上每一點對應到原圖哪一點），臉和頭髮才不會轉出小破洞"""
    off, h = FACE - f["face"], f["h"]; out = {"lit": set(), "solid": set()}; dots = ((0, 0), (-1, 1), (0, 1), (-1, 2), (0, 2)); k = f["face"] - HOLD["face"]
    eyes = [(e + k, 14) for e in (22, 26)]; f = {**f, "lit": f["lit"] | {(e + a, t + b) for e, t in eyes for a, b in dots}}
    for y in range(-14, h + 1):
        for x in range(-12 - off, 52 - off):
            a, b = float(x), float(y)
            for _ in range(12): go, sink = _turn(max(0, h - 1 - b), tilt); fw, dn = _press(h - 1 - b, tilt); a = x - go - fw; b = y - sink * (a + off - AXIS) - dn
            q = (round(a), round(b))
            for k in out:
                if q in f[k]: out[k].add((x, y))
    for e, t in eyes:
        go, sink = _turn(h - 1 - t - 1, tilt); fw, dn = _press(h - 1 - t, tilt); x, y = round(e + go + fw), round(t + sink * (e + off - AXIS) + dn); out["lit"] -= {(x + a, y + b) for a, b in dots}
    return {**f, **out}


def _move(h, dx, lean, crouch, stride, off=0, drop=None):
    """回傳一個函式：圖上的一點 (a, b) 經過跨步、前傾、壓低之後到哪裡（None＝這一列被壓掉）。off＝這張圖對齊臉要往右幾點。
    前傾後仰是整個人從腳到下巴彎成一道弧。下巴以上（頭和帽子）不彎，臉和眼睛才不會被拉歪。lean 給多大都只會彎到 BEND 點左右。
    下半身跨步：臀部以下，前腳那一半越往下越往前、後腳那一半越往下越往後，裙襬跟著張開；頭髮不動"""
    gone = (drop or DROP)[:crouch]; arc = BEND * math.tanh(lean / BEND); base = dx + (lean - arc) * STEP
    def to(a, b):
        r = h - 1 - b                                                       # 從腳往上數第幾列
        if r in gone: return None
        k = max(0, (HIP - r) / HIP); leg = round(stride * k) if a + off >= SPLIT else -round(stride * .6 * k) if a + off >= LEGS else 0
        return a + round(base + arc * min(1, max(0, r) / NECK) ** 1.2) + leg, b + sum(g < r for g in gone)
    return to


def _joint(x, y, dx, lean, crouch):
    """肩膀在畫面上的位置，跟著身體彎；不取整數，白痕才會平滑"""
    arc = BEND * math.tanh(lean / BEND); return x + SHOULDER[0] + dx + (lean - arc) * STEP + arc * ((H - 1 - SHOULDER[1]) / NECK) ** 1.2, y + SHOULDER[1] + crouch


def _parts(name, i, t):
    q = _place(POSES[name][i % len(POSES[name])], t); return q if name not in ("bow", "spin", "snow") and not twin(name, i) else (*q[:2], set(), set(), *q[4:])      # 拉光弓時沒有法杖；法杖旋轉、暴風雪由 whirl()、cone() 另外畫


def grip(x, y, name, i, t):
    """握法杖（或弓）的手在畫面上的位置"""
    hand = _parts(name, i, t)[1]; return x + FACE - 24 + hand[0], y + hand[1]


def _place(pose, t=0):
    """一個姿勢 → （圖、手的位置、法杖手以下的點、手以上的點、寶石的位置、身體的位移函式）"""
    f, hand, ang, up, down, dx, lean, crouch, stride = pose
    if f is None or f == "cape": f = (WALK if f is None else CAPE)[t // 6 % 4]      # 走路每 6 格（0.2 秒）換一張
    to = _move(H, dx, lean, crouch, 0, 0, f.get("drop")); hand = to(*hand) or to(hand[0], hand[1] - 1)      # 手跟著身體動；剛好握在被抽掉的那一列就取上一列
    c, s = math.cos(math.radians(ang)), -math.sin(math.radians(ang)); at = lambda u, v: (hand[0] + c * u - s * v, hand[1] + s * u + c * v)       # 沿杖身 u、往前側 v
    low, top = set(), set()
    for k in range(int((up + down) * 2) + 1):
        u = -down + k / 2; (low if u < 0 else top).add(at(u, 0))
    top |= {at(up + du, v) for du, v in HEAD}; rnd = lambda q: {(round(a), round(b)) for a, b in q}
    return f, hand, rnd(low), rnd(top), at(up + GEM[0], GEM[1]), _move(f["h"], dx, lean, crouch, stride, FACE - f["face"], f.get("drop"))


def paint(px, x, y, name="rest", i=0, t=0):
    """把主角畫在左上角 (x, y)（y 是 38 點高的最上面）。回傳杖頭的位置"""
    px = _step(px, name, i, x, y)
    f, hand, low, top, head, to = _parts(name, i, t); ox, oy = x + FACE - f["face"], y + H - f["h"]; sx, sy = x + FACE - 24, y        # 法杖的座標不跟著各格的對齊量動
    def dots(pts):
        for a, b in pts:
            for u in (-1, 0, 1):
                for v in (-1, 0, 1):
                    if sy + b + v < y + H: px(sx + a + u, sy + b + v, 0)
        for a, b in pts:
            if sy + b < y + H: px(sx + a, sy + b, 1)
    pair = twin(name, i)                         # 兩手握：後手、前手與法杖由 twin_arms() 畫（大劍等劍畫好之後才畫）
    if pair and name != "blade" and _back_of(pair): _ink(px, y, _staff(x, y, pair))
    if pair and name != "blade" and _tucked(pair): _ink(px, y, _staff(x, y, pair, "tail"))
    dots(low)                                    # 手以下那一截在身體後面
    for q in f["solid"]:
        q = to(*q)
        if q and oy + q[1] < y + H: px(ox + q[0], oy + q[1], 0); px(ox + q[0] + 1, oy + q[1], 0)      # 逐列位移後暗邊可能有縫，多塗 1 點；只塗到地面線以上
    lit, span = [], {}
    for a, b in f["lit"]:
        q = to(a, b)
        if not q: continue
        lit.append(q)
        if a + FACE - f["face"] >= LEGS and f["h"] - 1 - b < HIP: lo, hi = span.get(q[1], (q[0], q[0])); span[q[1]] = (min(lo, q[0]), max(hi, q[0]))
    for b, (lo, hi) in span.items():             # 跨步後張開的裙襬：兩腿之間塗暗，背景才不會透進來
        for a in range(lo, hi + 1): px(ox + a, oy + b, 0)
    for a, b in lit: px(ox + a, oy + b, 1)
    dots(top)                                    # 手以上那一截在身體前面
    if f.get("brim"):                            # 法杖完整畫在帽子前面；只有杖身旁邊 1 點的暗邊不切斷帽簷，帽簷的尾端才會一路收尖。月牙旁邊的暗邊照舊
        ang = math.radians(POSES[name][i % len(POSES[name])][2]); mx, my = head[0] - math.sin(ang) * GEM[1], head[1] - math.cos(ang) * GEM[1]      # 月牙外圓的圓心
        for a, b in f["lit"]:
            q = to(a, b)
            if q and 4 <= b <= 8 and a + FACE - f["face"] >= 16 and math.hypot(q[0] + ox - sx - mx, q[1] + oy - sy - my) > MOON_R + 1.5: px(ox + q[0], oy + q[1], 1)
    for a in (0, 1) if not pair else ():
        for b in (0, 1): px(sx + hand[0] + a - 1, sy + hand[1] + b, 1)        # 握住法杖的手
    if pair:
        key = (name, i % len(POSES[name])); at = to(FOOT_AT, f["h"] - 1); step = STOMP.get(key) or key in FLOW and (at[0] - FOOT_AT,) + (0, at[0] - FOOT_AT, 0)
        hair = {(ox + q[0], oy + q[1]) for q in lit if q[1] >= 17 and q[0] + ox - x < 17}
        near = {(a + u, b + v) for a, b in hair for u in (-1, 0, 1) for v in (-1, 0, 1)}; cloth = lambda a, b, v=1: None if (a, b) in near else px(a, b, v)      # 頭髮在披風前面，整條留著，披風碰到頭髮就退開 1 點
        if step: _leg(px, x, y, pair, step, FLOW.get(key), cloth, near)
    if pair and name != "blade":
        twin_arms(px, x, y, pair, not _back_of(pair))
        if _back_of(pair): _ink(px, y, {(a, b) for a, b in _staff(x, y, pair) if b < y + 10})      # 月牙從帽子上面繞過去，只有杖身被臉和頭髮擋住
    return sx + head[0], sy + head[1]


# ---- 大招的主角動作：每一招都不一樣。用到的地方在 idle.py 各招的 pose()
def _p(img, hand, ang, dx=0, lean=0, crouch=0, stride=0, up=UP): return (img, hand, ang, up, DOWN, dx, lean, crouch, stride)


def _to(a, b, u): return a + (b - a) * u


def _smile(f):
    """笑眼：把兩隻眼睛的暗點填亮，改成兩個往上彎的弧"""
    k = f["face"] - HOLD["face"]; eye = {(e + a, b) for e in (22, 26) for a, b in ((0, 14), (-1, 15), (0, 15), (-1, 16), (0, 16))}; arc = {(e + a, b) for e in (22, 26) for a, b in ((-2, 16), (-1, 15), (0, 16))}
    return {**f, "lit": (f["lit"] | {(x + k, y) for x, y in eye}) - {(x + k, y) for x, y in arc}}


# 隕石：指著天（2 個輪流）→ 往後舉（5 個）→ 往下劈 → 壓低身體頂住爆風（2 個輪流）→ 站起來
POSES["call"] = [_p(HOLD, HELD, 58, 0, 1), _p(HOLD, HELD, 62)] + [_p(HOLD, HELD, _to(62, 118, smooth(u / 5)), 0, round(_to(0, -4, u / 5))) for u in range(1, 6)] + [V_HIT, _p(HOLD, HELD, 96, -1, -3, 3), _p(HOLD, HELD, 98, -2, -4, 3), _p(HOLD, HELD, 90, 0, -1, 1)]
# 雷雲落雷：越舉越高（8 個）→ 往下放、杖尾敲地 → 收回
POSES["slam"] = [_p(HOLD, (30, _to(26, 17, smooth(u / 7))), 90, 0, round(_to(0, -2, u / 7))) for u in range(8)] + [_p(HOLD, (30, 24), 90, 0, 0, 2), _p(HOLD, (30, 27), 90, 1, 2, 4), _p(HOLD, HELD, 88, 0, 0, 1)]
# 黑洞：身體不動，手帶著法杖攪一圈（STIR 個）；最後舉起來往下一收
STIR = 24
POSES["stir"] = [_p(REACH, (round(25 + 1.6 * math.cos(w)), round(23 - 1.6 * math.sin(w))), 30 + 19 * math.sin(w), 4, 2, up=round(13 + 4 * math.cos(w))) for k in range(STIR) for w in (2 * math.pi * k / STIR,)]
POSES["shut"] = [_p(HOLD, HELD, a, 0, l) for a, l in ((60, 0), (84, -2), (104, -3), (112, -4))] + [V_HIT]
# 壓路機：跳舞。每一步：（姿勢, 0 或以哪裡為中心左右翻面, 往上跳幾點）
_A, _B, _C, _D = _smile(WALK[0]), _smile(WALK[2]), _smile(REACH), _smile(HOLD)
_SWAY = [(_p(_A, (27, 26), 84, -2, -4, 0, 1), 0, 0), (_p(_A, (27, 26), 88, 0, -1), 0, 2), (_p(_B, (27, 26), 72, 3, 4, 0, 1), 0, 0), (_p(_B, (27, 26), 80, 1, 1), 0, 2)]
_TURN = [(_p(_C, HAND, 35, 3, 3, 1), 0, 0), (_p(_D, HELD, 88), 0, 5), (_p(_C, HAND, 35, 3, 3, 1), 38, 0), (_p(_D, HELD, 88), 38, 5)]      # 往左伸杖時月牙超出畫面沒關係
DANCE = _SWAY + _TURN; POSES["dance"] = [q[0] for q in DANCE]      # 8 種舞步：0–3 左右搖、4–7 拿杖轉身
# 順序。最後一步接著轉身，不跳回左右搖
STEPS = [0, 1, 2, 3] * 4 + [4, 5, 6, 7] * 4 + [4]


def _step(put, name, i, x, y):
    """跳舞的舞步：整個人（連同法杖）左右翻面、往上移；其他姿勢照原樣"""
    if name != "dance": return put
    _, axis, up = DANCE[i % len(DANCE)]; return lambda a, b, v=1: put(2 * x + axis - a if axis else a, b - up, v) if b - up < y + H else None      # 不擦掉地面線


# 暴風雪：整條手臂帶著法杖在頭上繞大圈，圓錐的尖端在肩膀；手繞到左邊時畫在身體後面，不擋臉
_UP = {**HOLD, "lit": {(a, b) for a, b in HOLD["lit"] if not (24 <= b <= 26 and a >= 29 or b == 24 and a >= 26)}, "solid": {(a, b) for a, b in HOLD["solid"] if not (21 <= b <= 28 and a >= 30)}}
POSES["snow"] = [_p(_UP, HELD, 90, 0, l) for l in range(-3, 4)]
CONE, CONE_X, CONE_Y, CONE_H = 26, 17, 4, 27     # 幾格一圈、杖頭畫的橢圓半寬與半高、杖頭比肩膀高幾點


def cone_lean(c): return round(3 * math.cos(-2 * math.pi * c / CONE + .5))      # 身體跟著往同一邊帶，慢一點點


def _ring(x, y, c):
    """第 c 格：（肩膀, 手, 杖頭, 轉到哪裡）。手在肩膀到杖頭的連線上；法杖比手臂慢一點點，有甩的感覺"""
    a = -2 * math.pi * c / CONE; S = _joint(x, y, 0, cone_lean(c), 0); at = lambda b, n: (S[0] + (5 + CONE_X * math.cos(b)) * n, S[1] - (CONE_H + CONE_Y * math.sin(b)) * n); return S, at(a + .35, .44), at(a, 1), a


def cone_behind(x, y, c): return _ring(x, y, c)[1][0] < x + 28


def cone(put, x, y, c):
    """第 c 格的手臂、法杖與一小段軌跡；CONE 格一循環"""
    dot = lambda a, b, v=1: put(round(a), round(b), v) if 0 <= round(b) < y + H else None
    (sx, sy), (hx, hy), (tx, ty), a = _ring(x, y, c); L = math.hypot(tx - hx, ty - hy); ux, uy = (tx - hx) / L, (ty - hy) / L; f = math.cos(a); f = math.copysign(max(.35, abs(f)), f)
    for q in range(4, 26): *_, (X, Y), _ = _ring(x, y, c - q * .28); dot(X, Y) if q < 14 or q % 2 else None
    pts = {(round(hx + ux * u / 2), round(hy + uy * u / 2)) for u in range(-12, round(L * 2) - 13)} | {(round(tx + ux * (du - 7) - uy * v * f), round(ty + uy * (du - 7) + ux * v * f)) for du, v in HEAD}
    arm = {(round(sx + d + (hx - sx - d * .5) * q / 20), round(sy + (hy - sy) * q / 20)) for d in (0, 1) for q in range(21)}
    for S in (pts, arm):
        for X, Y in S:
            for i in (-1, 0, 1):
                for j in (-1, 0, 1): dot(X + i, Y + j, 0) if (X + i, Y + j) not in S else None
        for X, Y in S: dot(X, Y)


# 法杖旋轉
HUB, SIDE, HALF = (36, 19), .46, 13              # 轉軸的位置（相對主角左上角）、左右壓扁成幾成（1＝正面、0＝全側面）、握在法杖中間：杖身往兩邊各幾點


def whirl(put, x, y, ang, sweep):
    """旋轉中的法杖，畫在主角前面；手維持原圖，不和轉軸硬連。ang＝杖頭朝哪裡（度，90＝朝上）、sweep＝和上一格差幾度（轉得夠快才有軌跡）"""
    X, Y = x + HUB[0], y + HUB[1]; tip = HALF + MOON_AT + MOON_R
    def at(a, u, v=0.0): s, k = -math.sin(math.radians(a)), math.cos(math.radians(a)); return X + (k * u - s * v) * SIDE, Y + s * u + k * v
    def dot(a, b, v=1): put(round(a), round(b), v) if round(b) < y + H else None
    fast = min(1, max(0, (sweep - 18) / 25))
    for side, r, n in ((0, tip, 75), (180, HALF, 45)) if fast > 0 else ():      # 軌跡：只有杖頭、杖尾後面各拖一小段弧線，越到後面越斷
        for q in range(8, int(n * fast), 2):
            if q < n * .55 or (q // 2) % 3 == 0: dot(*at(ang + side + q, r))
    pts = {(round(a), round(b)) for u in range(-HALF * 2, HALF * 2 + 1) for a, b in (at(ang, u / 2),)} | {(round(a), round(b)) for du, v in HEAD for a, b in (at(ang, HALF + du, v),)}
    for a, b in pts:
        for i in (-1, 0, 1):
            for j in (-1, 0, 1): dot(a + i, b + j, 0) if (a + i, b + j) not in pts else None
    for a, b in pts: dot(a, b)


def clear(px, x, y, name, i, t, k):
    """背景讓開：主角和法杖周圍 k 點以內塗暗，不超過腳底那一列（地面線不動）。在畫完背景之後、畫怪物與主角之前呼叫。
    身體用的是已經含 1 點暗邊的 solid，所以再往外 k-1 點；法杖是線，往外 k 點"""
    px = _step(px, name, i, x, y)
    f, hand, low, top, head, to = _parts(name, i, t); ox, oy = x + FACE - f["face"], y + H - f["h"]; sx, sy = x + FACE - 24, y
    pts = [(sx + a, sy + b, k) for a, b in low | top] + ([(a, b, k) for a, b in _staff(x, y, twin(name, i))] if twin(name, i) and name != "blade" else [])
    for q in f["solid"]:
        q = to(*q)
        if q: pts.append((ox + q[0], oy + q[1], k - 1))
    for a, b, r in pts:
        for u in range(-r, r + 1):
            for v in range(-r, r + 1):
                if b + v < y + H: px(a + u, b + v, 0)


def tip(x, y, name="rest", i=0, t=0):
    """杖頭的位置（畫面座標），特效從這裡出來"""
    head = _parts(name, i, t)[4]; return x + head[0], y + head[1]


def reach(pose):
    """這個姿勢的杖頭最外側在哪裡（相對主角左上角）"""
    hand = _place(pose)[1]; a = math.radians(pose[2]); r = pose[3] + MOON_AT + MOON_R
    return hand[0] + math.cos(a) * r, hand[1] - math.sin(a) * r


def trail(px, x, y, name, tick, front=False):
    """揮擊的白痕。tick＝揮擊開始後第幾格；從打中的那一格起留 TRAIL 格：
    前三格最亮，後三格是變淡的殘影。劈（v）：寶石從頭頂掃下來的弧；
    側揮（h）：杖頭從身後斜上方繞過身側掃到前下方，是一道往下鼓出去的弧。
    兩種都是越靠近現在的位置越厚，殘影整條變細、變成虛線"""
    k = tick - SWING_HIT
    if name not in ("v", "h") or not 0 <= k < TRAIL or not front: return      # 兩種白痕都畫在主角與法杖前面（front=True 的那一次才畫）
    thick = (7, 7, 7, 4, 4, 2)[k]; gap = (1, 1, 1, 2, 2, 4)[k]
    if name == "v":                              # 直劈：四分之一圈，從舉到最高時的杖頭（頭頂上方）開始，落在劈到底時的寶石上
        (x0, y0), (x1, y1) = (_swing_at(x, y, *_V[q])[3](_tip(_V[q]) + MOON_AT + u, v) for q, u, v in ((6, MOON_R, 0), (7, 1.5, GEM[1]))); on, edge = set(), set()
        for n in range(301):
            u = n / 300; t = u * math.pi / 2; c, d = math.sin(t), math.cos(t); X, Y = x0 + (x1 - x0) * c, y1 - (y1 - y0) * d; edge.add((round(X + c), round(Y - d)))
            for q in range(int(thick * u ** 1.2 * min(1, .3 + (300 - n) / 30) * 2) + 1):
                if (n // 2 + q) % gap == 0: on.add((round(X - c * q / 2), round(Y + d * q / 2)))
        for a, b in edge - on if gap < 3 else (): px(a, b, 0) if b < y + H else None      # 外側 1 點黑邊，不和後面的怪黏在一起
        for a, b in on: px(a, b, 1) if b < y + H else None
    else:
        (x0, y0), (x1, y1) = (_swing_at(0, 0, *_H[q])[3](_tip(_H[q]) + MOON_AT + 3) for q in (6, 7))     # 從甩到身後的位置一口氣掃到打到底的位置
        for n in range(161):
            u = n / 160; px_, py_ = x + x0 + (x1 - x0) * u, y + y0 + (y1 - y0) * u + 5 * math.sin(math.pi * u)      # 中間往下鼓：側面看橫掃的弧
            for q in range(int(thick * u ** 1.4 * 2) + 1):
                if (n + q) % gap == 0: px(px_, py_ - q / 2, 1)
        for r in range(1, (5, 5, 6, 3, 3, 0)[k]):                            # 掃到底的地方幾道短的火花
            px(x + x1 + r, y + y1 - r, 1); px(x + x1 + r + 1, y + y1 + r // 2, 1); px(x + x1 - r // 2, y + y1 + r, 1)


# ---- 小招的主角動作
# 放小招時身體與法杖跟著晃：放出去那一格往前送，接著被後座力往後頂、杖頭揚起，再慢慢回來
POSES["kick"] = [_p(REACH, HAND, a, x, l, c) for a, x, l, c in ((14, 5, 4, 1), (30, 4, 2, 0), (42, 3, -1, 0), (44, 3, -2, 0), (40, 3, -1, 0), (34, 4, 1, 0), (29, 4, 2, 0), (25, 4, 3, 0), (22, 4, 3, 1))]
# 冰錐：後仰舉杖聚冰（4 格）→ 往前一甩送出去 → 收回來
POSES["ice"] = [_p(HOLD, HELD, a, x, l, c) for a, x, l, c in ((76, 0, -1, 0), (86, 0, -2, 0), (92, 0, -3, 0), (94, 0, -4, 0), (58, 1, 1, 0), (40, 2, 4, 1), (42, 2, 4, 1), (50, 1, 2, 0), (60, 1, 1, 0), (68, 1, 0, 0), (73, 0, -1, 0), (75, 0, -1, 0))]
POSES["bow"].append(_p(HOLD, HELD, 90, -1, -5))      # 光弓：放箭那兩格被弓往後頂
# 大劍劈砍：每一格的姿勢都由劍的角度產生（greatsword.STEPS），法杖不畫
POSES["blade"] = [_p(REACH, (25, 25 if q[4] > 2 else 23), q[1], *q[2:]) if q[1] < 65 else _p(HOLD, HELD, q[1], *q[2:]) for q in greatsword.STEPS]


# ---- 兩手揮擊：月牙波、平常的劈與側揮、大劍。
# 兩臂各從一邊肩膀伸出，握在杖的中段，杖尾伸到胸前）。兩刀各占四分之一圈、都停在正前方
ARMLESS = {**_UP, "lit": {(a, b) for a, b in _UP["lit"] if not (19 <= a + FACE - _UP["face"] <= 23 and 19 <= b <= 24)}}      # 再拿掉胸前舊的袖子殘留，新的手臂才不會和它混在一起；斗篷兩側的線留著
NEAR, FAR = (17, 23), (23.5, 22)
MID = ((NEAR[0] + FAR[0]) / 2, (NEAR[1] + FAR[1]) / 2)      # 兩肩中間：手繞著這裡走大弧
GAP, POLE = 3.5, UP + DOWN                      # 兩隻手隔幾點；法杖全長，和平常拿的一樣、每一格都相同
# 每一格：（手臂的角度, 法杖的角度, 手離兩肩中間多遠, 往前幾點, 前傾, 壓低）；角度 0＝往前、90＝朝上。揮的時候手臂先到、法杖慢一點，手伸得最遠；其餘時候手收近身體
_HEW = [(50, 82, 10.5, 0, -4, 0), (26, 47, 9.5, 1, 0, 0), (-6, 2, 9.5, 2, 5, 1), (-12, -6, 9, 2, 5, 1)]
_SINK = [(-24, -22, 8.5, 2, 5, 2), (-38, -42, 8, 2, 5, 2), (-50, -60, 8, 2, 5, 3), (-60, -73, 7.5, 2, 5, 3), (-67, -82, 7.5, 2, 4, 3), (-70, -87, 7.5, 2, 4, 3), (-71, -88, 7.5, 2, 4, 3), (-71, -88, 7.5, 2, 4, 3)]
_BACK = [(-16, 2, 8.7, 2, 5, 1), (-24, 12, 8.3, 2, 4, 1), (-34, 26, 8, 1, 3, 0), (-44, 42, 7, 1, 1, 0), (-52, 56, 7, 0, 0, 0)] + [(-56, 63, 7, 0, 0, 0)] * 3
_SCOOP = [(-71, -92, 7.5, 2, 5, 3), (-30, -52, 8.5, 2, 5, 2), (4, -2, 9.5, 2, 3, 0), (10, 8, 9.3, 2, 2, 0), (22, 24, 9, 2, 1, 0), (38, 44, 9, 1, 0, 0), (45, 60, 9.5, 1, -2, 0), (49, 73, 10, 1, -3, 0), (50, 80, 10.5, 0, -4, 0), (50, 82, 10.5, 0, -4, 0), (50, 82, 10.5, 0, -4, 0), (50, 82, 10.5, 0, -4, 0)]
SLASH = _HEW + _SINK + _SCOOP + _HEW + _BACK      # 0–11 下劈（接著要撈：順勢沉到螢幕下面）、12–23 上撈（從螢幕外揮上來，再順勢舉高）、24–35 下劈（收回走路的姿勢）
POSES["slash"] = [_p(ARMLESS, SHOULDER, 0, *q[3:]) for q in SLASH]


# 平常的劈與側揮、大劍也改成兩手握。
# 第 7 個數字是身體轉幾度（往後仰為負），第 8 個是跨步（後腳往後蹬、前腳往前踏）：蓄勢時像拉弓一樣往後仰、劈到底往前壓；打中之後身體再慢慢鬆開（第 11、12 個姿勢），停住的那幾格才不會僵
_V = {2: (-24, 72, 7.5, 0, 0, 0, -3), 3: (-4, 82, 8, 0, 0, 0, -6), 4: (16, 90, 8.5, 0, 0, 0, -9), 5: (29, 96, 9, 0, 0, 0, -11), 6: (34, 99, 9.5, 0, 0, 0, -12),
      7: (20, -21, 10.8, 4, 0, 2, 24, 6), 11: (16, -20, 11.4, 4, 0, 2, 21, 6), 12: (13, -19, 12, 4, 0, 2, 18, 5), 8: (-12, -10, 9, 3, 0, 1, 10, 3)}
_H = {2: (-58, 84, 7, 0, 0, 0, -3), 3: (-84, 106, 7, 0, 0, 0, -6), 4: (-116, 134, 7, 0, 0, 1, -8), 5: (-138, 158, 7.5, 1, 0, 1, -10), 6: (-144, 166, 7.5, 1, 0, 1, -11),
      7: (11, -14, 8.4, 3, 0, 2, 21, 6), 11: (7, -13, 9.2, 3, 0, 2, 18, 6), 12: (4, -12, 9.6, 3, 0, 2, 15, 5), 8: (-22, 0, 8.5, 2, 0, 1, 8, 3)}
for _n in "vh": POSES[_n] = POSES[_n] + [None] * 4      # 第 11–14 個姿勢（13、14 的身體和 12 相同，只有直劈的後腳不同）


for _q in (_V, _H): _q[13] = _q[14] = _q[12]


def _hilt(sc, ang, dx, lean, crouch):
    """大劍那一格兩手在哪裡：舉起來時在胸前右側（再高的話護手會擋到臉），劈下去時往前伸"""
    u = min(1, max(0, 1 - ang / 95)); return (round(_to(-4, 3, u)), ang, round(_to(9.5, 11.5, u) if sc > .9 else 8.5, 1), min(dx, 3), lean, crouch)


TWIN = {**{("slash", k): q for k, q in enumerate(SLASH)}, **{("v", k): q for k, q in _V.items()}, **{("h", k): q for k, q in _H.items()}, **{("blade", k): _hilt(*q) for k, q in enumerate(greatsword.STEPS)}}
# 腳的動作：（前腳往前幾點, 前腳離地幾點, 後腳往前幾點, 後腳翹成 KICK 的哪一個）
# 後腳翹起的三個樣子，每一步移動約 3 點，才不會像跳過去：
# 1＝腳跟離地、腳尖還點著地，2＝腳尖離地往後抬，3＝翹到最高，小腿斜著往上收進披風裡。小小一隻，藏在披風下面
KICK = {1: {(11, 32), (11, 33), (10, 33), (10, 34), (11, 34), (11, 35), (12, 35), (12, 36), (13, 36), (13, 37), (14, 37)},
        2: {(11, 31), (10, 31), (10, 32), (9, 32), (9, 33), (8, 33), (8, 34), (9, 34), (9, 35), (10, 35)},
        3: {(7, 30), (6, 30), (6, 31), (5, 31), (5, 32), (4, 32), (4, 33), (5, 33), (5, 34), (6, 34)}}
# 直劈：前腳原地抬起、敲下去的同時踏回地上，後腳往後翹
STOMP = {("v", 4): (0, 1, 0, 0), ("v", 5): (0, 2, 0, 0), ("v", 6): (0, 3, 0, 0), ("v", 7): (0, 0, 0, 1), ("v", 11): (0, 0, 0, 2), ("v", 12): (0, 0, 0, 3), ("v", 13): (0, 0, 0, 3), ("v", 14): (0, 0, 0, 2), ("v", 8): (0, 0, 0, 1),
         # 側揮是滑步：掃出去時貼著地面往前滑，分三格滑到底，收回時再滑回來
         ("h", 4): (0, 0, 0, 0), ("h", 5): (0, 0, 0, 0), ("h", 6): (-1, 0, 0, 0), ("h", 7): (3, 0, 3, 0), ("h", 11): (6, 0, 3, 0), **{("h", k): (7, 0, 3, 0) for k in (12, 13, 14)}, ("h", 8): (4, 0, 3, 0),      # 滑的範圍縮小一半
         # 大劍：舉劍時前腳抬起，劈下去往前踏一大步；按住再舉起來時收回來再踏
         **{("blade", k): q for k, q in {3: (0, 1, 0, 0), 4: (0, 2, 0, 0), 5: (0, 3, 0, 0), 6: (7, 2, 1, 0), 7: (13, 1, 2, 0), **{k: (16, 0, 3, 0) for k in range(8, 13)}, 13: (10, 0, 2, 0), 14: (5, 0, 1, 0), 15: (1, 0, 0, 0),
                                         16: (10, 0, 2, 0), 17: (5, 1, 1, 0), 18: (1, 2, 0, 0), 19: (0, 3, 0, 0)}.items()}}
# 原圖的兩隻腳只有腳跟與一點點腳掌（各約 9 點）；往上的線和左邊的鋸齒都是披風的邊緣，不是腿
_col = lambda a: a + FACE - ARMLESS["face"]
FOOT = {(_col(a), b) for a, b in ARMLESS["lit"] if 20 <= _col(a) <= 24 and b >= 34}
HEEL = {(_col(a), b) for a, b in ARMLESS["lit"] if 14 <= _col(a) <= 17 and b >= 34}
FOOT_AT = 22 - FACE + ARMLESS["face"]
ONELEG = {**ARMLESS, "lit": {(a, b) for a, b in ARMLESS["lit"] if (_col(a), b) not in FOOT | HEEL}}      # 只剩披風的身體；兩隻腳由 _leg() 畫，披風怎麼甩都不會把腳一起拉走


# 敲下去之後披風與頭髮怎麼飄：（披風甩開幾成, 下襬再往上翻幾點, 頭髮再往上揚幾度, 布條的波浪傳到哪裡）。布和頭髮都比身體慢一拍，下一格才揚到最高，之後慢慢落回來
FLOW = {("v", 7): (.7, 0, 5, 0), ("v", 11): (1, 1, 12, 1.7), ("v", 12): (.95, 0, 11, 3.4), ("v", 8): (.45, -.5, 6, 5), ("h", 7): (.65, 0, 7, 0), ("h", 11): (1, 1, 17, 1.7), ("h", 12): (.9, 0, 14, 3.4), ("h", 8): (.4, -.5, 6, 5),
        **{("blade", k): (*q, k * 1.5) for k, q in {6: (.3, 0, 3), 7: (.6, 0, 10), 8: (.85, .5, 16), 9: (1, 1, 20), 10: (1, .8, 19), 11: (.95, .3, 18), 12: (.85, 0, 16), 13: (.6, -.3, 12), 14: (.35, -.3, 5), 15: (.15, 0, 1), 16: (.7, 0, 13), 17: (.4, -.3, 6), 18: (.15, 0, 1)}.items()}}
# 月牙波只有披風飄，腳和頭髮維持原樣。波浪下劈 10 格、上撈 10 格剛好走 4 圈，按住時接得起來
FLOW.update({(n, k): FLOW[n, 12] for n in "vh" for k in (13, 14)})
_SWIRL = [(.15, 0), (.25, 0), (.5, 0), (.85, .2), (.95, .35), (.9, .2), (.8, .05), (.7, 0), (.62, -.1), (.56, -.1), (.5, 0), (.5, 0)], [(.5, 0), (.55, 0), (.7, .15), (.9, .4), (.95, .45), (.85, .25), (.7, .1), (.55, 0), (.4, 0), (.25, 0), (.2, 0), (.15, 0)], [(.15, 0), (.25, 0), (.5, 0), (.85, .2), (.9, .3), (.75, .1), (.5, 0), (.25, 0)] + [(.1, 0)] * 4
FLOW.update({("slash", n * 12 + k): (u, lift, 0, (k + n % 2 * 10) * math.pi * .4) for n, K in enumerate(_SWIRL) for k, (u, lift) in enumerate(K)})
CAPE0 = ((18, 25), (13, 35), (7, 31), (2, 36))   # 後披風的輪廓（腰、下襬最低處、翻起來的地方、最後面的尖端）：垂著的時候，和原圖的鋸齒同一個樣子
CAPE2 = ((18, 25), (16, 31), (13, 35), (10, 33), (7, 31), (2, 36)), ((24.5, 26), (20, 31), (14.5, 33.5), (10.5, 29), (4.5, 26.2), (-3, 30))      # 後腳往後翹的時候，下襬從垂著到掀開：一條連貫的線，不被腳切斷
CAPE3 = ((24, 28), (13, 35.2), (6, 32.3), (-3, 34))      # 月牙波：頭髮沒有揚起來，披風飄得低一點、尾端往後甩，整條從頭髮下面通過
CAPE1 = ((25, 28), (12, 34.5), (7, 27.5), (-1, 32.5))      # 甩開的時候


def _loose(f, deg):
    """敲下去那幾格的身體：披風全部拿掉（改由 _leg() 照輪廓畫）；頭髮以後頸為軸往上揚 deg 度，越到髮尾揚得越多"""
    col = lambda a: a + FACE - f["face"]; cape = lambda a, b: b >= 30 or b >= 25 and col(a) >= 10; tail = lambda a, b: 17 <= b < 30 and col(a) < 15 and not cape(a, b); out = {}; px0, py0 = 15 - FACE + f["face"], 17
    for k in ("lit", "solid"):
        S = {q for q in f[k] if not cape(*q)}; keep = {q for q in S if not tail(*q)}
        for y in range(4, 32):
            for x in range(-26, px0 + 3):
                u, v = x - px0, y - py0; t = math.radians(-deg * min(1.35, math.hypot(u, v) / 13)); a, b = round(px0 + u * math.cos(t) - v * math.sin(t)), round(py0 + u * math.sin(t) + v * math.cos(t))
                if tail(a, b) and (a, b) in S: keep.add((x, y))
        out[k] = keep
    return {**f, **out}


def _curve(Q, n=14):
    """通過每一點的平滑曲線"""
    Q = [Q[0], *Q, Q[-1]]; R = []
    for p, q, u, v in zip(Q, Q[1:], Q[2:], Q[3:]):
        for k in range(n): t = k / n; R.append(tuple(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p, q, u, v)))
    return R + [Q[-1]]


def _leg(put, x, y, q, step, flow=None, cloth=None, near=()):
    """踏步的兩隻腳，和敲下去時的披風。後腳就是原圖那麼小小一塊，釘在原地；前腳照 STOMP 抬起、踏出去，只有一小截小腿、腳跟和一點點腳掌
    後披風是一條連貫的下襬，像布條一樣有波浪、粗細不同、凹處有陰影；前披風只留最前面的輪廓，從腰搭過前腳"""
    go, up, push, kick = step; tilt = min(3, go * .22); hem = set()
    if flow:
        u, lift, hair, wave = flow; K = [(a + (c - a) * u, b + (d - b) * u) for (a, b), (c, d) in zip(*CAPE2 if kick else (CAPE0, CAPE1 if hair else CAPE3))]; K[-2] = (K[-2][0], K[-2][1] - lift); K[-1] = (K[-1][0], K[-1][1] - lift * 1.6)
        for down in range(9):                     # 披風碰到頭髮就整條往下讓，每次半點，兩邊才都完整
            if down: K[-1] = (K[-1][0], K[-1][1] + .3); K[-2] = (K[-2][0], K[-2][1] + .5)
            if down and len(K) > 4: K[-3] = (K[-3][0], K[-3][1] + .3)
            hem = set(); C = [(x + a, y + b) for a, b in _curve(K)]
            L = [0.0]
            for (a, b), (c, d) in zip(C, C[1:]): L.append(L[-1] + math.hypot(c - a, d - b))
            shade = set(); inside = set(); last = None
            for (a, b), (c, d), l0, l1 in zip(C, C[1:], L, L[1:]):
                n = max(1, l1 - l0) * 3; nx, ny = -(d - b) / max(.01, l1 - l0), (c - a) / max(.01, l1 - l0)      # n＝往披風裡面的方向
                for k in range(int(n) + 1):
                    l = l0 + (l1 - l0) * k / n; g = min(1, l / 16); w = math.sin(l * .52 - wave); X, Y = a + (c - a) * k / n + nx * 1.1 * g * w, b + (d - b) * k / n + ny * 1.1 * g * w      # 布條的波浪：越往下襬越大，隨時間往後傳
                    thick = .3 + 1.7 * g * max(0, -w) ** 1.5; q = 0.0                      # 鼓出去的地方線比較厚，收進來的地方細
                    while q <= 4.5 * g + .5:
                        p = (round(X + nx * q), round(Y + ny * q)); inside.add(p)
                        if q <= thick: hem.add(p)
                        elif q <= thick + 3.4 * g and w < .6 and (p[0] + p[1]) % 2 == 0: shade.add(p)      # 下襬內側一條窄窄的網點，像布摺進去的陰影
                        q += .5
                    if last is not None and last < 0 <= w and g > .35 and not kick:                   # 收進來的地方起一道摺痕，往腰的方向斜上去，旁邊一小條網點是陰影
                        vx, vy = x + 27 - X, y + 24 - Y; m = math.hypot(vx, vy)
                        for h in range(14):
                            u = h / 2; p = (round(X + vx / m * u), round(Y + vy / m * u)); inside.add(p)
                            if h < 11: hem.add(p) if h % 4 != 3 or h < 5 else None
                            for z in (1, 2):
                                p2 = (p[0] - z, p[1]); (shade.add(p2) if (p2[0] + p2[1]) % 2 == 0 and h < 10 else None)
                    last = w
            if not hem & set(near): break
        for p in inside: cloth(*p, 0) if y + 23 < p[1] < y + H else None
        shade = {p for p in shade - hem if p[1] > y + 26 and not (kick and p[0] > x + 12)}; shade = {(a, b) for a, b in shade if sum((a + i, b + j) in shade for i in (-1, 1) for j in (-1, 1)) + any((a + i, b + j) in hem for i, j in ((0, 1), (1, 0), (-1, 0))) >= 2}      # 落單的點不要
        F = 22 + go; R = {(round(x + a), round(y + b - up)) for a, b in _curve([(F - 3, 27.5), (F - 1, 29.5), (F + 2.3, 32.5), (F - .5, 33.8)])}; R = {p for p in R if not kick or p[1] > y + 30}; _ink(put, y, R)
    if flow:
        for a, b in shade:
            if b < y + H: cloth(a, b, 1)
    if kick: _ink(put, y, {(x + a, y + b) for a, b in KICK[kick]})      # 往後翹的腳先畫，披風蓋在上面，才會完整
    _ink(cloth, y, hem)
    if not kick: _ink(put, y, {(x + a + push, y + b) for a, b in HEEL})      # 腳完整畫在斗篷前面、周圍留 1 點黑邊，切斷斗篷沒關係
    if kick:                        # 披風另外一邊（前腳右側）：不畫整條輪廓，只用實線點出幾個特徵，其他留白
        u, _, _, wave = flow; m = math.sin(wave); T = (31 + 6 * u, 34.5 - 4 * u + m * .6)      # 下襬前端的尖尾，甩得越開越遠、越高
        S = [([(26.5, 34.2), (28.5, 33 - m * .5), (31 + 1.5 * u, 33.6 + m * .5), T], lambda t: 1.5 * math.sin(math.pi * t) ** 2),      # 下襬：一道扁長的波浪，中段厚、兩頭收尖
             ([(27, 27), (29.5, 27.4), (32, 28.4)], lambda t: 0),                    # 腰際往前的一小段前緣，和下襬不相連
             ([(28.4, 29.6), (29.3, 30.4), (29.8, 31.4)], lambda t: 0)]              # 一道布摺
        far = set()
        for Q, thick in S:
            C = _curve(Q)
            for n, (a, b) in enumerate(C):
                for q in range(int(thick(n / len(C)) * 2) + 1): far.add((round(x + a), round(y + b - q / 2)))
        _ink(put, y, far)
    k = 1 if flow else 0; P = {(x + a + go, y + b - up) for a, b in FOOT} | {(round(x + 22.5 + go - tilt * k / 4), y + 33 - up - k) for k in range(1 if flow else 5)}; _ink(put, y, P)


for (_n, _k), _q in TWIN.items():
    _f = _loose(ONELEG, FLOW[_n, _k][2]) if (_n, _k) in FLOW else ONELEG if (_n, _k) in STOMP else ARMLESS
    POSES[_n][_k] = _p(_tilted(_f, _q[6]) if len(_q) > 6 else _f, SHOULDER, 0, *_q[3:6])


def twin(name, i): return TWIN.get((name, i % len(POSES[name])))


def _swing_at(x, y, arm, ang, reach, dx, lean, crouch, tilt=0, stride=0):
    """（兩邊肩膀、後手、法杖上一點的位置的函式）；at(u, v)＝沿杖身離後手 u 點、往前側 v 點"""
    J = _joint(x, y, dx, lean, crouch); put_ = lambda p: (J[0] + p[0] - SHOULDER[0] + _turn(H - 1 - p[1], tilt)[0] + _press(H - 1 - p[1], tilt)[0], J[1] + p[1] - SHOULDER[1] + _turn(H - 1 - p[1], tilt)[1] * (p[0] - AXIS) + _press(H - 1 - p[1], tilt)[1]); a, b = math.radians(arm), math.radians(ang); m = put_(MID)
    n = (m[0] + reach * math.cos(a), m[1] + 3 * max(0, math.cos(a)) ** 2 - reach * math.sin(a)); c, sn = math.cos(b), -math.sin(b)      # 往前伸時手比肩膀低 3 點，兩臂才分得開
    return put_(NEAR), put_(FAR), n, lambda u, v=0: (n[0] + c * u - sn * v, n[1] + sn * u + c * v)


def _butt(q):
    """姿勢 q 的杖尾在後手後面多長。舉高時手往前端滑（杖尾多露一點），月牙才不會頂到上面的時間；側揮甩到身後時也是；全長不變"""
    if len(q) > 6 and q[6] > 0: return 8 + 6 * min(1, q[6] / 16)      # 平常揮擊打中時整個人已經往前撲，手也往前端滑，月牙才會剛好落在第一隻怪身上
    return 8 + 5.7 * min(1, max(0, (q[1] - 25) / 50 if q[0] >= -30 else (q[1] - 125) / 35))


def _tip(q): return POLE - _butt(q)             # 杖身的頂端離後手多遠


def _tucked(q): return len(q) > 6 and q[6] > 0      # 平常揮擊敲下去的時候：手以後的杖尾在身後，先畫、再被身體蓋住


def _staff(x, y, q, part=None):
    """這一格法杖的點。part＝"tail" 只要後手以後的杖尾、"front" 只要後手以前的部分、None 整支"""
    at = _swing_at(x, y, *q)[3]; top = _tip(q); return {(round(a), round(b)) for a, b in [at(k / 2) for k in range(round(-_butt(q) * 2) if part != "front" else 0, round(top * 2) + 1 if part != "tail" else 0)] + ([at(top + du, v) for du, v in HEAD] if part != "tail" else [])}


def _back_of(q): return 78 < q[1] < 145 and q[0] < -30      # 側揮把法杖從頭後面甩過去：這幾格法杖畫在身體後面，不從臉上掃過；甩到底才回到腰側前面


def _ink(put, y, P, keep=None):
    for a, b in P:
        for u in (-1, 0, 1):
            for v in (-1, 0, 1):
                if (a + u, b + v) not in P and b + v < y + H and not (keep and b + v <= y + 18 and a + u <= keep): put(a + u, b + v, 0)      # 暗邊不蓋到臉
    for a, b in P:
        if b < y + H: put(a, b, 1)


def twin_arms(put, x, y, q, staff=True, gap=GAP):
    """兩隻手臂、兩隻手（和法杖）。"""
    A, B, n, at = _swing_at(x, y, *q); rnd = lambda Q: {(round(a), round(b)) for a, b in Q}; line = lambda p, q: [(p[0] + (q[0] - p[0]) * k / 36, p[1] + (q[1] - p[1]) * k / 36) for k in range(37)]
    fist = lambda q: {(round(q[0] - .5) + a, round(q[1] - .5) + b) for a in (0, 1) for b in (0, 1)}; f = at(gap); arm, back = rnd(line(A, n)), rnd(line(B, f)); nx, ny = n[1] - A[1], A[0] - n[0]
    if nx * (B[0] - A[0]) + ny * (B[1] - A[1]) < 0: nx, ny = -nx, -ny
    side = (0, 1 if ny > 0 else -1) if abs(ny) >= abs(nx) else (1 if nx > 0 else -1, 0)
    _ink(put, y, back - {(a + side[0], b + side[1]) for a, b in arm} | (_staff(x, y, q, "front" if _tucked(q) else None) if staff else set()) | fist(f) | arm | fist(n), B[0])


def _sweep(put, x, y, K, end, thick, gap, power):
    """杖頭照著 K 裡的姿勢走過的弧，越靠近現在越厚"""
    for n in range(201):
        u = n / 200 * end; i = min(int(u), len(K) - 2); q = [a + (b - a) * (u - i) for a, b in zip(K[i], K[i + 1])]; at = _swing_at(x, y, *q)[3]; w = thick * (n / 200) ** power * min(1, .2 + (200 - n) / 22)
        for r in range(int(w * 2) + 1):
            X, Y = at(_tip(q) + MOON_AT + 3 - r / 2)
            if (n + r) % gap == 0 and Y < y + H: put(round(X), round(Y), 1)


def slash_trail(put, x, y, side, k):
    """月牙波的白痕；k＝這次揮擊第幾格"""
    if 1 <= k < 5: _sweep(put, x, y, SLASH[side * 12:side * 12 + 3], 1 if k == 1 else 2, *{1: (4, 1), 2: (6, 1), 3: (6, 1), 4: (4, 2)}[k], (1.3, .75)[side])
