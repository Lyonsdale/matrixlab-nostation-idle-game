"""場景遠景用的定點數學：sin、cos、x 的 1.2 次方。只用整數運算，所以 Python、電腦上的 gcc、ESP32 算出來每個位元都相同，
而且 ESP32-C3 沒有浮點運算器，整數比浮點快很多。esp32/main/game.c 的 split/phase/isin/pow12 是同一套算法。
誤差約 3e-9，只在結果離「四捨五入的邊界」不到 1e-7 點時才會和 math.sin 的結果差 1 點（tools/game_check.py stat 會統計）。"""
import math
from decimal import Decimal, getcontext

getcontext().prec = 60
PI = Decimal("3.14159265358979323846264338327950288419716939937510")
SIN = [round(math.sin(i * math.pi / 2048) * (1 << 30)) for i in range(1025)]       # 0–90 度，Q30
POW = [round((i / 1024) ** 1.2 * (1 << 30)) for i in range(1027)]                  # (i/1024)^1.2，Q30
K2PI = round(2 * math.pi * (1 << 28))
assert all(POW[i + 2] - 2 * POW[i + 1] + POW[i] >= 0 for i in range(1025))


def per(period): return int((Decimal(2) ** 64 / Decimal(period)).to_integral_value())      # 2^64 / 週期


K_TURN = per(2 * PI)                                                   # sin、cos 的週期是 2π
K_SIN = {d: per(Decimal(d) * 2 * PI) for d in (13, 5.3, 21, 8, 7, 2.9, 17)}        # sin(u / d)；後三個是壞天氣的烏雲


def split(u):
    """u = M * 2^e，M 是不到 2^53 的整數。負數、無限大、不是數字都當成 0"""
    if not 0.0 <= u < math.inf: return 0, 0
    m, x = math.frexp(u); return int(m * 9007199254740992.0), x - 53


def phase(u, k):
    """u 除以週期後的小數部分，乘上 2^32 取整數（k = 2^64 / 週期）"""
    M, e = split(u)
    return ((M * k) >> (32 - e)) & 0xffffffff if e <= 32 else 0


def isin(p):
    """sin，輸入是 phase() 的結果（一圈 2^32），輸出 Q30 整數"""
    q, r = p >> 30, p & 0x3fffffff
    if q & 1: r = 0x40000000 - r
    i, d = r >> 20, r & 0xfffff
    D = (d * K2PI) >> 28                         # 剩下的小角度，Q32 弧度
    D2 = (D * D) >> 32
    cosd = (1 << 32) - (D2 >> 1)
    sind = D - ((D2 * D) >> 32) // 6
    s = (SIN[i] * cosd + SIN[1024 - i] * sind) >> 32
    return -s if q >= 2 else s


def icos(p): return isin((p + 0x40000000) & 0xffffffff)


def dsin(x): return isin(phase(x, K_TURN)) / 1073741824


def dcos(x): return icos(phase(x, K_TURN)) / 1073741824


def dpow12(w):
    """w 的 1.2 次方，0 <= w <= 1"""
    if not w > 0.0: return 0.0
    if w >= 1.0: return 1.0
    n = int(w * 1073741824.0); i, f = n >> 20, n & 0xfffff
    a, b, c = POW[i], POW[i + 1], POW[i + 2]
    r = a + (((b - a) * f) >> 20) - (((c - 2 * b + a) * f * ((1 << 20) - f)) >> 41)
    return r / 1073741824


if __name__ == "__main__":
    import random
    r = random.Random(1); xs = [r.uniform(0, 5000) for _ in range(200000)]
    print("max error: sin %.2e, cos %.2e, sin(u/13) %.2e, pow1.2 (0.15..1) %.2e" % (
        max(abs(dsin(x) - math.sin(x)) for x in xs), max(abs(dcos(x) - math.cos(x)) for x in xs),
        max(abs(isin(phase(x, K_SIN[13])) / 2 ** 30 - math.sin(x / 13)) for x in xs),
        max(abs(dpow12(x / 5000) - (x / 5000) ** 1.2) for x in xs if x > 750)))
