#!/usr/bin/env python3
"""Alias records for items on an HFS disk image (Copland resolves only the
absolute part of an alias: volume name + creation date, parent folder ID,
name/ID; it never tries the relative path).

  hfsalias.py file IMG START TARGET OUT.bin
      write a Finder alias file (MacBinary, isAlias) to TARGET, e.g.
      "Mac OS 8 Applications:Microsoft Office 98:Office:Microsoft Office 98";
      copy it to the disk with hcopy -m
  hfsalias.py show IMG START PATH
      print what an alias to PATH contains

START: partition start in 512-byte blocks (720 on the Copland disks).
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag


def catalog(img, start):
    """volume name, volume creation date, {(parent ID, lower-case name): record}"""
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
                        recs[(par, name.lower())] = dict(kind='d', id=cnid, cr=cr, name=name)
                    elif node[do] == 2:      # file: type, creator, filFlNum, filCrDat
                        recs[(par, name.lower())] = dict(
                            kind='f', type=node[do + 4:do + 8], creator=node[do + 8:do + 12],
                            id=struct.unpack('>I', node[do + 20:do + 24])[0],
                            cr=struct.unpack('>I', node[do + 44:do + 48])[0], name=name)
    return vname, crdate, recs


def lookup(recs, path):
    """(parent folder ID, record) of PATH (from the volume root)"""
    cur, par, rec = 2, 1, None
    for comp in path.split(':'):
        rec = recs.get((cur, comp.encode('mac_roman').lower()))
        if not rec:
            raise SystemExit('not found: %r in %s' % (comp, path))
        par, cur = cur, rec['id']
    return par, rec


def record(img, start, path, template=None):
    """alias record (version 2) to PATH; template: an existing record whose
    other fields (user type, volume attributes...) are kept"""
    vname, vcr, recs = catalog(img, start)
    par, r = lookup(recs, path)
    parts = path.split(':')
    pname = parts[-2].encode('mac_roman') if len(parts) > 1 else vname
    a = bytearray(template[:150]) if template else bytearray(150)
    struct.pack_into('>HH', a, 6, 2, 1 if r['kind'] == 'd' else 0)   # version, kind
    a[10:38] = bytes([len(vname)]) + vname + bytes(27 - len(vname))
    struct.pack_into('>I', a, 38, vcr)
    struct.pack_into('>I', a, 46, par)
    a[50:114] = bytes([len(r['name'])]) + r['name'] + bytes(63 - len(r['name']))
    struct.pack_into('>II', a, 114, r['id'], r['cr'])
    if r['kind'] == 'f':
        a[122:126] = r['type']
        a[126:130] = r['creator']
    else:
        a[122:130] = bytes(8)
    if not template:
        struct.pack_into('>hh', a, 130, -1, -1)     # no relative path
    a += struct.pack('>HH', 0, len(pname)) + pname + bytes(len(pname) & 1)   # parent name
    full = (vname + b':' + path.encode('mac_roman'))
    a += struct.pack('>HH', 2, len(full)) + full + bytes(len(full) & 1)      # full path
    a += struct.pack('>HH', 0xffff, 0)
    struct.pack_into('>H', a, 4, len(a))
    return bytes(a), r


def alias_file(img, start, path):
    """MacBinary of a Finder alias file to PATH"""
    rec, r = record(img, start, path)
    rsrc = macfrag.write_resources({b'alis': [(0, b'', 0, rec)]})
    name = r['name'][:31]
    ftype = r['type'] if r['kind'] == 'f' else b'fdrp'
    creator = r['creator'] if r['kind'] == 'f' else b'MACS'
    b = bytearray(macfrag.write_macbinary(name, ftype, creator, b'', rsrc))
    b[73] |= 0x80                                   # Finder flags: isAlias
    struct.pack_into('>H', b, 124, macfrag.crc16(bytes(b[:124])))
    return bytes(b)


def main():
    cmd = sys.argv[1]
    if cmd == 'file':
        img, start, target, out = sys.argv[2:6]
        open(out, 'wb').write(alias_file(img, int(start), target))
        print('alias file to %s -> %s' % (target, out))
    elif cmd == 'show':
        img, start, path = sys.argv[2:5]
        rec, r = record(img, int(start), path)
        print(r, len(rec))
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
