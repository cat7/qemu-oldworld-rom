#!/usr/bin/env python3
"""Log exception-vector entries (default 0xc00 = sc) via QEMU's gdbstub.
usage: gdbsc.py N [VEC] -- prints srr0, lr, r0, r3-r6 per hit"""
import socket, struct, sys, time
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
def reg(n): return int(cmd(f'p{n:x}'), 16)
n = int(sys.argv[1]); vec = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0xc00
s.sendall(b'+'); send('\x03') if False else None
cmd('?')
cmd(f'Z0,{vec:x},4')
for i in range(n):
    send('c'); recv()
    regs = bytes.fromhex(cmd('g'))
    g = struct.unpack('>32I', regs[:128])
    pc, msr, cr, lr = struct.unpack('>4I', regs[(384 if len(regs) >= 400 else 128):][:16])
    # srr0 via monitor isn't available; the gdb ppc target has no srr0, so use lr of caller
    print(f'{time.time():.3f} pc={pc:08x} lr={lr:08x} r0={g[0]:08x} r3={g[3]:08x} r4={g[4]:08x} r5={g[5]:08x} r6={g[6]:08x} r1={g[1]:08x}')
    cmd(f'z0,{vec:x},4'); cmd('s'); cmd(f'Z0,{vec:x},4')
cmd(f'z0,{vec:x},4'); send('c')
