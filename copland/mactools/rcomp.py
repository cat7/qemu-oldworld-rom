#!/usr/bin/env python3
"""Report compressed resources in MacBinary files: rcomp.py FILE.bin ...
(count, dcmp ids, types; see rsrcdcmp.py).  Also importable: res(path) yields (type, id, attrs, data).  No rsrcfork needed."""
import struct,sys
def res(path):
    d=open(path,'rb').read(); dl,rl=struct.unpack('>II',d[83:91]); rs=d[128+((dl+127)//128*128):][:rl]
    do,mo,dlen,mlen=struct.unpack('>IIII',rs[:16]); mp=rs[mo:mo+mlen]
    tlo,nlo=struct.unpack('>HH',mp[24:28]); n=struct.unpack('>H',mp[tlo:tlo+2])[0]+1
    for i in range(n):
        t,c,o=struct.unpack('>4sHH',mp[tlo+2+8*i:tlo+10+8*i])
        for j in range(c+1):
            rid,no,a,off3=struct.unpack('>hHB3s',mp[tlo+o+12*j:tlo+o+12*j+8]); off=int.from_bytes(off3,'big')
            ln=struct.unpack('>I',rs[do+off:do+off+4])[0]; dat=rs[do+off+4:do+off+4+ln]
            yield t.decode('mac_roman'),rid,a,dat
def main():
  for p in sys.argv[1:]:
    allr=list(res(p)); comp=[(t,i) for t,i,a,d in allr if a&1 or d[:4]==b'\xa8\x9f\x65\x72']
    dc=set(struct.unpack('>h',d[12:14])[0] if d[8]&1 else d[9] for t,i,a,d in allr if d[:4]==b'\xa8\x9f\x65\x72')
    print(p, len(allr),'resources,',len(comp),'compressed; dcmp ids',dc, sorted(set(t for t,i in comp)))

if __name__ == '__main__':
    main()
