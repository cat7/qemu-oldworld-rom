#!/usr/bin/env python3
"""Back-chain walk from current r1 via the monitor. usage: bt.py SOCK"""
import socket,sys,time,re
s=socket.socket(socket.AF_UNIX);s.connect(sys.argv[1]);s.settimeout(0.3)
def h(c):
    s.send((c+"\n").encode());time.sleep(0.2);o=b''
    try:
        while True:o+=s.recv(65536)
    except Exception:pass
    return re.sub(r'\x1b\[[0-9;]*[A-Za-z]','',o.decode(errors='replace')).split('\n',1)[-1]
h("")
regs=h("info registers")
fp=int(re.search(r'GPR00 \w+ (\w+)',regs).group(1),16)
print('NIP',re.search(r'NIP (\w+)',regs).group(1),'SRR0',re.search(r'SRR0 (\w+)',regs).group(1),'DAR',re.search(r'DAR (\w+)',regs).group(1),'DSISR',re.search(r'DSISR (\w+)',regs).group(1))
for i in range(20):
    m=re.findall(r'0x([0-9a-f]{8})',h(f"x /3wx {fp:#x}"))
    if len(m)<3:break
    back,cr,lr=[int(x,16) for x in m[:3]]
    print(f"{fp:#x} lr {lr:#x}")
    if back==0 or back<=fp:break
    fp=back
