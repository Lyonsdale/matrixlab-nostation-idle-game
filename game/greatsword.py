"""小招大劍劈砍：法杖化成劍，在手中長大後直接劈下去，劈完縮回去變回法杖；按住時劍留在手上連續劈。
主角每一格的姿勢在 girl.py 的 POSES["blade"]，由 STEPS 產生，所以手、身體和劍一定同步。"""
import math, swords
G = 54; BLADE = swords.moonblade(88, 6); GRIP_U, GAP = 5.8, 2.4; DMG = 3      # 劍的全長、握在劍柄的哪一格
# 每一格：（大小, 劍的角度 90＝朝上, 往前跨幾點, 前傾, 壓低）。長大 5 格、蓄勢 1 格、劈下 2 格，第 8 格劈到底
RISE = [(.4, 68, 0, 0, 0), (.55, 76, 0, -1, 0), (.72, 84, 0, -2, 0), (.88, 91, 0, -3, 0), (1, 96, 0, -3, 0), (1, 99, -1, -4, 0)]
CUT = [(1, 74, 2, 1, 0), (1, 28, 5, 5, 1)]
FLAT, HOLD = (1, 1, 7, 7, 3), 5                  # 劈到底、停幾格
BACK = [(.8, 14, 5, 5, 1), (.55, 32, 3, 2, 0), (.32, 52, 1, 1, 0)]      # 縮回去、變回法杖
LIFT = [(1, 22, 5, 4, 1), (1, 60, 2, 1, 0), (1, 86, 0, -2, 0), (1, 97, -1, -3, 0)]      # 按住：直接再舉起來
STEPS = RISE + CUT + [FLAT] * HOLD + BACK + LIFT
HIT = len(RISE) + len(CUT); OFF = HIT + HOLD; LIFE = OFF + len(BACK); END = LIFE + len(LIFT)


def after(k, hold):
    """下一格"""
    if hold and k == OFF - 2: return LIFE       # 停 4 格就再舉起來
    if k == END - 1: return len(RISE)
    return k + 1 if k + 1 != LIFE and k + 1 < END else None


def draw(put, k, left, top):
    """left, top＝主角左上角。回傳畫面震幾點"""
    import girl; hands = lambda i: girl._swing_at(left, top, *girl.twin("blade", i))[2]      # 後手的位置
    sc, ang = STEPS[k][:2]; L = 88
    def way(i): a = math.radians(STEPS[i][1]); return hands(i), math.cos(a), -math.sin(a)
    if len(RISE) <= k <= HIT + 1:                # 劍尖掃過的弧：從上一格到這一格，越靠近這一格越粗
        i0 = len(RISE) - 1 if k == len(RISE) else k - 1 if k <= HIT else HIT - 1; (h0, *_), (h1, *_) = way(i0), way(min(k, HIT)); a0, a1 = STEPS[i0][1], STEPS[min(k, HIT)][1]
        for n in range(121):
            t = n / 120; a = math.radians(a0 + (a1 - a0) * t); x, y = h0[0] + (h1[0] - h0[0]) * t, h0[1] + (h1[1] - h0[1]) * t
            for r in range(round(L - GRIP_U) - round((9 if k <= HIT else 4) * t), round(L - GRIP_U) + 1):
                if y - math.sin(a) * r < G and (k <= HIT or (n + r) % 2 == 0): put(round(x + math.cos(a) * r), round(y - math.sin(a) * r), 1)
    (hx, hy), c, s = way(k); swords.etched(put, BLADE, hx - c * GRIP_U * sc, hy - s * GRIP_U * sc, c, s, sc, G)
    girl.twin_arms(put, left, top, girl.twin("blade", k), False, GAP * sc)      # 兩手緊靠著，都握在劍首和護手之間的握把上
    if HIT <= k < HIT + 5:                       # 劈到底：地面往上噴的短線
        j = k - HIT
        for n in range(8):
            bx = hx + 26 + n * 8 + n * 5 % 3
            for r in range(3 + j * 2, 7 + j * 2 + n * 7 % 4): put(round(bx + (n % 3 - 1) * r * .4), round(hy - 6 - r), 1)
        return (2, 2, 1, 0, 0)[j]
    return 0
