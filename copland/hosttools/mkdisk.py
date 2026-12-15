#!/usr/bin/env python3
"""Make an Apple-partitioned disk image: block 0 and the Apple_Driver43
partition copied from a donor image, then one Apple_HFS partition filling
the rest.

usage: mkdisk.py DONOR OUT SIZE_MB
"""
import struct, sys

BS = 512
donor, out, size_mb = sys.argv[1], sys.argv[2], int(sys.argv[3])
total = size_mb * 1024 * 1024 // BS

d = open(donor, 'rb')
blk0 = bytearray(d.read(BS))
assert blk0[:2] == b'ER', 'donor has no driver descriptor map'

entries = []
i = 1
while True:
    d.seek(i * BS)
    e = d.read(BS)
    if e[:2] != b'PM':
        break
    entries.append(e)
    n = struct.unpack('>I', e[4:8])[0]
    i += 1
    if i > n:
        break

drv = next(e for e in entries if e[48:80].rstrip(b'\0') == b'Apple_Driver43')
drv_start, drv_len = struct.unpack('>II', drv[8:16])
d.seek(drv_start * BS)
drv_data = d.read(drv_len * BS)

# layout: map at 1..63, driver at 64, HFS after it
DRV = 64
HFS = DRV + drv_len
hfs_len = total - HFS


def entry(start, length, name, ptype, data_len, status, extra=b''):
    e = bytearray(BS)
    e[0:2] = b'PM'
    struct.pack_into('>III', e, 4, 3, start, length)
    e[16:16 + len(name)] = name
    e[48:48 + len(ptype)] = ptype
    struct.pack_into('>IIII', e, 80, 0, data_len, status, 0)
    return e


img = open(out, 'wb')
img.truncate(total * BS)

struct.pack_into('>I', blk0, 4, total)       # sbBlkCount
# point the first driver descriptor at the new driver location
struct.pack_into('>I', blk0, 18, DRV)        # ddBlock
img.seek(0)
img.write(blk0)

e1 = entry(1, 63, b'Apple', b'Apple_partition_map', 63, 0x37)
e2 = bytearray(drv)
struct.pack_into('>II', e2, 4, 3, DRV)
e3 = entry(HFS, hfs_len, b'MacOS', b'Apple_HFS', hfs_len, 0x40000037)
for n, e in enumerate((e1, e2, e3), 1):
    img.seek(n * BS)
    img.write(e)
img.seek(DRV * BS)
img.write(drv_data)
img.close()
print(f'{out}: {total} blocks, driver {DRV}+{drv_len}, HFS {HFS}+{hfs_len}')
