"""在電腦上預覽 ESP32 的網頁（esp32/main/index.html），狀態是範例資料，不會連到鍵盤。用法: python tools/preview_web.py [埠]
接口照 docs/next-changes.md。GET /last 看最後一次送出的內容；用瀏覽器開下面的網址可換情況：
  /sim/press  按一下持續喚醒鍵（開＝沒有期限）　　/sim/short  把剩餘時間改成 8 秒
  /sim/nosync 還沒對時（再開一次＝已對時）　/sim/setup 設定熱點　/sim/old 舊韌體（沒有新欄位）
  /sim/400、/sim/403、/sim/500 下一次送出固定回這個錯誤　/sim/drop 下一次送出直接斷線"""
import http.server, json, re, sys, time
S = {'version': '0.15.0', 'built': '範例資料', 'ip': '192.168.1.50', 'rssi': -48, 'setup': False, 'uptime': 93840, 'reset': 'power on', 'tries': 0, 'txpower': 34, 'heap': 182000, 'mdns': True, 'awake': False, 'wakes': 0, 'awake_left': 0, 'awake_expired': False}
X = {'end': 0, 'nosync': False, 'old': False, 'fail': '', 'usage': [], 'at': 0}

def awake(on, sec=0):
    S.update(awake=on, awake_expired=False); X['end'] = time.time() + sec if sec else 0

def status():
    left = X['end'] - time.time()
    if S['awake'] and X['end'] and left <= 0: awake(False); S['awake_expired'] = True
    S['awake_left'] = 0 if not S['awake'] else int(left) if X['end'] else -1
    return {k: v for k, v in S.items() if not X['old'] or k != 'mdns'}

def sim(what):
    if what == 'press': awake(not S['awake'])
    elif what == 'short': X['end'] = time.time() + 8
    elif what in ('nosync', 'old'): X[what] = not X[what]
    elif what == 'setup': S['setup'] = not S['setup']; S.update(ip='0.0.0.0', rssi=0) if S['setup'] else S.update(ip='192.168.1.50', rssi=-48)
    elif what in ('400', '403', '500', 'drop'): X['fail'] = what
    else: return False
    return True

def h_awake(j):
    on, m, u = j.get('on'), j.get('minutes'), j.get('until')
    if type(on) is not bool or ('minutes' in j and 'until' in j) or ('minutes' in j and not (type(m) is int and 1 <= m <= 1440)) or ('until' in j and not (type(u) is str and re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', u))): return 400, 'invalid value'
    if on and 'until' in j:
        if X['nosync']: return 409, 'time not synced'
        t = time.localtime(); m = (int(u[:2]) * 3600 + int(u[3:]) * 60 - t.tm_hour * 3600 - t.tm_min * 60 - t.tm_sec) / 60
        if m <= 0: m += 1440
    awake(on, (m or 5) * 60 if on else 0)
    return 200, 'on' if on else 'off'

def h_mdns(j):
    if type(j.get('on')) is not bool: return 400, 'invalid value'
    S['mdns'] = j['on']; return 200, 'on' if j['on'] else 'off'

def h_usage(j):
    u = [(k.upper(), v) for k, v in j]
    if not 1 <= len(u) <= 2 or len({k for k, v in u}) != len(u) or not all(re.fullmatch(r'[A-Z0-9.:%-]{1,6}', k) and (v is None or type(v) in (int, float) and 0 <= v <= 100) for k, v in u): return 400, 'invalid value'
    X['usage'] = [{'key': k, 'value': None if v is None else int(v + .5)} for k, v in u]; X['at'] = time.time(); return 200, 'saved'

POST = {'/api/usage': h_usage, '/api/wifi': lambda j: (200, 'saved, restarting'), '/api/awake': h_awake, '/api/mdns': h_mdns}

class H(http.server.BaseHTTPRequestHandler):
    last = b'{}'
    def out(s, b, t='application/json', c=200): s.send_response(c); s.send_header('Content-Type', t); s.send_header('Content-Length', str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        if s.path == '/': s.out(open('esp32/main/index.html', 'rb').read(), 'text/html; charset=utf-8')
        elif s.path == '/api/status': s.out(json.dumps(status()).encode())
        elif s.path == '/api/usage': s.out(json.dumps({'items': X['usage'], 'age': int(time.time() - X['at']) if X['at'] else -1}).encode())
        elif s.path == '/last': s.out(H.last)
        elif s.path.startswith('/sim/') and sim(s.path[5:]): s.out(json.dumps(status()).encode())
        elif s.path == '/api/scan': s.out(json.dumps([{'rssi': r, 'open': o, 'ssid': n} for n, r, o in (('範例 WiFi', -48, False), ('範例 WiFi', -70, False), ('Office-2.4G', -66, False), ('Free WiFi', -72, True), ('', -80, False), ('A-very-long-network-name-32chars', -83, False))]).encode())
        else: s.send_error(404)
    def do_POST(s):
        b = s.rfile.read(int(s.headers.get('Content-Length', 0))); H.last = json.dumps({'path': s.path, 'header': s.headers.get('X-Nostation'), 'body': b.decode('utf-8', 'replace')}, ensure_ascii=False).encode()
        fail, X['fail'] = X['fail'], ''
        if fail == 'drop': s.close_connection = True; return
        pairs = s.path == '/api/usage'                      # 用量要看送來的順序與重複的名稱
        try: j = json.loads(b, object_pairs_hook=list if pairs else dict); j = j if type(j) is (list if pairs else dict) else ([] if pairs else {})
        except ValueError: j = [] if pairs else {}
        if s.path not in POST or (X['old'] and s.path == '/api/mdns'): return s.send_error(404)
        if s.headers.get('X-Nostation') != '1' or fail == '403': c, m = 403, 'X-Nostation header missing'
        elif fail: c, m = int(fail), 'invalid value' if fail == '400' else 'out of memory'
        else: c, m = POST[s.path](j)
        s.out(json.dumps({'ok': c == 200, 'msg': m}).encode(), c=c)
    def log_message(s, *a): pass

if __name__ == '__main__': http.server.ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1]) if len(sys.argv) > 1 else 8099), H).serve_forever()
