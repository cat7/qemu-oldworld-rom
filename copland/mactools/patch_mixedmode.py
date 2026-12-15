#!/usr/bin/env python3
"""Make Copland D11E4's Mixed Mode pass the transition vector in r12 when
68k code calls a native routine descriptor.

The PowerPC calling convention used by Mac OS passes the address of the
transition vector (TVector) of an indirectly called routine in r12; code
that builds its own TVectors at run time relies on it.  Every call site in
Copland's Mixed Mode does this except one: the path that runs a native
routine for the 68k emulator (code+0x1b70..0x1ba0) loads the TVector into
r13 and calls it with r12 holding anything.  Microsoft Office 98 installs
run-time thunks as window/control definition procedures; the first one
called from 68k code reads its data through r12, gets a kernel address as
its TOC and stops the machine (Excel and Word at launch).

The patch uses r12 instead of r13 on that path (r13 is reloaded after the
call, so nothing else changes):

  code+0x1b7c  lwz r13,8(r29)  -> lwz r12,8(r29)
  code+0x1b84  mr r13,r18      -> mr r12,r18
  code+0x1b8c  cmplwi r13,0    -> cmplwi r12,0
  code+0x1b94  lwz r0,0(r13)   -> lwz r0,0(r12)
  code+0x1b98  lwz r2,4(r13)   -> lwz r2,4(r12)

usage: patch_mixedmode.py MIXEDMODE.bin OUT.bin
  MIXEDMODE.bin: MacBinary of Mac OS Folder:System Libraries:68kEnvironment:
  MixedMode (hcopy -m).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag
from patch_office98 import codebase, put

PATCHES = [
    (0x1b7c, 0x81bd0008, 0x819d0008),
    (0x1b84, 0x7e4d9378, 0x7e4c9378),
    (0x1b8c, 0x280d0000, 0x280c0000),
    (0x1b94, 0x800d0000, 0x800c0000),
    (0x1b98, 0x804d0004, 0x804c0004),
]


def main():
    src, dst = sys.argv[1:3]
    b = bytearray(open(src, 'rb').read())
    m = macfrag.read_macbinary(bytes(b))
    base = codebase(b, m, 'MixedMode')
    for off, old, new in PATCHES:
        put(b, base, off, old, new, 'MixedMode')
    open(dst, 'wb').write(b)


if __name__ == '__main__':
    main()
