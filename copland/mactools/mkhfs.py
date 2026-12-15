#!/usr/bin/env python3
"""Pack host folders (with resource forks and Finder info) into a fresh HFS
image using hfsutils, via MacBinary II.

usage: mkhfs.py IMAGE SIZE_MB VOLNAME SRC_DIR [SRC_DIR...]
       mkhfs.py IMAGE 0 PARTITION SRC_DIR...   (add to an existing volume)
Each SRC_DIR becomes a top-level folder of the volume.
"""
import ctypes, os, subprocess, sys, tempfile, unicodedata

libc = ctypes.CDLL(None, use_errno=True)
libc.getxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                          ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
libc.getxattr.restype = ctypes.c_ssize_t


def xattr(path, name):
    p, n = os.fsencode(path), name.encode()
    size = libc.getxattr(p, n, None, 0, 0, 0)
    if size < 0:
        return b''
    buf = ctypes.create_string_buffer(size)
    size = libc.getxattr(p, n, buf, size, 0, 0)
    return buf.raw[:size] if size > 0 else b''


def macname(host):
    s = unicodedata.normalize('NFC', host).replace(':', '/')
    return s.encode('mac_roman', 'replace')[:31]


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xffff
    return crc


def pad(b):
    return b + b'\0' * (-len(b) % 128)


def macbinary(path, name):
    data = open(path, 'rb').read()
    rsrc = xattr(path, 'com.apple.ResourceFork')
    fi = xattr(path, 'com.apple.FinderInfo').ljust(32, b'\0')
    h = bytearray(128)
    h[1] = len(name)
    h[2:2 + len(name)] = name
    h[65:73] = fi[0:8]                 # type, creator
    h[73] = fi[8] & ~0x01              # flags hi, clear "inited"
    h[75:81] = fi[10:16]               # location, folder
    h[83:87] = len(data).to_bytes(4, 'big')
    h[87:91] = len(rsrc).to_bytes(4, 'big')
    st = os.stat(path)
    # the Installer matches source files by creation date as well as name
    ct = int(st.st_birthtime) + 2082844800
    mt = int(st.st_mtime) + 2082844800
    h[91:95] = (ct & 0xffffffff).to_bytes(4, 'big')
    h[95:99] = (mt & 0xffffffff).to_bytes(4, 'big')
    h[101] = fi[9]                     # flags lo
    h[122] = h[123] = 129
    h[124:126] = crc16(bytes(h[:124])).to_bytes(2, 'big')
    return bytes(h) + pad(data) + pad(rsrc)


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def main():
    image, size_mb, vol = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    if size_mb:
        with open(image, 'wb') as f:
            f.truncate(size_mb * 1024 * 1024)
        run('hformat', '-l', vol, image)
        run('hmount', image)
    else:
        # existing partitioned image: VOLNAME is the partition number
        run('hmount', image, vol)
    tmp = tempfile.mkdtemp()
    n = 0
    try:
        for src in sys.argv[4:]:
            src = os.path.abspath(src)
            base = os.path.dirname(src)
            for root, dirs, files in os.walk(src):
                dirs.sort()
                rel = os.path.relpath(root, base).split(os.sep)
                hdir = b':' + b':'.join(macname(c) for c in rel)
                run(b'hmkdir', hdir)
                for fn in sorted(files):
                    if fn == '.DS_Store':
                        continue
                    name = macname(fn)
                    mb = os.path.join(tmp, 'f.bin')
                    with open(mb, 'wb') as o:
                        o.write(macbinary(os.path.join(root, fn), name))
                    run(b'hcopy', b'-m', mb.encode(), hdir + b':' + name)
                    n += 1
    finally:
        subprocess.run(['humount'])
    print(f'{n} files packed into {image}')


main()
