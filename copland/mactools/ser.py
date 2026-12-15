#!/usr/bin/env python3
"""Log a QEMU unix-socket serial port to a file; send lines from a fifo.
usage: ser.py SOCK LOG FIFO"""
import os, select, socket, sys, time
sock, log, fifo = sys.argv[1:4]
for _ in range(100):
    try:
        s = socket.socket(socket.AF_UNIX); s.connect(sock); break
    except OSError:
        time.sleep(0.1)
if not os.path.exists(fifo):
    os.mkfifo(fifo)
fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
out = open(log, 'ab', buffering=0)
while True:
    r, _, _ = select.select([s, fd], [], [], 1)
    if s in r:
        d = s.recv(4096)
        if not d:
            break
        out.write(d)
    if fd in r:
        d = os.read(fd, 4096)
        if d:
            for ch in d:          # slow typing: OF polls the SCC
                s.send(bytes([ch])); time.sleep(0.01)
        else:
            os.close(fd); fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
