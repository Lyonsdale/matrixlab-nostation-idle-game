"""每 5 分鐘用官方 Claude Code 讀取自己的每週用量，送到 ESP32 顯示（背景程式）。

只執行官方指令 `claude -p "/usage"` 並讀它印出的文字；不讀取登入權杖，也不自己連 Anthropic。
保護：
  - 若那次執行真的呼叫了模型（num_turns 或花費不為 0），立刻永久停止，避免用掉額度。
  - NOSTATION 沒回應：30 秒後重試（沿用同一筆數字，不再執行 Claude）；連續失敗 5 次就整個停止，直到下次登入或手動啟動。
  - 每次先確認 NOSTATION 有回應，才執行 Claude。
  - 讀不到用量：拉長間隔 5 -> 10 -> 20 -> 40 -> 60 分鐘，成功後恢復。
  - 啟動時順便打開 NOSTATION 的「持續喚醒」，之後每 1 分鐘續一次（沒人操作而暫停時也續，但不執行 Claude）；
    這個程式沒在執行時，NOSTATION 會在 5 分鐘後自己關閉。NOSTATION 斷電重開後（例如切換 USB）會恢復成斷電前的狀態。
    也可以在圖示選單選有期限的或關閉。鍵盤按鍵或網頁改過就照它的，不再續，直到使用者在選單重新選。
  - 設定了 WiFi 名稱時，沒連上就等待：不執行 Claude、不連 NOSTATION、不算失敗；每 30 秒看一次，連上馬上更新。
  - 電腦 30 分鐘沒人操作就暫停，回來後馬上更新。同時只會有一個在執行。
用法: pythonw tools/usage_tray.py                有右下角圖示的版本（平常用這個）
      python tools/usage_agent.py [--once]      沒有圖示；--once 只跑一次。記錄在 work/usage_agent/log.txt
設定（名稱、位址、開到幾點、WiFi）在 work/usage_agent/config.json，說明見 tools/esp_usage.py，改了不用重新啟動。
"""
import ctypes, json, math, os, re, shutil, socket, subprocess, sys, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'tools')); import esp_usage as u
DIR = os.path.join(ROOT, 'work', 'usage_agent'); LOG = os.path.join(DIR, 'log.txt')
EVERY, IDLE, MAX_WAIT = 300, 1800, 3600
BEAT, TTL = 60, 300               # 每隔幾秒續一次持續喚醒；NOSTATION 幾秒沒收到就自己關閉
WIFI = 30                         # 每隔幾秒看一次有沒有連上指定的 WiFi
RETRY, GIVE_UP = 30, 5            # 送到 NOSTATION 失敗時：隔幾秒重試、連續幾次就停止
ARGS = ['-p', '/usage', '--output-format', 'json', '--no-session-persistence', '--strict-mcp-config', '--setting-sources', '', '--tools', '']

class Failed(Exception): pass       # 這次沒讀到，稍後再試
class Offline(Exception): pass      # NOSTATION 沒回應或拒絕
class Unsafe(Exception): pass       # 用到了模型，必須停止

def log(msg):
    os.makedirs(DIR, exist_ok=True)
    if os.path.exists(LOG) and os.path.getsize(LOG) > 200000: os.replace(LOG, LOG + '.old')
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    open(LOG, 'a', encoding='utf-8').write(line + '\n')
    if sys.stdout: print(line, flush=True)

def run_claude():
    exe = shutil.which('claude') or os.path.expanduser('~/.local/bin/claude.exe')
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('CLAUDE', 'ANTHROPIC_'))}      # 不受其他工作階段影響，也不會用到 API 金鑰
    os.makedirs(DIR, exist_ok=True)
    try: p = subprocess.run([exe, *ARGS], cwd=DIR, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=90, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
    except subprocess.TimeoutExpired: raise Failed('官方程式逾時')
    except OSError as e: raise Failed('找不到官方程式: %s' % e)
    return p.stdout.decode('utf-8', 'replace')

said = {}
def once(kind, msg):
    """同一類的話，內容有變才記一次"""
    if msg != said.get(kind): said[kind] = msg; msg and log(msg)
def settings():
    c, bad = u.config(); once('config', '；'.join(bad)); return c

def parse(text, want=None):
    """want 是 {/usage 的項目: 螢幕名稱}。回傳 ((項目, 名稱, 百分比), …)，讀不到的百分比為 None"""
    want = want or u.DEFAULT['usage']
    try: j = json.loads(text)
    except ValueError: raise Failed('輸出不是預期格式')
    if not isinstance(j, dict): raise Failed('輸出不是預期格式')
    if j.get('num_turns') or j.get('total_cost_usd') or j.get('duration_api_ms'): raise Unsafe('官方指令變成呼叫模型（回合 %s、花費 %s）' % (j.get('num_turns'), j.get('total_cost_usd')))
    if j.get('is_error'): raise Failed('官方程式回報錯誤')
    w = {(week or 'session').lower(): min(int(v), 100) for week, v in re.findall(r'Current (?:week \(([^)]+)\)|session):\s*(\d{1,3})% used', str(j.get('result', '')))}
    miss = [k for k in want if k not in w]; note = '/usage 裡沒有「%s」，現在有的是：%s' % ('」「'.join(miss), '、'.join(w))
    if len(miss) == len(want): raise Failed(note if set(w) - {'session'} else '輸出裡沒有每週用量（可能登入過期或暫時查不到）')
    once('miss', note if miss else '')
    return tuple((k, n, w.get(k)) for k, n in want.items())
def words(v): return '　'.join('%s %s' % (n, '--' if x is None else '%d%%' % x) for _, n, x in v)
def read_usage(): return parse(run_claude(), settings()['usage'])

def esp(method, path, body=None):
    """呼叫一次 NOSTATION 並回傳內容，失敗就丟出 Offline（重試由 loop 負責）"""
    last = os.path.join(DIR, 'ip.txt')
    try:
        settings()                                                              # 設定有錯時記下來
        try: ip = u.address()
        except OSError: ip = open(last).read().strip()                          # 名稱查不到時用上次成功的位址
        st, r = u.send(ip, method, path, body)
        r = json.loads(r)
    except Exception as e: raise Offline(type(e).__name__)
    if st == 401: raise Offline('這版韌體要密碼，work/esp32_secret 裡沒有或不對')
    if st != 200: raise Offline('回應 %d' % st)
    os.makedirs(DIR, exist_ok=True); open(last, 'w').write(ip); return r

def push(v):
    if u.is_new(esp('GET', '/api/status')): body = {n: x for _, n, x in v}
    else:                                               # 舊韌體的名稱是固定的，照項目放，數字才不會放錯列
        d = {k: x for k, _, x in v}; body = dict(claude=d.get('all models'), fable=d.get('fable'))
        if {k: n for k, n, _ in v} != u.DEFAULT['usage']: once('old', '這版韌體只能顯示 CLAUDE（all models）與 FABLE（fable），更新韌體後才會用設定的名稱')
    esp('POST', '/api/usage', json.dumps(body))

ALWAYS = math.inf
def next_time(hhmm, now):
    """下一個 hhmm（電腦的當地時間）"""
    t = time.localtime(now); h, m = map(int, hhmm.split(':')); e = [time.mktime((t.tm_year, t.tm_mon, t.tm_mday + d, h, m, 0, 0, 0, -1)) for d in (0, 1)]
    return e[0] if e[0] > now else e[1]
def plan(end): return '程式執行時一直開' if end == ALWAYS else '開到 ' + time.strftime('%H:%M', time.localtime(end)) if end else '關'

class Awake:
    """持續喚醒。只有開與關，最後一次操作算數；這裡的自動續時間不算操作（規則見 docs/next-changes.md 第 5 節）。
    end 是目前由這個程式負責的部分：ALWAYS（程式執行時一直開）、到期時間、0（關著，或是別處打開的，不歸這裡管）。
    新韌體：每次先讀狀態，確定還是自己上次送的那一個才續；有期限的只送一次。
    舊韌體（沒有 mdns 欄位）不認得期限，也沒有按鍵：由這裡一直續，到期送「關」。"""
    def __init__(s, call=None, now=time.time): s.call, s.now, s.lock = call or esp, now, threading.Lock(); s.boot = s.on = None; s.end, s.new, s.due, s.up, s.at, s.mine = ALWAYS, False, 0, 0, 0, []
    def status(s):
        s.at = s.now(); r = s.call('GET', '/api/status'); s.new, s.up = u.is_new(r), r.get('uptime', 0); return r
    def send(s, end, quiet=False):
        """呼叫前要先 status()"""
        left = end - s.now(); body = dict(on=left > 0); secs = TTL if left > 0 else 0; ok = False
        if s.new and 0 < left < ALWAYS: body['minutes'] = min(1440, math.ceil(left / 60)); secs = body['minutes'] * 60
        try: s.call('POST', '/api/awake', json.dumps(body)); ok = True
        finally: s.mine = ([] if ok else s.mine) + [(s.up + secs, s.up + secs + s.now() - s.at)]        # 到期時刻，用 NOSTATION 的 uptime 計，電腦校時不影響；沒收到回覆時可能已經生效，新舊都算自己的
        s.end, s.on = end, body['on']
        if not quiet: log('持續喚醒：' + plan(end))
    def set(s, end):                                    # 選單
        with s.lock:
            if 'awake' in s.status(): s.send(end)
    def check(s):
        with s.lock:
            r = s.status()
            if 'awake' not in r: s.on = None; return            # 更舊的韌體沒有這項功能
            now = s.now(); boot = now - s.up
            (s.follow if s.new else s.hold)(r['awake'], r, now, s.boot is not None and boot > s.boot + 15); s.boot = boot
    def follow(s, on, r, now, reboot):                  # 新韌體
        left = r['awake_left']; until = s.up + left
        if s.boot is None and (not on or 0 < left <= TTL): s.send(ALWAYS)       # 剛啟動：關著就打開，上次執行留下的就接手
        elif on and left >= 0 and s.boot is not None and any(a - 15 <= until <= b + 15 for a, b in s.mine):     # 還是自己送的
            if s.end == ALWAYS: s.send(ALWAYS, True)
        elif on:                                                                # 按鍵或別的程式打開的：不動它
            due = ALWAYS if left < 0 else now + left; new = s.end or not s.on; s.end, s.on, s.due = 0, True, due
            if new: log('持續喚醒由按鍵或別處設定：' + s.text())
        elif reboot and s.on:                                                   # 重新開機：恢復成之前的狀態；沒有期限的改由這裡續
            end = s.end or s.due
            if end > now: s.send(end)
            else: s.end, s.on = 0, False
        elif s.end == ALWAYS and r['awake_expired']: s.send(ALWAYS)             # 這台電腦睡眠或斷線太久沒續
        else:
            if s.on and not r['awake_expired']: log('持續喚醒由按鍵或別處關閉')
            s.end, s.on = 0, False
    def hold(s, on, r, now, reboot):                    # 舊韌體
        if 0 < s.end <= now:
            if on: s.send(0); on = False
            s.end = 0
        if s.boot is None or (reboot or r.get('awake_expired')) and s.end and not on: s.send(s.end); return
        if s.end and not on: s.end = 0; log('持續喚醒已從別處關閉')
        s.on = on
        if on: s.send(s.end or ALWAYS, True)                    # 續時間；從別處打開的也一起續
    def text(s):
        if not s.on: return '關'
        return plan(s.end) if s.end else '開，沒有期限' if s.due == ALWAYS else '開到 ' + time.strftime('%H:%M', time.localtime(s.due))

def idle_seconds():
    class L(ctypes.Structure): _fields_ = [('n', ctypes.c_uint), ('t', ctypes.c_uint)]
    i = L(ctypes.sizeof(L), 0); ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i))
    return ((ctypes.windll.kernel32.GetTickCount() - i.t) & 0xFFFFFFFF) / 1000

NETSH = r'"%s\System32\cmd.exe" /d /c "chcp 65001>nul & netsh wlan show interfaces"' % os.environ.get('SystemRoot', r'C:\Windows')       # 指定 UTF-8，中文名稱才不會亂掉
PROFILE = [r'%s\System32\WindowsPowerShell\v1.0\powershell.exe' % os.environ.get('SystemRoot', r'C:\Windows'), '-NoProfile', '-NonInteractive', '-Command',
           "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $w=[Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()|?{$_.NetworkInterfaceType -eq 'Wireless80211'}|%{$_.Name}; Get-NetConnectionProfile|?{$w -contains $_.InterfaceAlias}|%{$_.Name}"]
def hidden(cmd, t=20):
    """執行系統指令，不跳出黑色視窗。回傳 (結束代碼, 文字)"""
    try: p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=t, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError): return 1, ''
    try: return p.returncode, p.stdout.decode('utf-8-sig')
    except UnicodeDecodeError: return p.returncode, p.stdout.decode('oem', 'replace')
def mend(n):
    """名稱若是「UTF-8 被當成單位元組」的亂碼就還原，否則原樣"""
    try: return n.encode('latin-1').decode('utf-8')
    except UnicodeError: return n
def wifi_names(full=True):
    """目前連上的 WiFi：(名稱清單, 是否為網路設定檔的名稱)。沒連上是空清單，讀不到是 None。full=False 只用快的那一種"""
    code, t = hidden(NETSH, 20 if full else 3)
    n = [mend(x) for x in re.findall(r'(?m)^[ \t]*SSID[ \t]*[:：] ?([^\r\n]+)', t)]       # 行首就是 SSID，不會抓到 BSSID
    if n: return n, False
    if code == 0 and re.search(r'[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', t) and 'WlanQueryInterface' not in t: return [], False    # 有列出網卡、沒被擋，只是沒連上
    if not full: return None, False
    code, t = hidden(PROFILE); return [x for x in t.splitlines() if x] or None, True
class Wifi:
    """限制只在指定的 WiFi 執行。名稱是私人資料，不寫進記錄"""
    def __init__(s, now=time.time): s.now, s.names, s.loose, s.at = now, None, False, None
    def away(s, fresh=False):
        """可以執行就回傳 None，否則回傳在等什麼。沒設限制時完全不查；fresh=False 可用 30 秒內的結果"""
        want = settings()['wifi']
        if not want: return None
        if fresh or s.at is None or not 0 <= s.now() - s.at < WIFI: s.names, s.loose = wifi_names(); s.at = s.now()
        if any(n == x or s.loose and re.fullmatch(re.escape(x) + r' \d+', n) for n in s.names or () for x in want): return None      # 設定檔名稱可能多出「 2」
        return '、'.join(want) + ('（讀不到 WiFi 名稱）' if s.names is None else '')

def loop(read=read_usage, send=push, ready=None, idle=idle_seconds, now=time.time, sleep=time.sleep, rounds=None, tell=lambda state, info=None: None, asked=lambda: False, away=None):
    """tell(狀態, 內容)：ok 帶 parse 的結果、retry/wait 帶說明、idle、stopped 帶說明、wifi 帶在等什麼、start。away()：見 Wifi"""
    fails, due, last, beat, waiting = 0, 0, None, 0, False
    away = away or Wifi(now).away
    ready = ready or Awake().check
    def reach(f):                                       # 連續失敗 GIVE_UP 次回傳 False；離開了指定的 WiFi 回傳 None，不算失敗
        for n in range(1, GIVE_UP + 1):
            if away(True): return None
            try: f(); return True
            except Offline as e:
                if away(True): return None
                log('NOSTATION 失敗 %d / %d：%s' % (n, GIVE_UP, e)); tell('retry', '連不上 NOSTATION（%d / %d）' % (n, GIVE_UP))
                if n < GIVE_UP: sleep(RETRY)
        return False
    def rest():                                         # 暫停或等待期間：只續持續喚醒，連不上就算了，不計入失敗次數
        nonlocal beat
        if now() >= beat:
            beat = now() + BEAT
            try: away(True) or ready()
            except Offline: pass
        sleep(10)
    while rounds is None or rounds > 0:
        go = asked(); why = away(go or waiting)
        if why:
            if not waiting: log('沒有連上指定的 WiFi，等待中')
            waiting = True; tell('wifi', why); sleep(WIFI); continue
        if waiting: waiting = False; due = 0; log('已連上指定的 WiFi，或已取消限制'); tell('start')
        if not go and idle() > IDLE: tell('idle'); rest(); continue
        if not go and now() < due: rest(); continue
        if rounds is not None: rounds -= 1
        start = now(); beat = start + BEAT
        ok = reach(ready)
        if ok is None: continue
        if not ok: break
        try: v = read(); fails = 0
        except Unsafe as e: tell('stopped', '官方指令變成呼叫模型，已停止'); log('已停止：%s。請檢查後再手動啟動。' % e); return 2
        except Failed as e: fails += 1; log('讀取失敗 %d 次：%s' % (fails, e)); tell('wait', str(e))
        else:
            ok = reach(lambda: send(v))
            if ok is None: continue
            if not ok: break
            tell('ok', v)
            if v != last: log(words(v)); last = v
        due = start + min(EVERY * 2 ** max(0, fails - 1), MAX_WAIT)
    else: return 0
    tell('stopped', 'NOSTATION 連續 %d 次沒回應，已停止' % GIVE_UP)
    log('已停止：NOSTATION 連續 %d 次沒回應，不再執行 Claude。下次登入 Windows 或手動啟動時恢復。' % GIVE_UP); return 3

def single():
    s = socket.socket()                                 # 佔住本機埠，避免重複執行
    try: s.bind(('127.0.0.1', 47653))
    except OSError: sys.exit('已經在執行')
    return s

if __name__ == '__main__':
    if sys.argv[1:] == ['--once']:
        if Wifi().away(): sys.exit('沒有連上設定的 WiFi，或讀不到 WiFi 名稱')
        v = read_usage(); push(v); print(words(v) + '，已送出'); sys.exit()
    if sys.argv[1:]: sys.exit(__doc__)
    lock = single()
    log('啟動，每 %d 秒讀一次' % EVERY); sys.exit(loop())
