"""讀取 USB 識別用試用版韌體的結果並判讀（Windows，raw HID）。只讀取，不寫入、不刷機。
用法: python tools/usb_ident.py             等鍵盤出現後讀取
      python tools/usb_ident.py <檔案.bin>   重新判讀存下來的結果
"""
import os, struct, sys, time
CMD, SIZE = 0x7C, 226
PHASE = ['等鍵盤 USB 就緒', '等核心重置穩定', '切換主機模式', '找裝置', '確認接上', '匯流排重置', '等埠啟用', '等裝置恢復', '讀取識別資料', '完成']
XFER = ['成功', '裝置忙碌', '裝置拒絕', '傳輸錯誤', '逾時']; STAGE = ['送出請求', '接收資料', '結束確認']

def parse(b):
    f = struct.unpack_from('<4B4I6BI', b); d = dict(zip('ver phase result cycles core_id hprt_idle hprt_en hcint xfer stage dev_len man_len prod_len mps ms'.split(), f))
    d['dev'] = b[30:48]
    text = lambda o, n: b[o + 2:o + max(2, min(n, b[o]))].decode('utf-16-le', 'replace').rstrip('\0') if n >= 2 and b[o + 1] == 3 else ''
    d['man'], d['prod'] = text(48, d['man_len']), text(144 if d['ver'] == 1 else 128, d['prod_len'])
    if d['ver'] >= 2: d['diag'] = struct.unpack_from('<4I2B', b, 208)
    return d

def explain(d):
    r = d['result']; print('USB 核心 %#x；重置次數 %d；接上判斷 HPRT=%#x；重置後 HPRT=%#x' % (d['core_id'], d['cycles'], d['hprt_idle'], d['hprt_en']))
    if 'diag' in d: print('主機模式：%s，設定 %d 次；GUSBCFG=%#x GINTSTS=%#x GCCFG=%#x GRSTCTL=%#x' % ('%d ms 後進入' % d['diag'][4] if d['diag'][4] != 255 else '未進入', d['diag'][5], *d['diag'][:4]))
    if r & 32: return print('結論：主晶片的 USB 主機沒能啟動，這次無法判斷。')
    if not r & 1: return print('結論：A11/A12 上沒有偵測到 USB 裝置（D+=%d D-=%d）。' % (d['hprt_idle'] >> 10 & 1, d['hprt_idle'] >> 11 & 1))
    if not r & 2: return print('結論：線路有上拉，看起來像裝置，但重置後沒有啟用；可能不是真正的 USB 裝置。')
    sp = d['hprt_en'] >> 17 & 3
    if sp != 1: return print('結論：有 %s 裝置，不是 ESP32-C3（它是全速）。' % {2: '低速'}.get(sp, '未知速度'))
    if not r & 4: return print('結論：埠已啟用，但讀不到識別資料（%s：%s，HCINT=%#x）。' % (STAGE[d['stage']], XFER[d['xfer']], d['hcint']))
    v, p, ver = struct.unpack_from('<HHH', d['dev'], 8)
    print('VID:PID = %04X:%04X  版本 %#06x  廠商=%r  產品=%r' % (v, p, ver, d['man'], d['prod']))
    if (v, p) == (0x303A, 0x1001): print('結論：這是樂鑫晶片內建的 USB 序列埠/JTAG，確認 A11/A12 接到 ESP32-C3。')
    elif v == 0x303A: print('結論：樂鑫的裝置，但不是內建 USB；ESP32 正在執行自訂的 USB 程式。')
    else: print('結論：有 USB 裝置，但不是樂鑫的識別碼。')

def live():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nostation_read as n
    n.ALLOW.add((CMD, None))        # 試用版專用的讀取指令；原廠韌體不認得，會回失敗
    print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120; d = None; last = None
    while time.time() < end:
        try:
            d = d or n.Dev(); r = d.ask(CMD, bytes([0, 0]))
        except (SystemExit, OSError, TimeoutError):
            d = None; time.sleep(.7); continue
        if r[2] != 0xAA or r[4] != 2: sys.exit('鍵盤上執行的不是 USB 識別版，停止。')
        if r[5] != last: last = r[5]; print('  ' + PHASE[last])
        if last == 9: break
        time.sleep(.3)
    else: sys.exit('逾時：沒有等到完整結果。')
    b = bytearray()
    while len(b) < SIZE:
        r = d.ask(CMD, bytes([0, len(b)])); b += r[4:4 + r[3]]
        if not r[3]: break
    path = time.strftime('work/usb_ident_%Y%m%d_%H%M%S.bin'); open(path, 'wb').write(b); print('原始結果已存到', path); return bytes(b)

if __name__ == '__main__':
    explain(parse(open(sys.argv[1], 'rb').read() if len(sys.argv) > 1 else live()))
