"""查 ESP32 的狀態；舊版還可以用 WiFi 更新（電腦與 ESP32 要在同一個網路）。
用法: python tools/esp_ota.py status                兩種版本都能用，不需要密碼
      python tools/esp_ota.py update <app.bin>      **只給舊版**（有 WiFi 更新、有簽章的）：上傳並等新版確認；密碼自動從 work/esp32_secret 讀取
找不到 nostation.local 時（例如在網頁關掉了 mDNS），用環境變數指定 IP：$env:ESP_HOST="192.168.x.x"
正式版沒有 WiFi 更新：用 ESP BOOT 拖 .uf2，或用 tools/esp_flash.py
"""
import http.client, json, os, socket, sys, time
HOST = os.environ.get('ESP_HOST', 'nostation.local')

def addr():
    for _ in range(10):
        try: return socket.getaddrinfo(HOST, 80, socket.AF_INET)[0][4][0]
        except OSError: time.sleep(1)
    raise OSError('找不到 %s。請確認在同一個網路；如果網頁關掉了 mDNS，要用環境變數 ESP_HOST 指定 IP' % HOST)
def password(): return dict(l.strip().split(',')[::3] for l in open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'esp32_secret', 'passwords.csv')) if l.count(',') == 3)['ota_pass']
def request(ip, m, path, body=None, pw=None, t=90, own=False):
    c = http.client.HTTPConnection(ip, 80, timeout=t); c.request(m, path, body, {**({'X-Auth': pw} if pw is not None else {}), **({'X-Nostation': '1'} if own else {})}); r = c.getresponse(); b = r.read(); c.close(); return r.status, b
def status(ip, t=5): return json.loads(request(ip, 'GET', '/api/status', t=t)[1])
def wait(ip, cond, t):
    end = time.time() + t; s = None
    while time.time() < end:
        try:
            s = status(ip, 3)
            if cond(s): return s
        except (OSError, ValueError, http.client.HTTPException): pass
        time.sleep(1)
    return s
def upload(ip, data, pw):
    t = time.time(); st, b = request(ip, 'POST', '/api/ota', data, pw); return st, json.loads(b)['msg'], time.time() - t

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in ('status', 'update'): sys.exit(__doc__)
    if sys.argv[1] == 'update':
        if len(sys.argv) != 3: sys.exit(__doc__)
        data = open(sys.argv[2], 'rb').read()
        if len(data) % 4096 or data[-4096:-4094] != b'\xe7\x02': sys.exit('這個檔案沒有簽章，不能用 WiFi 更新。要換成正式版請用 ESP BOOT 拖 .uf2，或用 tools/esp_flash.py')
    try: ip = addr()
    except OSError as x: sys.exit(str(x))
    s = wait(ip, lambda s: True, 90)          # 閒置後前幾十秒可能沒回應
    if not s: sys.exit('ESP32 沒有回應')
    print('版本 %s%s  訊號 %d dBm  開機 %d 秒  上次重置 %s  功率 %.1f dBm' % (s['version'], '（%s）' % s['slot'] if 'slot' in s else '', s['rssi'], s['uptime'], s['reset'], s['txpower'] / 4))
    if sys.argv[1] == 'update' and 'slot' not in s: sys.exit('ESP32 上的是正式版，沒有 WiFi 更新。請用 ESP BOOT 拖 .uf2，或用 tools/esp_flash.py')
    if sys.argv[1] == 'update':
        old = s['slot']; st, msg, t = upload(ip, data, password()); print('上傳 %.0f 秒：%s' % (t, msg))
        if st != 200: sys.exit(1)
        time.sleep(5); s = wait(ip, lambda s: s['slot'] != old and not s['pending'], 120)
        ok = s and s['slot'] != old and not s['pending']; print('更新成功，現在是 %s（%s）' % (s['version'], s['slot']) if ok else '沒有切換到新版，可能已自動退回：%s' % s); sys.exit(not ok)
