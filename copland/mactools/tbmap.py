#!/usr/bin/env python3
"""List the functions of a PEF fragment by their traceback tables.

  tbmap.py FILE.bin [FRAGMENT]    -> "start end name" per function (code offsets)

A traceback table follows a function's last instruction: a zero word, then
version 0, language, flag bytes; with the name flag set (byte 6 bit 0x01 of
flags2... here detected by its 'has name' bit) it ends with a 2-byte length
and the name.  The function starts after the previous traceback table.
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pefx import PEF, macbinary, cfrg_entries


def functions(code):
    """(start, tb, name): a traceback table is a zero word, version byte 0,
    then fixed fields; its name is a 2-byte length + ASCII within 40 bytes."""
    out, start = [], 0
    n = len(code) & ~3
    i = 0
    while i + 12 <= n:
        if code[i:i + 5] == bytes(5) and code[i + 5] <= 0x0f and code[i + 7] & 0x40:
            for q in range(i + 12, min(i + 44, n - 2), 2):
                ln = struct.unpack('>H', code[q:q + 2])[0]
                raw = code[q + 2:q + 2 + ln]
                if 2 < ln < 200 and len(raw) == ln and all(32 < c < 127 for c in raw) \
                        and (raw[:1].isalpha() or raw[:1] in (b'_', b'.')):
                    out.append((start, i, raw.decode()))
                    start = (q + 2 + ln + 3) & ~3
                    # skip alignment padding / alloca register byte
                    while start + 4 <= n and code[start:start + 4] == bytes(4):
                        start += 4
                    i = start - 4
                    break
        i += 4
    return out


def main():
    t, c, d, r = macbinary(open(sys.argv[1], 'rb').read())
    ents = cfrg_entries(r) if r else []
    want = sys.argv[2] if len(sys.argv) > 2 else None
    o, l = 0, 0
    for n, eo, el, u in ents:
        if want is None or n == want:
            o, l = eo, el
            break
    f = PEF(d[o:o + (l or len(d) - o)])
    code = f.data[0]
    for s, e, name in functions(code):
        print('%06x %06x %s' % (s, e, name))


if __name__ == '__main__':
    main()
