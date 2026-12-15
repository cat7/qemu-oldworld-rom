#!/usr/bin/env python3
"""Patch Microsoft Office 98's shared library for Copland D11E4.

usage: patch_office98.py IN.bin OUT.bin
IN.bin: "Office:Microsoft Office 98" (shlb/MSOF) as MacBinary (hcopy -m).

Fragment Microsoft_Office_98
---------------------------
Its init routine patches OS trap 0xA0AE (_VADBProc, the ADB completion hook)
to notice keyboard/mouse activity.  Copland refuses it ("SetTrapAddress called
on a trap that can't be set"), Mixed Mode then fails ("selector not in RD,
N->E") and the system loops on SysError(-2526): Word, Excel and PowerPoint say
they cannot load the Office 98 shared libraries.

  code+0x2e28  beq 0x2e50 -> b 0x2e50   never install the hook
  code+0x5d8b8 bl SetOSTrapAddress -> nop   nor restore it at quit
  code+0x5d8bc lwz r2,20(r1) -> nop        (the TOC was saved there only by the call)

After NewTSMDocument/UseInputWindow, routine code+0x37b8 calls _OSDispatch
(0xA88F) itself through CallUniversalProc with the undocumented selector 0x55
(procInfo 0x3ae), but only if Gestalt 'os  ' bit 10 is set.  Copland sets the
bit, but its _OSDispatch routine descriptor has no selector 0x55: "Mixed Mode
fatal error: selector not in RD, N->E", then the SysError(-2526) loop.

  code+0x37f4  bne 0x37fc -> nop         take Office's own "bit clear" path (returns 0)

Routine code+0xd898 makes generated code executable.  With its flag set it
calls _HWPriv selector 9 itself: CallOSTrapUniversalProc(GetOSTrapAddress
(0xA198), ...).  Copland's trap table entry for _HWPriv is no 68k address
(a0980003): the 68k emulator jumps there and the machine stops in the
low-level debugger.  The other branch calls MakeDataExecutable, which does
the same.

  code+0xd8b8  beq 0xd8f0 -> b 0xd8f0   always MakeDataExecutable

Routine code+0x11e88 (an app's menu gets Office's defproc stub) asks
code+0x11f1c whether the menu's menuProc handle already is an Office stub by
reading **h+4.  On Copland (**menu).menuProc is a handle whose master
pointer is a low address (0x1065c) that is not mapped: DSI, the app stops in
the low-level debugger (PowerPoint started by Excel to configure Office
components).  The routine is rewritten in its own 14 words to answer "no"
when the master pointer is below 1 MB (its only caller ignores the result,
so the early returns leave r3 as it is).

  code+0x11f1c..0x11f50

The library's CFM init routine calls WlmInit itself when LMGetMenuList() is
not nil (it assumes a late load into a running host).  On Mac OS 8 an Office
application loads it before InitMenus, so it does not; Copland already has a
menu list at that point.  Office then starts twice: the application's
_WlmStartup finds its window class (hInstance = connection ID) already
registered, RegisterClass fails, and Word stops with "The application was
unable to start due to an error" (failure 9, DITL 17006).

  code+0xf0    beq 0xf8 -> b 0xf8        never self-initialize at load

Fragment FirstRunInstaller
--------------------------
Word/Excel/PowerPoint run it (MsoFFirstRunCheck) on their first launch: it
starts "Microsoft Office First Run" and sends it an Apple event ('MVis'/'MVai')
saying what to install.

1. It first asks the Finder (type 'FNDR', creator 'MACS') to open the
   installer.  Copland's Finder has another type, and the process search at
   code+0x12fc only stops when it finds that Finder: an endless loop.  Skip
   that path; the installer's own fallback launches First Run itself.

  code+0x1018  bl 0x10a0 -> li r3,-1      "Finder not available"

2. Copland's Process Manager makes a newly launched application reachable by
   Apple events only after the launching application has yielded once:
   AESend right after LaunchApplication(launchContinue) returns -609 (by
   signature) or -600 (by process).  Mac OS queues the event.  The installer
   took the error as "cannot launch the First Run Installer".  AESend now
   goes through a stub (in the space of the skipped Finder routine,
   code+0x10a0) that retries on -609/-600, yielding with
   WaitNextEvent(no events) between tries (WaitNextEvent is found with
   GetSharedLibrary/FindSymbol, which the fragment imports).

  code+0x1548  bl AESend -> bl 0x10a0 (stub)
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag, pefparse

PATCHES = {  # fragment: [(code offset, original word, new word)]
    'Microsoft_Office_98': [
        (0x2e28, 0x41a20028, 0x48000028),
        (0x5d8b8, 0x4bfb1d85, 0x60000000),
        (0x5d8bc, 0x80410014, 0x60000000),
        (0x37f4, 0x40a20008, 0x60000000),
        (0xd8b8, 0x41a20038, 0x48000038),
        (0xf0, 0x419a0008, 0x48000008),
        # code+0x11f1c: is this defproc handle Office's own stub?  Guard the
        # master pointer (Copland's menuProc handles point below 1 MB).
        (0x11f1c, 0x81630000, 0x81630000),   # lwz r11,0(r3)
        (0x11f20, 0x814b0004, 0x756afff0),   # andis. r10,r11,0xfff0
        (0x11f24, 0x7f0a2040, 0x4d820020),   # beqlr
        (0x11f28, 0x41ba0008, 0x814b0004),   # lwz r10,4(r11)
        (0x11f2c, 0x48057148, 0x7f0a2040),   # cmplw cr6,r10,r4
        (0x11f30, 0x396b0002, 0x4c9a0020),   # bnelr cr6
        (0x11f34, 0x814b0000, 0x814b0002),   # lwz r10,2(r11)
        (0x11f38, 0x38600001, 0x38600001),   # li r3,1
        (0x11f3c, 0x91450000, 0x91450000),   # stw r10,0(r5)
        (0x11f40, 0x814b0004, 0x814b0006),   # lwz r10,6(r11)
        (0x11f44, 0xa16b0008, 0xa16b000a),   # lhz r11,10(r11)
        (0x11f48, 0x91450004, 0x91450004),   # stw r10,4(r5)
        (0x11f4c, 0xb1650008, 0xb1650008),   # sth r11,8(r5)
        (0x11f50, 0x4e800020, 0x4e800020),   # blr
    ],
    'FirstRunInstaller': [
        (0x1018, 0x48000089, 0x3860ffff),
        (0x1548, 0x480007cd, None),           # bl STUB, filled in below
    ],
}

# ---- FirstRunInstaller: AESend retry stub --------------------------------
FRI_STUB = 0x10a0           # free after the Finder path is skipped
FRI_STUB_END = 0x13a4       # next routine
FRI_STUB_OLD = 0x7d8802a6   # first word there (mflr r12), checked
FRI_GLUE = 0x1ca0           # lwz r0,0(r12); stw r2,20(r1); mtctr; lwz r2,4(r12); bctr
FRI_AESEND = 0x1d14         # import glue stubs
FRI_GETSHLIB = 0x1d24
FRI_FINDSYM = 0x1d34


def _d(x):
    return x & 0xffff


def stub(at):
    """PowerPC code for: OSErr stub(AESend's 7 arguments)"""
    w, fix = [], {}

    def I(x):
        w.append(x & 0xffffffff)

    def here():
        return at + 4 * len(w)

    def stw(s, d, a): I(36 << 26 | s << 21 | a << 16 | _d(d))
    def lwz(t, d, a): I(32 << 26 | t << 21 | a << 16 | _d(d))
    def addi(t, a, v): I(14 << 26 | t << 21 | a << 16 | _d(v))
    def li(t, v): addi(t, 0, v)
    def lis(t, v): I(15 << 26 | t << 21 | _d(v))
    def ori(a, s, v): I(24 << 26 | s << 21 | a << 16 | (v & 0xffff))
    def mr(a, s): I(31 << 26 | s << 21 | a << 16 | s << 11 | 444 << 1)
    def cmpwi(a, v): I(11 << 26 | a << 16 | _d(v))
    def addic_(t, a, v): I(13 << 26 | t << 21 | a << 16 | _d(v))
    def bl(target): I(18 << 26 | ((target - here()) & 0x3fffffc) | 1)
    def b(label):
        fix[len(w)] = ('b', label); I(18 << 26)
    def beq(label):
        fix[len(w)] = ('beq', label); I(16 << 26 | 12 << 21 | 2 << 16)
    def bne(label):
        fix[len(w)] = ('bne', label); I(16 << 26 | 4 << 21 | 2 << 16)
    labels = {}
    def L(name):
        labels[name] = here()

    F = 0x200
    I(0x7c0802a6)                    # mflr r0
    stw(0, 8, 1)
    I(37 << 26 | 1 << 21 | 1 << 16 | _d(-F))   # stwu r1,-F(r1)
    stw(31, F - 4, 1); stw(30, F - 8, 1); stw(29, F - 12, 1)
    for k in range(7):               # AESend's arguments r3..r9
        stw(3 + k, 0x40 + 4 * k, 1)
    li(31, 0)                        # WaitNextEvent's tvector, once found
    li(30, 300)                      # tries
    L('loop')
    for k in range(7):
        lwz(3 + k, 0x40 + 4 * k, 1)
    bl(FRI_AESEND)
    lwz(2, 0x14, 1)
    mr(29, 3)
    cmpwi(3, -609); beq('retry')
    cmpwi(3, -600); bne('done')
    L('retry')
    addic_(30, 30, -1); beq('done')
    cmpwi(31, 0); bne('yield')
    # GetSharedLibrary("\pInterfaceLib", 'pwpc', kReferenceCFrag, &conn, &main, err)
    bl_strings = here()
    I(18 << 26 | 1)                  # bl over the strings: lr = &strings (fixed below)
    strings_at = here()
    s1 = b'\x0cInterfaceLib'
    s2 = b'\x0dWaitNextEvent'
    blob = s1 + s2
    blob += bytes(-len(blob) % 4)
    for k in range(0, len(blob), 4):
        I(struct.unpack('>I', blob[k:k + 4])[0])
    w[(bl_strings - at) // 4] = 18 << 26 | ((here() - bl_strings) & 0x3fffffc) | 1
    I(0x7d4802a6)                    # mflr r10 (= strings)
    stw(10, 0x3c, 1)
    mr(3, 10)
    lis(4, 0x7077); ori(4, 4, 0x7063)   # 'pwpc'
    li(5, 1)
    addi(6, 1, 0x60); addi(7, 1, 0x64); addi(8, 1, 0x90)   # err name: 0x90..0x18f
    bl(FRI_GETSHLIB)
    lwz(2, 0x14, 1)
    cmpwi(3, 0); bne('done')
    lwz(3, 0x60, 1)
    lwz(4, 0x3c, 1); addi(4, 4, len(s1))
    addi(5, 1, 0x68); addi(6, 1, 0x6c)
    bl(FRI_FINDSYM)
    lwz(2, 0x14, 1)
    cmpwi(3, 0); bne('done')
    lwz(31, 0x68, 1)
    L('yield')
    li(3, 0); addi(4, 1, 0x70); li(5, 1); li(6, 0)   # WaitNextEvent(0, &ev, 1, nil)
    mr(12, 31)
    bl(FRI_GLUE)
    lwz(2, 0x14, 1)
    b('loop')
    L('done')
    mr(3, 29)
    lwz(29, F - 12, 1); lwz(30, F - 8, 1); lwz(31, F - 4, 1)
    addi(1, 1, F)
    lwz(0, 8, 1)
    I(0x7c0803a6)                    # mtlr r0
    I(0x4e800020)                    # blr
    for i, (kind, label) in fix.items():
        rel = labels[label] - (at + 4 * i)
        if kind == 'b':
            w[i] |= rel & 0x3fffffc
        else:
            w[i] |= rel & 0xfffc
    return w


def codebase(b, m, name):
    member = [e for e in macfrag.cfrg_members(m['rsrc']) if e['name'] == name.encode()]
    if not member:
        raise SystemExit('no fragment ' + name)
    e = member[0]
    frag = m['data'][e['off']:e['off'] + (e['length'] or len(m['data']) - e['off'])]
    code = pefparse.PEF(frag).secs[0]
    if code['kind'] != 0 or code['packed'] != code['unpk']:
        raise SystemExit('unexpected code section in ' + name)
    return 128 + e['off'] + code['off']          # MacBinary header, member, section


def put(b, base, off, old, new, name):
    cur = struct.unpack('>I', b[base + off:base + off + 4])[0]
    if cur == new:
        print('%s code+%#x already patched' % (name, off))
        return
    if cur != old:
        raise SystemExit('%s code+%#x is %08x, expected %08x: different Office version?'
                         % (name, off, cur, old))
    b[base + off:base + off + 4] = struct.pack('>I', new)
    print('%s code+%#x %08x -> %08x' % (name, off, old, new))


def main():
    src, dst = sys.argv[1:3]
    b = bytearray(open(src, 'rb').read())
    m = macfrag.read_macbinary(bytes(b))
    for name, patches in PATCHES.items():
        base = codebase(b, m, name)
        if name == 'FirstRunInstaller':
            words = stub(FRI_STUB)
            assert FRI_STUB + 4 * len(words) <= FRI_STUB_END, 'stub too long'
            cur = struct.unpack('>I', b[base + FRI_STUB:base + FRI_STUB + 4])[0]
            if cur not in (FRI_STUB_OLD, words[0]):
                raise SystemExit('FirstRunInstaller code+%#x is %08x: different Office version?'
                                 % (FRI_STUB, cur))
            for k, x in enumerate(words):
                b[base + FRI_STUB + 4 * k:base + FRI_STUB + 4 * k + 4] = struct.pack('>I', x)
            print('FirstRunInstaller code+%#x: AESend retry stub, %d words' % (FRI_STUB, len(words)))
            patches = [(o, old, new if new is not None else
                        18 << 26 | ((FRI_STUB - o) & 0x3fffffc) | 1) for o, old, new in patches]
        for off, old, new in patches:
            put(b, base, off, old, new, name)
    open(dst, 'wb').write(b)


if __name__ == '__main__':
    main()
