#!/usr/bin/env python3
"""Make Copland the default system in a Power Mac 9500 NVRAM image.

Copland D11E4's NVRAM Fixer sets Open Firmware's boot-command to

    " kbd" find-device get-key-map device-end
    drop 4 + @ 40 and if BootMacOS then bye

so Copland (BootMacOS) starts only while Caps Lock is down, and every other
start, including Copland's own Restart, goes to the classic Mac OS.  This
replaces "@ 40 and" with "drop -1 " (same length, so nothing else in the
partition moves): BootMacOS then always runs, and the classic Mac OS is
started only if no disk has a Copland (Apple_MacOSPrep) partition.

usage: copland-default.py NVRAM.bin [--undo]
Edits the file in place; apply it to both the machine's nvram file and its
copland-nvram template.  Run only while no QEMU uses the file.
"""
import struct
import sys

OF, OF_SIZE = 0x1800, 0x800
BOOT_COMMAND = 0x58            # (address, length) of boot-command's string
CAPS = b'drop 4 + @ 40 and if'
ALWAYS = b'drop 4 + drop -1  if'
assert len(CAPS) == len(ALWAYS)


def checksum(of):
    z = bytearray(of)
    z[4:6] = b'\0\0'
    s = sum(struct.unpack('>%dH' % (OF_SIZE // 2), bytes(z)))
    while s >> 16:
        s = (s & 0xffff) + (s >> 16)
    return ~s & 0xffff


path, undo = sys.argv[1], '--undo' in sys.argv[2:]
old, new = (ALWAYS, CAPS) if undo else (CAPS, ALWAYS)
d = bytearray(open(path, 'rb').read())
of = d[OF:OF + OF_SIZE]
if of[:2] != b'\x12\x75' or struct.unpack('>H', of[4:6])[0] != checksum(of):
    sys.exit(f'{path}: no valid Open Firmware partition')
addr, length = struct.unpack('>HH', of[BOOT_COMMAND:BOOT_COMMAND + 4])
cmd = bytes(d[addr:addr + length])
if b'BootMacOS' not in cmd:
    sys.exit(f'{path}: boot-command does not start Copland: {cmd!r}')
if cmd.count(old) != 1:
    state = 'already set' if new in cmd else 'not the expected script'
    sys.exit(f'{path}: boot-command {state}: {cmd!r}')
i = addr + cmd.index(old)
d[i:i + len(old)] = new
struct.pack_into('>H', d, OF + 4, checksum(d[OF:OF + OF_SIZE]))
open(path, 'wb').write(d)
print(f'{path}: Copland', 'only with Caps Lock' if undo else 'by default')
