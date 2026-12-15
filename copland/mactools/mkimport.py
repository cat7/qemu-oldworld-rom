#!/usr/bin/env python3
"""Write MakeImport-style stub sources for one PEF fragment.

mkimport.py FRAGMENT.bin OUTDIR  ->  OUTDIR/<lib>/{__stub.s,__stub.exp,objname}
Build with mactools/mkimport.sh inside the Retro68 container.
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import macfrag, pefparse

mb = macfrag.read_macbinary(open(sys.argv[1], 'rb').read())
lib = macfrag.cfrg_members(mb['rsrc'])[0]['name']
f = pefparse.PEF(mb['data'])
out = os.path.join(sys.argv[2], lib.decode('mac_roman').replace('$', '_'))
os.makedirs(out, exist_ok=True)
s = ['\t.toc']
exp = []
for e in f.exps:
    n = e['name'].rstrip('\0')
    if not n or any(c in n for c in ' \t\0,'):
        continue
    exp.append(n)
    if e['cls'] & 0xf == 2:   # TVector: function descriptor
        s += ['.text', f'\t.globl {n}', f'\t.globl .{n}', f'\t.csect {n}[DS]', f'{n}:',
              f'.long .{n}, TOC[tc0], 0', '.text', f'.{n}:', '\tblr']
    else:                     # data
        s += ['\t.globl ' + n, '\t.csect .data[RW],3', '\t.align 2', f'{n}:', '\t.long\t42']
open(os.path.join(out, '__stub.s'), 'w').write('\n'.join(s) + '\n')
open(os.path.join(out, '__stub.exp'), 'w').write('\n'.join(exp) + '\n')
open(os.path.join(out, 'objname'), 'w').write(f'imp__{lib.decode("mac_roman")}_{lib.hex()}_0.o\n')
print(lib.decode('mac_roman'), len(exp), 'exports')
