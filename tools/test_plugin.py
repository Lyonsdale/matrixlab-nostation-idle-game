"""模擬測試原廠外掛。用法: python tools/test_plugin.py <switch|pages|contrast|status|clock|clock-bad|clock-web|clock-sleep|clock-ntp|clock-gone|return|esc|hang|ok|noise|bad|mute|gone|badtime|absent|r-long|r-crash|r-late|r-soft|r-power|r-esc|r-i2c|r-keys|r-remote|r-rgone>"""
import sys; what = sys.argv[1]
def boot(path, *extra): 
    sys.argv = ['x', path, *extra]; ns = {}
    exec(compile(open('tools/emu_oled.py', encoding='utf-8').read().split("if __name__ ==")[0], 'emu_oled', 'exec'), ns); return ns
P = 'work/build/nostation_plugin_trial.bin'; out = []
def check(n, ok, i=''): out.append(ok); print(('通過  ' if ok else '失敗  ') + n, '' if ok else i)
def dr0(v): return v['reg'][0x40002850] == 0x41544B42
if what == 'switch':                    # 我們的頁 -> 原廠頁 -> 我們的頁；原廠頁要與純原廠相同
    a = boot(P); a['run'](3500); a['uc'].mem_write(0x2000041C, b'\0'); a['run'](600); x = a['snap'](); check('沒接 ESP32 時顯示備用畫面', any(x) and not any(x[896:]))
    for m in (3, 2):
        s = boot('work/ns.bin'); s['run'](3500); s['uc'].mem_write(0x2000041C, bytes([m])); s['uc'].mem_write(0x2000041E, b'\1'); s['run'](600)
        a['uc'].mem_write(0x2000041C, bytes([m])); a['uc'].mem_write(0x2000041E, b'\1'); a['run'](600); check('切到第 %d 頁與原廠完全相同，沒有殘影' % (m + 1), a['snap']() == s['snap'](), sum(p != q for p, q in zip(a['snap'](), s['snap']())))
        a['uc'].mem_write(0x2000041C, b'\0'); a['run'](600); y = a['snap'](); a['run'](300); check('切回自訂頁繼續動', any(y) and a['snap']() != y)
    a['uc'].mem_write(0x2000041C, b'\1'); a['uc'].mem_write(0x2000041E, b'\1'); a['run'](600); y = a['snap'](); a['run'](300); check('時間頁也由我們畫（沒接 ESP32 時是備用畫面，會動）', any(y) and not any(y[896:]) and a['snap']() != y)
    s = boot('work/ns.bin'); s['run'](3500); s['uc'].mem_write(0x2000041C, b'\2'); s['uc'].mem_write(0x2000041E, b'\1'); s['run'](600)
    a['uc'].mem_write(0x2000041C, b'\2'); a['uc'].mem_write(0x2000041E, b'\1'); a['run'](600); check('從時間頁切到原廠頁也完全相同，沒有殘影', a['snap']() == s['snap'](), sum(p != q for p, q in zip(a['snap'](), s['snap']())))
    check('沒有重置', not a['g']['resets'], a['g']['resets'])
elif what == 'pages':                   # 自訂圖頁（0）與時間頁（1）都由我們畫；要畫面時帶頁碼，假的 ESP32 給時間頁反白的畫面
    a = boot(P, '--usbh', 'feed-ok', '--slice', '20000'); u = a['g']['usbh']; uc = a['uc']; g = a['g']; f0 = set(u.fr); f1 = {bytes(x ^ 0xFF for x in f) for f in u.fr}
    def ret0(c, ad, s, _): c.reg_write(g['UC_ARM_REG_R0'], 0); c.reg_write(g['UC_ARM_REG_PC'], c.reg_read(g['UC_ARM_REG_LR']))
    for f in (0x080238E0, 0x0802395C): uc.hook_add(g['UC_HOOK_CODE'], ret0, begin=f, end=f)       # 模擬器沒有 I2C 裝置，原廠每圈會等 100 ms，畫面會排隊；讓感測器讀取立即返回才接近實機速度
    def torn(x, fs):                    # 取樣時螢幕正好更新到一半：上半是同一頁的新畫面、下半是同一頁的舊畫面，也算這一頁的
        for f in fs:
            k = next((i for i in range(1024) if x[i] != f[i]), 1024)
            if k and any(x[k:] == o[k:] for o in fs): return True
        return False
    def on(m, ms):                      # 切到第 m 頁跑 ms：回傳（這段期間要畫面時帶的頁碼、每 50 ms 螢幕上是哪一頁的畫面）
        uc.mem_write(0x2000041C, bytes([m])); uc.mem_write(0x2000041E, b'\1'); n = len(u.pages); s = []
        for _ in range(ms // 50): a['run'](50); x = a['snap'](); s.append(0 if x in f0 or torn(x, f0) else 1 if x in f1 or torn(x, f1) else None)
        return u.pages[n:], s
    def once(s, new, old): i = s.index(new) if new in s else len(s); return i < len(s) and all(x == new for x in s[i:]) and new not in s[:i] and all(x == old for x in s[:i])      # 先是 old、換成 new 之後就不再變回去
    on(0, 7000); p, s = on(0, 2000); check('自訂圖頁：要畫面時頁碼是 0，顯示第 0 頁的畫面', len(p) > 3 and set(p) == {0} and set(s) == {0}, (p[:8], s))
    p, s = on(1, 3000); check('切到時間頁：頁碼改成 1', len(p) > 3 and set(p) == {1}, p[:8]); check('時間頁只顯示給時間頁的畫面，路上那張第 0 頁的不會出現', once(s, 1, 0), s)
    n = u.nreq; p, s = on(2, 2500); check('原廠頁：不再要畫面，螢幕上是原廠的內容', u.nreq - n <= 1 and s[-1] is None, (u.nreq - n, s[-3:]))
    p, s = on(1, 3000); check('從原廠頁回到時間頁：頁碼 1，只出現時間頁的畫面', len(p) > 3 and set(p) == {1} and once(s, 1, None), (p[:8], s))
    p, s = on(0, 3000); check('回到自訂圖頁：頁碼 0，換過去後不再出現時間頁的畫面', len(p) > 3 and set(p) == {0} and once(s, 0, 1), (p[:8], s))
    check('沒有不允許的操作、沒有當掉或重置', not u.err and not g['resets'] and not g['bad'], (u.err[:3], g['resets'], g['bad'][:2]))
elif what == 'contrast':                # 螢幕對比：ESP32 用 'B' 指定，外掛經原廠的顯示回呼送 81 xx；離開我們的頁面、失聯或太久沒收到就回原廠的 CF
    a = boot(P, '--usbh', 'feed-ok', '--slice', '20000'); u = a['g']['usbh']; uc = a['uc']; g = a['g']; reg = a['reg']; f0 = set(u.fr); log = []; inner = a['on_spi']
    def spi(c, ad, size, val):
        if not reg[0x40020C14] >> 2 & 1 and not reg[0x40020414] >> 6 & 1: log.append(val & 0xFF)       # 只記命令（DC 低）
        inner(c, ad, size, val)
    g['spi3_hook'] = spi
    def ret0(c, ad, s, _): c.reg_write(g['UC_ARM_REG_R0'], 0); c.reg_write(g['UC_ARM_REG_PC'], c.reg_read(g['UC_ARM_REG_LR']))
    for f in (0x080238E0, 0x0802395C): uc.hook_add(g['UC_HOOK_CODE'], ret0, begin=f, end=f)
    def sent():                         # 到目前為止送過哪些對比值；順便確認沒有送別的設定命令
        out, other, i = [], [], 0
        while i < len(log):
            b = log[i]
            if b == 0x81: out.append(log[i + 1]); i += 2
            elif b in (0x20, 0x8D, 0xA8, 0xD3, 0xD5, 0xD9, 0xDA, 0xDB): other.append(b); i += 2
            else: i += 1 + (b == 0x10 and False)
        return out, other
    def page(m): uc.mem_write(0x2000041C, bytes([m])); uc.mem_write(0x2000041E, b'\1')
    def shown(): x = a['snap'](); return x in f0 or any(x[:k] == f[:k] for f in f0 for k in (128, 256, 512))
    page(0); a['run'](7000); c0, o0 = sent(); n0 = len(u.contrast)
    check('開機後只有原廠初始化送過一次對比 CF', c0 == [0xCF] and len(o0) == 8, (c0, o0))
    check('要畫面時回報目前的對比是 CF', n0 > 3 and set(u.contrast) == {0xCF}, set(u.contrast))
    u.want = 0x40; a['run'](1500); c, o = sent()
    check('ESP32 要 40：螢幕收到一次 81 40，之後不重複送', c == [0xCF, 0x40] and o == o0, c); check('回報變成 40', u.contrast[-1] == 0x40, u.contrast[-3:]); check('畫面照常', shown())
    u.want = 0xFF; a['run'](1500); c, o = sent(); check('ESP32 要 FF：照做（外掛不設上限，由 ESP32 把關）', c == [0xCF, 0x40, 0xFF] and u.contrast[-1] == 0xFF, (c, u.contrast[-3:]))
    u.want = 0x20; a['run'](1500); c, o = sent(); check('再要 20：送 81 20', c[3:] == [0x20] and u.contrast[-1] == 0x20, c)
    page(2); a['run'](1500); c, o = sent(); check('切到原廠頁：先設回 CF', c[4:] == [0xCF], c)
    page(0); a['run'](2500); c, o = sent(); check('切回自訂圖頁：重新套用 20', c[5:] == [0x20] and u.contrast[-1] == 0x20, c)
    u.want = None; a['run'](3500); c, o = sent(); check('ESP32 不再指定：2 秒後回到 CF', c[6:] == [0xCF] and u.contrast[-1] == 0xCF, c)
    u.want = 0x30; a['run'](1500); u.v = 'mute'; a['run'](4000); c, o = sent(); check('ESP32 失聯：備用畫面用 CF', c[7:] == [0x30, 0xCF], c)
    check('整段沒有送過別的螢幕設定命令', o == o0, o); check('沒有不允許的操作、沒有當掉或重置', not u.err and not g['resets'] and not g['bad'], (u.err[:3], g['resets'], g['bad'][:2]))
elif what == 'status':                  # 鍵盤的狀態回報 'S'：開機後第一次帶「剛開機」，電腦睡眠／醒來各報一次，重新連上再報一次（不帶「剛開機」）
    a = boot(P, '--usbh', 'feed-ok', '--slice', '20000'); u = a['g']['usbh']; uc = a['uc']; g = a['g']
    def ret0(c, ad, s, _): c.reg_write(g['UC_ARM_REG_R0'], 0); c.reg_write(g['UC_ARM_REG_PC'], c.reg_read(g['UC_ARM_REG_LR']))
    for f in (0x080238E0, 0x0802395C): uc.hook_add(g['UC_HOOK_CODE'], ret0, begin=f, end=f)
    uc.mem_write(0x2000041C, b'\0'); a['run'](7000); check('連上後回報一次：剛開機、沒在睡', u.states == [2], u.states)
    n = u.nreq; uc.mem_write(0x20000420, b'\1'); a['run'](2000); check('電腦睡眠（原廠關螢幕）：回報睡眠，不帶「剛開機」', u.states == [2, 1], u.states); check('睡眠中不再要畫面', u.nreq - n <= 2, u.nreq - n)
    n = u.nreq; uc.mem_write(0x20000420, b'\0'); uc.mem_write(0x2000041E, b'\1'); a['run'](2000); check('醒來：回報沒在睡', u.states == [2, 1, 0], u.states); check('醒來後繼續要畫面', u.nreq - n > 10, u.nreq - n)
    a['run'](3000); check('狀態沒變就不重複回報', u.states == [2, 1, 0], u.states); check('沒有不允許的操作、沒有當掉或重置', not u.err and not g['resets'] and not g['bad'], (u.err[:3], g['resets'], g['bad'][:2]))
    b = boot(P, '--usbh', 'feed-gone', '--slice', '20000'); v = b['g']['usbh']
    for f in (0x080238E0, 0x0802395C): b['uc'].hook_add(b['g']['UC_HOOK_CODE'], lambda c, ad, s, _, G=b['g']: (c.reg_write(G['UC_ARM_REG_R0'], 0), c.reg_write(G['UC_ARM_REG_PC'], c.reg_read(G['UC_ARM_REG_LR']))), begin=f, end=f)
    b['run'](22000); check('ESP32 離線又回來（主晶片沒重開機）：再報一次目前狀態，不帶「剛開機」', v.states == [2, 0], v.states); check('離線重連沒有錯誤', not v.err and not b['g']['resets'], (v.err[:3], b['g']['resets']))
elif what[:5] == 'clock':                   # 時鐘晶片的時間 'D'：有效才送，剛連上與之後每 10 秒；假的晶片取代原廠的 I2C 讀寫函式
    def dev(mode):
        a = boot(P.replace('_trial', '') if what == 'clock-bad' else P, '--usbh', 'feed-' + mode, '--slice', '20000'); uc = a['uc']; g = a['g']; rtc = dict(r=[0x56, 0x34, 0x12, 0x31, 4, 0x12, 0x26], err=0, reads=0, writes=0); R = lambda n: uc.reg_read(g['UC_ARM_REG_R%d' % n])
        def ret(v): uc.reg_write(g['UC_ARM_REG_R0'], v); uc.reg_write(g['UC_ARM_REG_PC'], uc.reg_read(g['UC_ARM_REG_LR']))
        for f in (0x080238E0, 0x0802395C): uc.hook_add(g['UC_HOOK_CODE'], lambda *_: ret(0), begin=f, end=f)
        def i2c(c, ad, s, _):
            n = int.from_bytes(uc.mem_read(uc.reg_read(g['UC_ARM_REG_SP']), 2), 'little')
            if R(1) & 0xFF != 0xA2 or R(2) & 0xFF != 2: return ret(1)
            if ad == 0x0802749C:
                if n != 7: g['bad'].append(('時鐘讀取長度', n))
                rtc['reads'] += 1
                if rtc['err']: return ret(1)
                uc.mem_write(R(3), bytes(rtc['r']))
            else: rtc['writes'] += 1; rtc['r'] = list(uc.mem_read(R(3), n))
            ret(0)
        for f in (0x0802749C, 0x08027470): uc.hook_add(g['UC_HOOK_CODE'], i2c, begin=f, end=f)
        uc.mem_write(0x20001DE8, (0x20005E00).to_bytes(4, 'little')); return a, g['usbh'], rtc
    def got(u, t): return [x[1:] for x in u.clocks if x[0] >= t]
    a, u, rtc = dev({'clock-ntp': 'ok', 'clock-gone': 'gone'}.get(what, 'nontp')); g = a['g']; uc = a['uc']; run = a['run']; now = lambda: g['ticks']; T0 = (2026, 12, 31, 4, 12, 34, 56)
    if what == 'clock':
     run(7000)
     check('剛連上就送一次時鐘的時間，內容正確', [x[1:] for x in u.clocks] == [T0], u.clocks); t = now(); run(21000); d = [b[0] - a_[0] for a_, b in zip(u.clocks, u.clocks[1:])]; check('之後每 10 秒一次', len(d) == 2 and all(9900 <= x <= 10600 for x in d), d); check('沒有網路時間時不寫時鐘晶片', rtc['writes'] == 0, rtc['writes'])
    if what == 'clock-bad':
     run(6000)
     for name, k, v in (('斷過電（秒的最高位元是 1）', 0, 0xD6), ('年份不合理', 6, 0x00), ('月份不合理', 5, 0x13), ('不是十進位的內容', 1, 0x3A), ('小時不合理', 2, 0x24)):
        old = rtc['r'][k]; rtc['r'][k] = v; n = rtc['reads']; t = now(); run(10400); check('時鐘無效就不送：' + name, not got(u, t) and rtc['reads'] == n + 1, (got(u, t), rtc['reads'] - n)); rtc['r'][k] = old
    if what == 'clock-web':
     run(6000); rtc['err'] = 1; t = now(); run(10400); check('晶片沒回應：不送，畫面照常', not got(u, t) and u.when[-1] > now() - 300, (got(u, t), now() - u.when[-1])); rtc['err'] = 0
     rtc['r'] = [0x05, 0x08, 0xC9, 0xC1, 0, 0x81, 0x27]; t = now(); run(10400); check('中途改了時間：10 秒內送出新的；沒用到的位元不影響，星期日是 7', got(u, t) == [(2027, 1, 1, 7, 9, 8, 5)], got(u, t))
    if what == 'clock-sleep':
     run(6000); uc.mem_write(0x20000420, b'\1'); t = now(); run(12000); check('電腦睡眠時不送', not got(u, t), got(u, t)); uc.mem_write(0x20000420, b'\0'); t = now(); run(700); check('醒來馬上送一次', len(got(u, t)) == 1, got(u, t))
     uc.mem_write(0x2000041C, b'\2'); uc.mem_write(0x2000041E, b'\1'); t = now(); run(10400); check('在原廠頁面時也照樣送', len(got(u, t)) == 1, got(u, t))
    if what == 'clock-ntp': rtc['r'][0] |= 0x80; run(8000); n = len(u.clocks); run(9000); check("網路時間寫進時鐘晶片後，送回來的就是同一個時間（'T' 與 'D' 格式一致）", rtc['writes'] == 1 and n == 0 and [x[1:] for x in u.clocks] == [(2026, 12, 24, 4, 15, 42, 36)], (rtc, u.clocks))
    if what == 'clock-gone': run(8500); n = len(u.clocks); run(11000); check('斷線再連上：馬上再送一次', n == 1 and len(u.clocks) >= 2, (n, u.clocks))
    check('沒有不允許的操作、沒有當掉或重置', not u.err and not g['resets'] and not g['bad'], (u.err[:3], g['resets'], g['bad'][:2]))
elif what in ('return', 'hang'):
    a = boot(P, '--slice', '1500'); g = a['g']
    if what == 'hang': a['uc'].mem_write({l.split()[2]: int(l.split()[0], 16) for l in open(P[:-4] + '.sym') if len(l.split()) == 3}['page0'] & ~1, b'\xfe\xe7'); 
    a['run'](40000); check('約 33 秒後自動重置' if what == 'return' else '外掛當掉也會自動重置', g['resets'] == ['看門狗'], g['resets']); check('進 bootloader 的記號還在', dr0(a)); print('時間', g['ticks'], 'ms')
elif what == 'esc':
    a = boot(P); a['g']['pressed'].add((0, 0)); a['run'](200); check('開機按住 ESC 立刻要求進 bootloader', bool(a['g']['resets']) and dr0(a) and a['g']['ticks'] < 60, (a['g']['resets'], a['g']['ticks']))
    b = boot(P.replace('_trial', '')); b['g']['pressed'].add((0, 0)); b['run'](200); check('正式版也一樣', bool(b['g']['resets']) and dr0(b))
elif what[:2] == 'r-':                  # 正式版
    R = 'work/build/nostation_plugin.bin'; sym = {l.split()[2]: int(l.split()[0], 16) for l in open(R[:-4] + '.sym') if len(l.split()) == 3}
    KEEP = (0x40002850, 0x4000288C, 0x40002890, 0x40023870)
    class Kb:                           # 跨越多次重開機，保留備份暫存器與時鐘
        def __init__(s): s.t = 5000.0; s.keep = {}; s.v = None
        def start(s, power=False):
            s.v = boot(R, '--slice', '1500', *(['--usbh', 'feed-ok'] if what == 'r-long' else [])); s.g = s.v['g']; s.g['RTC0'] = s.t
            if not power: s.g['reg'].update(s.keep)
        def run(s, ms): return s.v['run'](ms)
        def hang(s): f = sym['page0'] & ~1; s.v['uc'].mem_write(f, b'\xfe\xe7'); s.v['uc'].ctl_remove_cache(f & ~0xFFF, (f & ~0xFFF) + 0x1000); s.v['uc'].mem_write(0x2000041C, b'\0')
        def end(s, extra=2): s.keep = {k: s.g['reg'][k] for k in KEEP}; s.t += s.g['ticks'] / 1000 + extra; return s.g['resets'], dr0(s.v), s.g['reg'][0x4000288C] & 0xFFFF
    k = Kb(); k.start(True)
    if what == 'r-keys':
        def quick(v):                   # 模擬器沒有 I2C 裝置，原廠每圈會等 100 ms 逾時；讓兩個感測器讀取立即返回，才接近實機速度
            def ret0(c, ad, s, _): c.reg_write(v['g']['UC_ARM_REG_R0'], 0); c.reg_write(v['g']['UC_ARM_REG_PC'], c.reg_read(v['g']['UC_ARM_REG_LR']))
            for f in (0x080238E0, 0x0802395C): v['uc'].hook_add(v['g']['UC_HOOK_CODE'], ret0, begin=f, end=f)
            return v
        k = Kb(); k.v = quick(boot(R, '--usbh', 'feed-ok', '--slice', '20000')); g = k.g = k.v['g']; u = g['usbh']; P_ = g['pressed']; run = k.v['run']; uc = k.v['uc']
        def rows(*ks): return tuple(sum(1 << c for r, c in ks if r == n) for n in range(3))
        run(5000); check('剛連上時送一次目前狀態（全放開）', u.keys == [(0, 0, 0)], u.keys[:4])
        def do(*ks): P_.clear(); P_.update(ks); run(120); return u.keys[-1]
        every = [(r, c) for r in range(3) for c in range(10) if (r, c) not in ((0, 9), (2, 9))]      # 換頁鍵與 MO(1) 另外測
        bad = [x for x in every if do(x) != rows(x) or do() != (0, 0, 0)]; check('逐鍵按下與放開都正確（28 鍵）', not bad, bad[:5])
        n = len(u.keys); do((0, 0), (1, 3), (2, 7)); check('同時按三鍵', u.keys[-1] == rows((0, 0), (1, 3), (2, 7))); do(); n = len(u.keys); run(600); check('沒有變化就不送', len(u.keys) == n, len(u.keys) - n)
        # 直接改原廠的狀態變數，模擬每圈都變的極快連按；ESP32 同時收不下 60 ms
        seq = []; put = lambda v: uc.mem_write(0x20006C5C, b''.join(x.to_bytes(2, 'little') for x in v)); f = sym['link_keys'] & ~1; feed = []
        uc.hook_add(g['UC_HOOK_CODE'], lambda *_: put(feed.pop(0)) if feed else None, begin=f, end=f)
        want = [rows((1, i % 10)) if i % 2 else (0, 0, 0) for i in range(1, 13)]; n = len(u.keys); feed += want; run(400); check('每圈都變的 6 次快速按放，一個都不漏', u.keys[n:n + 12] == want, (len(u.keys) - n, u.keys[n:n + 4]))
        n = len(u.keys); u.busy_until = g['ticks'] + 60; feed += [rows((0, 1)), rows((0, 1), (1, 2)), rows((1, 2)), (0, 0, 0)]; run(500); check('ESP32 忙碌時先排隊，之後依序補送', u.keys[n:n + 4] == [rows((0, 1)), rows((0, 1), (1, 2)), rows((1, 2)), (0, 0, 0)] and u.keys[-1] == (0, 0, 0), u.keys[n:n + 6])
        n = len(u.keys); u.busy_until = g['ticks'] + 400; feed += [rows((1, i % 10)) for i in range(40)] + [rows((2, 2)), (0, 0, 0)]; run(1500); check('佇列爆滿時最後狀態仍正確，沒有鍵卡住', u.keys[-1] == (0, 0, 0) and len(u.keys) - n <= 20, (u.keys[-1], len(u.keys) - n))
        x = u.nreq; run(1000); check('按鍵不影響要畫面', u.nreq > x + 3, u.nreq - x); check('沒有不允許的操作', not u.err, u.err[:3]); check('沒有重置', not g['resets'])
        uc.mem_write(0x2000041C, b'\2'); n = len(u.keys); do((1, 1)); check('在原廠頁面時按鍵照樣送', u.keys[-1] == rows((1, 1)), u.keys[n:]); do()
        k.v = quick(boot(R, '--usbh', 'feed-gone', '--slice', '20000')); g = k.v['g']; u = g['usbh']; k.v['run'](8000); g['pressed'].add((1, 4)); k.v['run'](500); a1 = u.keys[-1]; k.v['run'](1500); g['pressed'].clear(); k.v['run'](500); n = len(u.keys); k.v['run'](6000)
        check('斷線期間放開按鍵，重連後會更正', a1 == rows((1, 4)) and u.keys[-1] == (0, 0, 0) and len(u.keys) > n, (a1, u.keys[-3:]))
    if what in ('r-remote', 'r-rgone'):              # ESP32 按鍵（'P'），含換層與進刷機模式
        import re; pkt = None
        def new(mode='feed-ok', host=True):
            v = boot(R, '--usbh', mode, '--slice', '20000'); g = v['g']; uc = v['uc']; A = g['UC_HOOK_CODE']
            def ret0(c, ad, s, _): c.reg_write(g['UC_ARM_REG_R0'], 0); c.reg_write(g['UC_ARM_REG_PC'], c.reg_read(g['UC_ARM_REG_LR']))
            for f in (0x080238E0, 0x0802395C): uc.hook_add(A, ret0, begin=f, end=f)
            v['rep'] = []; v['ev'] = []; v['host'] = host
            def rep(c, ad, s, _):          # usb_send_report(類型, 資料, 長度)：原廠真正要送給電腦的內容
                n = c.reg_read(g['UC_ARM_REG_R2']); v['rep'].append((g['ticks'], c.reg_read(g['UC_ARM_REG_R0']), bytes(c.mem_read(c.reg_read(g['UC_ARM_REG_R1']), n))))
            uc.hook_add(A, rep, begin=0x0802B230, end=0x0802B230)
            for f, k in ((0x0803179E, 'v'), (0x0803183C, '^')): uc.hook_add(A, lambda c, ad, s, k: v['ev'].append((k, c.reg_read(g['UC_ARM_REG_R0']) & 255)), k, begin=f, end=f)
            def drain(c, ad, s, _):        # 模擬器沒有電腦：由這裡代替電腦把佇列收走；host=False 代表電腦睡著不收
                if v['host']: c.mem_write(0x20005B78, bytes(c.mem_read(0x20005B74, 4)))
                else: v['used'] = max(v.get('used', 0), (int.from_bytes(c.mem_read(0x20005B74, 4), 'little') - int.from_bytes(c.mem_read(0x20005B78, 4), 'little')) % 2048)
            uc.hook_add(A, drain, begin=0x080223D0, end=0x080223D0); v['run'](5000); return v
        v = new('feed-gone' if what == 'r-rgone' else 'feed-ok'); g = v['g']; u = g['usbh']; mk = g['pkt'] if 'pkt' in g else __import__('emu_usbh').pkt; seq = [0]
        def P(mods=0, *k, s=None, v_=None):
            if s is None: seq[0] = (seq[0] + 1) & 255; s = seq[0]
            (v_ or v)['g']['usbh'].out(mk('P', bytes((s, mods)) + b''.join(x.to_bytes(2, 'little') for x in (*k, *[0] * (6 - len(k))))))
        def E(): e = v['ev'][:]; v['ev'].clear(); return e
        if what == 'r-remote':
            E(); P(0, 0x4E); v['run'](60); a1 = E(); P(); v['run'](60); a2 = E(); check('翻頁鍵 PageDown 按下與放開', a1 == [('v', 0x4E)] and a2 == [('^', 0x4E)], (a1, a2))
            r = u.replies[-1]; check('有回覆，序號與空位正確', r[1:] == (2, seq[0], 16), r)
            P(0x05, 0x4C); v['run'](60); P(); v['run'](60); e = E(); check('Ctrl+Alt+Del：修飾鍵先按後放', e == [('v', 0xE0), ('v', 0xE2), ('v', 0x4C), ('^', 0x4C), ('^', 0xE0), ('^', 0xE2)], e)
            v['rep'].clear(); P(0x02, 0x04); v['run'](60); P(); v['run'](60); d = [x[2] for x in v['rep']]; E(); check('原廠真的送出 Shift+A，最後全部放開', any(x[0] == 2 and any(x[1:]) for x in d) and not any(d[-1]), [x.hex(' ') for x in d])
            v['rep'].clear(); P(0, 0xA9); v['run'](60); P(); v['run'](60); d = [(t, x.hex()) for _, t, x in v['rep']]; E(); check('音量加：送出媒體鍵 E9 再歸零', [x for _, x in d] == ['e900', '0000'], d)
            v['rep'].clear(); P(0, 0xA7); v['run'](60); P(); v['run'](60); d = [(t, x.hex()) for _, t, x in v['rep']]; E(); check('喚醒鍵 A7：送出系統鍵再歸零', len(d) == 2 and d[0][1] == '8300' and d[1][1] == '0000', d)
            bad = []
            for c in [*range(4, 0xC3), *range(0xCD, 0xE0)]:
                P(0, c); P(); v['run'](24); e = E(); bad += [] if e == [('v', c), ('^', c)] else [(hex(c), e)]
            check('全部 %d 種鍵碼都能按下與放開' % (0xC3 - 4 + 0xE0 - 0xCD), not bad, bad[:3])
            P(0, 4, 4, 5); v['run'](60); P(0, 5); v['run'](60); P(0, 5, 6); v['run'](60); P(); v['run'](60); e = E(); check('多鍵重疊按放，重複的只算一次', e == [('v', 4), ('v', 5), ('^', 4), ('v', 6), ('^', 5), ('^', 6)], e)
            text = [4 + i * 7 % 26 for i in range(60)]; i = 0; t0 = g['ticks']; n = 0; st = [x for k in text for x in ((0, k), (0,))]; sent = 0
            base = seq[0]                     # 依回覆的序號與空位送字，不漏也不重複
            while i < len(st) and g['ticks'] - t0 < 8000:
                got = (u.replies[-1][2] - base) & 255; i = got if got <= len(st) else i
                for j in range(i, min(len(st), i + 8)): P(*st[j], s=(base + 1 + j) & 255)
                v['run'](40)
            seq[0] = base + len(st) & 255; v['run'](200); e = [k for a_, k in E() if a_ == 'v']; check('連續打 60 個字，不漏不重複、順序正確（%d ms）' % (g['ticks'] - t0), e == text, (len(e), e[:8], text[:8]))
            P(0x01, 0x04); s0 = seq[0]
            for _ in range(8): v['run'](300); P(0x01, 0x04, s=s0)
            e = E(); check('持續重送時一直按住，不重複觸發', e == [('v', 0xE0), ('v', 4)], e); v['run'](1300); e = E(); check('ESP32 停止回報 1 秒後自動放開', e == [('^', 4), ('^', 0xE0)], e)
            n = len(u.keys); P(0, 0x04); v['run'](60); P(); v['run'](60); E(); check('遙控的按鍵不會回傳成實體按鍵', len(u.keys) == n)
            g['pressed'].add((1, 1)); v['run'](150); P(0, 0x4E); v['run'](60); P(); v['run'](60); e = E(); check('實體鍵按住時遙控照常，實體鍵不受影響', ('v', 0x4E) in e and ('^', 0x4E) in e and ('^', 0x3E) not in e, e); g['pressed'].clear(); v['run'](150); E()
            x = u.nreq; v['run'](1000); check('畫面照常更新', u.nreq > x + 15, u.nreq - x); check('沒有重置，也沒有不允許的操作', not g['resets'] and not u.err, (g['resets'], u.err[:3]))
            # 電腦睡著不收：不可塞爆原廠佇列；醒來後不補打
            v['host'] = False
            for i in range(400): P(0, 4 + i % 26); P(); v['run'](10)
            check('電腦不收時，原廠佇列最多用到 %d／2048，沒有溢位' % v['used'], 0 < v['used'] < 1400, v['used']); v['run'](2500); v['ev'].clear(); v['host'] = True; v['run'](500); e = E(); check('電腦恢復後不會補打排隊的字', not [x for x in e if x[0] == 'v'], e[:4])
            P(0, 0x28); v['run'](60); P(); v['run'](60); e = E(); check('恢復後照常可用', e == [('v', 0x28), ('^', 0x28)], e)
            v['rep'].clear(); P(0, 0x0106); v['run'](60); P(); v['run'](60); d = [x[2] for x in v['rep'] if x[1] in (0, 1, 5, 6)]; E(); check('組合鍵碼 Ctrl+C（0106）', any(x[0] == 1 and any(x[1:]) for x in d) and not any(d[-1]), [x.hex(' ') for x in d])
            P(0, 0x5221); v['run'](100); lay = 0; v['rep'].clear(); g['pressed'].add((0, 1)); v['run'](150); held = len(v['rep']); g['pressed'].clear(); v['run'](150); P(); v['run'](100); v['rep'].clear(); g['pressed'].add((0, 1)); v['run'](150); free = len(v['rep']); g['pressed'].clear(); v['run'](150); E()
            check('換層鍵 MO(1)：按住時實體鍵走第二層，放開後恢復', held == 0 and free > 0, (held, free))
            check('到這裡都沒有重置', not g['resets'], g['resets']); P(0, 0x7C00); v['run'](60); P(); v['run'](1500); check('鍵碼 7C00 進刷機模式', bool(g['resets']) and dr0(v), (g['resets'], dr0(v)))
        else:
            v['run'](3700); seq[0] = 0
            while v['g']['ticks'] < 8950: P(0, 0x04, s=9); v['run'](100)
            v['ev'].clear(); v['run'](600); e = E(); check('按住時斷線：放開', e == [('^', 4)], e); v['run'](6000); P(0, 0x05, s=9); v['run'](100); P(); v['run'](100); e = E(); check('重連後同序號也能用', e == [('v', 5), ('^', 5)], e)
    if what == 'r-i2c':
        i = k.g['i2c']; k.run(300); check('線路正常時不送時脈', not i.get('clk') and not i.get('pushpull'), i); m0 = [k.g['reg'][x] for x in (0x40020400, 0x40020404, 0x4002040C)]
        for n in (1, 5, 9):
            k.start(True); i = k.g['i2c']; i['stuck'] = n; k.run(300); check('SDA 被拉住：第 %d 個時脈後放開並送停止訊號' % n, i['clk'] == n + 1 and i.get('stop') and not i.get('pushpull'), i)
        k.start(True); i = k.g['i2c']; i['stuck'] = 999; ok = k.run(3000); check('一直放不開也會繼續開機', ok and i['clk'] < 25, i)
    if what == 'r-long':
        ok = k.run(150000); u = k.g['usbh']; check('連續 150 秒沒有重置', ok and not k.g['resets'], k.g['resets']); check('沒有留下進 bootloader 的記號', not dr0(k.v)); check('當掉次數為 0', k.g['reg'][0x4000288C] == 0x4E530000, hex(k.g['reg'][0x4000288C]))
        n = u.nreq; k.run(3000); check('仍持續向 ESP32 要畫面', u.nreq > n + 5, (n, u.nreq)); check('沒有不允許的操作', not u.err, u.err[:2]); print('要了', u.nreq, '張')
    if what == 'r-crash':               # 外掛每次開機都當掉：前 3 次重開機，之後停用外掛，照原廠運作
        def stuck():                    # 讓外掛的連線程式永遠卡住
            f = sym['link_task'] & ~1; k.v['uc'].mem_write(f, b'\xfe\xe7'); k.v['uc'].mem_write(0x2000041C, b'\0')
        for i in range(1, 4):
            stuck(); k.run(60000); rs, m, n = k.end(); check('第 %d 次當掉：看門狗重開機，不進刷機模式' % i, rs == ['看門狗'] and not m, (rs, m, n)); k.start()
        stuck(); hits = []; rep = []; uc = k.v['uc']; H = k.g['UC_HOOK_CODE']; rr = k.g['UC_ARM_REG_R0']
        uc.hook_add(H, lambda *_: hits.append(1), begin=sym['link_task'] & ~1, end=sym['link_task'] & ~1); uc.hook_add(H, lambda c, ad, s, _: rep.append(c.reg_read(rr)), begin=0x0802B230, end=0x0802B230)
        uc.mem_write(0x2000041C, b'\0'); ok = k.run(8000); check('連續 3 次後停用外掛，正常執行', ok and not hits and not k.g['resets'] and not dr0(k.v), (hits[:1], k.g['resets'], dr0(k.v)))
        s = boot('work/ns.bin', '--slice', '1500'); s['uc'].mem_write(0x2000041C, b'\0'); s['run'](8000); check('畫面與純原廠相同', k.v['snap']() == s['snap'](), sum(p != q for p, q in zip(k.v['snap'](), s['snap']())))
        h1 = []; uc.hook_add(H, lambda *_: h1.append(1), begin=0x08022D24, end=0x08022D24); uc.mem_write(0x2000041C, b'\1'); uc.mem_write(0x2000041E, b'\1'); k.run(1500); check('停用外掛時，時間頁由原廠自己畫', bool(h1) and not hits and not k.g['resets'], (len(h1), hits[:1])); uc.mem_write(0x2000041C, b'\0')
        rep.clear(); k.g['pressed'].add((0, 1)); k.run(600); k.g['pressed'].clear(); k.run(600); check('停用外掛時照常打字', len(rep) >= 2, rep)
        ok = k.run(58000); rs, m, n = k.end(); check('持續運作 60 秒以上，次數歸零', ok and not rs and not m and n == 0, (rs, m, n))
        k.start(); hits = []; k.v['uc'].hook_add(k.g['UC_HOOK_CODE'], lambda *_: hits.append(1), begin=sym['link_task'] & ~1, end=sym['link_task'] & ~1); k.run(6000); check('下次開機重新啟用外掛', bool(hits) and not k.g['resets'])
    if what == 'r-late':                # 穩定後才當掉一次：重開機後恢復正常，計數歸零
        k.run(70000); k.hang(); k.run(60000); rs, m, n = k.end(); check('穩定運作後當掉也會重開機', rs == ['看門狗'] and not m, (rs, m)); k.start(); ok = k.run(5000); check('重開後正常執行', ok); check('記錄 1 次', k.g['reg'][0x4000288C] & 0xFFFF == 1); k.run(62000); check('再穩定 60 秒後歸零', k.g['reg'][0x4000288C] & 0xFFFF == 0)
    if what == 'r-soft':
        for i in range(6): k.run(4000); k.end(); k.start()
        ok = k.run(3000); check('6 次快速重開機不算當掉', ok and not dr0(k.v) and k.g['reg'][0x4000288C] & 0xFFFF == 0, k.g['reg'][0x4000288C])
    if what == 'r-power':
        k.run(5000); k.hang(); k.run(60000); k.end(); k.start(True); ok = k.run(3000); check('拔插電源後從頭計算', ok and k.g['reg'][0x4000288C] & 0xFFFF == 0)
    if what == 'r-esc':
        k.run(5000); k.end(); k.start(); k.g['pressed'].add((0, 0)); k.run(200); rs, m, n = k.end(); check('按住 ESC 開機立刻進 bootloader', bool(rs) and m, (rs, m))
        k.start(True); k.g['reg'][0x4000288C] = 0x4E530002; k.g['reg'][0x40002890] = 4960; k.g['pressed'].add((0, 0)); k.run(200); check('當掉途中按住 ESC 也有效', dr0(k.v))
        for name, v in (('純原廠', boot('work/ns.bin', '--slice', '20000')), ('正式版', boot(R, '--slice', '20000'))):
            g = v['g']; v['run'](6000); g['pressed'].add((2, 9)); v['run'](500); g['pressed'].add((0, 0)); v['run'](1500); check(name + '：右下鍵＋ESC 進 bootloader', bool(g['resets']) and dr0(v), (g['resets'], dr0(v)))
else:                                   # 與假的 ESP32 連線；what 對應 emu_usbh.Feed 的情境
    a = boot(P, '--usbh', 'feed-' + what, '--slice', '4000'); u = a['g']['usbh']; shown = []; rtc = []; uc = a['uc']; g = a['g']
    uc.hook_add(g['UC_HOOK_CODE'], lambda c, ad, s, _: rtc.append(bytes(c.mem_read(c.reg_read(g['UC_ARM_REG_R0']), 10))), begin=0x08023F84, end=0x08023F84)
    snaps = []; uc.hook_add(g['UC_HOOK_CODE'], lambda c, ad, s, _: c.mem_write(0x20001DE0, bytes((56, 24))) if g['ticks'] > 7000 else None, begin=0x080223D0, end=0x080223D0)      # 7 秒後感測器有讀數
    for t in range(170 if what == 'gone' else 110):
        a['uc'].mem_write(0x2000041C, b'\0'); ok = a['run'](100); snaps.append((g['ticks'], a['snap']()))
        if not ok: break
    known = set(u.fr); live = [s in known for _, s in snaps]; late = [l for (t, _), l in zip(snaps, live) if t > 6500]
    print('要求 %d 次；螢幕資料 %d bytes；取樣 %d 次中 %d 次為 ESP32 的畫面' % (u.nreq, a['oled'].n, len(snaps), sum(live)))
    check('沒有不允許的操作', not u.err, u.err[:3]); check('沒有當掉或重置', not g['resets'] and not g['bad'], (g['resets'], g['bad'][:2]))
    if what in ('ok', 'noise', 'bad', 'badtime'):
        check('連上後顯示 ESP32 的畫面', sum(late) > .8 * len(late), sum(late)); check('畫面持續更新', len({s for (t, s), l in zip(snaps, live) if l}) > 5)
    if what == 'bad':
        def half(k):                    # 取樣時螢幕正好更新到一半：上半是一張好的畫面、下半是前一次顯示的那張好的畫面，不算壞畫面
            x = snaps[k][1]; old = next((snaps[j][1] for j in range(k - 1, -1, -1) if live[j]), None); m = max(next((i for i in range(1024) if x[i] != f[i]), 1024) for f in known)
            return old is not None and m and x[m // 128 * 128 + 128:] == old[m // 128 * 128 + 128:] and all(x[i] == old[i] or any(x[:i + 1] == f[:i + 1] for f in known) for i in range(m, 1024)) and next((snaps[j][1] for j in range(k + 1, len(snaps))), x)[:m] == x[:m]
        torn = [snaps[k][0] for k in range(len(snaps)) if snaps[k][0] > 7500 and not live[k] and half(k)]
        check('壞掉的畫面沒有顯示（送出 %d 張壞的；取樣剛好在更新途中 %d 次）' % (u.nbad, len(torn)), u.nbad > 3 and len(torn) < 4 and all(live[k] or half(k) for k in range(len(snaps)) if snaps[k][0] > 7500))
    if what in ('ok', 'noise', 'bad', 'gone'): check('時間交給原廠設定，且只設定一次', len(rtc) == 1 and rtc[0] == bytes((0xFD, 0x37, 0x07, 0xEA, 12, 24, 4, 15, 42, 36)), [x.hex(' ') for x in rtc])
    if what in ('badtime', 'mute', 'absent'): check('沒有設定時間', not rtc)
    if what in ('mute', 'absent'): check('顯示備用畫面', any(snaps[-1][1]) and not any(live)); check('備用畫面會動', len({s for _, s in snaps[-8:]}) > 1)
    if what == 'gone':
        mid = [l for (t, _), l in zip(snaps, live) if 11500 < t < 12900]; end = [l for (t, _), l in zip(snaps, live) if t > 15500]
        check('離線後換成備用畫面', mid and not any(mid), mid); check('恢復後自動接回', sum(end) > .7 * len(end), (sum(end), len(end)))
    if what == 'ok': check('溫濕度：讀到前為未知，之後為 24 度 56%', u.climate == {(255, 255), (24, 56)}, u.climate)
    print('要求間隔 %.0f ms' % ((u.when[-1] - u.when[0]) / max(1, len(u.when) - 1)) if u.when else '')
sys.exit(not all(out))
