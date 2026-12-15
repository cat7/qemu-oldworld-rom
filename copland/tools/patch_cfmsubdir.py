#!/usr/bin/env python3
"""Make Copland D11E4's Code Fragment Manager honor an application's
appSubdirID, so applications find their libraries in a subfolder.

Mac OS CFM: an application whose 'cfrg' member has appSubdirID != 0 also
searches the folder named by its 'alis' resource with that ID (Office 98:
alis 199 "Office Folder" -> the Office subfolder, relative, one level down).
Copland's CFM (System Libraries:CodeFragmentServer) ignores it and searches
only the application file and its folder, plus the system folders, so Office
can't find Microsoft_Office_98 or the Excel 409 Lexicon in Office.

Copland's search folders take a depth: EstablishClosureSearching recognizes
and activates the application's folder with depth 0, and DeleteClosure
deactivates it with depth 0.  Depth 1 also takes in the libraries ('shlb')
of the folder's immediate subfolders (UpdateFolderUseCounts and
RecognizeContainedFolders recurse with depth-1).  The patch uses depth 1 for
an application whose captured cfrg has usage kApplicationCFrag and
appSubdirID != 0, else 0 as before.  So it searches every immediate
subfolder of the application's folder, not only the alias target: a superset
of the Mac OS search, used only by applications that ask for a subfolder.

The depth chosen is kept in the closure (grown from 0x48 to 0x4c bytes) so
that DeleteClosure deactivates what EstablishClosureSearching activated.

Code offsets (CodeFragmentServer code section, D11E4):
  0x160a8  EstablishClosureSearching: li r5,0 before RecognizeFolderContents
  0x160f0  EstablishClosureSearching: li r5,0 before ActivateKnownFSObject
           (both call the same depth routine: 0x160a8 runs only when the
           folder is newly recognized)
  0x18bd0  LoadClosure: li r5,0x48 (closure object size)
  0x18c2c  LoadClosure: stw r5,0x3c(r3) (r5 = 0: field init)
  0x19d10  DeleteClosure: li r5,0 before DeactivateKnownFSObject
  0xcb94   IsCandidateVisible: li r6,0, the depth for
           IsCfrgResourceInKnownFolder(candidate, closure+0x2c, 'shlb', depth);
           r10 = the closure there.  Without it a library in the subfolder is
           active but not visible to the application's closure.
closure+0x28 = known FSO of the application file; its +0x40 = the captured
cfrg (member 0 at +0x20: appSubdirID +0x34, usage +0x36).

usage: patch_cfmsubdir.py CODEFRAGMENTSERVER.bin OUT.bin   (MacBinary, hcopy -m)
"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag, pefedit

RECOGNIZE_FOLDER_CONTENTS = 0x1186c

SITES = {                     # offset: (original word, hook)
    0x160a8: (0x38a00000, 'choose'),
    0x160f0: (0x38a00000, 'choose_act'),
    0x18bd0: (0x38a00048, None),
    0x18c2c: (0x90a3003c, 'init'),
    0x19d10: (0x38a00000, 'depth_delete'),
    0xcb94: (0x38c00000, 'visible'),      # li r6,0 -> lwz r6,0x48(r10)
}


def D(op, rt, ra, imm):
    return op << 26 | rt << 21 | ra << 16 | (imm & 0xffff)


def asm(base):
    code, labels, fix = [], {}, []
    emit = code.append
    pc = lambda: base + 4 * len(code)
    lwz = lambda rt, d, ra: emit(D(32, rt, ra, d))
    stw = lambda rs, d, ra: emit(D(36, rs, ra, d))
    lbz = lambda rt, d, ra: emit(D(34, rt, ra, d))
    lha = lambda rt, d, ra: emit(D(42, rt, ra, d))
    li = lambda rt, i: emit(D(14, rt, 0, i))
    cmpwi = lambda ra, i: emit(D(11, 0, ra, i))
    blr = lambda: emit(0x4e800020)

    def bc(cond, lab):                    # cond: 'beq' / 'bne' (cr0)
        fix.append((len(code), cond, lab))
        emit(0)

    def label(n):
        labels[n] = pc()

    def choose_body(lab):
        lwz(10, 0x6c, 1)                  # closure (Establish frame)
        li(5, 0)
        lwz(11, 0x28, 10)                 # known FSO of the application file
        cmpwi(11, 0)
        bc('beq', lab)
        lwz(11, 0x40, 11)                 # captured cfrg
        cmpwi(11, 0)
        bc('beq', lab)
        lbz(12, 0x36, 11)                 # member 0 usage
        cmpwi(12, 1)                      # kApplicationCFrag
        bc('bne', lab)
        lha(12, 0x34, 11)                 # appSubdirID
        cmpwi(12, 0)
        bc('beq', lab)
        li(5, 1)
        label(lab)
        stw(5, 0x48, 10)

    # choose (0x160a8, newly recognized folder): r5 = depth, closure+0x48 =
    # r5.  Leaf, uses only r10-r12 besides r5.
    label('choose')
    choose_body('store1')
    blr()

    # choose_act (0x160f0, before ActivateKnownFSObject, r3-r9 = its
    # arguments, r3 = the application's folder): the same choice; with
    # depth 1 it first calls RecognizeFolderContents(folder, 'shlb', 1), so
    # that the subfolders are recognized also when the folder was known
    # already (0x160a8 runs only for a new folder).  RecognizeFolderContents
    # is Copland's own resync: known files and folders are kept.
    label('choose_act')
    choose_body('store2')
    cmpwi(5, 0)
    emit(0x4d820020)                      # beqlr: depth 0
    emit(0x7c0802a6)                      # mflr r0
    stw(0, 8, 1)
    emit(D(37, 1, 1, -0x60))              # stwu r1,-0x60(r1)
    for i, r in enumerate((3, 4, 6, 7, 8, 9)):
        stw(r, 0x38 + 4 * i, 1)
    li(5, 1)
    fix.append((len(code), 'bl', RECOGNIZE_FOLDER_CONTENTS))
    emit(0)
    for i, r in enumerate((3, 4, 6, 7, 8, 9)):
        lwz(r, 0x38 + 4 * i, 1)
    li(5, 1)
    emit(D(14, 1, 1, 0x60))               # addi r1,r1,0x60
    lwz(0, 8, 1)
    emit(0x7c0803a6)                      # mtlr r0
    blr()

    label('depth_delete')
    lwz(5, 0x68, 1)                       # closure (DeleteClosure frame)
    lwz(5, 0x48, 5)
    blr()

    label('init')                         # r5 = 0, r3 = new closure
    stw(5, 0x3c, 3)
    stw(5, 0x48, 3)
    blr()

    for i, cond, lab in fix:
        if cond == 'bl':
            code[i] = 0x48000001 | ((lab - (base + 4 * i)) & 0x3fffffc)
            continue
        off = labels[lab] - (base + 4 * i)
        bo = 12 if cond == 'beq' else 4
        code[i] = 16 << 26 | bo << 21 | 2 << 16 | (off & 0xfffc)
    return code, labels


def main():
    src, dst = sys.argv[1:3]
    mb = open(src, 'rb').read()
    m = macfrag.read_macbinary(mb)
    c = pefedit.Container(m['data'])
    s = c.secs[0]
    assert s['kind'] == 0 and s['unpk'] == s['total'] == len(s['raw'])
    text = bytearray(s['raw'])
    for off, (old, hook) in SITES.items():
        w, = struct.unpack('>I', text[off:off + 4])
        if w != old:
            sys.exit('CodeFragmentServer: %#x is %08x, not %08x (already patched?)' % (off, w, old))
    text += bytes((-len(text)) % 16)
    base = len(text)
    words, labels = asm(base)
    text += b''.join(struct.pack('>I', w) for w in words)
    for off, (old, hook) in SITES.items():
        if hook is None:
            new = 0x38a0004c                # li r5,0x4c
        elif hook == 'visible':
            new = 0x80ca0048                # lwz r6,0x48(r10): closure depth
        else:
            new = 0x48000001 | ((labels[hook] - off) & 0x3fffffc)   # bl hook
        struct.pack_into('>I', text, off, new)
    c.set_data_section(0, bytes(text))
    data = c.build()
    h = bytearray(mb[:128])                 # keep the original header (flags, dates)
    struct.pack_into('>I', h, 83, len(data))
    struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    open(dst, 'wb').write(bytes(h) + pad(data) + pad(m['rsrc']))
    print('CodeFragmentServer: hooks at code+%#x, %d words added' % (base, len(words)))


if __name__ == '__main__':
    main()
