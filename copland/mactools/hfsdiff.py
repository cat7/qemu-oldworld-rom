#!/usr/bin/env python3
"""List or compare the files of HFS disk images, reading the catalog directly
(no hfsutils, no mounting, read-only).

usage: hfsdiff.py IMG START                       list: path, type/creator, sizes
       hfsdiff.py IMG_A START_A IMG_B START_B     what differs from A to B
       [--under 'Mac OS Folder']                  only that folder (and below)

START is the HFS partition's first 512-byte block (720 on the disks used
here).  Files are compared by both forks' contents (SHA-1), not by dates.
Paths are relative to the volume root, ':'-separated, without the volume
name, so two volumes with different names compare.
"""
import hashlib, struct, sys


class HFS:
    def __init__(self, img, start):
        self.f = open(img, 'rb')
        self.base = start * 512
        mdb = self.rd(1024, 512)
        assert mdb[:2] == b'BD', 'not an HFS volume at that block'
        self.blksz = struct.unpack('>I', mdb[0x14:0x18])[0]
        self.alst = struct.unpack('>H', mdb[0x1c:0x1e])[0]
        self.xt = self.extents(mdb[0x86:0x92])
        self.ct = self.extents(mdb[0x96:0xa2])
        self.overflow = self.read_overflow()

    def rd(self, off, n):
        self.f.seek(self.base + off)
        return self.f.read(n)

    @staticmethod
    def extents(rec):
        e = struct.unpack('>6H', rec)
        return [(e[i], e[i + 1]) for i in (0, 2, 4) if e[i + 1]]

    def read_extents(self, exts, length):
        out = bytearray()
        for sb, cnt in exts:
            out += self.rd(self.alst * 512 + sb * self.blksz, cnt * self.blksz)
            if len(out) >= length:
                break
        return bytes(out[:length])

    def node(self, exts, n):
        off = n * 512                     # node n of the B-tree file
        for sb, cnt in exts:
            if off < cnt * self.blksz:
                return self.rd(self.alst * 512 + sb * self.blksz + off, 512)
            off -= cnt * self.blksz
        raise ValueError('B-tree node %d outside the file' % n)

    def nodes(self, exts):
        """The leaf nodes in order, following the chain from the header's
        first leaf.  Free nodes can still hold stale records: never scan."""
        hdr = self.node(exts, 0)
        n = struct.unpack('>I', hdr[24:28])[0]          # bthFNode
        seen = set()
        while n and n not in seen:
            seen.add(n)
            nd = self.node(exts, n)
            yield nd
            n = struct.unpack('>I', nd[0:4])[0]          # ndFLink

    @staticmethod
    def leaf_records(node):
        if node[8] != 0xff:              # leaf nodes only
            return
        for r in range(struct.unpack('>H', node[10:12])[0]):
            ro = struct.unpack('>H', node[510 - 2 * r:512 - 2 * r])[0]
            kl = node[ro]
            do = ro + kl + 1
            do += do & 1
            yield node[ro + 1:ro + 1 + kl], node[do:]

    def read_overflow(self):
        ov = {}
        for node in self.nodes(self.xt):
            for key, data in self.leaf_records(node):
                if len(key) < 7:
                    continue
                fork, fid, start = struct.unpack('>BIH', key[:7])   # no reserved byte here
                ov.setdefault((fork, fid), []).append((start, self.extents(data[:12])))
        return ov

    def fork(self, fid, ftype, first, length):
        exts = list(first)
        if sum(c for s, c in exts) * self.blksz < length:
            for start, more in sorted(self.overflow.get((ftype, fid), [])):
                exts += more
        return self.read_extents(exts, length)

    def forks(self, want):
        """Both forks of the file at path `want` (as files() names it), or None."""
        for p, d, fid in self.records():
            if p == want:
                dlen = struct.unpack('>I', d[26:30])[0]
                rlen = struct.unpack('>I', d[36:40])[0]
                return (self.fork(fid, 0x00, self.extents(d[74:86]), dlen),
                        self.fork(fid, 0xff, self.extents(d[86:98]), rlen))
        return None

    def records(self):
        dirs, files = {}, []
        for node in self.nodes(self.ct):
            for key, d in self.leaf_records(node):
                parent = struct.unpack('>I', key[1:5])[0]
                name = key[6:6 + key[5]].decode('mac_roman')
                if d[0] == 1:
                    dirs[struct.unpack('>I', d[6:10])[0]] = (parent, name)
                elif d[0] == 2:
                    files.append((parent, name, d))

        def path(did):
            parts = []
            while did in dirs and did != 2:
                did, n = dirs[did]
                parts.append(n)
            return ':'.join(reversed(parts))

        for parent, name, d in files:
            p = path(parent)
            yield (p + ':' if p else '') + name, d, struct.unpack('>I', d[20:24])[0]

    def files(self):
        dirs, files = {}, []
        for node in self.nodes(self.ct):
            for key, d in self.leaf_records(node):
                parent = struct.unpack('>I', key[1:5])[0]
                name = key[6:6 + key[5]].decode('mac_roman')
                if d[0] == 1:
                    dirs[struct.unpack('>I', d[6:10])[0]] = (parent, name)
                elif d[0] == 2:
                    files.append((parent, name, d))

        def path(did):
            parts = []
            while did in dirs and did != 2:
                did, n = dirs[did]
                parts.append(n)
            return ':'.join(reversed(parts))

        for parent, name, d in files:
            p = path(parent)
            fid = struct.unpack('>I', d[20:24])[0]
            dlen = struct.unpack('>I', d[26:30])[0]
            rlen = struct.unpack('>I', d[36:40])[0]
            data = self.fork(fid, 0x00, self.extents(d[74:86]), dlen)
            rsrc = self.fork(fid, 0xff, self.extents(d[86:98]), rlen)
            yield ((p + ':' if p else '') + name,
                   (d[4:8] + b'/' + d[8:12]).decode('mac_roman'), dlen, rlen,
                   hashlib.sha1(data).hexdigest()[:12], hashlib.sha1(rsrc).hexdigest()[:12])


def table(img, start, under):
    t = {}
    for p, tc, dl, rl, hd, hr in HFS(img, start).files():
        if under and not (p == under or p.startswith(under + ':')):
            continue
        t[p] = (tc, dl, rl, hd, hr)
    return t


def main():
    a = sys.argv[1:]
    under = None
    if '--under' in a:
        i = a.index('--under')
        under = a[i + 1]
        del a[i:i + 2]
    if len(a) == 2:
        for p, (tc, dl, rl, hd, hr) in sorted(table(a[0], int(a[1]), under).items()):
            print('%-9s %9d %9d  %s' % (tc, dl, rl, p))
        return
    if len(a) != 4:
        sys.exit(__doc__)
    ta = table(a[0], int(a[1]), under)
    tb = table(a[2], int(a[3]), under)
    for p in sorted(set(ta) | set(tb)):
        x, y = ta.get(p), tb.get(p)
        if x == y:
            continue
        if x is None:
            print('added    %-9s %s' % (y[0], p))
        elif y is None:
            print('removed  %-9s %s' % (x[0], p))
        else:
            what = [w for w, i, j in (('type', 0, 0), ('data', 3, 3), ('rsrc', 4, 4)) if x[i] != y[j]]
            print('changed  %-9s %s  (%s)' % (y[0], p, ','.join(what)))


if __name__ == '__main__':
    main()
