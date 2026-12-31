#!/usr/bin/env python3
"""逐點比對三個版本的畫面：原版示意程式（game/）、改過的示意程式（tools/game_ref.py）、C（esp32/main/game.c）。
用法: python3 tools/game_check.py <game_test 執行檔> [情境名稱...]      由 tools/test_game.sh 呼叫；不給名稱就全部跑
      python3 tools/game_check.py stat                               只比「改過的」與原版的遠景，取很多個位置統計
      python3 tools/game_check.py scripts <資料夾>                   把幾個有代表性的情境寫成劇本檔（數指令用）
C 與改過的示意程式有任何一點不同就算失敗；改過的與原版的差異只列出來。
全部情境都跑的時候，另外統計實際畫到了什麼（兩種揮法與殘影、每種大招與閃光、六種圖示、換場景、右上角擊殺數的位數、怪物右下角的網點、每種小招各自打到怪、名稱捲動與不捲動、連按兩下的各種間隔…），少一樣也算失敗。
招式有幾種、每種大招的名稱與長度、哪些名稱要捲動、哪一招打到怪、閃光有幾個位置，都從示意程式的招式表（idle.MOVES）與產生出來的 game_data.h 讀，加了新招不必改這裡；
只有「某一招特有的分支有沒有跑到」（冰刺的波及範圍、大劍的重來與震動、劍雨的劍）是各招自己的統計，新招若有這種分支要在 run() 裡各加一筆。
情境的按鍵大多是寫死的編號（例如 3＝月牙波、4＝大劍劈砍）；新招加在最後面就不必動。"""
import math, multiprocessing, os, random, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import game_ref                                           # noqa: E402
import camp, greatsword, icicle, idle, mobs, smoke, stage, swords, ult, wave      # noqa: E402
from tempo import FPS, K, beat                             # noqa: E402

W, H = 128, 56
MOBS = {"數": False, "有網點的怪": 0, "被打中整隻亮的怪": 0}      # 統計用：示意程式每畫一隻整隻在畫面內的怪就記一次（只在「數」打開時）
DRAW_MOB = idle.mob


def count_mob(x, y, rows, flash=False):
    if MOBS["數"] and 0 <= int(x) and int(x) + len(rows[0]) <= W: MOBS["被打中整隻亮的怪" if flash else "有網點的怪"] += 1
    return DRAW_MOB(x, y, rows, flash)


idle.mob = count_mob
CLEARS = {"主角周圍清掉背景": 0, "怪物周圍清掉背景": 0}        # 加寬的暗邊真的把背景的亮點塗暗了幾次（主角算格數、怪物算隻次）
CLEAR_MOB, CLEAR_HERO = idle.clear, idle.witch.clear


def lit(): return sum(map(sum, idle.m.fb))


def count_clear(key, fn):
    def wrapped(*a):
        if not MOBS["數"]: return fn(*a)
        n = lit(); fn(*a); CLEARS[key] += lit() < n
    return wrapped


idle.clear, idle.witch.clear = count_clear("怪物周圍清掉背景", CLEAR_MOB), count_clear("主角周圍清掉背景", CLEAR_HERO)
SITS, SIT = [], idle.witch.sit                          # 這一格（改過的那一份）畫的坐姿：頭點到哪裡，None＝醒著


def count_sit(px, x, foot, nod=None, dy=0):
    if MOBS["數"]: SITS.append(nod)
    return SIT(px, x, foot, nod, dy)


idle.witch.sit = count_sit
SPRITE = {id(rows): name for name, rows in (*((f"{k}{i}", rows) for k, v in (("slime", (mobs.SLIME, mobs.SLIME2)), ("shroom", (mobs.SHROOM,)), ("stump", (mobs.STUMP,)), ("ghost", mobs.GHOST), ("boss", mobs.CHEST)) for i, rows in enumerate(v)),)}
I_BOW = next(mv.id for mv in idle.MOVES if isinstance(mv, idle.Roller))


def g_kind(g): return idle.ULT_OF.index(g.kind)            # 正在放的大招是第幾招的


NAME = {type(mv): mv.name for mv in idle.MOVES}            # 各招的名稱（用類別找，不寫死編號）
LONG = {k for k, r in ult.RUNES.items() if len(r) * (ult.RW + 2) - 2 > 122}      # 名稱太長、要捲動的大招
SPOTS = int(re.search(r"#define GD_BURST_SPOTS (\d+)", open(os.path.join(os.path.dirname(HERE), "esp32", "main", "game_data.h"), encoding="utf-8").read()).group(1))      # 閃光有幾個不同的（大招、位置）
FLASHES, NOW = [], [None]                                 # 這一格（改過的那一份）畫了哪些閃光；正在畫大招的是哪一個 Game
BURST, DRAW_ULT = ult.burst, idle.Game.draw_ult


def count_burst(put, cx, cy):
    g = NOW[0]
    if MOBS["數"] and g is not None: FLASHES.append(("" if g.ult < ult.T1 else g.kind, (int(cx), int(cy))))      # 觸發時的閃光不分哪種大招
    return BURST(put, cx, cy)


def draw_ult(self):
    NOW[0] = self
    try: return DRAW_ULT(self)
    finally: NOW[0] = None


ult.burst, idle.Game.draw_ult = count_burst, draw_ult
HITS = []                                                 # 這一格（改過的那一份）小招的每次扣血：（哪一招的名稱、哪隻怪、火球是哪一顆）
HURT = idle.Game.hurt


def count_hurt(self, e, n, by=None, how=None):
    """哪一招打到怪：示意程式扣血時會說是哪一個小招打的（by＝招式的編號）"""
    if MOBS["數"] and by is not None:
        mv = idle.MOVES[by]; HITS.append((mv.name, e, sys._getframe(1).f_locals.get("v") if isinstance(mv, idle.Fireball) else None))
    return HURT(self, e, n, by, how)


idle.Game.hurt = count_hurt


def presses(n, gap, seed, start=0):
    """每 gap 格隨機按一顆小招；間隔比連按兩下的時限長的話，偶爾 5 格後再按一次同一顆（放大招）"""
    r = random.Random(seed); out = {}
    for i in range(start, n, gap):
        out[i] = (r.randrange(len(idle.SKILLS)),)
        if gap > idle.DOUBLE and r.random() < .15: out[i + 5] = out[i]
    return out


def hold(*spans):
    """按住：每段 (第幾招, 第幾格按下, 第幾格放開) → {第幾格: 那一格的按下與放開}"""
    out = {}
    for skill, a, b in spans: out[a] = out.get(a, ()) + ("ghijklm"[skill],); out[b] = out.get(b, ()) + ("rstuvwx"[skill],)
    return out


def events(keys):
    """把一格的按鍵拆成 game_key()、game_release() 的順序：（這一格要給 step() 的按下, 要馬上放開的, 處理完按下才算放開的）；規則同 game.c 的 game_release()"""
    down, now_up, late = [], [], set()
    for k in keys:
        for kind, n in (("d", k), ("u", k)) if isinstance(k, int) else (("d", "ghijklm".index(k)),) if k in "ghijklm" else (("u", "rstuvwx".index(k)),):
            if kind == "d": down.append(n); late.discard(n)
            elif n in down: late.add(n)
            else: now_up.append(n)
    return tuple(down), now_up, late


POSED = set()                                              # 這一格畫了主角的哪些姿勢


def watch_pose(old):
    def pose(self): q = old(self); POSED.add(q); return q
    return pose


idle.Game.pose = watch_pose(idle.Game.pose)


def twice(skill, at=30, gap=6): return {at: (skill,), at + gap: (skill,)}


TICK = 33333                                              # 一格大約幾微秒


def timer_plan(n, events, jumps=()):
    """n 格；events＝{第幾格: 計時器的鍵}、jumps＝{第幾格: 離上一格幾微秒}（切到別的頁再回來）"""
    j = dict(jumps); return [[(), None, events.get(i, ""), j.get(i, TICK)] for i in range(n)]


def tap(k, at, n=3):
    """按一下再放開。k＝U、M、D"""
    return {at: k, at + n: {"U": "V", "M": "N", "D": "E"}[k]}


def timer_scenarios():
    """計時器。進去之後第 WAVE + BUILD = 126 格才開始理會按鍵"""
    out = []; into = 20 + camp.WAVE + camp.BUILD + 5
    ev = {**tap("M", 20), **tap("U", into + 10), **tap("U", into + 20), **{into + 40: "D", into + 40 + 120: "E"}, **tap("M", into + 200)}      # 設成 1 分鐘，從頭數到完、自動收場
    out.append(("計時器：10 加到 12、按住減到 1 分鐘、倒數完、時間到放著等自動收場、回去打怪", timer_plan(into + 200 + 62 * FPS + 32 * FPS + 200, ev), 0, 0))
    for n in range(12):                                   # 每個場景各一次：進來、設定、倒數、暫停、加時間、再繼續、長按停止；進來的鍵輪流用
        e = into + 30; ev = {**tap("MUD"[n % 3], 20), **tap("M", e), **tap("M", e + 60 + n), **tap("U", e + 80 + n), **tap("D", e + 100 + n), **tap("M", e + 130), **{e + 150: "M", e + 200: "N"}}
        out.append((f"計時器：場景 {n + 1}（{stage.NAMES[stage.combo(n)[0]]}・{stage.NAMES[stage.combo(n)[1]]}）設定、倒數、暫停、長按停止", timer_plan(e + 320, ev), n, 5 * n))
    ev = {**tap("U", 20), into + 10: "U", into + 10 + 380: "V", **tap("M", into + 400), into + 420: "D", into + 500: "E", **tap("D", into + 1100), **tap("M", into + 1130)}
    out.append(("計時器：按住加到 99 分鐘、倒數中按住減、時間到前切到別的頁、回來按鍵離開", timer_plan(into + 1400, ev, {into + 1000: 3600 * 10 ** 6, into + 1050: 40 * 60 * 10 ** 6, into + 1090: 20 * 60 * 10 ** 6}), 7, 0))
    go = into + 13; ev = {**tap("M", 20), **tap("M", into + 10), go + 10: "Q", **{go + 190 + 100 * i: "P" for i in range(6)}, **tap("M", go + 900)}      # 倒數第 900 格第一次探頭，之後每 3600 格一次：用 P、Q 跳過中間
    assert camp.PEEK_AT == 900 and camp.PEEK == 3600; out.append(("計時器：打瞌睡很久，三種怪輪流探頭各兩次", timer_plan(go + 1000, ev), 4, 0))
    calls = timer_plan(900, {**tap("M", 60), 400: "D", 460: "E", 560: "M", 600: "N"}); calls[30][0] = (1, 4); calls[40][0] = (0, 5); calls[50][0] = (3,); calls[53][0] = (6,); calls[200][0] = (2, 2, 2)
    out.append(("計時器：小招飛到一半、大劍劈到一半、地面開著、正在拉弓時進來；裡面按招式鍵沒有反應；回到打怪時都沒有留下來", calls, 2, 0))
    calls = timer_plan(900, {**tap("U", 60), 600: "M", 640: "N"})
    for i in (20, 25): calls[i][0] = (1,)
    out.append(("計時器：放大招（隕石）時按，等大招放完才進", calls, 9, 0))
    calls = timer_plan(700, {**tap("M", 290), 500: "M", 540: "N"})
    for i in (20, 25): calls[i][0] = (1,)
    out.append(("計時器：隕石的餘火還在燒時進來", calls, 1, 0))
    out.append(("計時器：換場換到一半時進來", timer_plan(2150, {**tap("M", 1815), 1980: "M", 2020: "N"}), 3, 86))
    s1 = into + 100; ev = {**tap("U", 20), into: "D", into + 60: "E", **tap("M", s1), s1 + 20: "Q", **tap("U", s1 + 30), **tap("U", s1 + 40), **tap("D", s1 + 105), **tap("M", s1 + 220), **tap("D", s1 + 235), **tap("U", s1 + 250), **tap("M", s1 + 265)}
    out.append(("計時器：1 分鐘加到 3 分鐘（火勢照新的總長算）、剩不到 1 分鐘減不動、最後 5 秒不探頭、暫停時加減", timer_plan(s1 + 330, ev, {s1 + 60: 70 * 10 ** 6, s1 + 100: 58 * 10 ** 6, s1 + 120: 42 * 10 ** 6}), 8, 0))
    ev = {**tap("M", 20), **tap("M", into + 10), into + 40: "M", **tap("U", into + 90, 60)}
    out.append(("計時器：按住主鍵時切到別的頁一小段，沒放開就算長按；進來的鍵一直按著不算", timer_plan(into + 300, {20: "M", 20 + 160: "N", **{k: v for k, v in ev.items() if k > 30}}, {into + 50: 5 * 10 ** 6}), 11, 0))
    for name, ev in (("一直按到設定時間", {30: "M", 230: "N"}), ("按一下就放開", {30: "M", 60: "N"}), ("快到設定時間才按，滿 1 秒", {138: "M", 190: "N"}), ("快到設定時間才按，不到 1 秒就放開（變成開始倒數）", {138: "M", 155: "N", 260: "M", 300: "N"}), ("按住增加", {30: "U", 200: "V"})):
        out.append((f"計時器：開場時按主鍵——{name}", timer_plan(380, {**tap("M", 20), **ev}), 6, 0))
    for seed in range(4):                                 # 亂按：三顆鍵、招式鍵、忽長忽短的間隔（偶爾跳很久）
        r = random.Random(900 + seed); down = set(); calls = []
        for i in range(2500):
            ev = ""
            if r.random() < (.12, .05, .3, .02)[seed]:
                k = r.choice("UMD"); ev = {"U": "V", "M": "N", "D": "E"}[k] if k in down else k; down ^= {k}
            if r.random() < .002: ev += "P"
            calls.append([(r.randrange(len(idle.SKILLS)),) * r.choice((1, 1, 1, 1, 2)) if r.random() < .1 else (), (r.randrange(3), r.randrange(2)) if r.random() < .01 else None, ev, r.choice((60, 300, 900)) * 10 ** 6 if r.random() < .004 else r.randrange(30000, 38000)])
        out.append((f"計時器：亂按 {seed + 1}", calls, 3 * seed + 1, 97 * seed))
    return out


def scenarios():
    """（名稱、每次呼叫（＝一格）的 [按了哪些鍵[, (WiFi, 持續喚醒)[, 計時器的鍵[, 離上一格幾微秒]]]]、起始場景、已打倒隻數[、地面已經捲了多遠]）。第二項＝從這次呼叫起左上角的圖示換成這個狀態，None＝不換；
    「按了哪些鍵」裡的數字＝按一下就放開；字母＝按下不放（g–m）、放開（r–x），用 hold() 產生。計時器的鍵是一串字母，見 game_test.c；沒寫隔多久就是 TICK。
    時間都以格計，每秒 FPS 格"""
    def plain(n, keys): return [[keys.get(i, ())] for i in range(n)]
    lead, half_min = 40, 30 * FPS                              # twice() 按完要幾格、30 秒有幾格
    out = [("不按鍵 30 秒", plain(half_min, {}), 0, 0)]
    for skill, name in enumerate(idle.ULT_OF):              # 每種大招各放一次：同一顆連按兩下
        out.append((f"大招：{idle.ULTS[name].ult_name}", plain(lead + ult.total(name) + 135, twice(skill)), (10, 5, 7, 0, 2, 4, 8, 1)[skill % 8], 0))
    I = {type(mv).__name__: mv.id for mv in idle.MOVES}     # 各招的編號（＝第幾顆鍵）
    sword, pit, bow_ = I["Greatsword"], I["Hole"], I["Roller"]; D = idle.DOUBLE; tail = max(ult.total(k) for k in idle.ULT_OF) + 60
    keys = {30: (1,), 30 + D + 1: (1,), 60: (3,), 63: (1,), 66: (3,), 69: (1,), 100: (2,), 100 + D + 1: (2,), 100 + 2 * D + 1: (2,), 150: (3,), 160: (3, 3)}      # 隔 9 格不算、中間夾別顆不算、隔 9 格再隔 8 格才放；大招期間再按沒有反應
    out.append(("連按兩下：差一格不算、夾了別顆不算、剛好 8 格放大招、大招期間再按沒有反應", plain(130 + tail, keys), 5, 0))
    out.append(("連按兩下：同一格收到兩下", plain(40 + tail, {30: (3, 3)}), 8, 0))
    chop = {30: (sword,), 33: (1,), 36: (sword,), 60: (sword,), 70: (sword,), 120: (sword,), 123: (0,), 126: (0,)}      # 中間夾別顆才不會放大招；劈到一半時連按兩下別顆，放暴風雪
    out.append(("大劍劈砍：還沒劈到底再按（不重來）、劈完再按（重來）、劈到一半放大招", plain(130 + tail, chop), 6, 0))
    for st in (1, 6, 8): out.append((f"地面打開（場景 {st + 1}）：單放、還開著時再按（合起來再開一次）、中間夾火球與閃電、打開時放大招", plain(330 + tail, {30: (pit,), 45: (pit,), 130: (pit,), 134: (1,), 139: (2,), 200: (pit,), 230: (pit,), 236: (0,), 262: (pit,), 280: (pit,), 330: (pit,), 333: (0,), 336: (0,)}), st, 0))
    for st in (0, 5, 11): out.append((f"光弓（場景 {st + 1}）：還沒射就再按（不重來）、射完馬上再按（重來）、拉弓時按別招、拉弓時放大招", plain(290 + tail, {30: (bow_,), 41: (bow_,), 53: (bow_,), 110: (bow_,), 114: (sword,), 118: (1,), 160: (bow_,), 172: (0,), 220: (3,), 224: (bow_,), 270: (bow_,), 278: (2,), 281: (2,)}), st, 0))
    r = random.Random(77); out.append(("地面打開與光弓輪流放 60 秒（各種怪與寶箱）", plain(60 * FPS, {i: (r.choice((pit, pit, bow_)),) for i in range(20, 60 * FPS, 41)}), 3, 0))
    for skill, st in ((pit, 7), (bow_, 10)): out.append((f"大招：{idle.MOVES[skill].ult_name}連續放四次（輪到寶箱）", plain(4 * (ult.total(idle.ULT_OF[skill]) + 50), {i * (ult.total(idle.ULT_OF[skill]) + 50) + k: (skill,) for i in range(4) for k in (20, 25)}), st, 30))
    # 按住連發：每招各按住 6 秒再放開，之後點一下、短按（不到 8 格）、再按住一段；大的亂數種子不同，落點與怪的順序不同
    for mv in idle.MOVES: out.append((f"按住連發：{mv.name}", plain(560, {**hold((mv.id, 30, 210), (mv.id, 300, 306), (mv.id, 340, 470)), 260: (mv.id,)}), 2 * mv.id % 12, 7 * mv.id))
    out.append(("按住連發：地面打開 40 秒（各種怪與寶箱都自己踏出去過）", plain(1300, hold((pit, 20, 1220))), 4, 20))
    out.append(("按住連發：同時按住兩顆與三顆、先後放開", plain(900, hold((0, 30, 200), (1, 45, 160), (2, 250, 420), (bow_, 262, 380), (sword, 500, 640), (3, 512, 700), (pit, 720, 840), (0, 730, 800))), 7, 0))
    out.append(("按住連發：同一格按下火球、閃電、月牙波，換三種先後", plain(1500, {**hold((1, 20, 470), (3, 20, 470), (2, 20, 470)), 500: ("j", "h", "i"), 950: ("u", "s", "t"), 980: ("i", "j", "h"), 1440: ("u", "s", "t")}), 6, 0))
    out.append(("按住連發：地面打開配光弓與大劍（怪被清光，缺口要一直開著等）", plain(1200, hold((pit, 20, 1100), (bow_, 60, 500), (3, 61, 500), (1, 62, 500), (bow_, 560, 1000), (sword, 561, 1000), (2, 562, 1000))), 1, 0))
    out.append(("按住連發：火球與月牙波一起按住 40 秒（同時在飛的最多；輪到寶箱）", plain(1300, hold((1, 20, 1220), (3, 24, 1220))), 4, 20))
    # 月牙波兩刀輪流：隔 23、24、25 格；一放就放開、按著 5 格才放開；大招與計時器之後
    tap_ = {30: (3,), 53: (3,), 77: (3,), 102: (3,), **hold((3, 150, 155), (3, 170, 175), (3, 184, 194), (3, 230, 260), (3, 268, 271)), 320: (3,), 344: (3,), 367: (3,)}      # 320 是下劈，隔 24 格還是下劈、再隔 23 格才換上撈
    for st in (2, 9): out.append((f"月牙波（場景 {st + 1}）：兩刀輪流的時限、放開的早晚", plain(420, tap_), st, 0))
    out.append(("月牙波：揮出去還沒離手就按別招、放大招", plain(480, {30: (3,), 31: (1,), 60: (3,), 62: (sword,), 90: (3,), 91: (0,), 130: (3,), 132: (2,), 160: (3,), 161: (1,), 163: (1,)}), 5, 0))
    calls = timer_plan(900, {**tap("M", 63), 400: "M", 440: "N"})
    for i, k in {40: (3,), 61: (3,), 500: (3,), 512: (3,)}.items(): calls[i][0] = k
    out.append(("月牙波與閃電：剛揮就進計時器，回來再放", calls, 8, 0))
    bolt = {30: (2,), 70: (2,), 71: (3,), 100: (2,), 102: (0,), 140: (2,), 142: (pit,), 175: (2,), 176: (bow_,), 230: (2,), 233: (1,), 270: (2,), 281: (2,), 292: (2,), 330: (2,), 331: (sword,), 333: (sword,)}      # 還沒劈下來（前 3 格）就按別的；最後一次放大招，那一道不劈
    for st in (4, 10): out.append((f"閃電（場景 {st + 1}）：點地還沒劈就按別招、連點、放大招", plain(880, bolt), st, 0))
    out.append(("閃電：按住時配別招（旋轉中換手勢）", plain(900, hold((2, 30, 400), (1, 60, 130), (3, 150, 220), (0, 240, 280), (pit, 300, 380), (3, 450, 700), (2, 500, 600), (bow_, 620, 760), (2, 640, 800))), 6, 0))
    out.append(("按住連發：第二下按住（放大招，放完不會自己連發）、大招期間放開再按住", plain(560, hold((1, 30, 33), (1, 36, 300), (3, 100, 120), (3, 130, 420), (2, 440, 520))), 9, 0))
    out.append(("按住連發：按住一招時連按兩下別招（放大招）、放完還按著也不連發", plain(520, {**hold((bow_, 30, 480)), 90: (2,), 95: (2,)}), 1, 0))
    out.append(("按住連發：按下和放開落在同一格、放開和按下落在同一格", plain(520, {30: ("h", "s"), 60: ("j",), 80: ("u", "j"), 120: ("u",), 230: ("g", "r", "i"), 260: ("t",), 300: ("m",), 340: ("x", "m", "x"), 370: ("g", "r", "i", "g"), 402: ("r", "t"), 440: ("l", "w", "l"), 460: ("w",)}), 5, 0))
    calls = timer_plan(1100, {**tap("M", 90), 500: "M", 540: "N"})
    for i, k in hold((1, 40, 300), (4, 60, 700), (0, 750, 900)).items(): calls[i][0] = k
    out.append(("按住連發：按著進計時器（清掉）、在裡面放開、回來要重新按", calls, 8, 0))
    for seed in range(4):                                 # 亂按亂放：最多七顆同時按著，有時快速點放
        r = random.Random(40 + seed); down = set(); keys = {}
        for i in range(10, 1500):
            for k in range(7):
                if r.random() < (.01, .03, .08, .02)[seed]:
                    if k in down: down.discard(k); keys[i] = keys.get(i, ()) + ("rstuvwx"[k],)
                    elif r.random() < .3: keys[i] = keys.get(i, ()) + (k,)
                    else: down.add(k); keys[i] = keys.get(i, ()) + ("ghijklm"[k],)
        out.append((f"按住連發：亂按亂放 {seed + 1}", plain(1500, keys), 3 * seed, 60 * seed))
    out.append(("冰刺：怪多怪少時各放幾次，中間夾大劍與火球", plain(480, {30: (0,), 90: (0,), 94: (4,), 120: (0,), 150: (0,), 210: (1,), 225: (0,), 375: (0,), 378: (1,)}), 9, 0))
    out.append(("同一格按好幾顆，最後一顆幾格後再按一次放大招", plain(170 + tail, {45: (4, 0, 3, 1), 75: (1, 4, 1), 120: (0, 4, 3, 5, 6), 165: (6, 5, 4, 3, 2, 1, 0), 170: (0, 1, 2)}), 11, 30))
    out.append(("大招：暴風雪（晚 5 格觸發，高舉的杖頭在另一個位置）", plain(lead + 5 + ult.total("blizzard") + 135, twice(0, at=35)), 10, 0))
    for per, gap in ((2, 15), (5, 6), (10, 3)): out.append((f"每秒 {per} 鍵 30 秒", plain(half_min, presses(half_min, gap, 100 + gap)), 0, 0))
    out.append(("換場景：不按鍵，早就超過 100 隻，待滿一分鐘才換", plain(1870, {}), 0, 84))
    # 右上角的擊殺數：從快要多一位數的地方起跑。第 100、1000、10000… 隻同時也是換場景（每 100 隻換一次）；最後兩段是 32 位元裝得下的最大位數
    for kills, st, n, gap in ((0, 1, 240, 0), (6, 2, 300, 0), (96, 5, 450, 15), (995, 0, 450, 0), (9994, 3, 450, 15), (99996, 6, 360, 0),
                              (999997, 7, 300, 6), (9999995, 4, 300, 0), (99999996, 9, 300, 15), (999999994, 10, 360, 0), (4294967000, 11, 360, 15)):
        out.append((f"擊殺數：從第 {kills} 隻起" + (f"，每秒 {FPS // gap} 鍵" if gap else "，不按鍵"), plain(n, presses(n, gap, 300 + st, 3) if gap else {}), st, kills))
    out.append(("換場景：一直按住月牙波，待滿一分鐘換場，換到一半放大招", plain(2140, {**hold((3, 1500, 1790)), 1806: (1,), 1811: (1,)}), 3, 95))
    for n in range(12): out.append((f"場景 {n + 1}（{stage.NAMES[stage.combo(n)[0]]}・{stage.NAMES[stage.combo(n)[1]]}）每秒 2 鍵 15 秒", plain(15 * FPS, presses(15 * FPS, 15, 50 + n, 5)), n, 0))
    out.append(("不按鍵 2 分鐘（跨過第 100、200 隻）", plain(120 * FPS, {}), 0, 0))
    out.append(("白天的雲飄過太陽前面（不按鍵 2 分鐘，那時正好是城鎮白天）", plain(120 * FPS, {}), 2, 0))
    out.append(("每秒 4 鍵 60 秒", plain(60 * FPS, presses(60 * FPS, 7, 11)), 1, 0))
    for n, far in ((0, 400000), (1, 2 ** 31 + 12345), (2, 30000000000), (3, 20000000000), (4, 2 ** 34 - 40), (9, 77777777)):      # 一天約捲 150 萬點
        out.append((f"場景 {n + 1} 跑了很久之後（地面已經捲了 {far} 點）每秒 5 鍵 10 秒", plain(10 * FPS, presses(10 * FPS, 6, 70 + n)), n, 0, far))
    r = random.Random(5); odd = [[tuple(r.randrange(len(idle.SKILLS)) for _ in range(r.choice((1, 1, 1, 2, 3)))) if r.random() < .2 else ()] for _ in range(1500)]
    out.append(("亂按：間隔不固定，有時同一格好幾顆", odd, 4, 0))
    for w in range(len(idle.WIFI)):                         # 左上角的圖示：六種狀態各跑一段（含放一次大招，大招時不顯示），再加一段輪流切換
        for a in range(len(idle.AWAKE)):
            calls = plain(390, twice(3)); calls[0].append((w, a)); out.append((f"圖示：WiFi {('沒連上', '弱', '強')[w]}、持續喚醒{('關', '開')[a]}", calls, 3 * w + a, 0))
    calls = plain(half_min, presses(half_min, 15, 9))
    for i in range(0, half_min, 7): calls[i].append((i // 7 % 3, i // 7 // 3 % 2))
    out.append(("圖示：每 7 格換一種狀態，每秒 2 鍵 30 秒", calls, 0, 0))
    r = random.Random(8); calls = [[()] + ([(r.randrange(3), r.randrange(2))] if r.random() < .15 else []) for _ in range(500)]
    out.append(("圖示：隨機換狀態", calls, 6, 0))
    return out + timer_scenarios()


def full(calls):
    """把省略的欄位補齊，時間換成開機後的微秒"""
    us = 10 ** 6
    for keys, ic, ev, gap in ((*c, *(None, "", TICK)[len(c) - 1:]) for c in calls): us += gap; yield keys, ic, ev, us


def script(calls, st, kills, far=0):
    """game_test 讀的劇本檔"""
    return f"3 {st} {kills} {far}\n" + "".join(f"{us} {''.join(map(str, keys)) + ('abcdef'[ic[0] * 2 + ic[1]] if ic else '') + ev or '.'}\n" for keys, ic, ev, us in full(calls))


def run(arg):
    exe, (name, calls, st, kills, *far) = arg; far = far[0] if far else 0
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f: f.write(script(calls, st, kills, far))
    c = subprocess.run([exe, f.name], capture_output=True); os.unlink(f.name)
    if c.returncode or len(c.stdout) != 1024 * len(calls): return name, f"C 程式失敗（{c.returncode}）：{c.stderr.decode(errors='replace')[-400:]}"
    games = [idle.Game(stage=st, kills=kills), idle.Game(stage=st, kills=kills)]      # 原版、改過的
    for g in games: g.s = float(far)
    last, steps = [None, None], 0
    bad_c = bad_c0 = bad_ref = frames_ref = 0; where = None
    seen = {"天氣": set(), "雲擋住太陽的光芒": 0, "劈": 0, "劈的白痕": 0, "側揮": 0, "側揮的白痕": 0, "換場景": 0, "走路": set(), "揮擊的姿勢": set(), "大招": set(), "閃光": set(), "圖示": set(), "擊殺數的位數": set()}      # 實際畫到了什麼（看改過的那一份）
    MOBS.update({"數": False, "有網點的怪": 0, "被打中整隻亮的怪": 0}); CLEARS.update({k: 0 for k in CLEARS})
    seen.update({"城鎮的畫面": 0, "特寫全圖": 0, "特寫收成橫幅途中": 0})
    seen.update({"打到怪的小招": set(), "火球穿過第一隻": 0, "火球爆炸打到怪": 0, "身體的姿勢": set(), "冰錐": set(), "冰刺的每一格": set(), "爆炸的每一格": set(), "爆炸的位置": set(), "光箭與弓": set(), "月牙散掉的每一格": set(), "月牙波的白痕": set(), "月牙飛到哪裡": set(), "閃電點地的塵": set(), "法杖轉到哪裡": set(), "還沒劈就被大招清掉": 0, "自己踏進缺口的怪": set(), "同時連發幾招": set(), "還沒處理就放開": 0, "冰刺打到怪": 0, "冰刺時畫面上有怪沒被波及": 0, "大劍劈砍的畫面震動": 0, "大劍還沒劈到底再按（不重來）": 0, "大劍劈完再按（重來）": 0,
                 "名稱捲動的大招": set(), "名稱不捲的大招": set(), "連按兩下的間隔": set(), "隔 9 格沒放": 0, "夾了別顆沒放": 0, "大招期間按鍵沒反應": 0, "掉下去的怪": set(), "地面再開一次": 0, "地面開著時後面的怪停住": 0, "光弓的每一格": set(), "光弓還沒射就再按": 0, "光弓射完再按": 0, "被吸走的怪": set(), "被壓扁的怪": set(), "打倒變白": set(), "直劈壓扁": set(), "開場時按住主鍵": set(), "白痕亮著時怪不動": 0, "進計時器時": set(), "打盹的樣子": set(), "打盹的節奏": set(), "剩不到 1 分鐘減不動": set(), "最後 5 秒不探頭": 0, "加時間後的火勢": set(), "計時器的段落": set(), "被吹走的東西": 0, "篝火": set(), "Z": set(), "探頭的怪": set(), "泡泡大小剛好在交界": 0, "收場時": set(), "計時器的場景": set(), "劍雨時法杖旋轉": set(), "劍雨的畫面": 0, "劍雨的劍打中怪": 0, "劍雨的劍插在地上": 0})
    sword = next(mv.id for mv in idle.MOVES if isinstance(mv, idle.Greatsword)); hist = []; early = None  
    for i, (keys, ic, ev, us) in enumerate(full(calls)):
        for g in games:
            for k in ev:
                if k in "PQ": g.camp.slept += {"P": 3500, "Q": 800}[k]
                else: g.timer_key({"U": 0, "V": 0, "M": 1, "N": 1, "D": 2, "E": 2}[k], k in "UMD", (us - 11000) / 1e6)
            if ic: g.wifi, g.awake = ic                 # 和 game_frame() 一樣：先換狀態，這一格就看得到
        now, ups, late = events(keys); g = games[1]; chop0, busy0, tap0, bow0, zap0 = g.chop, g.ult is not None, g.tap, g.bow, g.zap; pits0 = [id(f) for f in g.fx if f[0] == "pit"]; wipe0, ember0, camp0 = g.wipe, bool(g.embers), g.camp.state; before = (g.camp.left, g.camp.end); HITS.clear(); POSED.clear(); FLASHES.clear(); SITS.clear()
        for g in (0, 1):
            game_ref.use(bool(g)); MOBS["數"] = bool(g); [games[g].release(k) for k in ups]; last[g] = games[g].step(now, us / 1e6, set(range(len(idle.SKILLS))) - late); MOBS["數"] = False
        steps += 1; g = games[1]; swung = g.t - g.swing
        seen["打到怪的小招"] |= {cause for cause, e, v in HITS}; seen["閃光"] |= set(FLASHES)
        for cause, e, v in HITS:
            if cause == NAME[idle.Fireball]: seen["火球穿過第一隻" if v is not None else "火球爆炸打到怪"] += 1
        seen["還沒處理就放開"] += bool(late); seen["還沒劈就被大招清掉"] += zap0 is not None and not busy0 and g.ult is not None
        if g.camp.state is None and g.ult is None:        # 六項小招修改：畫到了哪些樣子
            seen["身體的姿勢"] |= {q for q in POSED if q[0] in ("kick", "ice", "blade", "bow", "slash", "spin", "slam")}
            seen["冰錐"] |= {tuple(q) for q in g.cones}; seen["冰刺的每一格"] |= {f[3] for f in g.fx if f[0] == "thorns"}
            for f in g.fx:
                if f[0] == "boom": seen["爆炸的每一格"].add(f[3]); seen["爆炸的位置"].add(f[1])
            seen["月牙散掉的每一格"] |= {f[3] for f in g.fx if f[0] == "moon"}; seen["月牙飛到哪裡"] |= {v[2] for v in g.moves if v[0] == 3 and v[2] >= 0}; k = g.t - g.fired
            if any(q[0] == "slash" for q in POSED) and 1 <= k < 5: seen["月牙波的白痕"].add((g.side, k))
            if g.by == 2 and g.holding(2): seen["法杖轉到哪裡"].add((g.t - g.auto[2][0]) % 8)
            elif g.by == 2 and g.cast and 0 <= k - 3 < 5: seen["閃電點地的塵"].add(k - 3)
            if g.arrow is not None: seen["光箭與弓"].add((g.arrow, g.bow))
            seen["自己踏進缺口的怪"] |= {SPRITE[id(q["rows"])] for q in g.fall if q["from"] is not None}
            if g.firing(): seen["同時連發幾招"].add(sum(g.holding(k) for k in g.auto))
        if g.ult is None and any(f[0] == "thorns" and f[3] == 3 for f in g.fx):      # 冰刺扣血的那一格
            hit = [e for cause, e, v in HITS if cause == NAME[idle.Thorns]]; seen["冰刺打到怪"] += bool(hit)
            seen["冰刺時畫面上有怪沒被波及"] += any(e["x"] < W - 4 and not any(e is q for q in hit) for e in g.mobs)
        if g.ult is None and g.chop in range(greatsword.HIT + 1, greatsword.HIT + 4): seen["大劍劈砍的畫面震動"] += 1      # 剛畫完劈到底的那三格
        if sword in now and not busy0 and g.ult is None and chop0 is not None:
            seen["大劍還沒劈到底再按（不重來）"] += chop0 <= greatsword.HIT and g.chop == chop0 + 1; seen["大劍劈完再按（重來）"] += chop0 > greatsword.HIT and g.chop == 1
        if camp0 is None and g.camp.state is None and now:  # 連按兩下：照按下的先後看間隔
            if busy0 and g.ult is not None: seen["大招期間按鍵沒反應"] += 1
            elif not busy0:
                hist = [q for q in hist + [(k, g.t) for k in now] if g.t - q[1] <= 20]
                if g.ult == 0: seen["連按兩下的間隔"].add(g.t - tap0[1] if tap0[0] == g_kind(g) and len(now) == 1 else 0); hist = []
                elif len(hist) > 1 and hist[-1][0] == hist[-2][0] and hist[-1][1] - hist[-2][1] == idle.DOUBLE + 1: seen["隔 9 格沒放"] += 1
                elif len(hist) > 2 and hist[-1][0] == hist[-3][0] != hist[-2][0] and hist[-1][1] - hist[-3][1] <= idle.DOUBLE: seen["夾了別顆沒放"] += 1
        if g.camp.state is None and g.ult is None:        # 地面打開、光弓
            for f in g.fx:
                if f[0] == "pit":
                    if f[3] == 1: seen["掉下去的怪"] |= {SPRITE[id(q["rows"])] for q in g.fall}; seen["打到怪的小招"].add(NAME[idle.Hole]); seen["地面再開一次"] += not now and not pits0
                    if f[3] == 0: seen["地面再開一次"] += bool(pits0)
                    seen["地面開著時後面的怪停住"] += any(e["x"] == f[2] for e in g.mobs) and f[3] < idle.PIT_CLOSE
            if g.bow is not None: seen["光弓的每一格"].add(g.bow)
            if I_BOW in now and bow0 is not None and g.bow is not None: seen["光弓還沒射就再按"] += g.bow == bow0 + 1; seen["光弓射完再按"] += g.bow == 1 and bow0 > 0
        if g.ult is not None: seen["被吸走的怪"] |= {SPRITE[id(q[0])] for q in g.gone} if g.kind == "hole" else set(); seen["被壓扁的怪"] |= {SPRITE[id(q[0])] for q in g.flat} if g.kind == "roller" else set()
        if g.camp.state is None and g.ult is None:
            seen["打倒變白"] |= {f[4] for f in g.fx if f[0] == "white" and f[3] <= idle.WHITE}; seen["直劈壓扁"] |= {(f[4], f[3]) for f in g.fx if f[0] == "squash" and f[3] <= idle.SQUASH}; seen["白痕亮著時怪不動"] += 0 <= swung - idle.witch.SWING_HIT < idle.WAIT and len(g.mobs) > 0
        q = g.camp
        if early is not None:                          # 開場時按下的主鍵，最後怎麼了：滿 1 秒收場、放開變成短按、還沒到設定就放開
            if q.state in ("out", "run"): seen["開場時按住主鍵"].add(q.state); early = None
            elif "N" in ev and q.state in ("wave", "build"): seen["開場時按住主鍵"].add("放開"); early = None
        if "M" in ev and q.state in ("wave", "build") and camp0 is not None: early = q.state
        if camp0 is None and q.state == "wave": seen["進計時器時"] |= {n for n, v in (("換場途中", wipe0), ("餘火還在", ember0), ("正在拉弓", bow0 is not None), ("地面開著", pits0)) if v}
        if q.want and g.ult is not None: seen["進計時器時"].add("放大招時按的，等著")
        if q.state in ("run", "pause") and "D" in ev and (q.end - g.now if q.state == "run" else q.left) < 60 and (q.left, q.end) == before: seen["剩不到 1 分鐘減不動"].add(q.state)
        if q.state == "run" and q.end - g.now < 5 and q.slept >= camp.PEEK_AT and (q.slept - camp.PEEK_AT) % camp.PEEK < camp.PEEK_LEN: seen["最後 5 秒不探頭"] += 1
        if q.state in ("run", "pause") and q.total > q.mins * 60: seen["加時間後的火勢"].add(q.level(g.now))
        if q.state is not None:                       # 計時器：畫到了哪幾段、火勢與火焰的每一格、探頭的每一格、打瞌睡的四種樣子
            seen["計時器的段落"].add((q.state, q.c if q.state in ("wave", "build", "out") else min(q.c, 20))); seen["被吹走的東西"] += sum(e["hit"] for e in q.fly + q.props) if q.state == "wave" else 0
            if q.state in ("run", "pause"): seen["篝火"].add((q.level(g.now), g.t % camp.LOOP))
            if q.state == "run":
                seen["打盹的樣子"] |= {(low, math.cos(q.slept * 2 * math.pi / 60) > 0) for low in SITS if low is not None}; seen["打盹的節奏"].add(q.slept % camp.NAP)
                n, k = divmod(q.slept - camp.PEEK_AT, camp.PEEK); seen["Z"].add(q.slept % 78)
                if q.slept >= camp.PEEK_AT and k < camp.PEEK_LEN and q.end - g.now >= 5: seen["探頭的怪"].add((n % 3, k))
                seen["泡泡大小剛好在交界"] += q.slept % 60 in (15, 45)
            if q.state == "out": seen["收場時"].add(q.sat)
            seen["計時器的場景"].add(g.scene % 12)
        elif g.ult is None:                             # 一般畫面：主角在做什麼、左上角是哪種圖示、是不是正在換場景
            seen["圖示"].add((g.wifi, g.awake)); seen["換場景"] += bool(g.wipe); seen["擊殺數的位數"].add(len(str(g.kills)))
            seen["城鎮的畫面"] += stage.combo(g.scene)[0] == "town"; place, time = stage.combo(g.scene)
            if time == "dusk" and not g.wipe and place in stage.WEATHER: seen["天氣"].add(place)
            if time == "day" and not g.wipe:          # 雲的裡面是暗的：飄過太陽最上面那道光芒（正中間那一欄，圓盤上面第 8、9 點）時會把它擋掉
                for shape, off, y0, sp in stage.CLOUDS:
                    col = stage.ORB[0] - int(150 - (beat(g.t) * sp + off) % 190); near = [shape[y - y0] for y in (stage.ORB[1] - 8, stage.ORB[1] - 9) if 0 <= y - y0 < len(shape)]
                    seen["雲擋住太陽的光芒"] += any(row.find("#") < col < row.rfind("#") and row[col] == "." for row in near)
            if not g.cast and 0 <= swung < len(idle.witch.SWING):
                how = "劈" if g.mv == "v" else "側揮"; seen[how] += 1; seen["揮擊的姿勢"].add((g.mv, idle.witch.SWING[swung])); seen[how + "的白痕"] += 0 <= swung - idle.witch.SWING_HIT < idle.witch.TRAIL
            elif not g.cast: seen["走路"].add(g.t // 6 % 4)
        else:                                         # 大招：哪一種、有沒有畫到閃光（觸發時，以及各種大招自己的那一格）
            seen["大招"].add(g.kind); cc = g.ult - ult.T3
            seen["特寫全圖"] += 0 <= g.ult - ult.T1 < ult.FULL; seen["特寫收成橫幅途中"] += ult.FULL <= g.ult - ult.T1 < ult.SWEEP
            if ult.NAME_AT <= g.ult - ult.T1 < ult.CUTIN: seen["名稱捲動的大招" if g.kind in LONG else "名稱不捲的大招"].add(g.kind)
            if g.kind == "swords" and 0 <= cc < ult.EFFECT["swords"]:
                seen["劍雨的畫面"] += 1; seen["劍雨時法杖旋轉"] |= {cc} if swords.SPIN0 <= cc < swords.SPIN1 else set()
                if cc == ult.EFFECT["swords"] - 1: seen["劍雨的劍打中怪"] += len(g.sw["sparks"]); seen["劍雨的劍插在地上"] += len(g.sw["stuck"])
        game_ref.use(False)
        raw = c.stdout[1024 * i:1024 * (i + 1)]
        got = [[raw[(y >> 3) * W + x] >> (y & 7) & 1 for x in range(W)] for y in range(H)]
        assert not any(raw[7 * W:]), "第 56–63 列應該是空的"
        d = sum(a != b for ra, rb in zip(got, last[1]) for a, b in zip(ra, rb))
        if d and where is None: where = (i, [(x, y) for y in range(H) for x in range(W) if got[y][x] != last[1][y][x]][:5], got, last[1])
        bad_c += d; bad_c0 += sum(a != b for ra, rb in zip(got, last[0]) for a, b in zip(ra, rb))
        d = sum(a != b for ra, rb in zip(last[0], last[1]) for a, b in zip(ra, rb)); bad_ref += d; frames_ref += bool(d)
    g = games[1]
    seen.update({k: v for k, v in MOBS.items() if k != "數"}); seen.update(CLEARS);
    return name, (len(calls), steps, bad_c, bad_c0, bad_ref, frames_ref, g.kills, g.ults, where, seen)


def show(a, b):
    return "\n".join("".join(" .#X"[u + 2 * v] if u == v else "?!"[u] for u, v in zip(ra, rb)) for ra, rb in zip(a, b))


def stat():
    """場景遠景：改過的（sin、cos、1.2 次方用整數算）與原版逐欄比較。取 3 萬格（每 7 格取一格，約 3 小時的份量），每格 128 欄"""
    orig, det = stage.skyline, game_ref.skyline
    print("場地 | 比了幾欄 | 輪廓線差 1 點 | 天上的東西能不能畫有差 | 沙丘陰影有差")
    for place in ("forest", "desert", "snow"):
        s, n, line, sky, shade = 0.0, 0, 0, 0, 0
        for f in range(315000):
            s += .9 / K
            if f % 7: continue
            for x in range(128):
                u = x + s * .25; a, b = orig(place, u), det(place, u); n += 1
                line += round(a) != round(b); sky += math.ceil(a - 1) != math.ceil(b - 1)
                if place == "desert": shade += (math.cos(u / 21) < -.3) != (game_ref.DetMath.cos(u / 21) < -.3)
        print(f"{stage.NAMES[place]} | {n} | {line} | {sky} | {shade if place == 'desert' else '-'}")
    sun = [(i, r) for i in range(8) for r in (5, 6) for fn in ("cos", "sin")
           if round((112 if fn == "cos" else 10) + r * getattr(math, fn)(i * math.pi / 4)) != round((112 if fn == "cos" else 10) + r * getattr(game_ref.DetMath, fn)(i * math.pi / 4))]
    print("太陽的 8 道光芒：" + ("相同" if not sun else f"不同 {sun}")); print("城鎮與雪地的三角波沒有改，不必比")


if __name__ == "__main__":
    if sys.argv[1] == "stat": stat(); sys.exit(0)
    if sys.argv[1] == "scripts":
        pick = {"不按鍵 30 秒": 225, "場景 2（": 180, "場景 3（": 180, "場景 4（": 180, "每秒 10 鍵 30 秒": 375, "換場景：不按鍵": 495, "大招：": 999}
        for name, calls, st, kills, *far in scenarios():
            n = next((v for k, v in pick.items() if name.startswith(k)), 0)
            if n:
                path = os.path.join(sys.argv[2], f"{len(os.listdir(sys.argv[2]))}.txt"); open(path, "w").write(script(calls[:n], st, kills, *far)); print(f"{path}|{name}（前 {min(n, len(calls))} 張）")
        sys.exit(0)
    exe, want = sys.argv[1], sys.argv[2:]
    todo = [s for s in scenarios() if not want or any(w in s[0] for w in want)]; assert len({s[0] for s in todo}) == len(todo), "情境的名稱不能重複"
    with multiprocessing.Pool() as pool: results = dict(pool.imap_unordered(run, [(exe, s) for s in sorted(todo, key=lambda s: -len(s[1]))])); results = [(s[0], results[s[0]]) for s in todo]      # 最長的先跑，最後才不會剩一個核心在等
    fail = False; total = [0] * 6; cover = {}
    print("情境 | 呼叫幾次 | 前進幾格 | C 與改過的示意程式不同的點 | C 與原版不同的點 | 改過的與原版不同的點（幾格有差） | 打倒幾隻 | 大招幾次")
    for name, r in results:
        if isinstance(r, str): print(f"{name} | {r}"); fail = True; continue
        calls, steps, bad_c, bad_c0, bad_ref, frames_ref, kills, ults, where, seen = r
        for k, v in seen.items(): cover[k] = cover.get(k, type(v)()) + v if isinstance(v, int) else cover.get(k, set()) | v
        print(f"{name} | {calls} | {steps} | {bad_c} | {bad_c0} | {bad_ref}（{frames_ref}） | {kills} | {ults}")
        for k, v in enumerate((calls, steps, bad_c, bad_c0, bad_ref, frames_ref)): total[k] += v
        if bad_c:
            fail = True; i, pts, got, ref = where
            print(f"  第一次不同：第 {i} 次呼叫，點 {pts}（! = C 有而示意程式沒有，? = 相反）"); print(show(got, ref))
    print(f"合計 | {total[0]} | {total[1]} | {total[2]} | {total[3]} | {total[4]}（{total[5]}） | |")
    print("實際畫到的：" + "、".join(f"{k} {v} 格" if isinstance(v, int) else f"{k} {len(v)} 種" for k, v in cover.items()) + "（擊殺數 " + "、".join(map(str, sorted(cover["擊殺數的位數"]))) + " 位數）")
    need = {"天氣": len(stage.WEATHER), "雲擋住太陽的光芒": 1, "劈": 1, "劈的白痕": 1, "側揮": 1, "側揮的白痕": 1, "換場景": 1, "有網點的怪": 1, "被打中整隻亮的怪": 1, "城鎮的畫面": 1, "特寫全圖": 1, "特寫收成橫幅途中": 1, "主角周圍清掉背景": 1, "怪物周圍清掉背景": 1, "走路": 4, "揮擊的姿勢": sum(len(idle.witch.POSES[n]) for n in ("v", "h")), "大招": len(idle.ULT_OF), "閃光": SPOTS, "圖示": len(idle.WIFI) * len(idle.AWAKE),
            "打到怪的小招": len(idle.SKILLS), "火球穿過第一隻": 1, "火球爆炸打到怪": 1, "身體的姿勢": sum(len(idle.witch.POSES[n]) for n in ("kick", "blade", "bow")) + 23 + len(set(idle.TAP)) + 1 + min(len(idle.witch.POSES["ice"]), idle.Thorns.every), "冰錐": sum(icicle.FORM + icicle.way(x)[1] - 1 for x in icicle.SPOTS), "冰刺的每一格": icicle.SPINE_LIFE - 1, "爆炸的每一格": smoke.LIFE - 1, "爆炸的位置": 4, "光箭與弓": 40, "月牙散掉的每一格": wave.FADE, "月牙波的白痕": 8, "月牙飛到哪裡": 14, "閃電點地的塵": 5, "法杖轉到哪裡": 8, "還沒劈就被大招清掉": 1, "自己踏進缺口的怪": len(SPRITE), "同時連發幾招": 3, "還沒處理就放開": 1, "冰刺打到怪": 1, "冰刺時畫面上有怪沒被波及": 1, "大劍劈砍的畫面震動": 1, "大劍還沒劈到底再按（不重來）": 1, "大劍劈完再按（重來）": 1,
            "名稱捲動的大招": len(LONG), "名稱不捲的大招": len(set(idle.ULT_OF) - LONG), "連按兩下的間隔": 2, "隔 9 格沒放": 1, "夾了別顆沒放": 1, "大招期間按鍵沒反應": 1, "掉下去的怪": len(SPRITE), "地面再開一次": 1, "地面開著時後面的怪停住": 1, "光弓的每一格": idle.bow.LIFE - 1, "光弓還沒射就再按": 1, "光弓射完再按": 1, "被吸走的怪": len(idle.KINDS), "被壓扁的怪": len(idle.KINDS), "打倒變白": len(idle.KINDS), "直劈壓扁": len(idle.KINDS) * idle.SQUASH, "開場時按住主鍵": 3, "白痕亮著時怪不動": 1, "進計時器時": 5, "打盹的樣子": 2 * len(idle.witch.SHUT), "打盹的節奏": camp.NAP, "剩不到 1 分鐘減不動": 2, "最後 5 秒不探頭": 1, "加時間後的火勢": 3, "計時器的段落": camp.WAVE + camp.BUILD + camp.OUT + 4 * 21, "被吹走的東西": 1, "篝火": (camp.LEVELS - 1) * camp.LOOP, "Z": 78, "探頭的怪": len(idle.FACES) * camp.PEEK_LEN, "泡泡大小剛好在交界": 1, "收場時": 2, "計時器的場景": 12, "劍雨時法杖旋轉": swords.SPIN1 - swords.SPIN0, "劍雨的畫面": ult.EFFECT["swords"], "劍雨的劍打中怪": 1, "劍雨的劍插在地上": 1}      # 篝火：剩 0 秒時公式算出來是第 2 級，第 1 級只在點火那幾格出現。閃光：觸發一種，加上每種大招的每個位置（暴風雪從高舉的杖頭放出來，杖頭有兩個位置）
    lack = [k for k, n in need.items() if (cover[k] if isinstance(cover[k], int) else len(cover[k])) < n]
    lack += [f"連按兩下隔 {n} 格" for n in (0, idle.DOUBLE) if n not in cover["連按兩下的間隔"]]
    lack += [f"擊殺數 {n} 位數" for n in range(1, 6) if n not in cover["擊殺數的位數"]]      # 1 到 5 位數都要畫到（更多位數的有畫到就列出來，不強制）
    if lack and not want: print("沒有涵蓋到：" + "、".join(lack)); fail = True      # 只跑部分情境時不檢查
    sys.exit(1 if fail else 0)
