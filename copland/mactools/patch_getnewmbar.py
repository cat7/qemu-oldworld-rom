#!/usr/bin/env python3
"""Make Copland D11E4's GetNewMBar return with ResError() == noErr when it
succeeds, as the Mac OS Menu Manager does.

GetNewMBar gets the MBAR, then GetMenu + InsertMenu for each menu ID.  On
Copland a GetMenu that works can still leave a resource error behind (its
MDEF lookup), so ResError() after a good GetNewMBar is nonzero.  Apple's
SimpleText 1.3.1 checks ResError() right after GetNewMBar(128) and stops with
"SimpleText is unable to run because of a serious error."

The patch rewrites the end of GetNewMBar (Menus fragment of MenusBundle, code
+0xa1bc..0xa210) in place: the menu loop's end test is tightened (same
behaviour, two words shorter) and the freed words call
LoadResource(mbarHandle) before the return.  The MBAR is already loaded, so
LoadResource succeeds and sets ResError to noErr.  The fragment keeps its
size, so the cfrg offsets of MenusBundle's other fragments do not change.

usage: patch_getnewmbar.py MENUSBUNDLE.bin OUT.bin
  MENUSBUNDLE.bin: MacBinary of Mac OS Folder:System Libraries:
  CoreMenusAndControls:MenusBundle (hcopy -m).
"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pefx import PEF, macbinary, cfrg_entries

FRAG = 'Menus'
GET_MENU_BAR, SET_MENU_BAR, DISPOSE_OLD, LOAD_RESOURCE = 0x17194, 0x1714c, 0x17584, 0x183ac

OLD = {  # code offset -> word, as shipped
    0xa174: 0x40800068,                                          # bge 0xa1dc
    0xa1bc: 0xa8610042, 0xa1c0: 0x38630001, 0xa1c4: 0xb0610042, 0xa1c8: 0xa8810042,
    0xa1cc: 0xa8a10040, 0xa1d0: 0x7c042800, 0xa1d4: 0x40800008, 0xa1d8: 0x4bffffa0,
    0xa1dc: 0x4800cfb9, 0xa1e0: 0x80410014, 0xa1e4: 0x90610048, 0xa1e8: 0x8081003c,
    0xa1ec: 0x28040000, 0xa1f0: 0x4182001c, 0xa1f4: 0x8061003c, 0xa1f8: 0x4800cf55,
    0xa1fc: 0x80410014, 0xa200: 0x8061003c, 0xa204: 0x4800d381, 0xa208: 0x80410014,
    0xa20c: 0x80610048, 0xa210: 0x48000008, 0xa214: 0x38600000,
}


def bl(at, to):
    return 0x48000001 | ((to - at) & 0x3fffffc)


def b(at, to):
    return 0x48000000 | ((to - at) & 0x3fffffc)


def bc(bo, bi, at, to):
    return 16 << 26 | bo << 21 | bi << 16 | ((to - at) & 0xfffc)


def new_words():
    w = {0xa174: bc(4, 0, 0xa174, 0xa1d4)}                       # bge 0xa1d4 (no menus)
    seq = [
        (0xa1bc, 0xa8610042),                    # lha r3,0x42(r1)     i
        (0xa1c0, 0x38630001),                    # addi r3,r3,1
        (0xa1c4, 0xb0610042),                    # sth r3,0x42(r1)
        (0xa1c8, 0xa8a10040),                    # lha r5,0x40(r1)     count
        (0xa1cc, 0x7c032800),                    # cmpw r3,r5
        (0xa1d0, bc(12, 0, 0xa1d0, 0xa178)),     # blt 0xa178          next menu
        (0xa1d4, bl(0xa1d4, GET_MENU_BAR)),
        (0xa1d8, 0x80410014),                    # lwz r2,0x14(r1)
        (0xa1dc, 0x90610048),                    # stw r3,0x48(r1)     new bar
        (0xa1e0, 0x8061003c),                    # lwz r3,0x3c(r1)     old bar
        (0xa1e4, 0x28030000),                    # cmplwi r3,0
        (0xa1e8, bc(12, 2, 0xa1e8, 0xa200)),     # beq 0xa200
        (0xa1ec, bl(0xa1ec, SET_MENU_BAR)),
        (0xa1f0, 0x80410014),                    # lwz r2,0x14(r1)
        (0xa1f4, 0x8061003c),                    # lwz r3,0x3c(r1)
        (0xa1f8, bl(0xa1f8, DISPOSE_OLD)),
        (0xa1fc, 0x80410014),                    # lwz r2,0x14(r1)
        (0xa200, 0x80610038),                    # lwz r3,0x38(r1)     MBAR handle
        (0xa204, bl(0xa204, LOAD_RESOURCE)),     # ResError = noErr
        (0xa208, 0x80410014),                    # lwz r2,0x14(r1)
        (0xa20c, 0x80610048),                    # lwz r3,0x48(r1)     return new bar
        (0xa210, b(0xa210, 0xa218)),
    ]
    w.update(dict(seq))
    return w


def main():
    src, dst = sys.argv[1:3]
    mb = bytearray(open(src, 'rb').read())
    t, c, d, r = macbinary(bytes(mb))
    ents = {n: (o, l) for n, o, l, u in cfrg_entries(r)}
    fo, fl = ents[FRAG]
    p = PEF(d[fo:fo + fl])
    code = p.secs[0]
    assert code['kind'] == 0 and code['packed'] == code['unpk']
    base = 128 + fo + code['off']           # MacBinary data fork starts at 128
    get = lambda o: struct.unpack('>I', mb[base + o:base + o + 4])[0]
    bad = {o: get(o) for o, v in OLD.items() if get(o) != v}
    if bad:
        sys.exit('MenusBundle: unexpected code %s (already patched?)' %
                 ', '.join('%#x=%08x' % kv for kv in bad.items()))
    for o, v in new_words().items():
        struct.pack_into('>I', mb, base + o, v)
    open(dst, 'wb').write(mb)
    print('MenusBundle: GetNewMBar calls LoadResource(MBAR) before returning')


if __name__ == '__main__':
    main()
