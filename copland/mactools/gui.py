#!/usr/bin/env python3
"""Drive a QEMU guest through its HMP monitor socket.

usage: gui.py SOCK cmd [cmd...]
  shot NAME          screendump to NAME.png (next to the socket)
  home               park the cursor in the top-left corner
  at X Y             home, then walk to X,Y in 1-pixel steps
  move DX DY         walk relative in 1-pixel steps
  click | dclick     left button click / double click
  down | up          left button press / release
  drag X Y           press, walk to X,Y (relative from current), release
  key K              sendkey K (e.g. ret, meta_l-o, tab)
  type TEXT          type plain text ('_' = space)
  wait SECS
  hmp 'COMMAND'      raw monitor command, output printed
"""
import os, re, socket, subprocess, sys, time

sock_path = sys.argv[1]
s = socket.socket(socket.AF_UNIX)
s.connect(sock_path)
s.settimeout(0.05)
os.chdir(os.path.dirname(os.path.abspath(sock_path)))


def drain():
    out = b''
    try:
        while True:
            d = s.recv(65536)
            if not d:
                break
            out += d
    except socket.timeout:
        pass
    return out


def hmp(cmd, wait=0.0):
    s.send((cmd + '\n').encode())
    time.sleep(wait)
    return drain()


steps = 0


def mouse(dx, dy):
    global steps
    s.send(f'mouse_move {dx} {dy}\n'.encode())
    time.sleep(0.012)
    steps += 1
    if steps % 50 == 0:
        drain()


SCALE = float(os.environ.get('MOUSE_SCALE', '2.48'))


def walk(dx, dy):
    dx, dy = round(dx * SCALE), round(dy * SCALE)
    while dx or dy:
        sx = (dx > 0) - (dx < 0)
        sy = (dy > 0) - (dy < 0)
        mouse(sx, sy)
        dx -= sx
        dy -= sy


def pos():
    """Mac OS low-memory Mouse global (0x830): v, h."""
    drain()
    out = hmp('xp /2hd 0x830', 0.25).decode(errors='replace')
    m = re.search(r'00000830:\s+(-?\d+)\s+(-?\d+)', out)
    if not m:
        sys.exit('cannot read cursor position: ' + out)
    return int(m.group(2)), int(m.group(1))


def goto(x, y):
    for _ in range(12):
        cx, cy = pos()
        ex, ey = x - cx, y - cy
        if abs(ex) <= 1 and abs(ey) <= 1:
            return
        far = max(abs(ex), abs(ey)) > 40
        k = 3 if far else 1
        gain = 1.0 if far else SCALE
        nx = round(ex * (0.8 if far else 1) * gain / k)
        ny = round(ey * (0.8 if far else 1) * gain / k)
        nx = nx if nx else (1 if ex > 0 else -1 if ex < 0 else 0)
        ny = ny if ny else (1 if ey > 0 else -1 if ey < 0 else 0)
        while nx or ny:
            sx = (nx > 0) - (nx < 0)
            sy = (ny > 0) - (ny < 0)
            mouse(sx * k, sy * k)
            nx -= sx
            ny -= sy
        time.sleep(0.1)
    print(f'goto {x},{y}: ended at {pos()}', file=sys.stderr)


def button(state):
    hmp(f'mouse_button {state}', 0.08)


KEYS = {' ': 'spc', '.': 'dot', ',': 'comma', '-': 'minus', '/': 'slash',
        ':': 'shift-semicolon', '(': 'shift-9', ')': 'shift-0'}

time.sleep(0.2)
drain()
args = sys.argv[2:]
i = 0
while i < len(args):
    c = args[i]
    i += 1
    if c == 'shot':
        name = args[i]; i += 1
        hmp(f'screendump {name}.ppm', 1.0)
        subprocess.run(['sips', '-s', 'format', 'png', f'{name}.ppm', '--out',
                        f'{name}.png'], stdout=subprocess.DEVNULL)
        os.remove(f'{name}.ppm')
        print(os.path.abspath(f'{name}.png'))
    elif c == 'home':
        for _ in range(40):
            mouse(-60, -60)
        time.sleep(0.2)
    elif c == 'at':
        x, y = int(args[i]), int(args[i + 1]); i += 2
        goto(x, y)
    elif c == 'pos':
        print(pos())
    elif c == 'move':
        walk(int(args[i]), int(args[i + 1])); i += 2
    elif c == 'drag':
        x, y = int(args[i]), int(args[i + 1]); i += 2
        button(1); walk(x, y); time.sleep(0.2); button(0)
    elif c == 'click':
        button(1); button(0)
    elif c == 'dclick':
        button(1); button(0); button(1); button(0)
    elif c == 'down':
        button(1)
    elif c == 'up':
        button(0)
    elif c == 'key':
        hmp(f'sendkey {args[i]}', 0.15); i += 1
    elif c == 'type':
        for ch in args[i].replace('_', ' '):
            k = KEYS.get(ch)
            if k is None:
                k = ('shift-' + ch.lower()) if ch.isupper() else ch
            hmp(f'sendkey {k}', 0.06)
        i += 1
    elif c == 'wait':
        time.sleep(float(args[i])); i += 1
    elif c == 'hmp':
        out = hmp(args[i], 1.0).decode(errors='replace'); i += 1
        print(re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', out))
    else:
        sys.exit(f'unknown command {c}')
