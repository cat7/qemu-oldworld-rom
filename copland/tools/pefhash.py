#!/usr/bin/env python3
"""PEF export hash table: check and rebuild.

CFM finds an export by hashing its name and searching only the bucket
((key ^ key >> hashPow) & (2**hashPow - 1)).  An export filed in the wrong
bucket is invisible: imports of it stay unbound (weak) or the load fails.

usage: pefhash.py FILE.pef            check
       import pefhash; pef = pefhash.rebuild(pef)
"""
import struct, sys

def name_hash(name):
    h = 0
    for c in name:
        h = ((h << 1) - (h >> 16)) ^ c
        h &= 0xffffffff
        if h & 0x80000000:
            h -= 1 << 32
    h &= 0xffffffff
    return (len(name) << 16) | ((h ^ (h >> 16)) & 0xffff)

def _loader(b):
    nsec = struct.unpack('>H', b[32:34])[0]
    for i in range(nsec):
        s = 40 + 28 * i
        if b[s + 24] == 4:
            return struct.unpack('>I', b[s + 20:s + 24])[0]
    raise ValueError('no loader section')

def _read(b):
    L = _loader(b)
    strOff, hashOff, hashPow, nexp = struct.unpack('>IIII', b[L + 40:L + 56])
    keys = L + hashOff + 4 * (1 << hashPow)
    syms = keys + 4 * nexp
    ex = []
    for i in range(nexp):
        k = struct.unpack('>I', b[keys + 4 * i:keys + 4 * i + 4])[0]
        sym = bytes(b[syms + 10 * i:syms + 10 * i + 10])
        o = L + strOff + (struct.unpack('>I', sym[:4])[0] & 0xffffff)
        ex.append((bytes(b[o:o + (k >> 16)]), k, sym))
    return L, hashOff, hashPow, keys, syms, ex

def bucket(key, pow_):
    return (key ^ (key >> pow_)) & ((1 << pow_) - 1)

def check(b):
    L, hashOff, hashPow, keys, syms, ex = _read(b)
    bad = []
    for slot in range(1 << hashPow):
        w = struct.unpack('>I', b[L + hashOff + 4 * slot:][:4])[0]
        cnt, first = w >> 18, w & 0x3ffff
        for i in range(first, first + cnt):
            nm, k, _ = ex[i]
            if k != name_hash(nm) or bucket(k, hashPow) != slot:
                bad.append(nm.decode('mac_roman'))
    return bad

def rebuild(b):
    b = bytearray(b)
    L, hashOff, hashPow, keys, syms, ex = _read(b)
    ex = [(nm, name_hash(nm), sym) for nm, k, sym in ex]
    ex.sort(key=lambda e: bucket(e[1], hashPow))   # stable
    first = 0
    for slot in range(1 << hashPow):
        cnt = sum(1 for e in ex if bucket(e[1], hashPow) == slot)
        struct.pack_into('>I', b, L + hashOff + 4 * slot, (cnt << 18) | (first if cnt else 0))
        first += cnt
    for i, (nm, k, sym) in enumerate(ex):
        struct.pack_into('>I', b, keys + 4 * i, k)
        b[syms + 10 * i:syms + 10 * i + 10] = sym
    assert not check(b)
    return bytes(b)

if __name__ == '__main__':
    for f in sys.argv[1:]:
        bad = check(open(f, 'rb').read())
        print(f, 'OK' if not bad else 'unreachable exports: ' + ', '.join(bad))
