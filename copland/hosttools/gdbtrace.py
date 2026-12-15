#!/usr/bin/env python3
"""Break at ADDR when reg R == VAL, then single-step until pc == entry lr,
logging pc and when any GPR first holds MARK. usage: ADDR R VAL MARK MAXSTEPS"""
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
def regs():
    r = bytes.fromhex(cmd('g')); g = struct.unpack('>32I', r[:128])
    pc, msr, cr, lr = struct.unpack('>4I', r[128:144]); return g, pc, lr
s.sendall(b'+'); cmd('?')
bp, R, VAL, MARK, MAX = int(sys.argv[1],16), int(sys.argv[2]), int(sys.argv[3],16), int(sys.argv[4],16), int(sys.argv[5])
cmd(f'Z0,{bp:x},4'); first = True
while True:
    if not first:
        cmd(f'z0,{bp:x},4'); cmd('s'); cmd(f'Z0,{bp:x},4')
    first = False
    send('c'); recv(); g, pc, lr = regs()
    if g[R] == VAL: break
cmd(f'z0,{bp:x},4')
ret = lr; print(f'start pc={pc:08x} lr={lr:08x}')
trace = []; seen = False
for n in range(MAX):
    cmd('s'); g, pc, lr = regs()
    trace.append(pc)
    if not seen and MARK in g:
        seen = True; print(f'step {n}: pc={pc:08x} first holds mark in r{g.index(MARK)}; last pcs:', ' '.join(f'{p:08x}' for p in trace[-12:]))
    if pc == ret:
        print(f'returned after {n} steps r3={g[3]:08x}'); break
send('c')
