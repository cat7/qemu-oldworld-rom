#!/usr/bin/env python3
"""Let the CPU sleep in Copland D11E4's idle task.

KernelCore's IdleTask counts upwards in an endless loop, so an idle guest
keeps one host CPU at 100 %.  The patch replaces the loop with the 604e's own
power-saving mode: set MSR[POW], sync, mtmsr, isync, repeat.  QEMU halts the
vCPU until the next interrupt.  The counter is not updated any more.

usage: patch_kernelidle.py KERNELCORE.bin OUT.bin
  KERNELCORE.bin: MacBinary of Mac OS Folder:System Libraries:KernelCore
  (hcopy -m).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macfrag

OLD = bytes.fromhex('906100188062fb348083000038840001908300004bfffff04e800020')
NEW = bytes.fromhex('3c6000047c8000a67c841b787c0004ac7c8001244c00012c4bfffff0')


def main():
    src, dst = sys.argv[1:3]
    mb = open(src, 'rb').read()
    data = macfrag.read_macbinary(mb)['data']
    assert mb[128:128 + len(data)] == data and len(OLD) == len(NEW)
    if data.count(OLD) != 1:
        sys.exit('KernelCore: code not found once (already patched, or another build?)')
    at = data.index(OLD)
    # same length, so the MacBinary header stays valid
    open(dst, 'wb').write(mb[:128 + at] + NEW + mb[128 + at + len(OLD):])
    print('KernelCore: patched at file offset %#x' % at)


if __name__ == '__main__':
    main()
