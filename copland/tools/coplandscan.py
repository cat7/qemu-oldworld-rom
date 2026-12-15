#!/usr/bin/env python3
"""Predict what an application needs from Copland D11E4 before running it.

  coplandscan.py index SYSLIBDIR [SYSLIBDIR ...]
      Index the exports of Copland's libraries (MacBinary files, e.g.
      install-test/suite/office/sys/all) into scan/copland-index.json, and
      mark exports whose code is a "not implemented" stub.

  coplandscan.py scan APP.bin|DIR [--libs DIR ...] [--all]
      For each code fragment of each application/library: every import is
      OK, STUB (Copland prints "... is not implemented, yet"), MISSING (no
      library exports it) or WEAK-MISSING (weak import: the fragment loads,
      the call is nil).  --libs: folders of other libraries the app can
      load (its own folder, Extensions, ...).  --all: list OK imports too.

Index both the System Libraries files and the bundle folders (RuntimeBundle
holds InterfaceLib and PrivateInterfaceLib, HIPanelsBundle, Windows, Controls
...).  InterfaceLib's exports are glue to the implementing libraries, so a
symbol counts as STUB when its implementation in any library is a stub.
"""
import glob, io, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pefx import PEF, macbinary, cfrg_entries

INDEX = '/Volumes/Macdata/qemu/copland/install-test/suite/scan/copland-index.json'
STUB_RE = re.compile(r'not (yet )?imple|unimplemented|NYI', re.I)


def fragments(path):
    """(fragment name, PEF) for every code fragment in a MacBinary file."""
    try:
        t, c, d, r = macbinary(open(path, 'rb').read())
    except Exception:
        return
    ents = cfrg_entries(r) if r else []
    if not ents and d[:4] == b'Joy!':
        ents = [(os.path.basename(path)[:-4], 0, 0, 0)]
    for n, o, l, u in ents:
        try:
            yield n, PEF(d[o:o + (l or len(d) - o)])
        except Exception:
            pass


def stub_exports(f):
    """Exported routines whose first block references a 'not implemented' string."""
    out = io.StringIO()
    try:
        f.dis(out=out)
    except Exception:
        return set()
    lines = out.getvalue().splitlines()
    at = {}
    for i, l in enumerate(lines):
        m = re.match(r'\s+([0-9a-f]{6}): ', l)
        if m:
            at[int(m.group(1), 16)] = i
    stubs = set()
    for e in f.exps:
        if e['sec'] != 1:
            continue
        try:
            entry = f.word(1, e['val'])
        except Exception:
            continue
        i = at.get(entry)
        if i is None:
            continue
        for l in lines[i:i + 40]:
            if STUB_RE.search(l.split(';', 1)[1] if ';' in l else ''):
                stubs.add(e['name'])
                break
            if re.search(r'\s(blr|bctr)\s*$', l):
                break
    return stubs


def cmd_index(dirs):
    idx = {}
    for d in dirs:
        for p in sorted(glob.glob(os.path.join(d, '*.bin'))):
            for n, f in fragments(p):
                idx[n] = dict(file=os.path.basename(p),
                              exports=sorted({e['name'] for e in f.exps}),
                              stubs=sorted(stub_exports(f)))
    os.makedirs(os.path.dirname(INDEX), exist_ok=True)
    json.dump(idx, open(INDEX, 'w'), indent=0)
    ns = sum(len(v['stubs']) for v in idx.values())
    print('%d fragments, %d exports, %d stubs -> %s' % (
        len(idx), sum(len(v['exports']) for v in idx.values()), ns, INDEX))


def cmd_scan(paths, libdirs, show_all):
    idx = json.load(open(INDEX))
    extra = {}
    for d in libdirs:
        for p in glob.glob(os.path.join(d, '*.bin')):
            for n, f in fragments(p):
                extra[n] = dict(file=os.path.basename(p),
                                exports=[e['name'] for e in f.exps], stubs=[])
    libs = dict(idx)
    libs.update(extra)
    union = {}
    for n, v in idx.items():
        for s in v['exports']:
            union.setdefault(s, n)
    stubs = {s for v in idx.values() for s in v['stubs']}
    files = []
    for p in paths:
        files += sorted(glob.glob(os.path.join(p, '*.bin'))) if os.path.isdir(p) else [p]
    total = {}
    for p in files:
        for n, f in fragments(p):
            print('== %s : %s' % (os.path.basename(p), n))
            seen = set()
            for lib in f.libs:
                ln = lib['name']
                weaklib = bool(lib['opts'] & 0x40)
                if ln not in libs and ln not in seen:
                    print('  LIBRARY-MISSING %s%s' % (ln, ' (weak)' if weaklib else ''))
                    total['LIBRARY-MISSING'] = total.get('LIBRARY-MISSING', 0) + 1
                seen.add(ln)
            for i in f.imps:
                ln, sym = i['lib'], i['name']
                weak = bool(i['flags'] & 8)
                if ln == 'InterfaceLib' and ln not in libs:
                    where = union.get(sym)
                elif ln in libs:
                    where = ln if sym in libs[ln]['exports'] else None
                else:
                    continue
                if where is None:
                    st = 'WEAK-MISSING' if weak else 'MISSING'
                elif sym in stubs and ln in idx:
                    st = 'STUB'
                else:
                    st = 'OK'
                total[st] = total.get(st, 0) + 1
                if st != 'OK' or show_all:
                    print('  %-12s %s:%s%s' % (st, ln, sym,
                                              ''))
    print('summary:', ', '.join('%s %d' % kv for kv in sorted(total.items())))


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == 'index':
        cmd_index(a[1:])
    elif a[0] == 'scan':
        libdirs, paths, show_all = [], [], False
        it = iter(a[1:])
        for x in it:
            if x == '--libs':
                libdirs.append(next(it))
            elif x == '--all':
                show_all = True
            else:
                paths.append(x)
        cmd_scan(paths, libdirs, show_all)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
