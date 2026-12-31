"""用法: python -X utf8 work/game/readsheet.py
每個小人各自找最合的格距與起點（讓取樣點落在格子中央、灰色的點最少），結果寫到 work/game/sheet/<名稱>.txt（'#' 亮、'.' 暗），並輸出檢查圖 sheet.png。
圖不改動，只是照格子讀出來；第三排的小人比上面兩排大（約 47 點高），原樣取出。"""
import os, sys
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); im = Image.open(os.path.join(HERE, "witch_sheet.webp")).convert("L"); W, H = im.size; P = im.load()
BOXES = {"walk0": (70, 249, 37, 242), "walk1": (340, 505, 39, 242), "walk2": (602, 765, 39, 242), "walk3": (882, 1082, 39, 242),
         "cast0": (60, 266, 316, 522), "cast1": (322, 540, 316, 522), "cast2": (581, 839, 294, 522), "cast3": (870, 1113, 315, 522), "cast4": (1128, 1372, 315, 522), "cast5": (1407, 1693, 314, 522),
         "act0": (51, 227, 611, 861), "act1": (320, 505, 610, 860), "act2": (583, 822, 611, 865), "act3": (884, 1119, 615, 865), "act4": (1163, 1395, 661, 865), "act5": (1458, 1629, 611, 865)}
def read(box):
    x0, x1, y0, y1 = box; best = None
    for k in range(505, 560, 3):                      # 格距 5.05–5.59
        pitch = k / 100
        for ox in range(0, 6):
            for oy in range(0, 6):
                nx, ny = int((x1 - x0 + 1 - ox) / pitch) + 1, int((y1 - y0 + 1 - oy) / pitch) + 1; bad = 0; g = []
                for j in range(ny):
                    row = []; yy = min(H - 1, int(y0 + oy + (j + .5) * pitch))
                    for i in range(nx):
                        v = P[min(W - 1, int(x0 + ox + (i + .5) * pitch)), yy]; bad += 60 < v < 195; row.append(v >= 128)
                    g.append(row)
                if best is None or bad < best[0]: best = (bad, pitch, ox, oy, g)
    bad, pitch, ox, oy, g = best
    while g and not any(g[0]): g.pop(0)
    while g and not any(g[-1]): g.pop()
    l = min(r.index(True) for r in g if any(r)); r_ = max(len(r) - 1 - r[::-1].index(True) for r in g if any(r))
    return [row[l:r_ + 1] for row in g], pitch, bad
os.makedirs(os.path.join(HERE, "sheet"), exist_ok=True); out = {}
for name, box in BOXES.items():
    g, pitch, bad = read(box); out[name] = g
    open(os.path.join(HERE, "sheet", name + ".txt"), "w", newline="\n").write("\n".join("".join("#" if v else "." for v in r) for r in g) + "\n")
    print("%s  %dx%d 點  格距 %.2f  不確定的點 %d（%.1f%%）" % (name, len(g[0]), len(g), pitch, bad, 100 * bad / (len(g) * len(g[0]))))
Z = 4; rows = [[n for n in out if n.startswith(p)] for p in ("walk", "cast", "act")]
sheet = Image.new("RGB", (max(sum(len(out[n][0]) + 4 for n in r) for r in rows) * Z + 8, sum(max(len(out[n]) for n in r) + 4 for r in rows) * Z + 8), (8, 12, 20)); px = sheet.load(); y = 4
for r in rows:
    x = 4; h = max(len(out[n]) for n in r)
    for n in r:
        g = out[n]
        for j, row in enumerate(g):
            for i, v in enumerate(row):
                if v:
                    for a in range(Z):
                        for b in range(Z): px[(x + i) * Z + a, (y + h - len(g) + j) * Z + b] = (190, 228, 255)
        x += len(g[0]) + 4
    y += h + 4
sheet.save(os.path.join(HERE, "sheet.png"))
