#!/usr/bin/env python3
"""Minimal GDB remote client for QEMU's gdbstub (ppc32): set breakpoints,
continue, and on each hit print registers and the Pascal/C string at r3.

usage: gdbcatch.py HOST:PORT ADDR[,ADDR...] [HITS] [--cont]
"""
import socket, struct, sys
sys.stdout.reconfigure(line_buffering=True)

host, port = sys.argv[1].split(':')
addrs = [int(a, 16) for a in sys.argv[2].split(',')]
hits = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 1
s = socket.create_connection((host, int(port)))
buf = b''


def send(pkt):
    data = pkt.encode()
    s.sendall(b'$' + data + b'#%02x' % (sum(data) & 0xff))
    recv_ack()


def recv_ack():
    global buf
    while not buf:
        buf += s.recv(4096)
    if buf[:1] == b'+':
        buf = buf[1:]


def recv():
    global buf
    while True:
        i = buf.find(b'$')
        j = buf.find(b'#', i)
        if i >= 0 and j >= 0 and len(buf) >= j + 3:
            pkt = buf[i + 1:j]
            buf = buf[j + 3:]
            s.sendall(b'+')
            return pkt.decode(errors='replace')
        buf += s.recv(65536)


def cmd(pkt):
    send(pkt)
    return recv()


def mem(addr, n):
    r = cmd(f'm{addr:x},{n:x}')
    return bytes.fromhex(r) if not r.startswith('E') else b''


s.sendall(b'+')
cmd('?')
for a in addrs:
    print('Z0', hex(a), cmd(f'Z0,{a:x},4'))
first = True
for _ in range(hits):
    if not first:
        # step over the breakpoint we are sitting on
        for a in addrs:
            cmd(f'z0,{a:x},4')
        cmd('s')
        for a in addrs:
            cmd(f'Z0,{a:x},4')
    first = False
    send('c')
    stop = recv()
    regs = bytes.fromhex(cmd('g'))
    gpr = struct.unpack('>32I', regs[:128])
    # after 32 FPRs (8 bytes each): pc, msr, cr, lr, ctr, xer
    o = 128 + 256 if len(regs) >= 128 + 256 + 24 else 128
    pc, msr, cr, lr, ctr, xer = struct.unpack('>6I', regs[o:o + 24])
    print(f'stop {stop} pc={pc:08x} lr={lr:08x} msr={msr:08x}')
    print(' '.join(f'r{i}={gpr[i]:08x}' for i in range(12)))
    for r in (3, 4, 5):
        b = mem(gpr[r], 128)
        if b:
            pas = b[1:1 + b[0]] if b[0] else b''
            cstr = b.split(b'\0')[0]
            print(f'  r{r} pascal={pas!r}')
            print(f'  r{r} cstr  ={cstr[:120]!r}')
    # walk back chain for callers
    sp = gpr[1]
    for _ in range(24):
        f = mem(sp, 12)
        if len(f) < 12:
            break
        back, _, savedlr = struct.unpack('>3I', f)
        print(f'  frame {sp:08x} lr {savedlr:08x}')
        if back <= sp:
            break
        sp = back
for a in addrs:
    cmd(f'z0,{a:x},4')
if '--cont' in sys.argv:
    send('c')
s.close()
