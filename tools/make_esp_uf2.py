"""把 ESP32 的檔案做成一個 UF2，拖進 ESP BOOT 用。只產生檔案，不燒錄。
用法: python tools/make_esp_uf2.py <韌體資料夾> <輸出.uf2>
      python tools/make_esp_uf2.py --check <韌體資料夾>      只檢查能不能給別人，不產生檔案
資料夾要有 bootloader.bin、partition-table.bin、app.bin；位址照分割表。順序：App、清空更新紀錄（分割表有 otadata 才有）、最後才是開機程式與分割表。
每段補到 4 KB；內容後面放整份映像的 CRC32，鍵盤用它分辨是不是同一個檔案。**不含 0x9000–0xFFFF（WiFi 設定、無線校正）**。
正式版（solo）產生前會先檢查：只有一份韌體、沒有簽章、沒有密碼與編譯電腦的路徑；有一項不對就不產生。舊版的檔案含有密碼分割區，只能自己用。
"""
import hashlib, os, struct, sys, zlib
SECRETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'esp32_secret')
FAMILY, FLASH = 0xD42BA06C, 0x400000


def table(pt):
    """分割表 → {名稱: (位址, 大小, 類型, 子類型)}"""
    assert pt[:2] == b'\xaa\x50', '不是分割表'; r = {}
    for i in range(0, len(pt), 32):
        if pt[i:i + 2] != b'\xaa\x50': break
        _, t, st, a, n, name, _ = struct.unpack_from('<HBBII16sI', pt, i); r[name.rstrip(b'\0').decode()] = (a, n, t, st)
    return r


def image_len(b):
    """ESP32-C3 映像真正的長度（含結尾的 SHA-256）；檔頭、晶片型號或 SHA-256 不對就 ValueError。後面還有東西時（舊版的簽章）長度會小於檔案大小"""
    if len(b) < 24 or b[0] != 0xE9 or not 1 <= b[1] <= 16 or b[12:14] != b'\5\0' or b[23] != 1: raise ValueError('不是 ESP32-C3 的映像')
    o = 24
    for _ in range(b[1]):
        if o + 8 > len(b): raise ValueError('映像不完整')
        o += 8 + struct.unpack_from('<I', b, o + 4)[0]
    e = (o | 15) + 1                                            # 補齊到 16 bytes，最後 1 byte 是校驗值，之後才是 SHA-256
    if e + 32 > len(b) or hashlib.sha256(b[:e]).digest() != b[e:e + 32]: raise ValueError('映像不完整或 SHA-256 不符')
    return e + 32


def leaks(boot, pt, app):
    """能不能給任何人：回傳不行的理由（空的＝可以）。只回傳理由，不印出找到的內容"""
    r = []
    if set(table(pt)) != {'nvs', 'phy_init', 'factory'}: r.append('分割表不是正式版的配置（舊版含密碼分割區）')
    for name, b in (('開機程式', boot), ('App', app)):
        try:
            if image_len(b) != len(b): r.append(name + '後面還有別的內容（例如簽章）')
        except ValueError as x: r.append('%s：%s' % (name, x))
    B = boot + pt + app
    if any(x in B for x in (b'/home/', b'/Users/', b'/mnt/c/', b':\\Users\\')): r.append('含有編譯電腦的路徑')
    if b'PRIVATE KEY' in B: r.append('含有金鑰')
    p = os.path.join(SECRETS, 'passwords.csv')                  # 有舊版密碼的電腦上，再確認密碼真的沒有混進去
    if os.path.exists(p) and any(len(v) >= 8 and v in B for v in (l.strip().split(b',')[-1] for l in open(p, 'rb').read().split(b'\n')[1:])): r.append('含有舊版的共用密碼')
    return r


def parts(boot, pt, app, sec=None):
    """要寫的每一段 [(位址, 內容)]，照順序"""
    T = table(pt); slot = [v for v in T.values() if v[2] == 0]; a, n = min(slot)[:2]; assert T['nvs'][:2] == (0x9000, 0x6000), 'WiFi 設定區的位置不同'
    assert boot[0] == 0xE9 and len(boot) <= 0x8000 and len(pt) <= 0x1000 and app[0] == 0xE9, '檔案不對'; assert len(app) <= n, 'App 太大：%d > %d' % (len(app), n)
    r = [(a, app)]
    if 'otadata' in T: r.append((T['otadata'][0], b'\xff' * T['otadata'][1]))
    if 'secret' in T: assert sec and len(sec) == T['secret'][1], '這個分割表需要密碼分割區'; r.append((T['secret'][0], sec))
    return r + [(0, boot.ljust(0x8000, b'\xff') + pt.ljust(0x1000, b'\xff'))]


def uf2(ps):
    B = []
    for a, d in ps:
        d = d.ljust(-(-len(d) // 4096) * 4096, b'\xff'); assert a % 4096 == 0 and a + len(d) <= FLASH and not (a < 0x10000 and a + len(d) > 0x9000), '位址不允許 %#x' % a
        B += [(a + i, d[i:i + 256]) for i in range(0, len(d), 256)]
    assert len({a for a, _ in B}) == len(B), '重疊'; crc = zlib.crc32(b''.join(struct.pack('<I', a) + d for a, d in B))
    return b''.join(struct.pack('<8I', 0x0A324655, 0x9E5D5157, 0x2000, a, 256, i, len(B), FAMILY) + d + struct.pack('<I', crc) + bytes(476 - 260) + struct.pack('<I', 0x0AB16F30) for i, (a, d) in enumerate(B))


if __name__ == '__main__':
    if len(sys.argv) != 3: sys.exit(__doc__)
    only = sys.argv[1] == '--check'; d = sys.argv[2] if only else sys.argv[1]; rd = lambda p: open(p, 'rb').read(); boot, pt, app = (rd('%s/%s.bin' % (d, x)) for x in ('bootloader', 'partition-table', 'app')); old = 'secret' in table(pt)
    bad = leaks(boot, pt, app)
    if bad and (only or not old): sys.exit('停止，這份不能給別人：' + '；'.join(bad))
    if only: print('檢查通過：沒有簽章、密碼與編譯電腦的路徑，可以給任何人'); sys.exit()
    ps = parts(boot, pt, app, rd(os.path.join(SECRETS, 'secret.bin')) if old else None); b = uf2(ps); open(sys.argv[2], 'wb').write(b)
    print('%s：%d KB、%d 塊；%s' % (sys.argv[2], len(b) // 1024, len(b) // 512, '、'.join('%#x+%dK' % (a, -(-len(x) // 4096) * 4) for a, x in ps)))
    print('SHA-256 ' + hashlib.sha256(b).hexdigest().upper()); print('注意：這個檔案含有密碼分割區，只能自己用，不可給別人' if old else '沒有簽章與密碼，可以給任何人')
