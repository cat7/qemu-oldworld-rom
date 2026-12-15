#!/usr/bin/env python3
"""Let Copland D11E4's Apple Event Manager accept launch parameters that
carry a high-level event without data.

A launcher may pass LaunchApplication an AppParameters record whose event
has a class (message) and ID (where) but messageLength 0.  Mac OS 8's
Process Manager turns that into a parameterless Apple event; Microsoft's
OLE library does this to start OLE servers ('DDE '/'EMBD').  Copland's
coercion from typeAppParameters to typeAppleEvent (AppleEvents code+0x4d4)
hands the empty data to AEConvertAEDFToDesc, which fails (-1700);
AppEnvFrag then sends an uninitialized event and the new process stops in
the low-level debugger (Excel 98's "Configuring Office Components").

The patch sends such records to the code that already builds the 'oapp'
event for a nil record, with the record's class and ID.  The new code goes
in this function's traceback table (debugger information only):

  code+0x5dc  b 0x618 -> b 0x6cc
  code+0x6cc  lwz r4,0x80(r1)      data size
              cmplwi r4,0x20       header (0x18) + at least 8 bytes of data?
              bge 0x618            yes: convert the data as before
              lwz r9,0x44(r1)      AppParameters
              addi r5,r1,0x48      target: this process (made above)
              li r6,-1             kAutoGenerateReturnID
              lwz r8,0x8c(r1)      result
              lwz r3,2(r9)         class = theMsgEvent.message
              lwz r4,0xa(r9)       ID = theMsgEvent.where
              b 0x5b8              li r7,0; AECreateAppleEvent; ...

usage: patch_appleevents.py APPLEEVENTS.bin OUT.bin
  APPLEEVENTS.bin: MacBinary of Mac OS Folder:System Libraries:
  AppleEventsBundle:AppleEvents (hcopy -m).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag
from patch_office98 import codebase, put

PATCHES = [
    (0x5dc, 0x4800003c, 0x480000f0),
    (0x6cc, 0x00000000, 0x80810080),
    (0x6d0, 0x00002041, 0x28040020),
    (0x6d4, 0x80010001, 0x4080ff44),
    (0x6d8, 0x000001f0, 0x81210044),
    (0x6dc, 0x001d4145, 0x38a10048),
    (0x6e0, 0x436f6572, 0x38c0ffff),
    (0x6e4, 0x63654170, 0x8101008c),
    (0x6e8, 0x70506172, 0x80690002),
    (0x6ec, 0x616d7354, 0x8089000a),
    (0x6f0, 0x6f417070, 0x4bfffec8),
]


def main():
    src, dst = sys.argv[1:3]
    b = bytearray(open(src, 'rb').read())
    m = macfrag.read_macbinary(bytes(b))
    base = codebase(b, m, 'AppleEvents')
    for off, old, new in PATCHES:
        put(b, base, off, old, new, 'AppleEvents')
    open(dst, 'wb').write(b)


if __name__ == '__main__':
    main()
