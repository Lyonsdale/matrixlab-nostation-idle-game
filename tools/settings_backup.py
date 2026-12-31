"""備份 NOSTATION 的鍵位與燈光設定（Windows，raw HID，只讀取）。白名單以外的指令一律拒送。
用法: python tools/settings_backup.py [輸出.json]     預設存到 work/settings/backup-日期-時間.json
      python tools/settings_backup.py --diff a.json b.json   比較兩份備份
存的是每個查詢指令的原始回覆（十六進位），還原工具另寫。使用時請先關閉官方設定網頁。
"""
import ctypes as C, json, os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nostation_read import Dev, k

# 只讀的指令。AMK 擴充（FD xx）：版本、輪詢率、去彈跳、NKRO、開關設定、各區燈光的查詢、螢幕模式。
FD_OK = {0, 7, 9, 11, 13, 15, 27, 28, 29, 31, 33, 43, 44, 45, 47, 56, 58, 61, 65, 66, 67, 69, 71}
# VIA：版本、鍵盤值、鍵碼、層數、鍵位緩衝區、巨集數量／大小／內容
VIA_OK = {0x01, 0x02, 0x04, 0x0C, 0x0D, 0x0E, 0x11, 0x12}
# Vial（FE xx）：鍵盤 ID、設定查詢／讀取、動態項目的讀取（個數、tap dance、combo、key override、alt repeat）
VIAL_OK = {0x00, 0x09, 0x0A}
DYN_OK = {0x00, 0x01, 0x03, 0x05, 0x07}

def allowed(b):
    if b[0] == 0xFD: return len(b) > 1 and b[1] in FD_OK
    if b[0] == 0xFE: return len(b) > 1 and (b[1] in VIAL_OK or (b[1] == 0x0D and len(b) > 2 and b[2] in DYN_OK))
    return b[0] in VIA_OK

class Reader(Dev):
    def drain(s):
        while s.io(k.ReadFile, C.create_string_buffer(33), 15): pass
    def get(s, body):
        body = bytes(body)
        if not allowed(body): raise PermissionError('不在唯讀白名單: ' + body.hex(' '))
        s.drain()
        if not s.io(k.WriteFile, C.create_string_buffer(b'\0' + body.ljust(32, b'\0'), 33), 500): raise TimeoutError('送出逾時')
        t = time.time() + 1
        while time.time() < t:
            b = C.create_string_buffer(33)
            if not s.io(k.ReadFile, b, 500): continue
            r = b.raw[1:]
            if body[0] == 0xFD and r[:2] != body[:2]: continue        # AMK 回覆會帶回前綴與指令
            if body[0] not in (0xFD, 0xFE) and r[0] not in (body[0], 0xFF): continue
            return r
        return None

def backup(path):
    d = Reader(); out = {}; miss = []
    def q(*body):
        r = d.get(body); key = bytes(body).hex()
        out[key] = r.hex() if r else None
        if r is None: miss.append(key)
        return r or bytes(32)
    # --- AMK 擴充設定 ---
    for c in (0, 7, 9, 11, 13, 15, 56, 58): q(0xFD, c)
    n = q(0xFD, 27)[3]                                    # 燈條組數
    for i in range(min(n, 8)):
        q(0xFD, 28, i); q(0xFD, 31, i)
        for p in range(6): q(0xFD, 61, 1, p, i)           # 顏色、HSV、速度、同步、亮度、自訂色
    for i in range(60, 74): q(0xFD, 29, i, 0)             # 燈條每顆（60–73）
    for i in range(5): q(0xFD, 33, i, 0)                  # 指示燈（Num/Caps/Scroll/Compose/Kana）
    q(0xFD, 43); q(0xFD, 45)                              # 軸燈範圍與效果
    for i in range(3): q(0xFD, 44, 0, i)
    for i in range(30): q(0xFD, 47, i, 0)                 # 軸燈每顆（0–29）
    for p in range(6): q(0xFD, 61, 0, p, 0)
    n = q(0xFD, 65)[3]                                    # 燈陣組數
    for i in range(min(n, 8)):
        q(0xFD, 66, i); q(0xFD, 67, i); q(0xFD, 71, i)    # 資訊、效果、文字遮罩
        for p in range(6): q(0xFD, 61, 3, p, i)
    for i in range(30, 60): q(0xFD, 69, i, 0)             # 燈陣每顆（30–59）
    for p in range(6): q(0xFD, 61, 2, p, 0)               # 指示燈的參數（若有）
    # --- 鍵位（VIA／Vial）---
    q(0x01); q(0x02, 0x02); q(0xFE, 0x00)
    layers = q(0x11)[1]
    if not 1 <= layers <= 16: layers = 0
    size = layers * 3 * 10 * 2; keymap = b''
    for off in range(0, size, 28):
        m = min(28, size - off); keymap += q(0x12, off >> 8, off & 255, m)[4:4 + m]
    q(0x0C); r = q(0x0D); msize = (r[1] << 8) | r[2]
    if msize > 4096: msize = 0
    for off in range(0, msize, 28):
        m = min(28, msize - off); q(0x0E, off >> 8, off & 255, m)
    r = q(0xFE, 0x0D, 0x00)                               # tap dance、combo、key override、alt repeat 的個數
    for op, cnt in ((0x01, r[0]), (0x03, r[1]), (0x05, r[2]), (0x07, r[3])):
        for i in range(cnt if cnt <= 64 else 0): q(0xFE, 0x0D, op, i)
    cur = 0; ids = []
    for _ in range(20):                                   # QMK 設定：先問有哪些，再逐一讀
        r = q(0xFE, 0x09, cur & 255, cur >> 8); new = []
        for i in range(0, 32, 2):
            v = r[i] | (r[i + 1] << 8)
            if v == 0xFFFF: break
            new.append(v)
        ids += [v for v in new if v not in ids]
        if len(new) < 16 or not new or max(new) <= cur: break
        cur = max(new)
    for v in ids[:200]: q(0xFE, 0x0A, v & 255, v >> 8)
    doc = dict(time=time.strftime('%Y-%m-%d %H:%M:%S'), layers=layers, keymap=keymap.hex(), replies=out, no_reply=miss)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(doc, open(path, 'w', encoding='utf-8'), indent=1)
    print('已存 %s：%d 個查詢，%d 個沒有回覆' % (path, len(out), len(miss)))
    print('層數 %d' % layers)
    for L in range(layers):
        for r_ in range(3):
            o = (L * 30 + r_ * 10) * 2
            print('  L%d R%d ' % (L, r_) + ' '.join(keymap[o + i * 2:o + i * 2 + 2].hex() for i in range(10)))
    return doc

def diff(a, b):
    A = json.load(open(a, encoding='utf-8')); B = json.load(open(b, encoding='utf-8')); n = 0
    for key in sorted(set(A['replies']) | set(B['replies'])):
        x, y = A['replies'].get(key), B['replies'].get(key)
        if x != y: n += 1; print('%-14s\n   %s\n   %s' % (key, x, y))
    print('不同的查詢：%d 個（共 %d）' % (n, len(set(A['replies']) | set(B['replies']))))

if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--diff': diff(sys.argv[2], sys.argv[3])
    else:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        backup(sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, 'work', 'settings', time.strftime('backup-%Y%m%d-%H%M%S.json')))
