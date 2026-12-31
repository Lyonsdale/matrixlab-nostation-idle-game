"""唯讀查詢 NOSTATION（Windows，raw HID）。白名單以外的指令一律拒送。
用法: python tools/nostation_read.py            查韌體資訊與狀態
      python tools/nostation_read.py --app      另讀回 App 前 128 KB，與原廠檔 work/ns.bin 比對
使用時請先關閉官方設定網頁，避免回覆互相干擾。
"""
import ctypes as C, struct, sys, time, subprocess
from ctypes import wintypes as W

# (擴充指令, 子指令)；None = 該指令沒有子指令限制。全部只讀，不寫快閃、不改設定、不重置。
ALLOW = {(0, None), (35, None), (58, None), (64, 0), (64, 2)}
APP_LEN = 0x20000                       # 只讀 0x08020000–0x0803FFFF

k = C.WinDLL('kernel32', use_last_error=True)
class OV(C.Structure): _fields_ = [('i', C.c_void_p), ('ih', C.c_void_p), ('o', W.DWORD), ('oh', W.DWORD), ('ev', W.HANDLE)]
k.CreateFileW.restype = W.HANDLE; k.CreateEventW.restype = W.HANDLE
for f, t in (('ReadFile', [W.HANDLE, C.c_void_p, W.DWORD, C.c_void_p, C.c_void_p]), ('WriteFile', [W.HANDLE, C.c_void_p, W.DWORD, C.c_void_p, C.c_void_p]),
             ('GetOverlappedResult', [W.HANDLE, C.c_void_p, C.c_void_p, W.BOOL]), ('WaitForSingleObject', [W.HANDLE, W.DWORD]),
             ('ResetEvent', [W.HANDLE]), ('CancelIo', [W.HANDLE]), ('CloseHandle', [W.HANDLE])): getattr(k, f).argtypes = t

def find():
    ps = "(Get-PnpDevice -PresentOnly | ? { $_.InstanceId -like 'HID\\VID_4D58&PID_5748&MI_02*' }).InstanceId"
    ids = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True).stdout.split()
    if len(ids) != 1: sys.exit('找不到唯一的 NOSTATION raw HID 介面: %r' % ids)
    return '\\\\?\\' + ids[0].replace('\\', '#') + '#{4d1e55b2-f16f-11cf-88cb-001111000030}'

class Dev:
    def __init__(s):
        s.h = k.CreateFileW(find(), 0xC0000000, 3, None, 3, 0x40000000, None)
        if s.h in (None, W.HANDLE(-1).value): sys.exit('開啟失敗，錯誤碼 %d' % C.get_last_error())
        s.ev = k.CreateEventW(None, True, False, None)
    def io(s, fn, buf, ms):
        o = OV(ev=s.ev); n = W.DWORD(); k.ResetEvent(s.ev)
        if not fn(s.h, buf, len(buf), None, C.byref(o)) and C.get_last_error() != 997: raise OSError(C.get_last_error())
        if k.WaitForSingleObject(s.ev, ms): k.CancelIo(s.h); k.GetOverlappedResult(s.h, C.byref(o), C.byref(n), True); return False
        return bool(k.GetOverlappedResult(s.h, C.byref(o), C.byref(n), True))
    def ask(s, cmd, body=b''):
        sub = body[0] if cmd == 64 else None
        if (cmd, sub) not in ALLOW: raise PermissionError('指令 %d/%s 不在唯讀白名單' % (cmd, sub))
        if (cmd, sub) == (64, 2):
            n, off = struct.unpack_from('<BI', body, 1)
            if n > 24 or off + n > APP_LEN: raise PermissionError('讀取範圍超出 App 區')
        pkt = (bytes([0, 0xFD, cmd]) + body).ljust(33, b'\0')
        if not s.io(k.WriteFile, C.create_string_buffer(pkt, 33), 500): raise TimeoutError('送出逾時')
        t = time.time() + 1
        while time.time() < t:
            b = C.create_string_buffer(33)
            if s.io(k.ReadFile, b, 500) and b.raw[1] == 0xFD and b.raw[2] == cmd: return b.raw[1:]
        raise TimeoutError('沒有回覆（指令 %d）' % cmd)

if __name__ == '__main__':
    d = Dev()
    for name, cmd, body in (('協議版本', 0, b''), ('韌體資訊', 64, b'\0'), ('螢幕模式', 58, b''), ('檔案系統', 35, b'')):
        try: r = d.ask(cmd, body)
        except TimeoutError as e: print(name, e); continue
        print(name, '成功' if r[2] == 0xAA else '狀態 %#x' % r[2], r.hex(' '))
        if cmd == 64:
            v, p, fam, date, sec, size = struct.unpack_from('<HHIIII', r, 3)
            print('  VID:PID %04X:%04X  family %#x  日期欄 %#x  秒數欄 %#x  大小欄 %d' % (v, p, fam, date, sec, size))
    if '--app' in sys.argv:
        ref = open('work/ns.bin', 'rb').read()[:APP_LEN]; out = bytearray(); t0 = time.time()
        while len(out) < APP_LEN:
            off = len(out); n = min(24, APP_LEN - off - 1)      # 韌體要求結尾 < 0x08040000
            if n <= 0: break
            r = d.ask(64, struct.pack('<BBI', 2, n, off))
            out += r[4:4 + n]
        open('work/app_readback.bin', 'wb').write(out)
        diff = [i for i in range(len(out)) if out[i] != ref[i]]
        print('讀回 %d bytes，%.1f 秒；與原廠檔不同的位元組: %d' % (len(out), time.time() - t0, len(diff)), [hex(0x08020000 + i) for i in diff[:12]])
