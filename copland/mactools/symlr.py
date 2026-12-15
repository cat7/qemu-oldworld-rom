#!/usr/bin/env python3
"""symlr.py 'lr1,lr2,...' BIN[:frag] ...  -- find which fragment and load base
explain a list of saved return addresses (each must follow a bl/bctrl/bcl)."""
import io, re, sys, collections
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from pefx import PEF, macbinary, cfrg_entries

lrs = [int(x, 16) for x in sys.argv[1].split(',')]
res = {lr: [] for lr in lrs}
for spec in sys.argv[2:]:
    fn, _, want = spec.partition(':')
    t, c, d, r = macbinary(open(fn, 'rb').read())
    ents = cfrg_entries(r) if r else []
    if not ents:
        ents = [(fn.split('/')[-1], 0, 0, 0)]
    for n, o, l, u in ents:
        if want and n != want:
            continue
        try:
            f = PEF(d[o:o + (l or len(d) - o)])
        except Exception:
            continue
        out = io.StringIO()
        f.dis(out=out)
        calls = set(); text = {}
        for line in out.getvalue().splitlines():
            m = re.match(r'\s+([0-9a-f]{6}): ([0-9a-f]{8})\s+(\S+)\s*(.*)', line)
            if not m:
                continue
            off = int(m.group(1), 16); w = int(m.group(2), 16)
            text[off] = line.strip()
            if (w >> 26 in (16, 18) and w & 1) or (w & 0xfc0007ff) == 0x4c000421:
                calls.add(off + 4)
        votes = collections.Counter()
        for lr in lrs:
            for a in calls:
                votes[lr - a] += 1
        for base, k in votes.most_common(3):
            if k < 2:
                break
            hit = [lr for lr in lrs if lr - base in calls]
            print('%s:%s base %#x  %d lrs' % (fn.split('/')[-1], n, base, k))
            for lr in hit:
                print('   %08x = +%#x  after %s' % (lr, lr - base, text.get(lr - base - 4, '?')))
