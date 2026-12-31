"""大格數（實機連續開好幾天）時的天空：C 和示意程式（原版、改過的）逐點比。sky_t.py <倉庫副本> <執行檔>"""
import sys, random, subprocess, multiprocessing
sys.path.insert(0, sys.argv[1] + "/tools"); import game_ref, stage
def one(a):
    p, d, t, raw = a; out = []
    for det in (False, True):
        game_ref.use(det); fb = [[0] * 128 for _ in range(56)]
        def px(x, y, v=1):
            x, y = int(x), int(y)
            if 0 <= x < 128 and 0 <= y < 56: fb[y][x] = v
        stage.sky(px, stage.TIMES[d], t, lambda x: 57, stage.PLACES[p]); out.append(sum(fb[y][x] != raw[y * 128 + x] for y in range(56) for x in range(128)))
    return p, d, t, out
if __name__ == "__main__":
    r = random.Random(4); ts = [r.randrange(3600, 7_800_000) for _ in range(1500)] + [r.randrange(520_000) * 15 for _ in range(1500)] + list(range(0, 400))
    q = [(p, d, t) for t in ts for p, d in ((0, 1), (2, 1), (0, 0), (0, 2))]
    raw = subprocess.run([sys.argv[2]], input="".join("%d %d %d\n" % x for x in q).encode(), capture_output=True).stdout; assert len(raw) == 7168 * len(q)
    with multiprocessing.Pool(8) as pool: res = pool.map(one, [(*x, raw[i * 7168:(i + 1) * 7168]) for i, x in enumerate(q)], chunksize=100)
    for name, k in (("雪地大雪", (0, 1)), ("下雨", (2, 1)), ("白天", (0, 0)), ("晚上", (0, 2))):
        v = [x for x in res if x[:2] == k]; print(name, len(v), "格；和原版不同", sum(x[3][0] for x in v), "點；和改過的不同", sum(x[3][1] for x in v), "點", [x[2] for x in v if any(x[3])][:5])
