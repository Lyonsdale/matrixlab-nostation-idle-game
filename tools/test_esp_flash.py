"""模擬測試寫入工具：真的鍵盤韌體＋真的電腦端程式（esp_flash.py）＋假的 ESP32。只在電腦上模擬，不碰實機，也不讀 work/esp32_secret（密碼分割區用假的）。
用法: python tools/test_esp_flash.py <情境>
  鍵盤韌體的模擬（要 unicorn、work/build/nostation_espflash.bin）：
    write rewrite bad error lost secure reject idle pcgone    寫入與還原、寫壞、離線、有保護、電腦當掉
    migrate mbad mlost resume back wrongpt                    舊配置 ↔ 加大的配置
    solowrite solo solobad sololost solocut unsolo            出廠空白 → 正式版 → 還原，舊配置 → 正式版（正常、寫壞、離線、寫到一半電腦當掉），正式版 → 舊配置
  不用鍵盤韌體，很快：
    cuts [A A2 A3 B B2 C D]  只跑指定的幾種（真正大小的映像比較慢，可以分開同時跑）
             舊配置 ↔ 正式版的每一個中斷點：斷電後 ESP32 開不開得了機、跑哪一份、重跑能不能接完、改變主意寫另一種行不行
    mix      檔案與配置不合、檔案壞掉：一律在寫入前拒絕
  boot       在 ESP32 模擬器（QEMU，WSL）用真的開機程式驗證 cuts 的判斷。要指定用 qemu、qemusolo 編的映像：OLD=<資料夾> SOLO=<資料夾> python tools/test_esp_flash.py boot
映像：IMG、OLD＝舊版（預設 work/esp32_build/safe-0.1.1，小，跑得快；沒有的話用假的），SOLO＝正式版（沒指定就用 OLD 沒簽章的那一份代替），BIG＝加大的配置。要測真正要寫的檔案就用環境變數指定資料夾
"""
import atexit, contextlib, hashlib, io, os, random, shutil, struct, sys, tempfile, zlib
sys.path.insert(0, 'tools'); import esp_flash as E
SCENES = {'write': 'w', 'rewrite': 'w', 'bad': 'wbad', 'error': 'werr', 'lost': 'wlost', 'secure': 'wsecure', 'idle': 'w', 'pcgone': 'w', 'reject': 'w', 'migrate': 'w', 'resume': 'w', 'back': 'w', 'mbad': 'wbad', 'mlost': 'wlost', 'wrongpt': 'w',
          'solowrite': 'w', 'solo': 'w', 'solobad': 'wbad', 'sololost': 'wlost', 'solocut': 'w', 'unsolo': 'w', 'cuts': '', 'mix': '', 'boot': ''}
if len(sys.argv) < 2 or sys.argv[1] not in SCENES: sys.exit(__doc__)
scene, only = sys.argv[1], sys.argv[2:]; MODE = SCENES[scene]; rd = lambda p: open(p, 'rb').read(); TMP = tempfile.mkdtemp(prefix='ef_'); atexit.register(shutil.rmtree, TMP, True); out = []
def check(name, ok, info=''): out.append(bool(ok)); print('%s  %s %s' % ('通過' if ok else '失敗', name, '' if ok else info), flush=True)

# ---- 映像 ----
def table(csv):                             # esp32/partitions*.csv → partition-table.bin，和 ESP-IDF 產生的逐位元組相同
    T = {'app': 0, 'data': 1}; S = {'factory': 0, 'ota_0': 0x10, 'ota_1': 0x11, 'ota': 0, 'phy': 1, 'nvs': 2}; b = b''
    for l in open(csv, encoding='utf-8'):
        f = [x.strip() for x in l.split(',')]
        if l[0] != '#' and len(f) == 5: b += struct.pack('<HBBII16sI', 0x50AA, T[f[1]], S[f[2]], int(f[3], 0), int(f[4], 0), f[0].encode(), 0)
    return (b + b'\xeb\xeb' + b'\xff' * 14 + hashlib.md5(b).digest()).ljust(0xC00, b'\xff')
def folder(name, boot, pt, app):
    d = TMP + '/' + name; os.mkdir(d)
    for n, b in (('bootloader', boot), ('partition-table', pt), ('app', app)): open('%s/%s.bin' % (d, n), 'wb').write(b)
    return d
def variant(app, k):                        # 內容不同但一樣有效的韌體，代表另一個版本
    a = bytearray(app); n = E.image_len(app)
    for o in range(40, 41 if scene == 'boot' else n - 200, 0x4000): a[o] ^= k; a[o + 1] ^= k      # 成對改，校驗值不變。boot 要真的執行，只改版本資料裡保留不用的欄位；其他情境每 16 KB 都改
    a[n - 32:n] = hashlib.sha256(a[:n - 32]).digest(); E.image_len(bytes(a)); return bytes(a)
def fake(size, seed):                       # 合格的 ESP32-C3 映像，內容是亂數；電腦上沒有編好的舊版時用（編舊版要金鑰）
    b = bytes([0xE9, 1, 2, 0x20]) + bytes(8) + b'\5\0' + bytes(9) + b'\1' + struct.pack('<II', 0x3FC80000, size) + random.Random(seed).randbytes(size); c = 0xEF
    for x in b[32:]: c ^= x
    b += bytes(15 - len(b) % 16) + bytes([c]); return b + hashlib.sha256(b).digest()
SAFE = 'work/esp32_build/safe-0.1.1'
if not os.path.exists(SAFE + '/app.bin'): SAFE = folder('safe', fake(20000, 5), table('esp32/partitions.csv'), fake(0x40000 - 80, 6) + (b'\xe7\2' + b'\xff' * 14).ljust(4096, b'\xff')); print('沒有 safe-0.1.1，用假的舊版映像代替')
IMG = os.environ.get('IMG', SAFE); OLD = os.environ.get('OLD', SAFE); b, p, a = (rd('%s/%s.bin' % (OLD, x)) for x in ('bootloader', 'partition-table', 'app'))
BIG = os.environ.get('BIG') or folder('big', b, table('esp32/partitions_big.csv'), a)
SOLO = os.environ.get('SOLO') or folder('solo', b, table('esp32/partitions_solo.csv'), variant(a[:-4096], 1))
IMG = SOLO if scene == 'solowrite' else IMG; E.SECRET = TMP + '/secret.bin'; open(E.SECRET, 'wb').write(random.Random(9).randbytes(0x4000))
if not os.path.exists(E.BACKUP): E.BACKUP = TMP + '/flash.bin'; open(E.BACKUP, 'wb').write((b'\xff' * 0x50000 + b'\x5a\0\xff\xa5' * 8).ljust(0x400000, b'\xff'))      # 沒有自己的備份時，用一樣的空白內容代替
def device(d, run='ota_1', other=None):     # 照實機的樣子：有 WiFi 設定、其餘亂數。舊配置兩格都有韌體，run＝正在跑的那一格放這個資料夾的韌體，另一格放 other（沒給就是壞的）
    b, p, app, s = E.files(d); L = E.layout(p); f = bytearray(random.Random(1).randbytes(0x400000)); f[0:0x9000] = b.ljust(0x8000, b'\xff') + p.ljust(0x1000, b'\xff')
    if 'factory' in L: f[0x10000:0x10000 + len(app)] = app; return bytes(f)
    for k in ('ota_0', 'ota_1'): f[L[k][0]:L[k][0] + len(app)] = app if k == run else other or bytes(x ^ 0x55 for x in app)
    f[L['secret'][0]:L['secret'][0] + 0x4000] = s; q = struct.pack('<I', 1 + (run == 'ota_1')); f[0x10000:0x12000] = b'\xff' * 0x2000; k = 0x11000 if run == 'ota_1' else 0x10000; f[k:k + 32] = q + b'\xff' * 20 + struct.pack('<II', 2, zlib.crc32(q, 0xFFFFFFFF)); return bytes(f)
def holds(fl, d, slot='ota_0'):             # 快閃的內容就是這個資料夾
    return all(bytes(fl[a:a + len(x)]) == x for a, x in E.plan(*E.files(d), slot))
WIFI = slice(0x9000, 0x10000)

# ---- 開機程式會選哪一份（照 ESP-IDF v5.5.7 的 bootloader_utility.c；boot 情境用真的開機程式驗證）----
def boots(fl):
    """回傳 (分割區, 映像的 SHA-256)，不能開機就是 None。和真的一樣，可能會改寫更新紀錄，所以 fl 要是 bytearray"""
    def ok(a, n):
        try: k = E.image_len(bytes(fl[a:a + n])); return bytes(fl[a + k - 32:a + k])
        except ValueError: return None
    try: L = E.layout(bytes(fl[0x8000:0x8C00]))
    except E.Stop: return None
    if not ok(0, 0x8000): return None
    if 'factory' in L: h = ok(*L['factory']); return h and ('factory', h)
    o = [struct.unpack_from('<I20xII', fl, 0x10000 + 0x1000 * i) for i in (0, 1)]; bad = [q == 0xFFFFFFFF or st in (3, 4) for q, st, _ in o]; crc = [zlib.crc32(struct.pack('<I', q), 0xFFFFFFFF) == c for q, _, c in o]
    good = [o[i][0] for i in (0, 1) if not bad[i] and crc[i]]; n = 0 if all(bad) else (max(good) - 1) % 2 if good else -1
    for i in [*range(n, -1, -1), *range(n + 1, 2)]:
        h = ok(*L['ota_%d' % i])
        if h:
            if all(bad) and all(q == 0xFFFFFFFF or not c for (q, _, _), c in zip(o, crc)): q = struct.pack('<I', i + 1); fl[0x10000:0x11000] = (q + b'\xff' * 20 + struct.pack('<II', 2, zlib.crc32(q, 0xFFFFFFFF))).ljust(0x1000, b'\xff')
            return 'ota_%d' % i, h
    return None

class Quick:
    """代替鍵盤與 ESP32，只做寫入工具用到的部分。每段寫入分成三步：抹除、寫一半、寫完；cut＝做完第幾步就斷電"""
    def __init__(s, fl, cut=None): s.fl = bytearray(fl); s.cut = cut; s.n = s.t = 0; s.buf = bytearray(0x10000); s.j = bytes(40); s.writes = []; s.job(0, bytes(16))
    def job(s, op, h): s.j = struct.pack('<4B3IHBBI', 3, 1, op, 2, 0, 0, 0, 0, 0, 0, 0) + h
    def tick(s):
        s.n += 1
        if s.n == s.cut: raise OSError('斷電')
    def put(s, b): o = int.from_bytes(b[1:4], 'little'); s.buf[o:o + b[4]] = b[5:5 + b[4]]
    def ask(s, b):
        s.t += .003
        if b[0] == 1: o = int.from_bytes(b[1:4], 'little'); d = s.j[o:o + 28]; return bytes([0xFD, 0x7A, 0xAA, len(d)]) + d
        if b[0] == 0x12: return b'\xfd\x7a\xaa' + struct.pack('<I', zlib.crc32(s.buf[:struct.unpack_from('<I', b, 1)[0]]))
        op, a, er, n = struct.unpack_from('<BIII', b, 1); assert b[0] == 0x20 and op in (1, 2) and er and er <= 0x10000 and a + er <= 0x400000 and (op == 1 or a % 0x10000 == er % 4096 == n % 1024 == 0 and n <= er), b.hex()      # 和鍵盤韌體的範圍檢查相同
        if op == 2:
            s.writes.append(a); s.fl[a:a + er] = b'\xff' * er; s.tick(); h = n // 2048 * 1024; s.fl[a:a + h] = s.buf[:h]; s.tick(); s.fl[a:a + n] = s.buf[:n]
        s.job(op, hashlib.md5(s.fl[a:a + er]).digest())
        if op == 2: s.tick()
        return b'\xfd\x7a\xaa' + bytes(29)
    def sleep(s, t): s.t += t
    def now(s): return s.t
def quick(fl, d, cut=None):
    """寫一次。回傳 (停止的原因, 寫完或斷電時的快閃, 寫了哪些位址)"""
    q = Quick(fl, cut)
    with contextlib.redirect_stdout(io.StringIO()):
        try: E.write_image(E.Esp(q), d); r = ''
        except (E.Stop, OSError) as x: r = str(x)
    return r, q.fl, q.writes
def ident(d): x = E.files(d)[2]; n = E.image_len(x); return x[n - 32:n]
def journeys():
    """[(名稱, 開始的快閃, 要寫的資料夾, 寫完會跑哪一格, 可能改變主意要寫的另一種)]"""
    b, p, a, _ = E.files(OLD); prev = variant(a, 2); b2, p2, a2, _ = E.files(SOLO); vb = (lambda x, k: x) if scene == 'boot' else variant; new = folder('next', vb(b2, 4), p2, variant(a2, 4)); keep = quick(device(OLD, other=prev), SOLO)[1]
    return [('A 舊配置跑 ota_1 → 正式版', device(OLD, other=prev), SOLO, 'factory', OLD), ('A2 舊配置跑 ota_0 → 正式版', device(OLD, 'ota_0', prev), SOLO, 'factory', OLD), ('A3 出廠空白 → 正式版', b'\xff' * 0x400000, SOLO, 'factory', OLD),
            ('B 剛換成正式版 → 換回舊配置', keep, OLD, 'ota_1', SOLO), ('B2 只裝過正式版 → 舊配置', device(SOLO), OLD, 'ota_1', SOLO), ('C 舊配置 → 舊配置的另一版', device(folder('cur', vb(b, 8), p, prev), other=variant(a, 8)), OLD, 'ota_0', SOLO), ('D 正式版 → 正式版的另一版', device(SOLO), new, 'factory', OLD)]

if scene == 'cuts':
    check('分割表和 ESP-IDF 產生的相同，KNOWN 認得三種配置', table('esp32/partitions.csv') == rd(OLD + '/partition-table.bin') and [E.KNOWN.get(E.md5(table('esp32/partitions%s.csv' % x).ljust(0x1000, b'\xff')).hex()) for x in ('', '_big', '_solo')] == ['舊配置', '舊配置（加大）', '正式版'])
    total = 0; solo_size = -(-len(E.files(SOLO)[2]) // 4096) * 4096
    for name, f0, d, slot, other in journeys():
        if only and name.split()[0] not in only: continue
        r, fl, w = quick(f0, d); assert not r, r
        check('%s：寫完，跑 %s' % (name, slot), holds(fl, d, slot if slot != 'factory' else 'ota_0') and boots(bytearray(fl)) == (slot, ident(d)) and fl[WIFI] == f0[WIFI] and w[-1] == 0, (boots(bytearray(fl)), [hex(x) for x in w]))
        t = 3 * len(w); log = []; bad = []; total += t - 1
        for c in range(1, t):                              # 最後一步做完就是寫完了
            r, fl, _ = quick(f0, d, c); k = (c - 1) // 3; st = 'boot' if k == len(w) - 1 else 'head' if w[k] == 0x10000 else 'app'; run = boots(fl)      # 斷電後重新開機，可能會改寫更新紀錄
            log.append((st, run and run[0]))
            if '斷電' not in r or fl[WIFI] != f0[WIFI]: bad.append((c, '中斷', r))
            r2, f2, w2 = quick(fl, d)                      # 重跑
            if r2 or boots(bytearray(f2)) != (slot, ident(d)) or f2[WIFI] != f0[WIFI] or len(w2) > len(w) - k + 1: bad.append((c, '重跑', r2, boots(bytearray(f2)), len(w2)))
            r3, f3, _ = quick(fl, other); x = boots(bytearray(f3))      # 改變主意，寫另一種
            if r3 or not x or x[1] != ident(other) or f3[WIFI] != f0[WIFI]: bad.append((c, '改寫另一種', r3, x))
            r4, f4, w4 = quick(f2, d)
            if r4 or (w4 and slot != 'ota_0'): bad.append((c, '寫好後再跑一次卻又寫入', w4))
        check('%s：%d 個中斷點都能重跑接完，也都能改寫另一種，WiFi 設定不變' % (name, t - 1), not bad, bad[:4])
        seen = {st: {x for s, x in log if s == st} for st in ('app', 'head', 'boot')}
        want = {'A ': dict(app={'ota_1'}, head={'ota_1'}, boot={None}), 'A2': dict(app={'ota_0', 'ota_1'}, head={'ota_1'}, boot={None}), 'A3': dict(app={None}, head={None}, boot={None}), 'B ': dict(app=set(), head={None}, boot={None}), 'B2': dict(app={'factory'}, head={None}, boot={None}), 'C ': dict(app={'ota_1'}, head={'ota_0'}, boot={None}), 'D ': dict(app={None}, head={None, 'factory'}, boot={None})}[name[:2]]
        ok = all(seen[k] <= want[k] and (seen[k] or not want[k]) for k in want)
        check('%s：斷電後的狀態和 plan 的說明相同（韌體 %s、0x10000 %s、開機程式 %s）' % (name, *('／'.join(sorted(str(x or '不能開機') for x in seen[k])) or '不用寫' for k in ('app', 'head', 'boot'))), ok, seen)
    check('正式版沒有碰到 0x1E0000 之後（%d KB，上限 1856 KB）' % (solo_size // 1024), solo_size <= 0x1D0000)
    print('共 %d 個中斷點' % total)
elif scene == 'mix':
    b, p, a, s = E.files(OLD); b2, p2, a2, _ = E.files(SOLO); PT = lambda f: (lambda x: (bytes(x) + b'\xeb\xeb' + b'\xff' * 14 + hashlib.md5(x).digest()).ljust(0xC00, b'\xff'))(f(bytearray(p2[:96]))); u32 = lambda o, v: lambda x: x[:o] + struct.pack('<I', v) + x[o + 4:]; flip = lambda x, i: x[:i] + bytes([x[i] ^ 1]) + x[i + 1:]
    for name, args, why in [('有簽章的 App 配正式版的分割表', (b2, p2, a, None), '有簽章'), ('沒簽章的 App 配舊版的分割表', (b, p, a2.ljust(-(-len(a2) // 4096) * 4096, b'\xff'), s), '沒有簽章'), ('正式版 App 後面多了東西', (b2, p2, a2 + b'x' * 100, None), '後面還有別的內容'), ('正式版 App 少了結尾', (b2, p2, a2[:-1000], None), 'app.bin 不正確'), ('正式版 App 壞了 1 個位元', (b2, p2, flip(a2, len(a2) // 2), None), 'SHA-256'),
                            ('舊版 App 壞了 1 個位元', (b, p, flip(a, len(a) // 2), s), 'SHA-256'), ('開機程式壞了 1 個位元', (flip(b2, 5000), p2, a2, None), 'bootloader.bin 不正確'), ('別種晶片的 App', (b2, p2, a2[:12] + b'\x09' + a2[13:], None), '不是 ESP32-C3'), ('換回舊版但沒有密碼分割區', (b, p, a, None), '密碼分割區'), ('App 太大', (b2, PT(u32(72, 0x20000)), a2, None), '超過'),
                            ('分割表檢查碼不符', (b2, flip(p2, 70), a2, None), '檢查碼'), ('WiFi 設定區被搬動', (b2, PT(u32(4, 0xA000)), a2, None), '內容和預期不同'), ('韌體分割區蓋到 WiFi 設定區', (b2, PT(u32(68, 0x8000)), a2, None), '韌體分割區不正確'), ('韌體分割區超出 4 MB', (b2, PT(u32(72, 0x400000)), a2, None), '超出 4 MB'), ('多了一個分割區', (b2, PT(lambda x: x + x[:32].replace(b'nvs\0', b'nv2\0')), a2, None), '內容和預期不同')]:
        try: E.plan(*args); r = '沒有拒絕'
        except E.Stop as x: r = str(x)
        check(name, why in r, r)
    f0 = device(OLD); q = Quick(f0); e = E.Esp(q); k = E.SECRET; E.SECRET = TMP + '/none'; r = quick(device(SOLO), OLD)[0]; check('電腦上沒有密碼檔：不能換回舊版', '找不到' in r, r); r, fl, _ = quick(f0, SOLO); check('電腦上沒有密碼檔：照樣能寫正式版', not r and boots(fl) == ('factory', ident(SOLO)), r); E.SECRET = k
    bad = []
    for a_, n in ((0, 0xA000), (0, 0x10000), (0x9000, 0x1000), (0xF000, 0x1000)):
        try: e.region(a_, b'\1' * n); bad.append(a_)
        except E.Stop: pass
    check('任何碰到 0x9000–0xFFFF 的寫入都拒絕', not bad and not q.writes and q.fl == f0, bad)
    mixed = folder('mixed', b2, p2, a); r, fl, w = quick(f0, mixed); check('不合的資料夾：write 停止，ESP32 完全沒有動', '有簽章' in r and not w and fl == f0, r)
    import make_esp_uf2 as M; check('能不能給別人的檢查：正式版可以，舊版、有簽章的、壞掉的不行', M.leaks(b2, p2, a2) == [] and M.leaks(b, p, a) and M.leaks(b2, p2, a) and M.leaks(b2, p2, flip(a2, 9999)), M.leaks(b2, p2, a2))
    u = M.uf2(M.parts(b2, p2, a2)); at = [int.from_bytes(u[i + 12:i + 16], 'little') for i in range(0, len(u), 512)]; check('正式版的 UF2 不含 0x9000–0xFFFF，也不超過韌體結尾', not [x for x in at if 0x9000 <= x < 0x10000 or x >= 0x10000 + -(-len(a2) // 4096) * 4096])
elif scene == 'boot':
    import re, subprocess, time; from concurrent.futures import ThreadPoolExecutor
    Q = os.path.expanduser(os.environ.get('QEMU', '~/nostation-build/esp/qemu/run'))
    def vm(name, fl, want):
        p = '%s/%s.bin' % (TMP, name); open(p, 'wb').write(fl); lg = p + '.txt'; pr = subprocess.Popen([Q, '-nographic', '-machine', 'esp32c3', '-drive', 'file=%s,if=mtd,format=raw' % p, '-nic', 'user,model=open_eth,restrict=on'], stdin=subprocess.DEVNULL, stdout=open(lg, 'wb'), stderr=subprocess.STDOUT); end = time.time() + 40; got = '逾時'
        while time.time() < end:
            s = rd(lg).decode('utf-8', 'replace'); m = re.search(r'version (\S+), slot (\w+)', s)
            if m: got = m[2]; break
            if len(re.findall('No bootable app|invalid header|Failed to verify partition table|flash read err|Factory app partition is not bootable', s)) >= 2 or 'Checksum failure' in s: got = None; break      # 一直重開機；開機程式只有一半時，晶片內建程式報校驗錯誤後停住
            time.sleep(.1)
        pr.kill(); pr.wait(); return got, bytes(rd(p)[WIFI]) , s[-400:]
    J = [j for j in journeys() if j[0].split()[0] in (only or ('A', 'A2', 'B', 'B2', 'D'))]; todo = []
    for name, f0, d, slot, other in J:
        w = quick(f0, d)[2]; n = 3 * len(w); h = 3 * w.index(0x10000)      # 挑每一階段的代表：開始前、韌體寫到一半、0x10000 那一段的抹除／一半／寫完、開機程式的抹除／一半、寫完
        for c in sorted({0, 2, h // 2, h, h + 1, h + 2, h + 3, n - 2, n - 1, n}): fl = f0 if c == 0 else quick(f0, d, c)[1]; m = boots(bytearray(fl)); todo.append(('%s 第 %d/%d 步' % (name, c, n), fl, m and m[0]))
    t = time.time()
    with ThreadPoolExecutor(8) as ex: R = list(ex.map(lambda i: vm(str(i), todo[i][1], todo[i][2]), range(len(todo))))
    for (name, fl, want), (got, _, lg) in zip(todo, R): check('%s：%s' % (name, want or '不能開機'), got == want, (got, lg))
    print('共 %d 種狀態，%.0f 秒' % (len(todo), time.time() - t))
if not MODE: sys.exit(not all(out))

# ---- 以下用真的鍵盤韌體 ----
sys.argv = ['emu_boot.py', 'work/build/nostation_espflash.bin', '--ms', '100', '--slice', '3000', '--usbh', 'rom-' + MODE, '--out', os.environ.get('TEMP', '/tmp') + '/ef_%s.bin' % scene]
g = {'__name__': 'emu', '__file__': 'tools/emu_boot.py'}
with contextlib.redirect_stdout(io.StringIO()): exec(compile(open('tools/emu_boot.py', encoding='utf-8').read(), 'emu_boot.py', 'exec'), g)
f = g['syms']['tud_hid_n_report'] & ~1; g['uc'].hook_add(g['UC_HOOK_CODE'], g['cap4'], begin=f, end=f)
u = g['usbh']

class T:                                    # 每次來回算 3 ms，每個不回應的封包算 1 ms
    def step(s, ms):
        if g['resets'] or not g['run'](ms): raise OSError('鍵盤離線')
    def ask(s, b): s.step(3); return g['ask4'](bytes([0xFD, 0x7A]) + b)
    def put(s, b): s.k = getattr(s, 'k', 0) + 1; s.k % 4 or s.step(1); g['ask4'](bytes([0xFD, 0x7A]) + b)
    def sleep(s, t): s.step(int(t * 1000))
    def now(s): return g['ticks'] / 1000
t = T(); e = E.Esp(t)
def attempt(*a):
    try: E.main(e, list(a)); return ''
    except (E.Stop, OSError) as x: return str(x)
backup = rd(E.BACKUP)
image_ok = lambda d=None: holds(u.flash, d or IMG)

u.flash[:] = backup
if scene in ('write', 'solowrite'):      # 出廠空白 → 寫入 → 開機看訊息 → 還原成空白
    r = attempt('write=' + IMG, 'log=3', 'verify', 'restore', 'log=1'); check('寫入、開機、還原全部完成', r == '', r)
    check('寫入後會開機，還原後不會', u.booted[0] is True and u.booted[1] is False, u.booted); check('還原後與備份逐位元組相同', u.flash == backup)
    logs = sorted(x for x in os.listdir('work') if x.startswith('esp_run_'))[-2:]; check('收到開機訊息', any(b'alive 3' in rd('work/' + x) for x in logs)); [os.remove('work/' + x) for x in logs]
    try: t.sleep(.2)
    except OSError: pass
    check('完成後立刻回 bootloader', bool(g['resets']) and g['reg'][g['BKP0']] == g['MAGIC'], g['resets'])
elif scene == 'rewrite':
    u.flash[0x9000:0x9010] = b'WiFi settings..!'; u.flash[0x10000:0x10020] = b'\1' * 32; r = attempt('write=' + IMG, 'stay')
    check('重寫成功', r == '' and image_ok(), r); check('保留 WiFi 設定', u.flash[0x9000:0x9010] == b'WiFi settings..!'); check('其他區域不變', u.flash[0x1E0000:0x3A0000] == backup[0x1E0000:0x3A0000])
elif scene in ('bad', 'lost'):
    r = attempt('write=' + IMG, 'stay'); check({'bad': '寫壞的區塊被發現並重寫', 'lost': '寫到一半離線，重連後完成'}[scene], r == '' and image_ok(), r)
elif scene == 'error':
    r = attempt('write=' + IMG); check('持續失敗會停止並說明', '失敗' in r, r); check('開機程式沒有寫入', u.flash[0] == 0xFF)
elif scene == 'secure':
    r = attempt('write=' + IMG); check('有保護就拒絕，完全不寫入', '沒有寫入任何東西' in r and u.wbeg == 0 and u.flash == backup, r)
elif scene == 'reject':
    e.ready(); bad = [(2, 0x1000, 0x1000, 0), (2, 0x400000, 0x1000, 0), (2, 0, 0x20000, 0), (2, 0, 0, 0), (2, 0, 0x1000, 0x2000), (2, 0, 0x1000, 100), (2, 0, 100, 0), (1, 0x3FF000, 0x2000, 0), (1, 0, 0, 0), (0, 0, 0, 0), (9, 0, 0, 0), (2, 0xFFFF0000, 0x10000, 0)]
    check('不合理的工作全部拒絕', all(t.ask(E.struct.pack('<BBIII', 0x20, *x))[2] == 0x55 for x in bad)); check('沒有寫入', u.wbeg == 0)
elif scene == 'idle':                       # 電腦端持續問狀態 40 秒：看門狗應持續延長
    e.ready(); end = t.now() + 40; r = ''
    try:
        while t.now() < end: e.job(); t.sleep(1)
    except OSError as x: r = str(x)
    check('電腦持續下指令時不會中途返回', r == '', r)
    s0 = t.now()
    try: t.sleep(60)
    except OSError: pass
    check('停止下指令後自動返回（%.0f 秒）' % (g['ticks'] / 1000 - s0), g['resets'] == ['看門狗'] and g['ticks'] / 1000 - s0 < 40, g['resets']); check('返回前已讓 ESP32 離開下載模式', u.m == 'normal')
elif scene in ('migrate', 'mbad', 'mlost'):   # 舊配置 -> 加大的配置
    u.flash[:] = f0 = device(OLD); f0 = bytes(f0); seen = []; w = E.write_image; L = E.layout(E.files(BIG)[1]); n = len(E.files(BIG)[2])
    E.write_image = lambda e, d: w(e, d, lambda i, a: seen.append((a, bytes(u.flash[0:0x9000]) == f0[0:0x9000], bytes(u.flash[0x1E0000:0x3A4000]) == f0[0x1E0000:0x3A4000])))
    r = attempt('compare=' + OLD, 'write=' + BIG, 'stay') if scene == 'migrate' else attempt('write=' + BIG, 'stay'); check({'migrate': '換到加大的配置', 'mbad': '換配置途中有寫壞的區塊，被發現並重寫', 'mlost': '換配置途中 ESP32 離線，重連後完成'}[scene], r == '' and image_ok(BIG), r)
    check('最後一段才動開機程式與分割表', [x[0] for x in seen][-1] == 0 and all(x[1] for x in seen[:-1]) and not seen[-1][1], seen[-3:]); check('全程沒有動到舊配置的 ota_1 與密碼', all(x[2] for x in seen), [x[0] for x in seen if not x[2]][:3])
    check('WiFi 設定區與校正資料逐位元組不變', bytes(u.flash[0x9000:0x10000]) == f0[0x9000:0x10000])
elif scene == 'resume':                     # 寫到一半電腦消失，再跑一次：略過已經寫好的，而且隨時斷都沒動到開機程式
    u.flash[:] = f0 = device(OLD); f0 = bytes(f0); n = [0]; put = t.put; parts = E.plan(*E.files(BIG)); total = sum(-(-len(b.rstrip(b'\xff')) // 24) for _, b in parts)
    def dying(b):
        n[0] += 1
        if n[0] > total * .6: raise OSError('電腦端當掉')
        put(b)
    t.put = dying; r = attempt('write=' + BIG, 'stay'); check('中斷時開機程式、分割表、舊的 ota_1、密碼、WiFi 設定都沒動', '當掉' in r and all(bytes(u.flash[a:z]) == f0[a:z] for a, z in ((0, 0x12000), (0x1E0000, 0x3A4000))), r)
    n[0] = 0; w0 = u.wbeg; t.put = lambda b: (n.__setitem__(0, n[0] + 1), put(b)); r = attempt('write=' + BIG, 'stay'); check('重跑後完成，只補還沒寫的', r == '' and image_ok(BIG) and u.wbeg - w0 < len(parts) and n[0] < total * .7, (r, u.wbeg - w0, len(parts), n[0], total))
    w0 = u.wbeg; r = attempt('write=' + BIG, 'stay'); check('已經寫好時再跑一次：完全不寫入', r == '' and u.wbeg == w0, (r, u.wbeg - w0))
elif scene in ('solo', 'solobad', 'sololost'):      # 舊配置 → 正式版
    u.flash[:] = f0 = device(OLD); seen = []; w = E.write_image
    E.write_image = lambda e, d: w(e, d, lambda i, a: seen.append((a, bytes(u.flash[0:0x9000]) == f0[0:0x9000], bytes(u.flash[0x1E0000:0x3A4000]) == f0[0x1E0000:0x3A4000])))
    r = attempt(*['compare=' + OLD] * (scene == 'solo'), 'write=' + SOLO, 'stay'); check({'solo': '換到正式版', 'solobad': '途中有寫壞的區塊，被發現並重寫', 'sololost': '途中 ESP32 離線，重連後完成'}[scene], r == '' and holds(u.flash, SOLO), r)
    check('倒數第二段才寫 0x10000，最後才動開機程式與分割表', [x[0] for x in seen][-2:] == [0x10000, 0] and all(x[1] for x in seen[:-1]) and not seen[-1][1], seen[-3:]); check('全程沒有動到舊的 ota_1 與密碼', all(x[2] for x in seen), [x[0] for x in seen if not x[2]][:3])
    check('WiFi 設定區與校正資料逐位元組不變', bytes(u.flash[WIFI]) == f0[WIFI]); w0 = u.wbeg; r = attempt('compare=' + SOLO, 'write=' + SOLO, 'stay'); check('再跑一次：完全不寫入', r == '' and u.wbeg == w0, (r, u.wbeg - w0))
elif scene == 'solocut':                    # 換到正式版的途中電腦當掉，再跑一次
    u.flash[:] = f0 = device(OLD); put = t.put; parts = E.plan(*E.files(SOLO)); total = sum(-(-len(b.rstrip(b'\xff')) // 24) for _, b in parts); n = [0]
    def dying(b):
        n[0] += 1
        if n[0] > total * .6: raise OSError('電腦端當掉')
        put(b)
    t.put = dying; r = attempt('write=' + SOLO, 'stay'); check('中斷時開機程式、分割表、WiFi 設定、更新紀錄、舊的 ota_1、密碼都沒動', '當掉' in r and all(bytes(u.flash[a:z]) == f0[a:z] for a, z in ((0, 0x20000), (0x1E0000, 0x3A4000))), r)
    t.put = put; w0 = u.wbeg; r = attempt('write=' + SOLO, 'stay'); check('重跑後完成，只補還沒寫的', r == '' and holds(u.flash, SOLO) and 0 < u.wbeg - w0 < len(parts) and bytes(u.flash[WIFI]) == f0[WIFI], (r, u.wbeg - w0, len(parts)))
elif scene == 'unsolo':                     # 正式版 → 舊配置：剛換過來的（ota_1 與密碼還在）、只裝過正式版的
    u.flash[:] = device(OLD); u.flash[0:0x9000] = device(SOLO)[0:0x9000]; x = E.files(SOLO)[2]; u.flash[0x10000:0x10000 + len(x)] = x; f0 = bytes(u.flash)
    r = attempt('write=' + OLD, 'stay'); check('剛換成正式版的，換回舊配置', r == '' and holds(u.flash, OLD, 'ota_1') and bytes(u.flash[WIFI]) == f0[WIFI], r); check('只寫更新紀錄與開機程式兩段', u.wbeg == 2, u.wbeg)
    u.flash[:] = f0 = device(SOLO); r = attempt('compare=' + OLD, 'write=' + OLD, 'compare=' + OLD, 'stay'); check('只裝過正式版的，換回舊配置', r == '' and holds(u.flash, OLD, 'ota_1') and bytes(u.flash[WIFI]) == f0[WIFI], r)
elif scene == 'back':                       # 加大的配置 -> 退回舊配置
    u.flash[:] = f0 = device(BIG); f0 = bytes(f0); r = attempt('write=' + OLD, 'stay'); check('退回舊配置', r == '' and image_ok(OLD), r); check('WiFi 設定區不變', bytes(u.flash[0x9000:0x10000]) == f0[0x9000:0x10000])
elif scene == 'wrongpt':                    # 分割表或檔案不對：一律在寫入之前停止
    import struct; b, p, app, s = E.files(BIG); H = E.hashlib.md5; bad = []
    def pt(f): x = bytearray(p[:32 * 6]); f(x); return (bytes(x) + b'\xeb\xeb' + b'\xff' * 14 + H(bytes(x)).digest()).ljust(0xC00, b'\xff')
    put32 = lambda o, v: (lambda x: x.__setitem__(slice(o, o + 4), struct.pack('<I', v)))
    for name, args in (('檢查碼不符', (b, p[:40] + b'\1' + p[41:], app, s)), ('WiFi 設定區被搬動', (b, pt(put32(4, 0xA000)), app, s)), ('兩格重疊', (b, pt(put32(32 * 5 + 4, 0x200000)), app, s)), ('超出 4 MB', (b, pt(put32(32 * 5 + 4, 0x220000)), app, s)), ('兩格大小不同', (b, pt(put32(32 * 5 + 8, 0x1E0000)), app, s)),
                       ('App 太大', (b, p, app[:4096].ljust(0x1F0000, b'\0') + app[-4096:], s)), ('App 沒有簽章', (b, p, app[:-4096], s)), ('開機程式不對', (b'\0' * 100, p, app, s)), ('密碼檔不對', (b, p, app, s[:-1]))):
        try: E.plan(*args); bad.append(name)
        except E.Stop: pass
    check('9 種不對的檔案都在寫入前拒絕', not bad, bad); check('沒有寫入', u.wbeg == 0)
elif scene == 'pcgone':                     # 寫入途中電腦消失
    n = [0]; put = t.put
    def dying(b):
        n[0] += 1
        if n[0] > 6000: raise OSError('電腦端當掉')
        put(b)
    t.put = dying; r = attempt('write=' + IMG)
    try: t.sleep(60)
    except OSError: pass
    check('電腦中途消失仍會返回', g['resets'] == ['看門狗'], g['resets']); check('開機程式還沒寫入，不會執行半套韌體', u.flash[0] == 0xFF)
check('沒有不允許的操作', not u.err, u.err[:4]); check('主晶片沒有寫自己的快閃', not g['flash_ops'] and not g['romw'])
print('寫入 %d 次、%d 塊，模擬時間 %.0f 秒' % (u.wbeg, u.wblk, g['ticks'] / 1000)); sys.exit(not all(out))
