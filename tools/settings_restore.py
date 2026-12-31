"""把備份的鍵位與燈光設定寫回 NOSTATION（Windows，raw HID）。用的是官方網頁同樣的設定指令。
用法: python tools/settings_restore.py <備份.json>          只列出要寫回的項目，不寫入
      python tools/settings_restore.py <備份.json> --go     寫入，寫完讀回比對
只處理與備份不同的項目；寫入指令有白名單，其他一律拒送（不含清除設定、進刷機模式、韌體更新）。"""
import ctypes as C, json, sys, time, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from settings_backup import Reader, k

# 可寫的指令：VIA 設定單一鍵碼；AMK 燈條效果、燈陣效果、燈光參數、燈條／燈陣／軸燈／指示燈的單顆設定
SET_VIA = {0x05}
SET_FD = {32, 68, 62, 30, 70, 48, 34}
NAME = {0x1f: '燈條效果', 0x43: '燈陣效果', 0x3d: '燈光參數', 0x1d: '燈條單顆', 0x45: '燈陣單顆', 0x2f: '軸燈單顆', 0x21: '指示燈單顆'}
VIEW = {0x1c, 0x42}                      # 燈條資訊、燈陣資訊：內容由上面幾項決定，不直接寫
ZONE = {0: '軸燈', 1: '燈條', 2: '指示燈', 3: '燈陣'}; PARAM = {0: '顏色', 1: 'HSV', 2: '速度', 3: '同步', 4: '亮度', 5: '自訂色'}

class Writer(Reader):
    def put(s, body):
        body = bytes(body)
        ok = body[0] in SET_VIA or (body[0] == 0xFD and len(body) > 1 and body[1] in SET_FD)
        if not ok: raise PermissionError('不在可寫白名單: ' + body.hex(' '))
        s.drain()
        if not s.io(k.WriteFile, C.create_string_buffer(b'\0' + body.ljust(32, b'\0'), 33), 500): raise TimeoutError('送出逾時')
        t = time.time() + 1
        while time.time() < t:
            b = C.create_string_buffer(33)
            if not s.io(k.ReadFile, b, 500): continue
            r = b.raw[1:]
            if body[0] == 0xFD and r[:2] != body[:2]: continue
            if body[0] != 0xFD and r[0] not in (body[0], 0xFF): continue
            return r
        return None

def setter(key, want):
    """由備份的查詢（key）與回覆（want）組出寫入封包；不會處理的回傳 None"""
    q = bytes.fromhex(key); w = bytes.fromhex(want)
    if q[0] != 0xFD or w[2] != 0xAA: return None
    c = q[1]
    if c == 0x1f: return bytes([0xFD, 32, w[3], w[4]])                     # 燈條 i 的效果
    if c == 0x43: return bytes([0xFD, 68, w[3], w[4]])                     # 燈陣 i 的效果
    if c == 0x3d:                                                          # 參數：類別、項目、編號、值
        t, p, i = q[2], q[3], q[4]
        if p == 0: return None                                             # 顏色由 HSV 決定，寫 HSV 就好
        return bytes([0xFD, 62, t, p, i]) + (w[4:7] if p == 1 else w[4:5])
    if c in (0x1d, 0x45, 0x2f, 0x21):                                      # 單顆：把回覆裡「編號＋色相、飽和、亮度、參數」原樣送回
        return bytes([0xFD, {0x1d: 30, 0x45: 70, 0x2f: 48, 0x21: 34}[c]]) + w[3:9]
    return None

def describe(key, have, want):
    q = bytes.fromhex(key); c = q[1]
    if c == 0x3d: return '%s %d 的%s' % (ZONE.get(q[2], '?'), q[4], PARAM.get(q[3], '?'))
    if c in (0x1f, 0x43): return '%s %d' % (NAME[c], q[2])
    return '%s 第 %d 顆' % (NAME.get(c, '指令 %d' % c), q[2])

def read_keymap(d, layers):
    size = layers * 60; km = b''
    for off in range(0, size, 28):
        m = min(28, size - off); km += d.get(bytes([0x12, off >> 8, off & 255, m]))[4:4 + m]
    return km

def plan(d, ref):
    """回傳 (鍵位要寫的清單, 燈光要寫的清單, 不會處理的清單)"""
    layers = d.get(bytes([0x11]))[1]
    if layers != ref['layers']: sys.exit('層數不同（鍵盤 %d，備份 %d），不處理' % (layers, ref['layers']))
    want = bytes.fromhex(ref['keymap']); have = read_keymap(d, layers); keys = []
    for i in range(0, len(want), 2):
        if want[i:i + 2] != have[i:i + 2]:
            n = i // 2; keys.append((n // 30, n % 30 // 10, n % 10, have[i:i + 2], want[i:i + 2]))
    lights = []; skip = []
    for key, w in ref['replies'].items():
        q = bytes.fromhex(key)
        if q[0] != 0xFD or w is None: continue
        r = d.get(q)
        if r is None or r.hex() == w: continue
        s = setter(key, w)
        if s: lights.append((key, r.hex(), w, s))
        elif q[1] in VIEW or (q[1] == 0x3d and q[3] == 0): pass              # 由其他項目決定，寫完再比
        else: skip.append((key, r.hex(), w))
    return keys, lights, skip

ORDER = {0x1f: 0, 0x43: 0, 0x3d: 1}                                         # 先效果、再參數、最後單顆

def main():
    ref = json.load(open(sys.argv[1], encoding='utf-8')); go = '--go' in sys.argv
    d = Writer(); keys, lights, skip = plan(d, ref)
    lights.sort(key=lambda x: ORDER.get(bytes.fromhex(x[0])[1], 2))
    print('鍵位：%d 顆要寫回' % len(keys))
    for L, r, c, h, w in keys: print('  第 %d 層 列 %d 欄 %d：%s -> %s' % (L, r, c, h.hex(), w.hex()))
    print('燈光：%d 項要寫回' % len(lights))
    for key, h, w, s in lights: print('  %-16s 現在 %s  備份 %s  送出 %s' % (describe(key, h, w), h[6:18], w[6:18], s.hex(' ')))
    if skip:
        print('這個工具不處理、需手動設定的項目：%d' % len(skip))
        for key, h, w in skip: print('  %s  現在 %s  備份 %s' % (key, h[:24], w[:24]))
    if not go: print('只是預演，沒有寫入。加 --go 才寫入。'); return
    bad = 0
    for L, r, c, h, w in keys:
        a = d.put(bytes([0x05, L, r, c]) + w)
        if a is None or a[0] != 0x05: bad += 1; print('  鍵位寫入沒有確認：層 %d 列 %d 欄 %d' % (L, r, c))
    done = set()
    for stage in (0, 1, 2):                                                 # 每一階段寫完重新比對，前面寫的可能已經帶動後面的
        _, now, _ = plan(d, ref)
        for key, h, w, s in now:
            if ORDER.get(bytes.fromhex(key)[1], 2) != stage or key in done: continue
            done.add(key); a = d.put(s)
            if a is None or a[2] != 0xAA: bad += 1; print('  寫入沒有確認：%s' % describe(key, h, w))
    time.sleep(0.5); keys, lights, skip = plan(d, ref)
    left = [key for key, r in ((key, d.get(bytes.fromhex(key))) for key, w in ref['replies'].items() if w and key[:2] == 'fd') if r is not None and r.hex() != ref['replies'][key]]
    print('寫完讀回：鍵位還有 %d 顆不同，燈光查詢還有 %d 個不同，沒有確認的寫入 %d 次' % (len(keys), len(left), bad))
    for key in left: print('  仍不同 %s' % key)

if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    main()
