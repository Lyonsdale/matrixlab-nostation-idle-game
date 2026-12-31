"""'#' 亮、'.' 暗（會遮住背景）、' ' 透明。黑帽與黑袍只畫亮的輪廓、裡面是暗的；白髮和臉是亮的。面向右。
袍子只有一點腰身：前側的腰往內收 1 點。
手臂和法杖依姿勢另外畫，才能做直揮與橫揮。
身體只有一張圖，但會動：上半身前傾後仰、壓低、走路換腳、髮尾與帽尖晃動、下襬後飄，都是把這張圖的各列左右移出來的。"""
import math

BODY = """
      ##
     #.##
      #..#
      #...#
     #.....#
     #######
 ##############
     #.....#
    #########
   ##.#.#.#.##
   ##.#.#.#.##
   ##.#####.##
  ###..###.
  ###.......
 ###.######
 ###.##.###.
 ###.###.##.
 ###..#####.
  ##..#####.
  ## ######.
   # ######
     ######
     ######
     ######
     ..#.#.
     ..#.#.
     ##   ##
""".strip("\n").split("\n")
H = len(BODY)
# 頭部：臉只有 5 點寬 3 列加 3 點的下巴，眼睛是直的 2 點，緊貼在瀏海線下面；
# 白髮整片亮，臉和頭髮之間隔一條暗線；前面那一綹只到下巴的高度，下面留空，才不會和亮的袖子黏在一起
# 身體的中心對齊臉的中心（第 8 欄）：衣服第 5–10 欄、兩條腿在第 7、9 欄。
# 揮杖預備動作也不後仰了：後仰是上半身往左 1 點，身體變窄之後看起來是頭歪掉；只剩整個人往後退 1 點
# 衣服是旗袍，不是長袍：
# 貼身的直筒，胸 6 點、腰 5 點、臀 6 點；整件是亮的；胸口一道斜的暗線是斜襟；下半身是一整片直筒裙，下襬是平的一條、不張開，裙子下面露出兩條 1 點寬的小腿和腳。不畫開衩：只有 6 點寬，任何一道暗線都會把裙子分成兩條腿
SHOULDER = (11, 14)                                        # 肩膀在胸口上方，手臂才不會蓋住胸前的輪廓
# 枯木法杖：座標是「沿杖身往杖頭幾點、往前側幾點」
SPIRAL = [(1, 0), (2, 0), (3, 0), (4, 0), (5, 1), (5, 2), (5, 3), (4, 4), (3, 4), (2, 4), (1, 3), (1, 2), (2, 2), (3, 2)]      # 往前捲進去的漩渦，5x5
BENDS = {3: 1, 4: 1, 5: 1, 9: -1, 10: -1, 11: -1, 15: 1, 16: 1}           # 離杖頭幾點的地方，杖身往前(+)或往後(-)歪 1 點
FEET = ["      ## ##", "       ####"]                    # 走路：兩腳分開、兩腳靠近，交替
FLARE = {13: 1, 14: 1, 15: 2, 16: 2, 17: 3, 18: 3, 19: 2, 20: 1}         # 揮動時左邊的長髮整片往後飄開：各列往後多幾點
BOUNCE = {17: 1, 18: 1, 19: 1}                                           # 走路時髮尾輕輕蓬一下
# 每一格：手的位置、法杖角度（0=朝前、90=朝上、180=朝後）、手以上的長度、手以下的長度、身體往前幾點、法杖是否在身體後面、
#        上半身前傾(+)或後仰(-)幾點、是否壓低身體
REST = ((18, 18), 90, 10, 7, 0, False, 0, 0)
POSES = {                                                  # 握的位置都在法杖中段偏下
    "rest": [REST],
    "v": [((15, 13), 122, 11, 6, -1, False, 0, 0), ((16, 11), 96, 11, 6, 0, False, 0, 0), ((18, 12), 34, 11, 6, 2, False, 2, 1),      # 直揮：後仰舉過頭，往前傾劈下
          ((18, 16), -14, 11, 6, 3, False, 2, 1), ((18, 17), 8, 11, 6, 2, False, 1, 0), ((18, 17), 52, 10, 7, 1, False, 0, 0)],
    "h": [((14, 16), 174, 11, 5, -1, True, 0, 0), ((16, 16), 24, 5, 3, 0, False, 0, 0), ((18, 16), 4, 11, 6, 2, False, 2, 1),           # 橫揮：後仰把杖帶到身後，往前傾平掃
          ((18, 16), -5, 11, 6, 3, False, 1, 1), ((18, 17), 16, 11, 6, 2, False, 1, 0), ((18, 17), 56, 10, 7, 1, False, 0, 0)],
    "cast": [((18, 16), 8, 11, 6, 2, False, 1, 0)],                                                                                       # 按鍵放招：前傾，法杖指向前
    "raise": [((16, 10), 80, 11, 6, 0, False, 0, 0), ((16, 10), 76, 11, 6, 0, False, 0, 0)],                                              # 把法杖高舉向天（隕石、暴風雪集氣）
    "charge": [((18, 15), 25, 11, 6, -1, False, 0, 1), ((18, 15), 27, 11, 6, 0, False, 0, 0)],                                            # 大招集氣：壓低，光球在杖頭。
}
HIT = (2, 3)                                               # 揮擊的第幾格有殘影


def _line(a, b):
    n = max(1, int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 2))
    return {(round(a[0] + (b[0] - a[0]) * i / n), round(a[1] + (b[1] - a[1]) * i / n)) for i in range(n + 1)}


def _lean(lean, row):
    """上半身傾斜：腰以下不動，越往上移越多，頭和帽子移滿 lean 點"""
    return round(lean * min(1, max(0, (22 - row) / 14)))


def _parts(name, i, t=0):
    hand, ang, up, down, dx, behind, lean, crouch = POSES[name][i % len(POSES[name])]
    step = t // 4 % 2                                      # 走路的節拍：每 4 格換腳
    bob = 1 if crouch or (name == "rest" and step) else 0
    c, s = math.cos(math.radians(ang)), -math.sin(math.radians(ang))
    at = lambda u, v: (hand[0] + c * u - s * v, hand[1] + s * u + c * v)          # 沿杖身 u、往前側 v
    low, pts = set(), set()                                # 手以下的一截、手以上的一截
    for k in range(int((up + down) * 2) + 1):
        u = -down + k / 2; (low if u < 0 else pts).add(at(u, BENDS.get(round(up - u), 0) if u > 1.5 else 0))
    pts |= {at(up + du, v) for du, v in SPIRAL}
    rnd = lambda q: {(round(a), round(b)) for a, b in q}
    ox = dx + _lean(lean, hand[1])                         # 手和法杖跟著上半身移動
    return hand, (rnd(low), rnd(pts)), at(up + 3, 2), ox, behind, lean, bob, step, dx


def tip(x, y, name, i=0, t=0):
    """杖頭的位置（畫面座標），特效從這裡出來"""
    hand, wood, head, ox, behind, lean, bob, step, dx = _parts(name, i, t)
    return x + ox + head[0], y + bob + head[1]


def paint(px, x, y, name="rest", i=0, t=0):
    """把小人畫在左上角 (x, y)，t=遊戲的格數（走路換腳、頭髮和帽尖的晃動用）。回傳杖頭的位置"""
    hand, wood, head, ox, behind, lean, bob, step, dx = _parts(name, i, t); floor = y + H
    puff = FLARE if lean >= 1 else BOUNCE if name == "rest" and step else {}          # 頭髮：往前衝時整片往後飄開，走路時髮尾輕輕蓬一下
    hat = -1 if lean >= 2 else 1 if lean < 0 else 0                   # 帽尖慢半拍：往前衝時留在後面

    def dots(pts, halo=True):
        if halo:
            for a, b in pts:
                for u in (-1, 0, 1):
                    for v in (-1, 0, 1):
                        if y + bob + b + v < floor: px(x + ox + a + u, y + bob + b + v, 0)
        for a, b in pts:
            if y + bob + b < floor: px(x + ox + a, y + bob + b, 1)

    def body():
        for j, r in enumerate(BODY):
            if bob and j == 21: continue                   # 壓低：少畫一列，上半身往下 1 點
            if j == H - 1: r = FEET[step]                   # 腳一直在走
            yy = y + j + (bob if j < 21 else 0); xx = x + dx + _lean(lean, j)
            if j < 2: xx += hat
            if j in (23, 24, 25) and lean >= 2: xx -= 1     # 往前衝時裙襬往後飄
            for k, ch in enumerate(r):
                if ch != " ": px(xx + k, yy, int(ch == "#"))
            for e in range(1, puff.get(j, 0) + 1): px(xx + r.index("#") - e, yy, 1)
    dots(wood[0] | wood[1] if behind else wood[0])         # 手以下那一截畫在身體後面，才不會蓋住臉和袍子
    sh = (SHOULDER[0] + _lean(lean, SHOULDER[1]) - _lean(lean, hand[1]), SHOULDER[1])
    arm = _line(sh, hand); dots(arm | {(a, b + 1) for a, b in arm})                         # 袖子兩點粗，從身體後面伸到手，不蓋住胸前的輪廓
    body()
    if not behind: dots(wood[1])
    dots({(hand[0] + a, hand[1] + b) for a in (0, 1) for b in (0, 1)}, False)               # 握住法杖的手
    return x + ox + head[0], y + bob + head[1]


def trail(px, x, y, name, i):
    """揮擊的殘影：直揮是一道由上往下的弧；橫揮是一道扁的弧（從側面看平掃）"""
    if name not in ("v", "h") or i not in HIT: return
    hand, _, _, ox, _, _, bob, _, _ = _parts(name, i); cx, cy = x + ox + hand[0], y + bob + hand[1]; first = i == HIT[0]
    if name == "v":
        a0, a1 = (118, 30) if first else (70, -18)
        for k in range(101):
            u = k / 100; a = math.radians(a0 + (a1 - a0) * u); w = (5 if first else 3) * u ** 1.5 * (1 - u) ** .4
            for q in range(int(w * 2) + 1): px(cx + math.cos(a) * (17 - q / 2), cy - math.sin(a) * (17 - q / 2), 1)
    else:
        a0, a1 = (205, 352) if first else (275, 358)
        for k in range(101):
            u = k / 100; a = math.radians(a0 + (a1 - a0) * u); w = (3 if first else 2) * u ** 1.3 * (1 - u) ** .4
            for q in range(int(w * 2) + 1): px(cx + 1 + math.cos(a) * 16, cy + 1 - math.sin(a) * 4.5 - q / 2, 1)
