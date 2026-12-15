#!/usr/bin/env python3
"""Locate return addresses from a suite stall.txt/crash.txt in PEF binaries.

usage: whereis.py DUMP.txt BIN.bin[:fragment] ...
For every "== words at ADDR" block (32 code words read from the guest), find
the words in the code sections of the given MacBinary files and print
ADDR -> file:fragment code+offset.  Load addresses change from boot to boot;
the code bytes do not.
"""
import os, re, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mactools'))
import macfrag, pefparse


def fragments(spec):
    path, _, want = spec.partition(':') if not os.path.exists(spec) else (spec, '', '')
    m = macfrag.read_macbinary(open(path, 'rb').read())
    for e in macfrag.cfrg_members(m['rsrc']):
        if want and e['name'].decode('mac_roman') != want:
            continue
        d = m['data'][e['off']:e['off'] + (e['length'] or len(m['data']) - e['off'])]
        try:
            f = pefparse.PEF(d)
        except Exception:
            continue
        for i, s in enumerate(f.secs):
            if s['kind'] == 0:
                yield os.path.basename(path), e['name'].decode('mac_roman'), f.data[i]


def main():
    txt = re.sub(r'\x1b\[[0-9]*[A-Z]', '', open(sys.argv[1]).read())
    codes = [x for spec in sys.argv[2:] for x in fragments(spec)]
    done = set()
    for blk in re.finditer(r'== words at ([0-9a-f]{8})\n(.*?)(?=\n==|\Z)', txt, re.S):
        addr = int(blk.group(1), 16)
        if addr in done:
            continue
        done.add(addr)
        words = [int(w, 16) for w in re.findall(r'0x([0-9a-f]{8})', blk.group(2))]
        if len(words) < 8:
            continue
        # skip the leading address column values: re above only takes 0x.. words
        pat = struct.pack('>%dI' % 16, *words[8:24])   # around the return address
        hits = []
        for fn, frag, code in codes:
            o = code.find(pat)
            while o >= 0:
                hits.append('%s:%s code+%#x' % (fn, frag, o - 0x20 + 0x40))
                o = code.find(pat, o + 4)
        print('%08x -> %s' % (addr + 0x40, ', '.join(hits) or '?'))


if __name__ == '__main__':
    main()
