/*
 * The C state-machine and configuration calls the OT 1.2 controller
 * imports (OTSM..., OTCfig..., OTCreateStateMachine, OTCreateStream).
 * Copland has the same objects but exports only their C++ methods, so
 * these forward to the methods or read the fields directly.
 *
 * Included by inetshim.c; uses its dbg(), real() and log_ioctl().
 *
 * OTConfiguration (from Copland's methods and a live dump):
 *   +0 u16 child count, +4 parent, +8 child array, +0x2c port ref,
 *   +0x34 provider name, +0x58 byte "is a port"
 * Stream state machine: Copland's object uses +0 .. +0x3b (SendIoctl and
 * GetMessage keep the reply at +0x28 .. +0x38); the client data follows at
 * +0x40.  (It was +0x2c: the controller's data overlapped the reply fields.)
 *
 * Copland's CreateStreamStateMachine(buf, bufSize, size, ?, proc, ctx)
 * allocates the machine itself when proc is set (freed by Complete) and
 * otherwise builds it inside buf.  OT 1.2's controller passes the address of
 * a stack word as its first argument, never a buffer: a synchronous machine
 * was built over the caller's stack frames.  Synchronous machines get a
 * block of our own, freed when the machine completes.
 */
#define NCL "OTNativeClientLib"
#define NUL "OTNtvUtilLib"
#define FWD(lib, sym)                                                        \
    static Fn8 fn;                                                           \
    if (!fn)                                                                 \
        fn = (Fn8)real(lib, sym)

#define SM_HEADER 0x40
#define NSMBUF 16
static long sm_buf[NSMBUF], sm_of[NSMBUF];   /* our blocks, their machine */

static long x_OTSMSetState(long sm, long state)
{
    FWD(NCL, "SetState__14OTStateMachineDUi");
    return fn(sm, state, 0, 0, 0, 0, 0, 0);
}

/*
 * The controller is per process (mactools/buildpkg.py), but the interface it
 * configures lives in the kernel STREAMS and outlives the process.  A later
 * process's controller configures it again: ip answers the interface ioctl
 * (0x6b33) with -3236 and its routes (I_STR 0x6a0a) with -3216, which
 * would tear its whole configuration down.  They are there and usable: take
 * them as done.  Linking OT's name resolver (I_LINK of dnr) fails the same
 * way (-3221, it is linked already); the shim resolves names itself
 * (inetsvc.h), so that is no loss either.
 */
#define NSMCMD 8
static long sm_last[NSMCMD][2];   /* machine, last ioctl */

static void sm_note(long sm, long cmd)
{
    int i, k = 0;
    for (i = 0; i < NSMCMD; i++) {
        if (sm_last[i][0] == sm) { k = i; break; }
        if (!sm_last[i][0]) k = i;
    }
    sm_last[k][0] = sm;
    sm_last[k][1] = cmd;
}

static void sm_fix_result(long sm)
{
    int i;
    for (i = 0; i < NSMCMD; i++)
        if (sm_last[i][0] == sm) {
            long *res = (long *)(sm + 0x14);
            if ((sm_last[i][1] == 0x6b33 && *res == -3236) ||
                (sm_last[i][1] == 0x6a0a && *res == -3216) ||
                (sm_last[i][1] == 0x410c && *res == -3221)) {
                dbg("ctl  interface exists already: taken as configured", 0, *res);
                *res = 0;
            }
            sm_last[i][1] = 0;
        }
}

static long x_OTSMGetState(long sm)
{
    long r;
    FWD(NCL, "GetState__14OTStateMachineCDv");
    sm_fix_result(sm);
    r = fn(sm, 0, 0, 0, 0, 0, 0, 0) & 0xffff;
    dbg("ctl  state", 0, r);
    dbg("ctl    result", 0, *(long *)(sm + 0x14));
    return r;
}

/* strbuf: maxlen, len, buf */
static void log_strbuf(const char *what, long sb)
{
    long *b = (long *)sb;
    int q;
    if (!b) return;
    dbg(what, " len", b[1]);
    for (q = 0; q < 6 && q * 4 < b[1] && b[2]; q++)
        dbg(what, " word", ((long *)b[2])[q]);
}

static long x_OTSMPopCallback(long sm)
{
    FWD(NCL, "PopCallback__14OTStateMachineDv");
    return fn(sm, 0, 0, 0, 0, 0, 0, 0);
}

static long x_OTSMComplete(long sm)
{
    long r;
    int i;
    FWD(NCL, "Complete__14OTStateMachineDv");
    r = fn(sm, 0, 0, 0, 0, 0, 0, 0);
    for (i = 0; i < NSMBUF; i++)
        if (sm_of[i] == sm) {
            static Fn8 freemem;
            if (!freemem)
                freemem = (Fn8)real("OTClientUtilLib", "OTFreeMem");
            dbg("ctl  free sync state machine", 0, sm);
            if (freemem)
                freemem(sm_buf[i], 0, 0, 0, 0, 0, 0, 0);
            sm_of[i] = sm_buf[i] = 0;
        }
    return r;
}

static long x_OTSMReturnToCaller(long sm)
{
    FWD(NCL, "ReturnToCaller__20OTStreamStateMachineDv");
    return fn(sm, 0, 0, 0, 0, 0, 0, 0);
}

static long x_OTSMCallStateProc(long sm, long proc, long state)
{
    FWD(NCL, "CallStateProc__14OTStateMachineDPFP14OTStateMachine_vUs");
    return fn(sm, proc, state, 0, 0, 0, 0, 0);
}

static long x_OTSMGetClientData(long sm)
{
    return sm + SM_HEADER;
}

static long x_OTSMOpenStream(long sm, long name, long flags)
{
    long r;
    FWD(NCL, "OpenStream__20OTStreamStateMachineDPCc");
    dbg("ctl> OTSMOpenStream ", (const char *)name, flags);
    r = fn(sm, name, 0, 0, 0, 0, 0, 0);
    dbg("ctl< OTSMOpenStream", 0, r);
    return r;
}

static long x_OTSMCreateStream(long sm, long cfig, long flags)
{
    long r;
    FWD(NCL, "CreateStream__20OTStreamStateMachineDP15OTConfigurationUl");
    dbg("ctl> OTSMCreateStream ", (const char *)cfig + 0x34, flags);
    r = fn(sm, cfig, flags, 0, 0, 0, 0, 0);
    dbg("ctl< OTSMCreateStream", 0, r);
    return r;
}

static long x_OTSMIoctl(long sm, long strm, long cmd, long data)
{
    long r;
    FWD(NCL, "SendIoctl__20OTStreamStateMachineDP7TSTREAMUlPv");
    dbg("ctl> OTSMIoctl", 0, cmd);
    log_ioctl(cmd, data);
    sm_note(sm, cmd == 0x4108 && data ? *(long *)data : cmd);   /* I_STR: its command */
    r = fn(sm, strm, cmd, data, 0, 0, 0, 0);
    dbg("ctl< OTSMIoctl", 0, r);
    return r;
}

static long x_OTSMPutMessage(long sm, long strm, long ctl, long data, long flags)
{
    long r;
    FWD(NCL, "PutMessage__20OTStreamStateMachineFP7TSTREAMP6strbufT2Ul");
    dbg("ctl> OTSMPutMessage prev result", 0, *(long *)(sm + 0x14));
    log_strbuf("ctl>   ctl", ctl);
    log_strbuf("ctl>   data", data);
    r = fn(sm, strm, ctl, data, flags, 0, 0, 0);
    dbg("ctl< OTSMPutMessage", 0, r);
    return r;
}

static long x_OTSMGetMessage(long sm, long strm, long ctl, long data, long flagsp)
{
    long r;
    FWD(NCL, "GetMessage__20OTStreamStateMachineFP7TSTREAMP6strbufT2Ul");
    dbg("ctl> OTSMGetMessage prev result", 0, *(long *)(sm + 0x14));
    /* Copland's method takes the flags by value, OT 1.2 passes a pointer */
    r = fn(sm, strm, ctl, data, flagsp ? *(long *)flagsp : 0, 0, 0, 0);
    dbg("ctl< OTSMGetMessage", 0, r);
    dbg("ctl<   result", 0, *(long *)(sm + 0x14));
    log_strbuf("ctl<   ctl", ctl);
    log_strbuf("ctl<   data", data);
    return r;
}

static long x_OTCreateStateMachine(long buf, long bufSize, long structSize, long proc, long ctx)
{
    long r, mem = 0, size = structSize + SM_HEADER + 8 * 8;   /* 8 callback slots */
    int i = 0;
    FWD(NCL, "CreateStreamStateMachine");
    (void)buf; (void)bufSize;
    if (!proc) {
        static Fn8 allocmem;
        if (!allocmem)
            allocmem = (Fn8)real("OTClientUtilLib", "OTAllocMem");
        for (i = 0; i < NSMBUF && sm_buf[i]; i++)
            ;
        if (i == NSMBUF || !allocmem || !(mem = allocmem(size, 0, 0, 0, 0, 0, 0, 0)))
            return 0;
    }
    r = fn(mem, size, structSize + SM_HEADER, 0, proc, ctx, 0, 0);
    if (mem) {
        if (r) { sm_buf[i] = mem; sm_of[i] = r; }
        else {
            static Fn8 freemem;
            if (!freemem)
                freemem = (Fn8)real("OTClientUtilLib", "OTFreeMem");
            if (freemem) freemem(mem, 0, 0, 0, 0, 0, 0, 0);
        }
    }
    dbg("ctl< OTCreateStateMachine", 0, r);
    return r;
}

static long x_OTCreateStream(long cfig, long flags, long *errp)
{
    long strm = 0, e;
    FWD(NCL, "CreateStream__15TNativeProviderDP15OTConfigurationUlPFPvUllPv_vPv");
    dbg("ctl> OTCreateStream ", (const char *)cfig + 0x34, flags);
    e = fn(cfig, flags, 0, (long)&strm, 0, 0, 0, 0);
    if (errp)
        *errp = e;
    dbg("ctl< OTCreateStream err", 0, e);
    dbg("ctl< OTCreateStream stream", 0, strm);
    return strm;
}

static long x_OTNotifyUser(void)
{
    return 0;
}

static long x_OTCfigGetParent(char *c) { return *(long *)(c + 4); }
static long x_OTCfigGetPortRef(char *c) { return *(long *)(c + 0x2c); }
static long x_OTCfigGetProviderName(char *c) { return (long)(c + 0x34); }
static long x_OTCfigIsPort(char *c) { return *(unsigned char *)(c + 0x58); }
static long x_OTCfigNumberOfChildren(char *c) { return *(unsigned short *)c; }

static long x_OTCfigGetChild(char *c, unsigned long i)
{
    if (i >= *(unsigned short *)c)
        return 0;
    return (*(long **)(c + 8))[i];
}

static long x_OTCfigRemoveChild(char *c, unsigned long i)
{
    unsigned short n = *(unsigned short *)c;
    volatile long *kids = *(long **)(c + 8);
    long child;

    if (i >= n)
        return 0;
    child = kids[i];
    for (; i + 1 < n; i++)
        kids[i] = kids[i + 1];
    *(unsigned short *)c = n - 1;
    *(long *)((char *)child + 4) = 0;
    return child;
}

static long x_OTCfigPushParent(long c, long path, long errp)
{
    FWD(NUL, "PushParent__15OTConfigurationDPCcPl");
    return fn(c, path, errp, 0, 0, 0, 0, 0);
}

static long x_OTCfigPopChild(long c, long i)
{
    FWD(NUL, "PopChild__15OTConfigurationDUi");
    return fn(c, i, 0, 0, 0, 0, 0, 0);
}

static long x_OTCfigCloneConfiguration(long c)
{
    FWD(NUL, "Clone__15OTConfigurationDv");
    return fn(c, 0, 0, 0, 0, 0, 0, 0);
}

static long x_OTCfigDeleteConfiguration(long c)
{
    FWD("OTClientUtilLib", "OTDestroyConfiguration");
    return fn(c, 0, 0, 0, 0, 0, 0, 0);
}
