#!/usr/bin/env python3
"""Second appSubdirID patch for Copland D11E4's CodeFragmentServer: let every
load in an application's process (GetSharedLibrary, not only the
application's own closure) see the libraries in the application folder's
immediate subfolders.  Apply after patch_cfmsubdir.py.

patch_cfmsubdir.py gives the application's closure depth 1.  A later
GetSharedLibrary("Microsoft_Assistant_98") starts a new closure with no root
file or folder (closure+0x28/+0x2c = 0, depth 0).  Its candidates are made
visible only by the process's lists: process+0x50 holds 0x18-byte entries
(from +0xc): +8 known FSO, +0x10 type, +0x14 depth.  Entry 0 is the
application file (FSO+0x1c bit 0x10 set: a file), entry 1 its folder ('shlb', depth 0).  So Office's
fragments in Office: were invisible: -2804 "Can't load Microsoft_Assistant_98,
in closure for Microsoft_Assistant_98" (Excel Assistant, PowerPoint Drawing,
probably Word's Visual Basic Editor), shown by the apps as "not enough
memory to load ...".

IsCandidateVisible (code 0xc918) reads an entry's depth at 0xcad8
(lwz r6,0x14(r11); r11 = entry, 0x44(r1) = the list, 0x50(r1) = the entry's
FSO).  The hook returns depth 1 instead of 0 when entry 0 of the list is a
file whose captured cfrg (FSO+0x40) has member 0 usage kApplicationCFrag
(+0x36) and appSubdirID != 0 (+0x34), and the entry is entry 1 of the list:
the application's folder, added right after the application file (seen in
every dump; the FSO parent link is not at a fixed offset, so no FSO test).  Same rule and same superset as patch_cfmsubdir.py.  The
subfolders' libraries are already recognized and active: the application's
closure did that with depth 1.

usage: patch_cfmprocdepth.py CODEFRAGMENTSERVER.bin OUT.bin   (MacBinary)
"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag, pefedit

SITE, OLD = 0xcad8, 0x80cb0014          # lwz r6,0x14(r11)


def D(op, rt, ra, imm):
    return op << 26 | rt << 21 | ra << 16 | (imm & 0xffff)


def hook():
    lwz = lambda rt, d, ra: D(32, rt, ra, d)
    lbz = lambda rt, d, ra: D(34, rt, ra, d)
    lha = lambda rt, d, ra: D(42, rt, ra, d)
    cmpwi = lambda ra, i: D(11, 0, ra, i)
    BNELR, BEQLR, BLR = 0x4c820020, 0x4d820020, 0x4e800020
    return [
        lwz(6, 0x14, 11),          # depth of the entry
        cmpwi(6, 0), BNELR,
        lwz(7, 0x44, 1),           # the process's list
        lwz(8, 4, 7),              # count
        cmpwi(8, 0), BEQLR,
        lwz(7, 0x14, 7),           # entry 0 FSO (list+0xc+8)
        lwz(8, 0x1c, 7),           # flags: 0x10 = file (IsCandidateVisible 0xcaa4)
        D(28, 8, 8, 0x10),         # andi. r8,r8,0x10
        BEQLR,
        lwz(8, 0x40, 7),           # captured cfrg
        cmpwi(8, 0), BEQLR,
        lbz(9, 0x36, 8), cmpwi(9, 1), BNELR,     # kApplicationCFrag
        lha(9, 0x34, 8), cmpwi(9, 0), BEQLR,     # appSubdirID
        lwz(9, 0x44, 1),           # the list again
        D(14, 9, 9, 0x24),         # addi r9,r9,0x24: entry 1 (list+0xc+0x18)
        D(31, 0, 9, 0) | 11 << 11, # cmpw r9,r11: this entry is entry 1
        BNELR,
        D(14, 6, 0, 1),            # li r6,1
        BLR,
    ]


def main():
    src, dst = sys.argv[1:3]
    mb = open(src, 'rb').read()
    m = macfrag.read_macbinary(mb)
    c = pefedit.Container(m['data'])
    s = c.secs[0]
    assert s['kind'] == 0 and s['unpk'] == s['total'] == len(s['raw'])
    text = bytearray(s['raw'])
    w, = struct.unpack('>I', text[SITE:SITE + 4])
    if w != OLD:
        sys.exit('CodeFragmentServer: %#x is %08x, not %08x (already patched?)' % (SITE, w, OLD))
    if struct.unpack('>I', text[0xcb94:0xcb98])[0] != 0x80ca0048:
        sys.exit('apply patch_cfmsubdir.py first')
    text += bytes((-len(text)) % 16)
    base = len(text)
    text += b''.join(struct.pack('>I', x) for x in hook())
    struct.pack_into('>I', text, SITE, 0x48000001 | ((base - SITE) & 0x3fffffc))
    c.set_data_section(0, bytes(text))
    data = c.build()
    h = bytearray(mb[:128])
    struct.pack_into('>I', h, 83, len(data))
    struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    open(dst, 'wb').write(bytes(h) + pad(data) + pad(m['rsrc']))
    print('CodeFragmentServer: process-depth hook at code+%#x' % base)


if __name__ == '__main__':
    main()
