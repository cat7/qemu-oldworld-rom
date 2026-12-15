#!/usr/bin/env python3
"""Stop at ADDR on hit N, then run monitor commands while stopped.
usage: gdbstopmon.py ADDR N 'monitor cmd' ['monitor cmd'...]"""
import socket, struct, sys, time, re
sys.stdout.reconfigure(line_buffering=True)
s = socket.create_connection(('127.0.0.1', 1234)); buf = b''
def send(p):
    d = p.encode(); s.sendall(b'$' + d + b'#%02x' % (sum(d) & 0xff))
def recv():
    global buf
    while True:
        i = buf.find(b'$'); j = buf.find(b'#', i)
        if i >= 0 and j >= 0 and len(buf) >= j + 3:
            p = buf[i+1:j]; buf = buf[j+3:]; s.sendall(b'+'); return p.decode()
        buf += s.recv(65536)
def cmd(p): send(p); return recv()
m = socket.socket(socket.AF_UNIX); m.connect('mon.sock'); m.settimeout(0.4)
def mon(c):
    m.send((c + '\n').encode()); time.sleep(0.4); o = b''
    try:
        while True: o += m.recv(1 << 20)
    except Exception: pass
    return re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', o.decode(errors='replace')).split('\n', 1)[-1]
mon('')
s.sendall(b'+'); cmd('?')
bp = int(sys.argv[1], 16); n = int(sys.argv[2])
cmd(f'Z0,{bp:x},4')
for k in range(n):
    if k:
        cmd(f'z0,{bp:x},4'); cmd('s'); cmd(f'Z0,{bp:x},4')
    send('c'); recv()
for c in sys.argv[3:]:
    print('>>', c); print(mon(c))
cmd(f'z0,{bp:x},4'); send('c')
