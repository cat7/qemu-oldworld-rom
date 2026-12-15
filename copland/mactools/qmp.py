#!/usr/bin/env python3
"""Send QMP commands to QEMU: qmp.py PORT '{"execute":"query-status"}' ...
Needs -qmp tcp:127.0.0.1:PORT,server=on,wait=off."""
import socket, json, sys
port = int(sys.argv[1]); cmds = [json.loads(a) for a in sys.argv[2:]]
s = socket.create_connection(("127.0.0.1", port), timeout=10); f = s.makefile("rw")
f.readline(); f.write('{"execute":"qmp_capabilities"}\n'); f.flush(); f.readline()
for c in cmds:
    f.write(json.dumps(c)+"\n"); f.flush()
    while True:
        r = json.loads(f.readline())
        if "event" not in r: print(json.dumps(r)[:3000]); break
