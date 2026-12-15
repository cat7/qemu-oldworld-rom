#!/usr/bin/env python3
"""Break at CheckForIOInitCompletion and dump the DFM family tables."""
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
def rd(a, n): return struct.unpack('>%dI' % n, bytes.fromhex(cmd(f'm{a:x},{4*n:x}')))
def ost(v):
    b = v.to_bytes(4, 'big')
    return b.decode('latin-1') if all(32 <= c < 127 for c in b) else hex(v)
s.sendall(b'+'); cmd('?')
bp = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0xc011c418
print(cmd(f'Z0,{bp:x},4'))
send('c'); print(recv())
regs = bytes.fromhex(cmd('g')); r2 = struct.unpack('>I', regs[8:12])[0]
print('r2', hex(r2))
cnt = rd(rd(r2 - 4, 1)[0], 1)[0]
t1 = rd(rd(r2 - 0x18, 1)[0], 1)[0]
t2 = rd(r2 + 0xce4, 1)[0]
print('count', cnt, 't1', hex(t1), 't2', hex(t2))
for i in range(min(cnt, 60)):
    e1 = rd(t1 + i * 12, 3); e2 = rd(t2 + i * 12, 3)
    print(i, [ost(x) for x in e1], 'req', (e1[2] >> 24) & 0xff, '| done', [hex(x) for x in e2])
cmd(f'z0,{bp:x},4'); send('c')
