#!/usr/bin/env python3
"""Clamp every date on an HFS volume to at most a given day (Copland
rejects catalog records modified "before" they were created, and files
from its future).

usage: hfsdates.py IMAGE PART_START_BLOCK YYYY-MM-DD
  PART_START_BLOCK: the HFS partition's first 512-byte block (0 for a bare
  volume).
"""
import datetime, struct, sys

img, start, day = sys.argv[1], int(sys.argv[2]), sys.argv[3]
limit = int((datetime.datetime.fromisoformat(day) -
             datetime.datetime(1904, 1, 1)).total_seconds())
f = open(img, 'r+b')
base = start * 512


def rd(off, n):
    f.seek(base + off); return f.read(n)


def wr(off, data):
    f.seek(base + off); f.write(data)


mdb = bytearray(rd(1024, 512))
assert mdb[:2] == b'BD', 'not an HFS volume'
alblksiz = struct.unpack('>I', mdb[0x14:0x18])[0]
alblst = struct.unpack('>H', mdb[0x1C:0x1E])[0]
changed = 0


def clamp(buf, off):
    global changed
    v = struct.unpack('>I', buf[off:off + 4])[0]
    if v > limit:
        struct.pack_into('>I', buf, off, limit)
        changed += 1


for o in (0x02, 0x06, 0x40):            # drCrDate, drLsMod, drVolBkUp
    clamp(mdb, o)
wr(1024, bytes(mdb))

# catalog file extents (first extent record only: fine for a new volume)
ext = struct.unpack('>6H', mdb[0x96:0xA2])
runs = [(ext[i], ext[i + 1]) for i in (0, 2, 4) if ext[i + 1]]


def node_offsets():
    for sb, cnt in runs:
        for blk in range(sb, sb + cnt):
            o = alblst * 512 + blk * alblksiz
            for k in range(alblksiz // 512):
                yield o + k * 512


for off in node_offsets():
    node = bytearray(rd(off, 512))
    if node[8] != 0xFF:                  # leaf nodes only
        continue
    nrecs = struct.unpack('>H', node[10:12])[0]
    for r in range(nrecs):
        ro = struct.unpack('>H', node[510 - 2 * r:512 - 2 * r])[0]
        keylen = node[ro]
        do = ro + keylen + 1
        do += do & 1
        t = node[do]
        if t == 1:                       # folder
            for o in (10, 14, 18):
                clamp(node, do + o)
        elif t == 2:                     # file
            for o in (44, 48, 52):
                clamp(node, do + o)
    wr(off, bytes(node))
f.close()
print(f'{changed} dates clamped to {day}')
