"""模擬測試「主晶片查詢」試用版，以及正式版外掛在磁碟模式下開機。用法: python tools/test_mcu_probe.py <read|small|noid|return|hang|esc|disk|diskcrash>
模擬不含 bootloader 與真實快閃，測不到「bootloader 肯寫到哪裡」；那只能看實機。"""
import contextlib, hashlib, io, random, struct, sys
sys.path.insert(0, 'tools'); what = sys.argv[1]; sys.stdout.reconfigure(encoding='utf-8')
import make_uf2, mcu_probe as mp
P = 'work/build/nostation_mcuprobe.bin'; out = []
def check(n, ok, i=''): out.append(bool(ok)); print(('通過  ' if ok else '失敗  ') + n, '' if ok else i)
def boot(path, *extra):
    sys.argv = ['emu_boot.py', path, '--ms', '0', '--cyc', '4000', *extra]; g = {'__name__': 'emu', '__file__': 'tools/emu_boot.py'}
    with contextlib.redirect_stdout(io.StringIO()): exec(compile(open('tools/emu_boot.py', encoding='utf-8').read(), 'emu_boot.py', 'exec'), g)
    return g
def probe(size_kb=1024, marks=mp.MARKS, id_ok=True):
    """開機到能回答問題。快閃內容照 UF2 的區塊放（超出容量的不放），bootloader 區放亂數"""
    g = boot(P, '--slice', '3000'); uc, reg = g['uc'], g['reg']; end = 0x08000000 + size_kb * 1024
    for a, d in make_uf2.app(open(P, 'rb').read(), marks):
        if a < end: uc.mem_write(a, d)
    g['bl'] = random.Random(5).randbytes(0x20000); uc.mem_write(0x08000000, g['bl'])
    uc.mem_write(0x1FFF7A10, bytes(range(1, 13))); uc.mem_write(0x1FFF7A22, struct.pack('<H', size_kb)); reg[0xE0042000] = 0x20016413; reg[0xE000ED00] = 0x410FC241; reg[0x40023C14] = 0x0FFFAAED
    g['faults'] = []; g['loud'] = []
    def fault(u, t, ad, n, v, _):                          # 匯流排錯誤：只有設了 FAULTMASK 與 BFHFNMIGN 才會只留旗標；否則實機會進錯誤中斷
        g['faults'].append(ad); (None if u.reg_read(g['UC_ARM_REG_FAULTMASK']) & 1 and reg[0xE000ED14] >> 8 & 1 else g['loud'].append(ad)); reg[0xE000ED28] |= 0x8200
    if end < 0x08100000: uc.hook_add(g['UC_HOOK_MEM_READ'], fault, begin=end, end=0x080FFFFF)
    if not id_ok: uc.hook_add(g['UC_HOOK_MEM_READ'], fault, begin=0x1FFF7A00, end=0x1FFF7A2F)
    sym = {l.split()[2]: int(l.split()[0], 16) for l in open(P[:-4] + '.sym') if len(l.split()) == 3}; ans = []; f = sym['tud_hid_n_report'] & ~1
    def cap(u, ad, s, _): ans.append(bytes(u.mem_read(u.reg_read(g['UC_ARM_REG_R2']), 32))); u.reg_write(g['UC_ARM_REG_R0'], 1); u.reg_write(g['UC_ARM_REG_PC'], u.reg_read(g['UC_ARM_REG_LR']))
    uc.hook_add(g['UC_HOOK_CODE'], cap, begin=f, end=f)
    def raw(pkt):
        ctx = uc.context_save(); ans.clear(); sp = uc.reg_read(g['UC_ARM_REG_SP']) - 0x200 & ~7; uc.mem_write(sp, bytes(pkt).ljust(32, b'\0')); uc.reg_write(g['UC_ARM_REG_SP'], sp - 0x40)
        uc.reg_write(g['UC_ARM_REG_R0'], sp); uc.reg_write(g['UC_ARM_REG_R1'], 32); uc.reg_write(g['UC_ARM_REG_LR'], g['RET'] | 1); uc.emu_start(sym['vial_process_kb'] | 1, g['RET'], count=60000)
        m = uc.reg_read(g['UC_ARM_REG_FAULTMASK']) & 1; uc.context_restore(ctx); g['left'] = m, reg[0xE000ED14] >> 8 & 1; return ans[0] if ans else None
    g['raw'] = raw; g['ask'] = lambda cmd, body=b'': raw(bytes([0xFD, cmd]) + body); g['alive'] = g['run'](3000); return g
def clean(g):
    check('沒有寫快閃（控制暫存器與直接寫入都沒有）', not g['flash_ops'] and not g['romw'], (g['flash_ops'][:3], g['romw'][:3])); check('沒有無效存取、沒有重置', not g['bad'] and not g['resets'], (g['bad'][:3], g['resets']))
    check('A11/A12（接 ESP32）維持輸入', not g['reg'][0x40020000] >> 22 & 15); check('沒有開啟 USB FS（接 ESP32 的那一組）', not g['reg'][0x40023834] >> 7 & 1)
if what == 'read':
    g = probe(); ask = g['ask']; check('正常執行 3 秒', g['alive']); i = mp.info(ask); check('識別碼、容量、保護設定讀得對', (i['idcode'], i['cpuid'], i['optcr'], i['kb']) == (0x20016413, 0x410FC241, 0x0FFFAAED, 1024), i); mp.explain(i)
    check('四個標記都認得', set(mp.check_marks(ask, mp.MARKS).values()) == {'寫進去了'}, mp.check_marks(ask, mp.MARKS)); check('bootloader 區開頭與結尾讀得對', mp.read(ask, 0x08000000, 480) == g['bl'][:480] and mp.read(ask, 0x0801FF00, 256) == g['bl'][-256:])
    check('晶片專屬識別碼讀得到', mp.read(ask, 0x1FFF7A10, 12) == bytes(range(1, 13))); check('快閃最後 24 bytes 讀得到', mp.read(ask, 0x080FFFE8, 24) == b'\xff' * 24)
    R = lambda n, a: ask(0x79, struct.pack('<BBBI', 1, n, 0, a)); bad = [(n, hex(a)) for n, a in ((4, 0x20000000), (4, 0x40023C14), (24, 0x080FFFE9), (4, 0x07FFFFFF), (1, 0x08100000), (4, 0x1FFF79FF), (8, 0x1FFF7A29), (0, 0x08000000), (25, 0x08000000), (255, 0x08000000), (8, 0xFFFFFFF8)) if R(n, a)[2:4] != b'\x55\0']
    check('範圍外、長度不對都拒絕', not bad, bad); check('其他電腦指令都不回應', all(g['raw'](c) is None for c in ([0xFD, 0x40, 1], [0xFD, 0x40, 3], [0xFD, 37], [0xFD, 55], [5, 0, 0, 0, 1], [0xFE, 0], [0x0B], [6], [0xFD, 0x79, 2])))
    s = mp.survey(ask); check('各區概況', s[:8] == '########' and s[8:11] == '###' and s[24] == s[32] == s[40] == '#' and set(s[41:]) == {'.'}, s); clean(g)
    e = probe(marks=()); r = mp.check_marks(e['ask'], mp.MARKS); check('沒放標記時回報空白', set(r.values()) == {'空白（沒有寫）'}, r)
    e['uc'].mem_write(0x08080000, make_uf2.mark(0x08060000)); r = mp.check_marks(e['ask'], (0x08080000,)); check('位址繞回來、寫到別處時認得出來', r[0x08080000] == '是別的位址的標記', r)
elif what == 'small':                                      # 只有 512 KB 的晶片：超出的位址產生匯流排錯誤
    g = probe(512); ask = g['ask']; i = mp.info(ask); r = mp.check_marks(ask, mp.MARKS); check('容量 512 KB', i['kb'] == 512, i); check('範圍內的寫進去了，範圍外的讀不到', r == {0x08060000: '寫進去了', 0x08080000: '讀不到', 0x080A0000: '讀不到', 0x080DFF00: '讀不到'}, r)
    check('真的發生過錯誤，而且都沒有觸發中斷', g['faults'] and not g['loud'], g['loud'][:3]); check('讀完恢復原本的錯誤處理設定', g['left'] == (0, 0), g['left']); check('跨越邊界的讀取也回報讀不到', mp.read(ask, 0x0807FFF0, 24) is None); check('之後照常讀得到', mp.read(ask, 0x08000000, 24) == g['bl'][:24])
    check('概況後半都是讀不到', mp.survey(ask)[32:] == 'x' * 32); g['run'](500); clean(g)
elif what == 'noid':
    g = probe(id_ok=False); i = mp.info(g['ask']); check('容量讀不到時照樣回報其他項目', i['kb'] is None and i['idcode'] == 0x20016413 and not g['loud'], i); mp.explain(i); clean(g)
elif what in ('return', 'hang'):
    g = boot(P, '--slice', '1500', *(['--hang', 'main'] if what == 'hang' else [])); g['run'](40000); check('約 33 秒後自動重置' if what == 'return' else '當掉也會自動重置', g['resets'] == ['看門狗'] and 25000 < g['ticks'] < 40000, (g['resets'], g['ticks'])); check('進 bootloader 的記號還在', g['reg'][0x40002850] == 0x41544B42); check('從來沒有延長看門狗', g['iwdg']['kicks'] == 1, g['iwdg'])
elif what == 'esc':
    g = boot(P, '--hold', '0,0'); g['run'](200); check('開機按住左上鍵立刻要求進 bootloader', g['resets'] and g['reg'][0x40002850] == 0x41544B42 and g['ticks'] < 100, (g['resets'], g['ticks']))
else:                                                      # 正式版外掛：原廠的「Screen DISK」把備份暫存器 1 號設為 1 再重開機
    R = 'work/build/nostation_plugin_status.bin'; b = open(R, 'rb').read(); r = make_uf2.parse(open('work/flash/nostation_status.uf2', 'rb').read()); check('測的就是實機那一份外掛', b''.join(d for _, d in r)[:len(b)] == b, hashlib.sha256(b).hexdigest()[:12])
    BK1, CR, BE = 0x40002854, 0x4000288C, 0x40002890; KEEP = (0x40002850, BK1, CR, BE, 0x40023870)
    def oled(*x):
        sys.argv = ['x', R, *x]; ns = {}; exec(compile(open('tools/emu_oled.py', encoding='utf-8').read().split('if __name__ ==')[0], 'emu_oled', 'exec'), ns); g = ns['g']
        for f in (0x080238E0, 0x0802395C): g['uc'].hook_add(g['UC_HOOK_CODE'], lambda c, ad, s, _: (c.reg_write(g['UC_ARM_REG_R0'], 0), c.reg_write(g['UC_ARM_REG_PC'], c.reg_read(g['UC_ARM_REG_LR']))), begin=f, end=f)      # 沒有 I2C 裝置，感測器立刻返回
        ns['calls'] = [0]; h = {l.split()[2]: int(l.split()[0], 16) for l in open(R[:-4] + '.sym') if len(l.split()) == 3}['screen_hook'] & ~1; g['uc'].hook_add(g['UC_HOOK_CODE'], lambda *_: ns['calls'].__setitem__(0, ns['calls'][0] + 1), begin=h, end=h); return ns, g
    setting = lambda g: int.from_bytes(g['uc'].mem_read(0x20005B2C, 4), 'little')
    if what == 'disk':
        n, g = oled('--usbh', 'feed-ok', '--slice', '3000'); n['run'](4000); check('平常開機：不是磁碟模式', not setting(g) & 2, hex(setting(g))); g['uc'].mem_write(0x2000041C, b'\0'); n['run'](2000); a = g['usbh'].nreq; keep = {k: g['reg'][k] for k in KEEP}; t = g['ticks'] / 1000
        n, g = oled('--usbh', 'feed-ok', '--slice', '3000'); g['reg'].update(keep); g['reg'][BK1] = 1; g['RTC0'] = t + 2; n['run'](4000); u = g['usbh']
        check('記號為 1 開機：進磁碟模式', setting(g) & 2, hex(setting(g))); check('原廠開機時就把記號清掉，再重開機會回平常模式', g['reg'][BK1] == 0, g['reg'][BK1]); g['uc'].mem_write(0x2000041C, b'\0'); g['uc'].mem_write(0x2000041E, b'\1'); c = n['calls'][0]; k = g['iwdg']['kicks']; q = u.nreq; ok = n['run'](45000)
        check('磁碟模式連續跑 45 秒沒有當掉或重置', ok and not g['resets'] and not g['bad'], (g['resets'], g['bad'][:2])); check('外掛的主迴圈入口照常被呼叫', n['calls'][0] - c > 1000, n['calls'][0] - c); check('看門狗有持續延長', g['iwdg']['kicks'] - k > 60, g['iwdg']['kicks'] - k); check('當機計數是 0', g['reg'][CR] == 0x4E530000, hex(g['reg'][CR])); print('      磁碟模式下向 ESP32 要畫面', u.nreq - q, '次；ESP32 端錯誤', u.err[:2] or '無')
    else:                                                  # 磁碟模式與平常模式來回切換，當機計數不可累加
        keep = {}; t = 1000.0; seq = []
        for i in range(6):
            n, g = oled('--slice', '1500'); g['reg'].update(keep); g['RTC0'] = t; g['reg'][BK1] = i % 2; n['run'](6000); seq.append((bool(setting(g) & 2), g['reg'][CR] & 0xFFFF, bool(g['resets']))); keep = {k: g['reg'][k] for k in KEEP}; t += g['ticks'] / 1000 + 3
        check('來回切換 6 次：模式正確、當機計數一直是 0', seq == [(bool(i % 2), 0, False) for i in range(6)], seq)
print('全部通過' if all(out) else '有失敗'); sys.exit(not all(out))
