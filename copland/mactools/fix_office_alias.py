#!/usr/bin/env python3
"""Point an Office 98 application's "Office Folder" alias at this disk.

usage: fix_office_alias.py IMG START APP_IN.bin APP_OUT.bin "Folder:Path:Office"
  IMG/START   the HFS disk image and its partition start (512-byte blocks)
  APP_IN.bin  the application as MacBinary (hcopy -m)
  path        the Office folder, from the volume root, e.g.
              "Mac OS 8 Applications:Microsoft Office 98:Office"

Word, Excel and PowerPoint find their shared libraries through 'alis' 199
("Office Folder"), made on Microsoft's build volume "Microsoft Corporation"
and meant to be resolved relative to the application (1 level up, 1 down).
Copland's ResolveAlias does not try the relative path: -35 (no such volume),
and the application says it cannot load the Microsoft Office 98 shared
libraries.  This rewrites the record in place for the volume in IMG: volume
name and creation date, parent folder and folder IDs, folder creation date;
the stale absolute path is dropped.  Run it again if the disk or the Office
folder changes (e.g. after copying Office to another disk).
"""
import struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag


def catalog(img, start):
    f = open(img, 'rb')
    base = start * 512
    def rd(o, n):
        f.seek(base + o)
        return f.read(n)
    mdb = rd(1024, 512)
    assert mdb[:2] == b'BD', 'not HFS'
    crdate = struct.unpack('>I', mdb[2:6])[0]
    vname = mdb[0x24 + 1:0x24 + 1 + mdb[0x24]]
    blk = struct.unpack('>I', mdb[0x14:0x18])[0]
    alst = struct.unpack('>H', mdb[0x1c:0x1e])[0]
    ext = struct.unpack('>6H', mdb[0x96:0xa2])
    recs = {}
    for i in (0, 2, 4):
        for b in range(ext[i], ext[i] + ext[i + 1]):
            for k in range(blk // 512):
                node = rd(alst * 512 + b * blk + k * 512, 512)
                if node[8] != 0xff:          # leaf nodes only
                    continue
                for r in range(struct.unpack('>H', node[10:12])[0]):
                    ro = struct.unpack('>H', node[510 - 2 * r:512 - 2 * r])[0]
                    kl = node[ro]
                    if kl == 0:
                        continue
                    par = struct.unpack('>I', node[ro + 2:ro + 6])[0]
                    name = bytes(node[ro + 7:ro + 7 + node[ro + 6]])
                    do = ro + kl + 1
                    do += do & 1
                    if node[do] == 1:        # folder: dirDirID, dirCrDat
                        cnid, cr = struct.unpack('>II', node[do + 6:do + 14])
                        recs[(par, name.lower())] = ('d', cnid, cr, name)
                    elif node[do] == 2:      # file: filFlNum, filCrDat
                        cnid = struct.unpack('>I', node[do + 20:do + 24])[0]
                        cr = struct.unpack('>I', node[do + 44:do + 48])[0]
                        recs[(par, name.lower())] = ('f', cnid, cr, name)
    return vname, crdate, recs


def lookup(recs, path):
    par, parent, rec = 1, None, None
    cur = 2                                   # root folder
    for comp in path.split(':'):
        rec = recs.get((cur, comp.encode('mac_roman').lower()))
        if not rec:
            raise SystemExit('not found: %r in %s' % (comp, path))
        parent, par, cur = cur, cur, rec[1]
    return par, rec


def main():
    img, start, src, dst, path = sys.argv[1:6]
    vname, vcr, recs = catalog(img, int(start))
    par, (kind, cnid, cr, name) = lookup(recs, path)
    assert kind == 'd', 'target is not a folder'
    pname = path.split(':')[-2].encode('mac_roman') if ':' in path else vname

    b = bytearray(open(src, 'rb').read())
    m = macfrag.read_macbinary(bytes(b))
    r = m['rsrc']
    res = macfrag.read_resources(r)
    old = [x for x in res.get(b'alis', []) if x[0] == 199]
    if not old:
        raise SystemExit('no alis 199')
    a = bytearray(old[0][3])
    assert struct.unpack('>H', a[6:8])[0] == 2, 'alias version'
    rec = bytearray(a[:150])
    rec[10:38] = bytes([len(vname)]) + vname + bytes(27 - len(vname))
    struct.pack_into('>I', rec, 38, vcr)
    struct.pack_into('>I', rec, 46, par)
    rec[50:114] = bytes([len(name)]) + name + bytes(63 - len(name))
    struct.pack_into('>II', rec, 114, cnid, cr)
    tag = struct.pack('>HH', 0, len(pname)) + pname + bytes(len(pname) & 1)
    rec += tag + struct.pack('>HH', 0xffff, 0)
    struct.pack_into('>H', rec, 4, len(rec))
    if len(rec) > len(a):
        raise SystemExit('new alias %d bytes > old %d' % (len(rec), len(a)))

    # patch in place: find the resource's data in the fork, shrink its length
    doff = struct.unpack('>I', r[:4])[0]
    pos = r.find(bytes(a), doff)
    assert pos > 4 and r.find(bytes(a), pos + 1) < 0
    assert struct.unpack('>I', r[pos - 4:pos])[0] == len(a)
    r = bytearray(r)
    r[pos - 4:pos] = struct.pack('>I', len(rec))
    r[pos:pos + len(a)] = rec + bytes(len(a) - len(rec))
    dlen = struct.unpack('>I', b[83:87])[0]
    r0 = 128 + ((dlen + 127) // 128) * 128
    b[r0:r0 + len(r)] = r
    open(dst, 'wb').write(b)
    print('alis 199 -> %s:%s (parent %d, folder %d), %d bytes' %
          (vname.decode('mac_roman'), path, par, cnid, len(rec)))


if __name__ == '__main__':
    main()
