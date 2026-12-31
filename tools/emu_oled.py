"""在模擬器執行韌體並重建 OLED 畫面（SSD1306 相容，SPI3，CS=D2、DC=B6）。
用法: python tools/emu_oled.py <韌體.bin> [--ms 3000] [--mode 0-4] [--png 前綴] [--frames 張數] [--every 毫秒]
--mode：開機後直接把螢幕模式變數設成該值（只在模擬器裡）
"""
import argparse, contextlib, hashlib, io, sys, zlib, struct
ap = argparse.ArgumentParser(); ap.add_argument('bin'); ap.add_argument('--ms', type=int, default=3000); ap.add_argument('--mode', type=int); ap.add_argument('--png'); ap.add_argument('--frames', type=int, default=1); ap.add_argument('--every', type=int, default=200); ap.add_argument('--usbh', default=''); ap.add_argument('--slice', type=int, default=8000)
o = ap.parse_args(); sys.argv = ['emu_boot.py', o.bin, '--ms', '0', '--slice', str(o.slice), '--cyc', '4000', '--dma', '--usbh', o.usbh]; sys.path.insert(0, 'tools')
g = {'__name__': 'emu', '__file__': 'tools/emu_boot.py'}
with contextlib.redirect_stdout(io.StringIO()): exec(compile(open('tools/emu_boot.py', encoding='utf-8').read(), 'emu_boot.py', 'exec'), g)
uc, reg = g['uc'], g['reg']

class Oled:
    def __init__(s): s.ram = bytearray(1024); s.page = s.col = 0; s.need = 0; s.cmds = []; s.n = 0; s.on = None; s.inv = False
    def byte(s, b, data):
        if data: s.n += 1; s.ram[s.page * 128 + s.col % 128] = b; s.col = (s.col + 1) % 128; return
        if len(s.cmds) < 80: s.cmds.append(b)
        if s.need: s.need -= 1; return
        if b & 0xF0 == 0xB0: s.page = b & 7
        elif b < 0x10: s.col = s.col & 0xF0 | b
        elif b < 0x20: s.col = s.col & 0x0F | (b & 15) << 4
        elif b in (0xAE, 0xAF): s.on = b & 1
        elif b in (0xA6, 0xA7): s.inv = b == 0xA7
        elif b in (0x20, 0x81, 0x8D, 0xA8, 0xD3, 0xD5, 0xD9, 0xDA, 0xDB): s.need = 1
    def text(s): return '\n'.join(''.join('#' if s.ram[y // 8 * 128 + x] >> (y & 7) & 1 else '.' for x in range(128)) for y in range(64))
    def png(s, p, z=5):
        rows = b''.join((b'\0' + b''.join((b'\x9f\xd8\xff' if s.ram[y // 8 * 128 + x] >> (y & 7) & 1 else b'\x08\x10\x18') * z for x in range(128))) * z for y in range(64))
        c = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d)); open(p, 'wb').write(b'\x89PNG\r\n\x1a\n' + c(b'IHDR', struct.pack('>IIBBBBB', 128 * z, 64 * z, 8, 2, 0, 0, 0)) + c(b'IDAT', zlib.compress(rows)) + c(b'IEND', b''))
oled = Oled(); sent = [0]
def on_spi(u, ad, size, val):
    sent[0] += 1
    if not reg[0x40020C14] >> 2 & 1: oled.byte(val & 0xFF, reg[0x40020414] >> 6 & 1)       # CS=D2 低電位時有效；DC=B6
g['spi3_hook'] = on_spi
# 原廠韌體：模擬的外部快閃沒有檔案系統，直接當作已掛載（否則它會重開機去格式化）
if open(o.bin, 'rb').read(0x2C000)[0x8830:0x8834] == open('work/ns.bin', 'rb').read(0x8834)[0x8830:]:
    def mounted(u, ad, size, _): u.reg_write(g['UC_ARM_REG_R0'], 1); u.reg_write(g['UC_ARM_REG_PC'], u.reg_read(g['UC_ARM_REG_LR']))
    uc.hook_add(g['UC_HOOK_CODE'], mounted, begin=0x08028830, end=0x08028830)
def run(ms): return g['run'](ms)
def snap(): return bytes(oled.ram)
if __name__ == '__main__':
    ok = run(min(o.ms, 2500))
    if o.mode is not None: uc.mem_write(0x2000041C, bytes([o.mode])); uc.mem_write(0x2000041E, b'\1')
    ok = ok and run(max(0, o.ms - 2500)); print('正常執行' if ok else '停止', g['ticks'], 'ms；SPI3 bytes', sent[0], '螢幕資料', oled.n, '開啟', oled.on, '重置', g['resets'] or '無')
    print('初始化命令', bytes(oled.cmds[:50]).hex(' ')); print('模式', uc.mem_read(0x2000041C, 5).hex(' '))
    H = []
    for i in range(o.frames):
        if i: run(o.every)
        H.append(hashlib.md5(snap()).hexdigest()[:8])
        if o.png: oled.png('%s%02d.png' % (o.png, i))
    print('畫面', H)
    m = bytes(uc.mem_read(0x20000000, 0x9000)); k = snap()
    if any(k): print('與畫面相同的記憶體位置:', [hex(0x20000000 + i) for i in range(0, len(m) - 1024, 4) if m[i:i + 1024] == k][:3])
    for i in range(0, 0x100, 4):
        v = struct.unpack_from('<I', m, 0x1D4C + i)[0]
        if 0x20000000 <= v < 0x20020000: print('  u8g2+%#x -> %#x' % (i, v))
