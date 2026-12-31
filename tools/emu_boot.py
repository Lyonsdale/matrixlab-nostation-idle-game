"""在電腦上模擬開機（不接鍵盤、不刷機），記錄韌體對周邊暫存器的設定並測試按鍵矩陣。
用法: python tools/emu_boot.py <app.bin> [--keys] [--ms 毫秒]
只模擬暫存器的「就緒」旗標，不模擬真實時序，也不模擬 USB 主機；通過不代表實機一定能動。
"""
import sys, struct, collections, argparse
from unicorn import *
from unicorn.arm_const import *

ap = argparse.ArgumentParser()
ap.add_argument('bin'); ap.add_argument('--keys', action='store_true')
ap.add_argument('--ms', type=int, default=400); ap.add_argument('--slice', type=int, default=20000)
ap.add_argument('--dma', action='store_true')      # 模擬「記憶體 -> 周邊」的 DMA 與完成中斷
ap.add_argument('--cyc', type=int, default=40)       # 每讀一次 CYCCNT 前進多少；調大可加快 wait_ms
ap.add_argument('--trace', default=''); ap.add_argument('--hold', default='')
ap.add_argument('--esp', default='', choices=['', 'ok', 'none', 'error'])   # 假的 ESP32：正常 / 沒回應 / 不認得指令
ap.add_argument('--pins', default='')               # 外部接線，例: C11=tx,B0=0,A8=1（tx=每隔一段時間送序列文字）
ap.add_argument('--out', default='')
ap.add_argument('--usbh', default='')               # 假的 USB 裝置接在 A11/A12，模式見 emu_usbh.py
ap.add_argument('--iwdgrst', action='store_true')   # 模擬「看門狗重置後又回到 App」
ap.add_argument('--hang', default='')     # 讓指定函式變成無窮迴圈，模擬韌體當掉（需要 .sym）
a = ap.parse_args()

APP = 0x08020000
img = open(a.bin, 'rb').read()
sp, rst = struct.unpack_from('<II', img)
vec = struct.unpack_from('<98I', img)
uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
uc.mem_map(0x08000000, 0x100000); uc.mem_write(0x08000000, b'\xff' * 0x100000); uc.mem_write(APP, img)
uc.mem_map(0x20000000, 0x20000); uc.mem_write(0x20000000, b'\xa5' * 0x20000)   # RAM 開機時內容不定
uc.mem_map(0x10000000, 0x10000)
uc.mem_map(0x1FFF0000, 0x10000)
lowrite = []
if a.dma:                                                   # 位址 0 是快閃的別名（實機可讀）；寫入不生效，只記錄
    uc.mem_map(0, 0x20000); uc.mem_write(0, b'\xff' * 0x20000)
    uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, t, ad, s, v, _: lowrite.append((hex(u.reg_read(UC_ARM_REG_PC)), hex(ad))), begin=0, end=0x1FFFF)
RET = 0x1FFF0100; uc.mem_write(RET, b'\xfe\xe7' * 8)

NAMES = {0x40011000: 'USART1', 0x40004400: 'USART2', 0x40004800: 'USART3', 0x40011400: 'USART6',
         0x40005400: 'I2C1', 0x40005800: 'I2C2', 0x40013000: 'SPI1', 0x40003800: 'SPI2', 0x40003C00: 'SPI3',
         0x40020000: 'GPIOA', 0x40020400: 'GPIOB', 0x40020800: 'GPIOC', 0x40020C00: 'GPIOD',
         0x40021C00: 'GPIOH', 0x40023800: 'RCC', 0x40023C00: 'FLASH', 0x40007000: 'PWR', 0x40002800: 'RTC',
         0x40000800: 'TIM4', 0x40000400: 'TIM3', 0x40010000: 'TIM1'}
def nm(ad):
    if 0x40040000 <= ad < 0x40080000: return 'OTG_HS+%03x' % (ad - 0x40040000)
    if 0x50000000 <= ad < 0x50040000: return 'OTG_FS+%03x' % (ad - 0x50000000)
    return '%s+%02x' % (NAMES.get(ad & ~0x3FF, hex(ad & ~0x3FF)), ad & 0x3FF)

reg = collections.defaultdict(int)
reg[0x40023800] = 0x83; reg[0x40020000] = 0xA8000000; reg[0x40020400] = 0x280
usbh = None
if a.usbh:
    from emu_usbh import Host, Link, Rom, Feed; usbh = (Feed if a.usbh.startswith('feed-') else Link if a.usbh.startswith('log-') else Rom if a.usbh.startswith(('rom-', 'disk-')) else Host)(a.usbh.replace('disk-', 'rom-'), reg, lambda: ticks)
writes = []; flash_ops = []; pressed = set(); cyc = [0]
ROWS = [11, 10, 2]                      # B11 B10 B2
def rd(uc, off, size, base):
    ad = (base + off) & ~3; sh = ((base + off) & 3) * 8
    if usbh and base == 0x50000000:
        v = usbh.read(ad)
        if v is not None: return v
    v = reg[ad]
    if ad == 0x40023800: v |= (v & 1) << 1 | (v & 1 << 16) << 1 | (v & 1 << 24) << 1
    elif ad == 0x40023808: v = v & ~0xC | (v & 3) << 2
    elif ad in (0x40023870, 0x40023874): v |= (v & 1) << 1
    elif ad == 0x40007004: v |= 1 << 14
    elif ad == 0x4000280C: v |= 0x60 | 7
    elif ad & ~0x3FF in (0x40013000, 0x40003800, 0x40003C00) and ad & 0x3FF == 8: v = 3
    elif ad & ~0x3FF in (0x40011000, 0x40004400, 0x40004800, 0x40011400) and ad & 0x3FF == 0: v = 0xC0
    elif ad in (0x40040040, 0x50000040): v = 0x4F54281A          # DWC2 核心識別碼
    elif ad in (0x40040010, 0x50000010): v = v & ~0x31 | 1 << 31
    elif 0x40020000 <= ad < 0x40022400 and ad & 0x3FF == 0x10:
        v = 0xFFFF
        if a.pins:
            pn = 'ABCDEFGHI'[ad - 0x40020000 >> 10]; g = ad & ~0x3FF
            v = 0
            for i in range(16):
                e = ext.get('%s%d' % (pn, i)); pu = reg[g + 12] >> 2 * i & 3
                if reg[g] >> 2 * i & 3 == 1 and '%s%d' % (pn, i) in SURVEY: driven.add('%s%d' % (pn, i))
                v |= (pu == 1 if e is None else tx_level() if e == 'tx' else cyc[0] // 2000 & 1 if e == 'osc' else int(e)) << i
        if ad == 0x40020410 and i2c.get('stuck', 0) > 0: v &= ~(1 << 9)      # 有晶片拉住 SDA
        if ad & ~0x3FF == 0x40020800:
            for r, c in pressed:
                b = ROWS[r]                 # 列必須是輸出低、欄必須是輸入上拉，按鍵才讀得到
                if not reg[0x40020414] >> b & 1 and reg[0x40020400] >> 2 * b & 3 == 1 and not reg[0x40020800] >> 2 * c & 3 and reg[0x4002080C] >> 2 * c & 3 == 1: v &= ~(1 << c)
        if not reg[0x40023830] >> (ad - 0x40020000 >> 10) & 1: v = 0      # 該埠時脈沒開
    elif ad == 0x4001300C and w25: v = w25.dr
    elif ad == 0x4000280C and a.dma: v |= 1 << 5
    elif ad == 0x40002800 and a.dma:
        t = int(ticks / 1000 + globals().get('RTC0', 0)) % 86400; v = sum(((x // 10) << 4 | x % 10) << sh for x, sh in ((t // 3600, 16), (t // 60 % 60, 8), (t % 60, 0)))
    elif ad == 0xE0001004: cyc[0] = cyc[0] + CYCSTEP & 0xFFFFFFFF; v = cyc[0]
    return (v >> sh) & ((1 << size * 8) - 1)
def wr(uc, off, size, val, base):
    full = base + off; ad = full & ~3; sh = (full & 3) * 8; m = ((1 << size * 8) - 1) << sh
    v = reg[ad] & ~m | (val << sh) & m
    if 0x40020000 <= ad < 0x40022400 and ad & 0x3FF == 0x18:
        o = ad - 4; old = reg[o]; reg[o] = (reg[o] | v & 0xFFFF) & ~((v >> 16) & ~v) & 0xFFFF
        if o == 0x40020414 and (reg[0x40020400] >> 16 & 15) == 5:            # B8、B9 為一般輸出時：數 SCL 上升、檢查開漏
            if reg[0x40020404] >> 8 & 3 != 3: i2c['pushpull'] = True
            if reg[o] & ~old & 0x100: i2c['clk'] = i2c.get('clk', 0) + 1; i2c['stuck'] = i2c.get('stuck', 0) - 1
            if reg[o] & ~old & 0x200 and old & 0x100: i2c['stop'] = True
        if w25 and o == 0x40020014 and reg[o] & ~old & 0x10: w25.cs()
        return
    pc = uc.reg_read(UC_ARM_REG_PC)
    if ad & ~0x3FF == 0x40023C00 and ad & 0x3FF in (4, 8, 0x10, 0x14): flash_ops.append((hex(pc), nm(ad), hex(v)))
    if ad == 0xE000ED0C and v & 4: raise_reset(pc)
    if ad == 0xE000ED28: reg[ad] &= ~(val << sh); return      # CFSR：寫 1 清除
    if reg[ad] != v or ad & 0x3FF == 4: writes.append((pc, ad, v))
    if usbh and base == 0x50000000 and usbh.write(ad, v): return
    if ad == 0x40003000:                                    # IWDG_KR
        if v == 0xCCCC: iwdg['on'] = True
        if v in (0xCCCC, 0xAAAA): iwdg['at'] = ticks + (reg.get(0x40003008, 0xFFF) + 1) * (4 << min(reg[0x40003004], 6)) // 32; iwdg['kicks'] += v == 0xAAAA
    if ad == 0x40011004: esp_tx(v & 0xFF)
    if w25 and ad == 0x4001300C: w25.fifo.append(w25.x(val & 0xFF)); return
    if a.dma and ad & ~0x7FF == 0x40026000:
        c, o = ad & ~0x3FF, ad & 0x3FF
        if o in (8, 12): reg[c + o - 8] &= ~v; return           # 清除旗標
        if o >= 0x10 and (o - 0x10) % 24 == 0 and v & 1 and not reg[ad] & 1: dma.append((c, (o - 0x10) // 24))
    if ad == 0x40003C0C and 'spi3_hook' in globals(): spi3_hook(uc, ad, size, val)
    if a.trace and nm(ad).startswith(a.trace): print('  W', hex(pc), nm(ad), hex(v))
    if ad == 0x40002850 and not (reg[0x40007000] >> 8 & 1 and reg[0x40023840] >> 28 & 1 and reg[0x40023870] >> 15 & 1): return   # 備份區未解鎖
    reg[ad] = v
SURVEY = 'A1 A2 A3 A8 A9 A10 A11 A12 B0 B1 B12 B13 C10 C11 C12 C13 C14 C15'.split(); driven = set()
ext = dict(x.split('=') for x in a.pins.split(',') if x)
TXT = b'ESP-ROM:esp32c3-api1-20210207\r\nready\r\n'; BIT = 168e6 / 115200; GAP = 3000000
def tx_level():                                             # 由 CYCCNT 決定目前電位
    t = cyc[0] % GAP - 200000
    if t < 0 or t >= len(TXT) * 10 * BIT: return 1
    k, b = divmod(int(t / BIT), 10); return 0 if b == 0 else 1 if b == 9 else TXT[k] >> b - 1 & 1
CYCSTEP = a.cyc; dma = []
class W25:                                                  # 外部快閃 W25Q128，接 SPI1，CS=A4；內容從空白開始
    def __init__(s): s.m = bytearray(b'\xff' * (1 << 24)); s.b = []; s.wel = 0; s.dr = 0; s.fifo = []
    def cs(s):                                              # CS 拉高：命令結束
        if s.b:
            c = s.b[0]; ad = int.from_bytes(bytes(s.b[1:4]), 'big') if len(s.b) >= 4 else 0
            if c == 6: s.wel = 1
            if c == 2 and s.wel:
                for i, x in enumerate(s.b[4:]): s.m[ad & ~255 | ad + i & 255] &= x
            n = {0x20: 4096, 0x52: 32768, 0xD8: 65536, 0xC7: 1 << 24, 0x60: 1 << 24}.get(c)
            if n and s.wel: ad &= ~(n - 1); s.m[ad:ad + n] = b'\xff' * n
            if c in (2, 0x20, 0x52, 0xD8, 0xC7, 0x60, 4): s.wel = 0
        s.b = []
    def x(s, v):
        i = len(s.b); s.b.append(v); c = s.b[0]; o = 0xFF
        if c == 0x9F and i: o = (0xEF, 0x40, 0x18)[(i - 1) % 3]
        elif c == 0x90 and i >= 4: o = (0xEF, 0x17)[i & 1]
        elif c == 0x05 and i: o = s.wel << 1
        elif c in (0x35, 0x15) and i: o = 0
        elif c in (3, 0x0B) and i >= (4 if c == 3 else 5): o = s.m[int.from_bytes(bytes(s.b[1:4]), 'big') + i - (4 if c == 3 else 5) & 0xFFFFFF]
        s.dr = o; return o
w25 = W25() if a.dma else None
DMAIRQ = {0x40026000: (11, 12, 13, 14, 15, 16, 17, 47), 0x40026400: (56, 57, 58, 59, 60, 68, 69, 70)}
def dma_step():
    dma.sort(key=lambda x: reg[x[0] + 0x10 + 24 * x[1]] >> 6 & 3 != 1)      # 全雙工時先送後收
    for c, n in dma[:]:
        r = c + 0x10 + 24 * n; cr = reg[r]; size = 1 << (cr >> 13 & 3); m = reg[r + 12]; p = reg[r + 8]
        if cr >> 6 & 3 == 0:                                    # 周邊 -> 記憶體：只支援 SPI1（外部快閃）
            if p != 0x4001300C or len(w25.fifo) < reg[r + 4]: continue
            uc.mem_write(m, bytes(w25.fifo[-reg[r + 4]:])); w25.fifo = []; dma.remove((c, n)); done(c, n); continue
        dma.remove((c, n))
        if p == 0x4001300C: w25.fifo = []
        for i in range(reg[r + 4]):
            v = int.from_bytes(uc.mem_read(m, size), 'little'); m += size if cr >> 10 & 1 else 0
            wr(uc, p & 0xFFFFF, 1 << (cr >> 11 & 3), v, p & 0xFFF00000)
        done(c, n)
def done(c, n):
    r = c + 0x10 + 24 * n; cr = reg[r]
    reg[r + 4] = 0; reg[r] &= ~1; reg[c + (0 if n < 4 else 4)] |= 0x30 << (0, 6, 16, 22)[n % 4]
    if cr & 0x10: irq(DMAIRQ[c][n])
def irq(n):
    ctx = uc.context_save(); uc.reg_write(UC_ARM_REG_SP, uc.reg_read(UC_ARM_REG_SP) - 0x80 & ~7); uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(vec[16 + n] | 1, RET, count=200000); uc.context_restore(ctx)
i2c = {}
resets = []; iwdg = dict(on=False, at=0, kicks=0); ticks = 0
esp = dict(line=b'', sent=[], q=[])                         # q: (送達時間, 資料)
BOOT = b'ESP-ROM:esp32c3-api1-20210207\r\nready\r\n'
GMR = b'AT+GMR\r\nAT version:3.2.0.0(FAKE)\r\nSDK version:v5.0.4\r\ncompile time:FAKE\r\nBin version:FAKE(MINI-1)\r\n\r\nOK\r\n'
def esp_tx(b):
    esp['line'] += bytes([b])
    if not esp['line'].endswith(b'\r\n'): return
    l = esp['line']; esp['line'] = b''; esp['sent'].append((ticks, l))
    if a.esp == 'ok': esp['q'].append((ticks + 20, GMR if l == b'AT+GMR\r\n' else l + b'\r\nOK\r\n'))
    if a.esp == 'error': esp['q'].append((ticks + 20, l + b'\r\nERROR\r\n'))
def esp_step():
    while esp['q'] and esp['q'][0][0] <= ticks:
        for b in esp['q'].pop(0)[1]:
            c = 0x40026440                                  # DMA2 Stream2：CR NDTR PAR M0AR
            if not (reg[0x4001100C] & 0x2004 == 0x2004 and reg[0x40011014] & 0x40 and reg[c] & 1 and reg[c + 4]): continue
            if reg[c] >> 25 & 7 != 4 or reg[c + 8] != 0x40011004: continue
            if c not in base: base[c] = reg[c + 4]
            uc.mem_write(reg[c + 12] + base[c] - reg[c + 4], bytes([b])); reg[c + 4] -= 1
base = {}
def raise_reset(pc): resets.append(hex(pc)); uc.emu_stop()
for b, s in ((0x40000000, 0x80000), (0x50000000, 0x80000), (0xE0000000, 0x100000)):
    uc.mmio_map(b, s, rd, b, wr, b)
def bb(off): return 0x40000000 + (off // 32 & ~3), off // 4 % 32      # bit-band 別名區
def bbr(uc, off, size, _): ad, bit = bb(off); return rd(uc, ad - 0x40000000, 4, 0x40000000) >> bit & 1
def bbw(uc, off, size, val, _):
    ad, bit = bb(off); wr(uc, ad - 0x40000000, 4, reg[ad] & ~(1 << bit) | (val & 1) << bit, 0x40000000)
uc.mmio_map(0x42000000, 0x2000000, bbr, None, bbw, None)
bad = []
def inval(uc, acc, ad, size, val, _): bad.append((hex(uc.reg_read(UC_ARM_REG_PC)), hex(ad), acc)); return False
uc.hook_add(UC_HOOK_MEM_INVALID, inval)
romw = []
uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, t, ad, s, v, _: romw.append((hex(u.reg_read(UC_ARM_REG_PC)), hex(ad), hex(v))), begin=0x08000000, end=0x080FFFFF)

uc.reg_write(UC_ARM_REG_SP, sp); uc.reg_write(UC_ARM_REG_CPSR, 0x01000000)
reg[0xE000ED88] = 0xF << 20
pc = rst | 1
if a.iwdgrst: reg[0x40023874] |= 1 << 29
if a.esp in ('ok', 'error'): esp['q'].append((900, BOOT))
def tick():
    if uc.reg_read(UC_ARM_REG_PRIMASK) & 1 or not reg[0xE000E010] & 1: return
    ctx = uc.context_save()
    uc.reg_write(UC_ARM_REG_SP, uc.reg_read(UC_ARM_REG_SP) - 0x80 & ~7)
    uc.reg_write(UC_ARM_REG_LR, RET | 1); 
    try: uc.emu_start(vec[15] | 1, RET, count=5000)
    except UcError as e: print('SysTick 例外', e, hex(uc.reg_read(UC_ARM_REG_PC)), hex(uc.reg_read(UC_ARM_REG_LR)), hex(uc.reg_read(UC_ARM_REG_SP)), hex(pc)); raise
    uc.context_restore(ctx)
def run(ms):
    global pc, ticks
    for _ in range(ms):
        try: uc.emu_start(pc, 0xFFFFFFFE, count=a.slice)
        except UcError as e:
            print('執行中止', e, 'PC=%#x LR=%#x SP=%#x ticks=%d' % (uc.reg_read(UC_ARM_REG_PC), uc.reg_read(UC_ARM_REG_LR), uc.reg_read(UC_ARM_REG_SP), ticks), bad[-3:])
            pc = uc.reg_read(UC_ARM_REG_PC); return False
        pc = uc.reg_read(UC_ARM_REG_PC) | 1
        if resets: return False
        ticks += 1; tick(); esp_step()
        if dma: dma_step()
        if iwdg['on'] and ticks >= iwdg['at']: reg[0x40023874] |= 1 << 29; resets.append('看門狗'); return False
    return True

def port(n, base):
    mo, pu, od = reg[base], reg[base + 0xC], reg[base + 0x14]; af = reg[base + 0x20] | reg[base + 0x24] << 32
    out = []
    for i in range(16):
        m = mo >> 2 * i & 3; p = 'pullup' if pu >> 2 * i & 3 == 1 else 'pulldown' if pu >> 2 * i & 3 == 2 else ''
        if m == 0 and not p: continue
        out.append('%s%d=%s' % (n, i, ['in', 'out%d' % (od >> i & 1), 'AF%d' % (af >> 4 * i & 15), 'analog'][m]) + (',' + p if p else ''))
    print(' ', ' '.join(out))
def report():
    r = reg[0x40023804]
    m, n, p, q = r & 63, r >> 6 & 511, ((r >> 16 & 3) + 1) * 2, r >> 24 & 15
    print('PLLCFGR=%#x M=%d N=%d P=%d Q=%d 來源=%s  CFGR=%#x' % (r, m, n, p, q, 'HSE' if r >> 22 & 1 else 'HSI', reg[0x40023808]))
    if m: print('  若 HSE=16MHz: SYSCLK=%g MHz, USB=%g MHz' % (16 / m * n / p, 16 / m * n / q if q else 0))
    print('VTOR=%#x  SysTick LOAD=%d' % (reg[0xE000ED08], reg[0xE000E014]))
    print('AHB1ENR=%#x APB1ENR=%#x APB2ENR=%#x' % (reg[0x40023830], reg[0x40023840], reg[0x40023844]))
    for n, b in zip('ABCD', range(0x40020000, 0x40021000, 0x400)): port(n, b)
    used = collections.Counter(nm(ad).split('+')[0] for _, ad, _ in writes); print('寫過的周邊:', dict(used))
    print('USB:', {nm(ad): hex(v) for ad, v in reg.items() if (0x40040000 <= ad < 0x40041000 or 0x50000000 <= ad < 0x50001000) and ad & 0xFFF in (0x0C, 0x08, 0x38, 0x800, 0x804)})
    print('內部快閃控制暫存器寫入（KEYR/OPTKEYR/CR/OPTCR）:', flash_ops[:12] or '無')
    print('直接寫入快閃位址:', romw[:12] or '無'); print('無效存取:', bad[:5] or '無'); print('重置:', resets or '無')

# --keys：需要同資料夾的 .sym（arm-none-eabi-nm 輸出），攔截 host_keyboard_send 取得送往電腦的報告
reports = []
if a.keys:
    sym = {l.split()[2]: int(l.split()[0], 16) for l in open(a.bin[:-4] + '.sym') if len(l.split()) == 3}
    f = sym['host_keyboard_send']
    uc.hook_add(UC_HOOK_CODE, lambda u, ad, s, _: reports.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0), 8))), begin=f, end=f)
if a.hang:
    ad = {l.split()[2]: int(l.split()[0], 16) for l in open(a.bin[:-4] + '.sym') if len(l.split()) == 3}[a.hang] & ~1
    uc.mem_write(ad, b'\xfe\xe7')
# --esp / --watch：試用版（ESP32 詢問）用。假的 ESP32 接在 USART1，資料經 DMA2 Stream2 寫入記憶體
BKP0 = 0x40002850; MAGIC = 0x41544B42
if a.hold: pressed.add(tuple(map(int, a.hold.split(','))))

ok = run(a.ms)
if a.esp:                                                   # 像電腦一樣經 raw HID 讀回結果
    syms = {l.split()[2]: int(l.split()[0], 16) for l in open(a.bin[:-4] + '.sym') if len(l.split()) == 3}
    ans = []
    def cap(u, ad, s, _):
        ans.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R3) & 0xFFFF)))
        u.reg_write(UC_ARM_REG_R0, 1); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    h = uc.hook_add(UC_HOOK_CODE, cap, begin=syms['tud_hid_n_report'] & ~1, end=syms['tud_hid_n_report'] & ~1)
    def ask(pkt):
        ctx = uc.context_save(); ans.clear(); sp = uc.reg_read(UC_ARM_REG_SP) - 0x200 & ~7
        uc.mem_write(sp, bytes(pkt).ljust(32, b'\0')); uc.reg_write(UC_ARM_REG_SP, sp - 0x40)
        uc.reg_write(UC_ARM_REG_R0, sp); uc.reg_write(UC_ARM_REG_R1, 32); uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(syms['vial_process_kb'] | 1, RET, count=50000)
        r = uc.reg_read(UC_ARM_REG_R0) & 0xFF; uc.context_restore(ctx); return r, (ans[0] if ans else None)
    r, st = ask([0xFD, 0x7E, 0]); n = st[6] | st[7] << 8; data = b''
    while len(data) < n:
        _, p = ask([0xFD, 0x7E, 1, len(data) & 255, len(data) >> 8]); data += p[4:4 + p[3]]
    print('--- ESP32 詢問：送出', esp['sent']); print('狀態: 階段=%d 結果=%d 長度=%d AT次數=%d' % (st[4], st[5], n, st[12])); print('收到:', data)
    print('其他指令是否都不回應:', all(ask(c) == (1, None) for c in ([0xFD, 0x40, 1], [0xFD, 0x40, 3], [0xFD, 37], [0xFD, 55], [5, 0, 0, 0, 1], [0xFE, 0], [0x0B], [6])))
    uc.hook_del(h)
if a.usbh[:4] in ('log-', 'rom-'):
    syms = {l.split()[2]: int(l.split()[0], 16) for l in open(a.bin[:-4] + '.sym') if len(l.split()) == 3}
    ans = []
    def cap4(u, ad, s, _):
        ans.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R2), 32)))
        u.reg_write(UC_ARM_REG_R0, 1); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    f = syms['tud_hid_n_report'] & ~1; h = uc.hook_add(UC_HOOK_CODE, cap4, begin=f, end=f)
    def ask4(pkt):
        ctx = uc.context_save(); ans.clear(); sp = uc.reg_read(UC_ARM_REG_SP) - 0x200 & ~7
        uc.mem_write(sp, bytes(pkt).ljust(32, b'\0')); uc.reg_write(UC_ARM_REG_SP, sp - 0x40)
        uc.reg_write(UC_ARM_REG_R0, sp); uc.reg_write(UC_ARM_REG_R1, 32); uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(syms['vial_process_kb'] | 1, RET, count=20000000); uc.context_restore(ctx); return ans[0] if ans else None
    def pull(sub):
        b = b''
        while True:
            x = ask4([0xFD, 0x7A if a.usbh[:4] == 'rom-' else 0x7B, sub, len(b) & 255, len(b) >> 8 & 255, len(b) >> 16]); b += x[4:4 + x[3]]
            if not x[3]: return b
    st = pull(0)
    if a.usbh[:4] == 'rom-' and len(pull(1)): open((a.out or a.bin[:-4] + '_result.bin') + '.scan', 'wb').write(pull(1)); open((a.out or a.bin[:-4] + '_result.bin') + '.data', 'wb').write(pull(2)); open((a.out or 'work/x') + '.flash', 'wb').write(usbh.flash)
    lg = b'' if a.usbh[:4] == 'rom-' else pull(1); other = all(ask4(c) is None for c in ([0xFD, 0x40, 1], [0xFD, 0x40, 3], [0xFD, 37], [5, 0, 0, 0, 1], [0xFE, 0], [0x0B]))
    open(a.out or a.bin[:-4] + '_result.bin', 'wb').write(st + lg); uc.hook_del(h)
    if a.usbh[:4] == 'rom-': print('--- ESP32 查詢: 階段=%d 經過=%d ms 進下載模式=%d 次 最後狀態=%s 讀型號=%d 次、控制器已還原=%s 指令=%s 協定錯誤=%s' % (st[1], struct.unpack_from('<I', st, 12)[0], usbh.nent, usbh.m, usbh.ids, usbh.spi[0x18] == 0xC0DBC0DB and usbh.spi[0x20] == 0x70000005, sorted('%02x' % o for o in set(usbh.cmds)), usbh.err or '無'))
    else: print('--- ESP32 連線: 階段=%d 重開機=%d 匯流排重置=%d 收到 %d / 送出 %d bytes 完整=%s 協定錯誤=%s' % (st[1], usbh.boots, usbh.resets, len(lg), len(usbh.sent), lg == usbh.sent, usbh.err or '無'))
    print('請求:', sorted(set(usbh.req))); print('結束後 A11/A12 為輸入:', reg[0x40020000] >> 22 & 15 == 0, ' ESP32 停在重置:', usbh.inrst, ' 其他指令是否都不回應:', other)
elif a.usbh and a.usbh[:5] not in ('feed-', 'disk-'):
    syms = {l.split()[2]: int(l.split()[0], 16) for l in open(a.bin[:-4] + '.sym') if len(l.split()) == 3}
    ans = []
    def cap3(u, ad, s, _):
        ans.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R2), 32)))
        u.reg_write(UC_ARM_REG_R0, 1); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    f = syms['tud_hid_n_report'] & ~1; h = uc.hook_add(UC_HOOK_CODE, cap3, begin=f, end=f)
    def ask3(pkt):
        ctx = uc.context_save(); ans.clear(); sp = uc.reg_read(UC_ARM_REG_SP) - 0x200 & ~7
        uc.mem_write(sp, bytes(pkt).ljust(32, b'\0')); uc.reg_write(UC_ARM_REG_SP, sp - 0x40)
        uc.reg_write(UC_ARM_REG_R0, sp); uc.reg_write(UC_ARM_REG_R1, 32); uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(syms['vial_process_kb'] | 1, RET, count=50000); uc.context_restore(ctx); return ans[0] if ans else None
    b = b''
    while True:
        x = ask3([0xFD, 0x7C, 0, len(b)]); b += x[4:4 + x[3]]
        if not x[3]: break
    open(a.out or a.bin[:-4] + '_result.bin', 'wb').write(b); uc.hook_del(h)
    print('--- USB 主機: 階段=%d 匯流排重置=%d 請求=%s 協定錯誤=%s' % (b[1], usbh.resets, usbh.req, usbh.err or '無'))
    print('結束後 A11/A12 為輸入:', reg[0x40020000] >> 22 & 15 == 0, ' 其他指令是否都不回應:', all(ask3(c) is None for c in ([0xFD, 0x40, 1], [0xFD, 0x40, 3], [0xFD, 37], [5, 0, 0, 0, 1], [0xFE, 0], [0x0B])))
if a.pins:
    import json
    syms = {l.split()[2]: int(l.split()[0], 16) for l in open(a.bin[:-4] + '.sym') if len(l.split()) == 3}
    ans = []
    def cap2(u, ad, s, _):
        ans.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R2), 32)))
        u.reg_write(UC_ARM_REG_R0, 1); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    f = syms['tud_hid_n_report'] & ~1; h = uc.hook_add(UC_HOOK_CODE, cap2, begin=f, end=f)
    def ask2(pkt):
        ctx = uc.context_save(); ans.clear(); sp = uc.reg_read(UC_ARM_REG_SP) - 0x200 & ~7
        uc.mem_write(sp, bytes(pkt).ljust(32, b'\0')); uc.reg_write(UC_ARM_REG_SP, sp - 0x40)
        uc.reg_write(UC_ARM_REG_R0, sp); uc.reg_write(UC_ARM_REG_R1, 32); uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(syms['vial_process_kb'] | 1, RET, count=50000); uc.context_restore(ctx); return ans[0] if ans else None
    q = ask2([0xFD, 0x7D, 0]); n = q[6] | q[7] << 8; P = []; E = []
    for i in range(q[5]):
        nm_, lv, e, mn, f1, f2 = struct.unpack_from('<BBIIHH', ask2([0xFD, 0x7D, 2, i]), 3)
        P.append(dict(name='ABC'[nm_ >> 4] + str(nm_ & 15), level=lv, edges=e, min_cyc=mn, first_ms=f1, last_ms=f2))
    while len(E) < n:
        x = ask2([0xFD, 0x7D, 1, len(E) & 255, len(E) >> 8]); E += struct.unpack_from('<%dI' % x[3], x, 4)
    print('--- 腳位偵測: 階段=%d 事件=%d 曾被設為輸出的待查腳位=%s' % (q[4], n, sorted(driven) or '無'))
    print('其他指令是否都不回應:', all(ask2(c) is None for c in ([0xFD, 0x40, 1], [0xFD, 0x40, 3], [0xFD, 37], [5, 0, 0, 0, 1], [0xFE, 0], [0x0B])))
    json.dump(dict(pins=P, events=E), open(a.out or a.bin[:-4] + '_result.json', 'w')); uc.hook_del(h)
if iwdg['on']: print('看門狗: 啟動，餵狗次數=%d，預計重置時間=%d ms' % (iwdg['kicks'], iwdg['at']))
print('--- %s，模擬 %d ms，PC=%#x' % (a.bin, ticks, pc)); report()
print('備份暫存器 DR0=%#x%s' % (reg[BKP0], '（進 bootloader 的記號）' if reg[BKP0] == MAGIC else ''))
if a.keys and ok:
    print('--- 逐鍵測試：按下 / 放開時送往電腦的 HID 報告（修飾鍵, 鍵碼）')
    fail = 0
    for r in range(3):
        row = []
        for c in range(10):
            reports.clear(); pressed.add((r, c)); run(30); dn = [x for x in reports]
            reports.clear(); pressed.clear(); run(40); up = [x for x in reports]
            code = (dn[-1][0], dn[-1][2]) if dn else None
            if dn and (len(dn) != 1 or not up or any(up[-1])): fail += 1
            row.append('%02x/%02x' % code if code else '  -  ')
        print('  列%d ' % r, ' '.join(row))
    print('異常按鍵數:', fail)
    print('--- 按住右下鍵 (2,9) 再按左上鍵 (0,0)')
    pressed.add((2, 9)); run(30); pressed.add((0, 0)); run(300)
    print('重置:', resets or '無', ' DR0=%#x%s' % (reg[BKP0], '（進 bootloader 的記號）' if reg[BKP0] == MAGIC else ''))
    print('快閃寫入:', (flash_ops + romw) or '無')
