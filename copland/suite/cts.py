#!/usr/bin/env python3
"""Copland test suite (CTS), host side.  Runs unattended; no GUI needed.

  cts.py prepare [--from IMG]        make/refresh the suite disk (a copy of IMG,
                                     default the test copy) with CTS in Startup Items
  cts.py run [-n N] [--groups core,ot] [--dns NAME] [--repeat R] [--app FILE.bin ...]
             [--mem MB] [--rtc DATE] [--show] [--stall S]
                                     boot the suite disk N times (snapshot: the disk
                                     is never changed by a run), collect results
  cts.py imports FILE.bin|IMG:PATH ...
                                     list the PowerPC imports of an app or library
                                     and which ones Copland does not export
  cts.py exports [--from IMG]        rebuild the export list from a Copland disk

Everything goes to install-test/suite/: suite.img, runs/<time>/<n>/ (qemu.log,
net.pcap, screen.png, results.json) and runs/<time>/summary.txt.

Result lines come from the guest through the debugger trap (see cts.h).  A run
ends with DONE, a stall (no line for --stall seconds), or a crash into the
low-level debugger (CPU at the nub's serial poll loop).
"""
import shlex
import argparse, collections, datetime, http.server, json, os, re, shutil, socket
import subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, '..', 'mactools')
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))   # the QEMU tree
sys.path.insert(0, TOOLS)

# Your files: disk images under $COPLAND_DIR/install-test, ROMs in $COPLAND_ROMS.
COP = os.environ.get('COPLAND_DIR', '/Volumes/Macdata/qemu/copland')
IT = COP + '/install-test'
WORK = IT + '/suite'
SUITE_IMG = WORK + '/suite.img'
SRC_IMG = IT + '/net/Copland-tcpip.img'
SYS_IMG = IT + '/MacOS8.0-system.img'
NVRAM = IT + '/net'                      # nvram.bin + copland-nvram.bin: boot Copland, no Caps Lock
QEMU = os.environ.get('COPLAND_QEMU', os.path.join(REPO, 'build', 'qemu-system-ppc'))
APP = os.environ.get('COPLAND_ROMS', '/Applications/qemu-system-ppc-oldworld-rom')   # pm9500.rom, ati_mach_gt.rom
BIOS_DIR = os.path.join(REPO, 'pc-bios')
CTS_BIN = os.path.join(HERE, '..', 'build', 'suite', 'CTS.bin')
HFSDATES = os.path.join(TOOLS, 'hfsdates.py')
CATFIX = os.path.join(TOOLS, 'catfix.py')
EXPORTS = WORK + '/exports.json'
HFSHOME = WORK + '/.hfshome'
NUB_PC = 0xc0055bd8                      # low-level debugger waiting on the serial port
HTTP_PORT = 8471
WATCHDOG = 'Mac OS 8 Applications:Watchdog'
VOL = 'untitled'
STARTUP = VOL + ':Mac OS Folder:Startup Items'


# ---------- hfsutils on the suite disk ----------

def hfs(*args, check=True):
    """hfsutils speaks Mac Roman: names go in and come out in it"""
    env = dict(os.environ, HOME=HFSHOME)
    r = subprocess.run([x.encode('mac_roman', 'replace') if isinstance(x, str) else x for x in args],
                       env=env, capture_output=True)
    out, err = r.stdout.decode('mac_roman'), r.stderr.decode('mac_roman')
    if check and r.returncode:
        raise SystemExit('%s: %s' % (' '.join(map(str, args)), err.strip()))
    return out


def fix_disk(img):
    """Copland rejects future dates and the start-block fields hfsutils writes."""
    subprocess.run([sys.executable, HFSDATES, img, '720', '1996-10-10'],
                   check=True, capture_output=True)
    subprocess.run([sys.executable, CATFIX, img, '720', '--fix'],
                   check=True, capture_output=True)


def in_use(img):
    r = subprocess.run(['lsof', '-t', img], capture_output=True, text=True)
    return bool(r.stdout.strip())


def install(img, cfg_text, apps, helpers=()):
    """CTS (+ extra apps) into Startup Items, cts.cfg next to CTS.  Absolute
    paths only: hfsutils resolves ':x' relative to the current folder."""
    os.makedirs(HFSHOME, exist_ok=True)
    if in_use(img):
        raise SystemExit(img + ' is in use')
    hfs('hmount', img)
    try:
        if 'Startup Items' not in hfs('hls', VOL + ':Mac OS Folder').split('\n'):
            hfs('hmkdir', STARTUP)
        for name in hfs('hls', STARTUP).split('\n'):
            if name:
                hfs('hdel', STARTUP + ':' + name)
        hfs('hcopy', '-m', CTS_BIN, STARTUP + ':')
        cfg = os.path.join(WORK, 'cts.cfg')
        open(cfg, 'w', encoding='mac_roman').write(cfg_text)
        hfs('hcopy', '-r', cfg, STARTUP + ':cts.cfg')
        # invisible: the Finder opens every Startup Items entry and would show
        # "cts.cfg could not be opened" over the apps under test
        hfs('hattrib', '+i', STARTUP + ':cts.cfg')
        for a in apps:
            hfs('hcopy', '-m', a, STARTUP + ':')
        top = VOL + ':CTS Helpers'
        if 'CTS Helpers' in hfs('hls', VOL + ':').split('\n'):
            hfs('hrmdir', top, check=False)
            for h in hfs('hls', top).split('\n'):
                if h:
                    for f in hfs('hls', top + ':' + h).split('\n'):
                        if f:
                            hfs('hdel', top + ':' + h + ':' + f)
                    hfs('hrmdir', top + ':' + h)
            hfs('hrmdir', top)
        if helpers:
            hfs('hmkdir', top)
            for name, hcfg in helpers:
                d = top + ':' + name
                hfs('hmkdir', d)
                hfs('hcopy', '-m', CTS_BIN, d + ':')
                hfs('hrename', d + ':CTS', d + ':CTS ' + name)
                open(cfg, 'w', encoding='mac_roman').write(hcfg)
                hfs('hcopy', '-r', cfg, d + ':cts.cfg')
        listing = hfs('hls', STARTUP)
    finally:
        hfs('humount', check=False)
    fix_disk(img)
    return listing.split()


def cmd_prepare(a):
    os.makedirs(WORK, exist_ok=True)
    if not os.path.exists(CTS_BIN):
        raise SystemExit('build CTS first: docker exec retro68-copland bash /w/suite/build.sh')
    src = a.src
    if in_use(src):
        raise SystemExit(src + ' is in use: shut that machine down first')
    print('copying', src, '->', SUITE_IMG)
    shutil.copyfile(src, SUITE_IMG)
    os.chmod(SUITE_IMG, 0o600)
    print('Startup Items:', install(SUITE_IMG, 'groups=\n', []))


# ---------- host HTTP server for the TCP tests ----------

class Handler(http.server.BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self):
        Handler.hits += 1
        body = b'CTS ok\r\n' + b'x' * 2000 + b'\r\n'
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def start_http():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', HTTP_PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ---------- one boot ----------

class Monitor:
    def __init__(self, path):
        self.path = path

    def cmd(self, line, wait=0.5):
        try:
            s = socket.socket(socket.AF_UNIX)
            s.settimeout(3)
            s.connect(self.path)
            time.sleep(0.2)
            s.recv(65536)
            s.sendall(line.encode() + b'\n')
            time.sleep(wait)
            out = s.recv(65536).decode(errors='replace')
            s.close()
            return out
        except OSError:
            return ''

    def pc(self):
        m = re.search(r'NIP ([0-9a-f]{8})', self.cmd('info registers'))
        return int(m.group(1), 16) if m else None


HLS = re.compile(r'^(?P<k>[dfF])i?\s+(?P<rest>.*?) [A-Z][a-z]{2} [ \d]\d +(?:\d{4}|\d\d:\d\d) (?P<name>.+)$')
LINE = re.compile(r'mac debugger trap at 0x([0-9a-f]+) \(lr 0x[0-9a-f]+\): (.*)$')


LOG_LIMIT = 200 << 20          # a guest stuck in an assert loop logs GBs: stop there


class LogReader:
    """Reads qemu.log incrementally; keeps CTS lines and a capped sample of
    other debugger messages (Copland asserts)."""
    def __init__(self, path):
        self.path, self.pos, self.rest = path, 0, b''
        self.cts, self.other, self.nother = [], [], 0

    def poll(self):
        try:
            with open(self.path, 'rb') as f:
                f.seek(self.pos)
                data = f.read(64 << 20)
        except OSError:
            return
        self.pos += len(data)
        data = self.rest + data
        lines = data.split(b'\n')
        self.rest = lines.pop()
        for l in lines:
            m = LINE.search(l.decode('latin-1'))
            if not m:
                continue
            msg = m.group(2).strip()
            if msg.startswith('CTS '):
                self.cts.append(msg[4:])
            elif not msg.startswith(('inet:', 'shim:')):
                self.nother += 1
                if len(self.other) < 5000:
                    self.other.append(msg)


def parse_log(path):
    """CTS lines and other debugger messages (Copland asserts) from qemu.log."""
    cts, other = [], []
    try:
        data = open(path, 'rb').read().decode('latin-1')
    except OSError:
        return cts, other
    for l in data.split('\n'):
        m = LINE.search(l)
        if not m:
            continue
        msg = m.group(2).strip()
        if msg.startswith('CTS '):
            cts.append(msg[4:])
        elif not msg.startswith(('inet:', 'shim:')):
            other.append(msg)
    return cts, other


def one_run(a, rdir):
    os.makedirs(rdir, exist_ok=True)
    for f in ('nvram.bin', 'copland-nvram.bin'):
        shutil.copyfile(os.path.join(NVRAM, f), os.path.join(rdir, f))
    mon = os.path.join(rdir, 'mon.sock')
    log = os.path.join(rdir, 'qemu.log')
    q = [QEMU, '-M', 'pm9500,nvram=%s/nvram.bin,copland-nvram=%s/copland-nvram.bin' % (rdir, rdir),
         '-m', str(a.mem), '-bios', APP + '/pm9500.rom', '-L', BIOS_DIR,
         '-rtc', 'base=%sT12:00:00' % a.rtc,
         '-display', 'cocoa' if a.show else 'none',
         '-device', 'ati-mach64-gt,bus=bandit@f2000000,addr=0xd,device-id=0x4754,romfile=%s/ati_mach_gt.rom' % APP,
         '-netdev', 'user,id=n0', '-object', 'filter-dump,id=d0,netdev=n0,file=%s/net.pcap' % rdir,
         '-net', 'nic,model=mace,netdev=n0',
         '-drive', 'if=none,id=h0,file=%s,format=raw,snapshot=on,file.locking=off' % SYS_IMG,
         '-device', 'scsi-hd,drive=h0,bus=scsi.0,scsi-id=0',
         '-drive', 'if=none,id=h1,file=%s,format=raw%s' % (SUITE_IMG, '' if a.keep else ',snapshot=on'),
         '-device', 'scsi-hd,drive=h1,bus=scsi.0,scsi-id=1',
         '-monitor', 'unix:%s,server=on,wait=off' % mon, '-serial', 'file:%s/serial.log' % rdir,
         '-d', a.dflags, '-D', log] + (['-dfilter', a.dfilter] if a.dfilter else [])
    q += shlex.split(os.environ.get('CTS_QEMU_ARGS') or '')    # e.g. '-gdb tcp:127.0.0.1:1234'
    out = open(os.path.join(rdir, 'qemu.out'), 'w')
    p = subprocess.Popen(q, stdout=out, stderr=subprocess.STDOUT)
    m = Monitor(mon)
    t0 = time.time()
    last_n, last_t, end, shots = 0, time.time(), None, 0
    reader = LogReader(log)
    late_done = False
    launch_t = None
    keys = sorted((int(k.split(':', 1)[0]), k.split(':', 1)[1].split(',')) for k in a.keys)
    try:
        while end is None:
            time.sleep(2)
            if p.poll() is not None:
                end = 'qemu exited %d' % p.returncode
                break
            reader.poll()
            lines = reader.cts
            if reader.pos > a.log_limit << 20:
                end = 'assert flood (log over %d MB)' % a.log_limit
                break
            if len(lines) != last_n:
                last_n, last_t = len(lines), time.time()
            if launch_t is None and any(
                    l.startswith('BEGIN launch.') and 'Watchdog' not in l for l in lines):
                launch_t = time.time()
            if a.log_late and not late_done and (launch_t is not None or any(
                    l.startswith('CONFIG') for l in lines)):
                m.cmd('log %s' % a.log_late, wait=0.5)
                late_done = True
            while keys and launch_t is not None and time.time() - launch_t >= keys[0][0]:
                at, seq = keys.pop(0)
                m.cmd('screendump %s/keys-%03d.ppm' % (rdir, at), wait=1.5)
                for k in seq:
                    m.cmd('sendkey %s' % k, wait=0.2)
            for l in [l for l in lines if l.startswith('SHOT ')][shots:]:
                shots += 1
                label = re.sub(r'[^\w.-]', '_', l[5:])[:40] or 'shot'
                m.cmd('screendump %s/shot-%02d-%s.ppm' % (rdir, shots, label), wait=1.5)
            if lines and lines[-1].startswith('DONE'):
                end = 'done'
                break
            limit = a.boot if not lines else a.stall
            if time.time() - last_t > limit:
                end = 'stall' if lines else 'no start (boot or Startup Items failed)'
            elif int(time.time() - t0) % 10 < 2 and m.pc() == NUB_PC:
                end = 'crash (low-level debugger)'
        if end != 'done':
            m.cmd('screendump %s/screen.ppm' % rdir, wait=1.5)
        if end.startswith('crash'):
            save_crash(m, rdir, reader)
        elif end.startswith('stall'):
            save_stall(m, rdir)
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
    for ppm in [os.path.join(rdir, f) for f in os.listdir(rdir) if f.endswith('.ppm')]:
        subprocess.run(['sips', '-s', 'format', 'png', ppm, '--out', ppm[:-3] + 'png'],
                       capture_output=True)
        os.remove(ppm)
    reader.poll()
    lines, other = reader.cts, reader.other
    if os.path.getsize(log) > a.log_limit << 20:   # keep the start, where the cause is
        with open(log, 'r+b') as f:
            f.truncate(a.log_limit << 20)
    res = collections.OrderedDict()
    current = None
    info = collections.defaultdict(list)
    for l in lines:
        k, _, rest = l.partition(' ')
        name, _, text = rest.partition(' ')
        if k == 'BEGIN':
            current = name
            res.setdefault(name, ('RUNNING', ''))
        elif k in ('PASS', 'FAIL', 'SKIP'):
            res[name] = (k, text)
            current = None
        elif k == 'INFO':
            info[name].append(text)
    if current and res.get(current, ('',))[0] == 'RUNNING':
        res[current] = ('HANG' if end.startswith('stall') else 'CRASH', end)
    if end.startswith('assert flood') and other:
        first = collections.Counter(other).most_common(3)
        info[current or 'run'].append('flood: ' + ' | '.join('%dx %s' % (n, t[:100]) for t, n in first))
    r = {'end': end, 'seconds': int(time.time() - t0), 'results': res, 'info': info,
         'asserts': reader.nother, 'assert_kinds': collections.Counter(o[:120] for o in other).most_common(8),
         'http_hits': Handler.hits}
    json.dump(r, open(os.path.join(rdir, 'results.json'), 'w'), indent=1)
    return r


def save_stall(m, rdir):
    """where the CPU is during a stall: register samples, and for samples in
    user code the back chain with the code words around each return address
    (stall.txt)"""
    out = []
    def word(addr):
        r = m.cmd('x/1wx 0x%x' % addr, wait=0.5)
        w = re.findall(r'^[0-9a-f]+:\s+0x([0-9a-f]{8})', r, re.M)
        return int(w[-1], 16) if w else None
    seen = set()
    for i in range(60):
        m.cmd('stop', wait=0.3)
        r = m.cmd('info registers', wait=0.5)
        out.append('== sample %d' % i)
        out.append(r)
        nip = re.search(r'NIP ([0-9a-f]{8})\s+LR ([0-9a-f]{8})', r)
        gpr = re.search(r'GPR00 \S+ ([0-9a-f]{16})', r)
        msr = re.search(r'MSR ([0-9a-f]+)', r)
        if nip and gpr and msr and int(msr.group(1), 16) & 0x10:
            pc, lr, sp = int(nip.group(1), 16), int(nip.group(2), 16), int(gpr.group(1), 16) & 0xffffffff
            if sp < 0x60000000 and (sp >> 12) not in seen:
                seen.add(sp >> 12)
                out.append('== back chain from r1 %08x (pc %08x lr %08x)' % (sp, pc, lr))
                lrs = [lr]
                for _ in range(24):
                    nxt = word(sp)
                    if not nxt or nxt <= sp or nxt - sp > 0x10000:
                        break
                    l = word(nxt + 8)
                    out.append('frame %08x lr %08x' % (nxt, l or 0))
                    if l:
                        lrs.append(l)
                    sp = nxt
                for l in lrs:
                    if l < 0xc0000000:
                        out.append('== words at %08x' % ((l - 0x40) & ~3))
                        out.append(m.cmd('x/32wx 0x%x' % ((l - 0x40) & ~3), wait=0.8))
        m.cmd('cont', wait=0.3)
        time.sleep(0.3)
    for c in filter(None, (x.strip() for x in (os.environ.get('CTS_CRASH_CMDS') or '').split(';'))):
        out.append('== ' + c)
        out.append(m.cmd(c, wait=30.0 if c.split()[0] in ('memsave', 'pmemsave') else 1.0))
    open(os.path.join(rdir, 'stall.txt'), 'w').write('\n'.join(out))


def save_crash(m, rdir, reader):
    """registers of the nub entry and code around the last faults (crash.txt)"""
    out = ['== nub registers', m.cmd('info registers', wait=1.0)]
    addrs = []
    last_fault = None
    try:
        tail = open(reader.path, 'rb').read()[-4 << 20:].decode('latin-1')
        for x in re.findall(r'XXX (?:DSI|ISI|PROG)[^\n]*', tail)[-3:]:
            out.append('== ' + x)
            addrs += [int(v, 16) for v in re.findall(r'(?:at|lr) ([0-9a-f]{8})', x)]
            last_fault = (re.findall(r' r1 ([0-9a-f]{8})', x) or [None])[0]
    except (OSError, AttributeError):
        pass
    def word(addr):
        r = m.cmd('x/1wx 0x%x' % addr, wait=0.5)
        w = re.findall(r'^[0-9a-f]+:\s+0x([0-9a-f]{8})', r, re.M)
        return int(w[-1], 16) if w else None
    if last_fault:
        sp = int(last_fault, 16)
        out.append('== back chain from r1 %08x' % sp)
        for _ in range(14):
            nxt = word(sp)
            if not nxt or nxt <= sp or nxt - sp > 0x10000:
                break
            lr = word(nxt + 8)
            out.append('frame %08x lr %08x' % (nxt, lr or 0))
            if lr and lr not in addrs:
                addrs.append(lr)
            sp = nxt
    for v in addrs:
        out.append('== code at %08x' % v)
        out.append(m.cmd('x/24i 0x%x' % ((v - 0x40) & ~3), wait=1.0))
        if v < 0xc0000000:
            out.append('== words at %08x' % ((v - 0x40) & ~3))
            out.append(m.cmd('x/32wx 0x%x' % ((v - 0x40) & ~3), wait=0.8))
    for c in filter(None, (x.strip() for x in (os.environ.get('CTS_CRASH_CMDS') or '').split(';'))):
        out.append('== ' + c)
        out.append(m.cmd(c, wait=30.0 if c.split()[0] in ('memsave', 'pmemsave') else 1.0))
    open(os.path.join(rdir, 'crash.txt'), 'w').write('\n'.join(out))


def cmd_run(a):
    if not os.path.exists(SUITE_IMG):
        raise SystemExit('no suite disk: cts.py prepare')
    cfg = 'groups=%s\nrepeat=%d\ndns=%s\nhttp=10.0.2.2:%d\nwait=%d\n' % (
        a.groups, a.repeat, a.dns, HTTP_PORT, a.wait)
    launches = list(a.launch)
    if launches and a.watchdog:
        launches.insert(0, WATCHDOG)
    for l in launches:
        cfg += 'launch=%s:%s\n' % (VOL, l)
    if a.quit:
        cfg += 'quit=1\n'
    for x in a.cfg:
        cfg += x + '\n'
    helpers = []
    for k in range(a.helpers):
        # its own process each: networking must survive the previous one's exit
        hcfg = 'groups=%s\nrepeat=1\ndns=%s\nhttp=10.0.2.2:%d\nprefix=h%d.\nhelper=1\n' % (
            a.helper_groups, a.dns, HTTP_PORT, k + 1)
        helpers.append(('H%d' % (k + 1), hcfg))
        cfg += 'run=%s:CTS Helpers:H%d:CTS H%d\n' % (VOL, k + 1, k + 1)
    for l in a.load:
        cfg += 'load=%s:%s\n' % (VOL, l)
    print('Startup Items:', ' '.join(install(SUITE_IMG, cfg, a.app, helpers)))
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    top = os.path.join(WORK, 'runs', stamp)
    srv = start_http()
    tally = collections.OrderedDict()
    ends = collections.Counter()
    try:
        for i in range(a.n):
            Handler.hits = 0
            r = one_run(a, os.path.join(top, str(i + 1)))
            ends[r['end']] += 1
            bad = [(t, s) for t, s in r['results'].items() if s[0] not in ('PASS', 'SKIP')]
            print('run %d/%d: %s in %ds, %d tests, %d not passed, %d asserts%s' % (
                i + 1, a.n, r['end'], r['seconds'], len(r['results']), len(bad), r['asserts'],
                ''.join('\n    %s %s %s' % (s[0], t, s[1]) for t, s in bad[:6])), flush=True)
            for t, (k, text) in r['results'].items():
                e = tally.setdefault(t, collections.Counter())
                e[k] += 1
                if k != 'PASS':
                    e.setdefault('first', '%s: %s' % (k, text))
    finally:
        srv.shutdown()
    lines = ['CTS %s  runs %d  disk %s  groups %s' % (stamp, a.n, SUITE_IMG, a.groups or 'all'),
             'ends: ' + ', '.join('%s x%d' % kv for kv in ends.items()), '']
    for t, c in tally.items():
        first = c.pop('first', '')
        lines.append('%-28s %s  %s' % (t, ' '.join('%s %d' % kv for kv in c.items()), first))
    s = '\n'.join(lines) + '\n'
    open(os.path.join(top, 'summary.txt'), 'w').write(s)
    print('\n' + s + 'details: ' + top)


# ---------- import report ----------

def frags_of(macbin):
    import macfrag, pefparse
    m = macfrag.read_macbinary(macbin)
    out = []
    try:
        mem = macfrag.cfrg_members(m['rsrc'])
    except Exception:
        mem = []
    for e in mem:
        if e['arch'] != b'pwpc' or e['where'] != 1:
            continue
        d = m['data'][e['off']:e['off'] + e['length'] if e['length'] else None]
        if d[:8] == b'Joy!peff':
            out.append((e['name'].decode('mac_roman'), pefparse.PEF(d)))
    if not out and m['data'][:8] == b'Joy!peff':
        out.append(('(data fork)', pefparse.PEF(m['data'])))
    return out


def name_of(x):
    n = x['name'] if isinstance(x, dict) else x
    return n.decode('mac_roman') if isinstance(n, bytes) else n


NOCODE = re.compile(r'(FFIL|tfil|ttcf|LWFN|zsys|TEXT|PICT|ttro|PNTG|GIFf|JPEG|BMPf|sfil|snd |'
                    r'pref|HELP|BKMK|OTLB|FOPX|W8TP|XLW8|PPOT|sLS8|MSIF)/')


def hfs_walk(top):
    """Files and folders under top (path relative to the mounted volume's
    root, ':'-separated, no leading colon).  Yields (kind, path, type/creator)."""
    stack = [top]
    while stack:
        d = stack.pop()
        for l in hfs('hls', '-la', ':' + d).split('\n'):
            m = HLS.match(l)
            if not m:
                continue
            path = d + ':' + m.group('name')
            if m.group('k') == 'd':
                yield 'd', path, ''
                stack.append(path)
            else:
                yield 'f', path, m.group('rest').split()[0]


def gather(spec, tmpdir, code_only=True):
    """[(label, macbinary bytes)] for FILE.bin, IMG:PATH (file) or IMG:FOLDER (all
    files below it).  PATH is relative to the volume root."""
    if os.path.exists(spec):
        return [(spec, open(spec, 'rb').read())]
    img, _, path = spec.partition(':')
    os.makedirs(HFSHOME, exist_ok=True)
    os.makedirs(tmpdir, exist_ok=True)
    out = []
    hfs('hmount', img)
    try:
        if hfs('hls', '-ld', ':' + path, check=False).startswith('d'):
            files = [(p, t) for k, p, t in hfs_walk(path) if k == 'f']
        else:
            files = [(path, '')]
        for i, (p, t) in enumerate(files):
            if code_only and t and NOCODE.match(t):
                continue
            f = os.path.join(tmpdir, '%d.bin' % i)
            hfs('hcopy', '-m', ':' + p, f, check=False)
            if os.path.exists(f):
                out.append((p, open(f, 'rb').read()))
                os.remove(f)
    finally:
        hfs('humount', check=False)
    return out


def cmd_exports(a):
    """Export table of every PowerPC library in Mac OS Folder (recursively)."""
    os.makedirs(HFSHOME, exist_ok=True)
    tmp = os.path.join(WORK, 'exp.tmp')
    if in_use(a.src):
        raise SystemExit(a.src + ' is in use')
    hfs('hmount', a.src)
    exports = {}
    try:
        todo = [VOL + ':Mac OS Folder']
        while todo:
            d = todo.pop()
            for l in hfs('hls', '-l', d).split('\n'):
                m = HLS.match(l)
                if not m:
                    continue
                name = m.group('name')
                if m.group('k') == 'd':
                    todo.append(d + ':' + name)
                    continue
                if re.match(r'(FFIL|tfil|ttcf|LWFN|zsys|TEXT|PICT|ttro)/', m.group('rest')):
                    continue        # fonts, text, pictures: no code
                hfs('hcopy', '-m', d + ':' + name, tmp, check=False)
                try:
                    for frag, pef in frags_of(open(tmp, 'rb').read()):
                        exports.setdefault(frag, sorted({name_of(x) for x in pef.exps}))
                except Exception:
                    pass
    finally:
        hfs('humount', check=False)
        if os.path.exists(tmp):
            os.remove(tmp)
    json.dump(exports, open(EXPORTS, 'w'), indent=0)
    print('%d fragments, %d symbols -> %s' % (len(exports), sum(map(len, exports.values())), EXPORTS))


def cmd_imports(a):
    """Imports of every PowerPC fragment in the given files/folders.  Fragments
    found in the same run count as available (an app's own libraries)."""
    if not os.path.exists(EXPORTS):
        raise SystemExit('no export list: cts.py exports')
    exports = {k: set(v) for k, v in json.load(open(EXPORTS)).items()}
    files = []
    for spec in a.files:
        for label, data in gather(spec, os.path.join(WORK, 'imp.d')):
            try:
                frs = frags_of(data)
            except Exception:
                frs = []
            if frs:
                files.append((label, frs))
    pkg = collections.defaultdict(set)
    for label, frs in files:
        for frag, pef in frs:
            pkg[frag] |= {name_of(x) for x in pef.exps}
    total_missing = collections.defaultdict(lambda: collections.defaultdict(set))
    for label, frs in files:
        print('== %s' % label)
        for frag, pef in frs:
            bylib = collections.defaultdict(lambda: [0, [], []])
            for imp in pef.imps:
                lib, sym = name_of(imp['lib']), name_of(imp)
                # weak: symbol class bit 0x80 (flags 0x8 here) or a weak library
                weak = (imp.get('flags', 0) & 0x8) or any(
                    l['opts'] & 0x40 for l in pef.libs if l['name'] == imp['lib'])
                real = lib
                for suffix in (' IE Stubs', ' Stubs'):
                    if lib.endswith(suffix) and lib not in exports and lib not in pkg:
                        real = lib[:-len(suffix)]
                e = bylib[real]
                e[0] += 1
                have = exports.get(real, pkg.get(real))
                if have is None or sym not in have:
                    e[2 if weak else 1].append(sym)
                    total_missing[real][sym].add(label.split(':')[-1])
            okn = sum(1 for n, m, w in bylib.values() if not m and not w)
            print('   fragment %s: %d libraries, %d fully available' % (frag, len(bylib), okn))
            for lib, (n, miss, wmiss) in sorted(bylib.items()):
                where = 'Copland' if lib in exports else 'package' if lib in pkg else None
                if not where:
                    print('     %-34s %4d imports  LIBRARY MISSING%s' % (lib, n, ' (all weak)' if not miss else ''))
                elif miss or wmiss:
                    print('     %-34s %4d imports  %d missing, %d weak missing (%s)' % (lib, n, len(miss), len(wmiss), where))
                    if a.verbose:
                        for s_ in miss:
                            print('         missing      ', s_)
                        for s_ in wmiss:
                            print('         weak missing ', s_)
                elif a.verbose:
                    print('     %-34s %4d imports  ok (%s)' % (lib, n, where))
    print('\n== summary: what Copland lacks for these files')
    for lib, syms in sorted(total_missing.items()):
        state = 'library missing' if lib not in exports and lib not in pkg else 'symbols missing'
        print('  %-34s %-16s %d symbols' % (lib, state, len(syms)))
        for s_, users in sorted(syms.items())[: (None if a.verbose else 12)]:
            print('      %-40s %s' % (s_, ', '.join(sorted(users))[:80]))
        if not a.verbose and len(syms) > 12:
            print('      ... %d more (-v)' % (len(syms) - 12))


def cmd_add(a):
    """Copy a file or folder from any HFS image (IMG:PATH), or a local
    MacBinary file, onto the suite disk."""
    if os.path.isfile(a.source):
        if in_use(SUITE_IMG):
            raise SystemExit(SUITE_IMG + ' is in use')
        import macfrag
        name = macfrag.read_macbinary(open(a.source, 'rb').read()).get('name')
        hfs('hmount', SUITE_IMG)
        try:
            dest = VOL + ':' + a.to
            if name:
                n = name.decode('mac_roman') if isinstance(name, bytes) else name
                hfs('hdel', dest + ':' + n, check=False)
            hfs('hcopy', '-m', a.source, dest + ':')
        finally:
            hfs('humount', check=False)
        fix_disk(SUITE_IMG)
        print('copied', a.source, 'to', dest)
        return
    img, _, path = a.source.partition(':')
    tmp = os.path.join(WORK, 'add.tmp')
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    os.makedirs(HFSHOME, exist_ok=True)
    hfs('hmount', img)
    items = []
    try:
        base = path.rsplit(':', 1)[0] if ':' in path else ''
        if hfs('hls', '-ld', ':' + path, check=False).startswith('d'):
            items.append(('d', path[len(base):].lstrip(':'), None))
            for k, p, t in hfs_walk(path):
                rel = p[len(base):].lstrip(':')
                if k == 'd':
                    items.append(('d', rel, None))
                else:
                    f = os.path.join(tmp, '%d.bin' % len(items))
                    hfs('hcopy', '-m', ':' + p, f)
                    items.append(('f', rel, f))
        else:
            f = os.path.join(tmp, '0.bin')
            hfs('hcopy', '-m', ':' + path, f)
            items.append(('f', path.split(':')[-1], f))
    finally:
        hfs('humount', check=False)
    if in_use(SUITE_IMG):
        raise SystemExit(SUITE_IMG + ' is in use')
    hfs('hmount', SUITE_IMG)
    try:
        dest = VOL + ':' + a.to
        n = 0
        for k, rel, f in items:
            parent = dest + ':' + rel.rsplit(':', 1)[0] if ':' in rel else dest
            if k == 'd':
                hfs('hmkdir', dest + ':' + rel, check=False)
            else:
                hfs('hdel', dest + ':' + rel, check=False)
                hfs('hcopy', '-m', f, parent + ':')
                n += 1
        free = re.search(r'(\d+) bytes free', hfs('hvol'))
    finally:
        hfs('humount', check=False)
    shutil.rmtree(tmp, ignore_errors=True)
    fix_disk(SUITE_IMG)
    print('%d files copied to %s; %s MB free' % (n, dest, int(free.group(1)) >> 20 if free else '?'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('prepare'); p.add_argument('--from', dest='src', default=SRC_IMG)
    p = sub.add_parser('run')
    p.add_argument('-n', type=int, default=1, help='boots')
    p.add_argument('--groups', default='', help='e.g. core,ot (default all)')
    p.add_argument('--dns', default='', help='name for the DNS tests (needs Internet)')
    p.add_argument('--repeat', type=int, default=10)
    p.add_argument('--app', nargs='*', default=[], help='extra MacBinary apps for Startup Items')
    p.add_argument('--mem', type=int, default=128)
    p.add_argument('--rtc', default='1996-10-28')
    p.add_argument('--keep', action='store_true',
                   help='write to suite.img itself (no snapshot): back it up first')
    p.add_argument('--show', action='store_true', help='show the screen')
    p.add_argument('--dflags', default='guest_errors', help='QEMU -d flags (int: log exceptions, verbose)')
    p.add_argument('--keys', action='append', default=[],
                   help='SECONDS:key,key,...  QEMU sendkey presses that long after the first app launch (repeatable), e.g. 40:t,e,s,t,ret')
    p.add_argument('--cfg', action='append', default=[], help='extra cts.cfg line, e.g. aeprobe=1')
    p.add_argument('--log-late', help='QEMU log flags to switch to when the first app (not the Watchdog) is launched, e.g. guest_errors,exec,cpu,nochain')
    p.add_argument('--dfilter', help='QEMU -dfilter ranges, e.g. 0x72214400+0x200')
    p.add_argument('--log-limit', type=int, default=LOG_LIMIT >> 20, help='MB of qemu.log before the run is stopped')
    p.add_argument('--launch', nargs='*', default=[], help='apps to start, path from the volume root')
    p.add_argument('--disk', help='disk image instead of suite.img (a test copy)')
    p.add_argument('--load', nargs='*', default=[], help='libraries to load (group cfm), path from the volume root')
    p.add_argument('--wait', type=int, default=60, help='s each launched app must keep running')
    p.add_argument('--quit', action='store_true', help='quit each launched app after its check')
    p.add_argument('--helpers', type=int, default=0,
                   help='after the launches, run N more CTS copies one after another, each in its own process')
    p.add_argument('--helper-groups', default='ot')
    p.add_argument('--no-watchdog', dest='watchdog', action='store_false',
                   help='do not start the Watchdog before launched apps')
    p.add_argument('--boot', type=int, default=300, help='s until the first result line')
    p.add_argument('--stall', type=int, default=90, help='s without a result line = hang')
    p = sub.add_parser('exports'); p.add_argument('--from', dest='src', default=SRC_IMG)
    p = sub.add_parser('imports'); p.add_argument('files', nargs='+')
    p.add_argument('-v', '--verbose', action='store_true')
    p = sub.add_parser('add'); p.add_argument('source', help='IMG:PATH (file or folder, from the volume root)')
    p.add_argument('--to', default='Mac OS 8 Applications', help='folder on the suite disk')
    a = ap.parse_args()
    if getattr(a, 'disk', None):
        global SUITE_IMG
        SUITE_IMG = os.path.abspath(a.disk)
    {'prepare': cmd_prepare, 'run': cmd_run, 'exports': cmd_exports, 'imports': cmd_imports, 'add': cmd_add}[a.cmd](a)


if __name__ == '__main__':
    main()
