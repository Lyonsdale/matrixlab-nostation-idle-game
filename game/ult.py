"""大招的畫法：變暗的速度線、臉部特寫的橫幅、集氣、閃光，以及各種大招的效果（光束、隕石、暴風雪、雷雲落雷；劍雨連射的門與劍在 swords.py，收尾的聖光在這裡）。畫面座標 128x56，整個螢幕都用，時間與 WiFi 暫時不顯示。"""
import math, os, random
from title import RW, rune
from tempo import beat, tick

DARK, CUTIN, CHARGE, BEAM, FADE = 6, 66, 21, 45, 9         # 各段格數，每秒 30 格（見 tempo.py；函式裡的 t 除非另外寫明，都是「格」，換成拍之後才拿去算位置）
FLASH = 2                                                  # 閃光亮幾格
T1, T2, T3 = DARK, DARK + CUTIN, DARK + CUTIN + CHARGE      # 特寫、集氣、效果各從第幾格開始；效果那一段每種大招長度不同，結束的格用 t4()、total()
TOP, BOT, SWEEP = 0, 56, 30                                # 大招用整個螢幕；鏡頭掃過去花幾格
BLINK = (SWEEP + 11, 3, 3, 2)                              # 鏡頭定位後快速眨兩下眼：第幾格開始、每次閉幾格、中間睜幾格、眨幾次
# 特寫是一條橫幅：原圖不縮不改，只露出中間一條，上下留黑。大招畫面一進來螢幕會整個變暗，
# 招式名稱改成橫排，放在橫幅下面的黑邊上
BAND_TOP, BAND_H, NAME_Y, CAM_DY = 9, 24, 40, 6            # 橫幅第一列、高度、名稱那一排的第一列、鏡頭往下幾點（讓眼睛落在橫幅中間）
FULL = 12                                                  # 特寫一開始整個畫面都是圖的格數；之後上下往中間收，鏡頭到位（SWEEP）時剛好收成橫幅
NAME_AT, OUT = SWEEP + 3, 6                                # 名稱從第幾格開始出現、最後衝出去用幾格
RUNES, EFFECT = {}, {}                                     # 各種大招的名稱（盧恩符文的點陣，每個 8x11）、效果的格數：由 idle.py 的招式表登記


def register(kind, runes, frames):
    """登記一種大招：代號、名稱（一串符文）、效果的格數"""
    RUNES[kind] = [rune(c) for c in runes]; EFFECT[kind] = frames


def _pic(name):                                  # 特寫的點陣（256x112）。沒有這個檔時用全黑的圖：橫幅照常，只是裡面是空的
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
    return [[int(c == "#") for c in r] for r in open(f).read().split()] if os.path.exists(f) else [[0] * 256 for _ in range(112)]


ART, SHUT = _pic("art3.txt"), _pic("art3_shut.txt")       # 睜眼
assert all(len(g) == 112 and all(len(r) == 256 for r in g) for g in (ART, SHUT))


def camera(t):
    """特寫的鏡頭位置（圖上的欄、列）：從人物的左肩（畫面右下）沿 60 度往左上掃到眼睛，停住時人物偏左"""
    u = min(1, t / SWEEP); u = u * u * (3 - 2 * u)
    return round(69 - 29 * u), round(56 - 50 * u)          # 往左 29、往上 50 = 60 度；起點右緣到第 197 欄，拍不到右下的屁股（第 210 欄起）


def band(put, t, kind="beam"):
    """開頭先是整個畫面的圖（FULL 格），然後上下往中間收成橫幅，
    定格後眨眼兩下，符文名稱在下面一個一個出現，最後整條往左衝出去"""
    k = t - (CUTIN - OUT); off = -math.floor(140 * (k / OUT) ** 2) if k > 0 else 0
    f = min(1, max(0, (t - FULL + 1) / (SWEEP - FULL)))    # 0＝全圖、1＝收成橫幅
    y0 = round(BAND_TOP * f); h = BOT - round((BOT - BAND_TOP - BAND_H) * f) - y0
    cx, cy = camera(t); cy = min(cy + CAM_DY, 112 - BOT)   # 全圖時最下面一列不能超出原圖，所以鏡頭在最開頭幾格先停在最低的位置
    b0, shut, gap, times = BLINK; kk = t - b0
    art = SHUT if 0 <= kk < times * (shut + gap) and kk % (shut + gap) < shut else ART
    for y in range(y0, y0 + h):
        for x in range(128):
            fx = x - off
            if fx < 128: put(x, y, art[y + cy][fx + cx])
    if f > 0:                                              # 橫幅上下各一條亮線（全圖時沒有）；最後跟著橫幅一起往左衝出去
        for x in range(max(0, 128 + off)): put(x, y0 - 1, 1); put(x, y0 + h, 1)
    runes = RUNES[kind]; wide = len(runes) * (RW + 2) - 2; x0 = 128 - wide - 3 + off
    long = wide > 122                                      # 名稱太長、一排放不下（超過 12 個符文）：整串從畫面右邊快速往左捲過去，
    if long: x0 = 128 - round((wide + 3) * min(1, max(0, (t - NAME_AT) / (CUTIN - OUT - NAME_AT)))) + off      # 捲到橫幅要衝出去之前，最後一個符文剛好靠右
    for i, g in enumerate(runes):                          # 符文靠右橫排，每 1.5 格出現一個（太長的那種是整串一起捲）
        if t >= NAME_AT and (long or tick(t - NAME_AT) >= i):
            for j, r in enumerate(g):
                for a, v in enumerate(r):
                    if v and 0 <= x0 + i * (RW + 2) + a < 128: put(x0 + i * (RW + 2) + a, NAME_Y + j, 1)


# 閃光：從閃光點放射 24 道長短不一的光線，中心一圈網點。
# 全部用整數算，方向是 16 分之幾的向量，C 程式照做就會逐點相同
RAYS = [(16, 0, 70), (15, 4, 30), (14, 8, 52), (11, 11, 26), (8, 14, 44), (4, 15, 22), (0, 16, 60), (-4, 15, 24), (-8, 14, 48), (-11, 11, 28), (-14, 8, 56), (-15, 4, 32),
        (-16, 0, 66), (-15, -4, 26), (-14, -8, 50), (-11, -11, 30), (-8, -14, 40), (-4, -15, 20), (0, -16, 58), (4, -15, 24), (8, -14, 46), (11, -11, 28), (14, -8, 54), (15, -4, 30)]


def burst(put, cx, cy):
    """（說明略）"""
    cx, cy = int(cx), int(cy)
    for y in range(max(TOP, cy - 26), min(BOT, cy + 27)):               # 中心的網點：內圈棋盤格，外圈四點亮一點
        for x in range(max(0, cx - 26), min(128, cx + 27)):
            d = (x - cx) * (x - cx) + (y - cy) * (y - cy)
            if d <= 100 and (x + y) % 2 == 0 or d <= 676 and x % 2 == 0 and y % 2 == 0: put(x, y, 1)
    for dx, dy, n in RAYS:                                              # 放射的光線，靠近中心的一段兩點粗
        for i in range(6, n):
            x, y = cx + int(dx * i / 16), cy + int(dy * i / 16)
            if 0 <= x < 128 and TOP <= y < BOT:
                put(x, y, 1)
                if i < 18 and TOP <= y + 1 < BOT: put(x, y + 1, 1)


def holy(put, k, cx, cy):
    """聖光：巨劍落地的那一點發出的光，變成半網點（棋盤格）的一個圓往外擴大，6 拍蓋滿整個畫面——底下不管是什麼都直接蓋掉；
    蓋滿後停 0.25 秒，再一層一層變淡（1/4 → 1/8 → 1/16 → 1/32）到消失，底下的畫面慢慢露出來。k＝落地後第幾格（下面的 6 格、0.25 秒等換算成拍）。要在所有東西都畫完之後才呼叫"""
    if k < 1: return
    t = beat(k); r = t * 24 if t <= 6 else 999; fade = 0 if t < 12 else int(t - 10) // 2
    if fade > 4: return
    for y in range(TOP, BOT):
        for x in range(128):
            if math.hypot(x - cx, y - cy) > r: continue
            if fade == 0: put(x, y, int((x + y) % 2 == 0))
            elif (fade == 1 and x % 2 == 0 and (y + x // 2) % 2 == 0) or (fade == 2 and x % 4 == 0 and (y + x // 4) % 2 == 0) \
                    or (fade == 3 and x % 4 == 0 and (y + x // 4) % 4 == 0) or (fade == 4 and x % 8 == 0 and (y + x // 8) % 4 == 0): put(x, y, 1)
    # 從落點射出去的光線：和落地閃光同一組 24 個方向，實心的線，每一道都比光圈的前緣再伸出去一段（長短不一）；蓋滿後一路射到畫面邊緣，
    # 每 2 格換一半的光線閃動；變淡時光線變成虛線，再過兩階就沒有
    if fade > 2: return
    for n, (dx, dy, L) in enumerate(RAYS):
        if t > 6 and (n + k // 2) % 2 and fade == 0: continue
        reach = (r if t <= 6 else 200) + L * .7
        for i in range(4, int(reach)):
            if fade and (i + k) % (2 if fade == 1 else 4): continue
            x, y = cx + int(dx * i / 16), cy + int(dy * i / 16)
            put(x, y, 1)
            if i < 40 and not fade: put(x + (1 if abs(dy) > abs(dx) else 0), y + (0 if abs(dy) > abs(dx) else 1), 1)


def lines(put, t, cx, cy, gap):                            # 往中心集中的速度線
    r = random.Random(t // 3)
    for _ in range(26):
        a = r.random() * 2 * math.pi; r0 = gap + r.random() * 18
        for k in range(int(r0), int(r0) + r.randint(10, 40)):
            x, y = round(cx + math.cos(a) * k), round(cy + math.sin(a) * k * .8)
            if 0 <= x < 128 and TOP <= y < BOT: put(x, y, 1)


def orb(put, cx, cy, r, t):
    for y in range(int(cy - r - 3), int(cy + r + 4)):
        for x in range(int(cx - r - 3), int(cx + r + 4)):
            q = math.hypot(x - cx, y - cy)
            if q <= r + 1.6 and TOP <= y: put(x, y, int(q <= r and not (r > 3 and r - 2.4 < q < r - 1.2 and (math.atan2(y - cy, x - cx) * 3 + t) % 3 < 1.6)))


def charge(put, t, cx, cy, back):
    """back=True 畫主角後面的光點與光環，False 畫前面的光球"""
    if not back: orb(put, cx, cy, 1 + 6.0 * t / CHARGE + (t % 2) * .8, beat(t)); return
    r = random.Random(7)
    for k in range(46):                                    # 光點沿螺旋吸進來
        a, life = r.random() * 6.28, (t / CHARGE * 1.6 + r.random()) % 1; q = (1 - life) ** 1.3 * (22 + 38 * r.random()) + 3
        for m in range(3 if life < .75 else 1):
            x, y = cx + math.cos(a + life * 1.6 - m * .05) * (q + m * 1.6), cy + math.sin(a + life * 1.6 - m * .05) * (q + m * 1.6) * .75
            if TOP <= y < BOT and 0 <= x < 128: put(round(x), round(y), 1)      # 光點可以蓋到地面以下
    q = 24 - beat(t) * 5 % 24                                  # 一圈一圈往內縮的光環
    for k in range(40):
        a = k * math.pi / 20; x, y = cx + math.cos(a) * q, cy + math.sin(a) * q * .8
        if k % 4 and TOP <= y < BOT: put(round(x), round(y), 1)


FLARE = 22                                                 # 光束從環心的一點張開到全寬的距離


def width(t):
    """光束外側那條線的半高：瞬間爆開（先衝過頭）、脈動、最後收細"""
    if t < 5: return (8, 15, 20, 24, 22)[t]
    if t < BEAM - 9: return 19 + 1.3 * math.sin(beat(t) * 1.9)
    return max(0, 19 * (BEAM - 1 - t) / 9)


def edge(u, R):
    """離環心 u 點的地方，光束外側線的半高：從一點像喇叭張開到 R"""
    return R * (1 - (1 - min(1, max(0, u) / FLARE)) ** 2.6)


def beam(put, t, bx, cy):
    """光束本身要整齊：上下對稱，由中心往外是實心的芯、挖空、亮帶、挖空、外線。
    挖空裡不要直的亮線。"""
    R = width(t)
    if R <= 0: return
    k = R / 19; reach = (36, 68, 100)[t] if t < 3 else 999; cy = round(cy)
    full = 3 <= t < BEAM - 9
    for x in range(int(bx), 128):
        u = x - bx
        if u > reach: break
        f = 1 if reach - u >= 8 else ((reach - u) / 8) ** .5        # 還在往前衝的時候，前端是圓的
        yo = edge(u, R) * f
        for y in range(TOP, BOT):
            q = abs(y - cy)
            if q > yo + 1.7: continue
            if q > yo + .3: v = 0                                    # 外面一圈暗邊，和背景分開
            elif q > yo - .7: v = 1                                  # 最外層的亮線：1 點
            else:
                r = q / max(yo, 1)                                   # 往內依比例分層。全寬時（半高 19）：中心的芯 15 點、挖空 3 點、第二層亮帶 4 點、挖空 3 點、外線 1 點
                v = int(r <= .40 or .56 < r <= .77)                  # 挖空是整條暗的，不留直的亮橋
            put(x, y, v)
    if full:
        for n in range(10):                                          # 光束上下幾道往前飛的短橫線，也是整齊的水平線
            span = max(1, 118 - int(bx)); hop = round(span * .618)    # 改成照寬度的比例
            x = bx + 10 + (n * hop + beat(t) * 13) % span; side = (-1, 1)[n % 2]; y = cy + side * (round(edge(x - bx, R)) + 4 + n * 5 % 9)
            for i in range(4 + n % 4):
                if TOP <= y < BOT and x + i < 128: put(int(x) + i, y, 1)
    grow = min(1, (beat(t) + 1) / 2) * min(1, k * 1.2)             # 光環：三層，先出現、最後跟著收掉
    ring = [(bx + rx * math.cos(math.radians(a)), cy + ry * grow * math.sin(math.radians(a)), a, n) for n, (ry, rx) in enumerate(((25, 4.5), (20.5, 3), (16, 1.5))) for a in range(0, 360, 2)]
    for x, y, a, n in ring:
        for i in (-1, 0, 1):
            for j in (-1, 0, 1): put(round(x) + i, round(y) + j, 0)
    for x, y, a, n in ring:
        if (a // 4 + t * (2, -3, 3)[n]) % 11 > 1: put(round(x), round(y), 1)     # 缺口繞著環轉，三層方向不同


# ---- 各種大招的效果。依最常按的小招決定放哪一種：冰刺→暴風雪、火球→隕石、閃電→雷雲落雷、月牙波→光束、大劍劈砍→劍雨連射 ----
STORM = 180                                                # 暴風雪吹 6 秒
KILL = {"beam": 5, "meteor": 40}                           # 效果開始後第幾格怪物全滅；暴風雪不是一次全滅，是逐次扣血
SEEN = 24                                                  # 隕石從第幾格露出畫面（主角在這一格往下劈）
IX = 86                                                    # 隕石砸在第幾欄
EMBERS = [IX + d for d in (-44, -37, -29, -22, -15, -9, -3, 4, 10, 17, 24, 31, 37)]      # 餘火的位置


def t4(kind): return T3 + EFFECT[kind]


def total(kind): return t4(kind) + FADE


def embers(put, xs, t, G, power=1.0):
    """地上的餘火：一撮一撮跳動的小火苗。power 0..1 是火勢"""
    for n, x0 in enumerate(xs):
        if not -3 < x0 < 131: continue
        h = round(power * (3 + (n * 5 + t // 3 * 3 + n * n) % 5))
        for j in range(h):
            half = (h - j) // 3; lean = ((t // 3 + j + n) % 3 - 1) if j > 1 else 0
            for i in range(-half, half + 1): put(round(x0) + i + lean, G - 1 - j, 1)
        if h >= 5: put(round(x0), G - 1, 0); put(round(x0), G - 2, 0)          # 火苗中心的暗芯


# → 在三種裡選了直落、層次適中的這一種）。現在的凹凸、火舌、煙的邊緣都用下面的雜訊做
def _hash(i, j, s=0):
    """格點 (i, j) 的固定亂數 0..1（全部是整數運算，每次都一樣）"""
    n = (i * 374761393 + j * 668265263 + s * 982451653) & 0xffffffff; n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    return ((n ^ (n >> 16)) & 1023) / 1023


def noise(x, y, s=0):
    """平滑的雜訊 0..1：格點的亂數之間漸變"""
    i, j = math.floor(x), math.floor(y); u, v = x - i, y - j; u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    a = _hash(i, j, s) + (_hash(i + 1, j, s) - _hash(i, j, s)) * u; b = _hash(i, j + 1, s) + (_hash(i + 1, j + 1, s) - _hash(i, j + 1, s)) * u
    return a + (b - a) * v


def tone(dot, x, y, light, dense=1):
    """依亮度畫一點：實心、半網點、四分之一網點、暗。dense 小於 1 時隨機少畫一些（煙慢慢散掉）"""
    x, y = round(x), round(y)
    v = 1 if light > .62 else int((x + y) % 2 == 0) if light > .38 else int(x % 2 == 0 and (y + x // 2) % 2 == 0) if light > .2 else 0
    dot(x, y, 0 if dense < 1 and v and _hash(x, y, 5) > dense else v)


ROCK, TAIL = 18, 80                                        # 岩石的大小（半徑）、後面的火拖多長
CORNERS = [1.0, .86, 1.12, .9, 1.04, .8, 1.1, .94, 1.16, .84, 1.0, 1.1, .82]      # 岩石的輪廓：十三個角各離中心多遠，角和角之間直直連過去，所以形狀不規則


def rim(x, y):
    """離岩石的邊緣幾點：正＝在岩石裡面"""
    a = (math.atan2(y, x) / (2 * math.pi) % 1) * len(CORNERS); i = int(a) % len(CORNERS); u = a - int(a)
    return ROCK * (CORNERS[i] + (CORNERS[(i + 1) % len(CORNERS)] - CORNERS[i]) * u) - math.hypot(x, y)


def fireball(dot, cx, cy, tx, ty, t):
    """墜落中的隕石：(tx, ty) 是火焰往後拖的方向。迎風面貼著岩石一層白熱、外面一圈網點的熱氣；後面是順著方向拉長的一條條火舌；
    岩石背風面全黑，下半（迎風面）燒到白熱，中間用雜訊的凹凸交接"""
    for y in range(TOP, BOT):
        for x in range(128):
            vx, vy = x - cx, y - cy; along = vx * tx + vy * ty; q = vx * ty - vy * tx
            if along < -ROCK - 9 or along > TAIL: continue
            d = rim(vx, vy)
            if d > 0: continue
            if along < 0:
                g = 5.5 + 2.5 * noise(math.atan2(vy, vx) * 4, t * .6) + d; light = 1 if g > 1.5 else .5 if g > -1.5 else 0
            else:
                side = (ROCK + 4) * (1 - (along / TAIL) ** 1.5) - abs(q)
                if side < -4: continue
                n = noise(q * .34, along * .045 - t * .75) * .7 + noise(q * .75, along * .10 - t * 1.3, 3) * .3
                light = 0 if d > -1.6 else min(side, 5) / 8 + (n - .5) * 2.6 + .52 - along / TAIL * .55 + max(0, 1 - along / 9) * .5      # 岩石外面留一圈暗，和火分開
            if light > .2 or (along >= 0 and d > -1.6): tone(dot, x, y, light)
    for y in range(-int(ROCK * 1.3), int(ROCK * 1.3) + 1):
        for x in range(-int(ROCK * 1.3), int(ROCK * 1.3) + 1):
            if rim(x, y) < 0: continue
            n = noise(x * .3 + 9, y * .3 + 9) * .65 + noise(x * .7, y * .7, 2) * .35
            tone(dot, cx + x, cy + y, .30 - (x * tx + y * ty) / ROCK * .85 + (n - .5))


PUFFS = [(0, -.30, .50), (-.46, -.16, .42), (.46, -.16, .42), (-.72, .08, .27), (.72, .08, .27), (-.05, .10, .28)]      # 傘由六團翻滾的煙組成：（中心、半徑），單位是傘的半寬


def mushroom(dot, e, G):
    """蘑菇雲：貼著地面的火球 → 沿著柱子升起 → 傘蓋變寬、慢慢散掉；底部有往兩旁滾開的塵浪。e＝砸到地面後第幾拍（帶小數）。
    每團煙只決定一部分的明暗，另一部分看整朵的光（左上受光），團和團之間不畫黑線，邊緣用雜訊弄碎——所以有層次，但不像一顆顆麵包"""
    if e < 5:                                                  # 剛砸下去：貼著地面的火球
        r = 8 + e * 4.5
        for y in range(int(-r) - 2, 1):
            for x in range(int(-r * 1.4), int(r * 1.4) + 1):
                light = (r - math.hypot(x / 1.3, y)) / 4 + (noise(x * .2, y * .2 + e) - .5) * 1.2 + .3
                if light > .2: tone(dot, IX + x, G - 1 + y, light)
    if e < 3: return
    k = e - 3; yc, w = 42 - 33 * (1 - math.exp(-k / 9)), 7 + 29 * (1 - math.exp(-k / 11))      # 傘蓋中心的高度、半寬
    spread = 1 - math.exp(-e / 9); dense = 1 if e < 34 else max(0, 1 - (e - 34) / 14); up = e * .13      # 塵浪攤開的程度、後段慢慢散掉、煙往上翻滾的量
    puffs = [(a + .02 * math.sin(e * .22 + i * 2.1), b + .02 * math.cos(e * .19 + i), r) for i, (a, b, r) in enumerate(PUFFS)]
    for Y in range(G):
        for X in range(20, 128):
            x, y = X - IX, Y - yc; u, v = x / w, y / w; n = noise(x * .16, y * .18 + up) * .6 + noise(x * .34, y * .34 + up * 1.7, 1) * .4 - .5
            d, i = max((r - math.hypot(u - a, (v - b) * 1.08), i) for i, (a, b, r) in enumerate(puffs)); d += n * .07 + .03      # 這一點在最前面的是哪一團、有多裡面
            f = y / max(1, G - yc); half = w * (.12 + .16 * max(0, 1 - f) ** 3 + .10 * max(0, f) ** 5) + 1.5 + n * 3      # 柱子：接到傘蓋與底部的地方張開
            if d > 0:                                          # 傘蓋
                a, b, r = puffs[i]; light = max(.24, .55 + (-.45 * (u - a) / r - .75 * (v - b) / r) * .62 + (-.45 * u - .55 * v) * .30 + n * .40)
            elif y > 0 and abs(x) < half:                      # 柱子：左邊亮、右邊暗
                light = .50 - x / half * .55 + (noise(x * .35, y * .10 + up * 2.2, 7) - .5) * .9
            else:                                              # 塵浪；左邊有主角所以滾得近，右邊一路滾出畫面
                far = 13 + (34 if x < 0 else 62) * spread; h = G - Y
                top = 4 + 8 * max(0, 1 - abs(x) / far) ** .6 + 5 * (noise(x * .17 - (1 if x > 0 else -1) * e * .12, 3) - .5)
                if abs(x) >= far or h > top:
                    if d > -.05 or (y > 0 and abs(x) < half + 1.2): dot(X, Y, 0)      # 煙的外面留一點暗，和衝擊波分開
                    continue
                light = .30 + .45 * h / top + n * .8
            tone(dot, X, Y, light, dense)


def meteor(put, t, G):
    """隕石從天而降：天邊的亮點與流星雨 → 巨大的火球拖著火焰斜砸下來 → 落地閃光、三道衝擊波、火柱與蕈狀雲、碎石四濺
    （地上的餘火由遊戲接著畫，火苗的擺動要用遊戲的時間；見 idle.py 的 Fireball.front）。回傳（畫面震動幾點、這一格有沒有閃光）"""
    HIT = KILL["meteor"] - 1; c, t, hit = t, beat(t), beat(HIT); R = 17; tx, ty = .355, -.935     # 火焰尾巴幾乎朝正上方：隕石從天上直直砸下來，略偏左

    def dot(x, y, v=1):
        if TOP <= y < BOT and 0 <= x < 128: put(round(x), round(y), v)
    if c < HIT:
        rr = 22 - (t * (3 if t < 8 else 5)) % 12               # 地上的落點：一圈一圈往內縮的光環
        for a in range(0, 360, 6):
            if (a // 6 + c) % 3: dot(IX + rr * math.cos(math.radians(a)), G + 1 + rr * .16 * math.sin(math.radians(a)))
        for k in range(9):                                     # 流星雨
            x = (k * 41 + 30 - t * (5 + k % 3 * 2)) % 190 - 20; y = (k * 23 - 14 + t * (6 + k % 3 * 2.4)) % 70 - 12
            for i in range(5 + k % 4 * 2): dot(x + i * tx, y + i * ty)
            dot(x - 1, y); dot(x, y + 1)
    if t < 8:                                                  # 天邊越來越亮的光點
        cx, cy, rr = 119, 6, 1 + t * .6
        for y in range(-6, 7):
            for x in range(-6, 7):
                if x * x + y * y <= rr * rr: dot(cx + x, cy + y)
        for k in range(8):
            a = k * math.pi / 4 + t * .2
            for i in range(int(rr) + 2, int(rr + 3 + t * 1.2 + (k % 2) * 3)): dot(cx + i * math.cos(a), cy + i * math.sin(a))
        return (1 if t >= 4 else 0), False
    if c < HIT:                                                # 墜落
        p = ((t - 8) / (hit - 8)) ** 1.25; cx, cy = round(118 + (IX + 2 - 118) * p), round(-46 + (G - 16 + 46) * p)      # 越掉越快
        fireball(dot, cx, cy, tx, ty, t)
        for n, rr in enumerate((R + 4, R + 8)):                # 前方被擠壓的氣浪
            for a in range(-62 + n * 16, 63 - n * 16, 4):
                ang = math.atan2(-ty, -tx) + math.radians(a)
                if (a // 4 + c) % 3: dot(cx + rr * math.cos(ang), cy + rr * math.sin(ang))
        for k in range(12):                                    # 兩旁被帶著走的火星
            a = k * 5.3 + 1; d = 8 + (k * 13 + t * 7) % 60; side = 1 if k % 2 else -1; q = R + 4 + k % 5 * 3 + d * .3
            x, y = cx + tx * d + ty * q * side, cy + ty * d - tx * q * side
            for i in range(2 + k % 3): dot(x + i * tx, y + i * ty)
        return (1 if t < hit - 6 else 2), False
    e = beat(c - HIT)
    for j in (0, 1, 2):                                        # 三道衝擊波：前緣是實心的亮帶，後面拖一段網點再變稀；第一道最厚
        rr = (e - j * 3) * 6
        if not 0 < rr < 190: continue
        front, mid, tail = ((3, 8, 14), (2, 5, 9), (2, 4, 6))[j]
        for y in range(TOP, G):
            for x in range(128):
                b = rr - math.hypot((x - IX) / 1.45, (G - y) / .72)
                if 0 <= b < front or (front <= b < mid and (x + y) % 2 == 0) or (mid <= b < tail and (x * 3 + y * 5) % 7 == 0): put(x, y, 1)
        for side in (-1, 1) if j < 2 else ():                  # 前緣貼地的地方捲起一道塵牆，跟著衝擊波往外推
            gx = round(IX + side * rr * 1.45)
            for i in range(-5, 6):
                h = round((10 - j * 3) - abs(i) * 1.6 + i * 7 % 3)
                for d in range(h):
                    X, Y = gx + i + side * (d // 3), G - 1 - d
                    dot(X, Y, 1 if d == h - 1 or (X + Y) % 2 == 0 else 0)
    mushroom(dot, e, G)
    for k in range(18):                                        # 四濺的碎石
        ang, side, v0 = math.radians(18 + k * 37 % 62), (1 if k % 2 else -1), 3.2 + (k * 7 % 6) * .55
        x, y = IX + side * math.cos(ang) * v0 * e * 1.7, G - 2 - math.sin(ang) * v0 * e * 1.9 + .2 * e * e
        if y < G - 1 and e < 22:
            s = 2 if k % 4 else 3
            for i in range(s):
                for j in range(s): dot(x + i, y + j)
            dot(x - side * 2, y - 1)
    for x in range(IX - 13, IX + 14): dot(x, G, 0); dot(x, G + 1 + round(2 * (1 - abs(x - IX) / 13)))      # 砸出來的坑
    for x in (-15, -14, 14, 15): dot(IX + x, G - 1)
    return ((3, 3, 3, 2, 2, 2, 1, 1, 1, 1)[int(e)] if e < 10 else 0), c - HIT < FLASH


def blizzard(put, t, G):
    """暴風雪，吹 6 秒：兩層橫掃整個畫面的風雪、捲起的旋風、邊飛邊轉的大片雪花；地面由左往右結霜長出冰刺。
    怪物的扣血、結冰、爆開由遊戲那邊處理。回傳（畫面震動幾點、這一格有沒有閃光）"""
    power = min(1, (t + 1) / 9) if t < STORM else max(0, (EFFECT["blizzard"] - t) / (EFFECT["blizzard"] - STORM)); r = random.Random(11); c, t = t, beat(t)      # c＝第幾格、t＝第幾拍

    def dot(x, y, v=1):
        if TOP <= y < BOT and 0 <= x < 128: put(round(x), round(y), v)
    for layer, count, speed, length, slope in ((0, 74, 9, 8, .16), (1, 42, 15, 17, .22)):        # 兩層橫掃的風雪
        for k in range(count):
            y0, ph = r.uniform(-14, 54), r.uniform(0, 180)
            if k >= count * power: continue
            x = (ph + t * speed * (1 + k % 3 * .25)) % 180 - 24; y = y0 + x * slope
            for i in range(length):
                if (i + k) % (4 if layer == 0 else 6): dot(x - i, y - i * slope)
    for k in range(3):                                         # 捲起的旋風
        cx, cy = (t * 6.5 + k * 64) % 196 - 34, 11 + k * 15 + 3 * math.sin(t * .5 + k * 2)
        for i in range(int(64 * power)):
            a, rr = i * .21 + t * .7 * (1 if k % 2 else -1), 1.5 + i * .17
            if i % 3: dot(cx + rr * 1.5 * math.cos(a), cy + rr * math.sin(a))
    for k in range(8):                                         # 大片的雪花
        x0, y0 = r.uniform(0, 150), r.uniform(0, 56)
        if k >= 8 * power: continue
        x, y = (x0 + t * (4 + k % 3 * 1.5)) % 150 - 10, (y0 + t * (1 + k % 2 * .7)) % 62 - 4
        for dx, dy, n in (((1, 0, 3), (0, 1, 3), (1, 1, 2), (1, -1, 2)) if (c // 3 + k) % 2 else ((1, 0, 2), (0, 1, 2), (1, 1, 3), (1, -1, 3))):
            for i in range(-n, n + 1): dot(x + dx * i, y + dy * i)
    for x in range(0, min(128, int(t * 8)) if power >= 1 or c < STORM else int(128 * power)):      # 地面結霜、長出冰刺
        for j in range(min(x * 7 % 5 + (3 if x % 9 == 0 else 0), 6)):
            if j == 0 or (x + j) % 2 == 0 or x % 9 == 0: dot(x, G - 1 - j)
    return (1 if power >= 1 and c % 8 == 0 else 0), c < FLASH


# ---- 閃電的大招：雷雲落雷----
BOLTS = [(18 + k * 3, 34 + round(k * 8.4)) for k in range(12)]      # 十二道落雷：（第幾格劈下、劈在第幾欄），由左到右
FINAL = (84, 80)                                           # 最後最粗的一道：第幾格、第幾欄。前面留約 1 秒讓新的怪補進場再劈


def zap(dot, x0, y0, x1, y1, seed, thick, branch=True, skip=1):
    """一道曲折的閃電，從 (x0, y0) 劈到 (x1, y1)。thick=粗細；branch=是否帶分岔；skip=2 時只畫一半的點（殘影）"""
    r = random.Random(seed); x, y, n0 = x0, y0, 0
    while y < y1:
        ny = min(y1, y + r.randint(4, 7)); nx = x1 if ny >= y1 else x + r.randint(-6, 6) + (x1 - x) * .3
        n = max(1, int(ny - y))
        for i in range(n + 1):
            n0 += 1
            if n0 % skip: continue
            for w in range(-(thick // 2), thick - thick // 2): dot(x + (nx - x) * i / n + w, y + i)
        if r.random() < .5 and ny < y1 - 6:
            d, m_ = r.choice((-1, 1)), r.randint(5, 11)
            for i in range(m_ if branch else 0): dot(nx + d * i * .9, ny + i * .7); dot(nx + d * i * .9, ny + i * .7 + 1) if thick > 3 else None
        x, y = nx, ny


def thunder(put, t, G):
    """雷雲落雷：烏雲從上面壓下來、雲裡一陣一陣閃光 → 十二道粗閃電由左到右依序劈下 → 雲的中央蓄力 → 最後一道最粗的劈在中間，
    帶分岔和地面的衝擊波。回傳（畫面震動幾點、這一格有沒有閃光）"""
    def dot(x, y, v=1):
        if TOP <= y < BOT and 0 <= x < 128: put(round(x), round(y), v)
    c, t, last = t, beat(t), beat(t - FINAL[0])                # c＝第幾格、t＝第幾拍、last＝最後一道劈下之後第幾拍
    base = min(15, -6 + t * 2.4); fade = 1 if last < 8 else max(0, 1 - (last - 8) / 9); amp, flash = 0, False
    lit_x = [x for f0, x in BOLTS if 0 <= beat(c - f0) < 3] + ([FINAL[1]] if -6 <= last < 6 else [])
    for k in range(22):                                        # 雨
        x, y = (k * 29 + t * 3) % 140 - 6, (k * 17 + t * 7) % G
        if y > base and fade >= 1: dot(x, y); dot(x - 1, y + 2)
    for i in range(-1, 14):                                    # 烏雲：一排翻滾的雲團，被閃電照到的會整團發亮
        r = 8 + i * 5 % 4; cx, cy = i * 11 + 4 * math.sin(i * 1.7) + (t * .4) % 11, base - r + 2 * math.sin(t * .2 + i)
        glow = any(abs(cx - x) < 18 for x in lit_x) or (tick(c) * 7 + i * 3) % 29 < 2
        for y in range(int(cy - r), int(cy + r) + 1):
            for x in range(int(cx - r), int(cx + r) + 1):
                d = math.hypot(x - cx, y - cy)
                if d > r: continue
                if d > r - 1.2 and y > cy: v = 1                # 雲底的亮邊
                elif glow: v = 0 if (x + y) % 2 == 0 and d > r * .55 else 1
                else: v = int((x + y) % 2 == 0 and (x * 3 + y) % 4 != 0)
                if fade < 1 and v and (x * 7 + y * 11) % 10 >= fade * 10: v = 0
                dot(x, y, v)
    for f0, x in BOLTS:                                        # 落雷
        a = beat(c - f0)
        if 0 <= a < 5:
            zap(dot, x + f0 * 2 // 3 * 7 % 9 - 4, base - 2, x, G - 1, f0 * 2 // 3 * 31, (4, 3, 2, 1, 1)[int(a)], a < 3)
            for k in range(9) if a < 3 else ():                # 劈到地面炸開
                ang = math.radians(200 + k * 17.5)
                for i in range(2, 4 + int(a * 2)): dot(x + i * math.cos(ang) * 1.4, G - 1 + i * math.sin(ang) * .9)
            amp = max(amp, (2, 1, 1, 0, 0)[int(a)])
        elif 5 <= a < 10: zap(dot, x + f0 * 2 // 3 * 7 % 9 - 4, base - 2, x, G - 1, f0 * 2 // 3 * 31, 1, False, 2)      # 殘影
        if 3 <= a < 16:                                        # 劈過的地方還有電在地上爬
            for k in range(3): dot(x + (t * 3 + k * 5) % 9 - 4, G - 1 - (c + k) % 3)
    if -6 <= last < 0:                                         # 蓄力：雲的中央垂下一條條細電弧
        for k in range(10 + int(math.floor(last))):
            x = FINAL[1] + (k * 37 + c * 13) % 44 - 22; zap(dot, x, base - 1, x + (k % 3 - 1) * 3, base + 5 + (k * 7 + c) % 9, c * 17 + k, 1, False)
    if 0 <= last < 10:                                         # 最後一道
        zap(dot, FINAL[1] + 3, base - 4, FINAL[1], G - 1, 4242, (11, 11, 9, 7, 6, 5, 4, 3, 2, 1)[int(last)], True)
        for k, (dx0, dx1) in enumerate(((-9, -26), (8, 30), (-4, -52), (5, 44))):
            if last < 6: zap(dot, FINAL[1] + dx0, base + 6 + k * 4, FINAL[1] + dx1, G - 1, 77 + k, 2 if last < 3 else 1, last < 4)
        for j in (0, 1):                                       # 地面的衝擊波
            rr = (last - j * 2) * 8
            if rr > 0:
                for ang in range(0, 181, 3): dot(FINAL[1] + rr * 1.5 * math.cos(math.radians(ang)), G - rr * .5 * math.sin(math.radians(ang)))
        amp, flash = max(amp, (3, 3, 3, 2, 2, 1, 1, 1, 0, 0)[int(last)]), c - FINAL[0] < FLASH
    return amp, flash
