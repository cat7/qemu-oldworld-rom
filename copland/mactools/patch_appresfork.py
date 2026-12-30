#!/usr/bin/env python3
"""Open an application's own resource fork shared in Copland D11E4.

OpenApplicationResourceFork in the Resources library asks for exclusive
access (0x65) when the application lacks the multi-launch flag, and that
access is not given back when the application quits.  The second launch of
SimpleText then cannot open its file and dies in _LoadSeg.  The patch always
asks for shared access (0x64).

usage: patch_appresfork.py RESOURCES.bin OUT.bin
  RESOURCES.bin: MacBinary of Mac OS Folder:System Libraries:Resources
  (hcopy -m).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag

OLD = bytes.fromhex('54a503df4182001038c0006490c100d0')
NEW = bytes.fromhex('54a503df6000000038c0006490c100d0')


def main():
    src, dst = sys.argv[1:3]
    mb = open(src, 'rb').read()
    data = macfrag.read_macbinary(mb)['data']
    assert mb[128:128 + len(data)] == data and len(OLD) == len(NEW)
    if data.count(OLD) != 1:
        sys.exit('Resources: code not found once (already patched, or another build?)')
    at = data.index(OLD)
    # same length, so the MacBinary header stays valid
    open(dst, 'wb').write(mb[:128 + at] + NEW + mb[128 + at + len(OLD):])
    print('Resources: patched at file offset %#x' % at)


if __name__ == '__main__':
    main()
