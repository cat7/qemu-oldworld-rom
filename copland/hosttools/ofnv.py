#!/usr/bin/env python3
"""Print or set Open Firmware 1.0.x variables in an old-world 8 KB NVRAM
image (OF partition at 0x1800, 0x800 bytes; layout as in DingusPPC's
ofnvram.cpp).

usage: ofnv.py NVRAM                      print all variables
       ofnv.py NVRAM name=value ...       set string/int variables
"""
import struct, sys

BASE, SIZE = 0x1800, 0x800
FLAGS = ["little-endian?", "real-mode?", "auto-boot?", "diag-switch?",
         "fcode-debug?", "oem-banner?", "oem-logo?", "use-nvramrc?"]
INTS = {"real-base": 0x10, "real-size": 0x14, "virt-base": 0x18,
        "virt-size": 0x1C, "load-base": 0x20, "pci-probe-list": 0x24,
        "screen-#columns": 0x28, "screen-#rows": 0x2C, "selftest-#megs": 0x30}
STRS = {"boot-device": 0x34, "boot-file": 0x38, "diag-device": 0x3C,
        "diag-file": 0x40, "input-device": 0x44, "output-device": 0x48,
        "oem-banner": 0x4C, "oem-logo": 0x50, "nvramrc": 0x54,
        "boot-command": 0x58}

path = sys.argv[1]
img = bytearray(open(path, 'rb').read())
buf = img[BASE:BASE + SIZE]
assert struct.unpack('>H', buf[0:2])[0] == 0x1275 and buf[2] == 5, 'no OF config'


def w16(o):
    return struct.unpack('>H', buf[o:o + 2])[0]


def checksum():
    acc = sum(struct.unpack('>%dH' % (SIZE // 2), bytes(buf)))
    return (acc + (acc >> 16)) & 0xffff


def get_str(name):
    off, ln = w16(STRS[name]), w16(STRS[name] + 2)
    return bytes(buf[off - BASE:off - BASE + ln]).decode('latin-1')


def set_str(name, value):
    value = value.replace('\n', '\r').encode('latin-1')
    off, ln = w16(STRS[name]), w16(STRS[name] + 2)
    if len(value) <= ln:
        # fits: overwrite in place (strings may share storage)
        buf[off - BASE:off - BASE + len(value)] = value
        struct.pack_into('>H', buf, STRS[name] + 2, len(value))
        return
    here, top = w16(6), w16(8)
    new_top = top + ln - len(value)
    assert new_top >= here, 'no room in the heap'
    # close the old string's gap: everything below it moves up by ln
    seg = bytes(buf[top - BASE:off - BASE])
    buf[top + ln - BASE:off + ln - BASE] = seg
    for o in STRS.values():
        so = w16(o)
        if so < off:
            struct.pack_into('>H', buf, o, so + ln)
    buf[new_top - BASE:new_top - BASE + len(value)] = value
    struct.pack_into('>HH', buf, STRS[name], new_top, len(value))
    struct.pack_into('>H', buf, 8, new_top)


if len(sys.argv) == 2:
    flags = struct.unpack('>I', buf[12:16])[0]
    for i, f in enumerate(FLAGS):
        print(f'{f:16} {"true" if flags & (0x80000000 >> i) else "false"}')
    for n, o in INTS.items():
        print(f'{n:16} 0x{struct.unpack(">I", buf[o:o + 4])[0]:x}')
    for n in STRS:
        v = get_str(n)
        print(f'{n:16} {v if n != "nvramrc" else f"({len(v)} bytes)"}')
    print(f'checksum ok: {checksum() == 0xffff}')
    sys.exit()

for arg in sys.argv[2:]:
    name, value = arg.split('=', 1)
    if name in STRS:
        set_str(name, value)
    elif name in INTS:
        struct.pack_into('>I', buf, INTS[name], int(value, 0))
    elif name in FLAGS:
        flags = struct.unpack('>I', buf[12:16])[0]
        bit = 0x80000000 >> FLAGS.index(name)
        flags = flags | bit if value == 'true' else flags & ~bit
        struct.pack_into('>I', buf, 12, flags)
    else:
        sys.exit(f'unknown variable {name}')
struct.pack_into('>H', buf, 4, 0)
struct.pack_into('>H', buf, 4, ~checksum() & 0xffff)
img[BASE:BASE + SIZE] = buf
open(path, 'wb').write(img)
print('written; checksum ok:', checksum() == 0xffff)
