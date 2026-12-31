"""把 App 的 .bin 轉成 NOSTATION bootloader 用的 UF2。只產生檔案，不刷機。
用法: python tools/make_uf2.py <app.bin> <輸出.uf2> [--mark 位址,位址…]
  --mark：在後段另外放標記區塊（每個 256 bytes，內容由位址決定，見 mark()），用來實測 bootloader 肯寫到哪裡
      python tools/make_uf2.py --selftest    用現有的刷機檔拆開重組，確認逐位元組相同
只允許 0x08020000–0x080FFFFF；絕不產生更前面的區塊（bootloader 所在）。
"""
import hashlib, struct, sys
APP, END, FAMILY = 0x08020000, 0x08100000, 0x57755A57


def mark(a):
    """位址 a 的標記：文字開頭加上由位址產生的 224 bytes，放錯位置或別處的內容都認得出來"""
    out, seed = b'', b'NOSTATION MARK %08X' % a
    while len(out) < 224: seed = hashlib.sha256(seed).digest(); out += seed
    return (b'NOSTATION MARK %08X' % a).ljust(32, b'.') + out[:224]


def uf2(blocks):
    """blocks＝[(位址, 256 bytes)]，照順序編號"""
    seen = set()
    for a, d in blocks:
        if not (APP <= a <= END - 256 and a % 256 == 0 and len(d) == 256 and a not in seen): raise SystemExit('區塊不合規定: %#x' % a)
        seen.add(a)
    return b''.join(struct.pack('<8I', 0x0A324655, 0x9E5D5157, 0x2000, a, 256, i, len(blocks), FAMILY) + d.ljust(476, b'\0') + struct.pack('<I', 0x0AB16F30) for i, (a, d) in enumerate(blocks))


def parse(b):
    out = []
    for i in range(0, len(b), 512):
        m0, m1, fl, a, n, k, tot, fam = struct.unpack_from('<8I', b, i)
        assert (m0, m1, fl, n, k, tot, fam) == (0x0A324655, 0x9E5D5157, 0x2000, 256, i // 512, len(b) // 512, FAMILY) and b[i + 508:i + 512] == struct.pack('<I', 0x0AB16F30), i
        out.append((a, b[i + 32:i + 288]))
    return out


def app(img, marks=()):
    img = img.ljust(-(-len(img) // 256) * 256, b'\xff'); r = [(APP + i, img[i:i + 256]) for i in range(0, len(img), 256)]
    return r + [(a, mark(a)) for a in marks]


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        import glob
        for f in sorted(glob.glob('work/flash/*.uf2')) + ['firmware/nostation_20251117.uf2']:
            b = open(f, 'rb').read(); r = parse(b); print('相同' if uf2(r) == b else '不同', f, len(r), '區塊')
        sys.exit()
    marks = [int(x, 16) for x in sys.argv[sys.argv.index('--mark') + 1].split(',')] if '--mark' in sys.argv else []
    b = uf2(app(open(sys.argv[1], 'rb').read(), marks)); open(sys.argv[2], 'wb').write(b)
    print('%s：%d 區塊、%d bytes，最後位址 %#x，標記 %s\nSHA-256 %s' % (sys.argv[2], len(b) // 512, len(b), parse(b)[-1][0] + 255, [hex(a) for a in marks] or '無', hashlib.sha256(b).hexdigest().upper()))
