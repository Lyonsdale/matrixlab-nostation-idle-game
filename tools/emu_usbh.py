"""emu_boot.py 用：假的 USB FS 主機核心與裝置（0x50000000）。只實作 usb_ident.c 會用到的部分。
模式: esp=ESP32-C3 內建 USB, mps8=封包 8 bytes 的裝置, nostr=字串一律拒絕, nak=先忙碌幾次再回應,
      dead=有上拉但不回應, noena=有上拉但重置後不啟用, low=低速裝置, none=沒接東西, nohost=核心始終進不了主機模式
      log-*=完整的 ESP32-C3 USB 序列埠（esp_link.c 用），見 Link；rom-*=下載模式（esp_query.c 用），見 Rom
"""
B = 0x50000000
HPRT, HCCHAR, HCINT, HCTSIZ = B + 0x440, B + 0x500, B + 0x508, B + 0x510
def sdesc(t): b = t.encode('utf-16-le'); return bytes([len(b) + 2, 3]) + b

class Host:
    def __init__(s, mode, reg, now=lambda: 0):
        s.mode, s.reg, s.mps, s.now = mode, reg, 8 if mode == 'mps8' else 64, now
        s.t_rst = s.t_fh = None                             # 核心重置、設定強制主機模式的時間（ms）
        s.rx = []; s.fifo = []; s.req = []; s.err = []; s.pend = None; s.data = b''; s.tog = 0; s.naks = 0; s.resets = 0; s.cur = b''; s.popped = None
        s.desc = {0x0100: bytes([18, 1, 0, 2, 0xEF, 2, 1, s.mps, 0x3A, 0x30, 1, 0x10, 1, 1, 1, 2, 3, 1]), 0x0301: sdesc('Espressif'), 0x0302: sdesc('USB JTAG/serial debug unit')}
        reg[HPRT] = 0; reg[B + 0x10] = 1 << 31
    def ready(s):                                           # 時脈、PHY、主機模式、腳位都要設對
        g = s.reg; m = g[0x40020000]; af = g[0x40020024]
        return bool(s.host() and g[0x40023834] >> 7 & 1 and g[B + 0x38] >> 16 & 1 and g[B + 0xC] >> 29 & 1 and g[B + 0xC] >> 6 & 1
                    and m >> 22 & 15 == 0b1010 and af >> 12 & 0xFF == 0xAA)
    def host(s): return s.mode != 'nohost' and s.t_fh is not None and s.now() - s.t_fh >= 25
    def there(s): return s.mode != 'none' and s.ready() and s.reg[HPRT] >> 12 & 1
    def read(s, ad):
        g = s.reg
        if ad == HPRT:
            v = g[ad] & ~0xC03
            if s.there(): v |= 1 | (1 << 11 if s.mode == 'low' else 1 << 10)
            return v
        if ad == B + 0x14: return s.host() | (1 << 4 if s.rx else 0)      # GINTSTS
        if ad == B + 0x20:                                                              # GRXSTSP
            if not s.rx: s.err.append('空的 RX 仍取出'); return 0
            st, d = s.rx.pop(0); s.cur = d
            if st == 3: g[HCINT] |= 0x21; 
            if st == 7: g[HCINT] |= 2; g[HCCHAR] &= ~(3 << 30)
            return len(d) << 4 | st << 17
        if ad == B + 0x1000:
            w = int.from_bytes(s.cur[:4].ljust(4, b'\0'), 'little'); s.cur = s.cur[4:]; return w
        return None
    def write(s, ad, v):                                    # 回傳 True 表示已處理
        g = s.reg
        if ad == B + 0x10 and v & 1: s.t_rst = s.now(); s.t_fh = None; g[B + 0xC] = 0x1440
        if ad == B + 0xC:                                   # 剛重置完的寫入會被忽略（依極海驅動需等 50 ms 推定）
            if s.t_rst is not None and s.now() - s.t_rst < 20: s.err.append('核心重置後太早設定 GUSBCFG'); return True
            if v >> 29 & 1 and not g[ad] >> 29 & 1: s.t_fh = s.now()
            if not v >> 29 & 1: s.t_fh = None
        if ad == B + 0x10: g[ad] = 1 << 31; return True     # 重置與清空都立即完成
        if ad == HPRT:
            old = g[ad]; new = old & 0x2E & ~(v & 0x2A)
            if v & 4 and old & 4: new &= ~4                 # 寫 1 關閉埠
            elif old & 4: new |= 4
            new |= v & (1 << 12 | 1 << 8)
            if old >> 8 & 1 and not v >> 8 & 1 and s.there():
                s.resets += 1; s.tog = 0
                if s.mode != 'noena': new |= 0xC | (2 if s.mode == 'low' else 1) << 17
            elif old & 4: new |= old & 3 << 17
            g[ad] = new; return True
        if ad == HCINT: g[ad] &= ~v; return True
        if ad == B + 0x404 and not g[HPRT] & 4: s.err.append('埠啟用前設定 HFIR'); return True
        if ad == B + 0x1000: s.fifo.append(v); s.try_out(); return True
        if ad == HCCHAR:
            old = g[ad]; g[ad] = v
            if v >> 30 & 1 and v >> 31:                     # 停止通道
                if v >> 15 & 1: s.rx = [x for x in s.rx if x[0] != 3] + s.on_halt() + [(7, b'')]
                else: g[HCINT] |= 2; g[ad] &= ~(3 << 30)
                s.pend = None
            elif v >> 31 and not old >> 31:
                if not (g[HPRT] & 4 and s.there()): s.err.append('埠未啟用就傳輸'); return True
                if g[B + 0x404] != 48000 or g[B + 0x400] & 3 != 1: s.err.append('幀間隔或時脈未設定')
                s.check(v)
                s.pend = v; s.fifo = []
                if v >> 15 & 1: s.do_in()
                else: s.try_out()
            return True
        return False
    def on_halt(s): return []
    def check(s, v):
        if v >> 22 & 0x7F or v >> 11 & 15 or v >> 18 & 3: s.err.append('位址/端點/類型不是 0')
    def fail(s): s.reg[HCINT] |= 0x82; s.reg[HCCHAR] &= ~(3 << 30); s.pend = None
    def try_out(s):
        if s.pend is None or s.pend >> 15 & 1: return
        t = s.reg[HCTSIZ]; n = t & 0x7FFFF; pid = t >> 29 & 3
        if len(s.fifo) * 4 < n: return
        if s.mode == 'dead': return s.fail()
        d = b''.join(x.to_bytes(4, 'little') for x in s.fifo)[:n]; s.fifo = []
        if pid == 3:
            s.req.append(d.hex(' ')); val = d[2] | d[3] << 8
            if d[:2] != b'\x80\x06': s.err.append('不是 GET_DESCRIPTOR: ' + d.hex())
            s.data = s.desc.get(val); s.tog = 2; s.naks = 3 if s.mode == 'nak' else 0
            if s.mode == 'nostr' and d[3] == 3: s.data = None
            if s.data is not None: s.data = s.data[:d[6] | d[7] << 8]
        elif n or pid != 2: s.err.append('狀態階段格式錯誤')
        s.reg[HCINT] |= 0x21; s.pend = None
    def do_in(s):
        if s.mode == 'dead': return s.fail()
        if s.data is None: s.reg[HCINT] |= 8; return
        if s.naks: s.naks -= 1; s.reg[HCINT] |= 0x10; return
        pid = s.reg[HCTSIZ] >> 29 & 3
        if pid != s.tog: s.err.append('資料切換位元錯誤')
        s.tog ^= 2; d, s.data = s.data[:s.mps], s.data[s.mps:]
        s.rx += [(2, d), (3, b'')]


CFG = bytes.fromhex('09026200030100c032' '080b000202020000' '090400000102020000' '0524001001' '04240202' '0524060001' '0524010001' '07058203400001'
                    '09040100020a000000' '07050102400001' '07058102400001' '0904020002ffff0100' '07050202400001' '07058302400001')
ROM = b'ESP-ROM:esp32c3-api1-20210207\r\nBuild:Feb  7 2021\r\nrst:0x15 (USB_UART_CHIP_RESET),boot:0xc (SPI_FAST_FLASH_BOOT)\r\n'
APP = (b'I (24) boot: ESP-IDF v5.0 2nd stage bootloader\r\nI (45) boot: Partition Table:\r\n' +
       b''.join(b'I (%d) boot: %2d line %d ........................................\r\n' % (50 + i, i, i) for i in range(60)) +
       b'I (300) app_init: Project name:     esp-at(FAKE)\r\nI (301) app_init: App version:      v3.2.0.0(FAKE)\r\nready\r\n')

class Link(Host):
    """log-at=有 AT 韌體, log-blank=空白快閃, log-silent=什麼都不說, log-reenum=重開機時離線再上線, log-spont=平常就會說話,
    log-flaky=前兩次連線失敗, log-toggle=重開機後切換位元歸零, log-other=不是樂鑫的裝置"""
    def __init__(s, mode, reg, now):
        super().__init__('esp', reg, now); s.v = mode[4:]
        s.addr = s.cfg = 0; s.newaddr = None; s.q = []; s.btog = 0; s.line = 0; s.gone = 0; s.boots = 0; s.fails = 2 if s.v == 'flaky' else 0
        s.sent = b''; s.npk = 0; s.late = None; s.inrst = False; s.desc[0x0200] = CFG
        if s.v == 'other': s.desc[0x0100] = s.desc[0x0100][:8] + b'\x34\x12' + s.desc[0x0100][10:]
        if s.v == 'toggle': s.q = [(3000, b'hello\r\n')]                 # 重開機前先有奇數個封包
        if s.v == 'spont': s.q = [(3000 + 200 * i, b'I (%d) app: alive %d\r\n' % (i, i)) for i in range(60)]
    def there(s):
        if s.gone and s.now() < s.gone:
            s.reg[HPRT] &= ~4; return False
        s.gone = 0; return super().there()
    def write(s, ad, v):
        n = s.resets; h = super().write(ad, v)
        if s.resets != n:
            s.addr = s.cfg = 0; s.data = b''
            if s.fails: s.fails -= 1; s.reg[HPRT] &= ~0xC
        return h
    def boot(s):
        s.boots += 1; t = s.now() + 20
        if s.v == 'toggle': s.btog = 0
        out = {'silent': b'', 'blank': ROM + b'invalid header: 0xffffffff\r\n' * 40}.get(s.v, ROM + APP)
        s.q += [(t + i // 256, out[i:i + 64]) for i in range(0, len(out), 64)]
    def check(s, v):
        ep, ty, ad = v >> 11 & 15, v >> 18 & 3, v >> 22 & 0x7F
        if ad != s.addr: s.err.append('位址錯誤 %d/%d' % (ad, s.addr))
        if (ep, ty) not in ((0, 0), (1, 2)) or ep and not v >> 15 & 1: s.err.append('對端點 %d 類型 %d 做了不允許的傳輸' % (ep, ty))
        if ep and not s.cfg: s.err.append('尚未啟用就讀資料')
    def try_out(s):
        if s.pend is None or s.pend >> 15 & 1: return
        t = s.reg[HCTSIZ]; n = t & 0x7FFFF
        if len(s.fifo) * 4 < n: return
        if t >> 29 & 3 != 3: return super().try_out()
        d = b''.join(x.to_bytes(4, 'little') for x in s.fifo)[:n]; s.fifo = []
        s.req.append(d.hex(' ')); val = d[2] | d[3] << 8; s.tog = 2; s.data = b''
        if d[:2] == b'\x80\x06': s.data = s.desc.get(val); s.data = s.data and s.data[:d[6] | d[7] << 8]
        elif d[:2] == b'\x00\x05': s.newaddr = val
        elif d[:2] == b'\x00\x09': s.cfg = val; s.btog = 0
        elif d[:2] == b'\x21\x22' and s.cfg and d[4] == 0: s.lines(val)
        else: s.err.append('不允許的請求: ' + d.hex(' '))
        s.reg[HCINT] |= 0x21; s.pend = None
    def lines(s, val):
            if val & 1: s.err.append('設定了 DTR（會進下載模式）')
            if val & 2 and not s.inrst:
                s.inrst = True; s.q = []
                if s.v == 'reenum': s.gone = s.now() + 300; s.inrst = False; s.boot()
            elif not val & 2 and s.inrst: s.inrst = False; s.boot()
    def packet(s):
        """回傳一個到期的批次封包（含切換位元檢查），沒有就回傳 None"""
        if not s.q or s.q[0][0] > s.now(): return None
        d = s.q.pop(0)[1]; ok = s.reg[HCTSIZ] >> 29 & 3 == s.btog; s.btog ^= 2
        if not ok: return False
        s.sent += d; return [(2, d), (3, b'')]
    def do_in(s):
        if not s.pend >> 11 & 15:
            if s.newaddr is not None: s.addr, s.newaddr = s.newaddr, None      # 狀態階段完成後位址才生效
            return super().do_in()
        s.npk += 1; s.late = False
        if s.q and s.q[0][0] <= s.now() and s.npk % 3 == 0: s.reg[HCINT] |= 0x10; s.late = True; return   # 先說忙碌，停止途中才送到
        p = s.packet()
        if p is None: s.reg[HCINT] |= 0x10
        elif p is False: s.reg[HCINT] |= 0x400
        else: s.rx += p
    def on_halt(s):
        if not s.late: return []
        s.late = False; p = s.packet()
        if p is False: s.reg[HCINT] |= 0x400
        return p or []


import hashlib, struct
WOPS = {0x02: 20, 0x03: 1040}                                                              # 只有 rom-w* 允許
OPS = {0x08: 36, 0x14: 0, 0x0A: 4, 0x09: 16, 0x0D: 8, 0x0B: 24, 0x0E: 8, 0x13: 16}       # 允許的指令與資料長度
WDT_OK = {(0x600080A8, 0x50D83AA1), (0x60008090, 0), (0x600080A8, 0), (0x600080B0, 0x8F1D312A), (0x600080B0, 0), (0x600080AC, 0x80000000 | 0xC0DB)}

class Rom(Link):
    """平常是空白的 ESP32（每 2.7 秒重開機一次），可進下載模式。指令不在清單、參數不對、順序或時間不對都記為錯誤。
    rom-blank=整顆空白, rom-data=後段有資料, rom-few=前段 3 個磁區有資料, rom-many=前段 25 個磁區有資料, rom-2mb=2 MB, rom-nocap=沒標示容量, rom-secure=安全下載模式, rom-nosync=不回應,
    rom-noflash=快閃沒接通（讀到全是 FF）, rom-slow=計算很慢, rom-reenum=重開機時離線, rom-lost=算到一半離線一次, rom-md5err=不支援 MD5, rom-late=第二次才進下載模式
    rom-w*=允許寫入：rom-w, rom-wbad=第 5 個區塊寫壞一次, rom-werr=寫入一律失敗, rom-wlost=寫到一半離線, rom-wsecure=有保護（必須拒絕）"""
    def __init__(s, mode, reg, now):
        super().__init__('log-silent', reg, now); s.v = mode[4:]; s.m = 'normal'; s.next = 1000; s.prev = 0; s.t = 0; s.dl = False
        s.rxb = b''; s.otog = 0; s.att = s.par = s.unlock = s.wdt_off = False; s.dead = 0; s.cmds = []; s.nent = 0; s.once = s.v == 'lost'; s.spi = {0x18: 0xC0DBC0DB, 0x20: 0x70000005, 0x28: 0, 0x58: 0, 0: 0}; s.busy = 0; s.ids = 0
        s.size = (2 if s.v == '2mb' else 4) << 20; s.flash = bytearray(b'\xff' * s.size)
        s.w = None; s.wblk = s.wbeg = 0; s.trouble = s.v in ('wbad', 'wlost'); s.booted = []
        if s.v == 'data': s.flash[0x210000:0x210005] = b'hello'
        for a in {'few': (0x9000, 0xF000, 0x12000), 'many': range(0x1000, 0x33000, 0x2000)}.get(s.v, ()): s.flash[a + 100:a + 1100] = bytes((a // 4096 + i * 7) & 255 for i in range(1000))
    def there(s):
        n = s.now()
        if s.m == 'normal' and not s.inrst and n > s.next: s.next = n + 2700; s.drop(60); s.q = [(n + 80 + i, b'invalid header: 0xffffffff\r\n') for i in range(200)]
        if s.m == 'dl' and not s.wdt_off and n > s.dead: s.err.append('看門狗在查詢途中重開機'); s.m = 'normal'; s.next = n
        return super().there()
    def drop(s, ms): s.gone = s.now() + ms; s.otog = 0; s.rxb = b''; s.q = []
    def write(s, ad, v):
        n = s.resets; h = super().write(ad, v)
        if s.resets != n: s.otog = 0; s.rxb = b''
        return h
    def lines(s, v):
        n, p = s.now(), s.prev; s.prev = v
        if v == p: return
        if v == 3 and (p != 1 or n - s.t < 80): s.err.append('控制線順序或時間不對')
        if v == 2: s.dl = p == 3; s.inrst = True; s.q = []
        if v == 0 and s.inrst:
            if n - s.t < 80: s.err.append('重置維持太短')
            s.inrst = False; s.boots += 1; s.att = s.par = s.wdt_off = False; s.next = n + 2700; s.nent += s.dl
            s.m = 'dl' if s.dl and not (s.v == 'late' and s.nent < 2) else 'normal'
            if s.v == 'reenum': s.drop(250)
            if s.m == 'normal' and s.v[0] == 'w': s.run_app(n)
            if s.m == 'dl': s.dead = n + 2500; s.q = [(n + 260, x) for x in (b'ESP-ROM:esp32c3-eco7-20230720\r\nboot:0x5 (DOWNLOAD(USB/UART0))\r\n', b'waiting for download\r\n')]
        s.t = n
    def check(s, v):
        ep, ty, ad = v >> 11 & 15, v >> 18 & 3, v >> 22 & 0x7F
        if ad != s.addr: s.err.append('位址錯誤 %d/%d' % (ad, s.addr))
        if (ep, ty) not in ((0, 0), (1, 2)): s.err.append('對端點 %d 類型 %d 傳輸' % (ep, ty))
        if ep and not s.cfg: s.err.append('尚未啟用就傳輸')
    def try_out(s):
        if s.pend is None or s.pend >> 15 & 1: return
        if not s.pend >> 11 & 15: return super().try_out()
        t = s.reg[HCTSIZ]; n = t & 0x7FFFF
        if len(s.fifo) * 4 < n: return
        d = b''.join(x.to_bytes(4, 'little') for x in s.fifo)[:n]; s.fifo = []
        if t >> 29 & 3 != s.otog: s.err.append('輸出切換位元錯誤')
        s.otog ^= 2; s.reg[HCINT] |= 0x21; s.pend = None
        if s.m != 'dl': s.err.append('不在下載模式卻送資料') if s.v != 'late' else None; return
        s.rxb += d
        while s.rxb.count(b'\xc0') >= 2:
            a = s.rxb.index(b'\xc0'); b = s.rxb.index(b'\xc0', a + 1); f = s.rxb[a + 1:b]; s.rxb = s.rxb[b + 1:]
            s.cmd(f.replace(b'\xdb\xdc', b'\xc0').replace(b'\xdb\xdd', b'\xdb'))
    def reply(s, op, val=0, data=b'', st=b'\0\0\0\0', delay=1, times=1):
        d = data + st; f = struct.pack('<BBHI', 1, op, len(d), val) + d
        f = b'\xc0' + f.replace(b'\xdb', b'\xdb\xdd').replace(b'\xc0', b'\xdb\xdc') + b'\xc0'
        f *= times; s.q += [(s.now() + delay, f[i:i + 64]) for i in range(0, len(f), 64)]
    def cmd(s, f):
        op, n = f[1], f[2] | f[3] << 8; d = f[8:]; s.cmds.append(op); bad = b'\1\5\0\0'
        if s.v[0] == 'w' and op in WOPS and n == WOPS[op] == len(d) and not f[0]: return s.wcmd(op, d, f)
        if f[0] or OPS.get(op) != n or len(d) != n: s.err.append('不允許的指令或長度: ' + f.hex(' ')); return
        if s.v == 'nosync': return
        w = struct.unpack('<%dI' % (n // 4), d)
        if op == 8: return s.reply(op, 0x20120707, times=8)
        if op == 0x14: return s.reply(op, 0, struct.pack('<I8BII', {'secure': 4, 'wsecure': 1}.get(s.v, 0), 0, *[0] * 7, 5, 7))
        if s.v == 'secure': s.err.append('安全下載模式下仍繼續查詢'); return s.reply(op, st=bad)
        if op == 0x0A and w[0] >> 12 == 0x60002:
            o = w[0] & 0xFFF; v = s.spi[o]
            if o == 0 and s.busy: s.busy -= 1; v |= 1 << 18
            return s.reply(op, v)
        if op == 9 and w[0] >> 12 == 0x60002:
            o, v = w[0] & 0xFFF, w[1]
            ok = {0x18: (0x90000000, 0xC0DBC0DB), 0x20: (0x7000009F, 0x70000005), 0x28: (23,), 0x58: (0,), 0: (1 << 18,)}
            if v not in ok.get(o, ()) or not s.att or w[2:] != (0xFFFFFFFF, 0): s.err.append('寫入不允許的快閃控制器設定: %#x=%#x' % w[:2])
            if o == 0:
                if (s.spi[0x18], s.spi[0x20], s.spi[0x28]) != (0x90000000, 0x7000009F, 23): s.err.append('送出的不是讀型號命令')
                s.spi[0x58] = 0xFFFFFF if s.v == 'noflash' else 0x1540C8 if s.v == '2mb' else 0x1640C8; s.busy = 2; s.ids += 1
            else: s.spi[o] = v
            return s.reply(op)
        if op == 0x0A: return s.reply(op, {0x600080AC: 0xC0DB, 0x60008850: {'2mb': 2, 'nocap': 0}.get(s.v, 1) << 27, 0x60008854: 0xC0DB0001}[w[0]])
        if op == 9:
            if w[:2] not in WDT_OK or w[2:] != (0xFFFFFFFF, 0): s.err.append('寫入不允許的暫存器: %#x=%#x' % w[:2])
            if w[0] == 0x600080A8: s.unlock = w[1] != 0
            if w[0] == 0x60008090: s.wdt_off = s.unlock
            return s.reply(op)
        if op == 0x0D: s.att = True; return s.reply(op)
        if op == 0x0B: s.par = w[1] == s.size; s.par or s.err.append('容量不對'); return s.reply(op)
        if not (s.att and s.par): s.err.append('尚未設定快閃就讀取')
        if w[0] + w[1] > s.size: s.err.append('超出快閃範圍'); return s.reply(op, st=bad)
        c = bytes(s.flash[w[0]:w[0] + w[1]])
        if op == 0x0E: return s.reply(op, 0, c.ljust(64, b'\0'))
        if s.v == 'md5err': return s.reply(op, st=bad)
        if s.once and w[0] == 0x180000: s.once = False; s.drop(200); return
        s.reply(op, 0, hashlib.md5(c).hexdigest().encode(), delay=4000 if s.v == 'slow' else max(3, w[1] * 1727 >> 19))
    def run_app(s, n):
        """正常重開機：快閃開頭有開機程式才會說話，且不再像空白晶片那樣反覆重開"""
        s.booted.append(s.flash[0] == 0xE9)
        if s.flash[0] == 0xE9: s.next = 1 << 40; s.q = [(n + 100 + i * 50, b'I (%d) nostation: alive %d\r\n' % (i, i)) for i in range(200)]
    def wcmd(s, op, d, f):
        bad = b'\1\6\0\0'
        if not (s.att and s.par and s.wdt_off): s.err.append('尚未準備好就寫入')
        if s.v == 'wsecure': s.err.append('有保護仍嘗試寫入')
        if op == 2:
            er, nb, bs, off, enc = struct.unpack('<5I', d)
            if off % 4096 or er % 4096 or not er or er > 65536 or bs != 1024 or nb * 1024 > er or enc or off + er > s.size: s.err.append('抹除參數不對')
            s.flash[off:off + er] = b'\xff' * er; s.w = [off, nb, 0]; s.wbeg += 1; return s.reply(op, delay=5 + er // 2048)
        ln, seq, z1, z2 = struct.unpack_from('<4I', d); b = d[16:]; c = 0xEF
        for x in b: c ^= x
        if ln != 1024 or z1 or z2 or not s.w or seq != s.w[2] or seq >= s.w[1]: s.err.append('區塊順序不對 %d/%s' % (seq, s.w)); return s.reply(op, st=bad)
        if f[4:8] != bytes([c, 0, 0, 0]): s.err.append('區塊校驗值不對')
        s.wblk += 1; s.w[2] += 1; a = s.w[0] + seq * 1024
        if any(x != 255 for x in s.flash[a:a + 1024]): s.err.append('沒抹除就寫入')
        s.flash[a:a + 1024] = b
        if s.v == 'werr': return s.reply(op, st=bad)
        if s.trouble and s.wblk == 5:
            s.trouble = False
            if s.v == 'wlost': s.drop(200); return
            s.flash[a] ^= 0xFF
        s.reply(op, delay=2)


def crc16(b, c=0xFFFF):
    for x in b:
        c ^= x << 8
        for _ in range(8): c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return c
def pkt(t, b=b''): h = t.encode() + len(b).to_bytes(2, 'little') + b; return b'\xa5\x5a' + h + crc16(h).to_bytes(2, 'little')

class Feed(Link):
    """執行 link.c 的 ESP32：收到 'R' 才回畫面（取自 work/frames.bin），每 10 秒送時間。DTR/RTS 不可被拉起。
    feed-ok, feed-noise=封包之間夾文字, feed-bad=每 3 張壞一張, feed-mute=連得上但不說話, feed-gone=5 到 9 秒之間離線,
    feed-badtime=時間不合理, feed-absent=沒接, feed-nontp=沒有網路時間（不送 'T'）"""
    def __init__(s, mode, reg, now):
        super().__init__('log-silent', reg, now); s.v = mode[5:]; s.otog = 0; s.rxb = b''; s.nreq = 0; s.good = []; s.nbad = 0; s.climate = set(); s.keys = []; s.clocks = []; s.busy_until = 0; s.replies = []; s.next = 0; s.when = []; s.pages = []; s.want = None; s.contrast = []; s.states = []     # want＝要鍵盤用的螢幕對比（每張畫面前送 'B'），None＝不送；contrast＝鍵盤每次回報的對比
        d = open('work/frames.bin', 'rb').read(); s.fr = [d[i:i + 1024] for i in range(0, len(d), 1024)]; s.wasgone = False
    def there(s):
        n = s.now()
        if s.v == 'absent' or s.v == 'gone' and 9000 <= n < 13000:
            if not s.wasgone: s.wasgone = True; s.q = []; s.rxb = b''
            s.reg[HPRT] &= ~4; return False
        return super().there()
    def write(s, ad, v):
        n = s.resets; h = super().write(ad, v)
        if s.resets != n: s.otog = 0; s.rxb = b''; s.q = []
        return h
    def lines(s, v):
        if v: s.err.append('拉起控制線 %d（會讓 ESP32 重開機）' % v)
    def check(s, v):
        ep, ty, ad = v >> 11 & 15, v >> 18 & 3, v >> 22 & 0x7F
        if ad != s.addr or (ep, ty) not in ((0, 0), (1, 2)) or ep and not s.cfg: s.err.append('位址、端點或時機不對')
    def out(s, b): s.q += [(s.now() + 1 + i // 512, b[i:i + 64]) for i in range(0, len(b), 64)]
    def try_out(s):
        if s.pend is None or s.pend >> 15 & 1: return
        if not s.pend >> 11 & 15: return super().try_out()
        t = s.reg[HCTSIZ]; n = t & 0x7FFFF
        if len(s.fifo) * 4 < n: return
        d = b''.join(x.to_bytes(4, 'little') for x in s.fifo)[:n]; s.fifo = []
        if t >> 29 & 3 != s.otog: s.err.append('輸出切換位元錯誤')
        if s.busy_until > s.now(): s.reg[HCINT] |= 0x10; return              # ESP32 暫時收不下：NAK
        s.otog ^= 2; s.reg[HCINT] |= 0x21; s.pend = None
        if s.busy_until > s.now(): s.err.append('忙碌中不該收到')
        if len(d) == 13 and d == pkt('K', d[5:11]): s.keys.append(tuple(d[5 + 2 * i] | d[6 + 2 * i] << 8 for i in range(3))); return
        if len(d) == 10 and d == pkt('p', d[5:8]): s.replies.append((s.now(), *d[5:8])); return
        if len(d) == 8 and d == pkt('S', d[5:6]): s.states.append(d[5]); return        # 鍵盤的狀態：bit0 電腦睡眠中、bit1 外掛開機後第一次回報
        if len(d) == 15 and d == pkt('D', d[5:13]): s.clocks.append((s.now(), d[5] << 8 | d[6], *d[7:13])); return        # 時鐘晶片的時間：年 月 日 星期 時 分 秒
        if len(d) not in (10, 11) or d != pkt('R', d[5:-2]): s.err.append('不認得的封包 ' + d.hex(' ')); return
        s.climate.add((d[5], d[6])); s.pages.append(d[7]); s.contrast.append(d[8] if len(d) == 11 else None)      # 溫度、濕度、頁碼、螢幕目前的對比（舊外掛沒有）
        s.nreq += 1; s.when.append(s.now())
        if s.v == 'mute': return
        f = s.fr[s.nreq % len(s.fr)]
        if d[7] == 1: f = bytes(x ^ 0xFF for x in f)                # 時間頁給反白的畫面，測試才分得出這張是給哪一頁的
        b = bytearray(pkt('F', f))
        if s.v == 'bad' and s.nreq % 3 == 0: b[300] ^= 4; s.nbad += 1
        else: s.good.append(f)
        s.out((b'I (123) wifi: hello \xa5 world\r\n' if s.v == 'noise' else b'') + (pkt('B', bytes([s.want])) if s.want is not None else b'') + bytes(b))
    def do_in(s):
        if s.pend >> 11 & 15 and s.now() >= s.next and s.v not in ('mute', 'nontp'):
            s.next = s.now() + 10000; s.out(pkt('T', bytes((0x07, 0xE0, 13, 1, 1, 25, 0, 0)) if s.v == 'badtime' else bytes((0x07, 0xEA, 12, 24, 4, 15, 42, 36))))
        super().do_in()
