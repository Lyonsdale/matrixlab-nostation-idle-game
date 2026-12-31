"""讀取 ESP32 詢問用試用版韌體的結果（Windows，raw HID）。只讀取，不寫入、不刷機。
用法: python tools/esp_probe.py
鍵盤必須正在執行 nostation_probe 韌體；它約 20–60 秒後會自動回到 bootloader，所以要先執行本程式再等鍵盤出現。
原始資料另存於 work/esp_probe_<時間>.bin。
"""
import os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nostation_read as n

CMD = 0x7E
n.ALLOW.add((CMD, None))            # 試用版專用的讀取指令；原廠韌體不認得，會回失敗
PHASE = {0: '等待 ESP32 開機', 1: '詢問 AT', 2: '詢問版本', 3: '完成'}

def status(d):
    r = d.ask(CMD, b'\0')
    if r[2] != 0xAA or r[3] != 1: return None
    phase, res, ln, ms, tries, err = struct.unpack_from('<BBHIBB', r, 4)
    return dict(phase=phase, res=res, len=ln, ms=ms, tries=tries, err=err)

def fetch(d, total):
    out = bytearray()
    while len(out) < total:
        r = d.ask(CMD, struct.pack('<BH', 1, len(out)))
        if r[2] != 0xAA or not 0 < r[3] <= 28: break
        out += r[4:4 + r[3]]
    return bytes(out)

def explain(s, data):
    if s['res'] & 2: return 'ESP32 有回應，並回報了版本（見下方原文）。'
    if s['res'] & 1: return 'ESP32 有回應 AT，但沒有正常回報版本。'
    if data: return '有收到資料，但不是預期的 AT 回應；可能是別的韌體、鮑率不同或雜訊。'
    return '完全沒收到資料：可能沒接到這組腳位、沒供電，或裡面沒有 AT 韌體。無法只憑這點判斷是哪一種。'

def main():
    print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120; d = s = None
    while time.time() < end:
        try:
            d = d or n.Dev(); s = status(d)
            if s is None: sys.exit('鍵盤上執行的不是試用版韌體，停止。')
            print('  %5.1f 秒  %s  已收到 %d bytes' % (s['ms'] / 1000, PHASE.get(s['phase'], '?'), s['len']))
            if s['phase'] == 3: break
        except (SystemExit, OSError, TimeoutError) as e:
            if s is None and isinstance(e, SystemExit) and '不是試用版' in str(e): raise
            d = None
        time.sleep(0.7)
    else: sys.exit('逾時：沒有等到完整結果。')
    data = fetch(d, s['len'])
    print('\n結果：', explain(s, data)); print('AT 嘗試 %d 次；序列埠錯誤旗標 %#x' % (s['tries'], s['err']))
    if data:
        path = time.strftime('work/esp_probe_%Y%m%d_%H%M%S.bin'); open(path, 'wb').write(data)
        print('原始資料已存到', path); print('----'); print(data.decode('utf-8', 'backslashreplace')); print('----')

if __name__ == '__main__': main()
