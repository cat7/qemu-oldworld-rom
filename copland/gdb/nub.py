import gdb
LOG = open('/Volumes/Macdata/qemu/copland/install-test/net/gdbtrace.log', 'a', buffering=1)
def reg(n): return int(gdb.parse_and_eval('$' + n)) & 0xffffffff
def rd(a):
    return int.from_bytes(gdb.selected_inferior().read_memory(a, 4).tobytes(), 'big')
class Nub(gdb.Breakpoint):
    def stop(self):
        LOG.write('nub loop entered\n')
        for n in ['pc','lr','r1','r3','r4','r5','r31','srr0','srr1','dar','dsisr']:
            try: LOG.write(' %s=%#x' % (n, reg(n)))
            except Exception: pass
        LOG.write('\nstack:')
        sp = reg('r1')
        for i in range(40):
            try:
                lr = rd(sp + 8); LOG.write(' %#x' % lr); nsp = rd(sp)
            except Exception: break
            if nsp <= sp or nsp - sp > 0x10000: break
            sp = nsp
        LOG.write('\nwords at r1:')
        sp = reg('r1')
        for i in range(64):
            try: LOG.write(' %08x' % rd(sp + 4 * i))
            except Exception: break
        LOG.write('\n')
        return True
Nub('*0xc0055bd8')
LOG.write('--- nub watch attached\n')
while True:
    try:
        gdb.execute('continue')
    except gdb.error as e:
        LOG.write('gdb: %s\n' % e); break
    pc = reg('pc')
    if pc == 0xc0055bd8:
        break
    LOG.write('stray stop at %#x\n' % pc)
