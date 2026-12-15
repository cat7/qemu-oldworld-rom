#!/usr/bin/env python3
"""Set an application's memory partition (SIZE resources), like Get Info.

Sets the preferred size of every SIZE resource (-1, the user's setting, and 0)
and, with --min, the minimum size.  Adds SIZE -1 if the file has only SIZE 0.

usage: setsize.py IN.bin OUT.bin PREFERRED_KB [--min KB]   (MacBinary, hcopy -m)
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag


def main():
    a = sys.argv[1:]
    mn = None
    if '--min' in a:
        i = a.index('--min'); mn = int(a[i + 1]) * 1024; del a[i:i + 2]
    inp, outp, pref = a[0], a[1], int(a[2]) * 1024
    mb = open(inp, 'rb').read()
    m = macfrag.read_macbinary(mb)
    res = macfrag.read_resources(m['rsrc'])
    sizes = res.get(b'SIZE', [])
    if not sizes:
        sys.exit('no SIZE resource')
    if not any(r[0] == -1 for r in sizes):
        rid, nm, at, d = sizes[0]
        sizes.append((-1, b'', at, d))
    out = []
    for rid, nm, at, d in sizes:
        f, p, n = struct.unpack('>HII', d[:10])
        n2 = mn if mn is not None else n
        if n2 > pref:
            n2 = pref
        print('SIZE %d: %dK/%dK -> %dK/%dK' % (rid, p // 1024, n // 1024, pref // 1024, n2 // 1024))
        out.append((rid, nm, at & ~0x02, struct.pack('>HII', f, pref, n2) + d[10:]))
    res[b'SIZE'] = out
    rsrc = macfrag.write_resources(res)
    h = bytearray(mb[:128])
    struct.pack_into('>I', h, 87, len(rsrc))
    struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    open(outp, 'wb').write(bytes(h) + pad(m['data']) + pad(rsrc))


if __name__ == '__main__':
    main()
