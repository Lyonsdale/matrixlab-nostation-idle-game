"""讀取腳位偵測用試用版韌體的結果並判讀（Windows，raw HID）。只讀取，不寫入、不刷機。
用法: python tools/pin_survey.py             等鍵盤出現後讀取
      python tools/pin_survey.py <檔案.json>  重新判讀存下來的結果
"""
import json, os, struct, sys, time
CMD = 0x7D
HZ = 168e6
UART = {'A2': 'USART2 TX', 'A3': 'USART2 RX', 'A9': 'USART1 TX', 'A10': 'USART1 RX', 'A1': 'UART4 RX',
        'C10': 'USART3/UART4 TX', 'C11': 'USART3/UART4 RX', 'C12': 'UART5 TX', 'A11': 'USB FS D-', 'A12': 'USB FS D+'}
LEVEL = {0b000: '一直是低（外部拉低或接地）', 0b001: '懸空', 0b101: '懸空', 0b111: '一直是高（外部上拉或驅動）',
         0b011: '高，但無上下拉時變低', 0b100: '讀值不穩', 0b010: '讀值不穩', 0b110: '讀值不穩'}

def decode(edges, start, baud):
    """edges: [(秒, 新電位)]，由高電位閒置開始。回傳 (位元組, 錯誤數)"""
    bit = 1 / baud; out = bytearray(); bad = 0; i = 0; n = len(edges)
    def level(t):
        nonlocal i
        while i < n and edges[i][0] <= t: i += 1
        return edges[i - 1][1] if i else 1
    j = 0; busy = -1
    while j < n:
        t, lv = edges[j]
        if lv or t < busy: j += 1; continue
        i = j
        if level(t + bit * .5): j += 1; bad += 1; continue
        v = sum(level(t + bit * (1.5 + k)) << k for k in range(8))
        if level(t + bit * 9.5): out.append(v)
        else: bad += 1
        busy = t + bit * 9.4; j += 1
    return bytes(out), bad

def best(edges):
    r = []
    for b in (115200, 74880, 460800, 230400, 57600, 38400, 19200, 9600, 921600):
        d, bad = decode(edges, 0, b)
        if len(d) < 4 or len(set(d)) < 4: continue          # 規律的時脈會解出重複字元，不算文字
        ok = sum(32 <= c < 127 or c in (9, 10, 13) for c in d)
        r.append((ok / (len(d) + bad), len(d), b, d))
    return max(r, default=None)

def explain(res):
    print('\n腳位   狀態                          變化次數  備註')
    ev = {}
    for v in res['events']:
        idx = v & 31
        if idx != 31: ev.setdefault(idx, []).append(((v >> 6) * 64 / HZ, v >> 5 & 1))
    found = []
    for i, p in enumerate(res['pins']):
        note = UART.get(p['name'], '')
        if p['edges'] and p['min_cyc'] != 0xFFFFFFFF: note += '  最短脈衝 %.1f us' % (p['min_cyc'] / HZ * 1e6)
        state = LEVEL[p['level']] if not p['edges'] else '有訊號變化（測試時：%s）' % LEVEL[p['level']]
        print('%-5s  %-28s %8d  %s' % (p['name'], state, p['edges'], note.strip()))
        if p['edges'] or p['level'] in (0b000, 0b111): found.append(p['name'])
        b = best(ev.get(i, []))
        if b and b[0] > .8: print('       -> 像是序列資料（%d baud）：%r' % (b[2], b[3][:400]))
    print('\n有接東西的腳位：', '、'.join(found) or '沒有找到')
    print('「有接東西」不等於接到 ESP32；也可能是電阻或其他零件。懸空也可能是接到對方的高阻抗輸入腳。')

def live():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nostation_read as n
    n.ALLOW.add((CMD, None))        # 試用版專用的讀取指令；原廠韌體不認得，會回失敗
    print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120; d = None; seen = False
    while time.time() < end:
        try:
            d = d or n.Dev(); r = d.ask(CMD, b'\0')
        except (SystemExit, OSError, TimeoutError):
            d = None; time.sleep(.7); continue
        if r[2] != 0xAA or r[3] != 1: sys.exit('鍵盤上執行的不是腳位偵測版，停止。')
        phase, cnt, evn, ms = struct.unpack_from('<BBHI', r, 4)
        print('  %5.1f 秒  %s  已記錄 %d 筆變化' % (ms / 1000, ['聽訊號', '聽訊號（已完成上下拉測試）', '完成'][phase], evn))
        if phase == 2: break
        time.sleep(1)
    else: sys.exit('逾時：沒有等到完整結果。')
    pins = []
    for i in range(cnt):
        r = d.ask(CMD, bytes([2, i])); nm, lv, e, mn, a, b = struct.unpack_from('<BBIIHH', r, 3)
        pins.append(dict(name='ABC'[nm >> 4] + str(nm & 15), level=lv, edges=e, min_cyc=mn, first_ms=a, last_ms=b))
    ev = []
    while len(ev) < evn:
        r = d.ask(CMD, struct.pack('<BH', 1, len(ev)))
        if r[2] != 0xAA or not 0 < r[3] <= 7: break
        ev += struct.unpack_from('<%dI' % r[3], r, 4)
    if len(ev) < evn: print('注意：變化記錄只讀到 %d / %d 筆' % (len(ev), evn))
    res = dict(pins=pins, events=ev); path = time.strftime('work/pin_survey_%Y%m%d_%H%M%S.json')
    json.dump(res, open(path, 'w')); print('原始結果已存到', path); return res

if __name__ == '__main__':
    explain(json.load(open(sys.argv[1])) if len(sys.argv) > 1 else live())
