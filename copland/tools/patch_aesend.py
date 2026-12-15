#!/usr/bin/env python3
"""Let Copland D11E4's AESend work with a nil reply.

Classic code may call AESend(&event, nil, kAENoReply, ...) (the ClarisWorks
5 VISE installer does, to quit the running applications).  Copland's
compatibility AESend (AppleEventsLib, CAESend at code+0x430) then skips, at
code+0x67c, both the reply and the sender's own address:

  code+0x67c  lwz r12,0x9c(r1)       reply
              cmplwi r12,0
  code+0x684  beq 0x7d4              nil: skip
  code+0x688  GetCurrentProcess(&psn at 0x5c(r1))
  code+0x6dc  AECreateDesc('psn ', &psn, 8, &from at 0x64(r1))
  ...         (send-to-self mode 3: the reply event)
  code+0x7d4  mode 2 (event queue of another process):
              AESendEventQueueReply(&event, &from, sendMode, priority)
  code+0x8d8  mode != 1: AEDisposeDesc(&from)

so the uninitialized 'from' descriptor is sent and disposed: the
AppleEventsPreemptive 'from' attribute read through garbage and the system
stopped in the low-level debugger (DSI, DAR 'aevt',
AEDataModel AEGetSubDescBasicType).

The patch sends a nil reply to new code that builds the 'from' descriptor
(as code+0x688..0x6f0 does, errors ignored, a null descriptor first) and
then goes on at 0x7d4, so only the reply is left out.

usage: patch_aesend.py APPLEEVENTSLIB.bin OUT.bin
  APPLEEVENTSLIB.bin: MacBinary of Mac OS Folder:System Libraries:
  AppleEventsBundle:AppleEventsLib (hcopy -m).
"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag, pefedit

SITE, OLD = 0x684, 0x41820150          # beq 0x7d4
GLUE_GET_CURRENT_PROCESS = 0x7314      # Processes:GetCurrentProcess
GLUE_AE_CREATE_DESC = 0x7254           # AppleEvents:AECreateDesc
CONTINUE = 0x7d4


def D(op, rt, ra, imm):
    return op << 26 | rt << 21 | ra << 16 | (imm & 0xffff)


def asm(base):
    code = []
    def bl(target):
        code.append(0x48000001 | ((target - (base + 4 * len(code))) & 0x3fffffc))
    code += [
        D(14, 0, 0, 0),                # li r0,0
        D(36, 0, 1, 0x64),             # stw r0,0x64(r1)   from = null desc
        D(36, 0, 1, 0x68),             # stw r0,0x68(r1)
        D(14, 3, 1, 0x5c),             # addi r3,r1,0x5c   &psn
    ]
    bl(GLUE_GET_CURRENT_PROCESS)
    code += [
        D(32, 2, 1, 0x14),             # lwz r2,0x14(r1)
        D(15, 3, 0, 0x7073),           # lis r3,'ps'
        D(24, 3, 3, 0x6e20),           # ori r3,r3,'n '
        D(14, 4, 1, 0x5c),             # addi r4,r1,0x5c
        D(14, 5, 0, 8),                # li r5,8
        D(14, 6, 1, 0x64),             # addi r6,r1,0x64
    ]
    bl(GLUE_AE_CREATE_DESC)
    code.append(D(32, 2, 1, 0x14))     # lwz r2,0x14(r1)
    code.append(0x48000000 | ((CONTINUE - (base + 4 * len(code))) & 0x3fffffc))   # b 0x7d4
    return code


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
        sys.exit('AppleEventsLib: %#x is %08x, not %08x (already patched?)' % (SITE, w, OLD))
    text += bytes((-len(text)) % 16)
    base = len(text)
    words = asm(base)
    text += b''.join(struct.pack('>I', x) for x in words)
    disp = base - SITE
    assert 0 < disp < 0x8000
    struct.pack_into('>I', text, SITE, 16 << 26 | 12 << 21 | 2 << 16 | disp)   # beq base
    c.set_data_section(0, bytes(text))
    data = c.build()
    h = bytearray(mb[:128])
    struct.pack_into('>I', h, 83, len(data))
    struct.pack_into('>H', h, 124, macfrag.crc16(bytes(h[:124])))
    pad = lambda x: x + bytes((-len(x)) % 128)
    open(dst, 'wb').write(bytes(h) + pad(data) + pad(m['rsrc']))
    print('AppleEventsLib: nil-reply hook at code+%#x, %d words' % (base, len(words)))


if __name__ == '__main__':
    main()
