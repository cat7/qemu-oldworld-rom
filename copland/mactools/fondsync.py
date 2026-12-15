#!/usr/bin/env python3
"""Make font families visible to GetResource('FOND') on Copland D11E4.

Copland keeps the Fonts folder out of an application's resource chain: for
every family GetFNum knows, GetResource('FOND', id) returns nil (ResError 0),
with SetResLoad on or off.  Only the System file is in the chain (its FOND 0
is found).  Mac OS applications read FONDs directly: Office 98 builds its font
cache from them (SetResLoad(false) + GetResource + ReadPartialResource) and
crashes when none is found (Office library code+0x25a80, an uninitialized
offset).

This copies the FOND resources from Copland's own Preferences:FONDShadow
(Copland's copy of the Fonts folder's FONDs) into the System file, for every
ID the System file does not have.  Only the FOND records are copied; the
fonts themselves stay in the Fonts folder.  Rerun after adding fonts.

usage: fondsync.py SYSTEM.bin FONDSHADOW.bin OUT.bin   (MacBinary, hcopy -m)
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag


def main():
    sysp, shadowp, outp = sys.argv[1:4]
    mb = open(sysp, 'rb').read()
    m = macfrag.read_macbinary(mb)
    res = macfrag.read_resources(m['rsrc'])
    shadow = macfrag.read_resources(macfrag.read_macbinary(open(shadowp, 'rb').read())['rsrc'])
    have = {r[0] for r in res.get(b'FOND', [])}
    add = [r for r in shadow.get(b'FOND', []) if r[0] not in have]
    # attrs: keep the shadow's, minus 'changed' (0x02)
    res.setdefault(b'FOND', []).extend((rid, nm, attrs & ~0x02, d) for rid, nm, attrs, d in add)
    rsrc = macfrag.write_resources(res)
    h = bytearray(mb[:128])
    struct.pack_into('>I', h, 87, len(rsrc))
    struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    open(outp, 'wb').write(bytes(h) + pad(m['data']) + pad(rsrc))
    print('System: %d FONDs added (%s)' % (len(add), ', '.join(
        '%d %s' % (r[0], r[1].decode('mac_roman')) for r in add)))


if __name__ == '__main__':
    main()
