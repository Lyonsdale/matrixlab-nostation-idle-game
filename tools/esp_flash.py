"""經由鍵盤主晶片寫入、核對、還原 ESP32（Windows，raw HID）。計畫見 docs/build.md、docs/esp-boot.md。
鍵盤必須執行 nostation_espflash 韌體。停止下指令約 10 秒後它會結束，再約 30 秒自動回到 bootloader。
用法: python tools/esp_flash.py <動作> [<動作> ...]     依序執行，全部完成後讓鍵盤回 bootloader
  compare=<資料夾> 只比對 ESP32 現在的內容和這個資料夾的檔案（不寫入），並說出現在是哪一種配置
  write=<資料夾>   寫入這個資料夾的 bootloader.bin、partition-table.bin、app.bin，保留 WiFi 設定。位址照資料夾裡的分割表，兩種配置都可以，也可以互換：
                     正式版（solo）：只有一份韌體，沒有簽章與密碼，任何一台都能寫
                     舊版（wifi、safe）：App 要有簽章，另外寫入密碼分割區 work/esp32_secret/secret.bin 與更新紀錄
                   中斷了就再執行一次同樣的指令，已經寫好的會略過
  restore          還原成備份 work/esp32_backup/flash.bin（出廠時的內容），並核對整顆。**WiFi 設定也會清掉**
  verify           只核對整顆是否與備份相同（不寫入）
  log=<秒數>       讓 ESP32 正常開機，收下訊息並存檔
  stay             完成後不要立刻回 bootloader
"""
import hashlib, os, struct, sys, time, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from make_esp_uf2 import image_len
CMD, REGION, BLOCK = 0x7A, 0x10000, 1024
J_MD5, J_WRITE, J_RUN, J_DOWNLOAD, J_BOOT = 1, 2, 3, 4, 5
KEEP = (0x9000, 0x7000)                     # WiFi 設定、無線校正：除了 restore 一律不寫，寫入前後核對
BACKUP, SECRET = 'work/esp32_backup/flash.bin', 'work/esp32_secret/secret.bin'
md5 = lambda b: hashlib.md5(b).digest()

class Stop(Exception): pass

class Esp:
    """t 需提供 ask(內容)->回覆、put(內容)、sleep(秒)、now()"""
    def __init__(s, t): s.t = t
    def pull(s, sub, off, size):
        o = bytearray()
        while len(o) < size:
            r = s.t.ask(struct.pack('<BI', sub, off + len(o))[:4])
            if r[2] != 0xAA or not r[3]: break
            o += r[4:4 + r[3]]
        return bytes(o[:size])
    def job(s):
        b = s.pull(1, 0, 40)
        if len(b) < 40 or b[0] != 3: raise Stop('鍵盤上執行的不是寫入工具')
        v, ready, op, st, addr, er, ln, seq, rs, lg, ll = struct.unpack_from('<4B3IHBBI', b); return dict(ready=ready, op=op, state=st, seq=seq, restarts=rs, logging=lg, log_len=ll, md5=b[24:40])
    def ready(s, t=25):
        end = s.t.now() + t
        while s.t.now() < end:
            if s.job()['ready']: return
            r = s.pull(0, 0, 44)
            if r[1] == 14: raise Stop('無法準備好寫入（結果 %#x，指令 %#x，狀態 %d/%d）。沒有寫入任何東西。' % (*struct.unpack_from('<H', r, 8), r[16], r[17], r[18]))
            s.t.sleep(.1)
        raise Stop('等不到 ESP32 進入下載模式')
    def run(s, op, addr=0, erase=0, size=0, t=60):
        if s.t.ask(struct.pack('<BBIII', 0x20, op, addr, erase, size))[2] != 0xAA: raise Stop('鍵盤拒絕工作 %d（位址 %#x）' % (op, addr))
        end = s.t.now() + t
        while s.t.now() < end:
            j = s.job()
            if j['state'] == 2: return j
            if j['state'] == 3: raise Stop('工作 %d 失敗（位址 %#x，第 %d 塊，重試 %d 次）' % (op, addr, j['seq'], j['restarts']))
            s.t.sleep(.02)
        raise Stop('工作 %d 逾時（位址 %#x）' % (op, addr))
    def region(s, addr, data, wipe=False):
        """抹除並寫入一段（尾端補 FF），由 ESP32 計算 MD5 核對；不符就重寫，最多 3 次。wipe=True 才准碰 WiFi 設定區（只有 restore 用）"""
        erase = -(-len(data) // 4096) * 4096
        if not wipe and addr < sum(KEEP) and addr + erase > KEEP[0]: raise Stop('拒絕寫入 WiFi 設定區（位址 %#x，%d bytes）' % (addr, erase))
        want = md5(data.ljust(erase, b'\xff'))
        body = data.rstrip(b'\xff'); body = data[:-(-len(body) // BLOCK) * BLOCK].ljust(-(-len(body) // BLOCK) * BLOCK, b'\xff')
        for n in range(3):
            for k in range(3):
                for i in range(0, len(body), 24): s.t.put(struct.pack('<BI', 0x11, i)[:4] + bytes([len(body[i:i + 24])]) + body[i:i + 24])
                if not body or struct.unpack_from('<I', s.t.ask(struct.pack('<BI', 0x12, len(body))), 3)[0] == zlib.crc32(body): break
            else: raise Stop('傳到鍵盤的資料核對不符')
            if s.run(J_WRITE, addr, erase, len(body))['md5'] == want: return n
        raise Stop('位址 %#x 寫入後核對不符' % addr)
    def md5(s, addr, size): return s.run(J_MD5, addr, size)['md5']

def progress(i, n, t0, now): print('\r  %3d%%  %.0f 秒' % (100 * i // n, now - t0), end='\n' if i == n else '', flush=True)

# 裝置上現在的分割表（0x8000 起 4 KB）的 MD5。只能算 MD5、不能讀內容，所以用比的；改了 esp32/partitions*.csv 要跟著改，測試會核對
KNOWN = {'71e9c48d501370c48cc75431329ed687': '正式版', '8873e353f1535fd132269a57e0b67db9': '舊配置', 'e74d6a7f3f20a93840cc9d879ffe053f': '舊配置（加大）'}

def current(e):
    """裝置現在是哪一種配置；不認得（空白、寫到一半、別的配置）回傳 None"""
    return KNOWN.get(e.md5(0x8000, 0x1000).hex())

def layout(pt):
    """讀分割表（partition-table.bin），回傳 {名稱: (位址, 大小)}；和韌體假設不合就停止"""
    if pt[:2] != b'\xaa\x50' or len(pt) > 0x1000: raise Stop('partition-table.bin 不正確')
    r, i = {}, 0
    while pt[i:i + 2] == b'\xaa\x50': _, t, st, a, n, name, _ = struct.unpack_from('<HBBII16sI', pt, i); r[name.rstrip(b'\0').decode()] = (a, n, t, st); i += 32
    if pt[i:i + 2] != b'\xeb\xeb' or pt[i + 16:i + 32] != md5(pt[:i]): raise Stop('分割表的檢查碼不符')
    want = {'nvs': (0x9000, 0x6000, 1, 2), 'phy_init': (0xF000, 0x1000, 1, 1)}                  # 這兩個不能搬：WiFi 設定要原地保留
    solo = 'factory' in r
    if not solo: want['otadata'] = (0x10000, 0x2000, 1, 0)
    if any(r.get(k) != v for k, v in want.items()) or set(r) != {*want, *(('factory',) if solo else ('secret', 'ota_0', 'ota_1'))}: raise Stop('分割表的內容和預期不同')
    if solo:
        if r['factory'][0] != 0x10000 or r['factory'][2:] != (0, 0): raise Stop('分割表的韌體分割區不正確')
    elif r['ota_0'][0] != 0x20000 or r['ota_0'][2:] != (0, 0x10) or r['ota_1'][2:] != (0, 0x11) or r['ota_0'][1] != r['ota_1'][1] or r['secret'][1:] != (0x4000, 1, 2): raise Stop('分割表的韌體或密碼分割區不正確')
    if any(r[k][0] % REGION or r[k][1] % REGION for k in ('factory', 'ota_0', 'ota_1') if k in r): raise Stop('韌體分割區沒有對齊 64 KB')
    v = sorted((a, a + n) for a, n, *_ in r.values())
    if any(x[1] > y[0] for x, y in zip(v, v[1:])) or v[-1][1] > 0x400000: raise Stop('分割區重疊或超出 4 MB')
    return {k: x[:2] for k, x in r.items()}

def check(boot, pt, app, sec):
    """檔案和配置合不合；不合就停止，這時還沒有寫入任何東西。回傳 layout"""
    L = layout(pt); size = L['factory' if 'factory' in L else 'ota_0'][1]
    def length(b, name):
        try: return image_len(b)
        except ValueError as x: raise Stop('%s 不正確：%s' % (name, x))
    if length(boot, 'bootloader.bin') > 0x8000 or len(boot) > 0x8000: raise Stop('bootloader.bin 太大')
    if len(app) > size: raise Stop('app.bin 有 %d KB，超過這個配置的 %d KB' % (len(app) // 1024, size // 1024))
    signed = len(app) % 4096 == 0 and app[-4096:-4094] == b'\xe7\x02'                            # 0xE7 0x02 = 第 2 版簽章區塊，在映像後面自成 4 KB
    if 'factory' in L:
        if length(app, 'app.bin') != len(app): raise Stop('app.bin %s，和正式版（只有一份韌體）的分割表不合' % ('有簽章，是舊版的韌體' if signed else '後面還有別的內容'))
    else:
        if not signed: raise Stop('app.bin 沒有簽章，和舊版的分割表不合')
        if length(app, 'app.bin') != len(app) - 4096: raise Stop('app.bin 不正確：長度不對')
        if not sec or len(sec) != 0x4000: raise Stop('換回舊版需要密碼分割區 %s（16 KB）' % SECRET)
        if L['secret'][0] != 0x12000 and L['secret'][0] % REGION: raise Stop('密碼分割區的位置 %#x 沒辦法寫' % L['secret'][0])
    return L

def otadata(slot):
    """舊版的更新紀錄：開機要選哪一格。清空＝選 ota_0（ota_0 不能開機時會自己改試 ota_1）；ota_1 要寫明"""
    if slot == 'ota_0': return b'\xff' * 0x2000
    q = struct.pack('<I', 2); return b'\xff' * 0x1000 + (q + b'\xff' * 20 + struct.pack('<II', 2, zlib.crc32(q, 0xFFFFFFFF))).ljust(0x1000, b'\xff')      # 序號 2＝ota_1，狀態 2＝已確認

def plan(boot, pt, app, sec=None, slot='ota_0'):
    """要寫的每一段 [(位址, 內容)]，照順序。每一段都從 64 KB 的整數倍開始（鍵盤韌體的限制），所以更新紀錄（0x10000）和它後面 64 KB 內的東西要一起寫。

    順序的用意：原本的韌體能多久開得了機就多久；開機程式＋分割表（36 KB，約 2 秒）永遠最後。
    任何時候斷線，重跑同一個指令都會接著寫完：每段先比對 MD5，不同的才寫。下載模式固化在晶片裡，開不了機也進得去。
    中斷時 ESP32 重新開機會怎樣（tools/test_esp_flash.py 的 cuts 逐點模擬，boot 用真的開機程式驗證）：

    A. 舊配置 → 正式版。韌體放 0x10000 起，蓋掉更新紀錄與 ota_0；ota_1 在 0x1E0000，韌體不超過 1,856 KB 就碰不到
       1. 0x20000 以後的韌體　　　　原本跑 ota_1：照常。原本跑 ota_0：它被蓋掉，自動改跑 ota_1（上一版）
       2. 0x10000 那一段（最後寫）　更新紀錄沒了：開機程式會依序試，ota_0 是壞的，改跑 ota_1
       3. 開機程式＋分割表　　　　　**不能開機**，直到寫完；寫完就是正式版
       做完之後 ota_1 與密碼分割區還原封不動留在快閃後段，換回去時不用重寫

    B. 正式版 → 舊配置。只寫 ota_1，不寫 ota_0，因為 ota_0（0x20000）就是正式版韌體所在
       1. ota_1、密碼　　　　　　　正式版照常（它不超過 1,856 KB 時）
       2. 更新紀錄（選 ota_1）　　　**不能開機**：正式版的開頭被蓋掉
       3. 開機程式＋分割表　　　　　**不能開機**，直到寫完；寫完就是舊版，跑 ota_1。2、3 合計約 3 秒

    C. 舊配置 → 舊配置（含加大的配置）：寫 ota_0，順序是韌體、密碼、更新紀錄、開機程式。現在跑 ota_1 就一直開得了機，直到最後一段

    D. 正式版 → 正式版：只有一份，**從第一段開始就不能開機**，直到韌體寫完（約 1 分 40 秒，照 2026-12-24 實測 960 KB 58 秒推算）"""
    L = check(boot, pt, app, sec); last = (0, boot.ljust(0x8000, b'\xff') + pt.ljust(0x1000, b'\xff'))
    a = L['factory' if 'factory' in L else slot][0]; r = [(a + i, app[i:i + REGION]) for i in range(0, len(app), REGION)]
    if 'factory' in L: return r[1:] + r[:1] + [last]
    s = L['secret'][0]; ota = otadata(slot)
    return r + ([(0x10000, ota + sec)] if s == 0x12000 else [(s, sec), (0x10000, ota)]) + [last]

def same(e, a, b):
    """這一段是不是已經和要寫的相同（尾端補 FF 到 4 KB）"""
    n = -(-len(b) // 4096) * 4096; return e.md5(a, n) == md5(b.ljust(n, b'\xff'))

def pick(e, L, app, now):
    """換回舊配置要寫哪一格：ota_1 已經是這一份就用它（剛由舊版換過來、或寫到一半重跑）；現在是正式版也用它，見 plan 的 B；其他用 ota_0"""
    if 'factory' in L: return 'ota_0'
    return 'ota_1' if now == '正式版' or all(same(e, L['ota_1'][0] + i, app[i:i + REGION]) for i in range(0, len(app), REGION)) else 'ota_0'

def files(d):
    rd = lambda p: open(p, 'rb').read(); b, p, a = (rd('%s/%s.bin' % (d, x)) for x in ('bootloader', 'partition-table', 'app'))
    if 'factory' in layout(p): return b, p, a, None                                            # 正式版不需要 work/esp32_secret
    if not os.path.exists(SECRET): raise Stop('換回舊版需要密碼分割區 %s，找不到' % SECRET)
    return b, p, a, rd(SECRET)

def kind(L): return '正式版' if 'factory' in L else '舊配置' if L['ota_1'][0] == 0x1E0000 else '舊配置（加大）'

def write_image(e, d, step=None):
    F = files(d); L = check(*F); now = current(e); slot = pick(e, L, F[2], now); parts = plan(*F, slot); keep = e.md5(*KEEP); t0 = e.t.now(); redo = skip = 0
    print('現在：%s；寫入 %s（%s%s，%d KB，已經相同的略過）' % (now or '不認得的配置', os.path.basename(d.rstrip('/')), kind(L), '' if 'factory' in L else '，放 ' + slot, sum(len(b) for _, b in parts) // 1024))
    for i, (a, b) in enumerate(parts):
        if i == len(parts) - 1 and not all(same(e, *x) for x in parts[:-1]): raise Stop('前面寫好的內容又變了，還沒有動開機程式。請再執行一次')      # 寫入途中 ESP32 若離線重開機，舊的開機程式可能改到更新紀錄
        if same(e, a, b): skip += 1                               # 中途斷過再跑一次時，從還沒寫的地方接著寫
        else: redo += e.region(a, b)
        progress(i + 1, len(parts), t0, e.t.now())
        if step: step(i, a)
    if e.md5(*KEEP) != keep: raise Stop('WiFi 設定區在寫入後變了')
    print('  全部核對相符，WiFi 設定區沒有動%s%s' % ('，略過 %d 段' % skip if skip else '', '，其中重寫 %d 次' % redo if redo else ''))

def compare(e, d):
    """唯讀：ESP32 現在的內容和這個資料夾的檔案比對。寫入前用來確認手上的檔案能把它還原回去"""
    boot, pt, app, sec = files(d); L = check(boot, pt, app, sec); r = {}; print('  現在是：%s；比對的是：%s' % (current(e) or '不認得的配置', kind(L)))
    for k, a, b in [('開機程式', 0, boot), ('分割表', 0x8000, pt)] + ([('密碼', L['secret'][0], sec)] if sec else []) + [('韌體 ' + k, L[k][0], app) for k in ('factory', 'ota_0', 'ota_1') if k in L]:
        r[k] = all(same(e, a + i, b[i:i + REGION]) for i in range(0, len(b), REGION)); print('  %-10s %s' % (k, '相同' if r[k] else '不同'))
    print('  設定區 MD5 %s（只記錄；內容含 WiFi 密碼，不讀出來）' % e.md5(*KEEP).hex()); return r

def verify(e):
    b = open(BACKUP, 'rb').read(); bad = [a for a in range(0, len(b), REGION) if e.md5(a, REGION) != md5(b[a:a + REGION])]
    print('  與備份不同的區段：%d / 64' % len(bad)); return bad

def restore(e):
    print('還原成備份'); b = open(BACKUP, 'rb').read(); assert len(b) == 0x400000; bad = verify(e); t0 = e.t.now()
    if 0 in bad: e.region(0, b[:REGION], wipe=True)                        # 開機程式先還原，之後就算中斷也不會執行舊韌體
    for i, a in enumerate(bad): a and e.region(a, b[a:a + REGION]); progress(i + 1, len(bad), t0, e.t.now())
    if verify(e): raise Stop('還原後核對不符')
    print('  整顆與備份完全相同')

def capture(e, sec):
    e.run(J_RUN); out = bytearray(); end = e.t.now() + sec
    while e.t.now() < end:
        j = e.job(); out += e.pull(2, len(out), j['log_len'] - len(out)); e.t.sleep(.2)
    return bytes(out)

def main(e, acts):
    e.ready(); print('已進下載模式，型號與保護狀態檢查通過')
    for a in acts:
        k, _, v = a.partition('=')
        if e.job()['logging'] and k != 'stay': e.run(J_DOWNLOAD); e.ready()
        if k == 'write': write_image(e, v)
        elif k == 'compare': compare(e, v)
        elif k == 'restore': restore(e)
        elif k == 'verify': verify(e)
        elif k == 'log':
            b = capture(e, float(v or 10)); p = time.strftime('work/esp_run_%Y%m%d_%H%M%S.txt'); open(p, 'wb').write(b); print('---- ESP32 的訊息（已存到 %s）' % p); print(b.decode('utf-8', 'replace').replace('\r', '')); print('----')
        elif k != 'stay': raise Stop('不認得的動作: ' + a)
    if 'stay' not in acts:
        try: e.run(J_BOOT, t=2)
        except (Stop, OSError, TimeoutError): pass
        print('鍵盤已要求回到 bootloader')

class Usb:
    def __init__(s):
        import nostation_read as n
        s.n = n; n.ALLOW.add((CMD, None)); print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120
        while time.time() < end:
            try:
                s.d = n.Dev(); r = s.d.ask(CMD, b'\1\0\0\0')
                if r[2] == 0xAA and r[4] == 3: return
                sys.exit('鍵盤上執行的不是寫入工具，停止。')
            except (SystemExit, OSError, TimeoutError) as x:
                if isinstance(x, SystemExit) and '不是寫入工具' in str(x): raise
                time.sleep(.5)
        sys.exit('逾時：找不到鍵盤。')
    def ask(s, b): return s.d.ask(CMD, b)
    def put(s, b):
        if not s.d.io(s.n.k.WriteFile, s.n.C.create_string_buffer((bytes([0, 0xFD, CMD]) + b).ljust(33, b'\0'), 33), 500): raise TimeoutError('送出逾時')
    sleep, now = staticmethod(time.sleep), staticmethod(time.time)

if __name__ == '__main__':
    A = sys.argv[1:]
    if not A or any(a.partition('=')[0] not in ('write', 'compare', 'restore', 'verify', 'log', 'stay') for a in A): sys.exit(__doc__)
    try: main(Esp(Usb()), A)
    except (Stop, OSError, TimeoutError) as x: sys.exit('停止：%s' % x)
