"""用量背景程式的右下角圖示（Windows，不需要額外套件）。用法: pythonw tools/usage_tray.py
綠=正常 黃=重試中或暫時讀不到 灰=沒人操作而暫停或在等 WiFi 紅=已停止。滑鼠移上去看用量；按右鍵有選單。
"""
import ctypes, json, os, struct, subprocess, sys, threading, time
from ctypes import wintypes as w
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import usage_agent as a
U, S, K = ctypes.WinDLL('user32', use_last_error=True), ctypes.WinDLL('shell32'), ctypes.WinDLL('kernel32')
LRESULT = ctypes.c_ssize_t; PROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
class WNDCLASS(ctypes.Structure): _fields_ = [('style', w.UINT), ('proc', PROC), ('a', ctypes.c_int), ('b', ctypes.c_int), ('inst', w.HINSTANCE), ('icon', w.HICON), ('cur', w.HANDLE), ('bg', w.HBRUSH), ('menu', w.LPCWSTR), ('name', w.LPCWSTR)]
class NID(ctypes.Structure): _fields_ = [('cb', w.DWORD), ('hwnd', w.HWND), ('id', w.UINT), ('flags', w.UINT), ('msg', w.UINT), ('icon', w.HICON), ('tip', w.WCHAR * 128), ('state', w.DWORD), ('mask', w.DWORD),
                                         ('info', w.WCHAR * 256), ('ver', w.UINT), ('title', w.WCHAR * 64), ('iflags', w.DWORD), ('guid', ctypes.c_byte * 16), ('balloon', w.HICON)]
for f, res, args in ((U.DefWindowProcW, LRESULT, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]), (U.CreateWindowExW, w.HWND, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]),
                     (U.LoadImageW, w.HANDLE, [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]), (S.Shell_NotifyIconW, w.BOOL, [w.DWORD, ctypes.POINTER(NID)]), (K.GetModuleHandleW, w.HMODULE, [w.LPCWSTR]),
                     (U.CreatePopupMenu, w.HMENU, []), (U.AppendMenuW, w.BOOL, [w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR]), (U.DestroyMenu, w.BOOL, [w.HMENU]), (U.SetForegroundWindow, w.BOOL, [w.HWND]),
                     (U.TrackPopupMenu, w.BOOL, [w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID]), (U.PostMessageW, w.BOOL, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]), (U.GetMessageW, w.BOOL, [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT])):
    f.restype, f.argtypes = res, args
COLORS = dict(ok=(46, 170, 90), retry=(235, 170, 30), wait=(235, 170, 30), idle=(140, 145, 150), wifi=(140, 145, 150), stopped=(215, 60, 55), start=(140, 145, 150))
WORDS = dict(ok='正常', retry='重試中', wait='暫時讀不到用量', idle='暫停（電腦沒人使用）', wifi='等待 WiFi', stopped='已停止', start='啟動中')
M_TRAY, M_UPDATE = 0x8001, 0x8002
GRAY, CHECK, POPUP, LINE = 1, 8, 0x10, 0x800            # 選單項目的旗標

def ico(rgb):
    """32x32 圓點圖示（含反鋸齒），回傳 .ico 內容"""
    px = bytearray()
    for y in range(31, -1, -1):
        for x in range(32):
            n = sum((x + (i + .5) / 4 - 16) ** 2 + (y + (j + .5) / 4 - 16) ** 2 <= 13.5 ** 2 for i in range(4) for j in range(4)); hole = sum((x + (i + .5) / 4 - 16) ** 2 + (y + (j + .5) / 4 - 16) ** 2 <= 6 ** 2 for i in range(4) for j in range(4))
            px += bytes(c + (255 - c) * hole // 16 for c in reversed(rgb)) + bytes([n * 255 // 16])
    img = struct.pack('<IiiHHIIiiII', 40, 32, 64, 1, 32, 0, len(px) + 128, 0, 0, 0, 0) + px + b'\0' * 128
    return struct.pack('<HHHBBBBHHII', 0, 1, 1, 32, 32, 0, 0, 1, 32, len(img), 22) + img

class Tray:
    def __init__(s):
        s.state, s.info, s.values, s.at = 'start', None, None, None; s.ask = threading.Event(); s.wake = threading.Event(); s.running = False; s.icons = {}; s.awake = a.Awake(); s.wifi = a.Wifi(); s.pick = None
        os.makedirs(a.DIR, exist_ok=True)
        for k, c in COLORS.items():
            p = os.path.join(a.DIR, 'icon_%s.ico' % k); open(p, 'wb').write(ico(c)); s.icons[k] = U.LoadImageW(None, p, 1, 0, 0, 0x10 | 0x40)
        s.again = U.RegisterWindowMessageW('TaskbarCreated'); s.proc = PROC(s.on); inst = K.GetModuleHandleW(None); c = WNDCLASS(proc=s.proc, inst=inst, name='NostationUsage'); U.RegisterClassW(ctypes.byref(c))
        s.hwnd = U.CreateWindowExW(0, 'NostationUsage', 'NOSTATION usage', 0, 0, 0, 0, 0, None, None, inst, None); s.notify(0)
    def word(s): return WORDS[s.state] + ('：' + (s.info or '') if s.state == 'wifi' else '')
    def tip(s):
        t = 'NOSTATION 用量：' + s.word()
        if s.values: t += '\n%s\n上次更新 %s' % (a.words(s.values), s.at)
        if s.info and s.state in ('retry', 'wait', 'stopped'): t += '\n' + s.info
        return t[:127]
    def notify(s, op, balloon=None):
        n = NID(cb=ctypes.sizeof(NID), hwnd=s.hwnd, id=1, flags=7, msg=M_TRAY, icon=s.icons[s.state], tip=s.tip())
        if balloon: n.flags |= 0x10; n.title = 'NOSTATION 用量'; n.info = balloon[:255]; n.iflags = 2
        return S.Shell_NotifyIconW(op, ctypes.byref(n))
    def tell(s, state, info=None):                      # 由背景執行緒呼叫，畫面更新交給主執行緒
        if state == 'ok': s.values, s.at = info, time.strftime('%H:%M')
        old = s.state; s.state, s.info = state, info if state != 'ok' else None
        if state == 'ok' or state != old or info: U.PostMessageW(s.hwnd, M_UPDATE, state == 'stopped' and old != 'stopped', 0)
    def sleep(s, n): s.wake.wait(n); s.wake.clear()
    def asked(s): r = s.ask.is_set(); s.ask.clear(); return r
    def work(s):
        a.log('啟動（有圖示），每 %d 秒讀一次' % a.EVERY)
        try: a.loop(ready=s.awake.check, sleep=s.sleep, tell=s.tell, asked=s.asked, away=s.wifi.away)
        except Exception as e: a.log('意外錯誤：%r' % e); s.tell('stopped', '意外錯誤，請看記錄')
        s.running = False
    def begin(s):
        if not s.running: s.running = True; s.ask.clear(); s.tell('start'); threading.Thread(target=s.work, daemon=True).start()
    def awake_items(s, until):
        """「持續喚醒」的子選單：[(旗標, 編號, 文字)] 與 {編號: 到期時間}"""
        k, now = s.awake, time.time(); end = a.next_time(until, now); tomorrow = time.localtime(end).tm_yday != time.localtime(now).tm_yday
        ends = {10: a.ALWAYS, 11: now + 3600, 12: now + 7200, 14: now + 14400, 15: end, 19: 0}
        names = {10: '程式執行時一直開', 11: '開 1 小時', 12: '開 2 小時', 14: '開 4 小時', 15: '開到 %s%s' % ('明天 ' if tomorrow else '', until), 19: '關閉'}
        chosen = 10 if k.end == a.ALWAYS else s.pick[0] if s.pick and s.pick[1] == k.end and k.end else 19 if not k.end and not k.on else None    # 按鍵或別處打開的：都不打勾
        return [((CHECK if i == chosen else 0) | (GRAY if i == 10 and not s.running else 0), i, t) for i, t in names.items()], ends
    def wifi_item(s, want):
        """選單的 WiFi 那一項與目前的名稱（讀不到是 None）"""
        if want: return (CHECK, 7, '只在指定的 WiFi 啟動（%s）' % '、'.join(want)), None
        names, _ = a.wifi_names(False)                  # 只用快的那一種，選單才不會卡住；讀不到就等按下去再用另一種
        if names == []: return (GRAY, 7, '只在目前的 WiFi 啟動（現在沒有連 WiFi）'), None
        return (0, 7, '只在目前的 WiFi 啟動' + ('（%s）' % names[0] if names else '')), names and names[0]
    def menu(s):
        c, bad = a.u.config(); k = s.awake; items, ends = s.awake_items(c['awake_until']); limit, name = s.wifi_item(c['wifi'])
        m, sub = U.CreatePopupMenu(), U.CreatePopupMenu()
        for f, i, t in items: U.AppendMenuW(sub, f, i, t)
        usable = k.on is not None and s.state != 'wifi' and (s.running or k.new)      # 舊韌體要靠這個程式續時間，停止時不能選
        for f, i, t in [(GRAY, 0, s.word() if s.state != 'ok' else a.words(s.values)), (0, 1, '立即更新') if s.running else (0, 2, '重新啟動'), (POPUP | (0 if usable else GRAY), sub, '持續喚醒' + ('：' + k.text() if usable else '')), limit,
                        *((GRAY, 0, t) for t in bad), (0, 6, '編輯設定'), (0, 3, '開啟記錄'), (LINE, 0, None), (0, 4, '結束')]: U.AppendMenuW(m, f, i, t and t.replace('&', '&&'))
        p = w.POINT(); U.GetCursorPos(ctypes.byref(p)); U.SetForegroundWindow(s.hwnd); c = U.TrackPopupMenu(m, 0x100, p.x, p.y, 0, s.hwnd, None); U.DestroyMenu(m)
        if c == 1: s.ask.set(); s.wake.set()
        elif c == 2: s.begin()
        elif c in ends: threading.Thread(target=s.choose, args=(c, ends[c]), daemon=True).start()
        elif c == 7: threading.Thread(target=s.limit, args=(not limit[0] & CHECK, name), daemon=True).start()
        elif c == 6: s.edit()
        elif c == 3: os.startfile(a.LOG)
        elif c == 4: s.notify(2); a.log('由使用者結束'); os._exit(0)
    def choose(s, i, end):                              # 選單的「持續喚醒」：在背景送出，避免選單卡住
        try: s.awake.set(end); s.pick = i, end
        except a.Offline as e: a.log('持續喚醒切換失敗：%s' % e); s.tell('retry', '持續喚醒切換失敗，請再試一次')
    def limit(s, on, name):                             # 選單的 WiFi 那一項
        name = name or on and (a.wifi_names()[0] or [None])[0]
        try:
            if on and not name: raise ValueError('讀不到 WiFi 名稱，或現在沒有連 WiFi')
            a.u.save_wifi([name] if on else []); a.log('改成只在指定的 WiFi 執行' if on else '取消 WiFi 限制'); s.wake.set()
        except (OSError, ValueError) as e: a.log('WiFi 限制沒有改成：%s' % type(e).__name__); s.notify(1, 'WiFi 限制沒有改成：%s' % ('設定檔格式不對，請先用「編輯設定」修好' if isinstance(e, a.json.JSONDecodeError) else e))
    def edit(s):
        if not os.path.exists(a.u.CONFIG): open(a.u.CONFIG, 'w', encoding='utf-8').write(json.dumps(a.u.DEFAULT, ensure_ascii=False, indent=2) + '\n')
        subprocess.Popen(['notepad.exe', a.u.CONFIG])
    def on(s, h, m, wp, lp):
        if m == M_TRAY and lp & 0xFFFF in (0x202, 0x205): s.menu(); return 0
        if m == M_UPDATE: s.notify(1, '%s。不再執行 Claude；要恢復請按圖示選「重新啟動」。' % (s.info or '已停止') if wp else None); return 0
        if m == s.again: s.notify(0); return 0          # 檔案總管重新啟動後補上圖示
        return U.DefWindowProcW(h, m, wp, lp)
    def run(s):
        s.begin(); g = w.MSG()
        while U.GetMessageW(ctypes.byref(g), None, 0, 0) > 0: U.TranslateMessage(ctypes.byref(g)); U.DispatchMessageW(ctypes.byref(g))

if __name__ == '__main__':
    U.SetProcessDPIAware(); lock = a.single(); Tray().run()
