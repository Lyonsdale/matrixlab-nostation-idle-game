"""模擬測試 ESP BOOT：真的外掛＋原廠韌體＋假的電腦（直接呼叫磁碟回呼）＋假的 ESP32。用法: python tools/test_espdisk.py <情境>   情境見最下面"""
import contextlib, io, os, random, struct, sys, zlib
sys.path.insert(0, 'tools'); sys.stdout.reconfigure(encoding='utf-8'); what = sys.argv[1]; import make_esp_uf2 as M
out = []; S = 4096
def check(n, ok, i=''): out.append(bool(ok)); print(('通過  ' if ok else '失敗  ') + n, '' if ok else i, flush=True)
def rand(n, s=1): return random.Random(s).randbytes(n)
class Kb:
    """一把鍵盤。disk=True：帶著 ESP BOOT 的記號開機"""
    def __init__(s, usbh='disk-w', disk=True, plugin='', keep=None, slice_='4000'):
        s.P = 'work/build/nostation_plugin%s.bin' % plugin; sys.argv = ['x', s.P, '--usbh', usbh, '--slice', slice_]; ns = {}
        exec(compile(open('tools/emu_oled.py', encoding='utf-8').read().split('if __name__ ==')[0], 'emu_oled', 'exec'), ns); s.ns, s.g = ns, ns['g']; g = s.g; s.uc, s.reg, s.u = g['uc'], g['reg'], g.get('usbh')
        for f in (0x080238E0, 0x0802395C): s.uc.hook_add(g['UC_HOOK_CODE'], lambda c, ad, z, _: s.ret(0), begin=f, end=f)      # 沒有 I2C 裝置，感測器立刻返回
        s.sym = {l.split()[2]: int(l.split()[0], 16) for l in open(s.P[:-4] + '.sym') if len(l.split()) == 3}; s.reg.update(keep or {})
        if disk: s.reg[0x40002854] = 1; s.reg[0x40002894] = 0x45535044
    def ret(s, v): s.uc.reg_write(s.g['UC_ARM_REG_R0'], v); s.uc.reg_write(s.g['UC_ARM_REG_PC'], s.uc.reg_read(s.g['UC_ARM_REG_LR']))
    def run(s, ms): return s.ns['run'](ms)
    def call(s, f, *a, limit=90000):
        """像主迴圈那樣呼叫一個函式，中間時間照走；回傳 (R0, 花了幾 ms)"""
        g, uc = s.g, s.uc; ctx = uc.context_save(); pc = g['pc']; t = g['ticks']; sp = uc.reg_read(g['UC_ARM_REG_SP']) - 0x100 & ~7; f = s.sym.get(f, f)
        for i, v in enumerate(a[4:]): uc.mem_write(sp + 4 * i, struct.pack('<I', v))
        for r, v in zip(('R0', 'R1', 'R2', 'R3'), a): uc.reg_write(g['UC_ARM_REG_' + r], v & 0xFFFFFFFF)
        uc.reg_write(g['UC_ARM_REG_SP'], sp); uc.reg_write(g['UC_ARM_REG_LR'], g['RET'] | 1); g['pc'] = f | 1
        while g['pc'] & ~1 != g['RET']:
            if not g['run'](1): return None, g['ticks'] - t
            if g['ticks'] - t > limit: raise SystemExit('呼叫太久沒有返回')
        r = uc.reg_read(g['UC_ARM_REG_R0']); uc.context_restore(ctx); g['pc'] = pc; return r, g['ticks'] - t
    BUF, TMP = 0x2000C000, 0x2000D800                      # 原廠沒用到的記憶體，代替 TinyUSB 的緩衝區
    def read(s, lba, n=1): return b''.join(bytes(s.uc.mem_read(s.BUF, S)) if s.call('msc_read', 0, lba + i, 0, s.BUF, S)[0] == S else b'?' * S for i in range(n))
    def write(s, lba, d): s.uc.mem_write(s.BUF, d); r, t = s.call('msc_write', 0, lba, 0, s.BUF, S); s.slow = max(getattr(s, 'slow', 0), t); return r == S
    def text(s): return s.ns['oled'].text()
    def state(s): return s.uc.mem_read(s.sym['state'], 1)[0], s.uc.mem_read(s.sym['reason'], 1)[0]
    def ok(s, extra=''): check('ESP32 與鍵盤都沒有不允許的操作%s' % extra, not s.u.err and not s.g['bad'] and not [x for x in s.g['flash_ops'] + s.g['romw'] if int(x[0], 16) >= 0x0804D000], (s.u.err[:3], s.g['bad'][:3]))      # 原廠開機時會初始化自己的設定區，只看外掛有沒有寫
def image(): return s_boot, s_pt, s_app
s_boot = b'\xe9' + rand(9000, 2); s_pt = open('work/esp32_build/wifi-0.14.0/partition-table.bin', 'rb').read(); s_app = b'\xe9' + rand(60000, 3); s_sec = rand(0x4000, 4)
PARTS = M.parts(s_boot, s_pt, s_app, s_sec); UF2 = M.uf2(PARTS)
def right(fl, ps=PARTS): return all(fl[a:a + len(d)] == d for a, d in ps)
def copy(k, f, order=None, noise=True, first=20, stop=None):
    """像電腦複製檔案：先寫目錄與配置表，再寫內容，最後更新目錄"""
    sec = [(first + i // S, f[i:i + S].ljust(S, b'\0')) for i in range(0, len(f), S)]; sec = order(sec) if order else sec
    if noise: [k.write(l, d) for l, d in ((9, k.read(9)), (1, rand(S, 7)), (5, rand(S, 7)), (14, rand(S, 8)))]
    for i, (l, d) in enumerate(sec):
        if stop is not None and i == stop: return None
        if not k.write(l, d): return False
    if noise: k.write(9, k.read(9)); k.write(1, rand(S, 9))
    return True
def fat(k):
    """照 FAT16 的規格讀這個磁碟，回傳 (參數, {檔名: 內容})"""
    b = k.read(0); bs, spc, rsv, nf, ne, tot, media, fs = struct.unpack_from('<HBHBHHBH', b, 11); f1 = k.read(rsv, fs); f2 = k.read(rsv + fs, fs); root = rsv + nf * fs; rs = ne * 32 // bs; d = k.read(root, rs); first = root + rs; F = {}
    for i in range(0, len(d), 32):
        e = d[i:i + 32]
        if not e[0]: break
        c, n = struct.unpack_from('<HI', e, 26); x = b''
        if e[11] & 8: F['標籤'] = e[:11]; continue
        while 2 <= c < 0xFFF0: x += k.read(first + c - 2); c = struct.unpack_from('<H', f1, 2 * c)[0]
        F[e[:11].decode()] = x[:n]
    return dict(bs=bs, tot=tot, spc=spc, same=f1 == f2, media=f1[0] == media, sig=b[510:512] == b'\x55\xaa', clusters=(tot - first) // spc, need=fs * bs // 2 - 2), F

if what == 'disk':                       # 磁碟長什麼樣子
    k = Kb(); k.run(4000); check('進入 ESP BOOT，記號已清掉', k.uc.mem_read(k.sym['espdisk_on'], 1)[0] == 1 and k.reg[0x40002894] == 0 and k.reg[0x40002854] == 0, (k.reg[0x40002894], k.reg[0x40002854]))
    k.call('msc_capacity', 0, k.TMP, k.TMP + 4); n, bs = struct.unpack('<IH', k.uc.mem_read(k.TMP, 6)); check('容量 32 MB、每個磁區 4096', (n, bs) == (8192, 4096), (n, bs))
    k.call('msc_inquiry', 0, k.TMP, k.TMP + 8, k.TMP + 24); check('磁碟名稱', bytes(k.uc.mem_read(k.TMP, 28)) == b'Matrix  ESP BOOT        1.0 ', bytes(k.uc.mem_read(k.TMP, 28)))
    p, F = fat(k); check('FAT16 格式正確（叢集數在 FAT16 範圍、兩份配置表相同、放得下）', p['bs'] == S and p['tot'] == 8192 and p['same'] and p['media'] and p['sig'] and 4085 < p['clusters'] < 65525 and p['need'] >= p['clusters'], p)
    check('標籤與說明檔讀得到', F.get('標籤') == b'ESP BOOT   ' and all(x.encode() in F.get('README  TXT', b'') for x in ('只收 ESP32', '主晶片的檔案請拖到 BOOT', 'only takes the ESP32')), F); check('沒用到的地方是空的，最後一個磁區讀得到', not any(k.read(8191)) and not any(k.read(500)))
    check('超出範圍或零頭的讀寫都拒絕', all(k.call(f, 0, l, o, k.BUF, n)[0] == 0xFFFFFFFF for f in ('msc_read', 'msc_write') for l, o, n in ((8192, 0, S), (0, 512, S), (0, 0, 512), (8191, 0, 2 * S))))
    img = b''.join(k.read(i) for i in range(20)); open('work/espdisk/plugin_head.img', 'wb').write(img); k.ok()
elif what in ('write', 'shuffle', 'wbad', 'wlost', 'dup'):
    k = Kb('disk-' + (what if what in ('wbad', 'wlost') else 'w')); fl = k.u.flash; fl[:] = rand(len(fl), 11); keep = bytes(fl); k.run(5000); check('連上 ESP32，等待檔案', k.state() == (1, 0), k.state())
    def mix(sec): r = random.Random(5); return [x for i in range(0, len(sec), 6) for x in r.sample(sec[i:i + 6], len(sec[i:i + 6]))]
    r = copy(k, UF2, {'shuffle': mix, 'dup': lambda s: [x for y in s for x in (y, y)]}.get(what)); check({'write': '照順序複製', 'shuffle': '每 6 個磁區打亂順序', 'wbad': 'ESP32 有一塊寫壞：發現並重寫', 'wlost': '寫到一半 ESP32 離線：重連後接著寫', 'dup': '每個磁區都寫兩次'}[what] + '，全部寫對', r and right(fl), (r, k.state()))
    w = bytearray(keep); [w.__setitem__(slice(a, a + len(d := x.ljust(-(-len(x) // S) * S, b'\xff'))), d) for a, x in PARTS]; check('其他地方一個位元組都沒動，包括 WiFi 設定區', bytes(fl) == bytes(w)); check('完成', k.state()[0] == 3, k.state())
    k.run(1500); a = list(k.g['resets']); k.run(4000); check('等電腦寫完目錄，才讓 ESP32 開機、鍵盤重開機回平常模式', not a and k.g['resets'] and k.reg[0x40002854] == 0 and k.reg[0x40002894] == 0 and k.u.booted == [True], (a, k.g['resets'], k.u.booted)); check('不是看門狗重開機，也沒有進刷機模式', '看門狗' not in k.g['resets'] and k.reg[0x40002850] != 0x41544B42); print('      寫入一個磁區最久 %d ms' % k.slow); k.ok()
elif what == 'resume':                   # 拖到一半拔線，再插上重拖
    k = Kb(); k.u.flash[:] = rand(len(k.u.flash), 11); k.run(5000); copy(k, UF2, stop=len(UF2) // S // 2); half = bytes(k.u.flash); check('只寫了一部分', not right(half) and half[0x20000:0x20100] == s_app[:0x100])
    q = Kb(); q.u.flash[:] = half; q.run(5000); n = q.u.wbeg; r = copy(q, UF2); check('重拖一次就完成', r and right(q.u.flash), r); check('已經寫好的不重寫', q.u.wbeg - n < sum(-(-len(d) // S) for _, d in PARTS) * .7, q.u.wbeg - n); q.ok()
    z = Kb(); z.u.flash[:] = q.u.flash; z.run(5000); r = copy(z, UF2); check('內容完全相同時不抹寫', r and z.u.wbeg == 0 and z.state()[0] == 3, (r, z.u.wbeg))
elif what == 'wrong':                    # 拖錯檔案
    k = Kb(); fl = bytes(k.u.flash); k.run(5000); st = open('firmware/nostation_20251117.uf2', 'rb').read(); r = copy(k, st[:S * 6]); check('主晶片的 UF2：拒收、不寫、螢幕說明要拖到 BOOT', r is False and k.state() == (4, 5) and k.u.wbeg == 0, (r, k.state()))
    def bad(**w): h = dict(fl=0x2000, a=0x20000, n=256, i=0, t=16, fam=M.FAMILY, **{}); h.update(w); return b''.join(struct.pack('<8I', 0x0A324655, 0x9E5D5157, h['fl'], h['a'] + 256 * j, h['n'], h['i'] + j, h['t'], h['fam']) + bytes(476) + struct.pack('<I', 0x0AB16F30) for j in range(8))
    k.run(2000); R = {n: k.write(30, bad(**w)) for n, w in (('WiFi 設定區', dict(a=0x9000)), ('無線校正', dict(a=0xF000)), ('設定區前一頁跨進去', dict(a=0x8900)), ('超出快閃', dict(a=0x400000)), ('很大的位址', dict(a=0xFFFFF800)), ('位址沒對齊', dict(a=0x20010)), ('大小不對', dict(n=476)), ('沒有識別碼', dict(fl=0)), ('塊數不合理', dict(t=0)), ('編號超過總數', dict(i=20)))}
    check('10 種不對的內容都拒收', not any(R.values()), [n for n, v in R.items() if v]); check('完全沒有寫入', k.u.wbeg == 0 and bytes(k.u.flash) == fl); k.run(2000); r = copy(k, rand(S * 5, 3)); check('不是 UF2 的檔案（例如圖片）：不理會也不報錯', r and k.u.wbeg == 0)
    k.run(2000); r = copy(k, UF2); check('之後拖對的檔案照常完成', r and right(k.u.flash) and k.state()[0] == 3, (r, k.state())); k.ok()
elif what == 'swap':                     # 拖到一半改拖另一個檔案
    k = Kb(); k.run(5000); copy(k, UF2, stop=9); P2 = M.parts(s_boot, s_pt, b'\xe9' + rand(50000, 21), s_sec); r = copy(k, M.uf2(P2)); check('以新的檔案為準，全部寫對', r and right(k.u.flash, P2) and k.state()[0] == 3, (r, k.state())); k.ok()
elif what == 'chaos':                    # 順序亂到裝不下
    k = Kb(); k.run(5000); r = copy(k, UF2, lambda s: s[::2] + s[1::2]); check('停止並說明，不會寫錯位置', r is False and k.state() == (4, 2), (r, k.state())); n = {a // S for a, d in PARTS for a in range(a, a + len(d), S)}; check('寫下去的每個 4 KB 都是對的', all(k.u.flash[a:a + 16] in (b'\xff' * 16, bytes(d[a - b:a - b + 16])) for b, d in PARTS for a in range(b, b + len(d) - 16, S)))
    k.run(2000); r = copy(k, UF2); check('重拖一次就好', r and right(k.u.flash), r)
elif what in ('werr', 'nosync', 'wsecure', 'none'):      # ESP32 有問題
    k = Kb('disk-' + what if what != 'none' else 'feed-absent'); k.run(5000 if what != 'none' else 3000)
    if what == 'none': k.u.gone = 1 << 60
    r = copy(k, UF2); check({'werr': '一直寫不進去', 'nosync': 'ESP32 不回應', 'wsecure': 'ESP32 有保護', 'none': '根本沒有 ESP32'}[what] + '：電腦看到寫入失敗，螢幕顯示原因', r is False and k.state()[0] == 4 and k.state()[1] in (3, 4), (r, k.state())); check('電腦等待的時間在 65 秒以內', k.slow < 40000, k.slow); check('鍵盤沒有當掉或重開機', not k.g['resets'] and k.run(3000), k.g['resets']); print('      最久等 %d ms' % k.slow)
elif what == 'dog':                      # 看門狗與當機計數
    k = Kb(); k.run(60000); check('停在等待檔案 60 秒：看門狗有延長、沒有重開機', not k.g['resets'] and k.g['iwdg']['kicks'] > 80, (k.g['resets'], k.g['iwdg'])); check('當機計數是 0', k.reg[0x4000288C] == 0x4E530000, hex(k.reg[0x4000288C]))
    f = k.sym['espdisk_task'] & ~1; k.uc.mem_write(f, b'\xfe\xe7'); k.uc.ctl_remove_cache(f & ~0xFFF, (f & ~0xFFF) + 0x1000); k.run(60000); check('真的當掉：約 30 秒後看門狗重開機', k.g['resets'] == ['看門狗'], k.g['resets']); check('重開機後回平常模式（沒有留下記號）', k.reg[0x40002894] == 0 and k.reg[0x40002854] == 0)
elif what == 'key':                      # 按鍵與 Screen DISK
    k = Kb('feed-ok', disk=False); k.run(5000); rec = k.TMP; press = lambda code, dn=1: (k.uc.mem_write(rec, bytes([0, 0, 0, 0, 0, dn, 0, 0])), k.call('key_hook', code, rec))[1][0]
    check('放開 ESP BOOT 鍵：沒事', press(0x7E09, 0) == 0 and not k.g['resets']); check('其他自訂鍵照原廠', press(0x7E06, 1) is not None and not k.g['resets']); check('一般的鍵照常往下傳', press(0x04) == 1)
    r = press(0x7E09); check('按 ESP BOOT：留下兩個記號並重開機', r is None and k.g['resets'] and (k.reg[0x40002854], k.reg[0x40002894]) == (1, 0x45535044), (r, k.g['resets'], k.reg[0x40002854])); check('不是進刷機模式', k.reg[0x40002850] != 0x41544B42)
    d = Kb(); d.run(4000); d.uc.mem_write(rec, bytes([0, 0, 0, 0, 0, 1, 0, 0])); d.call('key_hook', 0x7E09, rec); check('在 ESP BOOT 裡再按一次：清掉記號、重開機離開', d.g['resets'] and d.reg[0x40002854] == 0 and d.reg[0x40002894] == 0, d.g['resets'])
    s = Kb('feed-ok', disk=False); s.reg[0x40002854] = 1; s.run(5000); seen = []; H = {0x08028D1C: '容量', 0x08028CA4: '名稱', 0x08028D2C: '讀', 0x08028D48: '寫'}
    for a in H: s.uc.hook_add(s.g['UC_HOOK_CODE'], lambda c, ad, z, _: (seen.append((H[ad], tuple(c.reg_read(s.g['UC_ARM_REG_R%d' % i]) for i in range(4)), struct.unpack('<I', c.mem_read(c.reg_read(s.g['UC_ARM_REG_SP']), 4))[0])), s.ret(S)), begin=a, end=a)
    s.call('msc_capacity', 0, 0x2000D800, 0x2000D804); s.call('msc_inquiry', 0, 1, 2, 3); a = s.call('msc_read', 0, 7, 0, s.BUF, S)[0]; b = s.call('msc_write', 0, 9, 0, s.BUF, S)[0]
    check('Screen DISK：四個回呼原封不動交給原廠', not s.uc.mem_read(s.sym['espdisk_on'], 1)[0] and [x[0] for x in seen] == ['容量', '名稱', '讀', '寫'] and seen[1][1] == (0, 1, 2, 3) and seen[2][1:] == ((0, 7, 0, s.BUF), S) and seen[3][1:] == ((0, 9, 0, s.BUF), S) and a == b == S, seen); print(end='')
elif what == 'hint':                     # ESP32 沒有韌體時的提示
    k = Kb('feed-absent', disk=False); k.uc.mem_write(0x2000041C, b'\0'); keys = {}
    k.uc.hook_add(k.g['UC_HOOK_CODE'], lambda c, ad, z, _: k.ret(keys.get(tuple(c.reg_read(k.g['UC_ARM_REG_R%d' % i]) for i in range(3)), 0)), begin=0x0803444A, end=0x0803444A)
    keys[(0, 2, 9)] = 0x5221; k.run(8000); a = k.text(); keys[(1, 1, 0)] = 0x7E09; k.run(8000); b = k.text(); keys.clear(); keys[(0, 1, 9)] = 0x7E09; k.run(1000); c = k.text(); keys.clear(); k.run(1000); d = k.text()
    check('前 12 秒只顯示等待，之後換成提示；鍵的位置不同畫面就不同', len({a, b, c, d}) == 4); open('work/espdisk/screens.txt', 'w').write('\n\n'.join((a, b, c, d))); check('沒有當掉', not k.g['resets'] and not k.g['bad'])
elif what == 'screens':
    k = Kb(); T = []; k.run(1200); T.append(k.text()); k.run(4000); T.append(k.text()); copy(k, UF2, stop=20); k.run(50); T.append(k.text()); copy(k, UF2); k.run(50); T.append(k.text()); q = Kb(); q.run(5000); copy(q, open('firmware/nostation_20251117.uf2', 'rb').read()[:S]); q.run(50); T.append(q.text()); open('work/espdisk/screens2.txt', 'w').write('\n\n'.join(T)); check('五種畫面都不同', len(set(T)) == 5)
elif what == 'dry':                      # 試收版：一開機就是 ESP BOOT，只收不寫，30 秒自動返回
    k = Kb('disk-w', disk=False, plugin='_disktrial'); k.run(4000); check('一開機就是 ESP BOOT', k.uc.mem_read(k.sym['espdisk_on'], 1)[0] == 1 and k.state()[0] == 1, k.state()); r = copy(k, UF2); check('整個檔案收完，進度到底', r and k.state()[0] == 3, (r, k.state())); check('完全沒有碰 ESP32', not k.u.resets and k.u.wbeg == 0 and not k.u.cmds, (k.u.resets, k.u.wbeg)); k.run(40000); check('約 33 秒自動回刷機模式', k.g['resets'] == ['看門狗'] and k.reg[0x40002850] == 0x41544B42, k.g['resets'])
elif what == 'stack':                    # 堆疊夠不夠：開機時記憶體塗滿 A5，看最低用到哪裡
    k = Kb(); k.run(5000); copy(k, UF2[:S * 12]); m = bytes(k.uc.mem_read(0x20010000, 0x10000)); end = k.sym['_ebss'] - 0x20010000; low = next(i for i in range(end, 0x10000) if m[i] != 0xA5); check('外掛的資料和堆疊之間還有 %d bytes 沒用過' % (low - end), low - end > 8192, (hex(end), hex(low)))
elif what == 'big':                      # 真正的 0.14.0
    d = 'work/esp32_build/wifi-0.14.0/'; P = M.parts(*(open(d + f, 'rb').read() for f in ('bootloader.bin', 'partition-table.bin', 'app.bin')), open('work/esp32_secret/secret.bin', 'rb').read()); f = M.uf2(P); k = Kb(); k.run(5000); t = k.g['ticks']; r = copy(k, f); check('真正的 0.14.0（%d KB）全部寫對' % (len(f) // 1024), r and right(k.u.flash, P), (r, k.state())); print('      模擬時間 %.0f 秒' % ((k.g['ticks'] - t) / 1000)); k.ok()
elif what in ('tonew', 'toold'):         # 真正的兩個檔案：由裝置上現在的 0.14.0 換成正式版，或換回去；WiFi 設定區放假資料，前後不能變
    def parts(u): return [(int.from_bytes(u[i + 12:i + 16], 'little'), u[i + 32:i + 288]) for i in range(0, len(u), 512)]
    N, O = (open('work/espdisk/' + f, 'rb').read() for f in ('nostation-esp32-0.15.0.uf2', 'rescue-0.14.0.uf2')); src, dst = (O, N) if what == 'tonew' else (N, O); k = Kb(); fl = k.u.flash; k.run(5000)
    for a, d in parts(src): fl[a:a + 256] = d
    keep = rand(0x7000, 11); fl[0x9000:0x10000] = keep; t = k.g['ticks']; r = copy(k, dst); check('%s：%d KB 全部寫對' % (what, len(dst) // 1024), r and right(fl, parts(dst)), (r, k.state())); check('WiFi 設定區沒有變', bytes(fl[0x9000:0x10000]) == keep); print('      模擬時間 %.0f 秒' % ((k.g['ticks'] - t) / 1000)); k.ok()
else: raise SystemExit('不認得')
print('全部通過' if all(out) else '有失敗'); sys.exit(not all(out))
