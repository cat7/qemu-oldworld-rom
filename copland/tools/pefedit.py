#!/usr/bin/env python3
"""Small PEF container editor: replace section contents, rename imports,
mark imports weak, and write the container back with sections re-laid."""
import struct

def pidata_literal(data):
    """Encode bytes as pattern-initialized data using only block-copy opcodes."""
    out = bytearray()
    i = 0
    while i < len(data):
        n = min(len(data) - i, 0x7fffffff)
        if n < 32:
            out.append(0x20 | n)
        else:
            out.append(0x20)
            groups = []
            v = n
            groups.append(v & 0x7f)
            v >>= 7
            while v:
                groups.append(0x80 | (v & 0x7f))
                v >>= 7
            out += bytes(reversed(groups))
        out += data[i:i + n]
        i += n
    return bytes(out)

class Container:
    def __init__(self, b):
        self.b = bytearray(b)
        assert self.b[:8] == b'Joy!peff'
        self.nsec = struct.unpack('>H', self.b[32:34])[0]
        self.secs = []
        for i in range(self.nsec):
            h = 40 + 28 * i
            nameoff, addr, total, unpk, packed, off, kind, share, align, res = \
                struct.unpack('>iIIIIIBBBB', self.b[h:h + 28])
            self.secs.append(dict(h=h, total=total, unpk=unpk, packed=packed, off=off,
                                  kind=kind, align=align,
                                  raw=bytes(self.b[off:off + packed])))
        self.headend = min(s['off'] for s in self.secs if s['packed']) if any(
            s['packed'] for s in self.secs) else len(self.b)

    def loader(self):
        return [s for s in self.secs if s['kind'] == 4][0]

    def set_data_section(self, idx, data, total=None):
        s = self.secs[idx]
        s['raw'] = pidata_literal(data) if s['kind'] == 2 else data
        s['unpk'] = len(data)
        s['total'] = max(total or 0, len(data), s['total'])

    def _ldr(self):
        L = bytearray(self.loader()['raw'])
        hdr = struct.unpack('>iIiIiIIIIIIIII', L[:56])
        return L, hdr

    def imports(self):
        L, hdr = self._ldr()
        nlib, nimp, strOff = hdr[6], hdr[7], hdr[10]
        ib = 56 + 24 * nlib
        out = []
        for i in range(nimp):
            w = struct.unpack('>I', L[ib + 4 * i:ib + 4 * i + 4])[0]
            o = strOff + (w & 0xffffff)
            e = L.index(0, o)
            out.append((i, L[o:e].decode('mac_roman'), w >> 24))
        return out

    def rename_import(self, old, new):
        """Same-length rename in the loader string table."""
        assert len(old) == len(new)
        L, hdr = self._ldr()
        strOff = hdr[10]
        for i, name, cls in self.imports():
            if name == old:
                ib = 56 + 24 * hdr[6]
                w = struct.unpack('>I', L[ib + 4 * i:ib + 4 * i + 4])[0]
                o = strOff + (w & 0xffffff)
                L[o:o + len(new)] = new.encode('mac_roman')
                self.loader()['raw'] = bytes(L)
                return
        raise KeyError(old)

    def rename_library(self, old, new):
        """In-place rename of an imported library (new name no longer than old)."""
        assert len(new) <= len(old)
        L, hdr = self._ldr()
        strOff = hdr[10]
        for k in range(hdr[6]):
            o = strOff + struct.unpack('>I', L[56 + 24 * k:56 + 24 * k + 4])[0]
            e = L.index(0, o)
            if L[o:e].decode('mac_roman') == old:
                L[o:e] = new.encode('mac_roman').ljust(e - o, b'\0')
                self.loader()['raw'] = bytes(L)
                return
        raise KeyError(old)

    def weak_import(self, name):
        L, hdr = self._ldr()
        ib = 56 + 24 * hdr[6]
        for i, n, cls in self.imports():
            if n == name:
                w = struct.unpack('>I', L[ib + 4 * i:ib + 4 * i + 4])[0]
                struct.pack_into('>I', L, ib + 4 * i, w | 0x80000000)
                self.loader()['raw'] = bytes(L)
                return
        raise KeyError(name)

    def set_relocs(self, sec, slots):
        """Replace the relocation instructions for section `sec`.

        slots: {offset: ('sec', n) | ('imp', i)} as pefparse.relocate() gives
        them (sectC = 0, sectD = 1 assumed).  Grows the loader as needed."""
        L, hdr = self._ldr()
        nlib, nimp, nrel, relOff, strOff, hashOff = hdr[6], hdr[7], hdr[8], hdr[9], hdr[10], hdr[11]
        rh = 56 + 24 * nlib + 4 * nimp
        heads = [list(struct.unpack('>HHII', L[rh + 12 * k:rh + 12 * k + 12])) for k in range(nrel)]
        k = [i for i, h in enumerate(heads) if h[0] == sec][0]
        ins = []
        pos = None
        items = sorted(slots.items())
        i = 0
        while i < len(items):
            off, what = items[i]
            j = i + 1
            while (j < len(items) and items[j][0] == off + 4 * (j - i) and j - i < 512 and
                   (items[j][1] == what if what[0] == 'sec' else
                    items[j][1] == ('imp', what[1] + (j - i)))):
                j += 1
            n = j - i
            if pos != off:
                ins += [0xA000 | (off >> 16), off & 0xffff]
            if what[0] == 'sec':
                if what[1] in (0, 1):
                    ins.append((0x4000 if what[1] == 0 else 0x4200) | (n - 1))
                else:
                    assert n == 1
                    ins.append(0x6600 | what[1])
            else:
                ins += [0xA400 | (what[1] >> 16), what[1] & 0xffff]
                if n > 1:
                    ins.append(0x4A00 | (n - 2))
            pos = off + 4 * n
            i = j
        new = b''.join(struct.pack('>H', h) for h in ins)
        start = relOff + heads[k][3]
        old_len = 2 * heads[k][2]
        delta = len(new) - old_len
        pad = (-delta) % 4
        new += b'\x80\x00' * (pad // 2)          # RelocDelta 1 byte: harmless filler
        delta += pad
        L[start:start + old_len] = new
        heads[k][2] = len(new) // 2
        for h in heads:
            if h is not heads[k] and h[3] > heads[k][3]:
                h[3] += delta
        for x, h in enumerate(heads):
            struct.pack_into('>HHII', L, rh + 12 * x, *h)
        struct.pack_into('>II', L, 56 - 16, strOff + delta, hashOff + delta)
        self.loader()['raw'] = bytes(L)

    def build(self):
        """Header fields at +8: total, unpacked, container length, container offset."""
        out = bytearray(self.b[:self.headend])
        for s in self.secs:
            h = s['h']
            if not s['raw']:          # e.g. zero-initialized data: no container bytes
                continue
            out += bytes((-len(out)) % 16)
            off = len(out)
            out += s['raw']
            n = len(s['raw'])
            if s['kind'] == 2:        # pattern-initialized data
                struct.pack_into('>IIII', out, h + 8, s['total'], s['unpk'], n, off)
            elif s['kind'] == 4:      # loader: keep total/unpacked as the original had them
                tot, unp = struct.unpack('>II', out[h + 8:h + 16])
                struct.pack_into('>IIII', out, h + 8, tot, n if unp else 0, n, off)
            else:                     # code / constant / unpacked data
                struct.pack_into('>IIII', out, h + 8, max(s['total'], n), n, n, off)
        return bytes(out)
