"""Find (and with --fix, repair) catalog records written by hfsutils that
Copland's HFS rejects: nonzero filStBlk/filRStBlk and key lengths that
include the pad byte."""
import struct, sys
img, start = sys.argv[1], int(sys.argv[2]); fix = '--fix' in sys.argv
f = open(img, 'r+b' if fix else 'rb'); base = start * 512
def rd(o, n): f.seek(base + o); return f.read(n)
def wr(o, d): f.seek(base + o); f.write(d)
mdb = rd(1024, 512)
alblksiz = struct.unpack('>I', mdb[0x14:0x18])[0]; alblst = struct.unpack('>H', mdb[0x1C:0x1E])[0]
ext = struct.unpack('>6H', mdb[0x96:0xA2])
stblk = keypad = 0; names = set()
for i in (0, 2, 4):
    sb, cnt = ext[i], ext[i+1]
    for blk in range(sb, sb + cnt):
        for k in range(alblksiz // 512):
            off = alblst * 512 + blk * alblksiz + k * 512
            node = bytearray(rd(off, 512)); dirty = False
            if node[8] != 0xFF: continue
            for r in range(struct.unpack('>H', node[10:12])[0]):
                ro = struct.unpack('>H', node[510-2*r:512-2*r])[0]
                kl = node[ro]; nl = node[ro + 6]
                do = ro + kl + 1; do += do & 1
                t = node[do]
                nm = bytes(node[ro+7:ro+7+nl]).decode('mac_roman')
                if t in (1, 2) and kl == 7 + nl and (nl & 1) == 0:
                    keypad += 1; names.add(nm)
                    pass  # Apple pads too (root "untitled"): leave
                if t == 2 and (node[do+24:do+26] != b'\0\0' or node[do+34:do+36] != b'\0\0'):
                    stblk += 1; names.add(nm)
                    if fix: node[do+24:do+26] = node[do+34:do+36] = b'\0\0'; dirty = True
            if dirty: wr(off, bytes(node))
print(img.split('/')[-1], 'start-block fields:', stblk, 'padded keys:', keypad, '(fixed)' if fix else '')
print('  ', sorted(names)[:30])
