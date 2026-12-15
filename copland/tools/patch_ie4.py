#!/usr/bin/env python3
"""Patch Internet Explorer 4.01 (PPC, MacBinary) to run its "IE Stubs" binder on Copland.

IE's CFM init routine keeps the fileSpec pointer from CFragSystem7InitBlock and
later opens its own data fork through it.  On Copland that pointer is only
valid during the init call (afterwards it points at stack junk: FSpOpenDF -43,
"An error occurred loading the MathLib library").

Also: Copland's DragLib has no TEGetHiliteRgn (IE crashes jumping to an
unbound stub when you click in the window); the two callers are disabled.

Fix: append a small routine to the code section that calls the original init
helper and then copies the 70-byte FSSpec into new zero-fill space at the end
of the data section, pointing IE's saved fileSpec there.

usage: patch_ie4.py IN.bin OUT.bin
"""
import struct, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import macfrag, pefparse

CALL_SITE = 0x0f0d44      # bl 0x14c8fc inside the CFM init routine
INIT_HELPER = 0x14c8fc    # copies the init block into the loader globals
BLOCKMOVE_GLUE = 0x1d0cdc  # cross-TOC glue for InterfaceLib:BlockMoveData
GLOBALS_TOC = -0x60f0     # TOC slot -> loader globals (fileSpec ptr at +0x12)
# Copland's DragLib lacks TEGetHiliteRgn; IE's two "point in TE selection" helpers
# call it whenever the Drag Manager is present.  Make them answer "no" by
# turning the "drag available" branch into a nop (falls into "li r3,0; b exit").
NOP_BRANCHES = {0x002280: 0x4082000c, 0x00c548: 0x4082000c}

def bl(frm, to):
    d = to - frm
    assert -0x2000000 <= d < 0x2000000
    return 0x48000001 | (d & 0x3fffffc)

def main(src, dst):
    mb = macfrag.read_macbinary(open(src, 'rb').read())
    pef = bytearray(mb['data'])
    p = pefparse.PEF(bytes(pef))
    code, data = p.secs[0], p.secs[1]
    assert code['kind'] == 0 and data['kind'] == 2
    assert struct.unpack('>I', pef[code['off'] + CALL_SITE:][:4])[0] == bl(CALL_SITE, INIT_HELPER), \
        'not IE 4.01 PPC (or already patched)'

    spec_off = (data['total'] + 3) & ~3          # new zero-fill FSSpec storage
    new_total = spec_off + 0x48
    cave = code['total']                          # cave at end of code section
    delta = 0x80
    assert data['off'] == code['off'] + code['packed']
    lo = (spec_off - 0x8000) & 0xffff              # r4 = r2 + (spec_off - 0x8000)
    ha = ((spec_off - 0x8000) + 0x8000) >> 16

    ins = []
    def at(): return cave + 4 * len(ins)
    ins += [0x7c0802a6,                 # mflr r0
            0x93e1fffc,                 # stw r31,-4(r1)
            0x90010008,                 # stw r0,8(r1)
            0x9421ffb0,                 # stwu r1,-0x50(r1)
            0x7c7f1b78]                 # mr r31,r3
    ins.append(bl(at(), INIT_HELPER))   # bl init helper (same TOC)
    ins += [0x801f000c,                 # lwz r0,0xc(r31)      where
            0x2c000001,                 # cmpwi r0,1           kDataForkCFragLocator
            None,                       # bne done
            0x807f0010,                 # lwz r3,0x10(r31)     fileSpec
            0x28030000,                 # cmplwi r3,0
            None,                       # beq done
            0x3c820000 | ha,            # addis r4,r2,ha
            0x38840000 | lo,            # addi r4,r4,lo
            0x80a20000 | (GLOBALS_TOC & 0xffff),  # lwz r5,globals(r2)
            0x90850012,                 # stw r4,0x12(r5)
            0x38a00046]                 # li r5,70
    ins.append(bl(at(), BLOCKMOVE_GLUE))
    ins.append(0x80410014)              # lwz r2,0x14(r1)
    done = at()
    ins += [0x80010058,                 # lwz r0,0x58(r1)
            0x38210050,                 # addi r1,r1,0x50
            0x7c0803a6,                 # mtlr r0
            0x83e1fffc,                 # lwz r31,-4(r1)
            0x4e800020]                 # blr
    for i, w in enumerate(ins):
        if w is None:
            here = cave + 4 * i
            cond = 0x40820000 if ins[i - 1] == 0x2c000001 else 0x41820000
            ins[i] = cond | ((done - here) & 0xfffc)
    blob = b''.join(struct.pack('>I', w) for w in ins)
    assert len(blob) <= delta
    blob += bytes(delta - len(blob))

    # splice: code grows by delta, everything after it shifts
    end = code['off'] + code['packed']
    pef[end:end] = blob
    struct.pack_into('>I', pef, code['off'] + CALL_SITE, bl(CALL_SITE, cave))
    for off, want in NOP_BRANCHES.items():
        assert struct.unpack('>I', pef[code['off'] + off:][:4])[0] == want
        struct.pack_into('>I', pef, code['off'] + off, 0x60000000)
    for s in p.secs:
        h = s['hdr']
        if s is code:
            struct.pack_into('>III', pef, h + 8, code['total'] + delta, code['unpk'] + delta,
                             code['packed'] + delta)
        elif s['off'] >= end:
            struct.pack_into('>I', pef, h + 20, s['off'] + delta)
    struct.pack_into('>I', pef, data['hdr'] + 8, new_total)
    pefparse.PEF(bytes(pef))   # sanity: still parses

    # cfrg: whole-fork member length
    rsrc = bytearray(mb['rsrc'])
    doff = struct.unpack('>I', rsrc[:4])[0]
    old = struct.pack('>4sIIIIhBBII', b'pwpc', 0, 0, 0, 0, 0, 1, 1, 0, len(mb['data']))
    res = macfrag.read_resources(bytes(rsrc))
    cf = res[b'cfrg'][0][3]
    i = bytes(rsrc).find(cf)
    assert i > 0
    ln_at = i + 32 + 28
    assert struct.unpack('>I', rsrc[ln_at:ln_at + 4])[0] == len(mb['data'])
    struct.pack_into('>I', rsrc, ln_at, len(pef))

    open(dst, 'wb').write(macfrag.write_macbinary(mb['name'], mb['type'], mb['creator'],
                                                  bytes(pef), bytes(rsrc)))
    print(f'cave at code+{cave:#x}, FSSpec copy at data+{spec_off:#x}, '
          f'data fork {len(mb["data"])} -> {len(pef)}')

if __name__ == '__main__':
    main(*sys.argv[1:3])
