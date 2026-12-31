import sys,struct,collections
d=open(sys.argv[1],'rb').read(); print('size',len(d),'blocks',len(d)/512)
m={};fam=collections.Counter()
for i in range(0,len(d),512):
    b=d[i:i+512]; a,b2,fl,ad,n,no,tot,f=struct.unpack('<8I',b[:32])
    assert a==0x0A324655 and b2==0x9E5D5157
    fam[(hex(fl),hex(f),n,tot)]+=1; m[ad]=b[32:32+n]
print(fam); lo=min(m);hi=max(k+len(v) for k,v in m.items()); print(hex(lo),hex(hi))
out=bytearray(b'\xff'*(hi-lo))
for k,v in m.items(): out[k-lo:k-lo+len(v)]=v
open(sys.argv[2],'wb').write(out)
print('gaps',(hi-lo)-sum(map(len,m.values())))
print('vectors',[hex(x) for x in struct.unpack('<8I',out[:32])])
import math
for o in range(0,len(out),16384):
    c=collections.Counter(out[o:o+16384]);t=sum(c.values());print(hex(lo+o),round(-sum(v/t*math.log2(v/t) for v in c.values()),2),end=' | ')
print()
