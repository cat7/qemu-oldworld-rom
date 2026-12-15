#!/usr/bin/env python3
"""Name the function containing each address via its traceback table.
usage: fname.py SOCK ADDR..."""
import socket,sys,time,re
s=socket.socket(socket.AF_UNIX);s.connect(sys.argv[1]);s.settimeout(0.3)
def h(c):
    s.send((c+"\n").encode());time.sleep(0.25);o=b''
    try:
        while True:o+=s.recv(1<<20)
    except Exception:pass
    return re.sub(r'\x1b\[[0-9;]*[A-Za-z]','',o.decode(errors='replace'))
h("")
for a in sys.argv[2:]:
    a=int(a,16)
    o=h(f"x /512wx {a:#x}")
    words=[int(x,16) for x in re.findall(r':\s+((?:0x[0-9a-f]{8}\s*)+)',o) for x in re.findall(r'0x([0-9a-f]{8})',x)] if False else [int(x,16) for x in re.findall(r'0x([0-9a-f]{8})',o)]
    b=b''.join(w.to_bytes(4,'big') for w in words)
    # traceback table starts with a zero word after the function's last blr
    name='?'
    for i in range(0,len(b)-8,4):
        if b[i:i+4]==b'\0\0\0\0' and b[i+4]==0 and b[i+6]&0x01 is not None:
            m=re.search(rb'[\x02-\x40]\x00?([A-Za-z_][A-Za-z0-9_:]{2,60})',b[i+8:i+120])
            if m: name=m.group(1).decode(); break
    print(f'{a:#x} {name}')
