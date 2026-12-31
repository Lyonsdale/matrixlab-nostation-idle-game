"""讀取「主晶片查詢」試用版的結果（Windows，raw HID）。只讀取，不寫入、不刷機。
用法: python tools/mcu_probe.py [--mark 位址,位址…]
等試用版出現後讀：晶片識別碼、容量、寫入保護設定、後段標記、bootloader 區（0x08000000–0x0801FFFF）、每 16 KB 的內容概況。
結果存在 work/mcu/（bootloader 是別人的程式、識別碼是這台專屬的：只留在本機，不上傳、不放進倉庫）。
"""
import os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_uf2 import mark
CMD, CHUNK = 0x79, 24
MARKS = (0x08060000, 0x08080000, 0x080A0000, 0x080DFF00)
SECTORS = [(0x08000000 + 0x4000 * i, 0x4000) for i in range(4)] + [(0x08010000, 0x10000)] + [(0x08020000 + 0x20000 * i, 0x20000) for i in range(7)]


def info(ask):
    r = ask(CMD, bytes(7))
    if r[2] != 0xAA or r[3] != 1: raise SystemExit('鍵盤上執行的不是主晶片查詢版，停止。')
    idc, cpu, opt, kb, ok, _, ms = struct.unpack_from('<IIIHBBI', r, 4)
    return dict(idcode=idc, cpuid=cpu, optcr=opt, kb=kb if ok else None, ms=ms)


def read(ask, a, n):
    """讀 n 個位元組；有任何一段讀不到就回傳 None"""
    out = b''
    while len(out) < n:
        k = min(CHUNK, n - len(out)); r = ask(CMD, struct.pack('<BBBI', 1, k, 0, a + len(out)))
        if r[2] == 0xEE: return None
        if r[2] != 0xAA or r[3] != k or struct.unpack_from('<I', r, 4)[0] != a + len(out): raise OSError('回覆不符')
        out += r[8:8 + k]
    return out


def explain(i):
    o = i['optcr']; rdp = o >> 8 & 0xFF; wrp = o >> 16 & 0xFFF
    print('晶片識別碼 %#010x（低 12 位元 %#x；F405 系列是 0x413）  核心 %#010x' % (i['idcode'], i['idcode'] & 0xFFF, i['cpuid']))
    print('晶片記錄的快閃容量：', '讀不到' if i['kb'] is None else '%d KB' % i['kb'])
    print('讀取保護：', {0xAA: '沒有', 0xCC: '第 2 級'}.get(rdp, '第 1 級'), '  寫入保護的磁區：', [n for n in range(12) if not wrp >> n & 1] or '沒有')


def check_marks(ask, marks):
    res = {}
    for a in marks:
        d = read(ask, a, 256)
        res[a] = '讀不到' if d is None else '寫進去了' if d == mark(a) else '空白（沒有寫）' if d == b'\xff' * 256 else '是別的位址的標記' if d[:14] == b'NOSTATION MARK' else '不是標記'
    return res


def survey(ask, step=0x4000):
    return ''.join('x' if d is None else '.' if d == b'\xff' * len(d) else '#' for a in range(0x08000000, 0x08100000, step) for d in (read(ask, a, 48),))


def main():
    import nostation_read as n
    n.ALLOW.add((CMD, None)); marks = [int(x, 16) for x in sys.argv[sys.argv.index('--mark') + 1].split(',')] if '--mark' in sys.argv else MARKS
    print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120; d = None
    while time.time() < end:
        try: d = d or n.Dev(); i = info(d.ask); break
        except (OSError, TimeoutError): d = None; time.sleep(.5)
        except SystemExit as e:
            if '不是主晶片' in str(e): raise
            d = None; time.sleep(.5)
    else: raise SystemExit('逾時：沒有等到試用版。')
    os.makedirs('work/mcu', exist_ok=True); tag = time.strftime('work/mcu/%Y%m%d_%H%M%S'); t0 = time.time()
    explain(i)
    for a, r in check_marks(d.ask, marks).items(): print('標記 %#x：%s' % (a, r))
    b = b''                                                # 先讀 bootloader 本體，再讀設定區；中途回到刷機模式也留下已讀到的部分
    try:
        while len(b) < 0x20000: k = min(1536, 0x20000 - len(b)); b += read(d.ask, 0x08000000 + len(b), k) or b'\xEE' * k      # 讀不到的填 EE
    except (OSError, TimeoutError) as e: print('中斷：', e)
    open(tag + '_boot.bin', 'wb').write(b); print('bootloader 區讀到 %d / %d bytes，%.1f 秒，存到 %s_boot.bin' % (len(b), 0x20000, time.time() - t0, tag))
    try: s = survey(d.ask); print('每 16 KB 開頭有沒有內容（#=有、.=空白、x=讀不到），由 0x08000000 起：\n ', s)
    except (OSError, TimeoutError): s = ''; print('來不及看各區概況')
    with open(tag + '_info.txt', 'w', encoding='utf-8') as f: f.write(repr(i) + '\n' + s + '\n')


if __name__ == '__main__': main()
