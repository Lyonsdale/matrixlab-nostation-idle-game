"""「改過的示意程式」：game/ 原封不動，只把 stage.py（場景）遠景用到的 sin、cos 和「1.2 次方」換成 tools/detmath.py 的定點版本。
esp32/main/game.c 要和這個版本逐點相同；這個版本和原版的差異由 tools/game_check.py 統計。
用法: import game_ref; game_ref.use(True) 換成定點版本，game_ref.use(False) 換回原版。"""
import math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "game")); sys.path.insert(0, HERE)
import stage                                              # noqa: E402
from detmath import dsin, dcos, dpow12, isin, phase, K_SIN      # noqa: E402

ORIGINAL = (stage.math, stage.skyline, stage.clouds)


class DetMath:                                            # 代替 stage.py 裡的 math 模組（太陽的光芒、沙丘的陰影用到）
    pi = math.pi; sin = staticmethod(dsin); cos = staticmethod(dcos)


def skyline(place, u):
    """同 stage.skyline，只有 sin 與「** 1.2」換成定點版本。三角波（雪地）與城鎮不變"""
    if place == "forest": return 29 + (6 * isin(phase(u, K_SIN[13])) + 3 * isin(phase(u, K_SIN[5.3]))) / 1073741824      # 29 + 6 sin(u/13) + 3 sin(u/5.3)
    if place == "snow": return 37 - max(19 * dpow12(stage.tri(u, 46)), 10 * stage.tri(u + 19, 29) + 2)
    if place == "desert":
        y = 35 + (6 * isin(phase(u, K_SIN[21])) + 3 * isin(phase(u, K_SIN[8]))) / 2147483648; p = abs(u % 170 - 60)      # 35 + 3 sin(u/21) + 1.5 sin(u/8)
        return min(y, 25 + p) if p < 12 else y
    return ORIGINAL[1](place, u)


def cloud_edge(u):
    """壞天氣的烏雲下緣在第幾列：4 + int(2.2 sin(u/7) + 1.3 sin(u/2.9) + sin(u/17))，int 是往 0 捨去"""
    v = 22 * isin(phase(u, K_SIN[7])) + 13 * isin(phase(u, K_SIN[2.9])) + 10 * isin(phase(u, K_SIN[17])); d = 10 << 30
    return 4 + (v // d if v >= 0 else -(-v // d))


def clouds(px, t):
    """同 stage.clouds，只有下緣換成整數算"""
    for x in range(stage.W):
        u = x + t * .05; h = cloud_edge(u)
        for y in range(0, h + 1):
            if y == h or (y == h - 1 and int(u) % 3 == 0) or ((x + y) % 2 == 0 and y % 2 == 0): px(x, y)


def use(det): stage.math, stage.skyline, stage.clouds = (DetMath, skyline, clouds) if det else ORIGINAL
