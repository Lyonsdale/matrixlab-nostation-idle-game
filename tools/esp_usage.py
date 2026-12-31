"""把用量送到 ESP32 顯示（同一個網路）。只送名稱與百分比，不接觸任何登入資料。
用法: python tools/esp_usage.py push 名稱=數值 [名稱=數值]     數值 0–100，- 代表未知；例如 push CLAUDE=72 FABLE=-
      python tools/esp_usage.py get
名稱就是螢幕上的字：1–6 個，可用英文、數字和 - . : %。舊韌體（0.14.0 等）只有 CLAUDE、FABLE 兩個固定名稱。

設定檔 work/usage_agent/config.json（沒有就用預設；右下角圖示的選單有「編輯設定」）：
  host         ESP32 的位址。平常用名稱；網頁上關掉 mDNS 之後改填 IP。環境變數 ESP_HOST 優先
  usage        /usage 的哪一項顯示成什麼名稱，照順序由上到下，最多兩項。
               項目是「Current week (…)」括號裡的字，例如 all models、fable；session 代表 Current session
  awake_until  選單「開到幾點」的時間
  wifi         只在連上這些 WiFi 時執行，例如 ["名稱"]，可以多個，要完全相同；空的＝不限制。名稱只留在這個檔案，不寫進記錄
密碼只有舊韌體需要，被拒絕時才會讀 work/esp32_secret；沒有那個資料夾也能用。
"""
import http.client, json, os, re, socket, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, 'work', 'usage_agent', 'config.json'); SECRET = os.path.join(ROOT, 'work', 'esp32_secret')
DEFAULT = dict(host='nostation.local', usage={'all models': 'CLAUDE', 'fable': 'FABLE'}, awake_until='18:00', wifi=[])

def bad_names(names):
    """螢幕名稱不能用時回傳原因，可以用就回傳 None"""
    if not 1 <= len(names) <= 2: return '要有 1 或 2 項，現在是 %d 項' % len(names)
    for n in names:
        if not isinstance(n, str) or not re.fullmatch(r'[A-Za-z0-9.:%-]{1,6}', n): return '名稱「%s」不能用：要 1–6 個字，只能用英文、數字和 - . : %%' % (n,)
    if len({n.upper() for n in names}) != len(names): return '名稱重複'

def check_host(v):
    if not isinstance(v, str) or not re.fullmatch(r'[A-Za-z0-9.-]+(:\d{1,5})?', v): raise ValueError('只填 IP 或名稱，不要加 http://，例如 "192.168.1.50"')
    return v
def check_usage(v):
    if not isinstance(v, dict): raise ValueError('要寫成 {"all models": "CLAUDE", "fable": "FABLE"}')
    why = bad_names(list(v.values()))
    if why: raise ValueError(why)
    r = {k.strip().lower(): n.upper() for k, n in v.items()}
    if len(r) != len(v) or '' in r: raise ValueError('項目重複或是空的')
    return r
def check_until(v):
    if not isinstance(v, str) or not re.fullmatch(r'([01]?\d|2[0-3]):[0-5]\d', v): raise ValueError('要寫成 24 小時制的 "18:30"')
    return v.rjust(5, '0')
def check_wifi(v):
    v = [v] if isinstance(v, str) else v
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v): raise ValueError('要寫成 ["名稱"] 或 ["名稱", "名稱"]')
    return v
def no_repeat(pairs):
    d = dict(pairs)
    if len(d) != len(pairs): raise ValueError('同一個項目寫了兩次')
    return d

def retry(f):
    """讀和寫剛好碰在一起時 Windows 會拒絕，稍等再試"""
    for n in range(40):
        try: return f()
        except PermissionError:
            if n == 39: raise
            time.sleep(.01 + .005 * n)
def load():
    """設定檔的原始內容，還沒檢查各項；格式不對就丟出 ValueError"""
    def read():
        with open(CONFIG, encoding='utf-8-sig') as f: return f.read()
    j = json.loads(retry(read), object_pairs_hook=no_repeat)
    if not isinstance(j, dict): raise ValueError('最外層要是 { }')
    return j
def save_wifi(names):
    """只改 wifi 這一項，其他照舊；原檔格式不對時不動它，丟出 ValueError"""
    try: j = load()
    except FileNotFoundError: j = dict(DEFAULT)
    j['wifi'] = names; os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG + '.new', 'w', encoding='utf-8') as f: f.write(json.dumps(j, ensure_ascii=False, indent=2) + '\n')
    retry(lambda: os.replace(CONFIG + '.new', CONFIG))
def config():
    """回傳 (設定, 問題清單)。錯的那一項用預設，其他照用"""
    c = dict(DEFAULT)
    try: j = load()
    except FileNotFoundError: return c, []
    except json.JSONDecodeError as e: return c, ['config.json 第 %d 行附近格式不對，全部改用預設（檢查逗號與雙引號）' % e.lineno]
    except (OSError, ValueError) as e: return c, ['config.json 讀不懂，全部改用預設：%s' % e]
    bad = []
    for k, v in j.items():
        f = dict(host=check_host, usage=check_usage, awake_until=check_until, wifi=check_wifi).get(k)
        if not f: bad.append('config.json 有不認得的項目「%s」，已略過' % k); continue
        try: c[k] = f(v)
        except ValueError as e: bad.append('config.json 的 %s 用預設：%s' % (k, e))
    return c, bad

def address():
    """ESP32 的 IP（位址有寫埠號時一起帶著）；查不到丟出 OSError"""
    name, colon, port = (os.environ.get('ESP_HOST') or config()[0]['host']).partition(':')
    return socket.getaddrinfo(name, 80, socket.AF_INET)[0][4][0] + colon + port
def passwords():
    r = []
    try: r += [l.strip().split(',')[3] for l in open(os.path.join(SECRET, 'passwords.csv')) if l.startswith('ota_pass,') and l.count(',') == 3]
    except OSError: pass
    try: r.append(open(os.path.join(SECRET, 'usage_key.txt')).read().strip())       # ESP32 0.4.2 之前另有用量密碼
    except OSError: pass
    return r
def request(ip, m, path, body=None, pw=None, t=10):
    c = http.client.HTTPConnection(ip, timeout=t)
    try:
        c.request(m, path, body, {'X-Nostation': '1', **({'X-Auth': pw} if pw else {})}); r = c.getresponse(); return r.status, r.read()
    finally: c.close()
def send(ip, m, path, body=None, t=10):
    """先不帶密碼（新韌體不需要）；舊韌體回 401 才帶密碼再送"""
    st, b = request(ip, m, path, body, None, t)
    for pw in passwords() if st == 401 else ():
        st, b = request(ip, m, path, body, pw, t)
        if st != 401: break
    return st, b
def is_new(status): return 'mdns' in status        # 新韌體：名稱自己決定、持續喚醒有期限、不需要密碼

def parse_push(args):
    """['CLAUDE=72', 'FABLE=-'] -> {'CLAUDE': 72.0, 'FABLE': None}；不對就丟出 ValueError"""
    p = [x.partition('=') for x in args]
    if any(not eq for _, eq, _ in p): raise ValueError('要寫成 名稱=數值')
    why = bad_names([n for n, _, _ in p])
    if why: raise ValueError(why)
    r = {}
    for n, _, x in p:
        try: v = None if x == '-' else float(x)
        except ValueError: v = -1
        if v is not None and not 0 <= v <= 100: raise ValueError('%s 的數值要是 0–100 或 -' % n)
        r[n.upper()] = v
    return r
def show(r):
    """把 GET /api/usage 的內容寫成一行，新舊格式都可以"""
    items = [(i['key'], i['value']) for i in r['items']] if 'items' in r else [(k.upper(), r[k]) for k in ('claude', 'fable')]
    if r['age'] < 0: return '還沒收過用量'
    return '%s（%d 秒前）' % ('  '.join('%s %s' % (k, '--' if v is None or v < 0 else '%d%%' % v) for k, v in items), r['age'])

def main(a):
    if a == ['get']: body = None
    elif a[:1] == ['push'] and len(a) > 1:
        try: body = parse_push(a[1:])
        except ValueError as e: sys.exit('%s\n\n%s' % (e, __doc__))
    else: sys.exit(__doc__)
    end = time.time() + 90
    while True:                                         # 閒置後前幾十秒可能沒回應
        try: ip = address(); s = json.loads(request(ip, 'GET', '/api/status', t=3)[1]); break
        except (OSError, ValueError, http.client.HTTPException):
            if time.time() > end: sys.exit('ESP32 沒有回應')
            time.sleep(1)
    if body and not is_new(s):
        if set(body) - {'CLAUDE', 'FABLE'}: sys.exit('這版韌體（%s）只有 CLAUDE、FABLE 兩個固定名稱' % s.get('version'))
        body = dict(claude=body.get('CLAUDE'), fable=body.get('FABLE'))
    st, b = send(ip, 'POST' if body else 'GET', '/api/usage', body and json.dumps(body), 15); r = json.loads(b)
    if st == 401: sys.exit('失敗：這版韌體要密碼，work/esp32_secret 裡沒有或不對')
    if st != 200: sys.exit('失敗 %d：%s' % (st, r.get('msg')))
    print('已送出' if body else show(r))

if __name__ == '__main__': main(sys.argv[1:])
