#!/usr/bin/env python3
"""Copy folders/files between HFS volumes with hfsutils, keeping both forks
(via MacBinary), in two phases so only one volume is mounted at a time.

usage: hfscopy.py SRC_IMG SRC_PART DST_IMG DST_PART DST_FOLDER ITEM [ITEM...]
  ITEM is a Mac path on the source (':Internet:Netscape Navigator(tm) 3.01'),
  given in UTF-8; it is copied into DST_FOLDER (created if missing).
"""
import os, subprocess, sys, tempfile

def run(*a, ok=False):
    r = subprocess.run([x if isinstance(x, bytes) else x.encode() for x in a],
                       capture_output=True)
    if r.returncode and not ok:
        sys.exit(f'{a[0]} failed: {r.stderr.decode(errors="replace")}')
    return r.stdout

def mac(s):
    return s.encode('mac_roman')

def listdir(path):
    out = run('hls', '-1aF', path)
    for line in out.split(b'\n'):
        if line:
            yield line

src, spart, dst, dpart, dfolder = sys.argv[1:6]
items = [mac(i) for i in sys.argv[6:]]
tmp = tempfile.mkdtemp()
plan = []          # (kind, relative mac path, host file)
n = 0

# phase 1: source -> MacBinary files on the host
run('hmount', src, spart)
def walk(path, rel):
    global n
    for e in listdir(path):
        if e.endswith(b':'):
            name = e[:-1]
            plan.append(('d', rel + b':' + name, None))
            walk(path + b':' + name, rel + b':' + name)
        else:
            name = e.rstrip(b'*')
            if run('hls', '-d', path + b':' + name, ok=True) == b'':
                name = e
            f = os.path.join(tmp, f'{n}.bin'); n += 1
            run('hcopy', '-m', path + b':' + name, f)
            plan.append(('f', rel + b':' + name, f))
for it in items:
    name = it.rsplit(b':', 1)[-1]
    out = run('hls', '-1aFd', it).strip()
    if out.endswith(b':'):
        plan.append(('d', b':' + name, None))
        walk(it, b':' + name)
    else:
        f = os.path.join(tmp, f'{n}.bin'); n += 1
        run('hcopy', '-m', it, f)
        plan.append(('f', b':' + name, f))
run('humount')

# phase 2: MacBinary files -> destination
run('hmount', dst, dpart)
base = b':' + mac(dfolder)
run('hmkdir', base, ok=True)
for kind, rel, f in plan:
    if kind == 'd':
        run('hmkdir', base + rel, ok=True)
    else:
        run('hcopy', '-m', f, base + rel)
run('humount')
print(f'{sum(1 for p in plan if p[0] == "f")} files, '
      f'{sum(1 for p in plan if p[0] == "d")} folders copied')
