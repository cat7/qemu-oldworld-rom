#!/usr/bin/env python3
"""Make Copland D11E4's LaunchApplication return an application that is
already running, as the Mac OS Process Manager does, instead of starting a
second copy of it.

Copland hands every launch to its process server, which starts a new
process even when the application file is already open.  Two copies of one
application then share its preferences and resource files, and the second
one dies (launching SimpleText twice floods SysError 15; Excel 98 starts
itself again through OLE's OleWinExec while "Configuring Office
Components" and floods SysError -2526).

The patch appends a routine to the Processes library's code section and
branches LaunchApplication's first instruction to it.  When the launch has
launchContinue set and launchAppSpec names the file of a running process
(same vRefNum, parID and name), it stores that process's serial number in
launchProcessSN and returns noErr.  Otherwise it goes on with Copland's own
code.  It does not bring the process to the front or send it the launch
parameters' Apple event.

usage: patch_processes.py PROCESSES.bin OUT.bin
  PROCESSES.bin: MacBinary of Mac OS Folder:System Libraries:Processes
  (hcopy -m).
"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag, pefedit

LAUNCH = 0x84c            # LaunchApplication (exported)
GETNEXT = 0xce4           # GetNextProcess
GETINFO = 0xdf0           # GetProcessInformation
OLD_FIRST = 0x7c0802a6    # mflr r0 at LaunchApplication


def D(op, rt, ra, imm):
    return op << 26 | rt << 21 | ra << 16 | (imm & 0xffff)


def asm(base):
    """Return the new routine's words; base = its code-section offset."""
    code, labels, fix = [], {}, []

    def pc():
        return base + 4 * len(code)

    def emit(w):
        code.append(w)

    def br(kind, lab):            # kind: 'b', 'bl', 'beq', 'bne', 'bdnz'
        fix.append((len(code), kind, lab))
        code.append(0)

    def label(n):
        labels[n] = pc()

    lwz = lambda rt, d, ra: emit(D(32, rt, ra, d))
    stw = lambda rs, d, ra: emit(D(36, rs, ra, d))
    lhz = lambda rt, d, ra: emit(D(40, rt, ra, d))
    lbz = lambda rt, d, ra: emit(D(34, rt, ra, d))
    addi = lambda rt, ra, i: emit(D(14, rt, ra, i))
    li = lambda rt, i: addi(rt, 0, i)
    cmpwi = lambda ra, i: emit(D(11, 0, ra, i))
    cmpw = lambda ra, rb: emit(31 << 26 | ra << 16 | rb << 11)
    mr = lambda ra, rs: emit(31 << 26 | rs << 21 | ra << 16 | rs << 11 | 444 << 1)
    andi_ = lambda ra, rs, i: emit(D(28, rs, ra, i))

    F = 0x100                      # frame size
    PSN, INFO, SPEC = 0x40, 0x48, 0x88
    emit(0x7c0802a6)               # mflr r0
    stw(0, 8, 1)
    emit(D(37, 1, 1, -F))          # stwu r1,-F(r1)
    stw(31, F - 4, 1)
    stw(30, F - 8, 1)
    mr(31, 3)                      # r31 = LaunchParamBlockRec *
    lhz(3, 0xe, 31)                # launchControlFlags
    andi_(3, 3, 0x4000)            # launchContinue?
    br('beq', 'orig')
    lwz(30, 0x10, 31)              # launchAppSpec
    cmpwi(30, 0)
    br('beq', 'orig')
    li(0, 0)
    stw(0, PSN, 1)                 # kNoProcess
    stw(0, PSN + 4, 1)
    label('next')
    addi(3, 1, PSN)
    br('bl', GETNEXT)
    cmpwi(3, 0)
    br('bne', 'orig')              # procNotFound: not running
    li(0, 0x3c)
    stw(0, INFO, 1)                # processInfoLength
    li(0, 0)
    stw(0, INFO + 4, 1)            # processName = nil
    addi(0, 1, SPEC)
    stw(0, INFO + 0x38, 1)         # processAppSpec
    addi(3, 1, PSN)
    addi(4, 1, INFO)
    br('bl', GETINFO)
    cmpwi(3, 0)
    br('bne', 'next')
    lhz(3, 0, 30)                  # vRefNum
    lhz(4, SPEC, 1)
    cmpw(3, 4)
    br('bne', 'next')
    lhz(3, 2, 30)                  # parID, high half
    lhz(4, SPEC + 2, 1)
    cmpw(3, 4)
    br('bne', 'next')
    lhz(3, 4, 30)                  # parID, low half
    lhz(4, SPEC + 4, 1)
    cmpw(3, 4)
    br('bne', 'next')
    lbz(5, 6, 30)                  # name length
    addi(5, 5, 1)
    emit(0x7ca903a6)               # mtctr r5
    addi(6, 30, 6)
    addi(7, 1, SPEC + 6)
    label('cmp')
    lbz(3, 0, 6)
    lbz(4, 0, 7)
    cmpw(3, 4)
    br('bne', 'next')
    addi(6, 6, 1)
    addi(7, 7, 1)
    br('bdnz', 'cmp')
    lwz(3, PSN, 1)                 # found: launchProcessSN = its PSN
    stw(3, 0x14, 31)
    lwz(3, PSN + 4, 1)
    stw(3, 0x18, 31)
    li(3, 0)                       # noErr
    lwz(31, F - 4, 1)
    lwz(30, F - 8, 1)
    addi(1, 1, F)
    lwz(0, 8, 1)
    emit(0x7c0803a6)               # mtlr r0
    emit(0x4e800020)               # blr
    label('orig')                  # not running: Copland's own launch
    mr(3, 31)
    lwz(31, F - 4, 1)
    lwz(30, F - 8, 1)
    addi(1, 1, F)
    lwz(0, 8, 1)
    emit(0x7c0803a6)               # mtlr r0 (unchanged lr)
    emit(OLD_FIRST)                # mflr r0, the instruction replaced
    br('b', LAUNCH + 4)

    for i, kind, lab in fix:
        t = labels[lab] if isinstance(lab, str) else lab
        d = t - (base + 4 * i)
        if kind in ('b', 'bl'):
            assert -0x2000000 <= d < 0x2000000
            code[i] = 0x48000000 | (d & 0x3fffffc) | (kind == 'bl')
        else:
            assert -0x8000 <= d < 0x8000
            bo = {'beq': 0x41820000, 'bne': 0x40820000, 'bdnz': 0x42000000}[kind]
            code[i] = bo | (d & 0xfffc)
    return code


def main():
    src, dst = sys.argv[1:3]
    mb = open(src, 'rb').read()
    m = macfrag.read_macbinary(mb)
    c = pefedit.Container(m['data'])
    s = c.secs[0]
    assert s['kind'] == 0 and s['unpk'] == s['total'] == len(s['raw'])
    text = bytearray(s['raw'])
    first, = struct.unpack('>I', text[LAUNCH:LAUNCH + 4])
    if first != OLD_FIRST:
        sys.exit('Processes: LaunchApplication starts with %08x, not %08x '
                 '(already patched?)' % (first, OLD_FIRST))
    text += bytes((-len(text)) % 16)
    base = len(text)
    words = asm(base)
    text += b''.join(struct.pack('>I', w) for w in words)
    struct.pack_into('>I', text, LAUNCH, 0x48000000 | ((base - LAUNCH) & 0x3fffffc))
    c.set_data_section(0, bytes(text))
    data = c.build()
    h = bytearray(mb[:128])          # keep the original header (flags, dates)
    struct.pack_into('>I', h, 83, len(data))
    struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    open(dst, 'wb').write(bytes(h) + pad(data) + pad(m['rsrc']))
    print('Processes: LaunchApplication -> code+%#x, %d words added' % (base, len(words)))


if __name__ == '__main__':
    main()
