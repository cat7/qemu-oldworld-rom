#!/usr/bin/env python3
"""Add the default TCP/IP Preferences resources to the TCP/IP Setup app.

The app copies them into a new preferences file when there is none.
"""
import sys
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import macfrag

COPIED = [b'ccfg', b'cnam', b'cvrs', b'dtyp', b'idns', b'ihst', b'iitf', b'irte',
          b'isdm', b'port', b'prot', b'pwrd', b'stng', b'ulvl', b'unld', b'wpos']

app = macfrag.read_macbinary(open('build/app/TCPIPSetup.bin', 'rb').read())
prefs = macfrag.read_macbinary(open('out/TCPIP_Preferences.bin', 'rb').read())
res = macfrag.read_resources(app['rsrc'])
for t, lst in macfrag.read_resources(prefs['rsrc']).items():
    if t in COPIED:
        assert t not in res, t
        res[t] = lst
out = macfrag.write_macbinary(b'TCP/IP Setup', app['type'], app['creator'],
                              app['data'], macfrag.write_resources(res))
open('out/TCPIP_Setup.bin', 'wb').write(out)
print('out/TCPIP_Setup.bin', app['type'], app['creator'], len(app['data']), 'data bytes,',
      sorted(t.decode() for t in res))
