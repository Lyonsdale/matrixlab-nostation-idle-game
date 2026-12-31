#!/usr/bin/env python3
"""從 game/ 的示意程式產生 esp32/main/game_data.h（game.c 用的圖資與表）。
用法: python3 tools/gen_game_data.py [輸出檔]      不給輸出檔就寫到 esp32/main/game_data.h

只跟「第幾格」有關的畫面（主角的每個姿勢、集氣、各種大招的特效、速度線、閃光）直接呼叫示意程式畫出來，
記下每一點再壓縮，所以這些部分和示意程式一定相同；改了 game/ 的美術或數值後重跑這支程式即可。
怪物、場景、小招、打中的效果、臉部特寫的橫幅由 game.c 即時畫，這裡只給它圖案與查表用的數字。
招式有哪些、每種大招每一格畫什麼都問示意程式的招式表（idle.MOVES）：加一招時，大招的圖層、主角姿勢、震動、閃光、名稱都會自動產生；
只有「小招自己的圖」（下面「小招」那一節）與「game.c 即時算要用的表」（光束裡的怪、劍雨的劍）是每招各寫一段。
主角是哪個模組由 idle.py 決定（目前是 girl.py），這裡只透過 idle.witch 呼叫 paint、tip、trail。"""
import math, multiprocessing, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "game")); sys.path.insert(0, HERE)
import bow, camp, greatsword, hole, icicle, idle, roller, smoke, ult, stage, swords, wave, mobs as b, mock as m      # noqa: E402
from tempo import beat, fr, tick                          # noqa: E402    時間的單位：格（每秒 30 格）與拍（1.5 格）
import detmath                                            # noqa: E402
witch = idle.witch                                        # 主角的模組：跟著 idle.py 用同一個

W, H, G = m.W, m.H, idle.G
out, blob, stats, layers = [], bytearray(), {}, {}


class Rec:
    """代替 mock.px 的畫點函式：記下每一點最後的值"""
    def __init__(self): self.d = {}

    def __call__(self, x, y, v=1):
        x, y = int(x), int(y)
        if 0 <= x < W and 0 <= y < H: self.d[(x, y)] = int(v)


def rec(d):
    r_ = Rec(); r_.d = d; return r_


def lz(data):
    """簡單的 LZ 壓縮。控制位元組 c：c < 128 → 後面 c+1 個位元組照抄；否則 → 從前面 d 個位元組處複製 c-128+3 個（d 是下一個位元組，1–255）"""
    res, lit, i, n, seen = bytearray(), bytearray(), 0, len(data), {}

    def flush():
        for k in range(0, len(lit), 128): res.append(len(lit[k:k + 128]) - 1); res.extend(lit[k:k + 128])
        lit.clear()
    while i < n:
        best, dist = 0, 0
        for j in reversed(seen.get(bytes(data[i:i + 3]), ())):
            if i - j > 255: break
            k = 0
            while k < 130 and i + k < n and data[j + k] == data[i + k]: k += 1
            if k > best: best, dist = k, i - j
        if best >= 3:
            flush(); res.append(128 + best - 3); res.append(dist)
        else: best = 1; lit.append(data[i])
        for k in range(i, i + best): seen.setdefault(bytes(data[k:k + 3]), []).append(k)
        i += best
    flush()
    return bytes(res)


def unlz(data, n):
    res, i = bytearray(), 0
    while i < len(data):
        c = data[i]; i += 1
        if c < 128: res.extend(data[i:i + c + 1]); i += c + 1
        else:
            for _ in range(c - 128 + 3): res.append(res[-data[i]])
            i += 1
    assert len(res) == n
    return bytes(res)


def layer(rec, group):
    """把一層畫面（一堆點）放進資料區，回傳它的位置。格式：左、上、寬、高、旗標（1=有暗的點）、壓縮後長度（2 bytes）、壓縮資料。
    壓縮前是「哪些點要畫」的點陣，接著（有暗點時）是「畫成亮或暗」的點陣；都是一列一列、每列湊滿整數個位元組、低位在左"""
    off, d = len(blob), rec.d; key = frozenset(d.items())
    if key in layers: return layers[key]                   # 內容相同的只存一份（主角大部分的姿勢和走到第幾步無關）
    layers[key] = off
    if not d:
        blob.extend(bytes(7)); stats[group] = stats.get(group, 0) + 7; return off
    x0, x1 = min(x for x, _ in d), max(x for x, _ in d); y0, y1 = min(y for _, y in d), max(y for _, y in d)
    w, h = x1 - x0 + 1, y1 - y0 + 1; stride = (w + 7) // 8; dark = any(v == 0 for v in d.values())
    mask, val = bytearray(stride * h), bytearray(stride * h)
    for (x, y), v in d.items():
        mask[(y - y0) * stride + (x - x0) // 8] |= 1 << (x - x0) % 8
        if v: val[(y - y0) * stride + (x - x0) // 8] |= 1 << (x - x0) % 8
    raw = bytes(mask + val) if dark else bytes(mask); z = lz(raw)
    assert unlz(z, len(raw)) == raw and len(z) < 65536
    blob.extend(bytes([x0, y0, w, h, int(dark), len(z) & 255, len(z) >> 8]) + z)
    stats[group] = stats.get(group, 0) + 7 + len(z)
    return off


def arr(ctype, name, values, per=16, fmt=str):
    out.append(f"static const {ctype} {name}[{len(values)}] = {{")
    for k in range(0, len(values), per): out.append("    " + ",".join(fmt(v) for v in values[k:k + per]) + ",")
    out.append("};")


def arr2(ctype, name, rows, fmt=str):
    out.append(f"static const {ctype} {name}[{len(rows)}][{len(rows[0])}] = {{")
    for r in rows: out.append("    {" + ",".join(fmt(v) for v in r) + "},")
    out.append("};")


def dbl(v): return float(v).hex()                         # C99 的十六進位浮點數：每個位元都和 Python 的值相同


out.append("// 由 tools/gen_game_data.py 從 game/ 的示意程式產生，不要手改。改了 game/ 之後重跑那支程式。")
out.append("#pragma once")
out.append("#include <stdint.h>")
out.append("")

# ---- 常數 ----
KIND_NAMES = ["slime", "shroom", "stump", "ghost", "boss"]                 # 怪物種類的編號；前四種也是 pick() 隨機挑選的順序
MOVES = idle.MOVES; ULTS = idle.ULT_OF                                       # 招式表：一招＝小招＋大招，編號＝按鍵的順序；ULTS＝各招大招的代號
assert len(set(ULTS)) == len(MOVES) == len(idle.SKILLS) and all(k.isidentifier() and k == k.lower() for k in ULTS) and all(0 < mv.frames < 256 for mv in MOVES)


def move_of(cls): return next(mv for mv in MOVES if isinstance(mv, cls))    # 某個類別的那一招（下面幾段是各招自己的圖資）


consts = {
    "GD_G": G, "GD_HX": idle.HX, "GD_BEAT": idle.BEAT, "GD_FRONT": idle.FRONT, "GD_WIPE": idle.WIPE,
    "GD_STORM_EVERY": idle.STORM_EVERY, "GD_ICE_HOLD": idle.ICE_HOLD, "GD_EMBER_LIFE": idle.EMBER_LIFE, "GD_BURN_EVERY": idle.BURN_EVERY,
    "GD_DOUBLE": idle.DOUBLE, "GD_PER": stage.PER, "GD_SKILLS": len(idle.SKILLS),      # GD_SKILLS＝小招（也是大招）有幾種
    "GD_STAY": idle.STAY, "GD_BLAST_R": idle.BLAST_R, "GD_FIRE_PASS": idle.FIRE_PASS, "GD_FIRE_FLY": idle.FIRE_FLY,      # 同一個場景至少待幾格；火球爆炸往兩邊幾點、打傷幾隻、最多飛幾格
    "GD_CHOP_HIT": greatsword.HIT, "GD_CHOP_RISE": len(greatsword.RISE), "GD_CHOP_OFF": greatsword.OFF, "GD_CHOP_LIFE": greatsword.LIFE, "GD_CHOP_END": greatsword.END, "GD_CHOP_DMG": greatsword.DMG,
    "GD_SW_L": swords.SHAPES["sword"][1], "GD_SW_SPEED": swords.SPEED, "GD_SW_STUCK": swords.STUCK, "GD_SW_MAXA": swords.MAXA, "GD_SW_SHOTS": len(swords.PLAN),
    "GD_SW_BHIT": swords.BHIT,
    "GD_T1": ult.T1, "GD_T2": ult.T2, "GD_T3": ult.T3, "GD_FADE": ult.FADE,
    "GD_STORM": ult.STORM, "GD_KILL_BEAM": ult.KILL["beam"], "GD_KILL_METEOR": ult.KILL["meteor"],
    "GD_FINAL_AT": ult.FINAL[0], "GD_BOLTS": len(ult.BOLTS), "GD_EMBERS": len(ult.EMBERS),
    "GD_WHITE": idle.WHITE, "GD_HIT_WAIT": idle.WAIT,     # 被揮擊打倒的怪變白幾格、打中後幾格後面的怪不往前擠
    "GD_FLASH": ult.FLASH, "GD_SHOT": idle.SHOT,          # 閃光亮幾格、飛行中的小招每格往前幾點
}
for k, v in consts.items(): out.append(f"#define {k} {v}")
out.append(f"#define GD_RUSH {dbl(idle.RUSH)}")
out.append(f"#define GD_RUSH_FAR {dbl(idle.RUSH * 2.6)}")
g0 = idle.Game(); g0.show = False; g0.step(); out.append(f"#define GD_SCROLL {dbl(g0.s)}")      # 地面每格往後捲幾點：前進一格量出來的
g0 = idle.Game(); g0.key(move_of(idle.Fireball).id); out.append(f"#define GD_CAST {g0.cast}")      # 放小招時主角往前指幾格
g0 = idle.Game(); g0.add("boss", 60); g0.hurt(g0.mobs[-1], 1); out.append(f"#define GD_HIT {g0.mobs[-1]['hit']}")      # 被打中後閃與頓幾格
LIFE = idle.Move.fx_life; g0.fx = [["pop", 0, 0, n, 8] for n in range(64)]; g0.fade_fx(); assert [f[3] for f in g0.fx] == list(range(LIFE))
out.append(f"#define GD_FX_SHARED {LIFE}")                 # 共用的效果（怪倒下、冰塊爆開）活幾格
for n, k in enumerate(ULTS): out.append(f"#define GD_SKILL_{k.upper()} {n}")       # 每一招的編號（用大招的代號當名稱）：game.c 的招式表用它當索引
arr("uint8_t", "GD_SHOT_DMG", [mv.shot_dmg for mv in MOVES])                 # 飛行中的小招：碰到的怪各扣幾點
arr("uint8_t", "GD_EVERY", [mv.every or 0 for mv in MOVES])                  # 按住時每幾格再放一發（0＝這一招自己接著做）
out.append(f"#define GD_HURRY {dbl(idle.HURRY)}"); out.append(f"#define GD_FIRE_V {dbl(idle.FIRE_V)}")       # 連發時怪往前補變幾倍、火球每格幾點
arr("uint8_t", "GD_FX_LIFE", [mv.fx_life for mv in MOVES])                   # 各招自己留下的效果活幾格
out.append("")
arr("uint8_t", "GD_EFFECT", [ult.EFFECT[k] for k in ULTS])                 # 各種大招主要效果的格數
arr2("uint8_t", "GD_BOLT", [list(v) for v in ult.BOLTS])                    # 雷雲落雷：第幾格劈下、劈在第幾欄
arr("uint8_t", "GD_EMBER_X", ult.EMBERS)

# ---- 4x6 小字（數字與冒號、減號），取自 draw.c ----
arr2("uint8_t", "GD_DIGIT", m.DIGIT)
arr2("uint8_t", "GD_SIGN", [m.SIGN[1], m.SIGN[2]])                          # '-'、':'

# ---- 最上面一排：左上角是時間與兩個圖示（WiFi 三種 x 持續喚醒兩種），右上角是擊殺數（小骷髏加數字，靠右，暗底的寬度跟著位數變）----
# 直接呼叫示意程式的 info() 畫出來量：暗底的大小、圖示（扣掉時間的字）、擊殺數暗底的左緣、骷髏與數字的位置。
# 最後用 top_c()（game.c 的 top() 的做法，只用這裡輸出的表）對各種狀態與各種位數的數字重畫一次，和 info() 逐點核對。
def top_info(wifi, awake, fill, kills=0):
    m.fb = [[fill] * W for _ in range(H)]; idle.info(wifi, awake, kills); return m.fb


lit = top_info(0, 0, 1)                                                    # 先在全亮的畫面上畫，看暗底蓋到哪裡（第 0 列、第 0 欄沒有字也沒有圖示）
TOP_W = next(x for x in range(W + 1) if x == W or lit[0][x]); TOP_H = next(y for y in range(H + 1) if y == H or lit[y][0])
assert 0 < TOP_W <= 64 and 0 < TOP_H < H
m.clear(); m.small(2, 1, "14:58"); clock = m.fb                            # 時間的字由 game.c 自己畫（要顯示真的時間）
icons = []
for wifi in range(len(idle.WIFI)):
    for awake in range(len(idle.AWAKE)):
        dark = top_info(wifi, awake, 0)
        assert all(not clock[y][x] or dark[y][x] for y in range(H) for x in range(W)), "時間的字不見了"
        icons.append([sum((dark[y][x] and not clock[y][x]) << x for x in range(TOP_W)) for y in range(TOP_H)])
assert len(icons) == 6 and len({tuple(r) for r in icons}) == 6
out.append(f"#define GD_TOP_W {TOP_W}"); out.append(f"#define GD_TOP_H {TOP_H}")
arr2("uint64_t", "GD_TOP_ICON", icons, fmt=lambda v: f"0x{v:x}ULL")        # 編號＝WiFi（0 沒連上、1 弱、2 強）* 2 + 持續喚醒（0 關、1 開）

KILL_DIGITS = 10                                                           # game.c 的擊殺數是 32 位元，最多 10 位數
kill_x, kill_h = [], set()                                                 # 各種位數時暗底的左緣（暗底一直到螢幕右緣）、暗底的高度
for n in range(1, KILL_DIGITS + 1):
    lit = top_info(0, 0, 1, 10 ** n - 1)                                   # 第 0 列沒有字，暗的那一段就是暗底
    x0 = next(x for x in range(TOP_W, W + 1) if x == W or not lit[0][x]); kill_x.append(x0)
    assert TOP_W <= x0 < W and not any(lit[0][x0:]) and all(lit[0][TOP_W:x0]), "擊殺數的暗底碰到左上角的時間了"
    kill_h.add(next(y for y in range(H + 1) if y == H or lit[y][W - 1]))
assert len(kill_h) == 1 and len(set(kill_x)) == KILL_DIGITS
KILL_H = kill_h.pop(); assert 0 < KILL_H < H


def kill_pts(v):
    """info() 在擊殺數的暗底裡畫的亮點，座標從暗底的左上角算起"""
    f = top_info(0, 0, 0, v); x0 = kill_x[len(str(v)) - 1]
    return {(x - x0, y) for y in range(KILL_H) for x in range(x0, W) if f[y][x]}


def glyph(g, x, y): return {(x + i, y + j) for j in range(6) for i in range(4) if g[j] >> (3 - i) & 1}      # 4x6 小字的一個字


skull = {(i, j) for j, r in enumerate(idle.KILLS) for i, c in enumerate(r) if c == "#"}
probe = (1234567890, 90817, 46, 5)                                         # 找出骷髏與數字的位置：把所有可能都試過，只能有一種和 info() 畫的相同
fits = [(sx, sy, dx, step, dy) for sx in range(8) for sy in range(4) for dx in range(16) for step in range(4, 8) for dy in range(4)
        if all(kill_pts(v) == {(sx + i, sy + j) for i, j in skull} | {q for k, c in enumerate(str(v)) for q in glyph(m.DIGIT[int(c)], dx + step * k, dy)} for v in probe)]
assert len(fits) == 1, f"找不到擊殺數的排法：{fits}"
SK_X, SK_Y, KILL_DX, KILL_STEP, KILL_DY = fits[0]
kill_icon = [sum(1 << (SK_X + i) for i, j in skull if SK_Y + j == y) for y in range(KILL_H)]; assert max(kill_icon) < 65536
out.append(f"#define GD_KILL_H {KILL_H}"); out.append(f"#define GD_KILL_DIGIT {KILL_DX}"); out.append(f"#define GD_KILL_STEP {KILL_STEP}"); out.append(f"#define GD_KILL_Y {KILL_DY}")
arr("uint8_t", "GD_KILL_X", kill_x)                                        # 擊殺數有 n + 1 位數時暗底的左緣
arr("uint16_t", "GD_KILL_ICON", kill_icon, fmt=lambda v: f"0x{v:04x}")     # 骷髏：從暗底左緣算起，每列一個 16 位元（第 c 位元＝第 c 欄）


def top_c(state, v, fill):
    """game.c 的 top() 的做法：先畫右上角的擊殺數，再畫左上角的時間與圖示"""
    f = [[fill] * W for _ in range(H)]

    def dots(pts, val=1):
        for x, y in pts:
            if 0 <= x < W and 0 <= y < H: f[y][x] = val
    n = str(v); x0 = kill_x[len(n) - 1]
    dots(((x, y) for y in range(KILL_H) for x in range(x0, W)), 0)
    dots((x0 + i, y) for y in range(KILL_H) for i in range(16) if kill_icon[y] >> i & 1)
    for k, c in enumerate(n): dots(glyph(m.DIGIT[int(c)], x0 + KILL_DX + KILL_STEP * k, KILL_DY))
    dots(((x, y) for y in range(TOP_H) for x in range(TOP_W)), 0)
    dots((x, y) for y in range(TOP_H) for x in range(TOP_W) if icons[state][y] >> x & 1)
    for x, g in ((2, m.DIGIT[1]), (7, m.DIGIT[4]), (12, m.SIGN[2]), (17, m.DIGIT[5]), (22, m.DIGIT[8])): dots(glyph(g, x, 1))
    return f


KILL_TRY = sorted({0, 1, 7, 9, 10, 42, 99, 100, 648, 999, 1000, 9999, 10000, 65535, 99999, 2 ** 32 - 1, 2 ** 31, 1111111111, 4088888888} |
                  {10 ** n + d for n in range(1, KILL_DIGITS) for d in (-1, 0, 1)} | {int(str(d) * n) for d in range(1, 10) for n in range(1, KILL_DIGITS)})
for wifi in range(len(idle.WIFI)):
    for awake in range(len(idle.AWAKE)):
        for v in KILL_TRY:
            for fill in (0, 1): assert top_info(wifi, awake, fill, v) == top_c(wifi * 2 + awake, v, fill), f"最上面一排和 game.c 的做法對不上：WiFi {wifi}、喚醒 {awake}、擊殺數 {v}"
m.clear()

# ---- 怪物的圖案：每列一個 32 位元（第 c 位元＝第 c 欄），外加每列最左、最右的亮點（沒有亮點是 -1）----
SPRITES = [("SLIME", b.SLIME), ("SLIME2", b.SLIME2), ("SHROOM", b.SHROOM), ("STUMP", b.STUMP), ("GHOST0", b.GHOST[0]), ("GHOST1", b.GHOST[1]),
           ("CHEST0", b.CHEST[0]), ("CHEST1", b.CHEST[1])]
rows_all, lo_all, hi_all, table = [], [], [], []
for n, (name, rows) in enumerate(SPRITES):
    out.append(f"#define GD_SPR_{name} {n}")
    table.append((len(rows[0]), len(rows), len(rows_all)))
    for r in rows:
        assert len(r) == len(rows[0]) <= 32
        rows_all.append(sum(1 << c for c, ch in enumerate(r) if ch == "#")); lo_all.append(r.find("#")); hi_all.append(r.rfind("#"))
arr2("uint16_t", "GD_SPR", table)                                          # 寬、高、第一列在下面三個表的位置
arr("uint32_t", "GD_SPR_ROW", rows_all, 8, lambda v: f"0x{v:08x}")


# 怪物右下角的半網點陰影（idle.mob）：哪些點算「右下的內部」由示意程式決定，這裡把怪畫在相鄰的兩個位置（網點的奇偶相反），
# 和不加陰影的 spr 比，挖暗的點合起來就是那些點；存成和 GD_SPR_ROW 同樣排法的遮罩。game.c 只要看螢幕座標的奇偶
def mob_fb(x, y, rows, flash=False, shade=None):
    m.clear()
    if shade is None: idle.mob(x, y, rows, flash)
    else:                                                  # game.c 的做法：先照舊畫，再把遮罩裡螢幕座標（欄＋列）是奇數的點挖暗
        m.spr(x, y, rows, True, flash)
        for i, j in shade if not flash else ():
            if (int(x) + i + int(y) + j) % 2: m.px(int(x) + i, int(y) + j, 0)
    return m.fb


shade_all = []
for name, rows in SPRITES:
    plain = {}
    for x in (2, 3): m.clear(); m.spr(x, 2, rows, True, False); plain[x] = m.fb
    pts = {(xx - x, yy - 2) for x in (2, 3) for yy, r in enumerate(mob_fb(x, 2, rows)) for xx, v in enumerate(r) if v != plain[x][yy][xx]}
    assert all(0 <= i < len(rows[0]) and 0 <= j < len(rows) and rows[j][i] == "#" for i, j in pts), f"{name} 的陰影挖到亮點以外了"
    print(f"網點 {name}: {len(pts)} 點", file=sys.stderr)       # 設計端 2026-12-29 起每種怪各自設定門檻，少的只有 1 點、也可以沒有，所以不再要求兩種奇偶都有；點數印出來和設計端的檢查值對
    for x, y in ((2, 2), (3, 2), (2, 3), (40, 17), (97.6, 30), (120, 41), (-3, 5), (126.9, 9), (55.99, 44)):      # 各種位置（含小數與畫面邊緣）核對 game.c 的做法
        assert mob_fb(x, y, rows) == mob_fb(x, y, rows, False, pts), f"{name} 的陰影和 game.c 的做法對不上（{x}, {y}）"
        assert mob_fb(x, y, rows, True) == mob_fb(x, y, rows, True, pts), f"{name} 被打中時應該整隻亮、沒有陰影"
    shade_all += [sum(1 << i for i, j in pts if j == r) for r in range(len(rows))]
m.clear()
arr("uint32_t", "GD_SPR_SHADE", shade_all, 8, lambda v: f"0x{v:08x}")      # 每列一個 32 位元：這些點在螢幕座標（欄＋列）是奇數時畫暗
arr("int8_t", "GD_SPR_LO", lo_all, 32); arr("int8_t", "GD_SPR_HI", hi_all, 32)

# 怪物周圍加寬的暗邊（idle.clear，邊距 MOB_MARGIN）：呼叫示意程式在全亮的畫面上塗一次，把塗暗的範圍記成每一列的幾段
# （座標從圖案的左上角算起，第一列是圖案上面 MOB_MARGIN 列），game.c 一段清一次；只清地面線以上由 game.c 判斷
MOB_MARGIN = idle.MOB_MARGIN; assert 1 <= MOB_MARGIN <= 8
out.append(f"#define GD_MOB_MARGIN {MOB_MARGIN}")


def clear_fb(x, y, rows, runs=None):
    m.fb = [[1] * W for _ in range(H)]
    if runs is None: idle.clear(x, y, rows, MOB_MARGIN)
    else:                                                  # game.c 的做法
        for j, row in enumerate(runs):
            yy = int(y) - MOB_MARGIN + j
            for a, b_ in row if 0 <= yy < G else ():
                for xx in range(max(0, int(x) + a), min(W - 1, int(x) + b_) + 1): m.fb[yy][xx] = 0
    return m.fb


wide, wide_row, wide_run = [], [], []
for name, rows in SPRITES:
    at = MOB_MARGIN + 1; n = len(rows) + 2 * MOB_MARGIN; assert at + n < G and at + len(rows[0]) + MOB_MARGIN < W
    fb = clear_fb(at, at, rows); runs = []
    assert all(all(r) for r in fb[:1] + fb[1 + n:]), f"{name} 的暗邊超出預期的範圍"
    for r in fb[1:1 + n]:
        edges = [x for x in range(W + 1) if (x < W and not r[x]) != (x > 0 and not r[x - 1])]      # 每一段暗的起點與終點的下一格
        runs.append([(a - at, b_ - 1 - at) for a, b_ in zip(edges[::2], edges[1::2])])
    assert all(-128 <= v < 128 for row in runs for q in row for v in q)
    for x, y in ((at, at), (40, G - len(rows)), (40.7, G - len(rows) - 2), (120, G - len(rows) - 10), (-5, 20), (126.2, G - len(rows)), (60.99, G - len(rows) - 1), (3, -4), (90, G - 3)):
        assert clear_fb(x, y, rows) == clear_fb(x, y, rows, runs), f"{name} 的暗邊和 game.c 的做法對不上（{x}, {y}）"
    wide.append(len(wide_row))
    for row in runs: wide_row.append(len(wide_run)); wide_run += row
wide_row.append(len(wide_run)); m.clear()
arr("uint16_t", "GD_WIDE", wide)                                           # 每個圖案的第一列在 GD_WIDE_ROW 的位置（共 高 + 2 * GD_MOB_MARGIN 列）
arr("uint16_t", "GD_WIDE_ROW", wide_row, 24)                               # 每一列的第一段在 GD_WIDE_RUN 的位置（到下一列的第一段之前）
arr2("int8_t", "GD_WIDE_RUN", [list(q) for q in wide_run])                 # 每一段的第一欄與最後一欄
kinds = [idle.KINDS[k] for k in KIND_NAMES]
arr("uint8_t", "GD_KIND_SPR", [next(i for i, (_, r) in enumerate(SPRITES) if r is rows) for rows, _, _ in kinds])
arr("uint8_t", "GD_KIND_LIFT", [lift for _, lift, _ in kinds]); arr("uint8_t", "GD_KIND_HP", [hp for _, _, hp in kinds])
arr("uint8_t", "GD_KIND_ROOM", [idle.room(k) for k in KIND_NAMES])
first = idle.Game.__init__.__defaults__[1]
arr("uint8_t", "GD_FIRST", [KIND_NAMES.index(k) for k in first])

# ---- 場景中景的圖案：每列兩個 16 位元（要畫的點、亮的點）----
SCENERY = ["pine", "snowpine", "snowman", "cactus", "rock", "lamp", "lamp_on", "fence"]
srows, stable = [], []
for n, name in enumerate(SCENERY):
    rows = stage.SPRITES[name]; out.append(f"#define GD_SC_{name.upper()} {n}")
    stable.append((len(rows[0]), len(rows), len(srows) // 2))
    for r in rows:
        assert len(r) == len(rows[0]) <= 16
        srows += [sum(1 << c for c, ch in enumerate(r) if ch != " "), sum(1 << c for c, ch in enumerate(r) if ch == "#")]
arr2("uint8_t", "GD_SC", stable); arr("uint16_t", "GD_SC_ROW", srows, 12, lambda v: f"0x{v:04x}")
arr2("uint8_t", "GD_MID", [[SCENERY.index(n) for n in stage.MID[p]] for p in stage.PLACES])
assert stage.PLACES == ["snow", "desert", "forest", "town"] and stage.TIMES == ["day", "dusk", "night"]

# ---- 白天的太陽（光芒每 12 拍換一次長短，共兩種）、晚上的月亮、白天的雲：直接向示意程式要，記成一點一點的位置 ----
def sky_pts(time, t):                                      # 不受遠景遮擋時天上所有的點
    r = Rec(); stage.sky(r, time, t, lambda x: 999); return r.d


keep, stage.CLOUDS = stage.CLOUDS, []
sun = [sorted(sky_pts("day", t), key=lambda q: (q[1], q[0])) for t in (0, fr(12))]
for t in range(0, 360): d = sky_pts("day", t); assert sorted(d, key=lambda q: (q[1], q[0])) == sun[tick(t) // 12 % 2] and all(d.values()), "太陽不只跟（拍數 / 12）的奇偶有關"
stage.CLOUDS = keep
assert len(sun[0]) == len(sun[1]) and sun[0] != sun[1]
arr2("uint8_t", "GD_SUN", [[v for q in d for v in q] for d in sun])          # 欄、列、欄、列…
star_t = [sky_pts("night", t) for t in range(0, fr(7 * 9 * 2))]; moon_box = [{q for q in d if abs(q[0] - stage.ORB[0]) <= 8 and abs(q[1] - stage.ORB[1]) <= 8} for d in star_t]
assert all(m_ == moon_box[0] for m_ in moon_box) and len(moon_box[0]) > 20, "月亮附近有星星，或月亮會變"
arr("uint8_t", "GD_ORB_MOON", [v for q in sorted(moon_box[0], key=lambda q: (q[1], q[0])) for v in q], 32)
cloud_rows, cloud_at = [], []
for rows, k, y0, sp in stage.CLOUDS:                       # 每朵：每列一組（亮的點、輪廓與裡面的點）；裡面塗暗，會擋住後面的太陽
    cloud_at.append([len(cloud_rows), len(rows), k, y0]); assert len(rows[0]) <= 32
    for r in rows: a, b_ = r.find("#"), r.rfind("#"); cloud_rows.append([sum(1 << i for i, c in enumerate(r) if c == "#"), sum(1 << i for i in range(a, b_ + 1))])
arr2("uint8_t", "GD_CLOUD", cloud_at); arr2("uint32_t", "GD_CLOUD_ROW", cloud_rows, lambda v: f"0x{v:x}")
arr("double", "GD_CLOUD_SPEED", [sp for *_, sp in stage.CLOUDS], 16, dbl)
KIND_OF = {stage.rain: 1, stage.snowfall: 2}               # 傍晚的天氣：0＝沒有（夕陽）、1＝下雨、2＝大雪
arr("uint8_t", "GD_WEATHER", [KIND_OF[stage.WEATHER[p]] if p in stage.WEATHER else 0 for p in stage.PLACES])
assert all(int(x0 - y * .45) == int((100 * x0 - 45 * y) / 100) == ((100 * x0 - 45 * y) // 100 if 100 * x0 >= 45 * y else -((45 * y - 100 * x0) // 100)) for x0 in range(160) for y in range(7, G)), "雨絲的位置用整數算會不同"
# 帶小數的拍（t / 1.5）放大回整數倍時沒有誤差，game.c 的大雪靠這一點用整數算（雪片往左 1.5 倍、風痕 6 倍）；除以 3 再乘 3 必定還原，這裡抽樣確認
assert all(beat(t) * 1.5 == t and beat(t) * 6 == 4 * t for t in list(range(200000)) + [random.Random(2).randrange(1 << 32) for _ in range(200000)])

# ---- 定點數學的表（tools/detmath.py）----
arr("int32_t", "GD_SIN", detmath.SIN, 12); arr("int32_t", "GD_POW", detmath.POW, 12)
out.append(f"#define GD_K2PI {detmath.K2PI}u")
out.append(f"#define GD_K_TURN {detmath.K_TURN}ull")                             # 2^64 / 週期
for d, k in detmath.K_SIN.items(): out.append(f"#define GD_K_SIN_{str(d).replace('.', '_')} {k}ull")
assert (-.3 * 2 ** 30) % 1
out.append(f"#define GD_SNOWCAP {math.floor(.68 * 2 ** 52)}ull")                # 三角波（Q52）大於這個值＝山頂有積雪（示意程式的 > .68）
out.append(f"#define GD_SHADE {math.floor(-.3 * 2 ** 30)}")                     # cos（Q30）不大於這個值＝沙丘的陰影（示意程式的 < -.3）
town = []                                                  # 城鎮的屋頂：依牆高（3 種）與在這棟的第幾點，輪廓線四捨五入後的列、天上的東西最低能畫到第幾列
for h in (9, 12, 15):
    for o in range(18):
        top = 38 - h - (6.5 - abs(o - 8.5)) * .8 if 2 <= o <= 15 else 38
        town.append([round(top), math.ceil(top - 1) - 1])
assert all(stage.house(n * 18 + o)[2] == 9 + n % 3 * 3 for n in range(30) for o in range(18))
assert all(stage.skyline("town", n * 18 + o + .37) == (38 - (9 + n % 3 * 3) - (6.5 - abs(o - 8.5)) * .8 if 2 <= o <= 15 else 38) for n in range(30) for o in range(18))
arr2("int8_t", "GD_TOWN", town)

# ---- 打中的效果：和位置無關的部分先算好（double，和示意程式算出來的每個位元相同），game.c 只要加上位置 ----
for n in (8, 16):                                          # 怪被打倒時散開的點：第 k 個點、第 age 格的位移（橫、直）；示意程式用帶小數的拍算
    arr("double", f"GD_POP{n}", [v for k in range(n) for age in map(beat, range(LIFE)) for v in (math.cos(k * 2 * math.pi / n) * age * 1.5, math.sin(k * 2 * math.pi / n) * age)], 4, dbl)
widths = sorted({len(rows[0]) for rows, _, _ in kinds})
arr("uint8_t", "GD_SHARD_W", widths)                       # 冰塊爆開的碎片：依怪的寬度、第 k 片、第 age 格
shard = []
for n in widths:
    for k in range(12):
        for age in map(beat, range(LIFE)):
            a, r = k * math.pi / 6 + n, age * (2.2 + k % 3 * .8); shard += [r * 1.3 * math.cos(a), r * math.sin(a)]
arr("double", "GD_SHARD", shard, 4, dbl); arr("double", "GD_SHARD_G", [.12 * age * age for age in map(beat, range(LIFE))], 4, dbl)
arr("double", "GD_SIXTH", [float(d) * k / 6 for d in range(-12, 13) for k in range(6)], 6, dbl)      # 閃電的折線：兩端相差 d 點（-12 到 12）時第 k 列的位移
zig = []
for n in range(100):                                       # 小招的閃電：每個種子的折線位移（示意程式用 random.Random(n)）
    r = random.Random(n); zig.append([r.randint(-9, 9)] + [r.randint(-6, 6) for y0 in range(-2, G, 6) if y0 + 6 < G])
arr2("int8_t", "GD_ZIG", zig)


# ---- 小招（每招各一段）。冰刺、火球、火球炸開、大劍劈砍：位置固定，畫面只跟「第幾格」有關，每一格呼叫示意程式畫好存成一層 ----
def solo(moves=(), fx=()):
    """只畫 Game.draw() 裡飛行中的小招與打中的效果（它們的畫法寫在 draw() 和 draw_fx() 裡面，沒有獨立的函式）：
    背景、怪、主角、最上面一排都關掉，畫點函式換成記錄用的"""
    g = idle.Game(); r = Rec(); m.clear()
    g.moves, g.fx, g.cast, g.swing, g.embers, g.chop, g.cones = [list(v) for v in moves], [list(f) for f in fx], 0, -99, None, None, []
    g.backdrop = lambda: None; g.layout = lambda: []; g.draw_mobs = lambda todo=None: None; g.hero = lambda *a, **k: None; g.top = lambda: None
    keep = (idle.px, idle.box, witch.clear)
    idle.px = r; idle.box = lambda x, y, w, h, v=1: [r(x + i, y + j, v) for j in range(h) for i in range(w)]; witch.clear = lambda *a: None
    try: g.draw(False)
    finally: idle.px, idle.box, witch.clear = keep
    return r


def watch(skill, pick):
    """實際按一下這個小招，一格一格記下它的狀態（pick 從 Game 取出要記的那一筆，沒有就回傳 None），直到消失。
    飛行中的小招是 [種類, 位置, 飛了幾格]，打中的效果是 [種類, x, y, 第幾格, n]"""
    g = idle.Game(); g.show = False; seen = {}
    for n in range(60):
        g.step((skill,) if n == 0 else ()); v = pick(g)
        if v is not None: age = v[3 if isinstance(v[0], str) else 2]; assert age not in seen; seen[age] = list(v)
    return seen


def by_age(seen, draw, group):
    n = max(seen) + 1; assert sorted(seen) == list(range(min(seen), n))
    return [layer(draw(seen[age]), group) if age in seen else layer(Rec(), group) for age in range(n)]


FAR = 64                                                   # 位置會變的小圖：座標加這麼多再存，game.c 的 stamp() 擺到要的地方


def moved(draw):                                           # draw(put, x)：以 x 為準的圖。確認擺在哪裡都一樣，存成一張（x 平移後落在畫面外的由 game.c 裁掉）
    r_ = {}
    draw(lambda x, y, v=1: r_.__setitem__((x + FAR, y), int(v)), 0); return r_


out.append(f"#define GD_FAR {FAR}")
spine = []
for c in range(icicle.SPINE_LIFE):
    got = [{} for _ in icicle.SPOTS]
    for q, x0 in zip(got, icicle.SPOTS): icicle.spines(lambda x, y, v=1: q.__setitem__((x - x0 + FAR, y), int(v)), x0, c)
    assert all(q == got[0] for q in got), f"冰刺第 {c} 格：三個落點的圖不同"; spine.append(layer(rec(got[0]), "skill"))
arr("uint32_t", "GD_SPINES", spine, 12); assert move_of(idle.Thorns).fx_life == icicle.SPINE_LIFE
arr("uint8_t", "GD_SPOT", icicle.SPOTS); flies = [icicle.FORM + icicle.way(x)[1] for x in icicle.SPOTS]; arr("uint8_t", "GD_CONE_LIFE", flies)      # 冰錐的三個落點、各在第幾格落地
shots = []
for x, n in zip(icicle.SPOTS, flies):
    shots.append([])
    for c in range(max(flies)): r_ = Rec(); icicle.shot(r_, x, c) if c < n else None; shots[-1].append(layer(r_, "skill"))
arr2("uint32_t", "GD_SHARD_SHOT", shots)
FIRE = move_of(idle.Fireball).id; x_ = idle.HX + 18.0; fire = {}      # 火球：起點固定，所以位置只跟飛了幾格有關（照示意程式一格一格加，浮點才會相同）
for age in range(1, idle.FIRE_FLY): x_ += idle.FIRE_V; fire[age] = [FIRE, x_, age, 0]
g0 = idle.Game(); g0.key(FIRE); assert g0.moves == [[FIRE, idle.HX + 18.0, 0, 0]]; out.append(f"#define GD_FIRE_X0 {dbl(idle.HX + 18.0)}")
arr("uint32_t", "GD_FIRE", by_age(fire, lambda v: solo(moves=[v]), "skill"), 12)


def anywhere(draw, tag):                                   # draw(put, x) 畫在第 x 欄：確認擺在哪裡都是同一張圖（只差平移），存成位置會變的小圖
    got = []
    for x0 in (40, 59, 60, 77, 113, 126): got.append({}); draw(lambda x, y, v=1, q=got[-1], x0=x0: q.__setitem__((x - x0 + FAR, y), int(v)), x0)
    assert all(q == got[0] for q in got), "這張圖不只差平移"; return layer(rec({q: v for q, v in got[0].items() if 0 <= q[1] < H}), tag)


booms = [anywhere(lambda put, x: smoke.smoke(put, x, c), "boom") for c in range(smoke.LIFE)]      # 炸開的瞬間與煙的網點都以爆炸中心為準，所以擺在奇數或偶數欄都是同一張
arr("uint32_t", "GD_BOOM", booms, 12); assert move_of(idle.Fireball).fx_life == smoke.LIFE
chop, chop_amp = [], []                                    # 大劍劈砍：每一格的劍（手的位置問主角模組）、畫面要左右震幾點
for k in range(greatsword.END):
    r_ = Rec(); chop_amp.append(greatsword.draw(r_, k, idle.HERO_X, G - witch.H)); chop.append(layer(r_, "blade"))
assert all(0 <= a <= 3 for a in chop_amp) and len(witch.POSES["blade"]) == greatsword.END
arr("uint32_t", "GD_CHOP", chop, 12); arr("uint8_t", "GD_CHOP_AMP", chop_amp)
MOON = move_of(idle.Crescent); assert MOON.fx_life == wave.FADE      # 月牙波（wave.py）：飛行中一張圖、散掉每格一張，擺在哪一欄都相同
out.append(f"#define GD_MOON {anywhere(lambda put, x: wave.draw(put, x, 0, 0), 'skill')}")
for side in (0, 1):
    for n in (0, 5): a, b = {}, {}; wave.draw(lambda x, y, v=1: a.__setitem__((x, y), v), 65.0, side, n); wave.draw(lambda x, y, v=1: b.__setitem__((x, y), v), 65, 0, 0); assert a == b, "月牙的圖會隨哪一刀或第幾格變"
arr("uint32_t", "GD_MOON_FADE", [anywhere(lambda put, x: wave.fade(put, x, c), "skill") for c in range(wave.FADE)], 12)
for k, v in {"GD_MOON_X0": wave.BORN - wave.SPEED, "GD_MOON_V": wave.SPEED, "GD_MOON_WAIT": wave.HIT + 1, "GD_MOON_PASS": wave.PASS}.items(): assert v == int(v); out.append(f"#define {k} {v}")

# ---- 主角：每個姿勢 × 走路的 STEPS 步，整個畫好存起來（走到第幾步＝t // STEP_LEN % STEPS，和示意程式的主角模組相同）----
HX, HY = idle.HERO_X, G - witch.H
# 一般畫面的姿勢是固定的幾種；大招的姿勢問招式表：集氣（charge）與效果的每一格（pose）。效果期間的姿勢有的跟遊戲時間有關（高舉時每 3 拍換一次），
# 所以每一格用 72 個時間各問一次：最多兩種，而且要是「每 3 拍換一次、兩種輪流」（game.c 用 tick_of(s.t) / 3 % 2），不是的話要在 game.c 加新的規則
g0 = idle.Game(); CYCLE = range(72)


def pose_at(mv, c, t): g0.t = t; name, i, dx = mv.pose(g0, c); return name, i % len(witch.POSES[name]), dx


def pose_label(name, i, dx): return name.upper() + (str(i) if len(witch.POSES[name]) > 1 else "") + ("" if dx == 0 else f"_DX{dx}" if dx > 0 else f"_DXM{-dx}")


ULT_POSE = {}                                              # 每種大招效果的每一格：主角可能的姿勢（1 或 2 種），照時間第一次出現的順序
for mv in MOVES:
    ULT_POSE[mv.kind] = []
    for c in range(mv.frames):
        at = [pose_at(mv, c, t) for t in CYCLE]; ps = [p for n, p in enumerate(at) if p not in at[:n]]; ULT_POSE[mv.kind].append(ps)
        assert len(ps) <= 2 and all(p == ps[tick(t) // 3 % 2 % len(ps)] for t, p in zip(CYCLE, at)), f"{mv.kind} 第 {c} 格：主角的姿勢和時間的關係不是每 3 拍換一次"
POSES = [("REST", "rest", 0, 0)] + [(f"{n.upper()}{i}", n, i, 0) for n in ("v", "h") for i in range(len(witch.POSES[n]))] + [("CAST", "cast", 0, 0)] + [(f"BOW{i}", "bow", i, 0) for i in range(len(witch.POSES["bow"]))] + [(f"{n.upper()}{i}", n, i, 0) for n in ("kick", "ice", "blade", "slash") for i in range(len(witch.POSES[n]))]
for mv in MOVES:
    for name, i, dx in [(mv.charge, 0, 0), (mv.charge, 1, 0)] + [p for ps in sorted(ULT_POSE[mv.kind], key=len, reverse=True) for p in ps]:      # 會輪流的兩個先排，才會排在一起（game.c 用「這個與下一個」輪流）
        if (pose_label(name, i, dx), name, i, dx) not in POSES: POSES.append((pose_label(name, i, dx), name, i, dx))
for name, i in [("spin", 0)] + [("slam", i) for i in idle.TAP]:      # 閃電小招：按住時旋轉、按一下時杖尾點地，和大招共用姿勢
    if (pose_label(name, i, 0), name, i, 0) not in POSES: POSES.append((pose_label(name, i, 0), name, i, 0))
POSE_ID = {(name, i, dx): n for n, (label, name, i, dx) in enumerate(POSES)}; assert len(POSES) < 0x8000 and len({p[0] for p in POSES}) == len(POSES)
assert all(len(ps) < 2 or POSE_ID[ps[1]] == POSE_ID[ps[0]] + 1 for v in ULT_POSE.values() for ps in v)
STEP_LEN, STEPS = 6, 4                                     # 每 6 格換一步，4 步一輪；下面逐一確認畫面只跟第幾步有關
box_x, box_y, hero = [], [], []                            # 主角圖層實際佔的範圍（量出來的，不是假設）


def many(fn, todo):                                        # 同時算很多個互不相依的東西（每個姿勢各自畫、各自檢查），順序和 todo 相同
    with multiprocessing.get_context("fork").Pool() as pool: return dict(zip(todo, pool.starmap(fn, todo, chunksize=4)))


def hero_calc(name, i, dx, step):
    for t in [step * STEP_LEN + k + STEP_LEN * STEPS * n for n in (0, 1, 5) for k in range(STEP_LEN)]:
        r = Rec(); tip_ = witch.paint(r, HX + dx, HY, name, i, t)
        if t == step * STEP_LEN: first_d, first_tip = r.d, tip_
        assert r.d == first_d and tip_ == first_tip, f"主角的畫面不只跟第幾步有關：{name} {i} t={t}"
    return r.d


def hero_layer(*key): r = rec(HEROES[key]); box_x.extend(x for x, _ in r.d); box_y.extend(y for _, y in r.d); return layer(r, "hero")


HEROES = many(hero_calc, [(name, i, dx, step) for label, name, i, dx in POSES for step in range(STEPS)])


for n, (label, name, i, dx) in enumerate(POSES):
    out.append(f"#define GD_POSE_{label} {n}")
    hero.append([hero_layer(name, i, dx, step) for step in range(STEPS)])
assert all(len(witch.POSES[name]) == n for name, n in (("rest", 1), ("cast", 1)))
out.append(f"#define GD_STEP_LEN {STEP_LEN}"); out.append(f"#define GD_STEPS {STEPS}")
arr2("uint32_t", "GD_HERO", hero)
# 揮擊：第幾格用第幾個姿勢（SWING）、第幾格打中、白痕（主角模組的 trail）從打中起留幾格。白痕都畫在主角與法杖前面（front=True 的那一次）
SWING = witch.SWING; assert max(SWING) < min(len(witch.POSES[n]) for n in ("v", "h")) and len(SWING) <= idle.BEAT and 0 <= witch.SWING_HIT <= len(SWING) - witch.TRAIL
trail = []
for name in ("v", "h"):
    trail.append([])
    for k in range(-2, idle.BEAT + 2):
        for front in (False, True):
            r = Rec(); witch.trail(r, HX, HY, name, k, front)
            if 0 <= k - witch.SWING_HIT < witch.TRAIL and front:
                assert any(r.d.values()) and (name == "v" or all(r.d.values())), f"{name} 第 {k} 格的白痕是空的，或有暗點"      # 直劈的白痕外側有 1 點黑邊
                box_x.extend(x for x, _ in r.d); box_y.extend(y for _, y in r.d); trail[-1].append(layer(r, "hero"))
            else: assert not r.d, f"{name} 第 {k} 格不該有白痕"
out.append(f"#define GD_SWING_LEN {len(SWING)}"); out.append(f"#define GD_SWING_HIT {witch.SWING_HIT}"); out.append(f"#define GD_TRAIL_LEN {witch.TRAIL}")
arr("uint8_t", "GD_SWING", SWING); arr2("uint32_t", "GD_TRAIL", trail)

# 月牙波兩刀的白痕（第 1–4 格）；閃電小招：按一下時每格的姿勢、杖尾點地的塵，按住時身前旋轉的法杖（TURN 度一格，8 格一圈）
def seen(draw):
    r = Rec(); draw(r); box_x.extend(x for x, _ in r.d); box_y.extend(y for _, y in r.d); return layer(r, "hero")


slash = [[seen(lambda r: witch.slash_trail(r, HX, HY, side, k)) for k in range(1, 5)] for side in (0, 1)]
for side in (0, 1):
    for k in (0, 5, 6, 9, 11): r = Rec(); witch.slash_trail(r, HX, HY, side, k); assert not r.d
arr2("uint32_t", "GD_SLASH_TRAIL", slash); assert len(witch.POSES["slash"]) == 36
arr("uint16_t", "GD_TAP", [POSE_ID[("slam", i, 0)] for i in idle.TAP]); out.append(f"#define GD_TAP_AT {idle.TAP.index(9)}"); assert 360 % idle.TURN == 0
arr("uint32_t", "GD_WHIRL", [seen(lambda r: witch.whirl(r, HX, HY, 90 - idle.TURN * n, idle.TURN)) for n in range(360 // idle.TURN)])
arr("uint32_t", "GD_TAP_DUST", [seen(lambda r: [r(round(36 + (-1, 1)[q % 2] * (3 + k * 1.6 + q // 2 * 2)), G - 1 - (q * 3 + k) % (5 - k // 2), 1) for q in range(8)]) for k in range(5)])

# 主角周圍加寬的暗邊（主角模組的 clear，邊距 HERO_MARGIN）：和主角一樣，每個姿勢 × 第幾步呼叫示意程式預先畫好；要塗暗的點記成一列一列的橫段
# （列、第一欄、最後一欄），game.c 一段清一次。只有一般畫面會用到的姿勢（走路、兩種揮法、放小招）才有；
# 邊距是 1 時示意程式不另外清背景，全部是空的（第 0 種形狀）
HERO_MARGIN = idle.HERO_MARGIN; CLEARED = {"REST", "CAST"} | {f"{n.upper()}{i}" for n in ("v", "h", "bow", "kick", "ice", "blade", "slash") for i in range(len(witch.POSES[n]))} | {pose_label("spin", 0, 0)} | {pose_label("slam", i, 0) for i in idle.TAP}
shapes, clear_run, clear_at = {(): 0}, [], [0, 0]


def clear_calc(name, i, step, margin):
    for t in [step * STEP_LEN + k + STEP_LEN * STEPS * n for n in (0, 1, 5) for k in range(STEP_LEN)]:
        r = Rec(); witch.clear(r, HX, HY, name, i, t, margin)
        if t == step * STEP_LEN: first_d = r.d
        assert r.d == first_d and not any(r.d.values()), f"主角的暗邊不只跟第幾步有關：{name} {i} t={t}"
    runs = tuple((y, x, next(e for e in range(x, W) if (e + 1, y) not in r.d)) for x, y in sorted(r.d, key=lambda q: (q[1], q[0])) if (x - 1, y) not in r.d)
    assert {(x, y) for y, a, e in runs for x in range(a, e + 1)} == set(r.d) and all(0 <= y < H and 0 <= a <= e < W for y, a, e in runs)
    return runs


def clear_shape(name, i, step, margin=HERO_MARGIN):
    runs = CLEARS[name, i, step, margin]
    for y, a, e in runs: box_x.extend((a, e)); box_y.append(y)
    if runs not in shapes: shapes[runs] = len(shapes); clear_run.extend(runs); clear_at.append(len(clear_run))
    return shapes[runs]


near = {(n, i) for ps in ULT_POSE["roller"] for n, i, dx in ps}; CLEARS = many(clear_calc, [(name, i, step, HERO_MARGIN) for label, name, i, dx in POSES if label in CLEARED for step in range(STEPS)] + [(n, i, step, 2) for n, i in sorted(near) for step in range(STEPS)])
arr2("uint8_t", "GD_HERO_CLEAR", [[clear_shape(name, i, step) if HERO_MARGIN > 1 and label in CLEARED else 0 for step in range(STEPS)] for label, name, i, dx in POSES])
# 壓路機開過主角後面時，主角周圍只讓開 2 點（idle.Roller.back）；用不到的姿勢是第 0 種（空的）
arr2("uint8_t", "GD_HERO_NEAR", [[clear_shape(name, i, step, 2) if (name, i) in near else 0 for step in range(STEPS)] for label, name, i, dx in POSES]); assert len(shapes) < 256
arr("uint16_t", "GD_CLEAR_AT", clear_at)                   # 第 k 種形狀的橫段是 GD_CLEAR_RUN 的第 [k] 到第 [k + 1] 個之前
arr2("uint8_t", "GD_CLEAR_RUN", [list(q) for q in clear_run] or [[0, 0, 0]])
stats["clear"] = 3 * len(clear_run)
hero_box = (min(box_x), min(box_y), max(box_x), max(box_y))

# ---- 大招 ----
r3 = []                                                    # 變暗時的速度線，從閃光之後（第 FLASH 格）起：往走路時的杖頭集中
staff = witch.tip(HX, HY, "rest", 0, 0)
assert all(witch.tip(HX, HY, "rest", 0, t) == staff for t in range(STEP_LEN * STEPS * 3)), "走路時杖頭的位置會隨步數變：速度線與觸發的閃光要依步數分開存"
for u in range(ult.FLASH, ult.T1):
    r = Rec(); ult.lines(r, u, *staff, 34 - u * 4); r3.append(layer(r, "lines"))
arr("uint32_t", "GD_LINES", r3)

# 臉部特寫（ult.band）：開頭全圖，再上下往中間收成橫幅。每一格的鏡頭：往左衝出去的位移、圖的第一列與高度、鏡頭的欄與列、是否閉眼、上下是否有亮線。
# game.c 直接照這些值寫畫面、讀原圖，不逐點檢查範圍，所以這裡要確認不會超出
rows = []
for t in range(ult.CUTIN):
    k = t - (ult.CUTIN - ult.OUT); off = -math.floor(140 * (k / ult.OUT) ** 2) if k > 0 else 0
    f = min(1, max(0, (t - ult.FULL + 1) / (ult.SWEEP - ult.FULL)))
    y0 = round(ult.BAND_TOP * f); h = 56 - round((56 - ult.BAND_TOP - ult.BAND_H) * f) - y0
    cx, cy = ult.camera(t); cy = min(cy + ult.CAM_DY, 112 - 56)
    b0, shut, gap, times = ult.BLINK; kk = t - b0
    closed = 0 <= kk < times * (shut + gap) and kk % (shut + gap) < shut
    assert off <= 0 and 0 <= y0 + cy and y0 + h - 1 + cy < 112 and 0 <= cx and cx + W - 1 < 256 and 0 <= y0 and h >= 0 and y0 + h <= H
    rows.append([-off, y0, h, cx, cy, int(closed), int(f > 0)])
arr2("int16_t", "GD_CUT", rows)
# 招式名稱（橫排的符文）：每個亮點（從名稱的左緣算起的欄、列、第幾格起出現），依大招分段；以及每一格名稱的左緣在第幾欄（還沒往左衝時）。
# 一排放得下的靠右、一個一個出現；太長的整串從畫面右邊往左捲，捲到橫幅要衝出去之前最後一個符文剛好靠右。算式和 ult.band 相同，下面逐格核對
rune_pt, rune_at, name_x = [], [0], []
for k in ULTS:
    runes = ult.RUNES[k]; wide = len(runes) * (ult.RW + 2) - 2; long = wide > 122
    for i, g in enumerate(runes):
        assert len(g) == 11 and all(len(r) == ult.RW for r in g)
        for j, r in enumerate(g):
            for a, v in enumerate(r):
                if v:
                    x, y, t0 = i * (ult.RW + 2) + a, ult.NAME_Y + j, ult.NAME_AT + (0 if long else fr(i))
                    assert 0 <= x < 256 and 0 <= y < H and 0 <= t0 < 256; rune_pt.append([x, y, t0])
    rune_at.append(len(rune_pt))
    name_x.append([128 - round((wide + 3) * min(1, max(0, (t - ult.NAME_AT) / (ult.CUTIN - ult.OUT - ult.NAME_AT)))) if long else 128 - wide - 3 for t in range(ult.CUTIN)])
arr("uint16_t", "GD_RUNE_AT", rune_at); arr2("uint8_t", "GD_RUNE", rune_pt); arr2("int16_t", "GD_NAME_X", name_x)


def band_c(t, kind):
    """game.c 的 band() 的做法（只用上面兩個表與特寫圖），用來確認和 ult.band 每一格都相同"""
    f = [[0] * W for _ in range(H)]; off, y0, h, cx, cy, closed, edge = rows[t]; img = ult.SHUT if closed else ult.ART
    for y in range(y0, y0 + h):
        for x in range(W - off): f[y][x] = img[y + cy][x + off + cx]
    for y in (y0 - 1, y0 + h) if edge else ():             # 上下的亮線跟著橫幅一起往左衝出去
        if 0 <= y < H: f[y][:max(0, W - off)] = [1] * max(0, W - off)
    for x, y, t0 in rune_pt[rune_at[kind]:rune_at[kind + 1]]:
        if t >= t0 and 0 <= name_x[kind][t] - off + x < W: f[y][name_x[kind][t] - off + x] = 1
    return f


for n, k in enumerate(ULTS):
    for t in range(ult.CUTIN):
        m.clear(); ult.band(m.px, t, k); assert m.fb == band_c(t, n), f"特寫的橫幅和 game.c 的做法對不上：{k} 第 {t} 格"
m.clear()
art = bytearray(112 * 32)
for y, r in enumerate(ult.ART):
    for x, v in enumerate(r):
        if v: art[y * 32 + x // 8] |= 1 << x % 8
arr("uint8_t", "GD_ART", list(art), 32)                    # 特寫 256x112，每列 32 bytes，低位在左
diff = [(x, y) for y in range(112) for x in range(256) if ult.ART[y][x] != ult.SHUT[y][x]] or [(0, 0)]      # 沒有放特寫圖時兩張都是全黑，仍留一格
sx0, sx1 = min(x for x, _ in diff) & ~7, max(x for x, _ in diff) | 7; sy0, sy1 = min(y for _, y in diff), max(y for _, y in diff)
sw = (sx1 - sx0 + 1) // 8; shut = bytearray(sw * (sy1 - sy0 + 1))
for y in range(sy0, sy1 + 1):
    for x in range(sx0, sx1 + 1):
        if ult.SHUT[y][x]: shut[(y - sy0) * sw + (x - sx0) // 8] |= 1 << (x - sx0) % 8
for k, v in (("GD_SHUT_X0", sx0), ("GD_SHUT_X1", sx1), ("GD_SHUT_Y0", sy0), ("GD_SHUT_Y1", sy1), ("GD_SHUT_STRIDE", sw)): out.append(f"#define {k} {v}")
arr("uint8_t", "GD_SHUT", list(shut), sw)                  # 閉眼：只存和睜眼不同的那一塊

charges = []                                               # 集氣：主角的姿勢有幾種（招式表的 charge），每種各畫一組光點（主角後面）與光球（前面）
for mv in MOVES:
    if mv.charge not in charges: charges.append(mv.charge)
back, front = [], []
for pose in charges:
    assert len(witch.POSES[pose]) == 2 and POSE_ID[(pose, 1, 0)] == POSE_ID[(pose, 0, 0)] + 1; rb, rf = [], []
    for c in range(ult.CHARGE):
        at = witch.tip(HX, HY, pose, c // 3 % 2, 0); assert at == witch.tip(HX, HY, pose, c // 3 % 2, STEP_LEN + 1)
        r = Rec(); ult.charge(r, c, *at, True); rb.append(layer(r, "charge"))
        r = Rec(); ult.charge(r, c, *at, False); rf.append(layer(r, "charge"))
    back.append(rb); front.append(rf)
arr2("uint32_t", "GD_CHARGE_BACK", back); arr2("uint32_t", "GD_CHARGE_FRONT", front)
arr("uint8_t", "GD_ULT_CHARGE", [charges.index(mv.charge) for mv in MOVES])              # 每種大招集氣用第幾組
arr("uint16_t", "GD_ULT_CHARGE_POSE", [POSE_ID[(mv.charge, 0, 0)] for mv in MOVES])      # 集氣時主角的姿勢：這個與下一個，每 3 格輪流

# 各種大招的效果：照招式表一格一格問——怪物畫不畫、主角的姿勢、主角後面（back_art）／前面（front_art）／最上層（top）只跟第幾格有關的特效、
# 畫面震幾點、閃光從哪裡放出來。三層各存成一格一層（整段都沒有東西的那一層不存）；要看遊戲狀態的部分（Move.back、Move.front 多畫的）由 game.c 各招自己的函式即時畫。
# 每一格一個位元組 GD_INFO：低 2 位元＝畫面震幾點、0x04＝怪物照常畫、0x08＝怪物左右亂抖、0x80＝這一格有閃光；
# 每一格的姿勢 GD_UPOSE：GD_POSE 的編號，0x8000＝每 3 拍和下一個姿勢輪流（遊戲時間）
bursts, spots = [("REST", staff)], {("", (int(staff[0]), int(staff[1])))}      # 閃光的位置：觸發大招的那一格是走路時的杖頭；其餘看各種大招
cones = []; ptrs, burst_of = {"BACK": [], "FRONT": [], "TOP": [], "INFO": [], "POSE": []}, []
for mv in MOVES:
    K = mv.kind.upper(); lay = {"BACK": [], "FRONT": [], "TOP": []}; info, poses, at, lit_at = [], [], 255, None
    for c in range(mv.frames):
        ps = ULT_POSE[mv.kind][c]; rb = Rec(); mv.back_art(rb, c) if mv.kind != "hole" else None; rt = Rec(); mv.top(rt, c); got = []
        for name, i, dx in ps:                             # 姿勢會換的那幾格，兩種姿勢各問一次：特效不能跟著變，閃光的位置可以（從杖頭放出來的）
            r = Rec(); amp, flash = mv.front_art(r, c, witch.paint(Rec(), HX + dx, HY, name, i, 0)); got.append((r.d, amp, flash))
        assert all(d == got[0][0] and a == got[0][1] and bool(f) == bool(got[0][2]) for d, a, f in got), f"{mv.kind} 第 {c} 格：只跟第幾格有關的特效不能隨主角的姿勢變"
        rf = Rec(); rf.d, amp, flash = got[0]; assert 0 <= amp <= 3
        if mv.kind == "blizzard":                          # 手臂與法杖繞圈 26 格一循環，和每一格都不同的風雪分開存才省；畫的順序：風雪、手臂（game.c 的 blizzard_front）
            storm_, arm = Rec(), Rec(); ult.blizzard(storm_, c, G); in_front = 2 <= c < ult.STORM and not witch.cone_behind(HX, HY, c)
            if in_front: witch.cone(arm, HX, HY, c)
            assert rf.d == {**storm_.d, **arm.d}, "暴風雪主角前面的東西不是「風雪、手臂」兩層"; rf = storm_; cones.append(layer(arm, "cone"))
        if flash:
            where = [f for d, a, f in got]                 # 閃光連續亮幾格都可以，但要從同樣的位置放出來（不同的位置得改 game.c 的 draw_ult）
            assert lit_at in (None, where), f"{mv.kind}：一種大招的閃光只能從同一個地方放出來"
            if lit_at is None:
                at, lit_at = len(bursts), where
                for j, f in enumerate(where): bursts.append((f"{K}{j}" if len(where) > 1 else K, f)); spots.add((mv.kind, (int(f[0]), int(f[1]))))
        shake = mv.mobs(c)
        info.append(amp | (0 if shake is None else 8 if shake else 4) | (0x80 if flash else 0)); poses.append(POSE_ID[ps[0]] | (0x8000 if len(ps) > 1 else 0))
        for key, r in (("BACK", rb), ("FRONT", rf), ("TOP", rt)): lay[key].append(r)
    for key, rs in lay.items():
        if any(r.d for r in rs): arr("uint32_t", f"GD_{key}_{K}", [layer(r, mv.kind) for r in rs], 12); ptrs[key].append(f"GD_{key}_{K}")
        else: ptrs[key].append("0")
    arr("uint8_t", f"GD_INFO_{K}", info, 32); arr("uint16_t", f"GD_UPOSE_{K}", poses, 24); ptrs["INFO"].append(f"GD_INFO_{K}"); ptrs["POSE"].append(f"GD_UPOSE_{K}"); burst_of.append(at)
arr("uint32_t", "GD_CONE", cones, 12)
for key, v in ptrs.items():                                # 每種大招的表在哪裡（照招式的編號）；0＝這種大招沒有這一層
    out.append(f"static const { {'INFO': 'uint8_t', 'POSE': 'uint16_t'}.get(key, 'uint32_t') } *const GD_ULT_{key}[{len(v)}] = {{{', '.join(v)}}};")
arr("uint8_t", "GD_ULT_BURST", burst_of)                   # 每種大招的閃光是 GD_BURST 的第幾個（255＝沒有）；那一格姿勢會換的話，第二種姿勢用下一個

# ---- 各招即時算要用的表（每招各一段）----
# 光束：光束裡的怪只剩輪廓（game.c 的 ghosts()），要知道每一格、每一欄光束實心部分的半高，以及光束中心在第幾列
core = []
for c in range(ult.EFFECT["beam"]):
    name, i, dx = ULT_POSE["beam"][c][0]; tip = witch.paint(Rec(), HX + dx, HY, name, i, 0); R = ult.width(c)
    core.append([max(-1, math.floor(ult.edge(x - tip[0] - idle.BEAM_DX, R) * .66 - 1)) for x in range(W)])
    cyr = round(tip[1]); assert c == 0 or cyr == cy0, "光束的中心列每一格要相同（game.c 的 ghosts 用 GD_BEAM_CY）"; cy0 = cyr
# 射出去的劍（瞄準哪隻怪是亂數，game.c 即時畫）：劍的形狀、門的位置、發射的順序、各角度的 cos 與 sin。
# 示意程式用浮點算每一點（門 + 方向 × 距離，再用 int() 往 0 捨去）；game.c 用 Q40 的整數，表裡是 cos、sin 的一半放大 2^40（距離以半點為單位）。
# 下面把所有的門、角度、距離、往旁邊的位移都算一遍，確認整數算出來的點和浮點相同（地面以下不畫的判斷也是）
SWORD, SW_L = swords.SHAPES["sword"]; SW_AMAX = 256
assert all(-3 <= v <= 3 for u, v in SWORD) and all(0 <= x < W and 0 <= y < H for x, y, R in swords.GATES)
arr2("int8_t", "GD_SW_SHAPE", [list(q) for q in SWORD]); arr2("uint8_t", "GD_SW_GATE", [[x, y] for x, y, R in swords.GATES])
arr2("uint8_t", "GD_SW_PLAN", [list(q) for q in swords.PLAN])                # 每一把：第幾格發射、哪個門
# 巨劍射出去之後會畫暗點，示意程式是畫在小劍前面；game.c 先貼事先畫好的門與巨劍、再畫小劍，所以那時小劍（飛行、插地、火花）必須都已經不在了
assert max(f for f, i in swords.PLAN) + math.ceil((W + SW_L - 6) / (swords.SPEED * math.cos(math.radians(swords.MAXA)))) + swords.STUCK < swords.BFIRE, "巨劍射出時可能還有小劍：game.c 要改成把巨劍畫在小劍前面"
ANGS = range(swords.MAXA + 1); COSD = [math.cos(math.radians(a)) for a in ANGS]; SIND = [math.sin(math.radians(a)) for a in ANGS]
COSQ = [round(v * 2 ** 39) for v in COSD]; SINQ = [round(v * 2 ** 39) for v in SIND]
arr("int64_t", "GD_SW_COS", COSQ, 6, lambda v: f"{v}LL"); arr("int64_t", "GD_SW_SIN", SINQ, 6, lambda v: f"{v}LL")
arr("double", "GD_SW_COSD", COSD, 4, dbl); arr("double", "GD_SW_SIND", SIND, 4, dbl)


def trunc40(v): return v >> 40 if v >= 0 else -(-v >> 40)


for gx, gy, R in swords.GATES:
    for ang in ANGS[1:]:
        c, s_, ch, sh = COSD[ang], SIND[ang], COSQ[ang], SINQ[ang]
        for a2 in range(2 * SW_AMAX + 1):
            ca, sa, cha, sha = c * (a2 / 2), s_ * (a2 / 2), (gx << 40) + ch * a2, (gy << 40) + sh * a2
            for w2 in range(-6, 8):
                w = w2 / 2; x, y = gx + ca - s_ * w, gy + sa + c * w; tx, ty = cha - sh * w2, sha + ch * w2
                assert int(x) == trunc40(tx) and int(y) == trunc40(ty) and (y < G) == (ty < G << 40), f"劍的整數算法和浮點對不上：門 {gx},{gy} 角度 {ang} 距離 {a2 / 2} 旁邊 {w}"
# 瞄準的角度：示意程式是 round(degrees(atan2(dy, dx))) 加 -3..3 的亂數再夾在 1..MAXA；game.c 用 tan 的門檻數出是第幾度（-3 以下、27 以上不必分）
TANS = [math.tan(math.radians(k + .5)) for k in range(-3, swords.MAXA + 3)]
arr("double", "GD_SW_TAN", TANS, 4, dbl)
rr = random.Random(1)
for _ in range(200000):
    dx, dy = rr.choice((rr.uniform(-20, 130), rr.randint(-40, 260) / 2, 0.0)), rr.randint(-80, 120) / 2
    n = sum(dy > t * dx for t in TANS) - 3 if dx > 0 else 0 if dx == 0 and dy == 0 else swords.MAXA + 3 if dy >= 0 else -3
    for d in range(-3, 4):
        assert max(1, min(swords.MAXA, round(math.degrees(math.atan2(dy, dx))) + d)) == max(1, min(swords.MAXA, n + d)), f"瞄準的角度對不上：{dx} {dy}"
arr("double", "GD_BEAM_PUSH", [float(move_of(idle.Crescent).pushed(c)) for c in range(ult.BEAM)], 4, dbl)      # 主角被後座力往後推了幾點（腳邊的塵土要跟著）
arr2("int8_t", "GD_BEAM_CORE", core)                       # 光束實心部分的半高（每一格、每一欄），-1=沒有
out.append(f"#define GD_BEAM_CY {cyr}")

# ---- 閃光（ult.burst）：從閃光點放射的光線加一圈網點。閃光點是上面問出來的那幾個，各畫一層 ----
burst = []
for n, (label, at) in enumerate(bursts):
    out.append(f"#define GD_BURST_{label} {n}")
    r = Rec(); ult.burst(r, *at); assert r.d and all(r.d.values()); burst.append(layer(r, "burst"))
arr("uint32_t", "GD_BURST", burst)
out.append(f"#define GD_BURST_SPOTS {len(spots)}")          # 閃光一共有幾個不同的（哪種大招、位置）：比對工具用它確認每一個都實際畫到

# ---- 地面打開與黑洞、光弓與壓路機 ----
# 怪的變形（idle.warp）：倍率與角度只跟第幾格有關，每種先畫好存成一張小圖（中心在 32, 32；要蓋住的點，其中哪些亮），game.c 擺位置、加暗邊、裁掉地面以下的
def shape(rows, sx, sy, ang=0.0):
    r_ = Rec(); idle.warp(lambda x, y, v: r_.d.__setitem__((x + 32, y + 32), v), rows, 0, 0, sx, sy, ang, False, 999)
    xs, ys = [x for x, _ in r_.d], [y for _, y in r_.d]; assert max(xs) - min(xs) < 32 and min(xs) > 0 and min(ys) > 0; return layer(r_, "warp")


for k, v in {"CRACK": idle.CRACK, "HANG": idle.HANG, "STEP": idle.STEP, "FALL": idle.FALL, "CLOSE": idle.PIT_CLOSE, "LIFE": idle.PIT_LIFE, "EVERY": idle.PIT_EVERY, "HOP": idle.PIT_HOP, "WAIT": idle.PIT_HANG}.items(): out.append(f"#define GD_PIT_{k} {v}")
SPR_ROWS = [rows for _, rows in SPRITES]                   # 掉下去的怪用當下那一格的圖（編號同 GD_SPR）
arr2("uint32_t", "GD_WARP_HANG", [[shape(rows, 1, 1, a) for a in (0, .10, -.10)] for rows in SPR_ROWS])      # 懸空亂抖：不歪、往一邊歪、往另一邊歪
arr2("uint32_t", "GD_WARP_FALL", [[shape(rows, 1 - .2 * (q / 7), 1 + .32 * (q / 7), side * .5 * (q / 7)) for side in (1, -1) for q in range(8)] for rows in SPR_ROWS])      # 掉下去：越掉越長越歪，0–7 往右、8–15 往左
arr("double", "GD_PIT_UP", [2 * math.sin(min(1, k / 5) * math.pi) + (1 if k > 5 else 0) for k in range(idle.HANG + 2 * idle.STEP + 1)], 4, dbl)      # 懸空第 k 格被彈起來幾點
arr("double", "GD_PIT_LEAP", [5 * math.sin(math.pi * (k / idle.PIT_HOP)) for k in range(idle.PIT_HOP)], 4, dbl)      # 從邊上踏出來時跳多高
for k, v in {"CX": hole.CX, "CY": hole.CY, "GULP": hole.GULP, "FLY": hole.FLY}.items(): out.append(f"#define GD_HOLE_{k} {v}")
arr("uint8_t", "GD_HOLE_GRAB", [int(c in hole.GRAB) for c in range(hole.HOLE)], 40)      # 這一格要不要吸走最前面的一隻
suck = [(max(.12, 1 - v * .95), 5.0 * v * v) for v in (u * u * .6 + u * .4 for u in (k / hole.FLY for k in range(hole.FLY)))]
arr("uint8_t", "GD_HOLE_SMALL", [int(z < .3) for z, a in suck])                          # 縮到這麼小的畫在黑洞後面、沒有暗邊
arr2("uint32_t", "GD_WARP_SUCK", [[shape(rows, z, z, a) for z, a in suck] for rows, _, _ in kinds])
sky_, disk_ = [], []
for c in range(hole.HOLE):
    r1 = Rec(); hole.sky(r1, c); r2 = Rec(); hole.disk(r2, c); r3 = Rec(); move_of(idle.Hole).back_art(r3, c); assert r3.d == {**r1.d, **r2.d}, "黑洞的背後不是「星星沙塵、黑洞」兩層"
    sky_.append(r1.d); disk_.append(layer(r2, "hole"))
stars_ = set.intersection(*(set(d) for d in sky_)); assert all(all(d.values()) for d in sky_)      # 每一格都有的星星只存一份，其餘是沙塵
arr("uint32_t", "GD_HOLE_STARS", [layer(rec(dict.fromkeys(stars_, 1)), "hole")]); arr("uint32_t", "GD_HOLE_DUST", [layer(rec({q: 1 for q in d if q not in stars_}), "hole") for d in sky_], 12); arr("uint32_t", "GD_HOLE_DISK", disk_, 12)

# 光弓：整段只跟第幾格有關（法杖化成的光點、手臂、弓、箭），呼叫招式的 over() 畫好
BOW = move_of(idle.Roller); g0 = idle.Game()


def bow_all(c, again, fly):                                # 呼叫招式的 over()：第 c 格、是不是接著上一箭、箭飛了幾格
    r_ = Rec(); keep_px = (idle.px, camp.px); idle.px = camp.px = r_; g0.bow, g0.again, g0.arrow = c, again, fly
    try: dx = BOW.over(g0)
    finally: idle.px, camp.px = keep_px
    return r_.d, dx


hand_at = lambda c: witch.grip(HX, HY, "bow", bow.pose(c), 0); glint, bows, tip_ = [], [], witch.tip(HX, HY, "rest", 0, 0)
for c in range(bow.LIFE):                                  # 由後到前：法杖化成的光點（接著上一箭時不畫）、手臂與弓、飛出去的箭
    r_ = Rec(); keep_px, camp.px = camp.px, r_
    try: camp.sparkle(tip_[0] + 2, tip_[1] + 4, c if c < 10 else c - bow.REST) if c < 10 or c >= bow.REST else None
    finally: camp.px = keep_px
    glint.append(r_.d); r_ = Rec(); bow.draw(r_, c, hand_at(c), None); bows.append(r_.d)
class Last(Rec):                                           # 箭：bow.draw() 最後才畫，光痕看 (弓的格數 * 3) % (箭的格數 - 1)。畫一次有箭、一次沒箭，箭那一段的寫入就是多出來的
    def __init__(self): super().__init__(); self.log = []

    def __call__(self, x, y, v=1): self.log.append((int(x), int(y), int(v))); super().__call__(x, y, v)


def arrow_only(c, fly, seen={}):
    if (c, fly) not in seen:
        a_, b_ = Last(), Last(); bow.draw(a_, c, hand_at(c), None); bow.draw(b_, c, hand_at(c), fly); assert b_.log[:len(a_.log)] == a_.log
        r_ = Rec(); [r_(*q) for q in b_.log[len(a_.log):]]; seen[c, fly] = r_.d
    return seen[c, fly]


ARROW = 12; MODS = [max(2, k - 1) if 3 <= k <= 10 else 1 for k in range(ARROW)]; HANDS = [next(hand_at(c)[0] for c in range(bow.LIFE) if bow.pose(c) == p_) for p_ in range(len(witch.POSES["bow"]))]
arrows = [[[None] * max(MODS) for _ in range(ARROW)] for _ in range(2)]      # [手的欄位的奇偶][箭的格數][餘數]：以手為準存一份，擺到手的位置，超出右邊的裁掉（剛好 .5 時進位看奇偶，所以分兩份）
for c in sorted(range(bow.LIFE), key=lambda c: hand_at(c)[0]):
    for k in range(ARROW):
        z, x_ = c * 3 % MODS[k], hand_at(c)[0]; d = {(x - x_ + FAR, y): v for (x, y), v in arrow_only(c, k).items()}
        if arrows[x_ % 2][k][z] is None: arrows[x_ % 2][k][z] = d      # 由手最左邊的姿勢開始，那時看得到的最多
        assert {q: v for q, v in arrows[x_ % 2][k][z].items() if q[0] - FAR + x_ < W} == d, f"光箭：弓第 {c} 格、箭第 {k} 格不是同一份圖平移"
for c in range(bow.LIFE):
    for again in (False, True):
        for fly in [None] + list(range(ARROW)):
            d = {}; [d.update(q) for q in (glint[c] if not (again and c < 10) else {}, bows[c], arrow_only(c, fly) if fly is not None else {})]; assert bow_all(c, again, fly)[0] == d, f"光弓第 {c} 格不是三層疊起來"
bow_dx = [bow_all(c, False, None)[1] for c in range(bow.LIFE)]
arr("uint32_t", "GD_BOW_GLINT", [layer(rec(d), "bow") for d in glint], 12); arr("uint32_t", "GD_BOW", [layer(rec(d), "bow") for d in bows], 12); arr("uint8_t", "GD_ARROW_MOD", MODS)
arr2("uint32_t", "GD_ARROW", [[layer(rec(d or {}), "bow") for d in row] for side in arrows for row in side]); arr("uint8_t", "GD_BOW_HAND", HANDS); out.append(f"#define GD_ARROWS {ARROW}")      # 第（手的欄位的奇偶 * GD_ARROWS + 箭的格數）列、第（弓的格數 * 3 % GD_ARROW_MOD）欄；手在第幾欄
arr("int8_t", "GD_BOW_DX", bow_dx); arr("uint8_t", "GD_BOW_POSE", [bow.pose(c) for c in range(bow.LIFE)], 32)
for k, v in {"LIFE": bow.LIFE, "SHOOT": bow.SHOOT, "REST": bow.REST}.items(): out.append(f"#define GD_BOW_{k} {v}")
assert all(witch.grip(HX, HY, "bow", 2, t) == witch.grip(HX, HY, "bow", 2, 0) for t in range(STEP_LEN * STEPS))
arr("uint8_t", "GD_BOW_REACH", [min(W - 4, witch.grip(HX, HY, "bow", 2, 0)[0] + 14 + (k + 1) * bow.SPEED) for k in range(6)])      # 放箭後第幾格光箭飛到哪一欄

# 壓路機：車身（含外圍暗邊、上下抖的兩種）與兩個輪子各 12 種轉法，左右翻面用同一份；座標（離車尾幾點 + CAR_OFF, 螢幕的列）
CAR_OFF = 10; wheels = []                                  # 車身與暗邊會超出車尾幾點；wheels＝（轉幾圈的倍率、螺栓幾顆），後輪、前輪，問 car() 得到
keep_spin = roller.spin; roller.spin = lambda turn, bolts: (wheels.append((turn, bolts)), 0.0)[1]
try: roller.car(1.0, 0)
finally: roller.spin = keep_spin
(K_REAR, N_REAR), (K_FRONT, N_FRONT) = wheels; assert N_REAR != N_FRONT
def car_px(up, front, rear):
    keep_spin = roller.spin; roller.spin = lambda turn, holes: (front if holes == N_FRONT else rear) * 2 * math.pi / holes / 12
    try: P = roller.car(0.0, up * 2)
    finally: roller.spin = keep_spin
    return P


cars = {(up, f, r_): car_px(up, f, r_) for up in (0, 1) for f, r_ in [(k, 0) for k in range(12)] + [(0, k) for k in range(1, 12)] + [(5, 7), (11, 3)]}
turns_f = {q for up in (0, 1) for q in cars[up, 0, 0] if any(cars[up, k, 0].get(q) != cars[up, 0, 0][q] for k in range(12))}; turns_r = {q for up in (0, 1) for q in cars[up, 0, 0] if any(cars[up, 0, k].get(q) != cars[up, 0, 0][q] for k in range(12))}
assert not turns_f & turns_r and all(set(v) == set(cars[k[0], 0, 0]) for k, v in cars.items())
def on_screen(d): return rec({(x + CAR_OFF, G - 1 - y): v for (x, y), v in d.items() if 0 <= G - 1 - y})


fixed = []
for up in (0, 1):
    P = cars[up, 0, 0]; edge = {(x + a, y + b_): 0 for x, y in P for a in (-1, 0, 1) for b_ in (-1, 0, 1) if (x + a, y + b_) not in P and y + b_ >= 0}
    fixed.append(on_screen({**edge, **{q: v for q, v in P.items() if q not in turns_f and q not in turns_r}}))
front_, rear_ = [on_screen({q: cars[0, k, 0][q] for q in turns_f}) for k in range(12)], [on_screen({q: cars[0, 0, k][q] for q in turns_r}) for k in range(12)]
arr("uint32_t", "GD_CAR_BODY", [layer(x, "car") for x in fixed]); arr("uint32_t", "GD_CAR_FRONT", [layer(x, "car") for x in front_], 12); arr("uint32_t", "GD_CAR_REAR", [layer(x, "car") for x in rear_], 12)
roll = []                                                  # 每一格：車的左緣（NONE＝不在畫面上）、車頭是否朝左、前輪與後輪轉到第幾步
for c in range(roller.ROLL):
    if roller.at(c) is None: roll.append([999, 0, 0, 0]); continue
    x0, left = roller.at(c); turn = x0 / 25 if left else -x0 / 25; roll.append([x0, int(left)] + [round(t_ / (2 * math.pi / h_ / 12)) % 12 for t_, h_ in ((turn * K_FRONT, N_FRONT), (turn * 25 / 22 if K_REAR == 25 / 22 else turn * K_REAR, N_REAR))])
arr2("int16_t", "GD_ROLL", roll); arr("uint8_t", "GD_ROLL_FILL", [int(roller.refill(c)) for c in range(roller.ROLL)], 40)      # 這一格怪要不要補進來
for k, v in {"CAR": roller.CAR, "NOSE": roller.NOSE, "REAR": roller.REAR, "OFF": CAR_OFF, "STAY": idle.FLAT_STAY}.items(): out.append(f"#define GD_ROLL_{k} {v}")


def show_c(c):
    """game.c 的 car_draw() 的做法，和 roller.show 逐格核對"""
    r_ = Rec(); x0, left, f, q = roll[c]
    for part in (fixed[c // 2 % 2], front_[f], rear_[q]):
        for (x, y), v in part.d.items(): r_(x0 + (roller.CAR - 1 - (x - CAR_OFF) if left else x - CAR_OFF), y, v)
    d = 1 if left else -1; nose, tail = (x0 + (roller.CAR - 1 - v if left else v) for v in (roller.NOSE, roller.REAR))
    for k in range(10): r_(nose - d * (14 + (c * 3 + k * 5) % 13), G - 1 - (k * 7 + c * 2) % 9)
    for k in range(14): a = (c * 2 + k * 5) % 26; r_(tail + d * (18 + a), G - 1 - round((k * 5 % 11) * a / 26 + (k % 3)))
    return r_.d


for c in range(roller.ROLL):
    if roll[c][0] != 999: r_ = Rec(); roller.show(r_, *[roller.at(c)[0], c, roller.at(c)[1]]); assert r_.d == show_c(c), f"壓路機第 {c} 格和 game.c 的做法不同"
flat = [[(1 + .15 * u, 1 + (3 / len(rows) - 1) * u) for u in ((a + 1) / idle.FLAT_SQ for a in range(idle.FLAT_SQ))] for rows, _, _ in kinds]      # 壓扁：每種怪 x 前幾格的（橫、直）倍率
arr2("uint32_t", "GD_WARP_FLAT", [[shape(rows, sx, sy) for sx, sy in v] for (rows, _, _), v in zip(kinds, flat)])
arr2("double", "GD_FLAT_Y", [[G - len(rows) * sy / 2 - .01 for sx, sy in v] for (rows, _, _), v in zip(kinds, flat)], dbl); arr("double", "GD_FLAT_HALF", [len(rows[0]) * v[-1][0] / 2 for (rows, _, _), v in zip(kinds, flat)], 5, dbl)      # 中心在哪一列、壓到底之後的半寬
out.append(f"#define GD_FLAT_SQ {idle.FLAT_SQ}")
squash = [[(1 + .22 * u, 1 + (3 / len(rows) - 1) * u, G - lift * (1 - u) - len(rows) * (1 + (3 / len(rows) - 1) * u) / 2 - .01) for u in ((a + 1) / idle.SQUASH_SQ for a in range(idle.SQUASH_SQ))] for rows, lift, _ in kinds]      # 直劈壓扁：每種怪 x 前幾格的（橫、直倍率、中心在哪一列）
arr2("uint32_t", "GD_WARP_SQUASH", [[shape(rows, sx, sy) for sx, sy, y in v] for (rows, _, _), v in zip(kinds, squash)]); arr2("double", "GD_SQUASH_Y", [[y for sx, sy, y in v] for v in squash], dbl)
for k, v in {"_SQ": idle.SQUASH_SQ, "": idle.SQUASH}.items(): out.append(f"#define GD_SQUASH{k} {v}")

# ---- 計時器（camp.py）：直接呼叫 Camp.draw() 一格一格畫，把畫面拆成幾段存成圖層；狀態、按鍵、倒數、火勢、哪一格該亮數字由 game.c 自己算 ----
class Tape:
    """跑一次 Camp.draw()，依先後記下畫了什麼：('art', 點)、('fire', 火勢)、('shift', dx, dy)。沒有火的篝火是固定的圖，算在 art 裡；
    背景、數字、怪物、被吹走的東西、資訊列由 game.c 即時畫，這裡跳過。牌子前後、主角前面各切一刀"""
    def __init__(self): self.items, self.rec = [], Rec()

    def cut(self):
        if self.rec.d: self.items.append(("art", self.rec.d))
        self.rec = Rec()

    def art(self, *which):                                 # 把第幾段 art（不給＝全部）依先後疊成一層
        got = [q[1] for q in self.items if q[0] == "art"]; r = Rec()
        for d in (got if not which else [got[i] for i in which if i < len(got)]): r.d.update(d)
        return r

    def of(self, kind): return [q[1:] for q in self.items if q[0] == kind]


def tape(state, c, t=0, **attr):
    g = idle.Game(); q = g.camp; g.t = t; q.state, q.c = state, c; q.end = q.left = q.total = 600.0; tp = Tape()
    for k, v in attr.items(): setattr(q, k, v)
    if state == "out": g.mobs = []
    keep = {k: getattr(camp, k) for k in ("px", "box", "fire", "sign", "clock", "bars", "blank", "dashes")}; ui = dict(camp.ui); hands = (witch.paint, witch.sit); back = stage.camp

    def wrap(fn, before, after):
        def go(*a, **k):
            if before: tp.cut()
            res = fn(*a, **k)
            if after: tp.cut()
            return res
        return go

    def fire(t, level, y=0):
        if level == 0: keep["fire"](t, 0, y)
        else: assert y == 0; tp.cut(); tp.items.append(("fire", level))
    try:
        camp.px = lambda x, y, v=1: tp.rec(x, y, v); camp.box = lambda x, y, w, h, v=1: [camp.px(x + i, y + j, v) for j in range(h) for i in range(w)]
        camp.fire = fire; camp.sign = wrap(keep["sign"], True, True); witch.paint, witch.sit = wrap(hands[0], True, False), wrap(hands[1], True, False)
        camp.clock = camp.bars = camp.blank = camp.dashes = lambda *a, **k: None; stage.camp = lambda *a: None; q.mix = lambda *a: None
        camp.ui.update(shift=lambda f, dx, dy: (tp.cut(), tp.items.append(("shift", dx, dy))), info=lambda *a: None, mob=lambda *a: tp.items.append(("mob",)))
        q.draw(g, 0.0); tp.cut()
    finally:
        for k, v in keep.items(): setattr(camp, k, v)
        camp.ui.clear(); camp.ui.update(ui); witch.paint, witch.sit = hands; stage.camp = back
    return tp


def one(rows, what):
    """每一格最多一個的東西（震動、火勢），沒有就是 0"""
    assert all(len(v) <= 1 for v in rows), what; return [v[0] if v else None for v in rows]


for k, v in {"WAVE": camp.WAVE, "BUILD": camp.BUILD, "OUT": camp.OUT, "HIT": camp.HIT, "CX": camp.CX, "FIRST": camp.FIRST, "MOST": camp.MOST, "RING": camp.RING, "LEVELS": camp.LEVELS, "LOOP": camp.LOOP,
             "PEEK": camp.PEEK, "PEEK_AT": camp.PEEK_AT, "PEEK_LEN": camp.PEEK_LEN, "FACES": len(idle.FACES), "TX": camp.TX, "TY": camp.TY, "DW": camp.DW, "DH": camp.DH}.items(): out.append(f"#define GD_CAMP_{k} {v}")
assert (camp.UP, camp.MAIN, camp.DOWN) == (0, 1, 2)         # 由上到下三顆；keys.c 直接用列的編號
for k, v in {"LONG": camp.LONG, "HOLD": camp.HOLD, "REPEAT": camp.REPEAT}.items(): out.append(f"#define GD_CAMP_{k} {dbl(v)}")
# 衝擊波：地上擴散的橢圓與塵（被吹走的東西畫在它前面）、主角（最前面）、畫面左右震
tp = [tape("wave", c, fly=[], props=[]) for c in range(camp.WAVE)]
assert all(len(q.of("art")) == (1 if c < camp.HIT + 1 else 2) and not q.of("fire") for c, q in enumerate(tp)), "衝擊波的分段和預期不同"
arr("uint32_t", "GD_CAMP_WAVE_GROUND", [layer(q.art(0) if len(q.of("art")) == 2 else Rec(), "camp") for q in tp], 12)
arr("uint32_t", "GD_CAMP_WAVE_HERO", [layer(q.art(len(q.of("art")) - 1), "camp") for q in tp], 12)
sh = one([q.of("shift") for q in tp], "震動"); assert all(v is None or v[1] == 0 for v in sh); arr("int8_t", "GD_CAMP_WAVE_DX", [v[0] if v else 0 for v in sh], 32)


def around(q):
    """火前面與火後面各疊成一層；沒有在燒的話全部疊在一起。回傳（先畫的、火勢、後畫的）"""
    fire = [i for i, v in enumerate(q.items) if v[0] == "fire"]; assert len({q.items[i] for i in fire}) <= 1; last = fire[-1] if fire else len(q.items); a, b_ = Rec(), Rec()
    for i, v in enumerate(q.items):
        if v[0] == "art": (a if i < last else b_).d.update(v[1])
    return a, q.items[fire[0]][1] if fire else 0, b_


# 牌子與篝火落下、坐下：火點著以前（火勢 0）整張在第一層
got = [tape("build", c) for c in range(camp.BUILD)]; ar = [around(q) for q in got]
for c, (q, (a_, lv, b_)) in enumerate(zip(got, ar)):       # 主角每一格都有，另外存成一層：大部分的格相同，只存一份
    if lv == 0: hero_d = q.of("art")[-1][0]; b_.d = hero_d; a_.d = {}; [a_.d.update(v[0]) for v in q.of("art")[:-1]]
arr("uint32_t", "GD_CAMP_BUILD_BACK", [layer(a_, "camp") for a_, lv, b_ in ar], 12); arr("uint32_t", "GD_CAMP_BUILD_HERO", [layer(b_, "camp") for a_, lv, b_ in ar], 12)
arr("uint8_t", "GD_CAMP_BUILD_FIRE", [lv for a_, lv, b_ in ar], 32)
sh = one([q.of("shift") for q in got], "震動"); assert all(v is None or v[0] == 0 for v in sh); arr("uint8_t", "GD_CAMP_BUILD_DY", [v[1] if v else 0 for v in sh], 32)
# 火：每種火勢 LOOP 格（第 0 種＝沒有火）；火星的週期不同，另外查表：第 k 顆在 a = (4 * 格 + 35 * k) % 175（五分之一拍）時的位置，a < 25 * 火勢 + 25 才畫
SPARK = 175; keep_bon = camp.bonfire
arr2("uint32_t", "GD_CAMP_FIRE", [[layer(tape_fire, "fire") for tape_fire in v] for v in [[(lambda r_: (setattr(camp, "px", r_), camp.halo({(camp.FX + x, G - 1 - y): v_ for (x, y), v_ in camp.bonfire(t, lv).items()}), r_)[2])(Rec()) for t in range(camp.LOOP)] for lv in range(camp.LEVELS + 1)]])
camp.px = m.px


def sparks(t, level):
    r_ = Rec(); keep_px, camp.px, camp.bonfire = camp.px, r_, lambda *a: {}
    try: camp.fire(t, level)
    finally: camp.px, camp.bonfire = keep_px, keep_bon
    return r_.d


spark = [[[255, 0]] * SPARK for k in range(5)]
for k in range(5):
    for i in range(SPARK):
        a_ = i / 5; yy = G - 14 - a_ * .7
        if yy > 30: spark[k][i] = [int(camp.FX + 7 * math.sin(k * 2.3 + a_ * .2)), int(yy)]
rr = random.Random(3)
for t in list(range(SPARK * 3)) + [rr.randrange(1 << 31) for _ in range(6000)] + [rr.randrange(1 << 28) * 5 for _ in range(3000)]:
    lv = rr.randrange(camp.LEVELS + 1); want = {tuple(spark[k][(4 * t + 35 * k) % SPARK]) for k in range(5) if lv and (4 * t + 35 * k) % SPARK < 25 * lv + 25}
    assert set(sparks(t, lv)) == want - {(255, 0)}, f"篝火的火星和查表不同：第 {t} 格、火勢 {lv}"
arr2("uint8_t", "GD_CAMP_SPARK", [[v for q in row for v in q] for row in spark])
# 其他固定的圖：設定、暫停時的牌子與主角（剛開始幾格多一圈光點或泡泡破掉）
sets, pauses = [tape("set", c, bump=c) for c in range(20)], [tape("pause", c, bump=c) for c in range(20)]
for name, v in (("SET", sets), ("PAUSE", pauses)):
    d = [around(q)[2] for q in v]; assert all(not around(q)[0].d and around(q)[1] == camp.LEVELS for q in v); n = next(i for i in range(20) if all(x.d == d[-1].d for x in d[i:])); assert n < 15
    arr("uint32_t", f"GD_CAMP_{name}", [layer(x, "camp") for x in d[:n + 1]], 12)
# 倒數：牌子、打瞌睡的主角（點頭到哪裡 x 泡泡大小）與點頭的節奏、Z（78 格一輪）、探頭的怪（每種 PEEK_LEN 格，含驚嘆號）
def cap(fn):                                               # 會經過 mock 直接寫畫面的（怪物）：在全暗與全亮的畫面上各畫一次，兩次相同的點就是畫到的
    fs = []
    for v in (0, 1): m.fb = [[v] * W for _ in range(H)]; fn(); fs.append(m.fb)
    r_ = Rec(); r_.d = {(x, y): fs[0][y][x] for y in range(H) for x in range(W) if fs[0][y][x] == fs[1][y][x]}; m.clear(); return r_


arr("uint32_t", "GD_CAMP_SIGN", [layer(cap(camp.sign), "camp")])
q0 = camp.Camp(); keep_z = camp.zzz; camp.zzz = lambda t: None


def nod_at(t, sound=False):                                # 第 t 格的頭點到哪裡：看 doze() 叫 witch.sit() 時給的 low
    got_, hand = [], witch.sit; witch.sit = lambda px_, x, foot, nod=None, dy=0: (got_.append(nod), hand(px_, x, foot, nod, dy))[1]
    try: cap(lambda: q0.doze(t, sound))
    finally: witch.sit = hand
    assert len(set(got_)) == 1 and got_[0] is not None; return got_[0]


NOD = [nod_at(t) for t in range(camp.NAP)]; assert all(nod_at(t) == NOD[t % camp.NAP] for t in range(camp.NAP, camp.NAP * 3, 7)) and not any(nod_at(t, True) for t in range(camp.NAP)) and max(NOD) == len(witch.SHUT) - 1
out.append(f"#define GD_CAMP_NAP {camp.NAP}"); arr("uint8_t", "GD_CAMP_NOD", NOD, 60)
arr2("uint32_t", "GD_CAMP_DOZE", [[layer(cap(lambda: q0.doze(next(t for t in range(camp.NAP * 2) if NOD[t % camp.NAP] == k and (math.cos(t * 2 * math.pi / 60) <= 0) == big), False)), "camp") for big in (False, True)] for k in range(len(witch.SHUT))])
camp.zzz = keep_z
for t in range(0, 78 * 3): assert cap(lambda: camp.zzz(t)).d == cap(lambda: camp.zzz(t % 78)).d
arr("uint32_t", "GD_CAMP_ZZZ", [layer(cap(lambda: camp.zzz(t)), "camp") for t in range(78)], 12)
q0.end = 1e9; pk = []
for n in range(len(idle.FACES)):
    pk.append([])
    for k in range(camp.PEEK_LEN): q0.slept = camp.PEEK_AT + camp.PEEK * n + k; pk[-1].append(layer(cap(lambda: q0.peek(0.0)), "peek"))
arr2("uint32_t", "GD_CAMP_PEEK_ART", pk)
# 時間到：牌子（含沒有火的篝火）、熄掉的煙、主角（驚醒、跳起來、站著）；開頭畫面左右震
got = [tape("ring", c) for c in range(100)]; smoke, stand = [], []
for q in got: v = [d[0] for d in q.of("art")]; stand.append(v[-1]); smoke.append(v[2] if len(v) == 4 else {}); assert v[0] == got[0].of("art")[0][0] and v[1] == got[0].of("art")[1][0] and len(v) in (3, 4)
arr("uint32_t", "GD_CAMP_RING_BACK", [layer(got[0].art(0, 1), "camp")])
n = next(i for i in range(100) if not any(smoke[i:])); arr("uint32_t", "GD_CAMP_SMOKE", [layer(rec(d), "camp") for d in smoke[:n]], 12); out.append(f"#define GD_CAMP_SMOKE_LEN {n}")
n = next(i for i in range(100) if all(d == stand[-1] for d in stand[i:])); arr("uint32_t", "GD_CAMP_WOKEN", [layer(rec(d), "camp") for d in stand[:n + 1]], 12)
sh = one([q.of("shift") for q in got], "震動"); assert all(v is None or v[1] == 0 for v in sh); n = next(i for i in range(100) if not any(sh[i:])); arr("uint8_t", "GD_CAMP_RING_DX", [v[0] for v in sh[:n]])
# 收場：牌子倒下與篝火、主角（原本坐著或站著）
got = [[tape("out", c, sat=sat) for c in range(camp.OUT)] for sat in (False, True)]
back_d = [[(lambda r_: [r_.d.update(v[0]) for v in q.of("art")[:-(1)]] and r_ or r_)(Rec()).d for q in v] for v in got]; assert back_d[0] == back_d[1]
arr("uint32_t", "GD_CAMP_OUT_BACK", [layer(rec(d), "camp") for d in back_d[0]], 12)
arr2("uint32_t", "GD_CAMP_OUT_HERO", [[layer(rec(q.of("art")[-1][0]), "camp") for q in v] for v in got])
# 倒數的數字：每個字由哪幾段組成（位元 0–6＝a–g）、每段的位置與大小
SEGS = "abcdefg"; arr("uint8_t", "GD_CAMP_SEG", [sum(1 << SEGS.index(q) for q in camp.SEG[str(d)]) for d in range(10)])
seg = []
for q in SEGS:
    keep_seg, camp.SEG = camp.SEG, {"0": q}; d = cap(lambda: camp.digit(40, 20, "0")).d; camp.SEG = keep_seg; xs, ys = [x for x, _ in d], [y for _, y in d]
    seg.append([min(xs) - 40, min(ys) - 20, max(xs) - min(xs) + 1, max(ys) - min(ys) + 1]); assert len(d) == seg[-1][2] * seg[-1][3]
arr2("uint8_t", "GD_CAMP_SEG_BOX", seg)

out.append(f"static const uint8_t GD_BLOB[{len(blob)}] = {{")
for k in range(0, len(blob), 64): out.append(",".join(map(str, blob[k:k + 64])) + ",")
out.append("};")

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "esp32", "main", "game_data.h")
open(path, "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")
print(f"{path}: {os.path.getsize(path)} bytes of C; layers {len(blob)} bytes:", ", ".join(f"{k} {v}" for k, v in stats.items()), file=sys.stderr)
print("主角圖層（含殘影）佔的範圍：第 %d–%d 欄、第 %d–%d 列（%dx%d）" % (hero_box[0], hero_box[2], hero_box[1], hero_box[3], hero_box[2] - hero_box[0] + 1, hero_box[3] - hero_box[1] + 1), file=sys.stderr)
