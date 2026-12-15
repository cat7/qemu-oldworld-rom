#!/usr/bin/env python3
"""Build the Copland TCP/IP files.

out/OpenTptInternetLib.bin  shlb/otan, goes in :Mac OS Folder:System Libraries:
    OTConfigScanLib        new scanner (build/configscan.pef), loads both configurators
    OTInetConfiguratorLib  Copland's OTATalkConfiguratorLib with TCP/IP names
    OTInetControllerLib    OT 1.2 (imports Copland lacks made weak; the shim fills them)
    OTInetClientLib        OT 1.2
    OTModl$ip ... $dnr     OT 1.2 stack (one import renamed to Copland's mangling)
out/OpenTransportLib.bin    Copland's, with its own OTConfigScanLib member renamed
                            to OTConfigScanLiX so the new one is used
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import macfrag, pefparse, pefedit, pefhash

ROOT = os.path.join(os.path.dirname(__file__), '..')
P = lambda *a: os.path.join(ROOT, *a)

def mb(path):
    return macfrag.read_macbinary(open(P(path), 'rb').read())

def member(m, name):
    for x in macfrag.cfrg_members(m['rsrc']):
        if x['name'] == name:
            return m['data'][x['off']:x['off'] + (x['length'] or len(m['data']) - x['off'])]
    raise KeyError(name)

# export classes of every Copland library we have, for fixing import classes
EXPORT_CLASS = {}
for fn in os.listdir(P('build/frag')):
    if fn.endswith('.bin'):
        m = mb(os.path.join('build/frag', fn))
        lib = macfrag.cfrg_members(m['rsrc'])[0]['name'].decode('mac_roman')
        for e in pefparse.PEF(m['data']).exps:
            EXPORT_CLASS[(lib, e['name'])] = e['cls'] & 0xf

def fix_import_classes(c):
    L, hdr = c._ldr()
    nlib, nimp = hdr[6], hdr[7]
    p = pefparse.PEF(c.build())
    ib = 56 + 24 * nlib
    for i, im in enumerate(p.imps):
        cls = EXPORT_CLASS.get((im['lib'], im['name']))
        if cls is not None:
            w = struct.unpack('>I', L[ib + 4 * i:ib + 4 * i + 4])[0]
            w = (w & 0xf0ffffff) | (cls << 24)
            struct.pack_into('>I', L, ib + 4 * i, w)
    c.loader()['raw'] = bytes(L)

frags = []   # (names, bytes)

# 1. scanner
c = pefedit.Container(open(P('build/configscan.pef'), 'rb').read())
fix_import_classes(c)
frags.append(([b'OTConfigScanLib'], c.build()))

# 2. TCP/IP configurator: Copland's AppleTalk one with other strings
atk = mb('maclibs/OpenTptAppleTalkLib.bin')
b = member(atk, b'OTATalkConfiguratorLib')
c = pefedit.Container(b)
d = bytearray(pefparse.PEF(b).data[1][:c.secs[1]['unpk']])
assert d[0x98:0xb8] == b'ddp\0atp\0adsp\0\0\0\0asp\0pap\0nbp\0zip\0'
# list slots 0x98 0x9c 0xa0 0xa8 0xac 0xb0 0xb4; index 3 (0xa8) matches but says "not mine"
d[0x98:0xb8] = b'tcp\0udp\0rawip\0\0\0---\0dnr\0ip\0\0arp\0'
assert d[0xb8:0xd0].rstrip(b'\0') == b'OTATalkControllerLib'
d[0xb8:0xd0] = b'OTInetConfiguratorLib'.ljust(0x18, b'\0')  # the shim translates for the OT 1.1 controller
assert d[0xd0:0xea].rstrip(b'\0') == b'OTCreateATalkConfigurator'
d[0xd0:0xea] = b'OTCreateInetConfigurator'.ljust(0x1a, b'\0')
c.set_data_section(1, bytes(d))
frags.append(([b'OTInetConfiguratorLiX'], c.build()))

# 3, 4. OT 1.2 controller and client.  The controller imports C state
# machine and configuration calls Copland exports only as C++ methods: make
# them weak so it loads; the shim fills those slots (src/otsm.h).
ot12 = mb('maclibs/ot12_OpenTptInternetLib.bin')


def per_process(pef):
    """Data sections shared per process instead of globally.  Copland's OT
    libraries all have per-process data; a global fragment importing them is
    bound to the first process that loaded it: a second process then calls
    that process's instances (OTCreateTimerTask fails: the controller cannot
    be created, IE gets no services ref), and after the first process is
    killed the bindings point at freed memory."""
    b = bytearray(pef)
    for i in range(struct.unpack('>H', b[32:34])[0]):
        h = 40 + 28 * i
        if b[h + 24] == 2 and b[h + 25] == 4:
            b[h + 25] = 1
    return bytes(b)


c = pefedit.Container(member(ot12, b'OTInetControllerLib'))
import gen_ctlimports
for name in sorted(gen_ctlimports.MISSING):
    c.weak_import(name)
c.rename_library('OTClientLib', 'OTClientLiX')   # OT internals bypass src/otclient.c
frags.append(([b'OTInetControllerLib'], per_process(c.build())))
c = pefedit.Container(member(ot12, b'OTInetClientLib'))
c.rename_library('OTClientLib', 'OTClientLiX')
frags.append(([b'OTInetClientLiX'], per_process(c.build())))

# tracing shims in front of the configurator and the client library
c = pefedit.Container(open(P('build/inetshim.pef'), 'rb').read())
fix_import_classes(c)
# Retro68's MakePEF files some exports in the wrong hash bucket (CFM then
# cannot find them: IE 4's weak OTInetGetInterfaceInfo import stayed unbound)
frags.append(([b'OTInetConfiguratorLib', b'OTInetClientLib'], pefhash.rebuild(c.build())))

# OTClientLib pass-through: delivers notifier events after the OT call returns
c = pefedit.Container(open(P('build/otclient.pef'), 'rb').read())
fix_import_classes(c)
frags.append(([b'OTClientLib'], pefhash.rebuild(c.build())))

# 5. OT 1.2 stack modules (one fragment, many names)
c = pefedit.Container(member(ot12, b'OTModl$ip'))
c.rename_import('RetryMessage__13TStreamModuleFP14TStreamMessageUim13TStreamModuleDv_Usi',
                'RetryMessage__13TStreamModuleFP14TStreamMessageUim13TStreamModuleFv_Usi')
# Copland serves an install_info "buddy" (shared writer lock) through its new
# stream groups, which need Create<name>StreamGroup; ip and ipm name each
# other as buddies.  Clear those two pointers (and their relocations).
f12 = pefparse.PEF(member(ot12, b'OTModl$ip'))
d12 = bytearray(f12.data[1][:f12.secs[1]['unpk']])
sl = {o: w for (s_, o), w in f12.slots.items() if s_ == 1}
for info in (0xa60, 0xa80):
    assert struct.unpack('>I', d12[info + 8:info + 12])[0] == 3 and (info + 12) in sl
    del sl[info + 12]
    d12[info + 12:info + 16] = bytes(4)
c.set_data_section(1, bytes(d12), total=f12.secs[1]['total'])
c.set_relocs(1, sl)
# modules run in the OT kernel task, where InterfaceLib is not available;
# Kernel exports the same BlockMoveData
c.rename_library('InterfaceLib', 'Kernel')
chk = pefparse.PEF(c.build())
chk = pefparse.PEF(c.build())
assert [l['name'] for l in chk.libs][-1] == 'Kernel'
assert (1, 0xa6c) not in chk.slots and (1, 0xa8c) not in chk.slots and len(chk.slots) == len(f12.slots) - 2
names = [x['name'] for x in macfrag.cfrg_members(ot12['rsrc']) if x['name'].startswith(b'OTModl$')]
frags.append((names, c.build()))

# data fork and cfrg
data = bytearray()
members = []
for nms, fb in frags:
    data += bytes((-len(data)) % 16)
    off = len(data)
    data += fb
    for n in nms:
        members.append(dict(name=n, off=off, length=len(fb)))
res = {b'cfrg': [(0, b'', 0, macfrag.make_cfrg(members))]}
for t, v in macfrag.read_resources(ot12['rsrc']).items():
    if t in (b'epcf', b'STR ', b'STR#', b'vers'):
        res[t] = v
os.makedirs(P('out'), exist_ok=True)
open(P('out/OpenTptInternetLib.bin'), 'wb').write(
    macfrag.write_macbinary(b'OpenTptInternetLib', b'shlb', b'otan', bytes(data),
                            macfrag.write_resources(res)))
for m in members:
    print(f"{m['name'].decode('mac_roman'):24s} @{m['off']:#7x} {m['length']:6d}")

# Copland's OpenTransportLib with its scanner renamed out of the way
otl = mb('maclibs/OpenTransportLib.bin')
r = bytearray(otl['rsrc'])
i = r.find(b'\x0fOTConfigScanLib')
assert i > 0 and r.find(b'\x0fOTConfigScanLib', i + 1) < 0
r[i + 1:i + 16] = b'OTConfigScanLiX'
# and its OTClientLib, replaced by src/otclient.c in OpenTptInternetLib; its
# own users (OTConfigLib, OTXTILib) import the original under the new name
i = r.find(b'\x0bOTClientLib')
assert i > 0 and r.find(b'\x0bOTClientLib', i + 1) < 0
r[i + 1:i + 12] = b'OTClientLiX'
d = bytearray(otl['data'])
assert d.count(b'\0OTClientLib\0') == 2
d = d.replace(b'\0OTClientLib\0', b'\0OTClientLiX\0')
open(P('out/OpenTransportLib.bin'), 'wb').write(
    macfrag.write_macbinary(b'OpenTransportLib', otl['type'], otl['creator'], bytes(d), bytes(r)))
print('OpenTransportLib: OTConfigScanLib -> OTConfigScanLiX, OTClientLib -> OTClientLiX')

# Copland's Gestalt answers 'otan' from a fixed table: add TCP/IP present (0x10)
g = mb('maclibs/Gestalt.bin')
c = pefedit.Container(g['data'])
gp = pefparse.PEF(g['data'])
d = bytearray(gp.data[1][:c.secs[1]['unpk']])
i = d.find(b'otan\0\0\0\x0f')
assert i > 0 and d.find(b'otan\0\0\0\x0f', i + 1) < 0
d[i + 4:i + 8] = struct.pack('>I', 0x1f)
c.set_data_section(1, bytes(d), total=gp.secs[1]['total'])
assert pefparse.PEF(c.build()).data[1][:len(d)] == bytes(d)
open(P('out/Gestalt.bin'), 'wb').write(
    macfrag.write_macbinary(b'Gestalt', g['type'], g['creator'], c.build(), g['rsrc']))
print("Gestalt: 'otan' 0x0f -> 0x1f")
