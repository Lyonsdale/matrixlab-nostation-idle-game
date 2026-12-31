"""把 esp_backup.py used 讀出的磁區組成整顆 4 MB 的備份，給 esp_flash.py restore 用。只在電腦上執行。
用法: python -X utf8 tools/make_flash_backup.py work/esp32_backup/used_<時間> [輸出，預設 work/esp32_backup/flash.bin]
used 只讀前 512 KB，其餘當成空白（FF）。**所以要核對**：印出的 8 段 MD5 必須和 `esp_backup.py info` 顯示的（ESP32 自己算的）完全相同；
不同代表後面也有內容，這份備份不完整，不可以用來還原。已有的檔案不會被覆蓋。
"""
import glob, hashlib, os, sys
if len(sys.argv) not in (2, 3): sys.exit(__doc__)
out = sys.argv[2] if len(sys.argv) == 3 else 'work/esp32_backup/flash.bin'
if os.path.exists(out): sys.exit('停止：%s 已經存在' % out)
b = bytearray(b'\xff' * 0x400000)
for f in sorted(glob.glob(os.path.join(sys.argv[1], 'sector_*.bin'))):
    a = int(os.path.basename(f)[7:13], 16); s = open(f, 'rb').read(); assert len(s) == 4096 and a % 4096 == 0 and a < 0x80000, f; b[a:a + 4096] = s; print('有內容 %#08x' % a)
open(out, 'wb').write(b); print('已存 %s，SHA-256 %s' % (out, hashlib.sha256(b).hexdigest()))
for i in range(8): print('  %#08x  %s' % (i << 19, hashlib.md5(b[i << 19:(i + 1) << 19]).hexdigest()))
