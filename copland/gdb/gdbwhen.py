#!/usr/bin/env python3
"""Stop at ADDR whenever register N is zero; print lr/back chain."""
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
bp = int(sys.argv[1], 16); reg = int(sys.argv[2]); want = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0
cmd(f'Z0,{bp:x},4'); hits = 0
while True:
    if hits:
        cmd(f'z0,{bp:x},4'); cmd('s'); cmd(f'Z0,{bp:x},4')
    send('c'); recv(); hits += 1
    regs = bytes.fromhex(cmd('g')); g = struct.unpack('>32I', regs[:128])
    lr = struct.unpack('>I', regs[128+12:128+16])[0]
    print(f'hit {hits}: lr={lr:08x} ' + ' '.join(f'r{i}={g[i]:08x}' for i in range(3,10)))
    if g[reg] == want:
        print(f'hit {hits}: lr={lr:08x} ' + ' '.join(f'r{i}={g[i]:08x}' for i in range(3,10)))
        sp = g[1]
        for _ in range(10):
            f = mem(sp, 12)
            if len(f) < 12: break
            back, _, sl = struct.unpack('>3I', f)
            print(f'  frame {sp:08x} lr {sl:08x}')
            if back <= sp: break
            sp = back
        break
cmd(f'z0,{bp:x},4'); send('c')
