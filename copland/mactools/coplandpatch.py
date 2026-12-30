#!/usr/bin/env python3
"""Apply all Copland D11E4 system-library patches to a disk image, in order.

usage: coplandpatch.py IMG [--start 720]            show each library's state
       coplandpatch.py IMG [--start 720] --apply    patch what is still original

Each library is recognized by the SHA-1 of its data fork:
  original  -> extracted (hcopy -m), patched with its script, the result
               checked against the known patched hash, written back, read
               back and compared;
  patched   -> left alone (so running it again is safe);
  anything else -> reported, nothing is written for it (a different Copland
               build, or a file changed some other way).
After each write: hfsdates.py IMG START 1996-10-10 and catfix.py --fix, as
every hfsutils write to a Copland disk needs.

Back up the image first.  Do not run it on a disk a QEMU is using.
The hashes are of Apple's D11E4 files and of this repository's results;
they identify files, they contain none of their code.
"""
import hashlib, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hfsdiff, macfrag

LIB = 'Mac OS Folder:System Libraries:'

# (what, [library paths], patch command builder, [(from hash, to hash) per file])
# Steps on one file run in list order (CodeFragmentServer: two stages).
STEPS = [
    ('kernel pool 2 MB (more than ~85 MB RAM)',
     ['MemAllocatorGlobals', 'MemAllocators'],
     lambda i, o: [['patch_kpool.py', i[0], i[1], '2048', os.path.dirname(o[0])]],
     [('2f07ab5ed4e677f58406ba7afb491815b241e0d8', 'd107f147f5816886ddab4b8d4abf5ad7b4d97e0a'),
      ('153379cc1920c28684b05b612e592aad9ba70c07', '697736de9212794fb3c4c75a491d796c63661845')]),
    ('Mixed Mode passes the TVector in r12',
     ['68kEnvironment:MixedMode'],
     lambda i, o: [['patch_mixedmode.py', i[0], o[0]]],
     [('5e0f610b70e7bdeb66a050466ce37338adeecd41', '9dce008e3dc076b2c807ad19d273d7a2fef4f80c')]),
    ('Apple Events: launch parameters without data',
     ['AppleEventsBundle:AppleEvents'],
     lambda i, o: [['patch_appleevents.py', i[0], o[0]]],
     [('20f1adb0881843644da063c6c35e4a961010c912', '70f1c017ac42a348a790121a84662cfeac5c6ea5')]),
    ('AESend with a nil reply',
     ['AppleEventsBundle:AppleEventsLib'],
     lambda i, o: [['patch_aesend.py', i[0], o[0]]],
     [('600c6f4b690c85c46e4f4a1bbd8e25962481a592', '1307fed25ae69d4c686ea3966e7f114925f5fcc6')]),
    ('LaunchApplication returns a running application',
     ['Processes'],
     lambda i, o: [['patch_processes.py', i[0], o[0]]],
     [('fdafa6ed18abd0a2fa210ca5fbe1b681def59c33', 'c594b9325498b4320653b6d13cf32aac7d65471d')]),
    ('_OSDispatch selector 0x55',
     ['68kEnvironment:TrapTable'],
     lambda i, o: [['patch_osdispatch.py', i[0], o[0]]],
     [('9a2670958a8ba0600f59e6c168383576a4f5bd6c', '6429d778f68f5ff404c60f4139118870dd15262c')]),
    ('GetNewMBar leaves ResError = noErr',
     ['MenusBundle'],
     lambda i, o: [['patch_getnewmbar.py', i[0], o[0]]],
     [('b2491b44594fe749fa6b131fb7231f3b1664a363', '7bf128665436f9b42927cd05e9f989e871dabe1b')]),
    ('CFM: application subfolder (appSubdirID)',
     ['CodeFragmentServer'],
     lambda i, o: [['patch_cfmsubdir.py', i[0], o[0]]],
     [('753c6a2e438eee25d32f980ac177f89e3ad25c7b', '3cf140a2729f6a391adb79f99f4cbdc13b77b7b1')]),
    ('CFM: subfolder also for libraries loaded by name',
     ['CodeFragmentServer'],
     lambda i, o: [['patch_cfmprocdepth.py', i[0], o[0]]],
     [('3cf140a2729f6a391adb79f99f4cbdc13b77b7b1', '531a2660a70761ea95ea8b3589c557e64f87b18d')]),
    ('an application can be opened again after it quit',
     ['Resources'],
     lambda i, o: [['patch_appresfork.py', i[0], o[0]]],
     [('95e8731e2a052cd5c5c65851b1365f981aa024c0', '9c5e400ff5934a02979ffaed33f2dd08800269e5')]),
]


def sha(b):
    return hashlib.sha1(b).hexdigest()


def volname(img, start):
    with open(img, 'rb') as f:
        f.seek(start * 512 + 1024 + 0x24)
        n = f.read(28)
    return n[1:1 + n[0]].decode('mac_roman')


class Disk:
    def __init__(self, img, start):
        self.img, self.start = img, start
        self.vol = volname(img, start)
        self.env = dict(os.environ, HOME=tempfile.mkdtemp(prefix='hfshome'))  # private hfsutils state

    def data_hash(self, path):
        f = hfsdiff.HFS(self.img, self.start).forks(path)
        return sha(f[0]) if f else None

    def hfs(self, *args):
        r = subprocess.run(list(args), env=self.env, capture_output=True)
        if r.returncode:
            raise SystemExit('%s failed: %s' % (args[0], r.stderr.decode('mac_roman').strip()))
        return r.stdout

    def mac(self, path):
        return (self.vol + ':' + path).encode('mac_roman')

    def get(self, path, dst):
        self.hfs('hmount', self.img)
        try:
            self.hfs('hcopy', '-m', self.mac(path), dst)
        finally:
            self.hfs('humount')

    def put(self, src, path):
        self.hfs('hmount', self.img)
        try:
            self.hfs('hdel', self.mac(path))
            self.hfs('hcopy', '-m', src, self.mac(path))
        finally:
            self.hfs('humount')
        for cmd in (['hfsdates.py', self.img, str(self.start), '1996-10-10'],
                    ['catfix.py', self.img, str(self.start), '--fix']):
            subprocess.run([sys.executable, os.path.join(HERE, cmd[0])] + cmd[1:],
                           check=True, capture_output=True)


def main():
    a = sys.argv[1:]
    if not a or a[0].startswith('-'):
        sys.exit(__doc__)
    img, start, apply = a[0], 720, '--apply' in a
    if '--start' in a:
        start = int(a[a.index('--start') + 1])
    disk = Disk(img, start)
    print('%s, volume "%s"%s' % (img, disk.vol, '' if apply else '  (state only; --apply to patch)'))
    work = tempfile.mkdtemp(prefix='coplandpatch')
    problems = 0
    state = {}          # path -> data hash, as it is (or would be, without --apply)
    for what, files, cmds, hashes in STEPS:
        paths = [LIB + f for f in files]
        for p in paths:
            if p not in state:
                state[p] = disk.data_hash(p)
        now = [state[p] for p in paths]
        if all(n == h[1] for n, h in zip(now, hashes)):
            print('  done     ', what)
            continue
        later = [h2 for _, fs, _, hs in STEPS for f, (h1, h2) in zip(fs, hs)]
        if not all(n == h[0] for n, h in zip(now, hashes)):
            # a later stage of the same file counts as done
            if all(n in later for n in now):
                print('  done     ', what, '(later stage present)')
                continue
            print('  UNKNOWN  ', what, '-', ', '.join(f for f, n, h in zip(files, now, hashes)
                                                   if n not in (h[0], h[1])), '(not touched)')
            problems += 1
            continue
        if not apply:
            print('  to do    ', what)
            for p, (h0, h1) in zip(paths, hashes):
                state[p] = h1
            continue
        ins = [os.path.join(work, f.replace(':', '_') + '.bin') for f in files]
        outs = [os.path.join(work, 'out', f.replace(':', '_') + '.bin') for f in files]
        os.makedirs(os.path.join(work, 'out'), exist_ok=True)
        for p, i in zip(paths, ins):
            disk.get(p, i)
        for c in cmds(ins, outs):
            subprocess.run([sys.executable, os.path.join(HERE, c[0])] + c[1:], check=True,
                           capture_output=True)
        for f, o, (h0, h1) in zip(files, outs, hashes):
            got = sha(macfrag.read_macbinary(open(o, 'rb').read())['data'])
            if got != h1:
                raise SystemExit('%s: patched result %s is not the expected %s; nothing written'
                                 % (f, got, h1))
        for p, o, (h0, h1) in zip(paths, outs, hashes):
            disk.put(o, p)
            if disk.data_hash(p) != h1:
                raise SystemExit('%s: read back differs after writing' % p)
            state[p] = h1
        print('  patched  ', what)
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(1 if problems else 0)


if __name__ == '__main__':
    main()
