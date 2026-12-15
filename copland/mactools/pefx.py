#!/usr/bin/env python3
"""PEF container: sections, pidata unpacking, loader relocations, disassembly.

Usage as a module: f = PEF(bytes); f.dis()  -- prints code with TOC slots resolved.
"""
import struct, sys

class PEF:
    def __init__(self, b):
        assert b[:8] == b'Joy!peff', b[:8]
        self.b = b
        nsec = struct.unpack('>H', b[32:34])[0]
        self.secs = []
        for i in range(nsec):
            nameoff, addr, total, unpk, packed, off, kind, share, align, _ = \
                struct.unpack('>iIIIIIBBBB', b[40 + 28 * i:68 + 28 * i])
            self.secs.append(dict(addr=addr, total=total, unpk=unpk, packed=packed,
                                  off=off, kind=kind, hdr=40 + 28 * i))
        self.ldr = [s for s in self.secs if s['kind'] == 4][0]
        L = b[self.ldr['off']:self.ldr['off'] + self.ldr['packed']]
        self.L = L
        (self.mainS, self.mainO, self.initS, self.initO, self.termS, self.termO,
         nlib, nimp, nrelsec, self.relOff, self.strOff, self.hashOff, self.hashPow,
         nexp) = struct.unpack('>iIiIiIIIIIIIII', L[:56])
        self.libs, self.imps = [], []
        for i in range(nlib):
            e = L[56 + 24 * i:80 + 24 * i]
            nameO, oldv, curv, cnt, first, opts = struct.unpack('>IIIIIB', e[:21])
            self.libs.append(dict(name=self.cstr(nameO), first=first, cnt=cnt, opts=opts,
                                  at=self.ldr['off'] + 56 + 24 * i))
        ib = 56 + 24 * nlib
        self.impbase = ib
        for i in range(nimp):
            w = struct.unpack('>I', L[ib + 4 * i:ib + 4 * i + 4])[0]
            lib = [l['name'] for l in self.libs if l['first'] <= i < l['first'] + l['cnt']]
            self.imps.append(dict(cls=w >> 24 & 0xf, flags=w >> 28, name=self.cstr(w & 0xffffff),
                                  lib=lib[0] if lib else '?', at=self.ldr['off'] + ib + 4 * i))
        self.relhdr = ib + 4 * nimp
        self.relsecs = []
        for i in range(nrelsec):
            sec, _, cnt, first = struct.unpack('>HHII', L[self.relhdr + 12 * i:self.relhdr + 12 * i + 12])
            self.relsecs.append((sec, cnt, first))
        self.exps = []
        hcnt = 1 << self.hashPow
        keys = self.hashOff + 4 * hcnt
        syms = keys + 4 * nexp
        for i in range(nexp):
            k = struct.unpack('>I', L[keys + 4 * i:keys + 4 * i + 4])[0]
            ln = k >> 16
            w, val, sec = struct.unpack('>IIh', L[syms + 10 * i:syms + 10 * i + 10])
            o = self.strOff + (w & 0xffffff)
            self.exps.append(dict(name=L[o:o + ln].decode('mac_roman'), cls=w >> 24, val=val, sec=sec))
        self.data = {}
        for i, s in enumerate(self.secs):
            raw = b[s['off']:s['off'] + s['packed']]
            if s['kind'] == 2:
                self.data[i] = self.unpack_pidata(raw, s['unpk']) + bytes(s['total'] - s['unpk'])
            elif s['kind'] in (0, 1, 6):
                self.data[i] = raw + bytes(max(0, s['total'] - len(raw)))
        self.slots = self.relocate()

    def cstr(self, o):
        L = self.L
        e = L.index(0, self.strOff + o)
        return L[self.strOff + o:e].decode('mac_roman')

    @staticmethod
    def unpack_pidata(raw, size):
        out = bytearray()
        i = 0
        def arg():
            nonlocal i
            v = 0
            while True:
                c = raw[i]; i += 1
                v = (v << 7) | (c & 0x7f)
                if not c & 0x80:
                    return v
        while i < len(raw) and len(out) < size:
            op = raw[i]; i += 1
            opc, cnt = op >> 5, op & 0x1f
            if cnt == 0:
                cnt = arg()
            if opc == 0:
                out += bytes(cnt)
            elif opc == 1:
                out += raw[i:i + cnt]; i += cnt
            elif opc == 2:
                rep = arg()
                blk = raw[i:i + cnt]; i += cnt
                out += blk * (rep + 1)
            elif opc == 3:
                cs = cnt; ds = arg(); rc = arg()
                common = raw[i:i + cs]; i += cs
                for _ in range(rc):
                    out += common + raw[i:i + ds]; i += ds
                out += common
            elif opc == 4:
                cs = cnt; ds = arg(); rc = arg()
                for _ in range(rc):
                    out += bytes(cs) + raw[i:i + ds]; i += ds
                out += bytes(cs)
            else:
                raise ValueError(f'pidata opcode {opc}')
        return bytes(out)

    def relocate(self):
        """Return {(section, offset): ('sec', n) | ('imp', i)} for each relocated word."""
        slots = {}
        L = self.L
        for sec, cnt, first in self.relsecs:
            base = self.relOff + 2 * first
            ins = [struct.unpack('>H', L[base + 2 * k:base + 2 * k + 2])[0] for k in range(cnt)]
            st = dict(addr=0, imp=0, sC=0, sD=1)
            def put(what):
                slots[(sec, st['addr'])] = what
                st['addr'] += 4
            def run(pc, stop):
                while pc < stop:
                    h = ins[pc]; pc += 1
                    if h >> 14 == 0:
                        st['addr'] += 4 * ((h >> 6) & 0xff)
                        for _ in range(h & 0x3f): put(('sec', st['sD']))
                    elif h >> 13 == 0b010:
                        sub, n = (h >> 9) & 0xf, (h & 0x1ff) + 1
                        for _ in range(n):
                            if sub == 0: put(('sec', st['sC']))
                            elif sub == 1: put(('sec', st['sD']))
                            elif sub == 2: put(('sec', st['sC'])); put(('sec', st['sD'])); st['addr'] += 4
                            elif sub == 3: put(('sec', st['sC'])); put(('sec', st['sD']))
                            elif sub == 4: put(('sec', st['sD'])); st['addr'] += 4
                            elif sub == 5: put(('imp', st['imp'])); st['imp'] += 1
                            else: raise ValueError(f'run sub {sub}')
                    elif h >> 13 == 0b011:
                        sub, idx = (h >> 9) & 0xf, h & 0x1ff
                        if sub == 0: put(('imp', idx)); st['imp'] = idx + 1
                        elif sub == 1: st['sC'] = idx
                        elif sub == 2: st['sD'] = idx
                        elif sub == 3: put(('sec', idx))
                        else: raise ValueError(f'smindex sub {sub}')
                    elif h >> 12 == 0b1000:
                        st['addr'] += (h & 0xfff) + 1
                    elif h >> 12 == 0b1001:
                        blk, rep = ((h >> 8) & 0xf) + 1, (h & 0xff) + 1
                        start = pc - 1 - blk
                        for _ in range(rep): run(start, start + blk)
                    elif h >> 10 == 0b101000:
                        st['addr'] = ((h & 0x3ff) << 16) | ins[pc]; pc += 1
                    elif h >> 10 == 0b101001:
                        st['imp'] = ((h & 0x3ff) << 16) | ins[pc]; pc += 1
                        put(('imp', st['imp'])); st['imp'] += 1
                    elif h >> 10 == 0b101100:
                        blk = ((h >> 6) & 0xf) + 1
                        rep = (((h & 0x3f) << 16) | ins[pc]); pc += 1
                        start = pc - 2 - blk
                        for _ in range(rep): run(start, start + blk)
                    elif h >> 10 == 0b101101:
                        sub = (h >> 6) & 0xf
                        idx = ((h & 0x3f) << 16) | ins[pc]; pc += 1
                        if sub == 0: put(('sec', idx))
                        elif sub == 1: st['sC'] = idx
                        elif sub == 2: st['sD'] = idx
                        else: raise ValueError('lg sub')
                    else:
                        raise ValueError(f'reloc opcode {h:#06x}')
            run(0, len(ins))
        return slots

    def word(self, sec, off):
        return struct.unpack('>I', self.data[sec][off:off + 4])[0]

    def slot_desc(self, sec, off):
        r = self.slots.get((sec, off))
        if not r:
            return None
        v = self.word(sec, off)
        if r[0] == 'imp':
            im = self.imps[r[1]]
            return f'&{im["lib"]}:{im["name"]}' + (f'+{v:#x}' if v else '')
        return f'&sec{r[1]}+{v:#x}'

    def cstring_at(self, sec, off):
        d = self.data.get(sec, b'')
        e = d.find(b'\0', off)
        if e < 0 or e - off > 80:
            return None
        s = d[off:e]
        if s and all(32 <= c < 127 for c in s):
            return s.decode()
        return None

    def tocbase(self, data=1):
        for sec, off in [(self.mainS, self.mainO)] + [(e['sec'], e['val']) for e in self.exps]:
            if sec == data and self.slots.get((data, off + 4)) == ('sec', data):
                return self.word(data, off + 4)
        for (s, o), r in sorted(self.slots.items()):
            if s == data and r == ('sec', data):
                prev = self.slots.get((s, o - 4))
                if prev and prev[0] == 'sec' and prev[1] != data:
                    return self.word(s, o)
        return 0

    def dis(self, code=0, data=1, start=0, end=None, out=sys.stdout):
        import capstone
        tb = self.tocbase(data)
        md = capstone.Cs(capstone.CS_ARCH_PPC, capstone.CS_MODE_32 | capstone.CS_MODE_BIG_ENDIAN)
        c = self.data[code]
        end = end or len(c)
        labels = {e['val']: e['name'] for e in self.exps if e['sec'] == code}
        # TVectors in data that point to code
        for (s, o), r in self.slots.items():
            if s == data and r == ('sec', code):
                labels.setdefault(self.word(s, o), f'tvec@data+{o:#x}')
        for off in range(start, end, 4):
            if off in labels:
                print(f'\n{labels[off]}:', file=out)
            w = c[off:off + 4]
            if len(w) < 4:
                break
            ins = list(md.disasm(w, off))
            txt = f'{ins[0].mnemonic} {ins[0].op_str}' if ins else f'.long {w.hex()}'
            note = ''
            iw = struct.unpack('>I', w)[0]
            op = iw >> 26
            if op in (32, 14, 36) and (iw >> 16) & 0x1f == 2:  # lwz/addi/stw rX, d(r2)
                d = iw & 0xffff
                d = d - 0x10000 if d & 0x8000 else d
                d += tb
                desc = self.slot_desc(data, d) if op == 32 else None
                if desc:
                    note = desc
                    r = self.slots.get((data, d))
                    if r and r[0] == 'sec':
                        s2 = self.cstring_at(r[1], self.word(data, d))
                        if s2: note += f' "{s2}"'
                else:
                    note = f'data+{d:#x}'
                    st = self.cstring_at(data, d)
                    if st: note += f' "{st}"'
            print(f'  {off:06x}: {iw:08x}  {txt:40s} {("; " + note) if note else ""}', file=out)

def macbinary(b):
    dlen, rlen = struct.unpack('>II', b[83:91])
    d0 = 128
    r0 = d0 + ((dlen + 127) // 128) * 128
    return b[65:69], b[69:73], b[d0:d0 + dlen], b[r0:r0 + rlen]

def cfrg_entries(r):
    """Return list of (name, offset, length, usage, entry_bytes_offset_in_rsrc_data) from a resource fork."""
    import importlib.util, os
    spec = importlib.util.spec_from_file_location('pef0', os.path.join(os.path.dirname(__file__), 'pef.py'))
    src = open(spec.origin).read().replace('\nmain()\n', '\n')
    ns = {}
    exec(src, ns)
    res = ns['resources'](r)
    out = []
    for rid, rn, rb in res.get(b'cfrg', []):
        n = struct.unpack('>I', rb[28:32])[0]; o = 32
        for i in range(n):
            arch, upd, cur, old, stk, lib, usage, where, off, ln, _, _, sz = \
                struct.unpack('>4sIIIIhBBIIIIH', rb[o:o + 42])
            out.append((rb[o + 43:o + 43 + rb[o + 42]].decode('mac_roman'), off, ln, usage))
            o += sz
    return out

def fragment(fn, name):
    t, c, d, r = macbinary(open(fn, 'rb').read())
    for n, off, ln, usage in cfrg_entries(r):
        if n == name:
            return d[off:off + (ln or len(d) - off)]
    raise KeyError(name)

if __name__ == '__main__':
    f = PEF(fragment(sys.argv[1], sys.argv[2]))
    for i, s in enumerate(f.secs):
        print(f'sec{i}: kind {s["kind"]} size {s["total"]}')
    print('exports:', [(e['name'], e['sec'], hex(e['val'])) for e in f.exps])
    print('init', f.initS, hex(f.initO), 'main', f.mainS, hex(f.mainO), 'term', f.termS, hex(f.termO))
    print('data slots:')
    for (s, o) in sorted(f.slots):
        print(f'  sec{s}+{o:#x}: {f.slot_desc(s, o)}')
    f.dis()
