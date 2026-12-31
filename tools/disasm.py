import struct,re,subprocess
B=0x8020000;d=open('work/ns.bin','rb').read()
t=subprocess.run(['arm-none-eabi-objdump','-D','-b','binary','-marm','-Mforce-thumb','--adjust-vma=0x8020000','work/ns.bin'],capture_output=True,text=True).stdout
def s(a):
    if not B<=a<B+len(d): return ''
    e=d.find(b'\0',a-B); x=d[a-B:e]
    return ' "%s"'%x.decode().strip() if len(x)>4 and all(9<=c<127 for c in x) else ''
out=[]
for l in t.splitlines():
    m=re.search(r'\[pc, #\d+\].*\(0x([0-9a-f]+)\)|@ \(?0x([0-9a-f]+)\)?',l)
    if m and 'pc' in l and 'ldr' in l:
        a=int(m.group(1) or m.group(2),16)
        if B<=a<B+len(d)-3:
            w=struct.unpack_from('<I',d,a-B)[0]; l+=' ==> 0x%08x%s'%(w,s(w))
    out.append(l)
open('work/ns.dis','w').write('\n'.join(out))
