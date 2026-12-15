#!/usr/bin/env python3
"""Give Copland D11E4's 68k _OSDispatch (trap A88F) a routine for selector
0x55, so 68k applications that call it no longer stop the machine.

Mac OS 7.5's Note Pad and Scrapbook call _OSDispatch selector 0x55 (a Process
Manager call, OSErr f(Ptr), made only when the Drag Manager is present) at
startup and ignore its result.  Copland's routine descriptor for A88F, in the
TrapTable library, lists 50 selectors (0x12..0x6a) without 0x50, 0x54 and
0x55, and Mixed Mode stops with "selector not found in RD, E->N ...
attempted selector = 0x55, trap-table vector = 0xA88F".

The descriptor is a 12-byte header and 20-byte routine records searched in
order; it cannot grow in place.  The patch copies it to the end of the data
section with one more record and points the A88F slot of gToolboxTrapTable
(the only reference to it) at the copy.  The new record for 0x55 is selector
0x3c's (WakeUpProcess, also OSErr f(Ptr), procInfo 0xe0): the pointer Note
Pad and Scrapbook pass is a routine, not a process serial number, so the
call returns an error, which they ignore, and the stack is cleaned up as for
any one-pointer OSDispatch call.

usage: patch_osdispatch.py TRAPTABLE.bin OUT.bin
  TRAPTABLE.bin: MacBinary of Mac OS Folder:System Libraries:68kEnvironment:
  TrapTable (hcopy -m).
"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag, pefedit
from pefx import PEF

RD = 0x9958                 # A88F routine descriptor in the data section
SLOT = 0x19f84              # gToolboxTrapTable[0x8f] (0x19d48 + 4 * 0x8f)
NEW_SEL, LIKE_SEL = 0x55, 0x3c


def main():
    src, dst = sys.argv[1:3]
    mb = open(src, 'rb').read()
    m = macfrag.read_macbinary(mb)
    p = PEF(m['data'])
    data = bytearray(p.data[1])
    if p.slots.get((1, SLOT)) != ('sec', 1) or struct.unpack('>I', data[SLOT:SLOT + 4])[0] != RD:
        sys.exit('TrapTable: A88F slot does not point at data+%#x (already patched?)' % RD)
    hdr = data[RD:RD + 12]
    assert hdr[:3] == b'\xaa\xfe\x07', hdr.hex()
    n = struct.unpack('>H', hdr[10:12])[0] + 1
    recs = [bytes(data[RD + 12 + 20 * k:RD + 32 + 20 * k]) for k in range(n)]
    sel = lambda r: struct.unpack('>I', r[16:20])[0]
    if any(sel(r) == NEW_SEL for r in recs):
        sys.exit('TrapTable: A88F already has selector %#x' % NEW_SEL)
    like = [r for r in recs if sel(r) == LIKE_SEL][0]
    new = like[:16] + struct.pack('>I', NEW_SEL)
    recs.append(new)
    recs.sort(key=sel)
    hdr = bytearray(hdr)
    struct.pack_into('>H', hdr, 10, len(recs) - 1)
    data += bytes((-len(data)) % 16)
    at = len(data)
    data += bytes(hdr) + b''.join(recs)
    struct.pack_into('>I', data, SLOT, at)

    c = pefedit.Container(m['data'])
    c.set_data_section(1, bytes(data))
    out = c.build()
    # check: the rebuilt container unpacks to the same data, same relocations
    q = PEF(out)
    assert q.data[1][:len(data)] == bytes(data) and q.slots == p.slots
    h = bytearray(mb[:128])
    struct.pack_into('>I', h, 83, len(out))
    struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    open(dst, 'wb').write(bytes(h) + pad(out) + pad(m['rsrc']))
    print('TrapTable: A88F descriptor moved to data+%#x, %d selectors (+%#x)' % (at, len(recs), NEW_SEL))


if __name__ == '__main__':
    main()
