#!/usr/bin/env python3
"""List MacBinary forks, resource types, cfrg entries and PEF imports/exports."""
import struct, sys

def macbinary(b):
    name = b[2:2 + b[1]].decode('mac_roman')
    ftype, creator = b[65:69], b[69:73]
    dlen, rlen = struct.unpack('>II', b[83:91])
    d0 = 128
    r0 = d0 + ((dlen + 127) // 128) * 128
    return name, ftype, creator, b[d0:d0 + dlen], b[r0:r0 + rlen]

def resources(r):
    out = {}
    if len(r) < 16:
        return out
    doff, moff, dlen, mlen = struct.unpack('>IIII', r[:16])
    m = r[moff:moff + mlen]
    tl = struct.unpack('>H', m[24:26])[0]
    nl = struct.unpack('>H', m[26:28])[0]
    n = struct.unpack('>H', m[tl:tl + 2])[0] + 1
    for i in range(n):
        t, cnt, ref = struct.unpack('>4sHH', m[tl + 2 + 8 * i: tl + 10 + 8 * i])
        for j in range(cnt + 1):
            e = tl + ref + 12 * j
            rid, noff, attr_off = struct.unpack('>hhI', m[e:e + 8])
            off = attr_off & 0xffffff
            ln = struct.unpack('>I', r[doff + off:doff + off + 4])[0]
            name = ''
            if noff != -1:
                p = nl + noff
                name = m[p + 1:p + 1 + m[p]].decode('mac_roman')
            out.setdefault(t, []).append((rid, name, r[doff + off + 4:doff + off + 4 + ln]))
    return out

def cstr(b, o):
    e = b.index(0, o)
    return b[o:e].decode('mac_roman')

def pef(b, label):
    if b[:8] != b'Joy!peff':
        print(f'  {label}: not PEF ({b[:8]!r})')
        return None
    nsec = struct.unpack('>H', b[32:34])[0]
    secs = []
    for i in range(nsec):
        s = b[40 + 28 * i: 68 + 28 * i]
        nameoff, addr, total, unpk, packed, off, kind, share, align, _ = struct.unpack('>iIIIIIBBBB', s)
        secs.append((kind, off, packed))
    loader = [s for s in secs if s[0] == 4][0]
    L = b[loader[1]:loader[1] + loader[2]]
    (mainS, mainO, initS, initO, termS, termO, nlib, nimp, nrel, relOff,
     strOff, hashOff, hashPow, nexp) = struct.unpack('>iIiIiIIIIIIIII', L[:56])
    libs, imps = [], []
    for i in range(nlib):
        e = L[56 + 24 * i: 80 + 24 * i]
        nameO, oldv, curv, cnt, first, opts = struct.unpack('>IIIIIB', e[:21])
        libs.append((cstr(L, strOff + nameO), first, cnt, opts))
    ib = 56 + 24 * nlib
    for i in range(nimp):
        w = struct.unpack('>I', L[ib + 4 * i: ib + 4 * i + 4])[0]
        imps.append((w >> 24 & 0xf, cstr(L, strOff + (w & 0xffffff))))
    exps = []
    hcnt = 1 << hashPow
    keys = hashOff + 4 * hcnt
    syms = keys + 4 * nexp
    for i in range(nexp):
        k = struct.unpack('>I', L[keys + 4 * i: keys + 4 * i + 4])[0]
        ln = k >> 16
        w, val, sec = struct.unpack('>IIh', L[syms + 10 * i: syms + 10 * i + 10])
        o = strOff + (w & 0xffffff)
        exps.append(L[o:o + ln].decode('mac_roman'))
    return libs, imps, exps

def main():
    for fn in sys.argv[1:]:
        b = open(fn, 'rb').read()
        name, ft, cr, d, r = macbinary(b)
        res = resources(r)
        print(f'== {name} {ft.decode("mac_roman")}/{cr.decode("mac_roman")} data={len(d)} rsrc={len(r)}')
        print('  resources:', ' '.join(f'{t.decode("mac_roman")}x{len(v)}' for t, v in res.items()))
        frags = []
        if d[:8] == b'Joy!peff':
            frags.append(('data', d))
        for t in (b'ncod', b'nlib', b'ndrv', b'nsrd', b'scod'):
            for rid, rn, rb in res.get(t, []):
                if rb[:8] == b'Joy!peff':
                    frags.append((f'{t.decode()} {rid} {rn}', rb))
        # cfrg entries pointing into the data fork
        for rid, rn, rb in res.get(b'cfrg', []):
            n = struct.unpack('>I', rb[28:32])[0]
            o = 32
            for i in range(n):
                arch, upd, cur, old, stk, lib, usage, where, off, ln, _, _, sz = struct.unpack('>4sIIIIhBBIIIIH', rb[o:o + 42])
                fname = rb[o + 43:o + 43 + rb[o + 42]].decode('mac_roman')
                print(f'  cfrg: {arch.decode()} "{fname}" usage={usage} where={where} off={off:#x} len={ln} v={cur:#x}')
                if where == 1 and d[off:off + 8] == b'Joy!peff':
                    frags.append((f'data@{off:#x} {fname}', d[off:off + (ln or len(d) - off)]))
                o += sz
        seen = set()
        for lab, fb in frags:
            if id(fb) in seen:
                continue
            r2 = pef(fb, lab)
            if not r2:
                continue
            libs, imps, exps = r2
            print(f'  PEF {lab}: {len(exps)} exports')
            for ln, first, cnt, opts in libs:
                syms = [s for _, s in imps[first:first + cnt]]
                print(f'    imports {cnt:4d} from {ln}{" (weak)" if opts & 0x40 else ""}')
                if '-v' in sys.argv[0:0] or len(syms) <= 0:
                    pass
            with open(fn + '.imports.txt', 'a') as f:
                for ln, first, cnt, opts in libs:
                    for _, s in imps[first:first + cnt]:
                        f.write(f'{ln}\t{s}\n')
            with open(fn + '.exports.txt', 'a') as f:
                for e in exps:
                    f.write(e + '\n')

main()
