#!/usr/bin/env python3
"""Enlarge Copland D11E4's early kernel memory pool so it boots with more RAM.

At start-up the microkernel maps every page of RAM before it has kernel
stacks; the records come from two fixed blocks in MemAllocatorGlobals
(ggKernelResidentBigBlockSpace, ggKernelResidentPageSpace), 256 KB each in
D11E4, about 24 bytes per 4 KB page for both. With 96 MB or more they fill,
the allocator makes a system call, and the kernel stops with
"Dispatcher: No kernel stacks available!" at "Microkernel initialization
starting...".

usage: patch_kpool.py GLOBALS.bin ALLOCATORS.bin KB [OUTDIR]
  GLOBALS.bin, ALLOCATORS.bin: MacBinary of System Libraries:MemAllocatorGlobals
  and :MemAllocators (hcopy -m). KB: new size of each kernel block, a multiple
  of 64 (2048 covers about 680 MB). Writes the patched MacBinary files to
  OUTDIR (default: next to the inputs, with .kpool appended).
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from macfrag import read_macbinary, crc16

OLD = 0x40000                      # D11E4: 256 KB per block

def macbinary_with_data(orig, data):
    h = bytearray(orig[:128])
    dlen = struct.unpack('>I', h[83:87])[0]
    assert len(data) == dlen
    h[124:126] = struct.pack('>H', crc16(bytes(h[:124])))
    return bytes(h) + data + orig[128 + len(data):]

def patch_globals(d, new):
    d = bytearray(d)
    assert d[:12] == b'Joy!peffpwpc'
    # section 0 (data): total size
    assert struct.unpack('>I', d[0x30:0x34])[0] == 8 + 4 * OLD, 'not D11E4'
    struct.pack_into('>I', d, 0x30, 8 + 2 * new + 2 * OLD)
    # loader exports: 5 symbols of 10 bytes at 0x12c, value at +4
    want = {b'ggKernelResidentBigBlockSpace': (8, 8),
            b'ggKernelResidentPageSpace': (8 + OLD, 8 + new),
            b'ggResidentBigBlockSpace': (8 + 2 * OLD, 8 + 2 * new),
            b'ggResidentPageSpace': (8 + 3 * OLD, 8 + 2 * new + OLD),
            b'ggDefaultGlobalSysAllocator': (0, 0)}
    # hash keys at 0x118 (name length in the high half), symbols at 0x12c
    strings = 0x60 + 0x38
    done = set()
    for i in range(5):
        ln = struct.unpack('>I', d[0x118 + 4 * i:0x11c + 4 * i])[0] >> 16
        e = 0x12c + 10 * i
        noff = struct.unpack('>I', d[e:e + 4])[0] & 0xffffff
        name = bytes(d[strings + noff:strings + noff + ln])
        old, nv = want[name]
        assert struct.unpack('>I', d[e + 4:e + 8])[0] == old, name
        struct.pack_into('>I', d, e + 4, nv)
        done.add(name)
    assert len(done) == 5, done
    return bytes(d)

def patch_allocators(d, new):
    d = bytearray(d)
    code = 0xda0
    # the kernel spaces' {address, size} pairs: lis r6,4 and lis r10,4
    for off, insn in ((0x440c, 0x3cc00004), (0x442c, 0x3d400004)):
        o = code + off
        assert struct.unpack('>I', d[o:o + 4])[0] == insn, hex(off)
        struct.pack_into('>I', d, o, (insn & 0xffff0000) | (new >> 16))
    return bytes(d)

def main():
    g, a, kb = sys.argv[1], sys.argv[2], int(sys.argv[3])
    out = sys.argv[4] if len(sys.argv) > 4 else None
    new = kb * 1024
    assert new % 0x10000 == 0 and new >= OLD
    for path, fn in ((g, patch_globals), (a, patch_allocators)):
        b = open(path, 'rb').read()
        mb = read_macbinary(b)
        nb = macbinary_with_data(b, fn(mb['data'], new))
        dst = os.path.join(out, os.path.basename(path)) if out else path + '.kpool'
        open(dst, 'wb').write(nb)
        print(dst)

if __name__ == '__main__':
    main()
