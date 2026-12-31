"""從你自己下載的原廠韌體取出編譯要用的檔案。用法: python -X utf8 tools/get_stock.py <nostation_20251117.uf2>
倉庫不附原廠韌體，請到 Matrix Lab 官方說明書的「固件更新」一節下載。只接受這一個版本：外掛用到的位址全部只適用於它。
產物（都不進版本控制）：firmware/nostation_20251117.uf2、firmware/vial.json（網頁用的鍵盤定義）、work/ns.bin（從 0x08020000 開始的內容）
"""
import hashlib, lzma, os, struct, sys
SHA = '349020EC124B5B724A98C6AEC115B9DEE9C6C72AEBF4D925AF31A0C37436CB4F'
if len(sys.argv) != 2: sys.exit(__doc__)
u = open(sys.argv[1], 'rb').read()
if hashlib.sha256(u).hexdigest().upper() != SHA: sys.exit('停止：不是 nostation_20251117.uf2（SHA-256 不符）。別的版本位址不同，不能直接用。')
b = b''
for i in range(0, len(u), 512):
    m0, m1, _, a, n, _, _, fam = struct.unpack_from('<8I', u, i)
    assert (m0, m1, fam, n, a) == (0x0A324655, 0x9E5D5157, 0x57755A57, 256, 0x08020000 + len(b)); b += u[i + 32:i + 288]
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))      # 先讀完檔案再換資料夾，相對路徑才不會錯
for d in ('firmware', 'work/build', 'work/flash', 'work/settings', 'work/espdisk'): os.makedirs(d, exist_ok=True)
open('firmware/nostation_20251117.uf2', 'wb').write(u); open('work/ns.bin', 'wb').write(b)
open('firmware/vial.json', 'wb').write(lzma.LZMADecompressor().decompress(b[0x27D44:0x27D44 + 1800]))
print('完成：work/ns.bin %d bytes、firmware/vial.json' % len(b))
