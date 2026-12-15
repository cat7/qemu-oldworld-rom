#!/usr/bin/env python3
"""Decompress System 7 compressed resources ('dcmp' 0) in a MacBinary file.

Copland D11E4's Resource Manager does not expand compressed resources (data
starting with 0xA89F6572, attribute 0x01): an application whose MENU, CODE or
cfrg resources are compressed fails (SimpleText: "unable to run because of a
serious error"; Graphing Calculator: the PowerPC code is not found and the 68k
part runs).  This expands them on the host, so the file needs no decompressor.

The algorithm and its word table were taken from the System file's own
PowerPC decompressor ('ncmp' 0), disassembled.  Each result is checked against
the length in the resource's header.

usage: rsrcdcmp.py IN.bin OUT.bin      (MacBinary, hcopy -m)
       rsrcdcmp.py --check IN.bin ...   (only list compressed resources)
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag

SIG = b'\xa8\x9f\x65\x72'
TABLE = bytes.fromhex(
    '00004eba00084e75000c4ead20532f0b6100001070002f00486e2050206e2f2e'
    'fffc48e73f3c0004fff82f0c20064eed4e5620684e5e0001588f4fef00020018'
    '6000ffff508f4e900006266e0014fff44cee000a000e41ee4cdf48c0fff02d40'
    '0012302e70012f28205467000020001c205f1800266f4878001641fa303c2840'
    '7200286e200c6600206b2f07558f0028fffeffec22d8200b000f598f2f3cff00'
    '011881e14a004eb0ffe848c7000300220007001a670667084ef9002420780800'
    '6604002a4ed03028265f6704003043ee3f00201f001efff6202e42a72007fffa'
    '60023d400c40660600262d482f0170ff600418804a400040002c2f080011ffe4'
    '21402640fff2426e4eb93d7c0038000d6006422e203c670c2d6866084a2e4aae'
    '002e4840225f2200670a30074267003220280009487a02002f2b0005226e6602'
    'e580670e660a00503e00660c2e00ffee206d2040ffe053406008048000680b7c'
    '440041e84841'
)
assert len(TABLE) == 358


class Src:
    def __init__(self, b, p):
        self.b, self.p = b, p

    def byte(self):
        v = self.b[self.p]; self.p += 1
        return v

    def num(self):
        """1 byte 0..0x7f; 0x80..0xfe: 2 bytes, ((b-0xc0)<<8)+next, signed; 0xff: 4 bytes."""
        b = self.byte()
        if b <= 0x7f:
            return b
        if b == 0xff:
            v = struct.unpack('>i', self.b[self.p:self.p + 4])[0]; self.p += 4
            return v
        v = (((b - 0xc0) << 8) + self.byte()) & 0xffff
        return v - 0x10000 if v & 0x8000 else v

    def take(self, n):
        v = self.b[self.p:self.p + n]; self.p += n
        return v


def dcmp0(b, start):
    s = Src(b, start)
    out = bytearray()
    var = []
    w16 = lambda v: out.extend(struct.pack('>H', v & 0xffff))
    while True:
        op = s.byte()
        if op == 0x00:
            out += s.take(s.num() * 2)
        elif op <= 0x0f:
            out += s.take(op * 2)
        elif op == 0x10:
            d = s.take(s.num() * 2); var.append(d); out += d
        elif op <= 0x1f:
            d = s.take((op - 0x10) * 2); var.append(d); out += d
        elif op == 0x20:
            out += var[s.byte() + 0x28]
        elif op == 0x21:
            out += var[s.byte() + 0x128]
        elif op == 0x22:
            i = struct.unpack('>h', s.take(2))[0]
            out += var[i + 0x28]
        elif op <= 0x4a:
            out += var[op - 0x23]
        elif op <= 0xfd:
            i = (op - 0x4b) * 2
            out += TABLE[i:i + 2]
        elif op == 0xfe:
            x = s.byte()
            if x == 0:                                   # segment loader jump table
                seg = s.num(); cnt = s.num(); off = 6
                for _ in range(cnt):
                    off = off + s.num() - 6
                    for v in (0x3f3c, seg, 0xa9f0, off):
                        w16(v)
                for v in (0x3f3c, seg, 0xa9f0):
                    w16(v)
            elif x == 1:                                 # bsr / jmp d(a5) entry vectors
                a = s.num(); step = s.num(); cnt = s.num(); o = s.num()
                for v in (0x6100, a, 0x4eed, o):
                    w16(v)
                if step:
                    for _ in range(cnt):
                        a -= 8; o = (o + step) & 0xffff
                        for v in (0x6100, a, 0x4eed, o):
                            w16(v)
                else:
                    a -= 8
                    for _ in range(cnt):
                        o = s.num()
                        for v in (0x6100, a, 0x4eed, o):
                            w16(v)
                        a -= 8
            elif x == 2:                                 # byte run
                v = s.num() & 0xff; n = s.num()
                out += bytes([v]) * (n + 1)
            elif x == 3:                                 # word run
                v = s.num(); n = s.num()
                for _ in range(n + 1):
                    w16(v)
            elif x == 4:                                 # words, byte deltas
                v = s.num(); w16(v); n = s.num()
                for _ in range(max(n, 0)):
                    d = s.byte(); v += d - 256 if d & 0x80 else d; w16(v)
            elif x == 5:                                 # words, num deltas
                v = s.num(); w16(v); n = s.num()
                for _ in range(max(n, 0)):
                    v += s.num(); w16(v)
            elif x == 6:                                 # longs, num deltas
                v = s.num(); out += struct.pack('>I', v & 0xffffffff); n = s.num()
                for _ in range(max(n, 0)):
                    v += s.num(); out += struct.pack('>I', v & 0xffffffff)
            # x > 6: ignored, as in ncmp 0
        else:                                            # 0xff: end
            return bytes(out)


def decompress(d):
    """Return (data, dcmp id) or raise."""
    hlen, ver, attr, size = struct.unpack('>HBBI', d[4:12])
    did = struct.unpack('>h', d[14:16])[0] if ver == 8 else struct.unpack('>h', d[12:14])[0]
    if did != 0:
        raise ValueError('dcmp %d not supported' % did)
    out = dcmp0(d, hlen)
    if len(out) < size:
        raise ValueError('short: %d of %d bytes' % (len(out), size))
    return out[:size], did


def main():
    a = sys.argv[1:]
    check = a and a[0] == '--check'
    files = a[1:] if check else a[:1]
    for path in files:
        mb = open(path, 'rb').read()
        m = macfrag.read_macbinary(mb)
        res = macfrag.read_resources(m['rsrc'])
        n = bad = 0
        for t, lst in res.items():
            for i, (rid, nm, at, d) in enumerate(lst):
                if d[:4] != SIG:
                    continue
                n += 1
                try:
                    out, _ = decompress(d)
                except Exception as e:
                    bad += 1
                    print('  %s %d: %s' % (t.decode('mac_roman'), rid, e))
                    continue
                lst[i] = (rid, nm, at & ~0x01, out)
        print('%s: %d compressed, %d failed' % (path, n, bad))
        if check:
            continue
        if bad:
            sys.exit('not written')
        rsrc = macfrag.write_resources(res)
        h = bytearray(mb[:128])
        struct.pack_into('>I', h, 87, len(rsrc))
        struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
        pad = lambda x: x + bytes((-len(x)) % 128)
        open(a[1], 'wb').write(bytes(h) + pad(m['data']) + pad(rsrc))


if __name__ == '__main__':
    main()
