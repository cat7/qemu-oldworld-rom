#!/usr/bin/env python3
"""Syscalls per stack region (r1>>16) per phase. usage: scphase.py LOG MARKS"""
import re, sys, collections
marks = [(l.split()[0], int(l.split()[1])) for l in open(sys.argv[2])]
bounds = [m[1] for m in marks] + [10**12]
cnt = [collections.Counter() for _ in marks]
seg = -1
for i, l in enumerate(open(sys.argv[1], errors='replace')):
    while seg + 1 < len(marks) and i >= bounds[seg + 1]:
        seg += 1
    if seg < 0 or not l.startswith('syscall'):
        continue
    m = re.search(r'r1=([0-9a-f]+)', l)
    if m:
        cnt[seg][int(m.group(1), 16) >> 16] += 1
keys = sorted(set().union(*cnt))
print('stack  ' + ' '.join(f'{m[0]:>14}' for m in marks))
for k in keys:
    print(f'{k:04x}xxxx ' + ' '.join(f'{c[k]:>14}' for c in cnt))
