"""純觀賞掛機版的示意圖（128x56）：自動前進打怪，按鍵放招。python -X utf8 work/game/idle.py [png|gif|stat|hero|stage|skill|ult]（可同時跑，不加參數只做 png、gif、stat）
畫點函式借用 mock.py，怪物圖案在 mobs.py。每秒 30 格；按鍵用寫好的時間表模擬。"""
import math, os, random, sys
from PIL import Image, ImageDraw, ImageFont
import mock as m
import mobs as b
import bow, camp, greatsword, hole, icicle, roller, smoke, stage, ult, swords, wave
import girl as witch                             # 舊的 witch.py 已不使用
from mock import px, box, small, right, spr, W
from tempo import FPS, GIF, K, beat, fr, smooth, tick

G, HX, HERO_X = 54, 28, 6                        # 地面列、主角位置（特效用）、小人左緣。新主角寬約 30 點，所以特效與怪物的起點都往右移 12 點
KINDS = {"slime": (b.SLIME, 0, 1), "shroom": (b.SHROOM, 0, 1), "stump": (b.STUMP, 0, 1), "ghost": (b.GHOST[0], 10, 1), "boss": (b.CHEST[0], 0, 3)}      # 圖、離地高度、要砍幾刀
PER = stage.PER                                  # 打倒幾隻換一個場景
BEAT, RUSH, FRONT = 15, 3.4 / K, HX + 29      # 每 15 格（0.5 秒）一刀、怪物往前擠的速度（每格幾點）、最前面那隻停的位置


# 時間右邊的兩個小圖示。WiFi：強、弱、沒連上；持續喚醒：開（咖啡杯）、關（不顯示）
WIFI = [[".......", ".......", "....#.#", ".....#.", "....#.#", ".#....."],         # 沒連上：只剩一點，旁邊一個叉
        [".......", ".......", "..###..", ".#...#.", ".......", "...#..."],         # 訊號弱：一道弧
        [".#####.", "#.....#", "..###..", ".#...#.", ".......", "...#..."]]         # 訊號強：兩道弧
AWAKE = [["........"] * 7,                          # 關：不顯示
         ["..#.#...", ".#.#....", "........", "######..", "########", "######.#", ".#######"]]      # 開：咖啡杯


KILLS = [".###.", "#####", "#.#.#", "#####", ".#.#.", "....."]      # 擊殺數前面的小骷髏，5x6


def info(wifi=2, awake=False, kills=0):
    """左上角：時間與兩個小圖示；右上角：打倒了幾隻怪，數字靠右、前面一個小骷髏。後面都墊暗底才看得清楚"""
    n = str(kills); x0 = 127 - 5 * len(n) - 7; box(x0 - 2, 0, W - x0 + 2, 8, 0); right(126, 1, n)
    for j, r in enumerate(KILLS):
        for i, c in enumerate(r):
            if c == "#": px(x0 + i, 1 + j)
    box(0, 0, 47, 8, 0); small(2, 1, "14:58")
    for x0, y0, g in ((29, 1, WIFI[wifi]), (38, 0, AWAKE[awake])):      # 咖啡杯 7 點高，蒸氣從最上面一列開始
        for j, r in enumerate(g):
            for i, c in enumerate(r):
                if c == "#": px(x0 + i, y0 + j)


OUTLINES = {}


def outline(rows):
    """一隻怪的（整個剪影的點、最外圈的點）。同一列最左到最右的亮點之間都算身體，所以只會得到外輪廓，不含眼睛"""
    if id(rows) not in OUTLINES:
        body = set()
        for j, r in enumerate(rows):
            if "#" in r: body |= {(i, j) for i in range(r.find("#"), r.rfind("#") + 1)}
        OUTLINES[id(rows)] = (body, [q for q in body if any((q[0] + u, q[1] + v) not in body for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1)))])
    return OUTLINES[id(rows)]


# 怪物右下角的陰影從哪裡開始：一點的（往右的比例＋往下的比例）超過這個值就算右下，值越大網點越少。
# 史萊姆 1.53、幽靈 1.6（只剩角落）、寶箱 1.45；骷髏人身體太細，不加網點（9＝沒有）；香菇分兩塊：傘的內部整片都是半網點（-1＝全部），身體不要網點。同一種怪的每個動作格用同一個值
SHADE = {id(r): v for rows, v in (((b.SLIME, b.SLIME2), 1.53), ((b.SHROOM,), (-1, 9)), ((b.STUMP,), 9), (b.GHOST, 1.6), (b.CHEST, 1.45)) for r in rows}
INNER = {}


HERO_MARGIN, MOB_MARGIN = 3, 2                # 主角、怪物和背景之間各留幾點暗邊


def clear(x, y, rows, k):
    """背景讓開：這隻怪每一列左右、上下各 k 點塗暗。只清地面線以上，地面那一列照舊由 spr 自己的 1 點暗邊處理。
    在畫完背景之後、畫任何一隻怪之前，先對所有的怪做一遍，所以加寬的暗邊只擋背景，不會把旁邊的怪吃掉"""
    x, y = int(x), int(y)
    for r, row in enumerate(rows):
        lo, hi = row.find("#"), row.rfind("#")
        if lo >= 0: box(x + lo - k, y + r - k, hi - lo + 1 + 2 * k, min(2 * k + 1, G - (y + r - k)), 0)


def mob(x, y, rows, flash=False):
    """畫一隻怪。身體的右下角是半網點（棋盤格）的陰影，
    外框一圈和眼睛不動。網點固定在螢幕的格子上（不跟著怪移動），怪走動時才不會整片閃。被打中的那一格（flash）照舊整隻亮"""
    spr(x, y, rows, True, flash)
    if flash: return
    if id(rows) not in INNER:
        lit = {(i, j) for j, r in enumerate(rows) for i, c in enumerate(r) if c == "#"}; pts = []
        cuts = [-1] + [j for j, r in enumerate(rows) if "#" not in r] + [len(rows)]          # 中間有整列空白的圖案（香菇的傘和身體）分成上下幾塊，各自算自己的右下角
        sh = SHADE[id(rows)]; sh = list(sh) if isinstance(sh, tuple) else [sh]      # 分塊的圖案可以每塊各給一個值，由上到下
        for a, b in zip(cuts, cuts[1:]):
            part = [q for q in lit if a < q[1] < b]
            if not part: continue
            lim = sh.pop(0) if len(sh) > 1 else sh[0]
            x0, x1, y0, y1 = min(i for i, _ in part), max(i for i, _ in part), min(j for _, j in part), max(j for _, j in part)
            near = ((1, 0), (-1, 0), (0, 1), (0, -1)) if len(cuts) > 2 else [(u, v) for u in (-1, 0, 1) for v in (-1, 0, 1)]      # 分塊的圖案每塊都小，只留 1 點外框（上下左右亮就算內部）；其他圖案留得寬一點（周圍八點都亮才算）
            pts += [q for q in part if (q[0] - x0) / max(1, x1 - x0) + (q[1] - y0) / max(1, y1 - y0) > lim and all((q[0] + u, q[1] + v) in lit for u, v in near)]
        INNER[id(rows)] = pts
    x, y = int(x), int(y)
    for i, j in INNER[id(rows)]:
        if (x + i + y + j) % 2: px(x + i, y + j, 0)


def warp(put, rows, cx, cy, sx, sy, ang=0.0, edge=False, low=G):
    """把一隻怪縮放、旋轉後畫在中心 (cx, cy)：整隻的剪影蓋掉後面的東西，亮點照原圖取樣（沒有網點）。edge＝外圍加一圈暗邊、low＝第幾列以下不畫。
    用到的倍率與角度都只跟第幾格有關（被吸走、壓扁、掉下去各是固定的幾張），所以實機可以事先存好"""
    w, h = len(rows[0]), len(rows); body = outline(rows)[0]; c, s = math.cos(ang), math.sin(ang); R = int(math.hypot(w * sx, h * sy) / 2) + 2; P = {}
    for y in range(-R, R + 1):
        for x in range(-R, R + 1):
            i, j = math.floor((x * c + y * s) / sx + w / 2), math.floor((-x * s + y * c) / sy + h / 2)
            if (i, j) in body and round(cy + y) < low: P[round(cx) + x, round(cy) + y] = int(rows[j][i] == "#")
    for x, y in P if edge else ():
        for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (x + u, y + v) not in P and y + v < low: put(x + u, y + v, 0)
    for (x, y), v in P.items(): put(x, y, v)


def room(kind): return round(len(KINDS[kind][0][0]) * 2 / 3)      # 排隊時每隻佔的寬度：相鄰兩隻重疊三分之一，前面的蓋住後面的


# 「變白就好了，畫面太雜」）。側揮和光弓用這個。
# 「薄片在地上留太久了」→ 總共只留 5 格）。其他小招與大招打倒的還是散開成小點（pop）
WHITE = 2
SQUASH_SQ, SQUASH = 3, 5                         # 直劈：幾格壓到底、總共留幾格
WAIT = 5                                         # 打中後幾格，後面的怪先不往前擠，等白痕淡掉
WIPE = 48                                        # 換場花幾格（1.6 秒）
# 招式（每顆按鍵的小招與它的大招）一招一筆，列在這個檔案最後的 MOVES；SKILLS（小招名稱）、ULT_OF（哪一招連按兩下放哪種大招）由它導出
assert swords.GROUND == hole.G == roller.G == G
BEAM_DX = -10                                    # 光束的起點在杖頭的前面幾點（負的＝往主角身上靠）。
SHOT = 4                                         # 飛行中的小招（月牙波）每格往前幾點
FIRE_V, FIRE_FLY, FIRE_PASS = 2.4, 20, 2          # 火球每格往前幾點（比月牙波慢，爆炸前才看得到它飛）、最多飛幾格、火球本身打傷幾隻
BLAST_R = 23                                     # 爆炸往兩邊各波及幾點
HURRY, STAY = 1.6, 60 * FPS                      # 按住連發時怪往前補的速度變幾倍；同一個場景至少待幾格（1 分鐘）
STORM_EVERY, ICE_HOLD = 15, 11                   # 暴風雪每 0.5 秒扣 1 點；血扣完凍成冰塊，停幾格後爆掉
EMBER_LIFE, BURN_EVERY = 90, 15                  # 隕石留下的餘火燒 3 秒，範圍內的怪每 0.5 秒受 1 點傷害
FLASH = ult.FLASH                                # 閃光亮幾格
DOUBLE = 8                                       # 同一顆招式鍵在幾格內連按兩下就放大招


class Game:
    def __init__(self, stage=0, first=("slime", "shroom", "ghost", "stump", "slime"), seed=3, kills=0):
        """stage=從第幾個場景開始；kills=已經打倒幾隻（示範換場用）"""
        self.rnd, self.t, self.s = random.Random(seed), 0, 0.0
        self.mobs, self.moves, self.fx, self.kills, self.cast, self.show = [], [], [], kills, 0, True
        self.by, self.side, self.last3, self.zap = None, 1, -99, None; self.auto, self.fired = {}, -99              # 按住的招式鍵：{第幾招: [按下的格, 上一發的格]}；最近一發小招是第幾格放的（身體與法杖跟著晃）
        self.rnd2, self.cones, self.spot = random.Random(seed + 7), [], None      # 冰錐的落點用自己的亂數；飛行中的冰錐 [落點, 第幾格]；上一支落在哪裡
        self.arrow, self.again = None, False         # 光箭飛了幾格（和弓分開算）；這一次拉弓是不是接著上一箭
        self.area, self.base, self.since = stage + kills // PER, kills - kills % PER, 0      # 現在的場景、進來時的擊殺數、進來時是第幾格
        self.scene, self.wipe = self.where(), 0
        self.tap, self.ult, self.ults = (None, 0), None, 0      # tap＝上一下按的是哪一招、在第幾格
        self.swing, self.mv = -99, "v"               # 這一下是第幾格開始揮的、直揮還是橫揮
        self.wifi, self.awake = 2, True              # 左上角圖示要顯示的狀態（實機由 ESP32 提供）：WiFi 0 沒連上／1 弱／2 強；持續喚醒開或關
        self.kind, self.embers, self.ghosts = None, None, []
        self.camp, self.now = camp.Camp(), 0.0      # 計時器；現在的時間（秒，實機由 ESP32 提供）
        self.chop, self.sw = None, None              # 大劍劈砍進行到第幾格（None＝沒有）、劍雨連射的狀態
        self.bow, self.fall, self.gone, self.flat = None, [], [], []      # 光弓進行到第幾格（None＝沒有）；正在掉下去、被黑洞吸走、被壓扁的怪
        x = FRONT + 12
        for k in first: self.add(k, x); x += room(k)

    def where(self): return self.area

    def moving_on(self):
        """打倒 100 隻、而且在這裡待滿一分鐘，才換下一個場景：按住連發 8 到 10 秒就 100 隻，只看隻數會一直換。用格數算，遊戲停住（切到別頁）時也跟著停"""
        if self.kills - self.base >= PER and self.t - self.since >= STAY: self.area += 1; self.base, self.since = self.kills, self.t

    def holding(self, skill):
        """這一招正按住不放（超過連按兩下的時間才算，所以不會和放大招混在一起）"""
        return skill in self.auto and self.t - self.auto[skill][0] > DOUBLE

    def firing(self): return any(self.holding(k) for k in self.auto)

    def drop_all(self):
        """放大招、進計時器時：還沒消失的小招（飛行中的與打中的效果）一律清掉，按住的也要重新按才會再連發"""
        self.moves, self.fx, self.cones, self.auto, self.cast, self.chop, self.bow, self.arrow, self.zap = [], [], [], {}, 0, None, None, None, None

    def repeat(self, held):
        """按住連發。held＝現在按著的招式鍵，不在裡面的當作放開；None＝由外面呼叫 release()（實機的做法）。規則：
        - 連發的每一發不算「按一下」，只有真的按下才算，所以按住不會變成連按兩下；連按兩下的第二下按住，放的是大招。
        - 放大招、進計時器會清掉 auto，那段期間按下的也不算；結束後要重新按才會再連發。
        - 同時按住幾顆就幾招一起連發，各照自己的節奏。
        - 切到別頁時遊戲停住不走：回來時還按著就接著放，已經放開就停。"""
        if held is not None: self.auto = {k: v for k, v in self.auto.items() if k in held}
        for k, v in self.auto.items() if self.ult is None else ():
            if not self.holding(k): continue
            self.swing = min(self.swing, self.t - witch.SWING_HIT - 6) if self.t - self.swing > witch.SWING_HIT else self.t - 99      # 按住時不做平常的揮擊
            if MOVES[k].every is None: continue      # 大劍、地面打開、光弓自己接著做
            self.cast = max(self.cast, 2)
            if self.t - v[1] >= MOVES[k].every: v[1] = self.fired = self.t; self.by = k; self.cast = 9; MOVES[k].cast(self)

    def backdrop(self):
        """背景。換場時新場景從右邊進來，像走進下一個地方"""
        if self.where() != self.scene and not self.wipe: self.wipe = WIPE
        if self.wipe:
            self.wipe -= 1
            if not self.wipe: self.scene = self.where()
        m.clear(); stage.draw(px, self.s, self.t, self.scene)
        if self.wipe:
            old = [r[:] for r in m.fb]; m.clear(); stage.draw(px, self.s, self.t, self.where()); cut = W * self.wipe // WIPE
            for y in range(m.H): m.fb[y][:cut] = old[y][:cut]
            for y in range(0, G, 2): px(cut, y)

    def add(self, kind, x): self.mobs.append({"k": kind, "x": float(x), "hp": KINDS[kind][2], "hit": 0})

    def hurt(self, e, n, by=None, how=None):
        """扣血。by＝是哪一個小招打的（MOVES 的編號；None＝平常的揮擊、餘火、大招）：遊戲本身不看，只給比對工具統計每一招有沒有打到怪。how＝打倒時的樣子："white" 變白就消失（側揮、光弓）、"squash" 壓扁（直劈）、None 散開成小點"""
        if e.get("ice"): return                      # 已經凍成冰塊的不再受傷，等它自己爆掉
        e["hp"] -= n; e["hit"] = 4               # 被打中：整隻亮 2 格、往後頓 3 格
        if e["hp"] <= 0:
            rows, lift, _ = KINDS[e["k"]]
            self.mobs.remove(e); self.kills += 1
            if how == "white": self.fx.append(["white", int(e["x"]) + 2, G - lift - len(rows), 0, e["k"]]); return      # 往後頓 2 點
            if how == "squash": self.fx.append(["squash", e["x"] + len(rows[0]) / 2, 0, 0, e["k"]]); return
            self.fx.append(["pop", e["x"] + len(rows[0]) / 2, G - lift - len(rows) / 2, 0, 16 if e["k"] == "boss" else 8])

    def calm(self):
        """被打中的閃爍每格退一格"""
        for e in self.mobs: e["hit"] = max(0, e["hit"] - 1)

    def wipe_out(self):
        """畫面上的怪一次全滅（光束、隕石）：不經過 hurt()，沒有倒下的效果；畫面外的也一起清掉，但不算進擊殺數"""
        self.kills += sum(e["x"] < W for e in self.mobs); self.mobs = []

    def fade_fx(self):
        """打中的效果活滿格數就消失：各招自己的效果活幾格看招式表，其餘 18 格"""
        self.fx = [f for f in self.fx if f[3] < (FX[f[0]].fx_life if f[0] in FX else 18)]

    def march(self):
        """怪物往前擠、補上新的怪。凍成冰塊的不動，時間到就連冰塊一起爆掉"""
        for e in [e for e in self.mobs if e.get("ice")]:
            e["ice"] -= 1
            if e["ice"] <= 0:
                rows, lift, _ = KINDS[e["k"]]; self.mobs.remove(e); self.kills += 1
                self.fx.append(["shards", e["x"] + len(rows[0]) / 2, G - lift - len(rows) / 2, 0, len(rows[0])])
        if self.ult is None and 0 <= self.t - self.swing - witch.SWING_HIT < WAIT: return      # 白痕還亮著，後面的怪先不動
        limit = FRONT                                # 後面的怪緊貼前一隻，空出來就往前擠
        for e in self.mobs:
            if e["x"] > limit and not e.get("ice"): e["x"] = max(min(limit, e["x"]), e["x"] - (RUSH if e["x"] < 60 else RUSH * 2.6) * (HURRY if self.firing() else 1))
            limit = e["x"] + room(e["k"])
        while len(self.mobs) < 9:
            far = max((e["x"] + room(e["k"]) for e in self.mobs), default=0)
            self.add(self.pick(), max(W + 2, far + self.rnd.randint(0, 5)))

    def pick(self):
        """下一隻要出哪種怪：每 40 隻出一個寶箱"""
        self.made = getattr(self, "made", 0) + 1
        return "boss" if self.made % 40 == 0 else self.rnd.choice(("slime", "shroom", "stump", "ghost"))

    def fill(self):
        """放大招時趁過場（臉部特寫蓋住整個畫面）把怪補滿：原有的往前排緊，後面補到排出畫面右邊為止"""
        limit = FRONT
        for e in self.mobs: e["x"], e["hit"] = float(limit), 0; limit += room(e["k"])
        while limit < W:
            k = self.pick(); self.add(k, limit); limit += room(k)

    def strike(self, c):
        """雷雲落雷的第 c 格：每道閃電劈到哪裡，哪裡的怪就倒；接著補怪進場，最後一道把畫面上的全部清掉"""
        for f0, x in ult.BOLTS:
            for e in [e for e in self.mobs if c == f0 and abs(e["x"] + len(KINDS[e["k"]][0][0]) / 2 - x) <= 8]: self.hurt(e, 99)
        if ult.BOLTS[-1][0] + 3 < c < ult.FINAL[0]: self.march()      # 十二道劈完後，讓新的怪補進場，等最後一道一次劈掉
        for e in [e for e in self.mobs if c == ult.FINAL[0] and e["x"] < W]: self.hurt(e, 99)
        self.calm()

    def storm(self, c):
        """暴風雪的第 c 格：怪物照常走進畫面，進畫面後每 0.5 秒扣 1 點；血扣完就凍成冰塊，接著爆掉"""
        self.march()
        for e in self.mobs if c < ult.STORM else ():  # 每隻怪從進畫面起各自計時，滿 0.5 秒扣一次，所以會先走進來才結冰
            if e["x"] < W - 4 and not e.get("ice"):
                e["cold"] = e.get("cold", 0) + 1
                if e["cold"] % STORM_EVERY == 0:
                    e["hp"] -= 1; e["hit"] = 4
                    if e["hp"] <= 0: e["ice"] = ICE_HOLD
        self.calm()

    def volley(self, c):
        """劍雨連射的第 c 格：怪物照常走進來；輪到的門射出一把劍，瞄準畫面上隨機一隻怪的身體，角度壓在 MAXA 以內（壓不到的就從怪的頭上飛過去）；
        飛行中的劍往前飛，碰到怪就讓牠倒下、劍消失並冒一顆火花，沒碰到的插在地上或飛出畫面右邊；巨劍落地時畫面上的怪全滅，聖光還蓋著時走進來的也是"""
        if c == 0: self.sw = {"shots": [], "stuck": [], "sparks": [], "fly": [], "amp": 0}
        st = self.sw; st["amp"], st["fly"] = 0, []; L = swords.SHAPES["sword"][1]
        self.march()
        live = [(q, x, y, len(rows[0]), len(rows)) for q, x, y, rows, ice in self.layout() if x < W]; dead = set()
        for f, i in swords.PLAN:
            if f != c: continue
            x, y, R = swords.GATES[i]; ang = 12
            if live: t = self.rnd.choice(live); ang = round(math.degrees(math.atan2(t[2] + t[4] / 2 - y, t[1] + t[3] / 2 - x))) + self.rnd.randint(-3, 3)
            st["shots"].append((x, y, max(1, min(swords.MAXA, ang)), c))
        for q in st["shots"][:]:
            x, y, ang, f = q; cs, sn = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            out0 = 6 + swords.SPEED * (c - f - 1) if c > f else 0; out = 6 + swords.SPEED * (c - f); end = None
            for a in range(int(out0), int(out) + 1, 2):
                tx, ty = x + cs * a, y + sn * a
                hit = next((v for v in live if id(v[0]) not in dead and v[1] + 1 <= tx <= v[1] + v[3] - 1 and v[2] + 1 <= ty <= v[2] + v[4]), None)
                if hit: dead.add(id(hit[0])); self.hurt(hit[0], hit[0]["hp"]); st["sparks"].append((tx, ty, c)); end = a; break
                if ty >= G - 1: st["stuck"].append((x, y, ang, a + 7, c)); end = a; break
            if end is not None: st["amp"] = 1
            st["fly"].append((x, y, ang, out if end is None else end))
            if end is not None or x + cs * (out - L) > W: st["shots"].remove(q)
        k = c - swords.BHIT
        for e in [e for e in self.mobs if 0 <= k <= 17 and e["x"] < (W if k == 0 else W - 2)]: self.hurt(e, e["hp"])
        self.calm()

    def key(self, skill):
        """小招：每顆獨立的按鈕各放一招，不加碼。skill 是 SKILLS 的第幾招"""
        if self.ult is not None: return
        if self.tap[0] == skill and self.t - self.tap[1] <= DOUBLE:      # 同一顆連按兩下：放這一招的大招（第一下的小招已經放出去了）
            self.kind, self.tap, self.ult = ULT_OF[skill], (None, 0), -1; self.ults += 1
            self.drop_all()
            return
        self.tap = (skill, self.t)
        self.auto[skill] = [self.t, self.t]; self.fired, self.by = self.t, skill
        self.cast = 9
        MOVES[skill].cast(self)

    def release(self, skill): self.auto.pop(skill, None)      # 招式鍵放開（換頁、放大招、計時器進行中也照樣呼叫）

    def timer_key(self, k, down, now=None):
        """計時器的三顆鍵（camp.UP、MAIN、DOWN）按下或放開。打怪時按任何一顆都進計時器"""
        self.camp.key(k, down, self.now if now is None else now)

    def timer(self):
        """計時器的一格。回傳 False＝沒有在計時（或剛好結束），照常打怪"""
        q = self.camp
        if q.state is None:
            if not q.want or self.ult is not None: return False      # 放大招時按的話，等大招放完才進
            self.wipe, self.scene = 0, self.where(); q.start(self)
            self.drop_all(); self.embers = None
        if not q.step(self, self.now): self.swing = -99; return False
        if q.state == "wave" and q.c == 0: self.mobs = []            # 怪物改由計時器畫（要飛走）；不算擊殺數
        if q.state == "out":
            if q.c == 0:                                             # 收場：換一批新的怪，排在畫面右邊外面等著走進來
                self.mobs = []; x = FRONT + 96
                for _ in range(9): k = self.pick(); self.add(k, x); x += room(k)
            for e in self.mobs if q.c > 10 else (): e["x"] -= 2
        return True

    def step(self, keys=(), now=None, held=()):
        """走一格。keys＝這一格剛按下的招式、held＝現在按著的招式"""
        self.t += 1; self.now = self.t / FPS if now is None else now
        if self.timer(): return self.camp.draw(self, self.now) if self.show else None      # 計時器進行中：招式鍵沒有反應
        self.moving_on()
        for r in keys: self.key(r)
        self.repeat(held)
        if self.ult is not None:                     # 大招期間小招與揮擊都停住；每種大招這一格要做什麼（怪物、傷害）寫在招式表的 step()
            self.ult += 1; c = self.ult - ult.T3; mv = ULTS[self.kind]
            for f in self.fx: f[3] += 1
            self.fade_fx()
            if self.ult == ult.T1: self.fill()
            if 0 <= c < mv.frames: mv.step(self, c)
            if self.ult < ult.total(self.kind): return self.draw_ult() if self.show else None
            self.ult = None
        if self.embers:
            self.embers[0] -= 1
            if self.embers[0] % BURN_EVERY == 0:      # 餘火的持續傷害
                xs = [x - (self.s - self.embers[1]) for x in ult.EMBERS]; lo, hi = min(xs) - 3, min(W, max(xs) + 3)
                for e in [e for e in self.mobs if e["x"] < hi and e["x"] + len(KINDS[e["k"]][0][0]) > lo]: self.hurt(e, 1)
            if self.embers[0] <= 0: self.embers = None
        self.s += .9 / K                             # 地面往後捲動
        self.march()
        near = bool(self.mobs) and self.mobs[0]["x"] < FRONT + 10      # 面前有怪才揮，不空揮；最快還是每 0.5 秒一下
        if near and self.t - self.swing >= BEAT and not self.firing():
            self.swing, self.mv = self.t, "v" if random.Random(self.t * 9973 + 5).random() < .5 else "h"      # 直揮或橫揮，每一下隨機
        if self.t - self.swing == witch.SWING_HIT:    # 揮出去打中的那一格；舉起來之後怪就被小招打掉的話，收手不揮
            if near: self.hurt(self.mobs[0], 1, how="squash" if self.mv == "v" else "white")
            else: self.swing = -99
        for q in self.cones[:]:                      # 冰錐：穿過怪沒有傷害，尖端碰到地面的那一格長出冰刺
            q[1] += 1
            if q[1] >= icicle.FORM + icicle.way(q[0])[1]: self.cones.remove(q); self.fx.append(["thorns", q[0], 0, 0, 0])
        for v in self.moves[:]: MOVES[v[0]].fly(self, v)
        for f in self.fx: f[3] += 1
        for f in self.fx[:]:                         # 各招自己的效果每長一格要做的事（這一格才加進來的不算）
            if f[0] in FX: FX[f[0]].aged(self, f)
        self.fade_fx()
        self.calm()
        self.cast = max(0, self.cast - 1)
        for mv in MOVES: mv.tick(self)
        f = self.draw() if self.show else None
        for mv in MOVES: mv.done(self)
        return f

    def pose(self):
        """主角這一格的姿勢（名稱、第幾個）：拉光弓、放小招時往前指，揮擊時照 witch.SWING 的時間表，其餘是走路"""
        if self.chop is not None: return "blade", self.chop
        k = self.t - self.fired; loop = lambda n: k if k < n else n - 1 - (k - n) // 5 % 2      # 晃完之後停在最後兩格輪流，輕輕起伏
        if self.holding(0) or self.cones: return "ice", loop(len(witch.POSES["ice"]))
        if self.by == 2 and self.holding(2): return "spin", 0                       # 閃電按住：法杖在身前旋轉（和劍雨連射中間那一段相同；杖由 Lightning.over() 畫）
        if self.by == 2 and self.cast and k < len(TAP): return "slam", TAP[k]        # 閃電按一下：高舉、杖尾點地（和雷雲落雷的收尾相同）
        if self.by == 3 and self.cast and k < 12: return "slash", (12 if self.side else 0 if self.holding(3) or self.t - self.auto.get(3, [-99])[0] <= DOUBLE else 24) + k
        tick = self.t - self.swing; return ("bow", bow.pose(self.bow)) if self.bow is not None and self.bow < bow.REST else ("kick", loop(len(witch.POSES["kick"]))) if self.cast else (self.mv, witch.SWING[tick]) if 0 <= tick < len(witch.SWING) else ("rest", 0)

    def draw(self, bar=True):
        t = self.t; self.backdrop()
        pose = self.pose(); todo = self.layout()
        # 人與怪物周圍的背景先讓開
        if HERO_MARGIN > 1: witch.clear(px, HERO_X, G - witch.H, *pose, t, HERO_MARGIN)
        for e, x, y, rows, ice in todo if MOB_MARGIN > 1 else (): clear(x, y, rows, MOB_MARGIN)
        if self.embers: ult.embers(px, [x - (self.s - self.embers[1]) for x in ult.EMBERS], t, G, min(1, self.embers[0] / 30))      # 隕石留下的餘火，跟著地面往後退、慢慢熄掉
        self.draw_mobs(todo)
        for front in (False, True):                  # 揮擊的白痕：劈與側揮都畫在主角與法杖前面；front=False 那一次只畫主角
            if pose[0] in ("v", "h"): witch.trail(px, HERO_X, G - witch.H, self.mv, t - self.swing, front)
            if not front: self.hero(*pose)
        for x, c in self.cones: icicle.shot(px, x, c)
        for kind, vx, age, *q in self.moves: MOVES[kind].shot(vx, age, *q)
        self.draw_fx()
        dx = 0                                       # 各招畫在最上面的東西（大劍劈砍）；有的會讓畫面左右震一下（時間和擊殺數不跟著震）
        for mv in MOVES: dx = mv.over(self) or dx
        if dx: shift(m.fb, dx, 0)
        if bar: self.top()
        return [r[:] for r in m.fb]

    def layout(self):
        """每隻怪這一格要畫在哪裡、用哪一格圖：（怪、x、y、圖、是否凍住），從最後面排到最前面"""
        t = self.t; out = []
        for e in reversed(self.mobs):                # 從最後面畫到最前面：前面的怪蓋住後面的
            rows, lift, full = KINDS[e["k"]]; ice = e.get("ice")
            n = tick(t) + int(e["x"]) // 40           # 第幾拍；錯開每隻的動作
            if ice: pass                                                                           # 凍住了就不動
            elif e["k"] == "ghost": rows = b.GHOST[n // 5 % 2]; lift += (0, 1, 2, 1)[n // 4 % 4]      # 飄在空中，下襬飄動
            elif e["k"] == "boss": rows = b.CHEST[n // 6 % 2]                                      # 寶箱的蓋子一掀一掀
            elif e["k"] == "slime": rows = b.SLIME2 if n // 5 % 2 else rows
            elif e["k"] == "shroom": lift += (0, 1, 2, 1)[n // 3 % 4]      # 蹦蹦跳跳
            elif e["k"] == "stump": lift += n // 6 % 2                    # 一頓一頓地走
            out.append((e, e["x"] + (2 if e["hit"] and not ice else 0), G - len(rows) - lift, rows, ice))
        return out

    def draw_mobs(self, todo=None, shake=False):
        """畫所有的怪。shake＝每隻左右亂抖 1 點（大招集氣、光束剛射出、隕石落下時）。怪只有這一條畫法："""
        for e, x, y, rows, ice in self.layout() if todo is None else todo:
            mob(x + (self.rnd.choice((-1, 0, 1)) if shake else 0), y, rows, e["hit"] > 1)
            if ice:                                  # 冰塊：外框、反光，快爆之前出現裂痕
                x0, x1, y0, y1 = int(e["x"]) - 2, int(e["x"]) + len(rows[0]) + 1, y - 2, min(G - 1, y + len(rows) + 1)
                for xx in range(x0, x1 + 1): px(xx, y0 if x0 < xx < x1 else y0 + 1); px(xx, y1)
                for yy in range(y0 + 1, y1 + 1): px(x0, yy); px(x1, yy)
                for i in range(4): px(x0 + 3 + i, y0 + 5 - i)
                for i in range(3): px(x0 + 6 + i, y0 + 6 - i)
                for i in range(y1 - y0 - 1) if ice <= 5 else ():
                    zig = (x0 + x1) // 2 + (2 if i % 6 < 3 else -1); px(zig, y0 + 1 + i, 0); px(zig + 1, y0 + 1 + i)

    def draw_fx(self):
        """打中的效果 [名稱, x, y, 第幾格, n]：怪倒下（pop）、被側揮或光弓打倒（white）、被直劈壓扁（squash，n＝哪一種怪）、冰塊爆開（shards）是共用的，其餘是各招自己的"""
        for kind, fx, fy, age, n in self.fx:
            if kind == "white":                      # 畫在白痕前面，外圍的暗邊讓牠和白痕分得開
                if age <= WHITE: mob(fx, fy, KINDS[n][0], True)
                continue
            if kind == "squash":                     # 被直劈壓扁：由上往下壓成 3 點高的薄片（飄著的幽靈也一路壓到地上），兩旁濺一點塵
                rows, lift, _ = KINDS[n]; a = age - 1; u = min(1, (a + 1) / SQUASH_SQ); h = len(rows); sy = 1 + (3 / h - 1) * u
                if a < SQUASH: warp(px, rows, fx, G - lift * (1 - u) - h * sy / 2 - .01, 1 + .22 * u, sy, 0, True)
                for k in (-1, 1) if 1 <= a < SQUASH else ():
                    for q in range(3): px(round(fx + k * (len(rows[0]) * .62 + a * 1.6 + q * 2)), G - 2 - (q * 2 + a) % 4, 1)
                continue
            if kind in ("pop", "shards"): age = beat(age)
            if kind == "pop":
                for k in range(n):
                    a = k * 2 * math.pi / n; box(fx + math.cos(a) * age * 1.5, fy + math.sin(a) * age, 2 if age < 6 else 1, 1)
            elif kind == "shards":               # 冰塊爆開的碎片
                for k in range(12):
                    a, r = k * math.pi / 6 + n, age * (2.2 + k % 3 * .8)
                    x, y = fx + r * 1.3 * math.cos(a), fy + r * math.sin(a) + .12 * age * age
                    if y < G: px(x, y); px(x + 1, y - 1); px(x + 1, y) if k % 3 == 0 else None
            else: FX[kind].fx_draw(fx, fy, age, n)

    def hero(self, pose, i=0, dx=0):
        """畫小人，回傳杖頭的位置"""
        return witch.paint(px, HERO_X + dx, G - witch.H, pose, i, self.t)

    def top(self):
        info(self.wifi, self.awake, self.kills)

    def draw_ult(self):
        """大招的一格。流程每種大招都一樣：變暗 → 特寫 → 集氣 → 效果 → 淡出；效果那一段由後到前固定是
        地面線 → 怪物 → 主角後面的特效 → 主角 → 主角前面的特效 → 閃光 → 最上層 → 畫面震動，每一層畫什麼看招式表"""
        u, kind, amp, flash = self.ult, self.kind, 0, None; t4 = ult.t4(kind); mv = ULTS[kind]
        if u < ult.T1 or u >= t4: self.draw(bar=u >= t4); f = m.fb
        else: m.clear(); f = m.fb
        put = px
        if ult.T2 <= u < t4: box(0, G, W, 1)         # 集氣與效果期間是黑底，只留一條地面線（不是場景的地面）
        if u < ult.T1:                               # 先閃一下，再變暗
            for y in range(m.H):
                for x in range(W):
                    if (x + y * 2) % 4 < tick(u): f[y][x] = 0
            if u >= FLASH: ult.lines(px, u, *witch.tip(HERO_X, G - witch.H, "rest", 0, self.t), 34 - u * 4)      # 速度線往杖頭集中
            else: flash = witch.tip(HERO_X, G - witch.H, "rest", 0, self.t)       # 觸發的那兩格：杖頭閃一下
        elif u < ult.T2:                             # 臉部特寫的橫幅；上下留黑
            ult.band(put, u - ult.T1, kind)
        elif u < ult.T3:                             # 集氣：怪物後段開始發抖；主角的姿勢看招式表（法杖指前或高舉向天），光點在主角後面、光球在前面
            c = u - ult.T2; self.draw_mobs(shake=c > 6)
            at = witch.tip(HERO_X, G - witch.H, mv.charge, c // 3 % 2, self.t); ult.charge(put, c, *at, True); self.hero(mv.charge, c // 3 % 2); ult.charge(put, c, *at, False)
        elif u < t4:                                 # 效果
            c = u - ult.T3; shake = mv.mobs(c)
            if shake is not None: self.draw_mobs(shake=shake)
            mv.back(self, put, c)
            tip = self.hero(*mv.pose(self, c))
            amp, flash = mv.front(self, put, c, tip)
        else:
            for y in range(m.H):
                for x in range(W):
                    if (x + y * 2) % 4 < 3 - tick(u - t4) and x >= FRONT: f[y][x] = 0      # 淡出的網點只蓋怪物那一邊，不蓋到主角
        if flash: ult.burst(put, *flash)             # 閃光：從閃光點放射的光線加一圈網點
        if ult.T3 <= u < t4: mv.top(put, u - ult.T3)
        if amp:                                      # 畫面震動（位移是亂數）
            dx, dy = self.rnd.randint(-amp, amp), self.rnd.randint(-min(amp, 2) + (amp < 2), min(amp, 2) - (amp < 2)); shift(f, dx, dy)
        return [r[:] for r in f]                     # 大招期間不畫時間，結束淡出時才回來


def shift(f, dx, dy):
    """畫面震動：每一點改成取 (x + dx, y + dy) 的值，超出畫面就取最靠邊的那一點"""
    o = [r[:] for r in f]
    for y in range(m.H):
        for x in range(W): f[y][x] = o[min(m.H - 1, max(0, y + dy))][min(W - 1, max(0, x + dx))]


# ================================================================ 招式表 ================================================================
class Move:
    """一招＝一顆按鍵的小招，加上它的大招（同一顆鍵 0.25 秒內連按兩下）。
    加一招：寫一個子類別，只寫和下面的預設不同的部分，再放進檔案最後的 MOVES（順序＝按鍵由左到右的順序）。
    遊戲本身（Game 的 key、step、draw、draw_fx、draw_ult）、產生圖資的工具、比對工具都照這張表走，不必另外改。
    函式裡的 g 是 Game；put 是畫點函式 put(x, y, v)；c 是大招效果開始後第幾格（0 到 frames - 1）。"""
    name = "?"                                   # 小招的名稱
    kind = "?"                                   # 大招的代號（英文；圖檔名、工具產生的表都用它）
    ult_name = "?"                               # 大招的中文名稱
    runes = ("", "", "")                         # 大招特寫時的名稱：（盧恩符文、拼法、意思）。超過 12 個符文會整串捲動（ult.band）
    frames = 0                                   # 大招效果的格數
    charge = "raise"                             # 大招集氣時主角的姿勢：raise 高舉向天、charge 法杖指前
    every = None                                 # 按住時每幾格再放一發；None＝這一招自己接著做（大劍、地面打開、光弓）
    shot_dmg = 0                                 # 飛行中的小招（cast 裡往 g.moves 加一筆 [self.id, 位置, 0]）：碰到的怪各扣幾點
    fx, fx_life = None, 18                       # 這一招留下的效果（往 g.fx 加一筆 [名稱, x, y, 0, n]）：名稱、活幾格

    # ---- 小招 ----
    def cast(self, g): pass                      # 按下時（已經算過按鍵數，主角往前指 9 格）
    def shot(self, vx, age, *q): pass            # 畫一個飛行中的小招；q＝這一招自己另外記的數字
    def fly(self, g, v):                         # 飛行中的小招 [第幾招, 位置, 飛了幾格] 走一格：碰到的怪各扣一次血（同一個不重複扣），飛出畫面就沒了
        v[1] += SHOT; v[2] += 1
        for e in [e for e in g.mobs if e["x"] - 4 <= v[1] + 8 and e["x"] < W - 4 and v not in e.setdefault("by", [])]: e["by"].append(v); g.hurt(e, self.shot_dmg, self.id)
        if v[1] > W + 10: g.moves.remove(v)
    def fx_draw(self, fx, fy, age, n): pass      # 畫這一招留下的效果
    def aged(self, g, f): pass                   # 效果每長一格（一般畫面）
    def tick(self, g): pass                      # 每格（一般畫面）：其他東西都算完之後、畫之前
    def over(self, g): return 0                  # 畫在最上面的東西；回傳整個畫面要左右移幾點（0＝不移）
    def done(self, g): pass                      # 每格（一般畫面）畫完之後

    # ---- 大招的效果（變暗、特寫、集氣、淡出每種大招都一樣，在 Game.draw_ult） ----
    def step(self, g, c): pass                   # 這一格的邏輯（怪物怎麼動、誰受傷）
    def mobs(self, c): return False              # 怪物：None＝不畫、False＝照常畫、True＝每隻左右亂抖 1 點
    def pose(self, g, c): return "raise", tick(g.t) // 3 % 2, 0      # 主角：（姿勢、第幾格、整個人往前幾點）
    def back_art(self, put, c): pass             # 主角後面的特效裡只跟第幾格有關的部分（工具會預先畫好）
    def back(self, g, put, c): self.back_art(put, c)      # 主角後面的全部：back_art 加上要看遊戲狀態的東西
    def front_art(self, put, c, tip): return 0, None      # 主角前面的特效裡只跟第幾格有關的部分；tip＝杖頭。回傳（畫面震幾點、閃光的位置或 None）
    def front(self, g, put, c, tip): return self.front_art(put, c, tip)      # 主角前面的全部；回傳同上
    def top(self, put, c): pass                  # 最上層（閃光之後、震動之前），只跟第幾格有關


class Thorns(Move):
    """冰刺：頭上射出一支冰錐，斜斜插到前、中、後其中一處（穿過怪沒有傷害），落地處竄出一叢往右斜的冰刺才有傷害 → 暴風雪：怪物照常走進來，主角高舉法杖施法"""
    name, kind, ult_name, runes = "冰刺", "blizzard", "暴風雪", ("ᚠᚱᛟᛉᛖᚾ ᛋᛏᛟᚱᛗ", "frozen storm", "冰封風暴")
    frames = ult.STORM + 18
    fx, fx_life, every = "thorns", icicle.SPINE_LIFE, 10      # 0.33 秒一發

    def cast(self, g): g.spot = g.rnd2.choice([x for x in icicle.SPOTS if x != g.spot]); g.cones.append([g.spot, 0])      # 不連續兩次落在同一處

    def aged(self, g, f):
        if f[3] == 3:                            # 竄出來的第 3 格，範圍內的怪各受 2 點傷害
            for e in [e for e in g.mobs if abs(e["x"] + len(KINDS[e["k"]][0][0]) / 2 - f[1] - 6) <= 18 and e["x"] < W - 4]: g.hurt(e, 2, self.id)

    def fx_draw(self, fx, fy, age, n):
        icicle.spines(px, fx, age)

    def step(self, g, c): g.storm(c)

    def pose(self, g, c): n = witch.cone_lean(c); return ("snow", 3 + n, round(n / 2)) if 2 <= c < ult.STORM else super().pose(g, c)      # 整條手臂帶著法杖繞大圈

    def back_art(self, put, c):
        if 2 <= c < ult.STORM and witch.cone_behind(HERO_X, G - witch.H, c): witch.cone(put, HERO_X, G - witch.H, c)

    def front_art(self, put, c, tip):
        amp, flash = ult.blizzard(put, c, G)
        if 2 <= c < ult.STORM and not witch.cone_behind(HERO_X, G - witch.H, c): witch.cone(put, HERO_X, G - witch.H, c)
        return amp, flash and tip                # 閃光從高舉的杖頭放出來

    def front(self, g, put, c, tip): g.draw_fx(); return self.front_art(put, c, tip)


class Fireball(Move):
    """火球：穿過前兩隻，飛到排在第三的那隻才在空中炸開一團煙，火球與爆炸都有傷害→ 隕石"""
    name, kind, ult_name, runes = "火球", "meteor", "隕石", ("ᚠᚨᛚᛚᛁᚾᚷ ᛋᛏᚨᚱ", "falling star", "墜落的星")
    frames = 114                                 # 3.8 秒：蘑菇雲放大後多停半秒
    shot_dmg, fx, fx_life, every = 3, "boom", smoke.LIFE, 12

    def cast(self, g): g.moves.append([self.id, HX + 18.0, 0, 0])      # 最後一個數字：打傷幾隻了

    def fly(self, g, v):
        v[1] += FIRE_V; v[2] += 1
        for e in [e for e in g.mobs if e["x"] + 3 <= v[1] + 10 and e["x"] < W - 4 and v not in e.setdefault("by", [])]:
            if v[3] < FIRE_PASS: e["by"].append(v); v[3] += 1; g.hurt(e, self.shot_dmg, self.id)
        # 落點是「當下排在第三隻」的正中央。不能數碰到幾隻：打倒前面的，後面的馬上補上來，第三隻碰到時已經在最前面了
        third = g.mobs[2] if len(g.mobs) > 2 else None
        if v[2] >= FIRE_FLY or third and v[1] + 8 >= third["x"] + len(KINDS[third["k"]][0][0]) / 2: g.moves.remove(v); g.fx.append(["boom", round(v[1]) + 8, 0, 0, 0])      # 爆炸的中心是整數欄

    def over(self, g):                           # 炸開的頭三格畫面左右震
        a = min((f[3] for f in g.fx if f[0] == "boom"), default=9); return {1: 2, 2: -2, 3: 1}.get(a, 0)

    def aged(self, g, f):
        if f[3] == 2:                            # 炸開的第 2 格，範圍內的怪都受傷
            for e in [e for e in g.mobs if abs(e["x"] + len(KINDS[e["k"]][0][0]) / 2 - f[1]) <= BLAST_R and e["x"] < W - 4]: g.hurt(e, self.shot_dmg, self.id)

    def shot(self, vx, age, *q):
        n, age = age, beat(age)
        # 火球：
        cx, cy = int(vx) + 4, G - 13; lit, dim = set(), set()      # 球體半徑 7.5，前半邊的輪廓有火舌。由外到內：2 點實心的外圈、一圈半網點、實心的亮芯——
        for i in range(1, 27):           # 後面的尾巴 26 點長：比球細很多（一開始半寬 4 點）、越往後越細、上下擺動，前 15 點實心、後面才變成網點；
            half = 4.2 * (1 - i / 27) ** 1.3 + .7 * math.sin(i * .9 + age * 1.7); mid = cy + 2.2 * math.sin(i * .45 + age * 1.1) * i / 12      # 尾巴和球一樣粗的話會糊成一團，看不出是球
            for j in range(int(-half - 1), int(half + 2)):
                if abs(j) <= half and (i < 16 or (i + j + n) % 2 == 0): lit.add((cx - 6 - i, int(mid + j)))
        for j in range(-9, 10):
            for i in range(-9, 10):
                d = math.hypot(i, j); e = d + (1.3 * math.sin(math.atan2(j, i) * 6 + age * 1.5) if i > -3 else 0)
                if e <= 7.5:
                    lit.add((cx + i, cy + j))
                    if 2.6 < d and e <= 5.6 and (i + j) % 2: dim.add((cx + i, cy + j))
        for x, y in lit:                 # 周圍 2 點塗暗，和後面的怪、背景分開；地面線不動
            for q in range(-2, 3):
                for j in range(-2, 3):
                    if y + j < G and (x + q, y + j) not in lit: px(x + q, y + j, 0)
        for x, y in lit: px(x, y, int((x, y) not in dim))
        for k in range(4): px(cx - 35 - k * 4 - n % 3, cy + (k * 5 + n) % 7 - 3)      # 尾巴後面幾點零星的火星

    def fx_draw(self, fx, fy, age, n):
        smoke.smoke(px, fx, age)

    def step(self, g, c):
        if c == ult.KILL["meteor"]: g.wipe_out(); g.embers = [EMBER_LIFE, g.s]      # 砸到地面：怪物全滅，地上留下餘火

    def mobs(self, c): return c > 12 if c < ult.KILL["meteor"] else None           # 隕石快到時怪物發抖

    def pose(self, g, c):
        """指著天 → 往後舉 → 隕石露出畫面的那一格就往下劈→ 爆炸後壓低身體頂住爆風"""
        k, e = c - ult.SEEN, c - ult.KILL["meteor"]
        if k < 0: return "call", c // 4 % 2 if k < -9 else 2 + min(4, (k + 9) // 2), 0
        return ("call", 7, 0) if e < 12 else ("call", 8 + c // 2 % 2, 0) if e < 60 else ("call", 10, 0) if e < 66 else ("rest", 0, 0)

    def front_art(self, put, c, tip): amp, flash = ult.meteor(put, c, G); return amp, flash and (ult.IX, G - 3)

    def front(self, g, put, c, tip):
        r = self.front_art(put, c, tip); e = c - (ult.KILL["meteor"] - 1)
        if e >= 12: ult.embers(put, ult.EMBERS, g.t, G, min(1, (e - 12) / 12))      # 地上的餘火：火苗的擺動用遊戲的時間，大招結束交給平常畫面時才不會跳一下
        if 13 <= e < 61: scuff(put, c, 24, 5)
        return r


TAP, TURN = (2, 4, 8, 9, 9, 9, 9, 10, 10), 45      # 閃電按一下時每一格用 POSES["slam"] 的第幾個；按住時法杖每格轉幾度（8 格一圈）


class Lightning(Move):
    """閃電：隨機劈畫面上的 3 隻 → 雷雲落雷：閃電劈到哪裡，哪裡的怪就倒"""
    name, kind, ult_name, runes = "閃電", "thunder", "雷雲落雷", ("ᚦᚢᚾᛞᛖᚱ ᛋᛏᛟᚱᛗ", "thunder storm", "雷暴")
    frames = ult.FINAL[0] + 27
    fx, every = "bolt", 6                        # 0.2 秒一發

    def cast(self, g): g.cast = len(TAP) + 1; g.zap = 0 if g.holding(self.id) else TAP.index(9)      # 按一下：杖尾點到地的那一格才劈下來；按住：馬上劈

    def tick(self, g):
        if g.by == self.id and g.cast: g.swing = g.t - witch.SWING_HIT - 6      # 點地、旋轉的時候不做平常的揮擊
        if g.zap is None: return
        if g.zap > 0: g.zap -= 1; return
        g.zap = None; seen = [e for e in g.mobs if e["x"] < W - 4]      # 畫面上看得到的都算
        for e in g.rnd.sample(seen, min(3, len(seen))):
            g.fx.append(["bolt", e["x"] + len(KINDS[e["k"]][0][0]) / 2, 0, 0, g.rnd.randint(0, 99)]); g.hurt(e, 2, self.id)

    def over(self, g):
        if g.by != self.id: return 0
        if g.holding(self.id): witch.whirl(px, HERO_X, G - witch.H, 90 - TURN * ((g.t - g.auto[self.id][0] - DOUBLE) % (360 // TURN)), TURN)
        k = g.t - g.fired - TAP.index(9)
        if not g.holding(self.id) and g.cast and 0 <= k < 5:                  # 杖尾點地濺起的塵
            for q in range(8): px(round(36 + (-1, 1)[q % 2] * (3 + k * 1.6 + q // 2 * 2)), G - 1 - (q * 3 + k) % (5 - k // 2), 1)
        return 0

    def fx_draw(self, fx, fy, age, n):
        if age >= 11 or age == 4: return             # 亮 3 格、暗 1 格、再留 6 格細的殘影
        r = random.Random(n); bx = fx + r.randint(-9, 9)
        for y0 in range(-2, G, 6):
            nx = fx if y0 + 6 >= G else fx + r.randint(-6, 6)
            for k in range(6):
                if y0 + k < G: box(bx + (nx - bx) * k / 6, y0 + k, 3 if age < 4 else 1, 1)
            bx = nx
        for k in range(-9, 10, 3): px(fx + k, G - 1 - abs(k) % 4)

    def step(self, g, c): g.strike(c)

    def front_art(self, put, c, tip): amp, flash = ult.thunder(put, c, G); return amp, flash and (ult.FINAL[1], G - 6)

    def pose(self, g, c):
        """高舉不動→ 十二道劈完後越舉越高 → 最後一道劈下的同時杖尾敲地"""
        k, f = c - ult.BOLTS[-1][0] - 3, c - ult.FINAL[0]
        if k < 0: return "raise", 0, 0
        if f < -1: return "slam", min(7, k // 2) if k < 16 else 7 - c // 2 % 2, 0
        return ("slam", 8, 0) if f == -1 else ("slam", 9, 0) if f < 16 else ("slam", 10, 0) if f < 20 else ("rest", 0, 0)

    def front(self, g, put, c, tip):
        r = self.front_art(put, c, tip); g.draw_fx(); k = c - ult.FINAL[0]
        for s in (-1, 1) if 0 <= k < 8 else ():      # 杖尾敲地濺起的塵
            for q in range(5): put(round(38 + s * (3 + k * 1.6 + q * 2)), G - 1 - (q * 3 + k) % (6 - k // 2), 1)
        return r


class Crescent(Move):
    """月牙波：往前飛，貫穿整排 → 光束：手不抬高，光束下半超出畫面沒關係"""
    name, kind, ult_name, runes = "月牙波", "beam", "光束", ("ᛋᛏᚨᚱᛚᛁᚷᚺᛏ ᛒᚱᛖᚨᚲᛖᚱ", "starlight breaker", "星光爆裂")
    frames, charge = ult.BEAM, "charge"
    fx, fx_life = "moon", wave.FADE
    shot_dmg, every = 2, 10                      # 0.33 秒一發，穿過 wave.PASS 隻才散掉；下劈與上撈輪流

    def cast(self, g):
        g.side = 1 - g.side if g.t - g.last3 < 24 else 0; g.last3 = g.t; g.moves.append([self.id, float(wave.BORN - wave.SPEED), -wave.HIT - 1, g.side, 0])      # 停一陣子再放就從下劈開始

    def shot(self, vx, age, side, n):
        if age >= 0: wave.draw(px, vx, side, age)

    def fly(self, g, v):
        v[2] += 1
        if v[2] < 0: return
        v[1] += wave.SPEED
        for e in [e for e in g.mobs if e["x"] + 4 <= v[1] + 9 and e["x"] < W - 4 and v not in e.setdefault("by", [])][:wave.PASS - v[4]]: e["by"].append(v); v[4] += 1; g.hurt(e, self.shot_dmg, self.id)
        if v[4] >= wave.PASS: g.fx.append(["moon", round(v[1]), 0, -1, 0])
        if v[4] >= wave.PASS or v[1] > W + 14: g.moves.remove(v)

    def fx_draw(self, fx, fy, age, n): wave.fade(px, fx, age)

    def over(self, g):
        k = g.t - g.fired
        name, i = g.pose()
        if name == "slash": witch.slash_trail(px, HERO_X, G - witch.H, g.side, k)
        return 0

    def step(self, g, c):
        if c == 0: g.ghosts = [(int(x), y, rows) for e, x, y, rows, ice in g.layout() if x < W]      # 記下被光束吞沒的怪（用當下那一格的圖與高度），光束裡要留下牠們的輪廓
        if c == ult.KILL["beam"]: g.wipe_out()

    def mobs(self, c): return True if c < ult.KILL["beam"] else None

    def pushed(self, c): return 13 * smooth((c - 2) / 30)      # 被後座力往後推了幾點

    def pose(self, g, c): return "aim", 0, -round(self.pushed(c)) - c % 2

    def front_art(self, put, c, tip):
        ult.beam(put, c, tip[0] + BEAM_DX, tip[1]); return (2 if ult.width(c) > 8 else 0), ((tip[0] + BEAM_DX, tip[1]) if c == 2 else None)

    def front(self, g, put, c, tip):
        r = self.front_art(put, c, tip); R = ult.width(c); f = m.fb; t = beat(c)
        fade = 0 if t < 2 else 1 if t < 6 else max(0, 1 - (t - 6) / 12)      # 光束裡的怪：只剩斷斷續續的外輪廓，被往後推、越來越碎，最後沖散
        for n, (gx, gy, rows) in enumerate(g.ghosts if fade else ()):
            body, edge = outline(rows); push = max(0, t - 4) * 1.3
            core = lambda x, y: abs(y - round(tip[1])) <= ult.edge(x - tip[0] - BEAM_DX, R) * .66 - 1      # 這一點是不是在光束實心的部分裡
            for i, j in body:
                x, y = int(gx + i + push), gy + j
                if 0 <= x < W and 0 <= y < m.H and core(x, y): f[y][x] = 1
            for i, j in edge:
                x, y = int(gx + i + push + ((c + j) % 3 - 1 if t > 5 else 0)), gy + j
                if 0 <= x < W and 0 <= y < m.H and (i * 7 + j * 13 + n * 5 + c // 3 * 3) % 16 < 11 * fade: f[y][x] = 0 if core(x, y) else 1
        if 3 <= c < ult.BEAM - 6: scuff(put, c, 34 - self.pushed(c), 9, -1)
        return r


class Greatsword(Move):
    """大劍劈砍：法杖化成大劍，在手中長大後劈下去；劈到底的那一格畫面上的怪各受傷害（劍壓到幾乎整排）。上一下還沒劈到底就不重來；按住時劍不收，直接再舉起來劈
    → 劍雨連射：門和劍都在主角後面，聖光最後畫（要蓋住全部）"""
    name, kind, ult_name, runes = "大劍劈砍", "swords", "劍雨連射", ("ᚷᚨᛏᛖ ᛟᚠ ᛒᚨᛒᛁᛚᛟᚾ", "gate of babilon", "Gate of Babylon")
    frames = swords.TOTAL

    def cast(self, g):
        if g.chop is None or g.chop > greatsword.HIT: g.chop = 0
        g.cast = 0

    def tick(self, g):
        if g.chop is not None: g.swing = g.t - witch.SWING_HIT - 6      # 揮大劍時不做平常的揮擊
        if g.chop == greatsword.HIT:
            for e in [e for e in g.mobs if e["x"] < W - 4]: g.hurt(e, greatsword.DMG, self.id)

    def over(self, g):
        if g.chop is None: return 0
        amp = greatsword.draw(px, g.chop, HERO_X, G - witch.H); return (-amp, amp)[g.chop % 2]      # 劈到底的那兩格畫面左右震一下

    def done(self, g):
        if g.chop is not None: g.chop = greatsword.after(g.chop, g.holding(self.id))

    def step(self, g, c): g.volley(c)

    def back_art(self, put, c): swords.back(put, c, (), (), ())                   # 門、探出來的劍尖、大波紋、巨劍

    def back(self, g, put, c): swords.back(put, c, g.sw["fly"], g.sw["stuck"], g.sw["sparks"])      # 同上，加上飛行中的劍、插在地上的劍、火花

    def pose(self, g, c):                        # 召喚時高舉法杖，發射時往前一指；劍群射完到巨劍射出之間，法杖在身前旋轉
        if swords.SPIN0 <= c < swords.SPIN1: return "spin", int(c - swords.SPIN0 > 6), 0
        return ("raise", tick(c) // 3 % 2, 0) if c < swords.FIRE0 - 3 else ("cast", 0, 0)

    def front_art(self, put, c, tip):
        if swords.SPIN0 <= c < swords.SPIN1: witch.whirl(put, HERO_X, G - witch.H, swords.spin(c), swords.spin(c - 1) - swords.spin(c))
        k = c - swords.BHIT; return ((3, 3, 2, 2, 1, 1)[tick(k)] if 0 <= k < 9 else 0), ((swords.BX, G - 3) if 0 <= k < FLASH else None)      # 巨劍落地：閃光，震 9 格

    def front(self, g, put, c, tip): g.draw_fx(); amp, flash = self.front_art(put, c, tip); return max(g.sw["amp"], amp), flash      # 有劍打中怪或落地的那一格也震一下

    def top(self, put, c): ult.holy(put, c - swords.BHIT, swords.BX, G - 3)       # 巨劍落地後的聖光


# 地面打開
CRACK, HANG, STEP, FALL = 3, 7, 5, 13            # 幾格裂開、腳下空了之後懸空幾格、每隻隔幾格才往下掉、掉幾格
PIT_CLOSE = CRACK + HANG + STEP * 2 + FALL; PIT_LIFE = PIT_CLOSE + 5      # 第幾格開始合起來、總共幾格
FLAT_SQ, FLAT_STAY = 4, 24                       # 壓扁花幾格、壓扁的薄片留幾格


PIT_EVERY, PIT_HOP, PIT_HANG = 8, 6, 5            # 按住時：每幾格踏出來一隻、踏到缺口上方花幾格、懸空幾格


class Hole(Move):
    """地面打開：最前面三隻腳下的地面打開一個小缺口；牠們先懸在半空亂抖，再一隻接一隻彈起來、歪著掉下去；後面的怪停在缺口邊，合起來才走。寶箱也一次掉下去
    → 黑洞：最前面的怪一隻一隻被扯上天、繞著黑洞越轉越小，後面的立刻補上，越吸越快，最後一次吸光"""
    name, kind, ult_name, runes = "地面打開", "hole", "黑洞", ("ᛒᛚᚨᚲᚲ ᚺᛟᛚᛖ", "black hole", "黑洞")
    frames, fx, fx_life = hole.HOLE, "pit", PIT_LIFE

    def open(self, g, c0=1):
        three = [e for e in g.mobs[:3] if e["x"] < W - 12]
        if not three: return
        q = three[-1]; x0, x1 = int(three[0]["x"]) + 1, int(q["x"]) + room(q["k"]) + 2; g.fall = []
        for n, (e, x, y, rows, ice) in enumerate(sorted((v for v in g.layout() if any(v[0] is k for k in three)), key=lambda v: v[1])):
            g.mobs.remove(e); g.kills += 1; g.fall.append({"rows": rows, "x": x + len(rows[0]) / 2, "y": y + len(rows) / 2, "n": n, "t0": g.t - c0 + CRACK + HANG + STEP * n, "c0": g.t - c0, "from": None})
        g.fx.append(["pit", x0, x1, 0, 0])

    def cast(self, g):
        f = next((f for f in g.fx if f[0] == "pit"), None)
        if f is None: self.open(g)
        else: f[4] = 1                                           # 還開著時又按：合起來之後馬上再開一次

    def aged(self, g, f):
        if f[3] == PIT_LIFE - 1 and f[4]: g.fx.remove(f); self.open(g, 0)

    def tick(self, g):
        hold = g.holding(self.id); f = next((f for f in g.fx if f[0] == "pit"), None)
        if hold: g.cast = max(g.cast, 2)
        if hold and f is None: self.open(g)
        if f is not None and f[3] >= CRACK + HANG + STEP * 2 and f[3] <= PIT_CLOSE:
            if hold and f[4] <= 0 and g.mobs and g.mobs[0]["x"] <= f[2] + 6:      # 下一隻踏出去
                e = g.mobs[0]; _, x, y, rows, _ = next(v for v in g.layout() if v[0] is e); g.mobs.remove(e); g.kills += 1; f[4] = PIT_EVERY; g.fired = g.t; n = g.fall[-1]["n"] + 1 if g.fall else 0; w = len(rows[0]) / 2
                g.fall.append({"rows": rows, "x": (f[1] + f[2]) / 2 + (8, -8, 0)[n % 3], "y": y + len(rows) / 2, "n": n, "t0": g.t + PIT_HOP + PIT_HANG, "c0": g.t, "from": x + w})
            if hold: f[4] -= 1
            if hold or any(g.t - q["t0"] < FALL for q in g.fall): f[3] = min(f[3], PIT_CLOSE - 1); f[4] = f[4] if hold else 0
        g.fall = [q for q in g.fall if g.t - q["t0"] < FALL + 8]
        for f in g.fx:                                           # 後面的怪停在缺口的右邊
            if f[0] == "pit" and f[3] < PIT_CLOSE:
                lim = f[2]
                for e in g.mobs: e["x"] = max(e["x"], lim); lim = e["x"] + room(e["k"])

    def over(self, g):
        f = next((f for f in g.fx if f[0] == "pit"), None)
        if f is None: return 0
        _, x0, x1, c, _ = f; mid, half = (x0 + x1) / 2, (x1 - x0) / 2
        o = min(1, (c + 1) / CRACK) if c < PIT_CLOSE else max(0, 1 - (c - PIT_CLOSE + 1) / 4); a, b = round(mid - half * o), round(mid + half * o)
        for x in range(a, b + 1):                                # 地面線斷開；兩邊各往下折 1 點，看得出是斷口
            for y in range(G - 1, m.H): px(x, y, 0)
        if o > 0: px(a, G + 1, 1); px(b, G + 1, 1); px(a, G, 1); px(b, G, 1)
        for q in sorted(g.fall, key=lambda q: -q["n"]):
            rows, x, y, n = q["rows"], q["x"], q["y"], q["n"]; t = g.t - q["t0"]; side = (1, -1, 1)[n % 3]; h = len(rows)
            if t < 0:                                            # 懸空：先被彈起來 2 點，左右亂抖
                k = g.t - q["c0"] - (CRACK if q["from"] is None else 0)
                if q["from"] is not None and k < PIT_HOP:        # 從邊上踏出來：往前跳一小步
                    u = k / PIT_HOP; warp(px, rows, q["from"] + (x - q["from"]) * u, y - 5 * math.sin(math.pi * u), 1, 1, 0, True, m.H); continue
                if q["from"] is not None: k -= PIT_HOP
                up = 0 if k < 0 else 2 * math.sin(min(1, k / 5) * math.pi) + (1 if k > 5 else 0)
                warp(px, rows, x + (0 if k < 0 else (g.t + n) // 2 % 2 * 2 - 1), y - up, 1, 1, 0 if k < 2 else side * .10 * ((g.t // 2 + n) % 2 * 2 - 1), True, G if k < 0 else m.H); continue
            dy = .34 * t * t - 2.3 * t; cy = y - 1 + dy      # 輪到自己時先往上彈約 4 點，再越掉越快
            if cy - h / 2 > m.H + 1: continue
            u = min(1, max(0, t - 2) / 7); cx = x + (mid - x) * .35 * u      # 往缺口中間靠一點，不會卡在邊上
            P = {}; warp(lambda i, j, v: P.__setitem__((i, j), v), rows, cx, cy, 1 - .2 * u, 1 + .32 * u, side * .5 * u, True, m.H)
            for (i, j), v in P.items():
                if j < G or a < i < b: px(i, j, v)
            for k in (-5, 0, 5) if t > 5 else ():                # 往下掉的速度線
                top = cy - h / 2 - 3 - (k * 3 + n) % 3
                for z in range(t // 2): px(round(cx + k), round(top) - z, 1) if top - z < G - 1 and (z + g.t) % 4 else None
        for q in g.fall:                                         # 每隻掉到底，缺口冒一小團塵
            t, n = g.t - q["t0"] - 11, q["n"] % 3
            if 0 <= t < 7:
                for k in range(-3, 4): px(round(mid + (n - 1) * 9 + k * (1 + t * .5)), G - 2 - round(t * (1.3 - abs(k) * .25)), 1) if (k + t) % 2 else None
        return 0

    def take(self, g, e, c):
        rows, lift, _ = KINDS[e["k"]]; g.mobs.remove(e); g.kills += e["x"] < W; g.gone.append((rows, e["x"] + len(rows[0]) / 2, G - lift - len(rows) / 2, c))

    def step(self, g, c):
        if c == 0: g.gone = []
        for _ in range(2 if c > 30 else 1) if c < hole.GULP else (): g.march()      # 後面的怪也被吸力拖著，補得更快
        if c in hole.GRAB and g.mobs and g.mobs[0]["x"] < FRONT + 24: self.take(g, g.mobs[0], c)
        if c == hole.GULP:                       # 最後一口：由前到後連成一串
            for n, e in enumerate(g.mobs[:]):
                if e["x"] < W: self.take(g, e, c + n // 2)
                else: g.mobs.remove(e)
        g.calm()

    def mobs(self, c): return None               # 怪畫在黑洞前面，由 back() 自己畫

    def stir(self, c): u = c - hole.SUCK; return round(witch.STIR * (u / 24 + u * u / 3200)) % witch.STIR      # 攪到第幾個姿勢：一開始 24 格一圈，越來越快

    def pose(self, g, c):
        """身體不動，手帶著法杖攪動漩渦 → 舉起來往下一收，黑洞關上"""
        e = c - hole.SHUT + 6
        if c < hole.SUCK: return super().pose(g, c)
        return ("stir", self.stir(c), 0) if e < -8 else ("shut", min(3, (e + 8) // 2), 0) if e < 0 else ("shut", 4, 0) if e < 18 else ("rest", 0, 0)

    def back_art(self, put, c): hole.sky(put, c); hole.disk(put, c)

    def back(self, g, put, c):
        """由後到前：星星與沙塵 → 快被吞掉的怪 → 黑洞 → 站著的怪（一直抖） → 拖尾 → 飛起來的怪（外圍留暗邊）"""
        hole.sky(put, c); fly = []
        for rows, x, y, c0 in g.gone:
            u = max(0, (c - c0) / hole.FLY)
            if u < 1: X, Y, v = hole.path(x, y, u); fly.append((rows, X, Y, max(.12, 1 - v * .95), 5.0 * v * v, x, y, u))
        for rows, X, Y, z, a, *_ in fly:
            if z < .3: warp(put, rows, X, Y, z, z, a)
        hole.disk(put, c); g.draw_mobs(shake=c > 6)
        for *_, x, y, u in fly:
            for q in range(1, 7) if u > 0 else ():
                X, Y, _ = hole.path(x, y, max(0, u - q * .045))
                for k in (-3, 0, 3) if q < 4 else (0,):
                    if (c + q + k) % 3 and Y + k < G: put(round(X), round(Y) + k, 1)
        for rows, X, Y, z, a, *_ in fly:
            if z >= .3: warp(put, rows, X, Y, z, z, a, True)

    def front_art(self, put, c, tip):
        if c < 3: return 1, None
        for q in range(2, 9) if hole.SUCK + 3 <= c < hole.SHUT - 14 else (): x, y = witch.tip(HERO_X, G - witch.H, "stir", (self.stir(c) - q) % witch.STIR, 0); put(round(x) + 3, round(y), 1)      # 杖頭攪動的軌跡
        k = c - hole.SHUT; hole.blast(put, c); return (2 if 0 <= k < 6 else 1 if 60 <= c < hole.SHUT and c % 2 else 0), ((hole.CX, hole.CY) if 0 <= k < 2 else None)


class Roller(Move):
    """光弓：法杖化成一把光弓，拉滿後射出一支貫穿整排的光箭；上一箭還沒射出去就不重來，拉弓時不揮擊；按住時弓不收，射完直接再拉弦
    → 壓路機：從主角後面開出來，一路把怪壓成薄片，開出畫面；怪補滿之後再開回來，來回兩趟，主角在前面從頭跳舞"""
    name, kind, ult_name, runes = "光弓", "roller", "壓路機", ("ᚱᛟᚨᛞ ᚱᛟᛚᛚᛖᚱ", "road roller", "壓路機")
    frames = roller.ROLL

    def cast(self, g):
        g.cast = 0
        if g.bow is None or g.bow > bow.SHOOT + 3: g.bow, g.again = 0, False

    def tick(self, g):
        if g.arrow is not None: g.arrow = g.arrow + 1 if g.arrow < 11 else None
        if g.bow == bow.SHOOT: g.arrow = 0
        if g.bow is not None and g.bow < bow.REST: g.swing = g.t - witch.SWING_HIT - 6      # 拉弓時不揮擊
        k = g.arrow
        if k is not None and k < 6:              # 光箭飛到哪裡，碰到的怪就變白消失
            reach = min(W - 4, witch.grip(HERO_X, G - witch.H, "bow", 2, g.t)[0] + 14 + (k + 1) * bow.SPEED)
            for e in [e for e in g.mobs if e["x"] < reach]: g.hurt(e, 3, self.id, how="white")

    def over(self, g):
        c = g.bow
        if c is None: return 0
        x, y = witch.tip(HERO_X, G - witch.H, "rest", 0, 0)
        if c < 10 and not g.again or c >= bow.REST: camp.sparkle(x + 2, y + 4, c if c < 10 else c - bow.REST)      # 法杖化成光點、射完再回來（畫在弓的後面）
        bow.draw(px, c, witch.grip(HERO_X, G - witch.H, "bow", bow.pose(c), g.t), g.arrow)
        return (2, -2)[(c - bow.SHOOT) % 2] if 0 <= c - bow.SHOOT < 2 else 0

    def done(self, g):
        if g.bow == bow.SHOOT + 2 and g.holding(self.id): g.bow, g.again = 7, True      # 直接再拉弦
        elif g.bow is not None: g.bow = g.bow + 1 if g.bow + 1 < bow.LIFE else None

    def step(self, g, c):
        if c == 0: g.flat = []
        if roller.refill(c): g.march()           # 車開出去之後，怪補進來
        if roller.at(c):
            x0, left = roller.at(c); nose = x0 + (roller.CAR - 1 - roller.NOSE if left else roller.NOSE)      # 前輪壓到地面的位置
            for e in g.mobs[:]:
                w = len(KINDS[e["k"]][0][0]); lo, hi = e["x"], e["x"] + w
                if lo < W - 2 and (hi >= nose - 20 and lo < nose + 32 if left else lo <= nose + 20 and hi > nose - 32): g.mobs.remove(e); g.kills += 1; g.flat.append((KINDS[e["k"]][0], e["x"] + w / 2, c))
        g.flat = [f for f in g.flat if c - f[2] < FLAT_STAY]
        if c == self.frames - 1: g.mobs = [e for e in g.mobs if e["x"] >= W]
        g.calm()

    def mobs(self, c): return roller.at(c) is not None

    def pose(self, g, c): return "dance", witch.STEPS[c // roller.BEAT], 0

    def back(self, g, put, c):
        """由後到前：壓扁的怪 → 壓路機 → （主角，外圍留 2 點暗邊）"""
        for rows, x, c0 in g.flat:               # 幾格內壓到剩 3 點高、稍微變寬；最後幾格閃爍消失
            a = c - c0; u = min(1, (a + 1) / FLAT_SQ); h = len(rows); sx, sy = 1 + .15 * u, 1 + (3 / h - 1) * u; hw = len(rows[0]) * sx / 2
            if a > FLAT_STAY - 6 and a % 2: continue
            for q in range(int(x - hw) - 1, int(x + hw) + 2) if u == 1 else ():      # 每一片外圍留暗邊，疊在一起時分得出一片一片
                for y in range(G - 5, G): put(q, y, 0)
            warp(put, rows, x, G - h * sy / 2 - .01, sx, sy)
        if roller.at(c):
            x0, left = roller.at(c); roller.show(put, x0, c, left)
            if x0 < 70: witch.clear(put, HERO_X, G - witch.H, *self.pose(g, c)[:2], g.t, 2)

    def front_art(self, put, c, tip): roller.notes(put, c); return (1 if roller.at(c) and -roller.CAR + 6 < roller.at(c)[0] < W and c % 2 else 0), (tip if c < 2 else None)


def scuff(put, c, x, n, back=1):
    """大招時主角腳邊的塵土：從 x 往後（back＝-1 往前）散開 n 點"""
    for k in range(n): a = (c * 2 + k * 5) % 14; put(round(x - back * a), G - 1 - round((k * 7 % 5) * a / 14), 1)


def camp_info(g, kills):
    """計時器的資訊列：左上角照常；kills＝False 時不畫右上角的擊殺數（那一塊給倒數的數字）"""
    keep = [q[60:] for q in m.fb[:9]]; info(g.wifi, g.awake, g.kills)
    if not kills:
        for y in range(9): m.fb[y][60:] = keep[y]


# 計時器裡探頭的怪：（走進來的圖、轉身之後的圖）；只用站在地上、頭上放得下驚嘆號的三種
FACES = [(a, tuple(camp.flip(q) for q in a)) for a in ((b.SLIME, b.SLIME2), (b.SHROOM,), (b.STUMP,))]
for _a, _b in FACES: SHADE.update({id(v): SHADE[id(u)] for u, v in zip(_a, _b)})
camp.ui.update(mob=mob, info=camp_info, burst=ult.burst, orb=ult.orb, shift=shift, KINDS=KINDS, FACES=FACES)

MOVES = [Thorns(), Fireball(), Lightning(), Crescent(), Greatsword(), Hole(), Roller()]      # 按鍵由左到右
for _i, _mv in enumerate(MOVES): _mv.id = _i; ult.register(_mv.kind, _mv.runes[0], _mv.frames)
SKILLS, ULT_OF = [mv.name for mv in MOVES], [mv.kind for mv in MOVES]      # 小招的名稱；哪一招連按兩下就放哪種大招
ULTS = {mv.kind: mv for mv in MOVES}                                       # 大招的代號 → 那一招
FX = {mv.fx: mv for mv in MOVES if mv.fx}                                  # 打中的效果的名稱 → 是哪一招的


def play(n, keys, **kw):
    g = Game(**kw)
    return [g.step(keys.get(i, ())) for i in range(n)]


def save_gif(path, ims):
    """存成每秒 30 格的動畫"""
    ims[0].save(path, save_all=True, append_images=ims[1:], duration=[GIF[i % 3] for i in range(len(ims))], loop=0)


if __name__ == "__main__":
    here, z, todo = os.path.dirname(os.path.abspath(__file__)), 5, sys.argv[1:] or ["png", "gif", "stat"]
    font = ImageFont.truetype("C:/Windows/Fonts/msjh.ttc", 22)
    if "png" in todo:
        shots = [("沒有按鍵：每秒兩刀，一刀一隻", play(60, {})[53]), ("冰刺：怪群中間竄出一叢冰晶", play(60, {42: (0,)})[47]),
                 ("火球：炸一片", play(60, {42: (1,)})[50]), ("閃電：劈三隻（夜晚）", play(60, {45: (2,)}, stage=2)[47]),
                 ("菁英怪是寶箱，要打三下（夜晚）", play(60, {}, stage=5, first=("boss", "shroom", "ghost", "stump"))[27])]
        q = Game(); big = [q.step((3,) if i in (4, 9) else ()) for i in range(160)]
        shots += [("大招 1：特寫定格，右邊是招式名稱", big[9 + ult.T1 + 57]), ("大招 2：集氣", big[9 + ult.T2 + 16]), ("大招 3：光束砲掃過整排", big[9 + ult.T3 + 14])]
        sheet = Image.new("RGB", (2 * W * z + 60, 4 * (m.H * z + 50) + 20), (32, 34, 38)); d = ImageDraw.Draw(sheet)
        for i, (t, f) in enumerate(shots):
            x, y = 20 + i % 2 * (W * z + 20), 10 + i // 2 * (m.H * z + 50)
            d.text((x, y), t, font=font, fill=(230, 230, 230)); sheet.paste(m.image(f, z).convert("RGB"), (x, y + 34))
        sheet.save(os.path.join(here, "idle.png"))
        z2 = Image.new("RGB", (4 * 330, 2 * 300), (32, 34, 38))                   # 怪物放大圖
        for i, r in enumerate(x for v in b.ALL.values() for x in v):
            m.clear(); spr(1, 1, r); z2.paste(m.image(m.fb, 11 if len(r) > 20 else 14).crop((0, 0, 320, 290)).convert("RGB"), (i % 4 * 330, i // 4 * 300))
        z2.save(os.path.join(here, "mobs.png"))
    if "gif" in todo:
        k = {75: (0,), 112: (1,), 150: (2,), 187: (3,), 210: (4,), 250: (5,), 300: (6,), 340: (1,), 346: (1,)}      # 七招各一下，再連按兩下火球，放隕石
        q, g = Game(kills=84), []; q.since = -STAY      # 從第 84 隻開始（當作已經待滿一分鐘），示範打到 100 隻時換場景
        for i in range(770): g.append(m.image(q.step(k.get(i, ())), 6))
        save_gif(os.path.join(here, "idle.gif"), g)
    if "ult" in todo:                            # 每種大招各一段動畫，另外各出一張逐格檢查圖
        for skill, kind in enumerate(ULT_OF):
            q = Game(stage=6); fr = [q.step((skill,) if i in (3, 8) else ()) for i in range(8 + ult.total(kind) + 60)]
            save_gif(os.path.join(here, f"ult_{kind}.gif"), [m.image(f, 6) for f in fr])
            pick = [9 + ult.T1 + 45, 9 + ult.T2 + 15] + [9 + ult.T3 + c for c in range(0, ult.EFFECT[kind], max(1, ult.EFFECT[kind] // 12))][:13] + [9 + ult.total(kind) + 18, 9 + ult.total(kind) + 54]
            sheet = Image.new("RGB", (5 * 390, -(-len(pick) // 5) * 174), (32, 34, 38))
            for i, n in enumerate(pick): sheet.paste(m.image(fr[min(n, len(fr) - 1)], 3).convert("RGB"), (i % 5 * 390, i // 5 * 174))
            sheet.save(os.path.join(os.environ.get("OUT", here), f"check_{kind}.png"))
    if "stat" in todo:
        for name, gap in (("不按鍵", 0), ("每秒 2 鍵", 15), ("每秒 5 鍵", 6), ("每秒 10 鍵", 3)):
            q, seen = Game(), []; q.show = False
            for i in range(900):
                q.step((q.rnd.randrange(len(SKILLS)),) if gap and i % gap == 0 else ()); seen.append(sum(e["x"] < W - 4 for e in q.mobs))
            print(f"{name}：每秒砍倒 {q.kills/30:.1f} 隻，畫面上平均 {sum(seen)/900:.1f} 隻，全空的時間 {seen.count(0)/9:.0f}%，大招 {q.ults} 次／30 秒")
    if "hero" in todo:                           # 小人的動作表
        z4, cw, chh = 3, 78, 50; sheet = Image.new("RGB", (11 * cw * z4 + 90, 4 * chh * z4), (32, 34, 38)); d = ImageDraw.Draw(sheet)
        for r, (name, ps) in enumerate((("走路", [("rest", 0, 0), ("rest", 0, 6), ("rest", 0, 12), ("rest", 0, 18)]), ("放招舉杖", [("cast", 0), ("raise", 0), ("charge", 0)]), ("劈", [("v", i) for i in range(len(witch.POSES["v"]))]), ("側揮", [("h", i) for i in range(len(witch.POSES["h"]))]))):
            d.text((8, r * chh * z4 + 70), name, font=font, fill=(230, 230, 230))
            for c, (n, i, *tt) in enumerate(ps):
                m.clear(); box(0, chh - 3, cw, 1); hit = witch.SWING_HIT if n in ("v", "h") and i == witch.SWING[witch.SWING_HIT] else -1
                witch.trail(px, 6, chh - 3 - witch.H, n, hit); witch.paint(px, 6, chh - 3 - witch.H, n, i, *tt); witch.trail(px, 6, chh - 3 - witch.H, n, hit, True)
                sheet.paste(m.image(m.fb, z4).crop((0, 0, cw * z4 - 4, chh * z4 - 4)).convert("RGB"), (90 + c * cw * z4, r * chh * z4))
        sheet.save(os.path.join(here, "hero.png"))
    if "stage" in todo:                          # 十二種場景的對照圖與輪播
        z5 = 3; sheet = Image.new("RGB", (3 * (W * z5 + 12) + 12, 4 * (m.H * z5 + 34) + 8), (32, 34, 38)); d = ImageDraw.Draw(sheet); roll = []
        for n in range(12):
            q = Game(stage=n); q.s = 40.0; frames = [q.step() for _ in range(39)]
            place, time = stage.combo(n); r, c = stage.PLACES.index(place), stage.TIMES.index(time)
            x, y = 12 + c * (W * z5 + 12), 6 + r * (m.H * z5 + 34)
            d.text((x, y), f"{n + 1}. {stage.label(n)}", font=font, fill=(230, 230, 230)); sheet.paste(m.image(frames[20], z5).convert("RGB"), (x, y + 28))
            roll += [m.image(f, 6) for f in frames]
        sheet.save(os.path.join(here, "stages.png")); save_gif(os.path.join(here, "stages.gif"), roll)
    if "skill" in todo:                          # 小招一覽
        z6 = 4; sheet = Image.new("RGB", (4 * (W * z6 + 8) + 8, len(SKILLS) * (m.H * z6 + 34) + 6), (32, 34, 38)); d = ImageDraw.Draw(sheet)
        for r, name in enumerate(SKILLS):
            q = Game(stage=6); fr = [q.step((r,) if i == 30 else ()) for i in range(60)]
            for c, n in enumerate((32, 35, 39, 44)):
                x, y = 8 + c * (W * z6 + 8), 4 + r * (m.H * z6 + 34); d.text((x, y), f"最下排第 {r + 2} 顆：{name}（按下後第 {n - 30} 格）", font=font, fill=(230, 230, 230)); sheet.paste(m.image(fr[n], z6).convert("RGB"), (x, y + 28))
        sheet.save(os.path.join(here, "skills.png"))
