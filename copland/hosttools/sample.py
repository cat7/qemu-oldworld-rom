#!/usr/bin/env python3
"""Sample NIP/LR/MSR N times via the monitor. usage: sample.py SOCK [N]"""
import socket,sys,time,re,collections
s=socket.socket(socket.AF_UNIX);s.connect(sys.argv[1]);s.settimeout(0.3)
def h(c):
    s.send((c+"\n").encode());time.sleep(0.15);o=b''
    try:
        while True:o+=s.recv(65536)
    except Exception:pass
    return re.sub(r'\x1b\[[0-9;]*[A-Za-z]','',o.decode(errors='replace'))
h("")
c=collections.Counter()
for i in range(int(sys.argv[2]) if len(sys.argv)>2 else 30):
    m=re.search(r'NIP (\w+)\s+LR (\w+).*?MSR (\w+)',h("info registers"),re.S)
    if m:c[(m.group(1),m.group(2),m.group(3))]+=1
for k,v in c.most_common(12):print(v,*k)
