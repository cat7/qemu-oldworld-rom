#!/usr/bin/env python3
"""Dump HFS catalog leaf records for names: catdump.py IMG STARTBLOCK NAME ...
Shows raw catalog fields (e.g. the start-block fields catfix.py clears)."""
import struct, sys
img, start = sys.argv[1], int(sys.argv[2]); names = [n.encode('mac_roman') for n in sys.argv[3:]]
f = open(img, 'rb'); base = start * 512
def rd(o, n): f.seek(base + o); return f.read(n)
mdb = rd(1024, 512)
alblksiz = struct.unpack('>I', mdb[0x14:0x18])[0]; alblst = struct.unpack('>H', mdb[0x1C:0x1E])[0]
ext = struct.unpack('>6H', mdb[0x96:0xA2])
for i in (0, 2, 4):
    sb, cnt = ext[i], ext[i+1]
    for blk in range(sb, sb + cnt):
        for k in range(alblksiz // 512):
            node = rd(alblst * 512 + blk * alblksiz + k * 512, 512)
            if node[8] not in (0xFF,): continue
            n = struct.unpack('>H', node[10:12])[0]
            for r in range(n):
                ro = struct.unpack('>H', node[510-2*r:512-2*r])[0]
                kl = node[ro]; key = node[ro:ro+kl+1]
                nm = key[7:7+key[6]]
                do = ro + kl + 1; do += do & 1
                if nm in names and node[do] in (1, 2):
                    ln = 102 if node[do] == 2 else 70
                    print(nm.decode('mac_roman'), 'type', node[do], 'key', key.hex())
                    rec = node[do:do+ln]
                    for o in range(0, ln, 16): print('   %3d: %s' % (o, rec[o:o+16].hex(' ')))
