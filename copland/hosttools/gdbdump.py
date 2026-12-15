#!/usr/bin/env python3
"""Break at ADDR (hex) on the Nth hit, dump regs and memory at r3/r4/r5.
usage: gdbdump.py ADDR [NTH] [BYTES]"""
import socket, struct, sys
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
def mem(a, n):
    r = cmd(f'm{a:x},{n:x}'); return bytes.fromhex(r) if not r.startswith('E') else b''
s.sendall(b'+'); cmd('?')
bp = int(sys.argv[1], 16); nth = int(sys.argv[2]) if len(sys.argv) > 2 else 1
nb = int(sys.argv[3]) if len(sys.argv) > 3 else 96
cmd(f'Z0,{bp:x},4')
for k in range(nth):
    if k:
        cmd(f'z0,{bp:x},4'); cmd('s'); cmd(f'Z0,{bp:x},4')
    send('c'); stop = recv()
    regs = bytes.fromhex(cmd('g')); g = struct.unpack('>32I', regs[:128])
    print(f'hit {k+1}: lr={struct.unpack(">I", regs[128+12:128+16])[0]:08x} r3={g[3]:08x} r4={g[4]:08x} r5={g[5]:08x}')
    if True:
        for r in (3, 4):
            d = mem(g[r], nb)
            print(f' r{r}:', ' '.join(d[i:i+4].hex() for i in range(0, len(d), 4)))
cmd(f'z0,{bp:x},4'); send('c')
