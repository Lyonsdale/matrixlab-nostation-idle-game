"""在 ESP32-C3 模擬器（QEMU，虛擬網路線）測試開機、網頁、OTA、簽章與自動退回。由 tools/test_esp32.sh 執行；ota、api、guard、switch、awake、timer 六段互不相依，同時跑。
環境變數 QEMU_PORT＝第一個埠（預設 18180，連用 11 個；同一台電腦有別人在測時錯開）。PTFILE＝改用另一份分割表（例如加大的配置）；migrate 這一段測換配置，見 tools/test_big_layout.sh。"""
import http.client, json, os, re, socket, struct, subprocess, sys, threading, time
D, SEC, QEMU, PART = sys.argv[1], sys.argv[2], os.path.join(os.environ.get('NOSTATION_BUILD') or os.path.expanduser('~/nostation-build'), 'esp/qemu/run'), sys.argv[4]
PORT = int(os.environ.get('QEMU_PORT', 18180)) + ('ota', 'api', 'guard', 'switch', 'awake', 'timer', 'migrate', 'solo', 'first', 'drop', 'same').index(PART)
SOLO = bool(os.environ.get('SOLO'))             # 測沒有 WiFi 更新的版本（qemusolo-*）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import esp_flash as E, make_esp_uf2 as M
T = sys.argv[3]; FLASH = T + '/flash-%s.bin' % PART
rd = lambda p: open(p, 'rb').read()
img = lambda v: rd('%s/qemu-%s/app.bin' % (D, v))
PW = dict(l.split(',')[::3] for l in open(SEC + '/passwords.csv') if l.count(',') == 3)['ota_pass'].strip()
fails = []

PT = rd(os.environ.get('PTFILE') or D + '/qemu-1.0.0/partition-table.bin'); LAY = E.layout(PT)
def solo(v='1.0.0'): d = '%s/qemusolo-%s/' % (D, v); return M.parts(rd(d + 'bootloader.bin'), rd(d + 'partition-table.bin'), rd(d + 'app.bin'))
def fresh(boot=D + '/qemu-1.0.0/bootloader.bin'):
    f = bytearray(b'\xff' * 0x400000)
    if SOLO:
        for a, b in solo('1.0.6' if PART == 'first' else '1.0.0'): f[a:a + len(b)] = b
        open(FLASH, 'wb').write(f); return
    for a, b in ((0, rd(boot)), (0x8000, PT), (LAY['ota_0'][0], img('1.0.0')), (LAY['secret'][0], rd(SEC + '/secret.bin'))): f[a:a + len(b)] = b
    open(FLASH, 'wb').write(f)

# 平常只有一張連到使用者網路的網卡；api 段另接一條 UDP 線，讓 lookup() 能收送原始封包
NIC = ['-nic', 'user,model=open_eth,hostfwd=tcp:127.0.0.1:%d-:80' % PORT] if PART != 'api' else ['-netdev', 'user,id=u0,hostfwd=tcp:127.0.0.1:%d-:80' % PORT, '-netdev', 'hubport,hubid=0,id=h0,netdev=u0',
      '-netdev', 'socket,id=s0,udp=127.0.0.1:%d,localaddr=127.0.0.1:%d' % (PORT + 20, PORT + 40), '-netdev', 'hubport,hubid=0,id=h1,netdev=s0', '-nic', 'hubport,hubid=0,model=open_eth']
class Vm:
    def __init__(s):
        s.log = ''; s.raw = b''; s.p = subprocess.Popen([QEMU, '-nographic', '-machine', 'esp32c3', '-drive', 'file=%s,if=mtd,format=raw' % FLASH, *NIC],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        threading.Thread(target=s.rd, daemon=True).start()
    def rd(s):
        while True:
            b = os.read(s.p.stdout.fileno(), 4096)
            if not b: return
            s.raw += b; s.log += b.decode('utf-8', 'replace')
    def wait(s, pat, t=40, frm=0):
        end = time.time() + t
        while time.time() < end:
            if re.search(pat, s.log[frm:]): return True
            time.sleep(.05)
        return False
    def cut(s): s.p.kill(); s.p.wait(); time.sleep(.2)          # 等於直接斷電

def req(m, path, body=None, pw=None, t=60, own=False):
    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=t); h = {'X-Auth': pw} if pw is not None else {}
    if own: h['X-Nostation'] = '1'
    c.request(m, path, body.encode() if isinstance(body, str) else body, h); r = c.getresponse(); b = r.read(); c.close(); return r.status, b
def status(t=40):
    end = time.time() + t
    while time.time() < end:
        try: return json.loads(req('GET', '/api/status', t=3)[1])
        except Exception: time.sleep(.3)
    return {}
def check(name, ok, info=''):
    print('%s  %s %s' % ('通過' if ok else '失敗', name, info if not ok else ''), flush=True)
    if not ok: fails.append(name)
def ota(vm, data, pw=PW):
    try: st, b = req('POST', '/api/ota', data, pw); return st, json.loads(b)['msg']
    except Exception as e: return 0, repr(e)

def lookup(name='nostation-qemu', t=2):            # 在虛擬網路上當另一台電腦（10.0.2.9）問「name.local 是哪個 IP」，沒有回答就是 None。不能用 hostfwd：模擬器會把來源換成 127.0.0.1，mDNS 只理同網段的
    q = b'\0\0\0\0\0\1' + bytes(6) + bytes([len(name)]) + name.encode() + b'\5local\0\0\1\0\1'; u = struct.pack('>4H', 5353, 5353, 8 + len(q), 0) + q
    h = bytearray(struct.pack('>BBHHHBBH', 0x45, 0, 20 + len(u), 1, 0, 255, 17, 0) + bytes((10, 0, 2, 9, 224, 0, 0, 251))); c = sum(struct.unpack('>10H', h)); c = (c & 0xFFFF) + (c >> 16); h[10:12] = struct.pack('>H', ~c & 0xFFFF)
    f = b'\xff' * 6 + b'\2\0\0\0\0\x09\x08\0' + h + u
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as k:
        k.bind(('127.0.0.1', PORT + 20)); k.setblocking(False)
        try:
            while True: k.recv(2000)
        except BlockingIOError: pass
        for _ in range(3):
            k.sendto(f, ('127.0.0.1', PORT + 40)); end = time.time() + t
            while time.time() < end:
                try: b = k.recv(2000)
                except BlockingIOError: time.sleep(.02); continue
                if b[12:14] == b'\x08\0' and b[23] == 17 and b[34:36] == b'\x14\xe9' and b[26:30] != bytes((10, 0, 2, 9)):      # 從 5353 埠送出的
                    d = b[42:]; a = d.find(b'\0\4')
                    if d[2] & 0x80 and name.encode() in d and a > 0 and d[a + 2:a + 6] == b[26:30] and int.from_bytes(d[a - 4:a], 'big'): return '.'.join(map(str, b[26:30]))      # 有效時間 0＝「再見」，不算
def crc(b):
    c = 0xFFFF
    for x in b:
        c ^= x << 8
        for _ in range(8): c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return c
def packets(raw):
    o = []; i = raw.find(b'\xa5\x5a')
    while i >= 0:
        n = int.from_bytes(raw[i + 3:i + 5], 'little'); b = raw[i + 2:i + 5 + n]
        if n <= 1024 and len(raw) >= i + 7 + n and crc(b) == int.from_bytes(raw[i + 5 + n:i + 7 + n], 'little'): o.append((chr(b[0]), b[3:])); i += 6 + n
        i = raw.find(b'\xa5\x5a', i + 1)
    return o
def ask(body): b = b'R' + len(body).to_bytes(2, 'little') + body; return (b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')).replace(b'\1', b'\1\1')       # 要一張畫面；QEMU 把 0x01 當控制鍵，要連送兩個
want = ask(b'\x18\x38\1')         # 溫度、濕度、頁碼 1＝時間頁，畫時鐘（既有的檢查都看時鐘畫面）
want0, want_old = ask(b'\x18\x38\0'), ask(b'\x18\x38')      # 頁碼 0＝自訂圖頁，畫掛機打怪；沒有頁碼＝舊外掛，當作第 0 頁
if PART == 'ota':
    fresh(); vm = Vm(); s = status()
    check('第一次開機，跑在 ota_0', s.get('version') == '1.0.0' and s.get('slot') == 'ota_0' and not s.get('pending'), (s, vm.log[-600:]))
    st, b = req('GET', '/'); check('狀態網頁', st == 200 and b.rstrip().endswith(b'</html>') and '儲存並重新開機' in b.decode() and not any(x in b.decode() for x in ('更新與進階', 'API 列表', 'X-Auth')))
    check('狀態不洩漏密碼', PW not in json.dumps(s) and PW not in vm.log)
    check('沒密碼不能更新', ota(vm, img('1.0.1'), None)[0] == 401)
    check('密碼錯不能更新', ota(vm, img('1.0.1'), 'x' * 16)[0] == 401)
    check('其他網站代送（沒有專用標頭）不能改 WiFi 或掃描', req('POST', '/api/wifi', json.dumps({'ssid': 'a', 'pass': 'password1'}))[0] == 403 and req('GET', '/api/scan')[0] == 403)
    check('網頁不用密碼就能掃描', req('GET', '/api/scan', own=True)[0] == 200)
    check('沒密碼不能改發射功率', req('POST', '/api/txpower', '{"v":34}', own=True)[0] == 401)
    check('不合理的 WiFi 設定被拒', all(req('POST', '/api/wifi', x, own=True)[0] == 400 for x in ('', '{', '{}', '{"ssid":"","pass":""}', '{"ssid":"a","pass":"short"}', '{"ssid":"%s","pass":""}' % ('a' * 33), 'z' * 500)))
    check('不合理的功率被拒', all(req('POST', '/api/txpower', x, PW)[0] == 400 for x in ('{"v":0}', '{"v":200}', '{"v":"x"}')))
    check('太小或太大的檔案被拒', ota(vm, b'x' * 100)[0] == 400 and ota(vm, b'\xe9' * (LAY['ota_1'][1] + 1))[0] in (400, 0))
    bad = bytearray(img('1.0.1')); bad[len(bad) // 2] ^= 1
    check('損壞的韌體被拒', ota(vm, bytes(bad))[0] == 400, vm.log[-400:])
    check('別人的金鑰簽的韌體被拒', 'not signed' in ota(vm, rd(T + '/otherkey.bin'))[1], vm.log[-400:])
    check('沒簽章的韌體被拒', ota(vm, rd(D + '/qemu-1.0.1/app-unsigned.bin'))[0] == 400, vm.log[-400:])
    s = status(); check('拒絕之後仍正常運作', s.get('version') == '1.0.0' and s.get('slot') == 'ota_0', s)

    for _ in range(20): vm.p.stdin.write(want); vm.p.stdin.flush(); time.sleep(.1)
    time.sleep(12); end = time.time() + 45
    while time.time() < end and not any(t == 'T' for t, _ in packets(vm.raw)): time.sleep(1)       # 對時伺服器偶爾要重試
    k = packets(vm.raw); F = [b for t, b in k if t == 'F']; T = [b for t, b in k if t == 'T']
    check('要 20 張畫面就收到 20 張，CRC 正確', len(F) == 20 and all(len(f) == 1024 for f in F), len(F)); check('畫面會動', len(set(F)) > 5, len(set(F)))
    vm.p.stdin.write(want[:-1] + b'x' + b'\xa5\xa5' + b'zzz'); vm.p.stdin.flush(); time.sleep(1); check('錯誤的要求不回應', len([1 for t, _ in packets(vm.raw) if t == 'F']) == 20)
    ok = T and abs(T[-1][5] * 60 + T[-1][6] - time.gmtime(time.time() + 8 * 3600).tm_hour * 60 - time.gmtime().tm_min) <= 1 and (T[-1][0] << 8 | T[-1][1]) == time.gmtime(time.time() + 8 * 3600).tm_year
    check('網路對時正確（台北時間）', bool(ok), [list(x) for x in T[-2:]])
    n = len(vm.log); r = ota(vm, img('1.0.1')); check('正確的韌體被接受', r[0] == 200, r)
    ok = vm.wait('version 1.0.1, slot ota_1.*update pending', 30, n); check('重開機後執行新版（確認中）', ok, vm.log[-500:])
    check('連上網路後自動確認', vm.wait('update confirmed', 40, n)); s = status(); check('新版已確認', s.get('version') == '1.0.1' and not s.get('pending'), s)
    vm.cut(); vm = Vm(); s = status(); check('斷電再開仍是新版', s.get('version') == '1.0.1', s)

    n = len(vm.log); r = ota(vm, img('1.0.2')); check('（會當掉的測試版已上傳）', r[0] == 200, r)
    # 模擬器在「軟體重開機＋韌體配置不同」時會用到舊快取而停住（斷電重開就正常），所以這裡用斷電代替
    vm.wait('update accepted', 10, n); vm.cut(); vm = Vm(); check('新版一開機就當掉', vm.wait('TEST BUILD: crashing', 30), vm.log[-500:])
    if not vm.wait('version 1.0.1, slot ota_1', 10): vm.cut(); vm = Vm(); print('      （模擬器停住，已改用斷電）')
    check('自動退回上一版', vm.wait('version 1.0.1, slot ota_1', 40), vm.log[-500:]); s = status()
    check('退回後正常運作', s.get('version') == '1.0.1' and not s.get('pending'), s)

    n = len(vm.log); r = ota(vm, img('1.0.3')); vm.wait('update accepted', 10, n); vm.cut(); vm = Vm()
    check('（不會自我確認的測試版已執行）', r[0] == 200 and vm.wait('version 1.0.3.*update pending', 30) and vm.wait('will not be confirmed', 40), vm.log[-300:]); vm.cut()
    vm = Vm(); s = status(); check('確認前斷電，自動退回上一版', s.get('version') == '1.0.1', s)

    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=20); d = img('1.0.4'); c.putrequest('POST', '/api/ota'); c.putheader('X-Auth', PW); c.putheader('Content-Length', str(len(d))); c.endheaders()
    c.send(d[:len(d) // 2]); ok = vm.wait('update: ', 15); time.sleep(1); vm.cut(); vm = Vm(); s = status()
    check('上傳到一半斷電，舊版不受影響', ok and s.get('version') == '1.0.1', s)
    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=20); c.putrequest('POST', '/api/ota'); c.putheader('X-Auth', PW); c.putheader('Content-Length', str(len(d))); c.endheaders(); c.send(d[:200000]); time.sleep(.5); c.close()
    check('上傳途中斷線會中止', vm.wait('update aborted', 70)); s = status(); check('中止後仍可再更新', s.get('version') == '1.0.1' and ota(vm, d)[0] == 200, s)
    check('連續更新不會被誤判成供電問題', vm.wait('network tries: 0, update pending', 30, len(vm.log) - 6000 if len(vm.log) > 6000 else 0), vm.log[-300:])
    check('更新到 1.0.4', vm.wait('version 1.0.4', 30) and vm.wait(r'version 1\.0\.4[\s\S]*update confirmed', 40)); vm.cut()

if PART == 'api':
    fresh(); vm = Vm(); status()
    def tx(b): vm.p.stdin.write(b.replace(b'\1', b'\1\1')); vm.p.stdin.flush()       # QEMU 把 0x01 當控制鍵，要連送兩個才會送出一個
    def kp(*rows): b = b'K\6\0' + b''.join(x.to_bytes(2, 'little') for x in rows); tx(b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')); time.sleep(.15)
    def ks(): s = status(); return s['presses'], s['held']
    check('按鍵：開機時為 0', ks() == (0, 0)); kp(1, 0, 0); a = ks(); kp(1, 0, 512); b = ks(); kp(0, 0, 512); c = ks(); kp(0, 0, 0); check('按下、同時按、放開都計算正確', (a, b, c, ks()) == ((1, 1), (2, 2), (2, 1), (2, 0)), (a, b, c, ks()))
    kp(0, 0, 0); kp(0, 0, 0); check('重複的狀態不重複計算', ks() == (2, 0)); tx(b'\xa5\x5aK\6\0' + b'\1' * 6 + b'xx'); tx(b'\xa5\x5aK\2\0' + b'\1\0' + crc(b'K\2\0\1\0').to_bytes(2, 'little')); time.sleep(.3); check('CRC 錯或長度不對的封包被忽略', ks() == (2, 0), ks())
    kp(0xFFFF, 0, 0); check('不存在的欄位被忽略', ks() == (12, 10), ks()); kp(0, 0, 0); n = len(vm.raw); vm.p.stdin.write(want); vm.p.stdin.flush(); time.sleep(.4); check('收按鍵後仍正常回畫面', any(t == 'F' for t, _ in packets(vm.raw[n:])))
    cut = lambda f: all(x & 1 for x in f[128:256]) and all(x & 2 for x in f[512:640])      # 大招的臉部特寫：橫幅上下各一條整列的亮線（第 8、33 列）；平常的畫面不會有。舊版用亮點數超過 4000 判斷，改成橫幅後特寫只有約 3000 點，不能再用
    def play(w, secs, keys=0, which=(16,), gap=.08):                      # 一直用 w 要畫面；keys＝先按幾下 which 裡的鍵（輪流；16＝月牙波，最下排第 5 顆），按完再看 secs 秒。回傳這段期間各張是不是大招的特寫
        n = len(vm.raw)
        if keys: vm.p.stdin.write(w); vm.p.stdin.flush(); time.sleep(.1)      # 韌體只收「半秒內畫過遊戲」時的按鍵；電腦很忙時離上一張可能超過半秒，第一下會不算
        for i in range(keys): kp(0, 0, which[i % len(which)]); vm.p.stdin.write(w); vm.p.stdin.flush(); kp(0, 0, 0); vm.p.stdin.write(w); vm.p.stdin.flush()
        end = time.time() + secs
        while time.time() < end: vm.p.stdin.write(w); vm.p.stdin.flush(); time.sleep(gap)
        time.sleep(.3); return [cut(b) for t, b in packets(vm.raw[n:]) if t == 'F']
    a = play(want0, 1.5); b = play(want0, 4, 2); check('第 0 頁是掛機打怪：平常沒有大招，同一顆連按兩下出現大招的特寫', a and not any(a) and any(b), (len(a), sum(a), len(b), sum(b)))
    play(want0, 6); a = play(want0, 2); check('大招結束後恢復平常的畫面', a and not any(a), (len(a), sum(a)))
    a = play(want0, 4, 6, (16, 8)); check('兩顆不同的鍵輪流按不會放大招', a and not any(a), (len(a), sum(a)))
    for k, name in ((64, '第 7 顆（黑洞）'), (128, '第 8 顆（壓路機）')): a = play(want0, 4, 2, (k,)); check(name + '連按兩下放大招', a and any(a), (len(a), sum(a))); play(want0, 14, gap=.03)      # 等大招放完再按下一顆：這兩招整段約 290 格
    held = lambda: status()['link']['hold']                      # 現在按住幾招
    def press(rows): vm.p.stdin.write(want0); vm.p.stdin.flush(); time.sleep(.1); kp(0, 0, rows)      # 先要一張遊戲畫面再按：韌體只收半秒內畫過遊戲時的按下（實機每 33 ms 一張）
    press(16); play(want0, .3); a = held(); b = play(want0, 2.5, gap=.03); c = held(); kp(0, 0, 0); play(want0, .3); check('按住招式鍵：記得按著、不會變成連按兩下', (a, c, held()) == (1, 1, 0) and not any(b), (a, c, held(), sum(b)))
    press(16 | 4); play(want0, .5); a = held(); kp(0, 0, 4); play(want0, .3); b = held(); kp(0, 0, 0); play(want0, .3); check('同時按住兩顆、先後放開', (a, b, held()) == (2, 1, 0), (a, b, held()))
    press(16); play(want0, .5); play(want, .6); kp(0, 0, 0); play(want, .3); play(want0, .5); a = held(); play(want, 1); kp(0, 0, 16); play(want0, .5); b = held(); kp(0, 0, 0); play(want0, .3); check('按著換到時鐘頁再放開：回來不會一直連發；在時鐘頁按下的不算', (a, b, held()) == (0, 0, 0), (a, b, held()))
    press(16); kp(0, 0, 0); play(want0, .4); check('兩張畫面之間按下又放開：不會變成一直按著', held() == 0, held())
    play(want, 1.5); play(want, 0, 2); a = play(want0, 5); check('螢幕在時鐘頁時按小招不算，切回遊戲不會放大招', a and not any(a), (len(a), sum(a)))
    a = play(want_old, 4, 2); check('舊外掛（要畫面時沒有頁碼）顯示掛機打怪，按鍵有效', a and any(a), (len(a), sum(a))); play(want0, 7)
    games = lambda: status()['link']['games']                    # 遊戲開過幾局。規則：鍵盤離線夠久（1 秒以上）又回來才重新開始，和時間無關
    def off(secs): tx(b'O'); time.sleep(secs); tx(b'o'); time.sleep(.3)      # 模擬器專用：假裝鍵盤離線 secs 秒
    g0 = games(); play(want0, 2); g1 = games(); time.sleep(8); play(want0, 1); g2 = games(); check('沒有離線：一直要畫面、或 8 秒都不要畫面，回來都是接著跑', g0 >= 1 and g0 == g1 == g2, (g0, g1, g2))
    play(want, 8); play(want0, 1); g3 = games(); check('停在時間頁 8 秒再切回來：接著跑', g3 == g2, (g2, g3))
    off(.3); play(want0, 1); g4 = games(); check('離線不到 1 秒（外掛重試連線）：不算，接著跑', g4 == g3 and status()['link']['offs'] == 0, (g3, g4, status()['link']['offs']))
    off(2.5); play(want, 1); g5 = games(); play(want0, 1); g6 = games(); check('鍵盤離線 2.5 秒再連上：回到遊戲頁時是新的一局，而且只重來一次', g5 == g4 and g6 == g4 + 1 and status()['link']['offs'] == 1, (g4, g5, g6, status()['link']['offs']))
    play(want0, 2); check('重來之後照常接著跑', games() == g6, games())
    def st(v): b = b'S\1\0' + bytes([v]); tx(b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')); time.sleep(.2)      # 新外掛的狀態回報：bit0 電腦睡眠中、bit1 外掛開機後第一次回報
    st(2); play(want, 1); a = games(); play(want0, 1); b = games(); check('外掛回報「剛開機」：回到遊戲頁時是新的一局', a == g6 and b == g6 + 1, (g6, a, b))
    st(0); play(want0, 1); check('回報「沒在睡」不影響', games() == b, games())
    st(1); time.sleep(3); st(0); play(want0, 1); c = games(); play(want0, 2); check('外掛回報電腦睡眠、醒來：是新的一局，而且只重來一次', c == b + 1 and games() == c, (b, c, games()))
    off(2.5); play(want0, 1); d = status()['link']; check('外掛會回報之後，離線再連上不再用猜的（由它自己回報）', d['games'] == c and d['offs'] == 1 and (d['sleeps'], d['boots']) == (1, 1), d)
    check('狀態只有次數，沒有是哪些鍵；記錄也沒有', not any(k in json.dumps(status()) for k in ('rows', 'col', 'splash')) and 'key' not in vm.log[-3000:].lower().replace('hotkey', ''))
    K = PW
    def api(m, path, body=None, pw=None): c, b = req(m, path, None if body is None else body if isinstance(body, str) else json.dumps(body), pw); return c, json.loads(b)
    if SOLO: 
        # 每一支 API（web.c 註冊的）：不帶標頭要拒絕，帶任何一種標頭、不管內容都收。wifi 送不合格的名稱，過了標頭檢查才會回 400，不會真的改設定
        def hit(m, path, body, h): c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=30); c.request(m, path, body, h); r = c.getresponse(); r.read(); c.close(); return r.status
        src = re.findall(r'\{"(/api/[a-z-]+)", HTTP_(\w+)', re.sub(r'#if (!CONFIG_NOSTATION_SOLO|CONFIG_NOSTATION_TEST).*?#endif', '', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'esp32', 'main', 'web.c'), encoding='utf-8').read(), flags=re.S))
        ALL = {('/api/scan', 'GET'): (None, 200), ('/api/wifi', 'POST'): ('{"ssid":"","pass":""}', 400), ('/api/txpower', 'POST'): ('{"v":34}', 200), ('/api/usage', 'POST'): ('{"A":1}', 200), ('/api/usage', 'GET'): (None, 200),
               ('/api/awake', 'POST'): ('{"on":false}', 200), ('/api/mdns', 'POST'): ('{"on":true}', 200), ('/api/oled', 'POST'): ('{"contrast":207,"hold":1}', 200)}
        check('測試涵蓋每一支 API（狀態頁除外）', set(src) - {('/api/status', 'GET')} == set(ALL), set(src) ^ set(ALL)); r = {k: hit(k[1], k[0], v[0], {}) for k, v in ALL.items()}; check('沒帶標頭：每一支都拒絕（擋別的網站代送）', all(x == 403 for x in r.values()), r)
        for name, h in (('X-Nostation: 1', {'X-Nostation': '1'}), ('X-Nostation 隨便寫', {'X-Nostation': 'whatever'}), ('X-Auth 隨便寫', {'X-Auth': 'not-a-password'})): r = {k: hit(k[1], k[0], v[0], h) for k, v in ALL.items()}; check(name + '：每一支都不用密碼', all(r[k] == v[1] for k, v in ALL.items()), r)
        check('狀態連標頭都不用', hit('GET', '/api/status', None, {}) == 200); vm.wait('network stable', 90); vm.cut(); vm = Vm(); status()      # 重開機，把剛才送的用量清掉
    else: check('沒密碼或密碼錯不能讀寫用量', all(api(m, '/api/usage', b, p)[0] == 401 for m, b in (('GET', None), ('POST', dict(claude=1))) for p in (None, '', 'x' * 16, PW + 'x', PW[:-1])))
    check('舊的用量密碼設定已移除', req('POST', '/api/usage-key', '{}', PW)[0] in (404, 405))
    U = lambda: api('GET', '/api/usage', None, K)[1]; val = lambda: [(x['key'], x['value']) for x in U()['items']]; put = lambda x: api('POST', '/api/usage', x, K)[0]
    check('收到用量前沒有項目', U() == dict(items=[], age=-1), U())
    row = lambda f, y, x0=5, x1=92: tuple(f[(v >> 3) * 128 + x] >> (v & 7) & 1 for v in range(y, y + 6) for x in range(x0, x1))      # 用量的一列：名稱、長條、數字
    def one(w=want): n = len(vm.raw); vm.p.stdin.write(w); vm.p.stdin.flush(); time.sleep(.4); return [b for t, b in packets(vm.raw[n:]) if t == 'F'][-1]
    one(want0); f = one(); WEB = (row(f, 15), row(f, 24, 5, 90)); web = lambda f: (row(f, 15), row(f, 24, 5, 90)) == WEB      # 剛換到時鐘頁：左邊兩列是 WEB ADDRESS 與 IP
    check('換到時鐘頁先顯示 WEB ADDRESS 與 IP，寬度對（11 個字、9 個字）', any(row(f, 15, 55, 60)) and not any(row(f, 15, 60, 92)) and any(row(f, 24, 45, 50)) and not any(row(f, 24, 50, 92)))
    def shot():                                                  # 時鐘頁的畫面；停 1 秒以上再要會先顯示 5 秒網頁位址，等它過去
        for _ in range(25):
            f = one()
            if not web(f): return f
        return f
    end = time.time() + 60; dotted = lambda f: all((f[(y >> 3) * 128 + 70] >> (y & 7) & 1) == y % 2 for y in range(3, 31))      # 大時間布局中間那條直的虛線
    while time.time() < end and status()['time'] < 1700000000: time.sleep(1)
    a = shot(); check('從沒收過用量：對時後是大時間的布局', status()['time'] > 1700000000 and dotted(a)); ok = put('{"claude":72.4,"fable":100}'); b = shot()
    check('現在的電腦端程式送的格式照舊能用，顯示成大寫', ok == 200 and val() == [('CLAUDE', 72), ('FABLE', 100)] and 0 <= U()['age'] < 5, U()); check('收到後換回用量的版面，兩列都出現', any(row(b, 15)) and any(row(b, 24)) and not dotted(b))
    check('名稱自己決定、照送來的順序', put('{"ram":62.5,"cpu":35}') == 200 and val() == [('RAM', 63), ('CPU', 35)], val()); c = shot(); check('螢幕上的名稱跟著變', row(c, 15, 5, 36) != row(b, 15, 5, 36) and row(c, 24, 5, 36) != row(b, 24, 5, 36))
    check('6 個字與 - . : % 都可以', put('{"a-1.:%":0,"Z":null}') == 200 and val() == [('A-1.:%', 0), ('Z', None)], val()); put('{"RAM":63,"CPU":35}')
    check('不合理的內容被拒且不影響舊值', all(put(x) == 400 for x in ('', '{', '[]', '{}', '[1]', '{"":5}', '{"ABCDEFG":5}', '{"A B":5}', '{"a_b":5}', '{"電腦":5}', '{"a\\"b":5}', '{"A":1,"a":2}', '{"A":1,"A":2}', '{"A":1,"B":2,"C":3}', '{"A":-1}', '{"A":101}', '{"A":"7"}', '{"A":1e999}', '{"A":5,"B":true}', '{"A":{}}', 'z' * 900)) and val() == [('RAM', 63), ('CPU', 35)], val())
    check('只送一項就只有一列', put('{"disk":5}') == 200 and val() == [('DISK', 5)], val()); d = shot(); check('第二列清掉了', any(row(d, 15)) and not any(row(d, 24))); check('可用 null 清除', put('{"disk":null}') == 200 and val() == [('DISK', None)], val())
    put('{"x":9,"y":9}'); time.sleep(14); check('太久沒更新：值變成未知，名稱留著', val() == [('X', None), ('Y', None)] and U()['age'] >= 13, U()); e = shot(); check('仍是用量的版面，不會換回大時間', any(row(e, 15)) and any(row(e, 24)) and not dotted(e)); check('記錄中沒有密碼', K not in vm.log)
    md = lambda x, own=True: req('POST', '/api/mdns', x, own=own)[0]      # nostation.local 的開關
    check('nostation.local 預設開，查得到', status()['mdns'] is True and lookup() == '10.0.2.15', (status().get('mdns'), lookup())); check('其他網站代送、或內容不對都拒絕', md('{"on":false}', False) == 403 and all(md(x) == 400 for x in ('', '{}', '{"on":0}', '{"on":"false"}')) and status()['mdns'] is True)
    check('關掉立即生效：查不到了', md('{"on":false}') == 200 and status()['mdns'] is False and lookup(t=1) is None, (status().get('mdns'), lookup(t=1))); check('再打開：不用重開機就查得到', md('{"on":true}') == 200 and status()['mdns'] is True and lookup() == '10.0.2.15', lookup())
    for i in range(8): md('{"on":%s}' % ('false' if i % 2 == 0 else 'true'))
    h0 = status()['heap']
    for i in range(20): md('{"on":%s}' % ('false' if i % 2 == 0 else 'true'))
    time.sleep(1); h1 = status()['heap']; check('連續開關 20 次：沒有當掉，記憶體沒有越用越少', lookup() == '10.0.2.15' and h1 > h0 - 3000, (h0, h1, lookup()))
    def watch(secs, w=want):                                     # 每 0.1 秒要一張，回傳 [(過了幾秒, 有沒有顯示網頁位址)]。位址那兩列要連續看才準：停 1 秒以上會被當成換頁
        n = len(vm.raw); t0 = time.time(); at = []
        while time.time() < t0 + secs: vm.p.stdin.write(w); vm.p.stdin.flush(); at.append(time.time() - t0); time.sleep(.1)
        time.sleep(.5); F = [b for t, b in packets(vm.raw[n:]) if t == 'F']; return [(t, web(f)) for t, f in zip(at, F)]
    def shown(r, name, lo=4): a = [t for t, x in r if x]; check(name, a and a[0] < 1 and lo < a[-1] < 6.5 and all(x for t, x in r if t < lo) and not any(x for t, x in r if t > 6.5), (a[:1], a[-1:], len(r)))
    put('{"cpu":1,"ram":2}'); watch(7); check('網頁位址 5 秒後就不再顯示，停在時鐘頁不會再出現', not any(x for t, x in watch(3))); play(want0, .5); shown(watch(9), '換到遊戲頁再換回來：又顯示 5 秒')
    time.sleep(1.8); shown(watch(9), '停了一陣子才又來要（從原廠的其他頁換回來）：又顯示 5 秒'); md('{"on":false}'); play(want0, .5); shown(watch(9), 'nostation.local 關著時也一樣')
    md('{"on":false}'); vm.wait('network stable', 90); vm.cut(); vm = Vm(); r0 = []; t0 = time.time()      # 重開機：沒收過用量，用的是大時間布局
    r = watch(1)
    while not re.search('ethernet up', vm.log) and time.time() < t0 + 40: r = watch(.5)
    r = watch(9); shown(r, '關著時重開機仍是關的，剛連上 WiFi 時顯示 5 秒', 3); check('狀態與用量：重開後仍關著、用量已清空', status()['mdns'] is False and U() == dict(items=[], age=-1), U()); check('關著時查不到名稱，用 IP 仍連得到', lookup(t=1) is None and req('GET', '/')[0] == 200)
    md('{"on":true}'); vm.wait('network stable', 90); vm.cut(); vm = Vm(); vm.wait('ethernet up', 40); check('打開之後重開機：設定留著', status()['mdns'] is True); vm.wait('network stable', 90); vm.cut()

if PART == 'guard':
    fresh()
    for i in range(4):
        vm = Vm(); ok = vm.wait('ethernet up' if i < 3 else 'network disabled: 3 starts', 40)
        if i < 3: vm.cut()
    check('連續 3 次撐不住就停用網路', ok, vm.log[-400:]); time.sleep(2); check('停用後真的沒有開網路', 'ethernet up' not in vm.log)
    check('約 1 分鐘後自動恢復網路，不必等人處理', vm.wait('ethernet up', 80), vm.log[-300:]); vm.cut()          # 恢復後又立刻斷電
    vm = Vm(); check('恢復後又撐不住，仍會再停用', vm.wait('network disabled: 3 starts', 40), vm.log[-300:])
    n = len(vm.log); vm.p.stdin.write(b'W'); vm.p.stdin.flush(); check('主晶片可解除停用', vm.wait('guard cleared', 10, n) and vm.wait('ethernet up', 40, n), vm.log[-300:])
    check('穩定後清除計數', vm.wait('network stable', 90, n)); s = status(); check('計數已歸零', s.get('tries') == 0, s); vm.cut()
if PART == 'switch':
    fresh(); ms = []; bad = []
    for i in range(5):
        vm = Vm(); ok = vm.wait('network stable', 40) and 'network disabled' not in vm.log
        t = [re.search(r'\((\d+)\)[^\n]*' + p, vm.log) for p in ('ethernet up', 'network stable')]
        if ok and all(t): ms.append(int(t[1][1]) - int(t[0][1]))
        else: bad.append((i, vm.log[-200:]))
        vm.cut()
    check('連上後約 5 秒就算穩定，不會更早', len(ms) == 5 and all(4900 <= x < 12000 for x in ms), (ms, bad[:1]))
    vm = Vm(); s = status(); check('連續快速切換 5 次，網路仍正常、沒有累計次數', not bad and s.get('tries') in (0, 1) and 'network tries: 0' in vm.log, (s, bad[:1])); vm.cut()
if PART == 'awake':                      # 持續喚醒；測試版每 4 秒一次、20 秒沒續就關閉（正式版 60 秒、5 分鐘）
    fresh(); vm = Vm(); s = status(); K = []; stop = [False]; answer = [True]; at = {}
    def tx(b): vm.p.stdin.write(b.replace(b'\1', b'\1\1')); vm.p.stdin.flush()
    def keyboard():                      # 假的鍵盤：每收到 P 就回 p
        seen = 0
        while not stop[0]:
            P = [b for t, b in packets(vm.raw) if t == 'P']
            for b in P[seen:]:
                K.append((time.time(), b[0], b[1], int.from_bytes(b[2:4], 'little'), bytes(b[4:])))
                if answer[0]: r = b'p\3\0' + bytes((2 | (b[2] > 0), b[0], 16)); tx(b'\xa5\x5a' + r + crc(r).to_bytes(2, 'little'))
            seen = len(P); time.sleep(.02)
    th = threading.Thread(target=keyboard); th.start()
    def awake(x, own=True): return req('POST', '/api/awake', x, own=own)[0]
    def shot(): n = len(vm.raw); vm.p.stdin.write(want); vm.p.stdin.flush(); time.sleep(.5); return [b for t, b in packets(vm.raw[n:]) if t == 'F'][-1]
    sun = lambda f: tuple(sum((f[(y >> 3) * 128 + x] >> (y & 7) & 1) << x - 109 for x in range(109, 116)) for y in range(36, 43))       # 月亮所在的那一塊；夜晚固定不變
    check('預設關閉', s.get('awake') is False and s.get('wakes') == 0, s); time.sleep(6); check('關閉時不送任何鍵', not K, K[:2]); a = sun(shot())
    check('其他網站代送（沒有專用標頭）被拒', awake('{"on":true}', False) == 403); check('不合理的內容被拒', all(awake(x) == 400 for x in ('', '{', '{}', '[]', '{"on":1}', '{"on":"true"}', '{"on":null}', 'z' * 500)) and status()['awake'] is False)
    t = time.time(); r = awake('{"on":true}'); time.sleep(1); check('打開後馬上送喚醒鍵 A7，再放開', r == 200 and [k[3] for k in K] == [0xA7, 0] and all(k[2] == 0 and not any(k[4]) for k in K) and K[0][0] - t < 1, K)
    time.sleep(1.5); b = [sun(shot()) for _ in range(4)]; check('畫面由夜晚換成白天', any(a) and a not in b, (a, b)); time.sleep(10); d = [k for k in K if k[3]]; g = [y[0] - x[0] for x, y in zip(d, d[1:])]
    check('之後定時送，每次都有放開', len(g) >= 2 and all(3.7 < x < 4.6 for x in g) and [k[3] for k in K] == [0xA7, 0] * (len(K) // 2), (g, K[-3:])); check('序號每次都不同', all(x[1] != y[1] for x, y in zip(K, K[1:])))
    s = status(); check('狀態顯示開啟與確認次數', s['awake'] is True and s['wakes'] == len(d), (s['wakes'], len(d))); awake('{"on":true}'); time.sleep(.5); check('重複打開不會多送', len([k for k in K if k[3]]) - len(d) <= 1)
    answer[0] = False; n = len(K); time.sleep(5.5); L = K[n:]; check('鍵盤沒回覆時用同一序號重送，1 秒後放棄', 3 <= len(L) <= 12 and len({k[1] for k in L[:4]}) == 1 and all(k[3] == 0xA7 for k in L), [k[1:4] for k in L]); answer[0] = True
    time.sleep(5); awake('{"on":false}'); time.sleep(1); n = len(K); time.sleep(6); check('關閉後不再送，而且沒有鍵按著', len(K) == n and K[-1][3] == 0, K[-2:]); time.sleep(.5); c = sun(shot()); check('畫面回到夜晚', c == a, (a, c))
    check('自己關掉不算逾時', status()['awake_expired'] is False and status()['awake_left'] == 0)
    awake('{"on":true}'); time.sleep(12); x = status(); awake('{"on":true}'); y = status(); time.sleep(12); z = status(); check('有續就一直開著，倒數重新開始', x['awake_left'] <= 9 and y['awake_left'] >= 19 and z['awake'] is True, (x['awake_left'], y['awake_left'], z['awake']))
    time.sleep(6); q = status(); time.sleep(4); r = status(); n = len(K); check('一直沒續就自動關閉，不會提早', q['awake'] is True and r['awake'] is False and r['awake_expired'] is True, (q['awake'], q['awake_left'], r['awake'], r['awake_expired']))
    time.sleep(5); check('自動關閉後不再送、沒有鍵按著，畫面是夜晚', len(K) == n and K[-1][3] == 0 and sun(shot()) == a, K[-2:])
    S = lambda: (lambda s: (s['awake'], s['awake_left'], s['awake_expired']))(status())
    check('分鐘：1–1440 的整數', all(awake('{"on":true,"minutes":%s}' % x) == 400 for x in ('0', '1441', '-5', '1.5', '"90"', 'null', 'true')) and S()[0] is False, S()); awake('{"on":true,"minutes":90}'); a1 = S(); awake('{"on":true,"minutes":1440}'); a2 = S(); awake('{"on":true,"minutes":2}'); a3 = S(); check('開 90 分鐘；新的要求取代上一個', a1[0] is True and 5396 <= a1[1] <= 5400 and 86396 <= a2[1] <= 86400 and 116 <= a3[1] <= 120, (a1, a2, a3))
    awake('{"on":true}'); a = S(); check('不指定時間：和現在相同，也會取代較長的', 16 <= a[1] <= 20, a); awake('{"on":false}'); check('關閉後剩 0 秒，不算時間到', S() == (False, 0, False), S())
    lt = lambda d: time.strftime('%H:%M', time.gmtime(time.time() + 8 * 3600 + d)); sec = lambda: int(time.time()) % 60
    end = time.time() + 60
    while time.time() < end and status()['time'] < 1700000000: time.sleep(1)
    if sec() > 50: time.sleep(12)
    awake('{"on":true,"minutes":60}'); check('時刻的格式不對、或和分鐘一起給都拒絕，不改狀態', all(awake('{"on":true,"until":%s}' % x) == 400 for x in ('"24:00"', '"12:60"', '"1:30"', '"12:3"', '"12-30"', '"12:30:00"', '""', '1230', 'null', '"ab:cd"')) and awake('{"on":true,"until":"12:30","minutes":5}') == 400 and S()[1] > 3500, S())
    x = sec(); awake(json.dumps(dict(on=True, until=lt(3600)))); a = S(); awake(json.dumps(dict(on=True, until=lt(-60)))); b = S(); check('開到下一個指定時刻：一小時後、以及已經過去的（算明天）', abs(a[1] - (3600 - x)) <= 5 and abs(b[1] - (86400 - 60 - x)) <= 6, (x, a, b))
    def kp(*rows): b = b'K\6\0' + b''.join(x.to_bytes(2, 'little') for x in rows); tx(b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little'))
    def tap(w=want, rows=(2, 0, 0), sec=.1): vm.p.stdin.write(w); vm.p.stdin.flush(); time.sleep(.1); kp(*rows); time.sleep(sec); kp(0, 0, 0); time.sleep(.3); return S()      # 專用鍵：列 0 欄 1；先要一張畫面，韌體只收螢幕上有畫面時的按下
    awake('{"on":true,"minutes":60}'); a = tap(); check('API 開著時按一下：關掉，期限取消，不算時間到', a == (False, 0, False), a)
    n = len(K); a = tap(want0); time.sleep(.5); check('再按一下（在遊戲頁）：開，沒有期限，馬上送喚醒鍵', a == (True, -1, False) and any(k[3] == 0xA7 for k in K[n:]), (a, K[n:])); n = len(K); time.sleep(24); a = S(); check('按鍵開的不會自動關閉，照常定時送', a == (True, -1, False) and len([k for k in K[n:] if k[3]]) >= 5, a)
    awake('{"on":true,"minutes":3}'); a = S(); check('按鍵開著時 API 可以改成有期限', a[0] is True and 170 < a[1] <= 180, a); tap(); a = tap(); check('按兩下：關了再開，沒有期限', a == (True, -1, False), a); awake('{"on":false}'); check('按鍵開的，API 可以關', S() == (False, 0, False), S()); awake('{"on":true,"minutes":3}'); check('關掉後 API 可以再開', S()[0] is True and S()[1] > 170)
    a = tap(sec=1.5); check('按久一點也只對調一次', a == (False, 0, False), a); time.sleep(1); kp(2, 0, 0); time.sleep(.2); kp(0, 0, 0); time.sleep(.3); check('螢幕上不是我們的畫面時按鍵不算', S() == (False, 0, False), S())
    r = [tap(rows=x) for x in ((1, 0, 0), (4, 0, 0), (128, 0, 0), (0, 2, 0), (0, 0, 2))]; check('旁邊、下面兩排與原本暫定的那顆都不影響', all(x == (False, 0, False) for x in r), r)
    awake('{"on":true,"minutes":1}'); time.sleep(56); a = S(); time.sleep(6); b = S(); check('一分鐘到了自動關閉，不會提早', a[0] is True and b == (False, 0, True), (a, b)); a = tap(); b = tap(); check('時間到之後按鍵照常，「時間到」的記號清掉', (a, b) == ((True, -1, False), (False, 0, False)), (a, b))
    awake('{"on":true}'); time.sleep(.5); s = status(); check('之後可以再打開', s['awake'] is True and s['awake_expired'] is False and K[-2][3] == 0xA7, s); vm.wait('network stable', 60); stop[0] = True; th.join(); vm.cut(); vm = Vm(); check('斷電重開後恢復成預設關閉', status().get('awake') is False)
    if status()['time'] < 1700000000: check('還沒對時：指定時刻回 409', awake('{"on":true,"until":"12:30"}') == 409 and status()['awake'] is False)
    else: print('      （模擬器很快就對時成功，「還沒對時」這一項沒測到）')
    vm.cut()
if PART == 'timer':                      # 計時器的三顆鍵（右邊數來第二欄，由上到下＝增加、主鍵、減少）：從鍵盤的封包一路到狀態。規則與畫面的細節由 tools/test_game.sh 逐點比對
    fresh(); vm = Vm(); status(); U, M, L = (256, 0, 0), (0, 256, 0), (0, 0, 256)      # 第 8 欄；L＝減少
    def kp(*rows): b = b'K\6\0' + b''.join(x.to_bytes(2, 'little') for x in rows); vm.p.stdin.write((b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')).replace(b'\1', b'\1\1')); vm.p.stdin.flush()
    def play(w, secs):                                           # 一直用 w 要畫面，約每 33 ms 一張
        end = time.time() + secs
        while time.time() < end: vm.p.stdin.write(w); vm.p.stdin.flush(); time.sleep(.033)
    def tm(): return status()['link']['timer']                   # 0 沒有、1 衝擊波、2 搭營地、3 設定、4 倒數、5 暫停、6 時間到、7 收場
    def tap(k, w=want0): kp(*k); play(w, .2); kp(0, 0, 0); play(w, .3)
    def until(v, t=40):                                          # 一直要畫面，直到變成 v
        end = time.time() + t
        while time.time() < end and tm() != v: play(want0, .4)
        return tm() == v
    play(want0, 1); check('平常沒有在計時', tm() == 0)
    for n, k in (('最左欄', (1, 1, 1)), ('最右欄', (512, 512, 512)), ('右邊數來第三欄', (128, 128, 128))): tap(k); check(n + '的鍵不會進計時器', tm() == 0, tm())
    play(want, 1); tap(M, want); play(want0, 1); check('螢幕在時鐘頁時按主鍵不算', tm() == 0, tm())
    tap(U); a = tm(); check('打怪時按「增加」進計時器', a in (1, 2), a); check('走到設定', until(3), tm())
    tap(M); a = tm(); tap(M); b = tm(); tap(M); c = tm(); check('主鍵：開始、暫停、繼續', (a, b, c) == (4, 5, 4), (a, b, c))
    tap(U); tap(L); check('倒數中加減分鐘，繼續倒數', tm() == 4, tm())
    kp(*M); play(want0, .2); play(want, .3); kp(0, 0, 0); play(want, 2); a = tm(); play(want0, .5); b = tm(); check('按著主鍵換到時鐘頁再放開：當作短按（暫停），不會被當成長按', (a, b) == (5, 5), (a, b))
    n = status()['link']['games']; play(want, 3); play(want0, .5); check('停在時鐘頁再回來：計時器還在，遊戲沒有重來', tm() == 5 and status()['link']['games'] == n, tm())
    kp(*M); play(want0, 1.6); a = tm(); kp(0, 0, 0); check('長按主鍵 1 秒：收場', a in (7, 0), a); check('回到打怪', until(0), tm()); play(want0, 1); check('放開主鍵不會又進計時器', tm() == 0, tm())
    def press(rows): vm.p.stdin.write(want0); vm.p.stdin.flush(); time.sleep(.1); kp(0, 0, rows)      # 先要一張遊戲畫面再按：韌體只收半秒內畫過遊戲時的按下（實機每 33 ms 一張）
    press(16); play(want0, .5); a = status()['link']['hold']; press(16 | 256); play(want0, .5); b = status()['link']['hold']; kp(0, 0, 0); check('按著招式鍵進計時器：清掉按住的', (a, b) == (1, 0), (a, b)); until(3); kp(*M); play(want0, 1.6); kp(0, 0, 0); until(0); play(want0, .5)
    tap(L); check('按「減少」也能進，再走到設定', until(3), tm())
    def st(v): b = b'S\1\0' + bytes([v]); vm.p.stdin.write((b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')).replace(b'\1', b'\1\1')); vm.p.stdin.flush(); time.sleep(.2)
    st(1); time.sleep(.5); st(0); play(want0, 1); check('電腦睡眠、醒來：和遊戲一起重來，計時器取消', tm() == 0 and status()['link']['games'] == n + 1, (tm(), n, status()['link']['games']))
    check('沒有當掉', 'Guru' not in vm.log and 'rst:0x' not in vm.log[-3000:], vm.log[-300:]); vm.cut()

if PART == 'same':                       # 原則：不需要網路的功能，沒有 WiFi 時也不可停用、變慢或被蓋住。五種網路狀態各跑同一組檢查，和連著 WiFi 時比
    fresh(); vm = Vm(); status(); end = time.time() + 60; base = {}
    while time.time() < end and not status()['link']['ntp']: time.sleep(1)
    def tx(b): vm.p.stdin.write(b.replace(b'\1', b'\1\1')); vm.p.stdin.flush()
    def ask1(w): vm.p.stdin.write(w); vm.p.stdin.flush()
    def kp(*rows): b = b'K\6\0' + b''.join(x.to_bytes(2, 'little') for x in rows); tx(b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')); time.sleep(.1)
    def run(w, secs, gap=.033):                                  # 照實機的速度要畫面，回傳收到的畫面
        n = len(vm.raw); k = 0; a = time.time()
        while time.time() < a + secs: ask1(w); k += 1; time.sleep(gap)
        time.sleep(.3); return [b for t, b in packets(vm.raw[n:]) if t == 'F'], k
    bit = lambda f, x, y: f[(y >> 3) * 128 + x] >> (y & 7) & 1
    def digits(f):                                               # 時鐘頁上的溫濕度（24 度 56%）：在三種版面的哪一種看得到
        g24, g56 = ([[0, 1, 1, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 1, 1, 1], [0, 0, 1, 0, 0, 1, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 1, 1, 1, 0, 0, 1, 0]], [[1, 1, 1, 1, 1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 1, 0], [0, 1, 1, 0, 1, 0, 0, 0, 1, 1, 1, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0, 1, 1, 0]])
        has = lambda g, x0, y0: all(bit(f, x0 + 5 * k + i % 4, y0 + i // 4) == v for k, d in enumerate(g) for i, v in enumerate(d))
        return '用量版面' if has(g24, 107, 15) and has(g56, 107, 24) else '熱點頁' if has(g24, 111, 15) and has(g56, 111, 25) else '大時間' if all(bit(f, 70, y) == y % 2 for y in range(3, 31)) and any(bit(f, x, y) for x in range(85, 100) for y in range(3, 15)) else None
    cut = lambda f: all(x & 1 for x in f[128:256]) and all(x & 2 for x in f[512:640])
    for name, cmds in (('連著 WiFi', 'n'), ('連不上（還沒開熱點）', 'N'), ('開著熱點', 'H'), ('有手機連著熱點', 'C'), ('手機離開、又連上 WiFi', 'cn')):
        for c in cmds: tx(c.encode()); time.sleep(.2)
        vm.raw = b''; vm.log = vm.log[-3000:]      # 紀錄越積越長會拖慢測試自己，看起來像韌體變慢
        run(want0, .5); status(); F, k = run(want0, 4); s = status(); d = s['link']; check(name + '：遊戲會動，要幾張就給幾張', len(F) == k and len(set(F)) > k * .8, (len(F), k, len(set(F))))
        if not base: base.update(k=k, draw=d['draw_us'], gap=d['gap_us'])
        print('      每秒 %.1f 張，畫一張最多 %.1f ms' % (len(F) / 4, d['draw_us'] / 1000)); check(name + '：沒有變慢', k >= base['k'] * .9 and d['draw_us'] < base['draw'] * 1.6 and d['bad'] == 0, (k, d['draw_us'], base))
        ask1(want0); time.sleep(.1); g = s['link']['games']
        for i in range(2): kp(0, 0, 16); ask1(want0); kp(0, 0, 0); ask1(want0)
        F, k = run(want0, 4); check(name + '：大招放得出來', any(cut(f) for f in F)); run(want0, 6, .02); ask1(want0); time.sleep(.1); kp(0, 0, 4); run(want0, .4); a = status()['link']['hold']; ask1(want0); kp(0, 0, 0); check(name + '：按住小招會連發', a == 1, a)
        ask1(want0); time.sleep(.1); kp(256, 0, 0); kp(0, 0, 0); e = time.time() + 25
        while time.time() < e and status()['link']['timer'] != 3: run(want0, .5)
        ask1(want0); time.sleep(.1); kp(0, 256, 0); kp(0, 0, 0); run(want0, .5); a = status()['link']['timer']; run(want, .5); run(want0, .5); b = status()['link']['timer']; check(name + '：計時器能開始，換頁再回來還在倒數', (a, b) == (4, 4), (a, b))
        ask1(want0); time.sleep(.1); kp(0, 256, 0); run(want0, 1.5); kp(0, 0, 0); e = time.time() + 15
        while time.time() < e and status()['link']['timer']: run(want0, .5)
        P = lambda: [b for t, b in packets(vm.raw) if t == 'P' and b[2] == 0xA7]
        for w, q in ((want0, '遊戲頁'), (want, '時鐘頁')):
            n = len(P()); ask1(w); time.sleep(.1); kp(2, 0, 0); kp(0, 0, 0); time.sleep(.4); a = status()['awake']; m = len(P()); ask1(w); time.sleep(.1); kp(2, 0, 0); kp(0, 0, 0); b = status()['awake']; check('%s：喚醒鍵在%s可開可關，而且真的送出喚醒鍵' % (name, q), (a, b) == (True, False) and m > n, (a, b, m - n))
        run(want0, .3); F, k = run(want, 3); r = {digits(f) for f in F}; check(name + '：剛換到時鐘頁就看得到溫濕度', len(F) == k and None not in r, r); F, k = run(want, 16 if cmds == 'H' else 4, .1); r = {digits(f) for f in F}; check(name + '：停在時鐘頁一直看得到溫濕度', None not in r, r)
        n = status()['presses']; [kp(1, 0, 0) or kp(0, 0, 0) for i in range(5)]; check(name + '：按鍵一個都沒漏，遊戲沒有重來', status()['presses'] == n + 5 and status()['link']['games'] == g and status()['held'] == 0, (n, status()['presses'], g, status()['link']['games']))
    check('沒有當掉', 'Guru' not in vm.log, vm.log[-300:]); vm.cut()

if PART in ('first', 'drop'):            # 沒有 WiFi 也能用。first＝全新裝置（1.0.6：沒設定過 WiFi 就開熱點，和真的一樣），一路到設定好重開機；drop＝連著時斷線、開熱點、再連上
    fresh(); vm = Vm(); s = status(); t0 = time.time()
    def tx(b): vm.p.stdin.write(b.replace(b'\1', b'\1\1')); vm.p.stdin.flush()
    def sim(c): tx(c.encode()); time.sleep(.3)                   # 改變網路狀態，見 net.c 的 net_sim
    def dt(*t): b = b'D\x08\0' + bytes((t[0] >> 8, t[0] & 255, *t[1:])); tx(b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')); time.sleep(.2)      # 鍵盤時鐘晶片的時間
    def kp(*rows): b = b'K\6\0' + b''.join(x.to_bytes(2, 'little') for x in rows); tx(b'\xa5\x5a' + b + crc(b).to_bytes(2, 'little')); time.sleep(.1)
    def watch(secs, w=want, gap=.1):                             # 一直要畫面，回傳 [(過了幾秒, 畫面)]
        n = len(vm.raw); a = time.time(); at = []
        while time.time() < a + secs: vm.p.stdin.write(w); vm.p.stdin.flush(); at.append(time.time() - a); time.sleep(gap)
        time.sleep(.4); return list(zip(at, [b for t, b in packets(vm.raw[n:]) if t == 'F']))
    text = lambda f, y0, y1: tuple(f[(y >> 3) * 128 + x] >> (y & 7) & 1 for y in range(y0, y1) for x in range(128))
    dotted = lambda f: all((f[(y >> 3) * 128 + 70] >> (y & 7) & 1) == y % 2 for y in range(3, 31)); cut = lambda f: all(x & 1 for x in f[128:256]) and all(x & 2 for x in f[512:640])      # 大時間布局；大招特寫
    here = lambda: time.gmtime(status()['time'] + 8 * 3600); T = lambda: [b for t, b in packets(vm.raw) if t == 'T']; page = lambda: watch(.4, want0)
    def hot15(name, hot):                                        # 換到時鐘頁：先是熱點資訊，15 秒後換成時鐘
        page(); r = watch(18); k = [t for t, f in r if hot(f)]; check(name, k and k[0] < 1 and 13.5 < k[-1] < 16.5 and all(hot(f) for t, f in r if t < 13.5) and all(dotted(f) for t, f in r if t > 16.5), (k[:1], k[-1:], len(r)))
    def play(name):                                              # 遊戲頁照常玩：會動、放得出大招、計時器進得去
        a = watch(2, want0); b = [f for t, f in a]
        vm.p.stdin.write(want0); vm.p.stdin.flush(); time.sleep(.1)
        for i in range(2): kp(0, 0, 16); vm.p.stdin.write(want0); vm.p.stdin.flush(); kp(0, 0, 0); vm.p.stdin.write(want0); vm.p.stdin.flush()
        c = watch(4, want0, .05); check(name + '：畫面會動、連按兩下放得出大招', len(set(b)) > 5 and any(cut(f) for t, f in c), (len(set(b)), sum(cut(f) for t, f in c))); watch(6, want0, .02)      # 等大招放完，不然下一次連按會被當成大招進行中
    if PART == 'first':
        check('全新裝置：沒連上、開著設定熱點、沒有時間', s.get('setup') is True and s['ip'] == '0.0.0.0' and s['time'] < 1700000000 and s['link']['ntp'] == 0, s); r = watch(2); H = text(r[-1][1], 4, 32); hot = lambda f: text(f, 4, 32) == H
        pw = re.search(rb'[a-hj-km-np-z2-9]{10}\0', rd(FLASH)[0x9000:0xF000]); check('時鐘頁顯示三列熱點資訊（名稱、密碼、網址）', pw and all(any(text(r[-1][1], y, y + 8)) for y in (4, 14, 24)) and not dotted(r[-1][1]))
        play('沒有 WiFi、沒有時間'); a = watch(2, want_old); check('舊外掛（沒有頁碼）沒有 WiFi 時也能打怪', len({f for t, f in a}) > 5 and not any(hot(f) for t, f in a))
        r = watch(18); check('沒有時間時一直顯示熱點資訊', all(hot(f) for t, f in r), sum(not hot(f) for t, f in r)); aw = lambda x: req('POST', '/api/awake', x, own=True)[0]
        tap = lambda: (vm.p.stdin.write(want), vm.p.stdin.flush(), time.sleep(.1), kp(2, 0, 0), kp(0, 0, 0), status()['awake'])[-1]; a = tap(); b = tap(); check('顯示熱點資訊時喚醒鍵也有作用', (a, b) == (True, False), (a, b)); check('沒有時間時「開到幾點」回 409', aw('{"on":true,"until":"12:30"}') == 409)
        for x in ((2000, 1, 1, 6, 0, 0, 0), (2026, 13, 1, 1, 0, 0, 0), (2026, 12, 31, 4, 25, 0, 0)): dt(*x)
        check('不合理的時間不採用', status()['time'] < 1700000000); r = watch(16.5); dt(2026, 12, 31, 4, 23, 59, 50); r = watch(2); h = here(); check('收到鍵盤時鐘的時間：馬上可用', (h.tm_year, h.tm_mon, h.tm_mday, h.tm_hour, h.tm_min) == (2026, 12, 31, 23, 59) and status()['link']['ntp'] == 0, h[:6])
        check('已經停在時鐘頁很久：有時間就直接換成時鐘', dotted(r[-1][1]) and not hot(r[-1][1])); hot15('有時間：換到時鐘頁先顯示熱點資訊 15 秒，再換成時鐘', hot); h = here(); check('跨過午夜，年月日跟著換', h[:4] == (2027, 1, 1, 0), h[:6])
        check('有時間時「開到幾點」可以用', aw('{"on":true,"until":"12:30"}') == 200 and 40000 < status()['awake_left'] < 46000, status()['awake_left']); aw('{"on":false}')
        page(); sim('C'); r = watch(18); sim('c'); q = watch(1.5); check('有手機連著熱點：一直顯示熱點資訊', all(hot(f) for t, f in r), sum(not hot(f) for t, f in r)); check('手機離開後換成時鐘', dotted(q[-1][1])); play('沒有 WiFi、有時間')
        a = status()['time']; t = time.gmtime(a + 8 * 3600 + 1); dt(*t[:3], 5, *t[3:6]); b = status()['time']; check('只差 1 秒不動（免得秒數忽快忽慢）', 0 <= b - a <= 2 and status()['link']['clock_diff'] in (0, 1), (a, b, status()['link']['clock_diff'])); dt(2027, 6, 1, 2, 8, 30, 0); h = here(); check('中途在官方網頁重新對時：跟著改', h[:5] == (2027, 6, 1, 8, 30), h[:6])
        check('沒有從網路對時就不把時間送回鍵盤', not T(), T()[:2]); n = len(vm.log); st, b = req('GET', '/'); check('設定網頁打得開', st == 200 and '儲存並重新開機' in b.decode()); check('掃描可用、不合格的設定拒絕', req('GET', '/api/scan', own=True)[0] == 200 and req('POST', '/api/wifi', '{"ssid":"a","pass":"short"}', own=True)[0] == 400)
        check('存 WiFi 設定後重開機', req('POST', '/api/wifi', json.dumps({'ssid': 'My Home', 'pass': 'abc12345xyz'}), own=True)[0] == 200); time.sleep(3)
        if not vm.wait('ethernet up', 20, n): vm.cut(); vm = Vm(); print('      （模擬器停住，已改用斷電）')
        time.sleep(1); s = status(); check('重開機後連上，熱點關閉', s.get('setup') is False and s['ip'] == '10.0.2.15', s)
    else:
        end = time.time() + 60
        while time.time() < end and not status()['link']['ntp']: time.sleep(1)
        check('連著 WiFi：從網路對時，並送給鍵盤', status()['link']['ntp'] == 1 and (time.sleep(11) or T())); now0 = status()['time']; dt(2030, 1, 1, 2, 0, 0, 0); check('網路對過時之後不採用鍵盤時鐘的時間，只回報差多少', abs(status()['time'] - now0) < 5 and status()['link']['clocks'] == 1 and status()['link']['clock_diff'] == 999999, status()['link'])
        watch(7); sim('N'); r = watch(3); check('斷線、還沒開熱點：時鐘照走', all(dotted(f) for t, f in r) and status()['setup'] is False); icon = lambda f: tuple(f[128 * 0 + x] | f[128 + x] << 8 for x in range(113, 125)); a = icon(r[-1][1]); play('斷線時')
        sim('H'); watch(.5); check('開著熱點', status()['setup'] is True); page(); f = watch(1)[-1][1]; H = text(f, 4, 32); hot = lambda f: text(f, 4, 32) == H; check('換到時鐘頁顯示熱點資訊', not dotted(f) and all(any(text(f, y, y + 8)) for y in (4, 14, 24))); time.sleep(1.2); hot15('開熱點時換頁：熱點資訊 15 秒後換成時鐘', hot); play('開著熱點時')
        n = len(T()); time.sleep(11); check('斷線後網路時間仍算數，照常送給鍵盤', len(T()) > n); sim('n'); r = watch(8); s = status(); check('再連上：不顯示熱點資訊，5 秒網頁位址後是時鐘，圖示恢復', s['setup'] is False and not any(hot(f) for t, f in r) and dotted(r[-1][1]) and not dotted(r[5][1]) and icon(r[-1][1]) != a, s)
    end = time.time() + 60
    while time.time() < end and not status()['link']['ntp']: time.sleep(1)
    n = time.time() + 15
    while time.time() < n and not T(): time.sleep(.5)
    now0 = status()['time']; dt(2030, 1, 1, 2, 0, 0, 0); check('最後：網路對時成功、送給鍵盤、不再採用鍵盤的時間', status()['link']['ntp'] == 1 and T() and abs(status()['time'] - time.time()) < 5 and abs(status()['time'] - now0) < 5, status()); check('沒有當掉', 'Guru' not in vm.log, vm.log[-300:]); vm.cut()

if PART == 'migrate':                    # 經 USB 換成加大的配置：照 esp_flash.plan() 的順序一段一段寫，中間斷電開機看看；開機程式用實機上的那一份
    BOOT = D + '/wifi-0.1.1/bootloader.bin'; NEW = rd(D + '/big-0.14.0/partition-table.bin'); SECB = rd(SEC + '/secret.bin'); big = img('1.0.5')
    fresh(BOOT); vm = Vm(); s = status(); check('舊配置開機（實機的開機程式）', s.get('version') == '1.0.0' and s.get('slot') == 'ota_0', (s, vm.log[-300:]))
    check('存一個設定，之後看它還在不在', req('POST', '/api/txpower', '{"v":44}', PW)[0] == 200); r = ota(vm, big); check('比舊的一格大的韌體，舊配置拒收', r[0] in (400, 0) and len(big) > LAY['ota_1'][1], (r, len(big)))
    n = len(vm.log); r = ota(vm, img('1.0.1')); check('更新一次，和實機一樣跑在 ota_1', r[0] == 200 and vm.wait('update confirmed', 60, n), r); vm.cut()
    def write(a, b): f = open(FLASH, 'r+b'); f.seek(a); f.write(b.ljust(-(-len(b) // 4096) * 4096, b'\xff')); f.close()
    def boot(name, ver, slot):
        global vm; vm = Vm(); s = status(25); pw = req('GET', '/api/usage', pw=PW)[0] if s else 0; no = req('GET', '/api/usage', pw='x' * 16)[0] if s else 0
        check(name + '：開得了機、密碼讀得到、設定還在', (s.get('version'), s.get('slot'), s.get('txpower'), pw, no) == (ver, slot, 44, 200, 401), (s, pw, no, vm.log[-300:])); vm.cut()
    parts = E.plan(rd(BOOT), NEW, img('1.0.4'), SECB); k = len(parts); a, b = parts[0]; write(a, b[:0x7000]); boot('第一段寫到一半斷電', '1.0.1', 'ota_1')
    for i, (a, b) in enumerate(parts[:-1]):
        write(a, b)
        if i in (0, k // 2, k - 3): boot('App 寫了 %d/%d 段斷電' % (i + 1, k - 2), '1.0.1', 'ota_1')
    boot('App、密碼、更新紀錄都寫好，還沒換分割表', '1.0.4', 'ota_0')
    a, b = parts[-1]; keep = rd(FLASH); write(a, b[:0x5000]); f = open(FLASH, 'r+b'); f.seek(0x5000); f.write(b'\xff' * 0x4000); f.close(); vm = Vm(); s = status(12); check('最後一段寫到一半斷電：不能開機（預期），要重跑寫入', not s, s); vm.cut()
    write(a, b); boot('全部寫完，新配置', '1.0.4', 'ota_0'); check('nvs 區除了自己存的設定以外都還在', rd(FLASH)[0x9000:0x9020] == keep[0x9000:0x9020])
    vm = Vm(); s = status(); n = len(vm.log); r = ota(vm, big); check('新配置收得下 %d KB 的韌體（舊配置放不下）' % (len(big) // 1024), r[0] == 200, r); vm.wait('update accepted', 10, n); vm.cut(); vm = Vm()
    check('大韌體開得了機並確認，讀得到最後一個位元組', vm.wait('last byte 5c', 30) and vm.wait('update confirmed', 60), vm.log[-400:]); s = status(); check('跑在 ota_1，設定還在', (s.get('version'), s.get('slot'), s.get('txpower')) == ('1.0.5', 'ota_1', 44), s); vm.cut()
    f = rd(FLASH); check('寫在 0x210000 起的那一格', f[0x210000:0x210000 + len(big)] == big); check('沒有碰到前一格與密碼', f[0x20000:0x20000 + len(img('1.0.4'))] == img('1.0.4') and f[0x12000:0x16000] == SECB)
    vm = Vm(); status(); n = len(vm.log); r = ota(vm, img('1.0.2')); vm.wait('update accepted', 10, n); vm.cut(); vm = Vm(); ok = vm.wait('TEST BUILD: crashing', 30)
    if not vm.wait('version 1.0.5, slot ota_1', 10): vm.cut(); vm = Vm()
    s = status(); check('新配置下，會當掉的更新自動退回', r[0] == 200 and ok and s.get('version') == '1.0.5' and s.get('slot') == 'ota_1', (r, ok, s)); vm.cut()
    for a, b in E.plan(rd(BOOT), PT, img('1.0.1'), SECB): write(a, b)
    boot('退回舊配置', '1.0.1', 'ota_0')

if PART == 'solo':                       # 從有 WiFi 更新的舊配置換成只有一份韌體的版本，再換回去。寫入的內容取自 ESP BOOT 用的 UF2
    def put(ps):                                                 # 把 UF2 照鍵盤的做法寫進快閃：一次一個 4 KB
        u = M.uf2(ps); f = bytearray(rd(FLASH))
        for i in range(0, len(u), 512): a = int.from_bytes(u[i + 12:i + 16], 'little'); f[a:a + 256] = u[i + 32:i + 288]
        open(FLASH, 'wb').write(f)
    fresh(); vm = Vm(); s = status(); check('舊配置開機', s.get('version') == '1.0.0' and s.get('slot') == 'ota_0', s); check('存 WiFi 設定，之後看它還在不在', req('POST', '/api/wifi', json.dumps({'ssid': 'My Home 5G', 'pass': 'abc12345xyz'}), own=True)[0] == 200); time.sleep(3); vm.cut(); vm = Vm(); status()
    wifi = lambda: all(x in rd(FLASH)[0x9000:0xF000] for x in (b'My Home 5G', b'abc12345xyz'))      # 模擬器沒有 WiFi，直接看快閃裡有沒有存著；讀不讀得出來由 nvs 能不能開起來判斷
    n = len(vm.log); r = ota(vm, img('1.0.1')); check('更新一次，和實機一樣跑在 ota_1', r[0] == 200 and vm.wait('update confirmed', 60, n), r); vm.cut(); nv = rd(FLASH)[0x9000:0x10000]
    put(solo()); check('ESP BOOT 的檔案不含 WiFi 設定區', rd(FLASH)[0x9000:0x10000] == nv); vm = Vm(); s = status(); check('換成沒有 WiFi 更新的版本：開得了機，原本的設定還在', s.get('version') == '1.0.0' and wifi() and 'cannot store' not in vm.log and not (print('      訊息裡提到 nvs 的行：', [l.strip()[:90] for l in vm.log.split('\n') if 'nvs' in l.lower()])), (s, vm.log[-500:])); check('狀態不再有 slot 與 pending', 'slot' not in s and 'pending' not in s, s)
    check('/api/ota 已經沒有了', req('POST', '/api/ota', img('1.0.1')[:5000], PW)[0] in (404, 405)); st, b = req('GET', '/'); check('設定網頁照常', st == 200 and '儲存並重新開機' in b.decode())
    post = lambda h: http.client.HTTPConnection('127.0.0.1', PORT, timeout=20)
    def usage(h): c = post(0); c.request('POST', '/api/usage', '{"claude":72,"fable":70}', h); r = c.getresponse(); r.read(); return r.status
    check('現有的電腦端用量程式照常（送舊密碼）', usage({'X-Auth': PW}) == 200 and json.loads(req('GET', '/api/usage', pw=PW)[1])['items'][0] == dict(key='CLAUDE', value=72)); check('換過密碼、或只帶專用標頭也可以', usage({'X-Auth': 'whatever'}) == 200 and usage({'X-Nostation': '1'}) == 200); check('什麼標頭都沒有就拒絕', usage({}) == 403)
    check('發射功率：帶標頭可改，範圍外拒絕', req('POST', '/api/txpower', '{"v":50}', own=True)[0] == 200 and req('POST', '/api/txpower', '{"v":200}', own=True)[0] == 400 and req('POST', '/api/txpower', '{"v":50}')[0] == 403)
    check('持續喚醒照常', req('POST', '/api/awake', '{"on":true}', own=True)[0] == 200 and status()['awake'] is True); vm.cut()
    def hot(): m = re.search(rb'[a-hj-km-np-z2-9]{10}\0', rd(FLASH)[0x9000:0xF000]); return m and m[0][:10].decode()
    p = hot(); check('第一次開機產生 10 個字的熱點密碼', p is not None, p); check('密碼沒有出現在訊息裡', p and p not in vm.log); vm = Vm(); s = status(); check('重開機後密碼不變、設定還在', s.get('version') and wifi() and hot() == p); vm.cut()
    SECB = rd(SEC + '/secret.bin'); put(M.parts(rd(D + '/qemu-1.0.0/bootloader.bin'), PT, img('1.0.1'), SECB)); vm = Vm(); s = status(); check('拖回舊版：開得了機、設定還在', s.get('version') == '1.0.1' and s.get('slot') == 'ota_0' and wifi(), (s, vm.log[-300:]))
    check('舊版的密碼照常', req('GET', '/api/usage', pw=PW)[0] == 200 and req('GET', '/api/usage', pw='x' * 16)[0] == 401); n = len(vm.log); r = ota(vm, img('1.0.4')); vm.wait('update accepted', 10, n); vm.cut(); vm = Vm(); check('舊版的 WiFi 更新照常', r[0] == 200 and vm.wait('version 1.0.4', 30) and vm.wait('update confirmed', 60), (r, vm.log[-500:]))      # 用斷電代替軟體重開機：模擬器在兩種配置之間會停住（見 ota 段的說明）
    vm.cut()
    fresh(); f = bytearray(rd(FLASH)); f[0x9000:0xF000] = b'\xff' * 0x6000; [f.__setitem__(slice(a, a + len(b)), b) for a, b in solo()]; open(FLASH, 'wb').write(f); vm = Vm(); s = status(); q = hot(); check('全新的裝置（設定區空白）：開得了機，密碼和別台不同', s.get('version') == '1.0.0' and q and q != p, (s, q, p)); vm.cut()

print('\n全部通過' if not fails else '\n失敗 %d 項: %s' % (len(fails), fails)); sys.exit(bool(fails))
