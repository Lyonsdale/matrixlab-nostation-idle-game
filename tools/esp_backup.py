"""ESP32 備份計畫的電腦端工具（Windows，raw HID）。計畫見 docs/build.md。
用法: python tools/esp_backup.py log              第 1 階段：等鍵盤出現後，讀取 ESP32 的開機訊息
      python tools/esp_backup.py info             第 2 階段：讀取保護狀態、容量與整顆快閃是否空白
      python tools/esp_backup.py used             讀出前 512 KB 有內容的磁區，存到 work/esp32_backup/
      python tools/esp_backup.py log|info <檔案.bin>   重新判讀存下來的結果
只讀取，不寫入 ESP32。訊息可能含 WiFi 名稱等私人資料，只存在本機 work/。
"""
import hashlib, itertools, os, re, struct, sys, time
CMD = 0x7B
F = '<4BIHHII8B3H'; N = struct.calcsize(F)
KEYS = 'ver phase result cycles ms log_len reboot_at hprt hcint xfer step ep_in cdc_itf cfg_val cfg_len reenum toggles vid pid packets'.split()
PHASE = ['等鍵盤 USB 就緒', '等核心重置穩定', '切換主機模式', '找 ESP32', '確認接上', '匯流排重置', '等埠啟用', '等裝置恢復', '連線', '重開機前先聽', '重開機中', '收開機訊息', '完成']
STEP = ['', '讀裝置描述元', '設定位址', '讀設定描述元', '啟用裝置', '設定控制線', '完成']

def squeeze(t):
    """連續重複的行合併成一行"""
    return '\n'.join(k if n == 1 else '%s   （連續 %d 次）' % (k, n) for k, n in ((k, len(list(g))) for k, g in itertools.groupby(t.split('\n'))))

def explain(b):
    d = dict(zip(KEYS, struct.unpack_from(F, b))); r = d['result']; log = b[N:N + d['log_len']]
    before, after = log[:d['reboot_at']], log[d['reboot_at']:]
    print('匯流排重置 %d 次；重新連線 %d 次；收到 %d 個封包、%d bytes' % (d['cycles'], d['reenum'], d['packets'], len(log)))
    if d['toggles']: print('注意：有 %d 個封包因不同步而遺失，每個最多 64 bytes，訊息可能缺一小段' % d['toggles'])
    if r & 32: return print('結論：主晶片的 USB 主機沒能啟動，無法判斷。')
    if r & 64: return print('結論：對面不是 ESP32-C3 內建 USB（%04X:%04X）。' % (d['vid'], d['pid']))
    if not r & 8: return print('結論：沒能完成連線，停在「%s」（結果 %d，HCINT=%#x）。' % (STEP[d['step']], d['xfer'], d['hcint']))
    if not r & 16: return print('結論：已連線，但沒有成功要求重開機。')
    show = lambda t: re.sub(r'\x1b\[[0-9;]*m', '', t.decode('utf-8', 'backslashreplace')).replace('\r', '')
    if before: print('---- 重開機前，它自己送出的訊息\n' + squeeze(show(before)))
    if after: print('---- 重開機後的訊息\n' + squeeze(show(after)))
    if r & 128: print('（訊息太多，記錄空間已滿，後面的沒有收下）')
    t = show(log); print('----')         # 重開機前後都要看：一直重試的 ESP32 早就在說話了
    if not log: return print('結論：什麼都沒說。無法判斷裡面有沒有韌體（訊息可能被關掉，或走別的腳位）。')
    if re.search(r'invalid header: 0xffffffff', t): return print('結論：快閃開頭是空白的，ESP32 裡沒有可執行的韌體，目前沒有作用。')
    if 'invalid header' in t: return print('結論：快閃開頭不是有效韌體，ESP32 目前無法正常執行。')
    if 'waiting for download' in t: return print('結論：ESP32 停在下載模式，沒有執行韌體。')
    for k, n in (('Project name', '韌體名稱'), ('App version', '版本'), ('Compile time', '編譯時間'), ('ESP-IDF', '開發框架')):
        m = re.search(re.escape(k) + r':?\s*(.+)', t)
        if m: print('  %s：%s' % (n, m.group(1).strip()))
    if re.search(r'(?i)flash encryption.{0,20}enabled', t): print('  注意：訊息提到快閃加密已啟用')
    if re.search(r'Project name|App version|boot: ', t): return print('結論：ESP32 裡有韌體，而且會正常開機。它是否做了有用的事，要看上面的內容。')
    print('結論：有開機訊息，但看不出執行了什麼韌體。')

def live():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nostation_read as n
    n.ALLOW.add((CMD, None))        # 試用版專用的讀取指令；原廠韌體不認得，會回失敗
    print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120; d = None; last = None; log = bytearray()
    def pull(sub, off, size):
        o = bytearray()
        while len(o) < size:
            r = d.ask(CMD, struct.pack('<BH', sub, off + len(o)))
            if r[2] != 0xAA or not r[3]: break
            o += r[4:4 + r[3]]
        return bytes(o[:size])
    while time.time() < end:
        try:
            d = d or n.Dev(); st = pull(0, 0, N)
            if len(st) < N or st[0] != 1: sys.exit('鍵盤上執行的不是讀取開機訊息的版本，停止。')
            size = struct.unpack_from('<H', st, 8)[0]
            if st[1] != last: last = st[1]; print('  %5.1f 秒  %s（已收到 %d bytes）' % (struct.unpack_from('<I', st, 4)[0] / 1000, PHASE[last], size))
            log += pull(1, len(log), size - len(log))       # 邊收邊讀，鍵盤提早返回也不會全丟
            if last == 12: break
            time.sleep(.2)
        except (SystemExit, OSError, TimeoutError) as e:
            if isinstance(e, SystemExit) and '不是讀取' in str(e): raise
            if log: print('鍵盤提早離線，先用已收到的內容。'); break
            d = None; time.sleep(.7)
    else: sys.exit('逾時：沒有等到結果。')
    b = st + bytes(log); path = time.strftime('work/esp_log_%Y%m%d_%H%M%S.bin'); open(path, 'wb').write(b); print('原始結果已存到', path); return b

ICMD, ISIZE = 0x7A, 948
IPHASE = PHASE[:9] + ['選擇下載模式', '重開機進下載模式', '等下載程式', '查詢中', '離開下載模式', '完成']
OPN = {8: '建立連線', 0x14: '查保護狀態', 0x0A: '讀暫存器', 9: '關看門狗', 0x0D: '設定快閃', 0x0B: '設定快閃大小', 0x0E: '讀快閃', 0x13: '計算校驗碼'}
FLAGS = {0: '安全開機', 2: '安全下載模式', 6: '軟體停用 JTAG', 7: '永久停用 JTAG', 8: '停用 USB', 9: '下載模式停用資料快取', 10: '下載模式停用指令快取'}

def explain_info(b):
    ver, ph, q, ent, cyc, ren, tog, secl, res, tlen, ms, eop, est, eco, xf = struct.unpack_from('<8B2HI4B', b)
    sec = b[20:44]; e3, e4, size, chunks, done, ckb = struct.unpack_from('<3I2BH', b, 44)
    samp = [b[60 + 64 * i:124 + 64 * i] for i in range(3)]; md5 = [b[252 + 16 * i:268 + 16 * i] for i in range(16)]; tms = struct.unpack_from('<16H', b, 508)
    text = squeeze(b[540:540 + tlen].decode('utf-8', 'backslashreplace').replace('\r', '')).strip()
    print('經過 %.1f 秒；要求進下載模式 %d 次；重新連線 %d 次；結束時已離開下載模式：%s' % (ms / 1000, ent, ren, '是' if res & 4096 else '否（拔插電源即恢復）'))
    if text: print('---- ESP32 的文字\n' + text + '\n----')
    if res & 256: return print('結論：主晶片的 USB 主機沒能啟動，無法判斷。')
    if res & 512: return print('結論：對面不是 ESP32-C3 內建 USB。')
    if not res & 4: return print('結論：沒能和下載程式建立連線，無法判斷快閃內容。')
    if secl:
        fl, crypt = struct.unpack_from('<IB', sec); on = [n for k, n in FLAGS.items() if fl >> k & 1]
        print('保護狀態：%s；快閃加密：%s（計數 %d）；晶片代號 %d、版本 %d' % ('、'.join(on) or '都沒有啟用', '啟用' if bin(crypt).count('1') & 1 else '未啟用', crypt, *struct.unpack_from('<II', sec, 12)))
    if res & 16: return print('結論：啟用了安全下載模式，不能讀取快閃，停止。')
    if size: print('快閃容量：%d MB%s' % (size >> 20, '' if res & 32 else '（晶片沒有標示，先當 4 MB 計算）'))
    ids = struct.unpack_from('<2I', b, 940); good = [i not in (0, 0xFFFFFF) for i in ids]
    print('快閃型號：計算前 %06X、計算後 %06X%s' % (*ids, '（容量代碼 %d MB）' % ((1 << (ids[0] >> 16)) >> 20) if good[0] and 0x14 <= ids[0] >> 16 <= 0x18 else ''))
    if done:
        for a, s in zip((0, 0x8000, 0x10000), samp): print('  位址 %#07x 開頭 64 bytes：%s' % (a, '全部空白' if s == b'\xff' * 64 else s[:16].hex(' ') + ' …'))
    blank = hashlib.md5(b'\xff' * (ckb * 1024)).digest(); used = [i for i in range(done) if md5[i] != blank]
    if done: print('已計算 %d / %d 段（每段 %d KB，平均 %d 毫秒）' % (done, chunks, ckb, sum(tms[:done]) // done))
    for i in used: print('  有內容：%#08x–%#08x  MD5 %s' % (i * ckb * 1024, (i + 1) * ckb * 1024 - 1, md5[i].hex()))
    if res & 1024: print('有指令失敗：%s（狀態 %#x，原因 %#x）' % (OPN.get(eop, hex(eop)), est, eco))
    if not good[0]: return print('結論：快閃晶片沒有回報型號，可能沒接通。讀到的內容不可信，不能判定是空白。')
    if used: print('結論：快閃裡有內容，寫入之前要先備份。')
    elif res & 64 and ids[0] != ids[1]: print('結論：計算前後的快閃型號不一致，中途可能失聯，結果不可信，要重做。')
    elif res & 64: print('結論：整顆快閃都是空白的，沒有東西需要備份。' if res & 32 else '結論：檢查過的 4 MB 都是空白的，但容量沒有標示，不能保證涵蓋整顆。')
    elif done: print('結論：檢查過的部分都是空白，但還沒查完，不能確定整顆。')
    else: print('結論：沒有算出校驗碼，無法確定整顆是否空白。')

def live_info():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nostation_read as n
    n.ALLOW.add((ICMD, None))       # 試用版專用的讀取指令；原廠韌體不認得，會回失敗
    print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120; d = None; last = None; b = b''
    def pull(size):
        o = bytearray()
        while len(o) < size:
            r = d.ask(ICMD, struct.pack('<BH', 0, len(o)))
            if r[2] != 0xAA or not r[3]: break
            o += r[4:4 + r[3]]
        return bytes(o)
    while time.time() < end:
        try:
            d = d or n.Dev(); h = pull(60)
            if len(h) < 60 or h[0] != 2: sys.exit('鍵盤上執行的不是查詢版，停止。')
            b = pull(ISIZE)                                 # 每次都留一份，鍵盤提早返回也有部分結果
            k = (b[1], b[57])
            if k != last: last = k; print('  %5.1f 秒  %s%s' % (struct.unpack_from('<I', b, 12)[0] / 1000, IPHASE[b[1]], '（第 %d / %d 段）' % (b[57], b[56]) if b[57] else ''))
            if b[1] == 14: break
            time.sleep(.2)
        except (SystemExit, OSError, TimeoutError) as e:
            if isinstance(e, SystemExit) and '不是查詢版' in str(e): raise
            if b: print('鍵盤提早離線，先用已收到的內容。'); break
            d = None; time.sleep(.7)
    else: sys.exit('逾時：沒有等到結果。')
    path = time.strftime('work/esp_info_%Y%m%d_%H%M%S.bin'); open(path, 'wb').write(b); print('原始結果已存到', path); return b

SCAN = 28 + 128 * 16
def check_used(scan, data, out=None):
    ver, scanned, used, stored = scan[:4]; sec = scan[8:28]; md5 = [scan[28 + 16 * i:44 + 16 * i] for i in range(128)]
    print('已掃描 %d / 128 個磁區；有內容 %d 個；讀出 %d 個' % (scanned, used, stored)); ok = 0
    ff = hashlib.md5(b'\xff' * 4096).digest(); print('有內容的磁區：', ' '.join('%#x' % (i * 4096) for i in range(scanned) if md5[i] != ff) or '無')
    for k in range(stored):
        s = data[k * 4096:k * 4096 + 4096]; good = hashlib.md5(s).digest() == md5[sec[k]]; ok += good
        if not good: print('  %#07x 核對不符！' % (sec[k] * 4096))
        elif out: open('%s/sector_%06x.bin' % (out, sec[k] * 4096), 'wb').write(s)
    print('與 ESP32 自己計算的校驗碼相符：%d / %d' % (ok, stored))
    if scanned < 128: print('注意：沒有掃描完。')
    if used > stored: print('注意：還有 %d 個磁區沒讀出來。' % (used - stored))
    return scanned == 128 and used == stored == ok

def live_used():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nostation_read as n
    n.ALLOW.add((ICMD, None))
    print('等待鍵盤（最多 120 秒）…'); end = time.time() + 120; d = None; last = None; rep = scan = b''; data = bytearray()
    def pull(sub, off, size):
        o = bytearray()
        while len(o) < size:
            r = d.ask(ICMD, struct.pack('<BI', sub, off + len(o))[:4])
            if r[2] != 0xAA or not r[3]: break
            o += r[4:4 + r[3]]
        return bytes(o[:size])
    while time.time() < end:
        try:
            d = d or n.Dev(); h = pull(1, 0, 28)
            if len(h) < 28 or h[0] != 1: sys.exit('鍵盤上執行的不是讀出磁區的版本，停止。')
            rep = pull(0, 0, ISIZE); scan = pull(1, 0, SCAN); size = struct.unpack_from('<I', scan, 4)[0]
            k = (rep[1], scan[1] // 32, scan[3])
            if k != last: last = k; print('  %5.1f 秒  %s，已掃描 %d、已讀出 %d 個磁區' % (struct.unpack_from('<I', rep, 12)[0] / 1000, IPHASE[rep[1]], scan[1], scan[3]))
            data += pull(2, len(data), min(size - len(data), 8192))     # 邊讀邊存，鍵盤提早返回也有部分結果
            if rep[1] == 14 and len(data) >= size: break
            time.sleep(.05)
        except (SystemExit, OSError, TimeoutError) as e:
            if isinstance(e, SystemExit) and '不是讀出' in str(e): raise
            if scan: print('鍵盤提早離線，先用已收到的內容。'); break
            d = None; time.sleep(.7)
    else: sys.exit('逾時：沒有等到結果。')
    out = time.strftime('work/esp32_backup/used_%Y%m%d_%H%M%S'); os.makedirs(out)
    for f, b in (('report.bin', rep), ('scan.bin', scan), ('data.bin', data)): open(out + '/' + f, 'wb').write(b)
    print('已存到', out); ids = struct.unpack_from('<2I', rep, 940); print('快閃型號：讀取前 %06X、讀取後 %06X' % ids)
    full = check_used(scan, bytes(data), out)
    print('結論：', '前 512 KB 有內容的部分都已完整備份。' if full and ids[0] == ids[1] and ids[0] not in (0, 0xFFFFFF) else '備份不完整，要再讀一次。')

if __name__ == '__main__':
    if sys.argv[1:] == ['used']: sys.exit(live_used())
    if len(sys.argv) < 2 or sys.argv[1] not in ('log', 'info'): sys.exit(__doc__)
    show, get = (explain, live) if sys.argv[1] == 'log' else (explain_info, live_info)
    show(open(sys.argv[2], 'rb').read() if len(sys.argv) > 2 else get())
