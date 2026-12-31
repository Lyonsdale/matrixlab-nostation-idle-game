"""測試 usage_agent、usage_tray、esp_usage：先單獨測判讀與保護，再用本機的假 ESP32（新、舊韌體）與假的 claude 從頭到尾跑一次。
不連真的 NOSTATION、不執行官方程式、不動 work/ 裡的檔案。用法: python -X utf8 tools/test_usage_agent.py"""
import contextlib, http.server, io, json, math, os, re, shutil, subprocess, sys, tempfile, threading, time, types
PARTS = ['判讀', '新韌體', '舊韌體', '保護', 'WiFi', '指令與圖示']; PART = sys.argv[1] if len(sys.argv) > 1 else None
if PART not in PARTS:                                   # 沒指定就每一份各開一個程序同時跑，約 30 秒
    ps = [(tempfile.TemporaryFile('w+', encoding='utf-8'), x) for x in PARTS]; ps = [(f, x, subprocess.Popen([sys.executable, '-X', 'utf8', '-u', __file__, x], stdout=f, stderr=subprocess.STDOUT)) for f, x in ps]; bad = 0
    for f, x, q in ps:
        try: q.wait(300)
        except subprocess.TimeoutExpired: q.kill(); q.wait()
        f.seek(0); print('== %s（%s）\n%s' % (x, '通過' if q.returncode == 0 else '沒有通過', f.read())); bad += q.returncode != 0
    print('有 %d 份沒有通過' % bad if bad else '全部通過'); sys.exit(bad)
os.environ['ESP_HOST'] = '127.0.0.1:9'                  # 沒接上假的 ESP32 之前，任何連線都到不了真的
sys.path.insert(0, 'tools'); import usage_agent as a; u = a.u
TMP = tempfile.mkdtemp(); a.DIR = TMP; a.LOG = os.path.join(TMP, 'log.txt'); u.CONFIG = os.path.join(TMP, 'config.json'); u.SECRET = os.path.join(TMP, 'secret')
out = []; a.log = lambda m: logs.append(m); logs = []
def check(n, ok, i='', part='判讀'):
    if part != PART: return                             # 判讀那一份很快，每次都會跑到，但只在自己那份回報
    out.append(ok); print(('通過  ' if ok else '失敗  ') + n, '' if ok else i)
T = 'You are currently using your subscription\n\nCurrent week (all models): 73% used · resets Dec 28\nCurrent week (Fable): 70% used · resets\n\nLast 24h\n  92%  Start fresh'
J = lambda r=T, **k: json.dumps({**dict(num_turns=0, total_cost_usd=0, duration_api_ms=0, is_error=False, result=r), **k})
def err(x):
    try: return a.parse(x)
    except (a.Failed, a.Unsafe) as e: return type(e)
# 假的 WiFi：換掉執行系統指令的函式，不會讀到這台電腦真的名稱
HEAD = '\r\nThere is 1 interface on the system:\r\n\r\n    Name                   : Wi-Fi\r\n    GUID                   : 01234567-89ab-cdef-0123-456789abcdef\r\n'
class Net:
    """how：netsh 讀得到／profile 只有網路設定檔讀得到（沒開定位權限）／none 都讀不到。name=None 是沒連上"""
    def __init__(s): s.how, s.name, s.calls = 'netsh', None, []
    def run(s, cmd, t=20):
        kind = 'netsh' if cmd is a.NETSH else 'profile' if cmd is a.PROFILE else 'x'; s.calls.append(kind)
        if kind == 'netsh' and s.how == 'netsh': return 0, HEAD + ('    State                  : disconnected\r\n' if s.name is None else '    State                  : connected\r\n    SSID                   : %s\r\n    AP BSSID               : 00:11:22:33:44:55\r\n    Profile                : other\r\n' % s.name)
        if kind == 'profile' and s.how == 'profile': return 0, (s.name + '\r\n' if s.name else '')
        return 1, 'Function WlanQueryInterface returns error 5:\r\n' if kind == 'netsh' else ''
real_hidden, NET = a.hidden, Net(); a.hidden = lambda *x: NET.run(*x)
def V(x, y): return ('all models', 'CLAUDE', x), ('fable', 'FABLE', y)
check('讀出兩項', err(J()) == V(73, 70)); logs.clear(); check('只有總用量時 Fable 為未知，並說明有哪些項目', err(J('Current week (all models): 5% used')) == V(5, None) and 'fable' in logs[0] and 'all models' in logs[0], logs)
S = 'Current session: 9% used\n' + T
check('項目與名稱可以自己決定，照設定的順序', a.parse(J(S), {'fable': 'F-5', 'session': '5H'}) == (('fable', 'F-5', 70), ('session', '5H', 9)))
check('顯示文字', a.words(V(5, None)) == 'CLAUDE 5%　FABLE --', a.words(V(5, None)))
def why():
    try: a.parse(J(), {'fabel': 'X'})
    except a.Failed as e: return str(e)
check('項目打錯時說出現在有哪些', 'fabel' in why() and 'all models、fable' in why(), why())
check('呼叫到模型就判為不安全', all(err(J(**k)) is a.Unsafe for k in (dict(num_turns=1), dict(total_cost_usd=.14), dict(duration_api_ms=5))))
check('讀不到時算失敗，不會送錯數字', all(err(x) is a.Failed for x in ('', 'x', '[]', J(''), J('Please run /login'), J(is_error=True), J('Current session: 9% used'))))
check('指令固定為 /usage 且不開放工具', a.ARGS[:2] == ['-p', '/usage'] and a.ARGS[-2:] == ['--tools', ''])
class Clock:
    def __init__(s): s.t = 1000.0; s.idle = 0
    def now(s): return s.t
    def sleep(s, n): s.t += n
def sim(seq, rounds, idle=lambda c: 0, down=lambda c: False, senddown=None):
    """down/senddown：該時刻 NOSTATION 是否沒回應（確認時／傳送時）"""
    c = Clock(); at = []; sent = []; tries = []; it = iter(seq)
    def read():
        at.append(c.t); v = next(it)
        if isinstance(v, Exception): raise v
        return v
    def net(bad, v=None):
        tries.append(c.t)
        if bad(c): raise a.Offline('x')
        if v: sent.append(v)
    r = a.loop(read, lambda v: net(senddown or down, v), lambda: net(down), lambda: idle(c), c.now, c.sleep, rounds)
    sim.tries = tries; return r, [round(y - x) for x, y in zip(at, at[1:])], sent
check('每 5 分鐘一次', sim([V(1, 2)] * 4, 4)[1] == [300] * 3, sim([V(1, 2)] * 4, 4)[1])
F = a.Failed('x'); g = sim([V(1, 2)] + [F] * 6 + [V(1, 2)] * 2, 9)[1]; check('連續失敗時拉長間隔，最多 60 分鐘，成功後恢復', g == [300, 300, 600, 1200, 2400, 3600, 3600, 300], g)
r = sim([V(1, 2), a.Unsafe('x'), V(9, 9)], 3); check('不安全時永久停止', r[0] == 2 and r[2] == [V(1, 2)], r)
r = sim([V(1, 2)] * 3, 3, lambda c: 9999 if 1100 < c.t < 9000 else 0); check('沒人操作時暫停，回來馬上更新', r[1][0] in range(7990, 8020) and r[1][1] == 300, r[1])
logs.clear(); sim([V(1, 2)] * 5 + [V(2, 2)], 6); check('數字沒變就不重複記錄', len(logs) == 2, logs)
r = sim([V(1, 2)] * 9, 9, down=lambda c: True); check('NOSTATION 一開始就不在：5 次後停止，完全沒執行 Claude', r[0] == 3 and r[2] == [] and len(sim.tries) == 5 and [y - x for x, y in zip(sim.tries, sim.tries[1:])] == [30] * 4 and r[1] == [], (r, sim.tries))
n = []; r = sim([V(1, 2), V(3, 4), V(5, 6)], 3, down=lambda c: False, senddown=lambda c: c.t > 1200); check('傳送失敗 5 次後停止，期間只讀過一次新數字', r[0] == 3 and r[2] == [V(1, 2)] and r[1] == [300], r)
r = sim([V(1, 2)] * 4, 4, senddown=lambda c: 1290 < c.t < 1400); check('第 4 次前恢復就繼續，沿用同一筆數字', r[0] == 0 and len(r[2]) == 4, r)
r = sim([V(1, 2)] * 6, 6, down=lambda c: 1290 < c.t < 1400 or 1890 < c.t < 2000); check('中間成功過就重新計算次數', r[0] == 0 and len(r[2]) == 6, r)
check('停止原因有寫進記錄', any('不再執行 Claude' in x for x in logs))
st = []; c = Clock(); a.loop(lambda: V(7, 8), lambda v: None, lambda: None, lambda: 9999 if c.t > 1500 else 0, c.now, c.sleep, 3, lambda s, i=None: st.append((s, i)), lambda: c.t > 5000)
check('狀態通知：正常與暫停；暫停中可手動更新', ('ok', V(7, 8)) in st and ('idle', None) in st and st[-1][0] == 'ok', st[-3:])
def dead(): raise a.Offline('x')
st = []; c = Clock(); a.loop(lambda: (7, 8), lambda v: None, dead, lambda: 0, c.now, c.sleep, 3, lambda s, i=None: st.append(s)); check('狀態通知：重試後變成已停止', st == ['retry'] * 5 + ['stopped'], st)
class Dev:                                              # 假的 NOSTATION
    def __init__(s): s.t, s.boot, s.awake, s.sent, s.down, s.old = 1000.0, 900.0, False, [], False, False; s.exp = False; s.until = 0
    def call(s, m, p, b=None):
        if s.down: raise a.Offline('x')
        if s.awake and s.t >= s.until: s.awake, s.exp = False, True
        if m == 'POST':
            on = json.loads(b)['on']
            if on != s.awake or not on: s.sent.append(on)               # 只記狀態改變；重複的「開」是續時間
            s.awake, s.exp, s.until = on, False, s.t + 300; return {}
        return dict(uptime=int(s.t - s.boot), **({} if s.old else dict(awake=s.awake, awake_expired=s.exp)))
    def restart(s): s.boot = s.t; s.awake = s.exp = False
d = Dev(); k = a.Awake(d.call, lambda: d.t)
def go(n=60): d.t += n; k.check()
k.check(); check('啟動時打開持續喚醒', d.sent == [True] and k.on is True); go(); go(); check('之後不重複送', d.sent == [True], d.sent)
d.awake = False; go(); check('從別處關掉就保持關閉', d.sent == [True] and k.on is False); d.restart(); go(); check('關閉時斷電重開，不會自己打開', d.sent == [True] and not d.awake)
k.set(a.ALWAYS); go(); d.t += 100; d.restart(); go(50); check('開啟時斷電重開（切換 USB），自動恢復開啟', d.sent == [True, True, True] and d.awake, d.sent)
d = Dev(); d.down = True; k = a.Awake(d.call, lambda: d.t)
try: k.check(); r = 0
except a.Offline: r = 1
d.down = False; k.check(); check('第一次連不上，重試時仍會打開', r and d.sent == [True]); d = Dev(); d.old = True; k = a.Awake(d.call, lambda: d.t); k.check(); go(); check('舊版韌體沒有這項功能時照常運作', d.sent == [] and k.on is None)
d = Dev(); k = a.Awake(d.call, lambda: d.t); k.check()
for _ in range(100): go()
check('執行期間一直續，不會自動關閉', d.sent == [True] and d.awake); d.t += 290; d.call('GET', ''); was = d.awake; d.t += 20; d.call('GET', ''); check('程式沒在執行：5 分鐘後自動關閉', was and not d.awake)
go(); check('這台電腦睡醒後（程式仍在）會恢復開啟', d.awake and d.sent == [True, True], d.sent); k.set(0); d.t += 4000; go(); check('使用者關掉的，不會因為時間到又打開', not d.awake and k.on is False)
def pause(idle, read=lambda: V(1, 2), end=20000, bad=lambda t: False):
    c = Clock(); beats = []; reads = []
    class Stop(Exception): pass
    def ready():
        if c.t > end: raise Stop
        beats.append(c.t)
        if bad(c.t): raise a.Offline('x')
    def rd(): reads.append(c.t); return read()
    try: r = a.loop(rd, lambda v: None, ready, lambda: idle(c.t), c.now, c.sleep, asked=lambda: False)
    except Stop: r = 'run'
    return r, max(y - x for x, y in zip(beats, beats[1:])), len(reads)
r = pause(lambda t: 9999 if t > 1200 else 0); check('沒人操作而暫停時仍每分鐘續，但不執行 Claude', r[0] == 'run' and r[1] <= 80 and r[2] == 1, r)
r = pause(lambda t: 9999 if t > 1200 else 0, bad=lambda t: t > 1200); check('暫停期間 NOSTATION 不在，不會因此停止程式', r[0] == 'run', r)
def nope(): raise a.Failed('x')
r = pause(lambda t: 0); check('平常執行時每分鐘續，仍每 5 分鐘才讀一次用量', r[0] == 'run' and r[1] <= 80 and 60 <= r[2] <= 65, r)
r = pause(lambda t: 0, nope); check('讀不到用量而拉長間隔時也照常續', r[0] == 'run' and r[1] <= 80, r)

# ---------- 設定檔 ----------
def conf(text):
    if text is None:
        if os.path.exists(u.CONFIG): os.remove(u.CONFIG)
    else: open(u.CONFIG, 'w', encoding='utf-8').write(text if isinstance(text, str) else json.dumps(text))
    return u.config()
check('沒有設定檔就用預設', conf(None) == (u.DEFAULT, []))
c, bad = conf('\ufeff{"host": "192.168.1.50", "usage": {"Fable": "f-5", "all models": "week"}, "awake_until": "8:05"}'); check('設定檔照用（含 BOM、大小寫、順序）', not bad and c['host'] == '192.168.1.50' and list(c['usage'].items()) == [('fable', 'F-5'), ('all models', 'WEEK')] and c['awake_until'] == '08:05', (c, bad))
c, bad = conf('{\n"host": "x"\n"usage": 1}'); check('格式錯：說出第幾行並全部用預設', c == u.DEFAULT and len(bad) == 1 and '第 3 行' in bad[0], bad)
for n, x in (('超過 6 個字', {'fable': 'TOOLONG'}), ('中文', {'fable': '用量'}), ('空的', {'fable': ''}), ('不是字', {'fable': 5}), ('重複的名稱', {'fable': 'A', 'all models': 'a'}), ('重複的項目', {'fable': 'A', 'Fable': 'B'}), ('三項', {'a': 'A', 'b': 'B', 'c': 'C'}), ('沒有項目', {}), ('不是物件', ['CLAUDE'])):
    c, bad = conf(dict(usage=x, awake_until='07:30')); check('usage %s：只有這一項用預設並說明' % n, c['usage'] == u.DEFAULT['usage'] and c['awake_until'] == '07:30' and len(bad) == 1 and 'usage' in bad[0], (c, bad))
check('JSON 裡同一個名字寫兩次也會說', '兩次' in conf('{"usage": {"fable": "A", "fable": "B"}}')[1][0])
for k_, x in (('host', 'http://1.2.3.4'), ('host', 5), ('host', ''), ('awake_until', '25:00'), ('awake_until', 1830), ('awake_until', '18:3'), ('wifi', 5), ('wifi', ['']), ('wifi', [1]), ('wifi', {'a': 1})): c, bad = conf({k_: x}); check('%s 寫成 %r：用預設並說明' % (k_, x), c == u.DEFAULT and len(bad) == 1 and k_ in bad[0], bad)
check('wifi 可以寫一個字串或多個，一字不改', [conf(dict(wifi=x))[0]['wifi'] for x in ('A b', ['家裡 5G', ' x '], [])] == [['A b'], ['家裡 5G', ' x '], []] and conf(dict(wifi=[]))[1] == [])
check('wifi 寫錯的說明不會帶出內容', '秘密' not in conf(dict(wifi=['秘密', 5]))[1][0])
def names(how, name): NET.how, NET.name = how, name; NET.calls.clear(); return a.wifi_names()
check('讀 WiFi 名稱：中文、空格、冒號，不會抓成 BSSID', all(names('netsh', x) == ([x], False) for x in ('Home', '家裡 的 WiFi', 'a: b', 'x 2', '&<>"', 'café')) and NET.calls == ['netsh'])
check('讀 WiFi 名稱：被當成單位元組的中文會還原', names('netsh', '家裡'.encode().decode('latin-1')) == (['家裡'], False)); check('沒連上與讀不到分得開，沒連上時不必再用較慢的方式', names('netsh', None) == ([], False) and NET.calls == ['netsh'] and names('none', None) == (None, True) and NET.calls == ['netsh', 'profile'])
check('中文版 Windows 的標題也認得', (setattr(a, 'hidden', lambda *x: (0, HEAD + '    狀態                  : 連線\r\n    SSID                   : 家\r\n    AP BSSID               : 0\r\n    設定檔                 : 別的\r\n')) or a.wifi_names()) == (['家'], False)); a.hidden = lambda *x: NET.run(*x)
check('沒開定位權限時改用網路設定檔', names('profile', '家裡 2') == (['家裡 2'], True)); check('執行系統指令：UTF-8 正確、失敗不會當掉', real_hidden([sys.executable, '-c', "import sys; sys.stdout.buffer.write('家 1'.encode())"]) == (0, '家 1') and real_hidden(['沒有這個程式']) == (1, ''))
NET = Net()
check('不認得的項目會說', '「awake_untill」' in conf(dict(awake_untill='1:00'))[1][0]); conf(None)
def busy():
    """一邊寫設定一邊讀一秒：不可讀錯，也不可寫失敗"""
    conf(dict(wifi=['a'])); wrong = []; end = time.time() + 1
    def read():
        while time.time() < end:
            c, bad = u.config()
            if bad or c['wifi'] != ['a']: wrong.append(bad)
    t = [threading.Thread(target=read) for _ in range(2)]; [x.start() for x in t]
    while time.time() < end:
        try: u.save_wifi(['a'])
        except OSError as e: wrong.append(e)
    [x.join() for x in t]; conf(None); return wrong
if PART == '判讀': wrong = busy(); check('設定檔同時讀寫不會出錯', not wrong, wrong[:2])
def push_error(*x):
    try: return u.parse_push(x)
    except ValueError as e: return str(e)
check('push 的寫法', push_error('claude=72', 'F-5=-') == {'CLAUDE': 72, 'F-5': None} and push_error('A:B=0.5') == {'A:B': .5}); check('push 寫錯都會擋下', all(isinstance(push_error(*x), str) for x in (['72'], ['A=101'], ['A=-1'], ['A=x'], ['A=nan'], ['A='], ['=5'], ['A=1', 'a=2'], ['A=1', 'B=2', 'C=3'], ['TOOLONG=1'])))
t0 = time.mktime((2026, 12, 31, 17, 30, 0, 0, 0, -1)); f = lambda x: time.strftime('%m-%d %H:%M', time.localtime(a.next_time(x, t0))); check('開到幾點：下一個那個時間（跨日、跨年、剛好現在）', [f(x) for x in ('18:30', '08:00', '17:30')] == ['12-31 18:30', '01-01 08:00', '01-01 17:30'])

# ---------- 假的 ESP32：真的開 HTTP，時間由測試控制 ----------
class Esp:
    """new=照 docs/next-changes.md 的新韌體；否則照 0.14.0（用量要密碼、固定名稱、awake 只認 on）"""
    PW = 'test-only'
    def __init__(s, new): s.new, s.t, s.idle = new, float(int(time.time())), 0; s.log = []; s.usage = None; s.down = s.lose = s.drop = False; s.slow = 0; s.restart()
    def restart(s): s.boot, s.on, s.end, s.exp = s.t, False, 0, False; s.usage = None
    def now(s): return s.t
    def sleep(s, n): s.t += n; s.tick()
    def tick(s):
        if s.on and s.t >= s.end: s.on, s.exp = False, True
    def key(s): s.tick(); s.on, s.end, s.exp = not s.on, math.inf, False        # 按一下：開關對調，打開的沒有期限
    def web(s, **j): s.answer('POST', '/api/awake', json.dumps(j), {'X-Nostation': '1'}); s.log.pop()      # 網頁或別的程式送的，不算進小程式的紀錄
    def left(s): return 0 if not s.on else -1 if s.end == math.inf else math.ceil(s.end - s.t)
    def posts(s, path): return [json.loads(b) for m, p, b, h in s.log if m == 'POST' and p == path]
    def answer(s, m, p, body, h):
        s.tick(); s.log.append((m, p, body, h)); own = h.get('X-Nostation') == '1'
        if (m, p) == ('GET', '/api/status'): return 200, dict(version='0.15.0' if s.new else '0.14.0', uptime=int(s.t - s.boot), awake=s.on, awake_left=s.left(), awake_expired=s.exp, **(dict(mdns=True) if s.new else {}))
        if p == '/api/usage':
            if not (own or 'X-Auth' in h if s.new else h.get('X-Auth') == s.PW): return 401, dict(ok=False, msg='wrong password')
            if m == 'GET':
                if s.new: return 200, dict(items=[dict(key=k, value=v) for k, v in s.usage.items()] if s.usage else [], age=5 if s.usage else -1)
                return 200, dict(claude=-1, fable=-1, age=-1, **{}) if not s.usage else dict({k: -1 if v is None else v for k, v in s.usage.items()}, age=5)
            j = json.loads(body, object_pairs_hook=lambda x: x); ok = all(v is None or type(v) in (int, float) and 0 <= v <= 100 for _, v in j); names = [k.upper() for k, _ in j]
            if s.new: ok = ok and 1 <= len(j) <= 2 and len(set(names)) == len(names) and all(1 <= len(n) <= 6 and all(x in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-.:%' for x in n) for n in names); r = dict(zip(names, [v for _, v in j]))
            else: d = dict(j); ok = ok and 'claude' in d; r = dict(claude=d.get('claude'), fable=d.get('fable'))
            if not ok: return 400, dict(ok=False, msg='invalid value')
            s.usage = r; return 200, dict(ok=True, msg='saved')
        if (m, p) == ('POST', '/api/awake'):
            j = json.loads(body); n = j.get('minutes')
            if not own: return 403, dict(ok=False, msg='X-Nostation header missing')
            if type(j.get('on')) is not bool or s.new and 'minutes' in j and not (type(n) is int and 1 <= n <= 1440): return 400, dict(ok=False, msg='invalid value')
            s.on, s.exp = j['on'], False; s.end = s.t + (n * 60 if s.new and n else 300); return 200, dict(ok=True, msg='on' if s.on else 'off')
        return 404, {}
class Web(http.server.BaseHTTPRequestHandler):
    def go(s):
        b = s.rfile.read(int(s.headers.get('Content-Length') or 0))
        if Web.dev.down or s.command == 'POST' and Web.dev.drop: s.close_connection = True; return
        if s.command == 'POST': Web.dev.t += Web.dev.slow           # 請求很慢才送到
        st, r = Web.dev.answer(s.command, s.path, b.decode(), {k.title(): v for k, v in s.headers.items()}); r = json.dumps(r).encode()
        if s.command == 'POST' and Web.dev.lose: s.close_connection = True; return     # 已經生效，但回覆沒送到
        s.send_response(st); s.send_header('Content-Length', str(len(r))); s.end_headers(); s.wfile.write(r)
    do_GET = do_POST = go
    def log_message(s, *x): pass
def ck(n, ok, i=''): check(n, ok, i, PART)
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Web); threading.Thread(target=srv.serve_forever, daemon=True).start(); HERE = '127.0.0.1:%d' % srv.server_port
def dev(new, password=None):
    Web.dev = Esp(new); a.said.clear(); logs.clear(); shutil.rmtree(u.SECRET, True)
    if password: os.makedirs(u.SECRET); open(os.path.join(u.SECRET, 'passwords.csv'), 'w').write('key,type,encoding,value\nap_pass,data,string,other\nota_pass,data,string,%s\n' % password)
    return Web.dev
# 假的 claude：真的當成外部程式執行，印出 out.json。確定找到的是它才繼續，絕不執行真的
BIN = os.path.join(TMP, 'bin'); os.makedirs(BIN); OUT = os.path.join(BIN, 'out.json'); path = os.environ['PATH']
if os.name == 'nt': open(os.path.join(BIN, 'claude.cmd'), 'w').write('@echo x>>"%~dp0runs.txt"\n@type "%~dp0out.json"\n'); os.environ['PATH'] = BIN + os.pathsep + os.path.join(os.environ['SystemRoot'], 'System32')
else: open(os.path.join(BIN, 'claude'), 'w').write('#!/bin/sh\ncd "$(dirname "$0")"; echo x >> runs.txt; cat out.json\n'); os.chmod(os.path.join(BIN, 'claude'), 0o755); os.environ['PATH'] = BIN + os.pathsep + path
if os.path.normcase(os.path.dirname(shutil.which('claude') or '')) != os.path.normcase(BIN): sys.exit('找不到假的 claude，停止測試')
def says(**k): open(OUT, 'w', encoding='utf-8').write(J(S, **k))
def runs(): p = os.path.join(BIN, 'runs.txt'); return len(open(p).readlines()) if os.path.exists(p) else 0
def until(d, k, minutes, at=lambda n: None, read=a.read_usage):
    """用真的 loop 跑這麼多分鐘（假的時間）；at(第幾分鐘) 可以在途中動手"""
    class Stop(Exception): pass
    begin = d.t; seen = [-1]; states = []
    def sleep(n):
        d.sleep(n); m = int((d.t - begin) // 60)
        while seen[0] < m and seen[0] < minutes: seen[0] += 1; at(seen[0])
        if m >= minutes: raise Stop
    try: r = a.loop(read, ready=k.check, idle=lambda: d.idle, now=d.now, sleep=sleep, tell=lambda s, i=None: states.append(s))
    except Stop: r = 'run'
    return r, states
def awake(d): return a.Awake(now=d.now)
def secret_used(d): return any('X-Auth' in h for _, _, _, h in d.log)
says(); os.environ['ESP_HOST'] = HERE

if PART == '新韌體':
    # 新韌體
    d = dev(True); k = awake(d); n = runs(); r = until(d, k, 30)
    ck('新：沒有密碼檔也能送，名稱照預設', d.usage == {'CLAUDE': 73, 'FABLE': 70} and not secret_used(d) and r[0] == 'run', (d.usage, r))
    ck('新：跑 30 分鐘，每 5 分鐘讀一次、每分鐘續、都不帶期限', runs() - n == 6 and 25 <= len(d.posts('/api/awake')) <= 31 and all(p == {'on': True} for p in d.posts('/api/awake')) and d.on, (runs() - n, len(d.posts('/api/awake'))))
    conf(dict(usage={'fable': 'f-5', 'session': '5h'})); until(d, k, 11); ck('新：途中改設定檔，不用重新啟動就生效，順序正確', list(d.usage.items()) == [('F-5', 70), ('5H', 9)], d.usage)
    logs.clear(); conf('{"usage": {"fable": "太長的名稱不行"}}'); until(d, k, 11); ck('新：設定寫錯時用預設，記錄只說一次', list(d.usage) == ['CLAUDE', 'FABLE'] and sum('config.json 的 usage' in x for x in logs) == 1, logs); conf(None)
    d = dev(True); k = awake(d); k.check(); d.log.clear(); logs.clear(); k.set(d.t + 3600); t0 = d.t; until(d, k, 58); ck('新：開 1 小時只送一次，之後不續', d.posts('/api/awake') == [{'on': True, 'minutes': 60}] and d.on and k.text().startswith('開到 '), d.posts('/api/awake'))
    until(d, k, 5); ck('新：到期自己關，之後不再打開', not d.on and k.on is False and k.end == 0 and k.text() == '關' and len(d.posts('/api/awake')) == 1 and d.t > t0 + 3600, (d.posts('/api/awake'), k.text()))
    d = dev(True); k = awake(d); k.check(); k.set(d.t + 7200); d.log.clear(); until(d, k, 40, lambda m: m == 30 and d.restart()); p = d.posts('/api/awake'); ck('新：重新開機後只補送剩下的時間', len(p) == 1 and p[0]['minutes'] in (89, 90) and d.on, p)
    d.restart(); d.on = False; d.t = k.end + 100; d.boot = d.t - 5; d.log.clear(); k.check(); ck('新：重新開機時已經到期就不補送', not d.posts('/api/awake') and not d.on and k.end == 0)
    d = dev(True); k = awake(d); k.check(); k.set(0); d.log.clear(); until(d, k, 10, lambda m: m == 5 and d.restart()); ck('新：選了關閉，重新開機也不會打開', not d.posts('/api/awake') and not d.on)
    def fresh(end=None):
        """剛啟動、已經續過幾次的狀態；之後的請求從空的開始記"""
        d = dev(True); k = awake(d); k.check(); d.sleep(60); k.check()
        if end is not None: k.set(end(d))
        d.log.clear(); logs.clear(); return d, k
    def beats(n, step=60):
        for _ in range(n): d.sleep(step); k.check()
    P = lambda: d.posts('/api/awake')
    HOUR = lambda d: d.t + 3600
    for sec in (1, 30, 59):                             # 上次續完後第幾秒
        w = '新（續完後 %d 秒）：' % sec
        d, k = fresh(); d.sleep(sec); d.key(); d.sleep(60 - sec); k.check(); beats(20); ck(w + '按鍵關掉就不再打開，選單顯示關', not P() and not d.on and k.text() == '關' and k.end == 0 and len(logs) == 1, (P(), k.text(), logs))
        d.sleep(sec); d.key(); d.sleep(60 - sec); k.check(); beats(20); ck(w + '按鍵打開沒有期限，不送', not P() and d.left() == -1 and k.text() == '開，沒有期限', (P(), k.text()))
        d.key(); beats(3); ck(w + '再按一次關掉，保持關閉', not P() and not d.on and k.text() == '關')
        d, k = fresh(); d.sleep(sec); d.key(); d.key(); d.sleep(60 - sec); k.check(); beats(10); ck(w + '連按兩下（關再開）變成沒有期限，不送', not P() and d.left() == -1)
        for mins in (480, 3):
            d, k = fresh(); d.sleep(sec); d.web(on=True, minutes=mins); e = d.end; d.sleep(60 - sec); k.check(); beats(2); mid = d.on or mins == 3; d.sleep(max(0, e - d.t - 590)); beats(12); ck(w + '網頁設 %d 分鐘不會被蓋掉，最後 5 分鐘也不續，到期就關、不再打開' % mins, not P() and mid and d.end == e and not d.on and k.text() == '關', (P(), d.on, k.text()))
        d, k = fresh(HOUR); d.sleep(sec); d.key(); d.sleep(60 - sec); beats(80); ck(w + '有期限時按鍵關掉，期限一併取消', not P() and not d.on and k.end == 0)
        d, k = fresh(HOUR); d.sleep(sec); d.web(on=True, minutes=480); beats(5); ck(w + '有期限時網頁改設 8 小時，照網頁的', not P() and d.left() > 28000 and k.end == 0)
    d, k = fresh(); d.sleep(30); d.web(on=False); beats(5); ck('新：網頁關掉就保持關閉', not P() and not d.on and k.text() == '關')
    d, k = fresh(); d.sleep(30); d.web(on=True); d.sleep(30); k.check(); beats(5); ck('新：別的程式也設 5 分鐘，時間對不上就讓給它', not P() and not d.on)
    d, k = fresh(); d.key(); beats(3); k.set(a.ALWAYS); d.log.clear(); beats(10); ck('新：使用者從選單重新選「一直開」就恢復續', len(P()) == 10 and d.on and k.text() == '程式執行時一直開')
    d.sleep(1200); off = not d.on; beats(2); ck('新：電腦睡眠太久而自己到期，睡醒後恢復一直開', off and d.on)
    # 重新開機
    d, k = fresh(); d.sleep(20); d.restart(); beats(3); ck('新：一直開時重新開機，恢復並繼續續', d.on and len(P()) == 3)
    d, k = fresh(); d.key(); beats(2); d.restart(); beats(5); ck('新：關著時重新開機，不會打開', not P() and not d.on)
    d, k = fresh(); d.key(); d.key(); beats(2); d.restart(); beats(5); ck('新：按鍵打開（沒有期限）時重新開機，改成由程式一直續', d.on and len(P()) == 5 and k.end == a.ALWAYS)
    d, k = fresh(); d.web(on=True, minutes=480); beats(30); d.restart(); beats(5); ck('新：網頁設 8 小時途中重新開機，補送剩下的時間一次', len(P()) == 1 and 448 <= P()[0]['minutes'] <= 451 and d.on, P())
    d, k = fresh(HOUR); d.restart(); d.key(); beats(5); ck('新：重新開機後使用者先按了按鍵，就照按鍵的', not P() and d.left() == -1)
    d, k = fresh(); d.sleep(3000); d.restart(); d.sleep(4000); k.check(); ck('新：電腦睡著時重新開機過（uptime 已經比較大），仍會恢復', d.on and len(P()) == 1)
    # 小程式剛啟動
    def start(f): d = dev(True); d.sleep(500); f(d); k = awake(d); k.check(); return d, k
    d, k = start(lambda d: d.key()); beats(5); ck('新：啟動時按鍵已經打開，不動它', not P() and d.left() == -1 and k.text() == '開，沒有期限')
    d, k = start(lambda d: d.web(on=True, minutes=480)); beats(5); ck('新：啟動時已經設了 8 小時，不動它', not P() and d.left() > 28000)
    d, k = start(lambda d: (d.web(on=True), d.sleep(100))); beats(20); ck('新：啟動時剩不到 5 分鐘（上次執行留下的），接手續', d.on and len(P()) == 21 and k.end == a.ALWAYS)
    d, k = start(lambda d: None); ck('新：啟動時關著就自動打開', d.on and P() == [{'on': True}])
    # 不可誤判成別人改的
    d, k = fresh(); d.slow = 20; beats(20); ck('新：網路很慢（請求晚 20 秒才到）仍正常續', d.on and len(P()) == 20 and k.end == a.ALWAYS, len(P()))
    d, k = fresh(); d.lose = True; d.sleep(60)
    try: k.check(); lost = False
    except a.Offline: lost = True
    d.lose = False; beats(5); ck('新：送到了但沒收到回覆，下次仍認得是自己的', lost and d.on and len(P()) == 6 and k.end == a.ALWAYS, P())
    d, k = fresh(); d.drop = True; d.sleep(60)
    try: k.check(); lost = False
    except a.Offline: lost = True
    d.drop = False; beats(3); ck('新：請求沒送到，下次仍認得上一次送的', lost and d.on and len(P()) == 3 and k.end == a.ALWAYS, P())
    d, k = fresh(); d.sleep(60); d.key(); d.key(); d.sleep(240); k.check(); ck('新：按鍵打開（沒有期限）剛好碰上原本到期的時刻，也不送', not P() and d.left() == -1, P())
    d, k = fresh(); k.now = lambda: d.t + 3600; beats(3); k.now = lambda: d.t - 3600; beats(10); ck('新：電腦時鐘被調整，仍正常續', d.on and len(P()) == 13 and k.end == a.ALWAYS, len(P()))
    d = dev(True); k = awake(d); k.check(); k.set(a.next_time('00:00', d.t)); p = d.posts('/api/awake')[-1]['minutes']; ck('新：開到幾點換算成分鐘，範圍正確', 1 <= p <= 1440 and 0 <= d.end - k.end < 61, p); k.set(d.t + 86400); ck('新：剛好 24 小時也收', d.left() == 86400)

if PART == '舊韌體':
    # 舊韌體 0.14.0
    d = dev(False, Esp.PW); k = awake(d); until(d, k, 12); ck('舊：用密碼、照舊格式送', d.usage == {'claude': 73, 'fable': 70} and d.on, d.usage); ck('舊：持續喚醒的請求和以前一樣，密碼只用在用量', all(p == {'on': True} for p in d.posts('/api/awake')) and not any('X-Auth' in h for _, p, _, h in d.log if p != '/api/usage'))
    conf(dict(usage={'fable': 'F-5', 'all models': 'WEEK'})); until(d, k, 11); ck('舊：自訂名稱與順序時數字不會放錯列，並說明', d.usage == {'claude': 73, 'fable': 70} and sum('固定' in x or '更新韌體' in x for x in logs) == 1, (d.usage, logs)); conf(dict(usage={'session': '5H'})); until(d, k, 11); ck('舊：沒有對應的項目就是未知', d.usage == {'claude': None, 'fable': None}, d.usage); conf(None)
    k.set(d.t + 3600); d.log.clear(); until(d, k, 58); ck('舊：有期限時由程式續，不送期限', d.on and len(d.posts('/api/awake')) > 50 and all(p == {'on': True} for p in d.posts('/api/awake')))
    until(d, k, 5); t1 = [i for i, p in enumerate(d.posts('/api/awake')) if not p['on']]; ck('舊：到期由程式關掉，之後不再打開', not d.on and len(t1) == 1 and t1[0] == len(d.posts('/api/awake')) - 1 and k.end == 0, t1)
    k.set(d.t + 3600); until(d, k, 20, lambda m: m == 10 and d.restart()); ck('舊：期限內重新開機會恢復', d.on and k.end > 0); d.idle = 9999; until(d, k, 45); ck('舊：沒人操作而暫停時，期限照樣到期', not d.on and k.end == 0); d.idle = 0
    k.set(d.t + 3600); d.sleep(1200); assert not d.on; until(d, k, 2); ck('舊：電腦睡眠太久而自動關閉，期限內會恢復', d.on); d.sleep(3600); until(d, k, 2); ck('舊：睡醒時已經過期就不恢復', not d.on and k.end == 0)
    k.set(d.t + 3600); d.on = False; until(d, k, 3); ck('舊：期限內從別處關掉就保持關閉', not d.on and k.end == 0)
    k.set(d.t + 7200); until(d, k, 2); Web.dev = d2 = Esp(True); d2.t = d2.boot = d.t + 30; k.now = d2.now; until(d2, k, 3); p = d2.posts('/api/awake'); ck('途中從舊韌體更新成新韌體：改送剩下的時間一次，用量改用名稱', len(p) == 1 and 110 < p[0]['minutes'] <= 120 and d2.usage == {'CLAUDE': 73, 'FABLE': 70}, (p, d2.usage))
    d = dev(False); n = runs(); r = until(d, awake(d), 30); ck('舊：沒有密碼檔時說清楚，5 次後停止', r[0] == 3 and any('要密碼' in x for x in logs) and runs() - n == 1, (r, logs))

if PART == '保護':
    # 保護（兩種韌體、真的執行假程式）
    for new in (True, False):
        w = '新：' if new else '舊：'; d = dev(new, Esp.PW); k = awake(d); n = runs()
        r = until(d, k, 60, lambda m: m == 7 and says(num_turns=1, total_cost_usd=.01)); ck(w + '呼叫到模型就永久停止，不再執行', r[0] == 2 and r[1][-1] == 'stopped' and runs() - n == 3, (r, runs() - n)); says()
        d.down = True; n = runs(); r = until(d, k, 60); ck(w + 'NOSTATION 不在：5 次後停止，沒執行 claude', r[0] == 3 and r[1] == ['retry'] * 5 + ['stopped'] and runs() == n, r)
        d.down = False; d.idle = 9999; r = until(d, k, 60); ck(w + '沒人操作就暫停，不執行 claude', r[0] == 'run' and runs() == n and d.on); d.idle = 0

# 只在指定的 WiFi 執行
if PART == 'WiFi':
    SECRETS = ('家裡 的 WiFi', 'Cafe 5G', 'home'); every = []; a.log = lambda m: (logs.append(m), every.append(m))
    def begin(name, how='netsh', want=['家裡 的 WiFi'], new=True): NET.how, NET.name = how, name; NET.calls.clear(); conf(dict(wifi=want)); d = dev(new, Esp.PW); return d, awake(d), runs()
    HOME = '家裡 的 WiFi'
    for new in (True, False):
        w = '新：' if new else '舊：'
        d, k, n = begin(None, new=new); r = until(d, k, 90); ck(w + '一開始就沒連上：等 90 分鐘，完全不執行 Claude、不連 NOSTATION、不算失敗', r[0] == 'run' and set(r[1]) == {'wifi'} and not d.log and runs() == n and not any('失敗' in x for x in logs), (r[0], set(r[1]), len(d.log)))
        ck(w + '等待時每 30 秒查一次，記錄只說一次', 175 <= len(NET.calls) <= 182 and len(logs) == 1, (len(NET.calls), logs)); NET.name = HOME; r = until(d, k, 1); ck(w + '連上後一分鐘內開始並更新', runs() == n + 1 and d.usage and d.on and r[1][0:1] == ['ok'] or r[1][:2] == ['wifi', 'start'], r[1])
        d, k, n = begin(HOME, new=new); mark = []
        def leave(m):
            if m == 7: NET.name, d.down = 'Cafe 5G', False; mark.append((len(d.log), runs()))
            if m == 8: mark.append((len(d.log), runs()))
            if m == 40: NET.name = HOME; mark.append((len(d.log), runs(), d.on))
        r = until(d, k, 42, leave); ck(w + '中途換到別的 WiFi：不再連線、不執行 Claude、不送「關」，讓它自己關', mark[1] == mark[0] and mark[2] == (*mark[0], False) and all(p['on'] for p in d.posts('/api/awake')), mark)
        ck(w + '回來後馬上更新一次，持續喚醒也恢復，沒有停止', r[0] == 'run' and runs() == mark[0][1] + 1 and d.on and 'retry' not in r[1] and 'stopped' not in r[1], (r, runs() - mark[0][1]))
    late = []; a.WIFI = 47                              # 故意和續時間的 60 秒錯開，真的時間不會剛好對齊
    for sec in range(310, 380, 10):                     # 在不同的秒數離開，之後一次都不能連
        d, k, n = begin(HOME); t0, step = d.t, d.sleep; seen = []
        def move(x):
            step(x)
            if d.t - t0 >= sec and not seen: NET.name = 'Cafe 5G'; seen.append(len(d.log))
        d.sleep = move; until(d, k, 12); late.append(len(d.log) - seen[0])
    a.WIFI = 30; ck('不管在續時間的前後哪一刻離開，之後一次都沒有連線', late == [0] * 7, late)
    d, k, n = begin(HOME); r = until(d, k, 9, lambda m: m in (6, 7) and setattr(NET, 'name', None if m == 6 else HOME)); ck('短暫離開一分鐘再回來，也馬上更新，不等 5 分鐘', runs() - n == 3, runs() - n)
    # 離開的時機剛好碰上失敗、讀用量
    d, k, n = begin(HOME)
    def flaky(m):
        if m % 10 == 2: d.down = True                   # 先連不上（還在 WiFi），一分多鐘後才離開
        if m % 10 == 6: NET.name = None
        if m % 10 == 9: NET.name, d.down = HOME, False
    r = until(d, k, 60, flaky); ck('每次失敗兩三次後就離開，回來重新計算，60 分鐘都不會停止', r[0] == 'run' and 'retry' in r[1] and 'wifi' in r[1], r[0])
    d, k, n = begin(HOME); d.down = True; check_ = k.check; k.check = lambda: (setattr(NET, 'name', None), check_()); r = until(d, k, 60); ck('連不上是因為剛離開 WiFi：不算失敗', r[0] == 'run' and set(r[1]) == {'wifi'} and not any('失敗' in x for x in logs), (r[1][:5], logs))
    d, k, n = begin(HOME); d.down = True; r = until(d, k, 60); ck('還在 WiFi 上但 NOSTATION 不在：照舊 5 次後停止', r[0] == 3 and r[1].count('retry') == 5 and runs() == n, r)
    d, k, n = begin(HOME)
    def gone(): NET.name = None; mark[:] = [len(d.log)]; return V(1, 2)
    r = until(d, k, 5, read=gone); ck('讀用量的時候離開：讀到的不送出', len(d.log) == mark[0] and d.usage is None and r[1][-1] == 'wifi')
    d, k, n = begin(HOME); says(num_turns=1); r = until(d, k, 5); says(); ck('設了 WiFi 時，呼叫到模型一樣永久停止', r[0] == 2)
    # 名稱的比對
    for name, want, how, ok, w in ((HOME, [HOME], 'netsh', 1, '中文與空格'), ('Cafe 5G', [HOME, 'Cafe 5G'], 'netsh', 1, '多個名稱其中一個'), ('a.c', ['abc'], 'netsh', 0, '不當成樣式'), ('Home', ['home'], 'netsh', 0, '大小寫不同'), ('home2', ['home'], 'netsh', 0, '只有開頭相同'),
                                   ('home 2', ['home'], 'netsh', 0, 'SSID 本來就叫「… 2」'), ('home 2', ['home'], 'profile', 1, '設定檔多出「 2」'), (HOME, [HOME], 'profile', 1, '設定檔的中文名稱'), ('home x', ['home'], 'profile', 0, '設定檔的別的名稱'), ('Cafe 5G', [HOME], 'netsh', 0, '別的 WiFi'), (None, [HOME], 'none', 0, '兩種都讀不到')):
        d, k, n = begin(name, how, want); r = until(d, k, 2); ck('比對：%s → %s' % (w, '執行' if ok else '等待'), bool(d.log) == bool(ok) and (runs() > n) == bool(ok) and ('wifi' in r[1]) != bool(ok), r)
    NET.how, NET.name = 'none', None; conf(dict(wifi=[HOME])); ck('讀不到時說明原因', a.Wifi().away() == HOME + '（讀不到 WiFi 名稱）'); NET.how = 'netsh'; ck('只是沒連上時，只寫在等什麼', a.Wifi().away() == HOME)
    # 沒設定、改設定
    for want in (None, []):
        d, k, n = begin(None); conf(None if want is None else dict(wifi=want)); r = until(d, k, 30); ck('沒設定（%s）：行為不變，連查都不查' % ('沒有這一項' if want is None else '空的'), r[0] == 'run' and set(r[1]) == {'ok'} and runs() - n == 6 and not NET.calls, (r, NET.calls))
    d, k, n = begin('home'); until(d, k, 5, lambda m: m == 3 and conf(dict(wifi=['home']))); ck('等待途中把目前的名稱加進設定，不用重新啟動', d.on and runs() == n + 1); conf(None)
    ck('記錄裡沒有任何 WiFi 名稱', every and not any(x in m for m in every for x in SECRETS)); NET = Net()

if PART == '指令與圖示':
    # esp_usage.py 指令
    def cli(*x):
        f = io.StringIO()
        try:
            with contextlib.redirect_stdout(f): u.main(list(x))
        except SystemExit as e: return str(e)
        return f.getvalue().strip()
    d = dev(True); ck('指令（新）：還沒收過', cli('get') == '還沒收過用量'); ck('指令（新）：push、get', cli('push', 'week=72.4', 'F-5=-') == '已送出' and d.usage == {'WEEK': 72.4, 'F-5': None} and 'WEEK 72%  F-5 --' in cli('get'), (d.usage, cli('get'))); ck('指令：寫錯會說明', '0–100' in cli('push', 'A=200') and '名稱=數值' in cli('push', '72'))
    d = dev(False, Esp.PW); ck('指令（舊）：push、get', cli('push', 'fable=3', 'claude=72') == '已送出' and d.usage == {'claude': 72, 'fable': 3} and 'CLAUDE 72%  FABLE 3%' in cli('get'), (d.usage, cli('get'))); ck('指令（舊）：其他名稱會說不支援', '固定名稱' in cli('push', 'WEEK=1')); dev(False); ck('指令（舊）：沒有密碼檔會說', '要密碼' in cli('get'), cli('get'))
    os.environ.pop('ESP_HOST'); conf(dict(host=HERE)); d = dev(True); ck('位址可以寫在設定檔', cli('push', 'A=1') == '已送出' and d.usage == {'A': 1}); os.environ['ESP_HOST'] = '127.0.0.1:9'; ck('環境變數 ESP_HOST 優先於設定檔', u.address() == '127.0.0.1:9'); os.environ['ESP_HOST'] = HERE; conf(None)

    # 右下角圖示：真的建立選單，只換掉「放上圖示」與「等使用者點」，不會出現在畫面上
    if os.name == 'nt':
        import usage_tray as y
        shown = []; click = [0]; add = y.U.AppendMenuW; y.S.Shell_NotifyIconW = lambda op, n: 1; y.U.SetForegroundWindow = lambda h: 1; opened = []; y.subprocess = types.SimpleNamespace(Popen=opened.append)
        def append(m, f, i, t): shown.append((m, f, i, t)); return add(m, f, i, t)
        def track(m, *x): return click[0]
        y.U.AppendMenuW, y.U.TrackPopupMenu = append, track
        def menu(c=0): shown.clear(); click[0] = c; tray.menu(); return [(f, i, t) for _, f, i, t in shown]
        def wait(f, t=20):
            end = time.time() + t
            while not f() and time.time() < end: time.sleep(.05)
            return f()
        def text(m): return ' | '.join(t or '' for _, _, t in m)
        def head(m): return next(x for x in m if x[0] & y.POPUP)
        def ticked(m): return [i for f, i, t in m if f == y.CHECK]
        class Real(Esp):                                    # 圖示用真的時間
            def tick(s): s.t = time.time(); super().tick()
        def real(new): d = dev(new, Esp.PW); Web.dev = d = Real(new); return d
        d = real(True); conf(dict(usage={'all models': 'WEEK', 'fable': 'F-5'}, awake_until='18:30')); tray = y.Tray(); ck('選單：連上之前不能選持續喚醒', head(menu())[0] & y.GRAY)
        tray.begin(); ck('圖示：讀到並送出', wait(lambda: tray.state == 'ok' or tray.ask.set() or tray.wake.set()) and d.usage == {'WEEK': 73, 'F-5': 70}, (tray.state, tray.info)); m = menu(); ck('選單：用量用自己的名稱，有全部選項與設定的時間', 'WEEK 73%　F-5 70%' in text(m) and all(x in text(m) for x in ('程式執行時一直開', '開 1 小時', '開 2 小時', '開 4 小時', '18:30', '關閉')) and ticked(m) == [10] and head(m)[2] == '持續喚醒：程式執行時一直開', m)
        ck('滑鼠移上去的字', 'WEEK 73%　F-5 70%' in tray.tip() and len(tray.tip()) < 127, tray.tip())
        for i, mins in ((11, 60), (12, 120), (14, 240)): menu(i); ck('選單：開 %d 小時' % (mins // 60), wait(lambda: d.posts('/api/awake')[-1] == {'on': True, 'minutes': mins}) and wait(lambda: ticked(menu()) == [i]) and '開到' in head(menu())[2], (d.posts('/api/awake')[-1], menu()))
        menu(15); ck('選單：開到設定的時間', wait(lambda: ticked(menu()) == [15]) and head(menu())[2] == '持續喚醒：開到 18:30', menu()); menu(19); ck('選單：關閉', wait(lambda: not d.on) and wait(lambda: ticked(menu()) == [19]) and head(menu())[2] == '持續喚醒：關', menu())
        d.key(); tray.awake.check(); m = menu(); ck('選單：按鍵打開時顯示沒有期限，不勾任何一項', head(m)[2] == '持續喚醒：開，沒有期限' and ticked(m) == [], m)
        d.key(); tray.awake.check(); m = menu(); ck('選單：按鍵關掉後跟著顯示關', head(m)[2] == '持續喚醒：關' and ticked(m) == [19], m)
        d.web(on=True, minutes=480); tray.awake.check(); m = menu(); ck('選單：網頁設的期限會顯示幾點', head(m)[2] == '持續喚醒：開到 ' + time.strftime('%H:%M', time.localtime(d.end)) and ticked(m) == [], m)
        conf('{"awake_until": "25:99"}'); m = menu(); ck('選單：設定寫錯會顯示，時間用預設', 'awake_until 用預設' in text(m) and '18:00' in text(m), m)
        conf(None); menu(6); ck('選單：編輯設定會先寫好預設內容', opened == [['notepad.exe', u.CONFIG]] and u.config() == (u.DEFAULT, [])); conf(None)
        d.down = True; menu(10); ck('選單：送不出去時變成重試中', wait(lambda: tray.state == 'retry'), tray.state); d.down = False
        tray.running = False; m = menu(); ck('停止後：新韌體仍可設定期限，但不能選一直開（沒有人續）', not head(m)[0] & y.GRAY and [i for f, i, t in m if f & y.GRAY and i == 10] == [10], m); tray.awake.new = False; ck('停止後：舊韌體不能選，因為沒有人續時間', head(menu())[0] & y.GRAY)
        # 選單的 WiFi 那一項
        conf(None); d = real(True); NET.how, NET.name = 'netsh', '咖啡 & 5G'; tray = y.Tray(); tips = []; y.S.Shell_NotifyIconW = lambda op, n: tips.append((n._obj.tip, n._obj.info)) or 1; every = []; a.log = every.append
        tray.begin(); go = lambda: wait(lambda: tray.state == 'ok' or tray.ask.set() or tray.wake.set()); go()
        def wifi(m): return next((f, t) for f, i, t in m if i == 7)
        ck('選單：沒設限制時顯示目前的名稱（& 照樣顯示）', wifi(menu()) == (0, '只在目前的 WiFi 啟動（咖啡 && 5G）'), wifi(menu()))
        json.dump(dict(host=HERE, usage={'fable': 'F-5'}), open(u.CONFIG, 'w')); menu(7); ck('選單：打勾就把目前的名稱寫進設定，其他設定不變', wait(lambda: u.config()[0]['wifi']) == ['咖啡 & 5G'] and u.config()[0]['usage'] == {'fable': 'F-5'} and u.config()[0]['host'] == HERE and wifi(menu()) == (y.CHECK, '只在指定的 WiFi 啟動（咖啡 && 5G）'), (u.config(), wifi(menu())))
        a.WIFI = .3; NET.name = '別的'; tray.wifi.at = None; tray.ask.set(); tray.wake.set(); ck('圖示：離開後寫等待 WiFi 與名稱，持續喚醒不能選', wait(lambda: tray.state == 'wifi') and tray.tip().startswith('NOSTATION 用量：等待 WiFi：咖啡 & 5G') and any((t or '').startswith('等待 WiFi：咖啡 && 5G') for _, _, t in menu()) and head(menu())[0] & y.GRAY, (tray.state, tray.tip(), menu()))
        NET.how = 'none'; ck('圖示：讀不到名稱時說明原因', wait(lambda: '讀不到 WiFi 名稱' in tray.tip()), tray.tip()); menu(7); ck('選單：取消打勾就拿掉限制，馬上恢復', wait(lambda: u.config()[0]['wifi'] == []) and wait(lambda: tray.state == 'ok'), (u.config(), tray.state))
        ck('選單：讀不到時不顯示名稱', wifi(menu()) == (0, '只在目前的 WiFi 啟動')); tips.clear(); menu(7); ck('選單：讀不到時按下去會說明，不會寫設定', wait(lambda: any('讀不到' in i for _, i in tips)) and u.config()[0]['wifi'] == []); NET.how, NET.name = 'profile', '家裡'; menu(7); ck('選單：快的讀不到時，按下去會改用另一種', wait(lambda: u.config()[0]['wifi'] == ['家裡']), u.config())
        conf(None); NET.how, NET.name = 'netsh', None; ck('選單：沒連 WiFi 時不能選', wifi(menu()) == (y.GRAY, '只在目前的 WiFi 啟動（現在沒有連 WiFi）')); NET.name = '家裡'; broken = '{"usage": '; conf(broken); tips.clear(); menu(7); ck('選單：設定檔格式不對時不會蓋掉它', wait(lambda: any('格式不對' in i for _, i in tips)) and open(u.CONFIG).read() == broken, tips)
        ck('圖示：記錄裡沒有 WiFi 名稱', len(every) > 3 and not any(x in str(m) for m in every for x in ('咖啡', '別的', '家裡')), every)
srv.shutdown(); os.environ['PATH'] = path; shutil.rmtree(TMP, True)
print('%d 項，失敗 %d 項' % (len(out), sum(not x for x in out))); sys.exit(not all(out))
