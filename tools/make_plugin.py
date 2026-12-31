"""把外掛接到原廠韌體後面。用法: python tools/make_plugin.py <外掛.bin> <外掛.sym> <輸出.bin>
只改原廠的重置向量、九個呼叫，以及網頁用的定義（多一顆 ESP BOOT 鍵）；其他位元組完全不動，不符就停止。產物只供自用，不可散布。
ESP BOOT 也放進預設鍵位：第 1 層、BOOT 正下方（只影響設定被清掉時的預設值）；環境變數 ESPDISK_KEY=層,列,欄 可改，設成空字串就不放。
"""
import hashlib, json, lzma, os, struct, sys
STOCK = 'work/ns.bin'
BASE, AT = 0x08020000, 0x0804D000
b = bytearray(open(STOCK, 'rb').read()); orig = bytes(b); p = open(sys.argv[1], 'rb').read()
sym = {l.split()[2]: int(l.split()[0], 16) for l in open(sys.argv[2]) if len(l.split()) == 3}
u = open('firmware/nostation_20251117.uf2', 'rb').read()
if hashlib.sha256(u).hexdigest().upper() != '349020EC124B5B724A98C6AEC115B9DEE9C6C72AEBF4D925AF31A0C37436CB4F' or b''.join(u[i + 32:i + 288] for i in range(0, len(u), 512)) != orig: sys.exit('原廠韌體不符')
def bl(at, to):
    o = (to & ~1) - (at + 4); s = o >> 24 & 1; i1 = o >> 23 & 1; i2 = o >> 22 & 1
    return struct.pack('<HH', 0xF000 | s << 10 | o >> 12 & 0x3FF, 0xD000 | (1 ^ i1 ^ s) << 13 | (1 ^ i2 ^ s) << 11 | o >> 1 & 0x7FF)
def patch(at, old, new):
    i = at - BASE
    if bytes(b[i:i + len(old)]) != old: sys.exit('位址 %#x 內容不符' % at)
    b[i:i + len(new)] = new
patch(BASE + 4, struct.pack('<I', 0x0802234D), struct.pack('<I', sym['plugin_reset'] | 1))
patch(0x080223D2, bl(0x080223D2, 0x08023024), bl(0x080223D2, sym['screen_hook']))
patch(0x08023044, bl(0x08023044, 0x08022B50), bl(0x08023044, sym['page0']))
patch(0x0802304A, bl(0x0802304A, 0x08022D24), bl(0x0802304A, sym['page1']))       # 時間頁
CALLS = {0x0803CD88: (0x08028D1C, 'msc_capacity'), 0x0803CDEE: (0x08028D1C, 'msc_capacity'), 0x0803CE90: (0x08028CA4, 'msc_inquiry'), 0x0803D04A: (0x08028D2C, 'msc_read'), 0x0803D152: (0x08028D48, 'msc_write'), 0x0803251C: (0x08022404, 'key_hook')}
for at, (old, new) in CALLS.items(): patch(at, bl(at, old), bl(at, sym[new]))      # ESP BOOT：磁碟的 5 個回呼與自訂鍵
# 網頁的按鈕清單來自這份壓縮的定義。加一顆鍵後重新壓縮，不足的地方補 FF（解壓縮時當成多餘的資料略過；補 0 會解不開）
DEF, DLEN = 0x27D44, 1800; d = json.loads(lzma.decompress(orig[DEF:DEF + DLEN])); assert len(d['customKeycodes']) == 9
d['customKeycodes'].append({'name': 'ESP\nBOOT', 'title': 'Open the ESP32 flashing disk (ESP BOOT)/打开 ESP32 烧录磁盘', 'shortName': 'ESP\nBOOT'})      # 第 10 顆 = 7E09
z = lzma.compress(json.dumps(d, ensure_ascii=False, separators=(',', ':')).encode(), format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32, preset=9 | lzma.PRESET_EXTREME)
if len(z) > DLEN: sys.exit('網頁定義太大')
b[DEF:DEF + DLEN] = z.ljust(DLEN, b'\xff'); assert json.loads(lzma.decompress(bytes(b[DEF:DEF + DLEN]))) == d
key = os.environ.get('ESPDISK_KEY', '1,1,0'); K = None      # 預設：第 1 層、BOOT 正下方，原廠那一格是空的
if key: l, r, c = map(int, key.split(',')); assert 0 <= l < 2 and 0 <= r < 3 and 0 <= c < 10; K = 0x27C1C + 60 * l + 20 * r + 2 * c; assert orig[K:K + 2] == b'\1\0', '那一格原廠有用'; b[K:K + 2] = struct.pack('<H', 0x7E09)
diff = [i for i in range(len(orig)) if b[i] != orig[i]]
OK = [(4, 8), (0x23D2, 0x23D6), (0x3044, 0x3048), (0x304A, 0x304E), (DEF, DEF + DLEN)] + [(a - BASE, a - BASE + 4) for a in CALLS] + ([(K, K + 2)] if key else [])
if any(not any(x <= i < y for x, y in OK) for i in diff): sys.exit('改到了不該改的地方')
out = bytes(b).ljust(AT - BASE, b'\xff') + p; out = out.ljust(-(-len(out) // 256) * 256, b'\xff')
if BASE + len(out) > 0x08058000: sys.exit('太大')
open(sys.argv[3], 'wb').write(out); print('原廠 %d bytes 中改了 %d 個（其中網頁定義 %d）；外掛 %d bytes；結尾 %#x' % (len(orig), len(diff), sum(DEF <= i < DEF + DLEN for i in diff), len(p), BASE + len(out)))
