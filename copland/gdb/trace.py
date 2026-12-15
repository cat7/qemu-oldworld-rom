# gdb: log calls to some OT functions (args, caller) and their return values
import gdb
LOG = open('/Volumes/Macdata/qemu/copland/install-test/net/gdbtrace.log', 'a', buffering=1)
FUNCS = {0x6978621c: 'OTCreateConfiguration', 0x69786794: 'InitOpenTransportPriv',
         0x6978d6b4: 'OTOpenEndpointPriv', 0x6978dc04: 'OTAsyncOpenEndpointPriv'}

def reg(n):
    return int(gdb.parse_and_eval('$' + n)) & 0xffffffff

def cstr(a, n=40):
    try:
        m = gdb.selected_inferior().read_memory(a, n).tobytes()
        return m.split(b'\0')[0].decode('latin-1')
    except Exception:
        return '?'

class Ret(gdb.Breakpoint):
    def __init__(self, addr, name):
        super().__init__('*%#x' % addr, internal=True, temporary=True)
        self.name = name
    def stop(self):
        LOG.write('  %s returns r3=%#x\n' % (self.name, reg('r3')))
        return False

class Call(gdb.Breakpoint):
    def __init__(self, addr, name):
        super().__init__('*%#x' % addr)
        self.name = name
    def stop(self):
        r3, r4, r5, lr = reg('r3'), reg('r4'), reg('r5'), reg('lr')
        LOG.write('%s r3=%#x "%s" r4=%#x r5=%#x lr=%#x\n' % (self.name, r3, cstr(r3), r4, r5, lr))
        Ret(lr, self.name)
        return False

for a, n in FUNCS.items():
    Call(a, n)
LOG.write('--- attached\n')

def run_forever():
    while True:
        try:
            gdb.execute('continue')
        except gdb.error as e:
            LOG.write('gdb: %s\n' % e)
            break
        try:
            pc = reg('pc')
        except Exception:
            break
        LOG.write('stray stop at pc=%#x, continuing\n' % pc)
