#!/usr/bin/env python3
"""Copy host files (with resource fork and Finder info) into a folder of an
HFS volume, via MacBinary II (mkhfs.py's packer).

usage: hput.py IMAGE PARTITION MAC_FOLDER FILE [FILE...]
  MAC_FOLDER: e.g. ':System Folder' (':' for the root). A host folder is
  copied with everything in it.
"""
import os, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, 'mkhfs.py')).read().rsplit('\nmain()', 1)[0]
ns = {'__name__': 'mkhfs'}
exec(compile(src, 'mkhfs.py', 'exec'), ns)
macbinary, macname = ns['macbinary'], ns['macname']


def run(*a):
    subprocess.run(a, check=True, stdout=subprocess.DEVNULL)


image, part, folder = sys.argv[1:4]
dest = folder.encode('mac_roman').rstrip(b':') or b''
tmp = tempfile.mkdtemp()
n = 0


def put(path, hdir):
    global n
    name = macname(os.path.basename(path.rstrip('/')))
    if os.path.isdir(path):
        run(b'hmkdir', hdir + b':' + name)
        for fn in sorted(os.listdir(path)):
            if fn != '.DS_Store':
                put(os.path.join(path, fn), hdir + b':' + name)
        return
    mb = os.path.join(tmp, 'f.bin')
    with open(mb, 'wb') as o:
        o.write(macbinary(path, name))
    run(b'hcopy', b'-m', mb.encode(), hdir + b':' + name)
    n += 1


run('hmount', image, part)
try:
    for p in sys.argv[4:]:
        put(p, dest)
finally:
    subprocess.run(['humount'])
print(f'{n} files copied')
