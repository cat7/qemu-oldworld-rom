#!/usr/bin/env python3
"""Helpers for Mac code fragments: MacBinary, resource forks, cfrg.

split  MACBIN OUTDIR   write one single-fragment MacBinary per cfrg member
                       (export names ending in NUL are trimmed, for MakeImport)
"""
import os, struct, sys

def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xffff
    return crc

def read_macbinary(b):
    name = b[2:2 + b[1]]
    dlen, rlen = struct.unpack('>II', b[83:91])
    d0 = 128
    r0 = d0 + ((dlen + 127) // 128) * 128
    return dict(name=name, type=b[65:69], creator=b[69:73], data=b[d0:d0 + dlen],
                rsrc=b[r0:r0 + rlen])

import datetime
MAC_DATE = int((datetime.datetime(1996, 10, 1) - datetime.datetime(1904, 1, 1)).total_seconds())

def write_macbinary(name, ftype, creator, data, rsrc):
    h = bytearray(128)
    h[1] = len(name)
    h[2:2 + len(name)] = name
    h[65:69] = ftype
    h[69:73] = creator
    struct.pack_into('>II', h, 83, len(data), len(rsrc))
    # creation and modification dates: 1996-10-01 (Copland's CFM rejects 0)
    struct.pack_into('>II', h, 91, MAC_DATE, MAC_DATE)
    h[122] = 129
    h[123] = 129
    struct.pack_into('>H', h, 124, crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    return bytes(h) + pad(data) + pad(rsrc)

def read_resources(r):
    out = {}
    if len(r) < 16:
        return out
    doff, moff, dlen, mlen = struct.unpack('>IIII', r[:16])
    m = r[moff:moff + mlen]
    tl, nl = struct.unpack('>HH', m[24:28])
    n = struct.unpack('>H', m[tl:tl + 2])[0] + 1
    for i in range(n):
        t, cnt, ref = struct.unpack('>4sHH', m[tl + 2 + 8 * i:tl + 10 + 8 * i])
        for j in range(cnt + 1):
            e = tl + ref + 12 * j
            rid, noff, attr_off = struct.unpack('>hhI', m[e:e + 8])
            off = attr_off & 0xffffff
            ln = struct.unpack('>I', r[doff + off:doff + off + 4])[0]
            nm = b''
            if noff != -1:
                p = nl + noff
                nm = m[p + 1:p + 1 + m[p]]
            out.setdefault(t, []).append((rid, nm, attr_off >> 24, r[doff + off + 4:doff + off + 4 + ln]))
    return out

def write_resources(res):
    """res: {type: [(id, name_bytes, attrs, data)]} -> resource fork bytes."""
    data = bytearray()
    types = sorted(res)
    names = bytearray()
    reflists = bytearray()
    typelist = bytearray(struct.pack('>H', len(types) - 1))
    ref_base = 2 + 8 * len(types)
    entries = []
    for t in types:
        typelist += struct.pack('>4sHH', t, len(res[t]) - 1, ref_base + len(reflists))
        for rid, nm, attrs, d in res[t]:
            noff = -1
            if nm:
                noff = len(names)
                names += bytes([len(nm)]) + nm
            reflists += struct.pack('>hhII', rid, noff, (attrs << 24) | len(data), 0)
            data += struct.pack('>I', len(d)) + d
    tl = 28
    nl = tl + len(typelist) + len(reflists)
    mp = bytearray(16) + bytearray(4) + bytearray(2) + struct.pack('>HHH', 0, tl, nl) \
        + typelist + reflists + names
    doff = 256
    moff = doff + len(data)
    hdr = struct.pack('>IIII', doff, moff, len(data), len(mp))
    mp[:16] = hdr
    return hdr + bytes(240) + bytes(data) + bytes(mp)

def cfrg_members(rsrc):
    res = read_resources(rsrc)
    out = []
    for rid, nm, attrs, rb in res.get(b'cfrg', []):
        n = struct.unpack('>I', rb[28:32])[0]
        o = 32
        for _ in range(n):
            (arch, upd, cur, old, stk, lib, usage, where, off, ln, spc, fwd, sz) = \
                struct.unpack('>4sIIIIhBBIIIIH', rb[o:o + 42])
            name = rb[o + 43:o + 43 + rb[o + 42]]
            out.append(dict(arch=arch, cur=cur, old=old, usage=usage, where=where, off=off,
                            length=ln, name=name, raw=rb[o:o + sz]))
            o += sz
    return out

def make_cfrg(members):
    """members: list of dict(name, off, length, usage=0, cur=0, old=0)"""
    body = bytearray()
    for m in members:
        nm = m['name']
        e = struct.pack('>4sIIIIhBBIIIIH', b'pwpc', 0, m.get('cur', 0), m.get('old', 0), 0, 0,
                        m.get('usage', 0), 1, m['off'], m['length'], 0, 0, 0)
        e += bytes([len(nm)]) + nm
        e += bytes((-len(e)) % 4)
        e = bytearray(e)
        struct.pack_into('>H', e, 40, len(e))
        body += e
    hdr = struct.pack('>IIIIIII', 0, 0, 1, 0, 0, 0, 0) + struct.pack('>I', len(members))
    return hdr + bytes(body)

def fix_export_names(pef):
    """Trim trailing NULs counted in export-name lengths (MakeImport chokes on them)."""
    b = bytearray(pef)
    nsec = struct.unpack('>H', b[32:34])[0]
    for i in range(nsec):
        s = 40 + 28 * i
        if b[s + 24] == 4:
            off = struct.unpack('>I', b[s + 20:s + 24])[0]
            break
    L = off
    (nlib, nimp, nrel, relOff, strOff, hashOff, hashPow, nexp) = struct.unpack('>IIIIIIII', b[L + 24:L + 56])
    keys = L + hashOff + 4 * (1 << hashPow)
    syms = keys + 4 * nexp
    fixed = 0
    for i in range(nexp):
        k = struct.unpack('>I', b[keys + 4 * i:keys + 4 * i + 4])[0]
        ln = k >> 16
        w = struct.unpack('>I', b[syms + 10 * i:syms + 10 * i + 4])[0]
        o = L + strOff + (w & 0xffffff)
        nm = bytes(b[o:o + ln])
        while ln and nm[ln - 1] == 0:
            ln -= 1
        if ln != k >> 16:
            struct.pack_into('>I', b, keys + 4 * i, (ln << 16) | (k & 0xffff))
            fixed += 1
    return bytes(b), fixed

def split(path, outdir):
    mb = read_macbinary(open(path, 'rb').read())
    os.makedirs(outdir, exist_ok=True)
    for m in cfrg_members(mb['rsrc']):
        frag = mb['data'][m['off']:m['off'] + (m['length'] or len(mb['data']) - m['off'])]
        frag, fixed = fix_export_names(frag)
        rs = write_resources({b'cfrg': [(0, b'', 0, make_cfrg([dict(name=m['name'], off=0,
                                                               length=0)]))]})
        nm = m['name'].decode('mac_roman')
        fn = os.path.join(outdir, nm.replace('$', '_') + '.bin')
        open(fn, 'wb').write(write_macbinary(m['name'], b'shlb', b'????', frag, rs))
        print(f'{nm}: {len(frag)} bytes' + (f', {fixed} export names trimmed' if fixed else ''))

if __name__ == '__main__':
    if sys.argv[1] == 'split':
        split(sys.argv[2], sys.argv[3])
