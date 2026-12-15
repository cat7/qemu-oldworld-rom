/*
 * Internet services (the DNR) for Copland.
 *
 * In OT 1.x the services object is created by OT's core from a class in
 * the 68k/ASLM "Open Tpt Internet Library"; Copland has neither ASLM nor
 * that class, and the OT 1.2 client crashes calling through the client
 * context Copland does not fill in.  So the shim provides the services
 * Netscape uses itself: the InternetServicesRef is a real Copland UDP
 * endpoint (so OTInstallNotifier, OTSetAsynchronous and OTCloseProvider
 * work on it unchanged), and OTInetStringToAddress asks the name server
 * over that endpoint.
 *
 * Included by inetshim.c; uses its dbg(), real() and Fn8.
 */
#define OTCL "OTClientLiX"   /* the original: src/otclient.c would wrap our notifiers again */

#define NAMESERVER 0x0a000203UL  /* 10.0.2.3: QEMU user networking, if prefs have none */

static unsigned long be32(const unsigned char *p)
{
    return ((unsigned long)p[0] << 24) | ((unsigned long)p[1] << 16) |
           ((unsigned long)p[2] << 8) | p[3];
}

/*
 * First name server in "Preferences:TCP/IP Preferences" ('idns' 128:
 * count.w, server.l * count).  The resource fork is parsed directly instead
 * of through the Resource Manager, so the calling application's resource
 * chain is left alone.  Read once; settings change at restart.
 */
static unsigned long name_server(void)
{
    static unsigned long cached;
    static unsigned char map[4096];
    unsigned char hdr[16], d[6];
    unsigned long doff, moff, mlen, off;
    short vref, ref;
    long dir, n;
    FSSpec spec;
    int t, nt, k;

    if (cached)
        return cached;
    cached = NAMESERVER;
    if (FindFolder(kOnSystemDisk, kPreferencesFolderType, kDontCreateFolder, &vref, &dir) ||
        FSMakeFSSpec(vref, dir, (const unsigned char *)"\pTCP/IP Preferences", &spec) ||
        FSpOpenRF(&spec, fsRdPerm, &ref))
        return cached;
    n = 16;
    if (FSRead(ref, &n, hdr) || n != 16)
        goto out;
    doff = be32(hdr);
    moff = be32(hdr + 4);
    mlen = be32(hdr + 12);
    if (mlen < 30 || mlen > sizeof map)
        goto out;
    n = mlen;
    if (SetFPos(ref, fsFromStart, moff) || FSRead(ref, &n, map) || n != (long)mlen)
        goto out;
    off = (map[24] << 8) | map[25];                 /* type list */
    if (off + 2 > mlen)
        goto out;
    nt = ((map[off] << 8) | map[off + 1]) + 1;
    for (t = 0; t < nt && off + 10 + 8 * t <= mlen; t++) {
        const unsigned char *e = map + off + 2 + 8 * t;
        int cnt = ((e[4] << 8) | e[5]) + 1;
        unsigned long refs = off + ((e[6] << 8) | e[7]);
        if (be32(e) != 'idns')
            continue;
        for (k = 0; k < cnt && refs + 12 * k + 8 <= mlen; k++) {
            const unsigned char *r = map + refs + 12 * k;
            if (((r[0] << 8) | r[1]) != 128)
                continue;
            n = 6;
            if (SetFPos(ref, fsFromStart, doff + (be32(r + 4) & 0xffffff) + 4) ||
                FSRead(ref, &n, d) || n != 6)
                goto out;
            if (((d[0] << 8) | d[1]) && be32(d + 2))
                cached = be32(d + 2);
            goto out;
        }
    }
out:
    FSClose(ref);
    dbg("inet: name server", 0, cached);
    return cached;
}
#define kMaxHostAddrs 10
#define T_DNRSTRINGTOADDRCOMPLETE 0x10000001UL
#define kOTNoDataErr (-3162)
#define T_UNBND 1
#define kOTBadNameErr (-3149)

typedef struct {           /* TNetbuf */
    unsigned long maxlen;
    unsigned long len;
    unsigned char *buf;
} SNetbuf;

typedef struct {
    SNetbuf addr, opt, udata;
} SUnitData;

typedef struct {
    unsigned short family, port;
    unsigned long host;
    unsigned char unused[8];
} SInetAddress;

typedef struct {
    char name[256];
    unsigned long addrs[kMaxHostAddrs];
} SInetHostInfo;

extern unsigned long TickCount(void);

#define OTFN(var, lib, sym)                                                  \
    static Fn8 var;                                                          \
    if (!var)                                                                \
        var = (Fn8)real(lib, sym)


long OTOpenInternetServicesPriv(long cfig, long oflag, long *errp, long ctx)
{
    long ep, cf, err = 0;
    OTFN(create, "OTClientUtilLib", "OTCreateConfiguration");
    OTFN(open, OTCL, "OTOpenEndpoint");

    (void)ctx;
    dbg("inet: OTOpenInternetServicesPriv cfig", 0, cfig);
    if (cfig != -3 && cfig != 0) {
        OTFN(destroy, "OTClientUtilLib", "OTDestroyConfiguration");
        destroy(cfig, 0, 0, 0, 0, 0, 0, 0);
    }
    cf = create((long)"udp", 0, 0, 0, 0, 0, 0, 0);
    ep = open(cf, oflag, 0, (long)&err, 0, 0, 0, 0);
    if (errp)
        *errp = err;
    dbg("inet: services endpoint", 0, ep);
    dbg("inet: services err", 0, err);
    return ep;
}

/*
 * Async open (IE 4.01's Internet Library uses it):
 * OTAsyncOpenInternetServicesPriv(cfig, oflag, notifier, contextPtr, clientCtx).
 * Open synchronously as above, then hook up the client's notifier, make the
 * provider asynchronous and report T_OPENCOMPLETE with the ref as cookie.
 */
#define T_OPENCOMPLETE 0x20000007UL   /* T_BINDCOMPLETE is 0x20000001 */

/* Notifiers given to the async open, by services ref.  OT's internal
 * TNativeProvider::Notify does not reach them on these endpoints, so the
 * shim calls them itself (a PPC ProcPtr is a TVector: callable from C). */
typedef void (*NotifyProc)(long ctx, unsigned long code, long result, long cookie);
static struct { long ep; NotifyProc proc; long ctx; } svc_notify[32];
static int svc_notify_next;     /* refs are never unregistered (OTCloseProvider
                                    * is not ours): reuse slots round-robin */

/* Completions must arrive after the async call has returned (IE stores the
 * call's return value into the same status field its notifier sets), so they
 * are queued and delivered from an OT timer task a few ms later, the way a
 * real name server reply would arrive.  (An OT system task is no good:
 * Copland's OTScheduleSystemTask often runs the task at once, inside the
 * async call, and IE then waits for ever after the name lookup.)
 * in_call guards against delivery while a shim async call is still running. */
static struct { NotifyProc proc; long ctx; unsigned long code; long result, cookie; } pend[8];
static long pend_task, pend_timer;
static volatile int in_call;
#define PEND_DELAY_MS 5

/* Deliver oldest first, and keep going until the queue is empty: a notifier
 * often starts the next async call at once (open -> name lookup), whose
 * completion is queued while this task runs.  Scheduling the task again
 * from inside it may be ignored, so a single pass could strand that event
 * and leave the client waiting for ever. */
static unsigned long pend_seq[8], pend_next;

static void pend_kick(void);

static void pend_drain(void *arg)
{
    (void)arg;
    if (in_call) {          /* inside an async call: try again later */
        dbg("inet: delivery postponed", 0, in_call);
        if (pend_timer)     /* the system task may run at once: no loop */
            pend_kick();
        return;
    }
    for (;;) {
        int i, k = -1;
        NotifyProc p;
        long ctx, result, cookie;
        unsigned long code;
        for (i = 0; i < 8; i++)
            if (pend[i].proc && (k < 0 || pend_seq[i] < pend_seq[k]))
                k = i;
        if (k < 0)
            break;
        p = pend[k].proc;
        ctx = pend[k].ctx; code = pend[k].code;
        result = pend[k].result; cookie = pend[k].cookie;
        pend[k].proc = 0;
        dbg("inet: deliver event", 0, code);
        p(ctx, code, result, cookie);
    }
}

/* the timer fires after the call has returned; it schedules the system task,
 * which delivers in the application's own context (an OT call made from a
 * notifier running in the timer task never completes on Copland) */
static void pend_timer_fired(void *arg)
{
    OTFN(sched, "OTUtilityLib", "OTScheduleSystemTask");
    (void)arg;
    if (pend_task)
        sched(pend_task, 0, 0, 0, 0, 0, 0, 0);
    else
        pend_drain(0);
}

/* start (or restart) delivery of the queue */
static void pend_kick(void)
{
    OTFN(tcreate, "OTNtvUtilLib", "OTCreateTimerTask");
    OTFN(tsched, "OTNtvUtilLib", "OTScheduleTimerTask");
    OTFN(create, "OTUtilityLib", "OTCreateSystemTask");
    OTFN(sched, "OTUtilityLib", "OTScheduleSystemTask");

    if (!pend_task)
        pend_task = create((long)pend_drain, 0, 0, 0, 0, 0, 0, 0);
    if (!pend_timer && tcreate)
        pend_timer = tcreate((long)pend_timer_fired, 0, 0, 0, 0, 0, 0, 0);
    if (pend_timer) {
        long ok = tsched(pend_timer, PEND_DELAY_MS, 0, 0, 0, 0, 0, 0) & 0xff;
        dbg("inet: timer scheduled", 0, ok);
        return;
    }
    if (!pend_task)
        pend_task = create((long)pend_drain, 0, 0, 0, 0, 0, 0, 0);
    dbg("inet: no timer, system task", 0, pend_task);
    if (pend_task)
        sched(pend_task, 0, 0, 0, 0, 0, 0, 0);
}

static void pend_post(NotifyProc proc, long ctx, unsigned long code, long result, long cookie)
{
    int i;

    for (i = 0; i < 8; i++)
        if (!pend[i].proc) {
            pend[i].ctx = ctx; pend[i].code = code;
            pend[i].result = result; pend[i].cookie = cookie;
            pend_seq[i] = ++pend_next;
            pend[i].proc = proc;
            break;
        }
    if (i == 8) {
        dbg("inet: event queue full, deliver now", 0, code);
        proc(ctx, code, result, cookie);
        return;
    }
    dbg("inet: event queued", 0, code);
    if (!in_call)           /* else the call starts the timer as it returns */
        pend_kick();
}

static void call_done(void)
{
    int i;
    if (--in_call)
        return;
    for (i = 0; i < 8; i++)
        if (pend[i].proc) {
            pend_kick();
            return;
        }
}

static int svc_notify_find(long ep)
{
    int i;
    for (i = 0; i < 32; i++)
        if (svc_notify[i].ep == ep && svc_notify[i].proc)
            return i;
    return -1;
}

/* The services ref is a UDP endpoint the shim uses for its own name
 * queries; its endpoint events (T_DATA of a reply, bind completions) are not
 * the client's business.  Pass on only provider events (close, idle ...). */
static void svc_filter(long slot, unsigned long code, long result, long cookie)
{
    long i = slot - 1;
    if (i < 0 || i >= 32 || !svc_notify[i].proc)
        return;
    if (code < 0x10000 || (code & 0xff000000UL) == 0x20000000UL) {
        dbg("inet: endpoint event not passed on", 0, code);
        return;
    }
    svc_notify[i].proc(svc_notify[i].ctx, code, result, cookie);
}

static long async_open(long cfig, long oflag, long proc, long cptr, long ctx)
{
    long ep, err = 0;
    OTFN(install, OTCL, "OTInstallNotifier");
    OTFN(setAsync, OTCL, "OTSetAsynchronous");
    OTFN(notify, NCL, "Notify__15TNativeProviderDUllPv");

    dbg("inet: OTAsyncOpenInternetServicesPriv proc", 0, proc);
    ep = OTOpenInternetServicesPriv(cfig, oflag, &err, ctx);
    if (err || !ep)
        return err ? err : -3211;
    {
        int i = svc_notify_find(ep);
        if (i < 0) {
            /* a full table overwrites the oldest entry, whose ref is
             * almost certainly closed by now */
            i = svc_notify_next;
            svc_notify_next = (svc_notify_next + 1) % 32;
        }
        svc_notify[i].ep = ep;
        svc_notify[i].proc = (NotifyProc)proc;
        svc_notify[i].ctx = cptr;
        err = install(ep, proc ? (long)svc_filter : 0, i + 1, 0, 0, 0, 0, 0);
        dbg("inet:   notifier installed", 0, err);
    }
    setAsync(ep, 0, 0, 0, 0, 0, 0, 0);
    (void)notify;
    if (proc)
        pend_post((NotifyProc)proc, cptr, T_OPENCOMPLETE, 0, ep);
    return 0;
}

static int parse_quad(const char *s, unsigned long *out)
{
    unsigned long a = 0, part;
    int n, i = 0;

    for (n = 0; n < 4; n++) {
        if (s[i] < '0' || s[i] > '9')
            return 0;
        for (part = 0; s[i] >= '0' && s[i] <= '9'; i++)
            part = part * 10 + (s[i] - '0');
        if (part > 255)
            return 0;
        a = a << 8 | part;
        if (n < 3 && s[i++] != '.')
            return 0;
    }
    if (s[i] && !(s[i] == '.' && !s[i + 1]))
        return 0;
    *out = a;
    return 1;
}

static int dns_query(unsigned char *q, const char *name, unsigned short id)
{
    int i = 12, len;
    const char *p = name;

    for (len = 0; len < 12; len++)
        q[len] = 0;
    q[0] = id >> 8;
    q[1] = id;
    q[2] = 0x01;              /* recursion desired */
    q[5] = 1;                 /* one question */
    while (*p && i < 400) {
        int lab = i++, n = 0;
        while (*p && *p != '.')
            q[i++] = *p++, n++;
        q[lab] = n;
        if (*p == '.')
            p++;
    }
    q[i++] = 0;
    q[i++] = 0; q[i++] = 1;   /* type A */
    q[i++] = 0; q[i++] = 1;   /* class IN */
    return i;
}

static int dns_skipname(const unsigned char *r, int i, int n)
{
    while (i < n) {
        if ((r[i] & 0xc0) == 0xc0)
            return i + 2;
        if (!r[i])
            return i + 1;
        i += r[i] + 1;
    }
    return n;
}

/* returns the number of addresses found */
static int dns_parse(const unsigned char *r, int n, unsigned short id, unsigned long *addrs)
{
    int qd, an, i = 12, k = 0;

    if (n < 12 || ((r[0] << 8) | r[1]) != id || (r[3] & 0x0f))
        return 0;
    qd = (r[4] << 8) | r[5];
    an = (r[6] << 8) | r[7];
    while (qd--)
        i = dns_skipname(r, i, n) + 4;
    while (an-- && i + 10 <= n && k < kMaxHostAddrs) {
        int type, len;
        i = dns_skipname(r, i, n);
        if (i + 10 > n)
            break;
        type = (r[i] << 8) | r[i + 1];
        len = (r[i + 8] << 8) | r[i + 9];
        i += 10;
        if (type == 1 && len == 4 && i + 4 <= n)
            addrs[k++] = (unsigned long)r[i] << 24 | r[i + 1] << 16 | r[i + 2] << 8 | r[i + 3];
        i += len;
    }
    return k;
}

static long dns_lookup(long ep, const char *name, unsigned long *addrs)
{
    static unsigned short nextid = 0x4f54;
    unsigned char q[512], r[512];
    SInetAddress to, from;
    SUnitData sd, rd;
    unsigned long start, sent;
    long e, flags, wasSync, wasBlock;
    int qlen, tries = 0, found = 0;
    unsigned short id = nextid++;
    OTFN(bind, OTCL, "OTBind");
    OTFN(getState, OTCL, "OTGetEndpointState");
    OTFN(isSync, OTCL, "OTIsSynchronous");
    OTFN(isBlock, OTCL, "OTIsBlocking");
    OTFN(setSync, OTCL, "OTSetSynchronous");
    OTFN(setAsync, OTCL, "OTSetAsynchronous");
    OTFN(setNonBlock, OTCL, "OTSetNonBlocking");
    OTFN(setBlock, OTCL, "OTSetBlocking");
    OTFN(snd, OTCL, "OTSndUData");
    OTFN(rcv, OTCL, "OTRcvUData");
    OTFN(idle, OTCL, "OTIdle");

    wasSync = isSync(ep, 0, 0, 0, 0, 0, 0, 0) & 0xff;
    wasBlock = isBlock(ep, 0, 0, 0, 0, 0, 0, 0) & 0xff;
    setSync(ep, 0, 0, 0, 0, 0, 0, 0);
    setNonBlock(ep, 0, 0, 0, 0, 0, 0, 0);
    /* bind on first use; ask the endpoint rather than remembering refs,
     * since a new ref can reuse the address of a closed one */
    if (getState(ep, 0, 0, 0, 0, 0, 0, 0) == T_UNBND) {
        e = bind(ep, 0, 0, 0, 0, 0, 0, 0);
        dbg("inet: bind", 0, e);
    }
    qlen = dns_query(q, name, id);
    to.family = 2;
    to.port = 53;
    to.host = name_server();
    sd.addr.buf = (unsigned char *)&to; sd.addr.len = sd.addr.maxlen = 16;
    sd.opt.buf = 0; sd.opt.len = sd.opt.maxlen = 0;
    sd.udata.buf = q; sd.udata.len = sd.udata.maxlen = qlen;

    start = sent = 0;
    e = kOTBadNameErr;
    while (tries < 3) {
        unsigned long now = TickCount();
        if (!sent || now - sent > 120) {
            if (tries++ >= 3)
                break;
            e = snd(ep, (long)&sd, 0, 0, 0, 0, 0, 0);
            dbg("inet: DNS query sent", 0, e);
            sent = now;
            if (!start)
                start = now;
        }
        rd.addr.buf = (unsigned char *)&from; rd.addr.maxlen = 16; rd.addr.len = 0;
        rd.opt.buf = 0; rd.opt.maxlen = rd.opt.len = 0;
        rd.udata.buf = r; rd.udata.maxlen = sizeof(r); rd.udata.len = 0;
        flags = 0;
        e = rcv(ep, (long)&rd, (long)&flags, 0, 0, 0, 0, 0);
        if (e == 0) {
            found = dns_parse(r, rd.udata.len, id, addrs);
            dbg("inet: DNS reply addresses", 0, found);
            if (found)
                break;
            if (rd.udata.len >= 4 && (r[3] & 0x0f))
                break;      /* name error */
        } else if (e != kOTNoDataErr) {
            dbg("inet: OTRcvUData", 0, e);
        }
        idle(0, 0, 0, 0, 0, 0, 0, 0);
    }
    if (wasBlock)
        setBlock(ep, 0, 0, 0, 0, 0, 0, 0);
    if (!wasSync)
        setAsync(ep, 0, 0, 0, 0, 0, 0, 0);
    return found ? 0 : kOTBadNameErr;
}

static long string_to_address(long ref, char *name, SInetHostInfo *hi)
{
    long e = 0;
    int i;
    char copy[256];
    OTFN(isSync, OTCL, "OTIsSynchronous");

    dbg("inet: OTInetStringToAddress ", name, ref);
    /* the name may be the hostInfo's own name field: copy it first */
    for (i = 0; i < 255 && name[i]; i++)
        copy[i] = name[i];
    copy[i] = 0;
    for (i = 0; i < 256; i++)
        hi->name[i] = 0;
    for (i = 0; i < kMaxHostAddrs; i++)
        hi->addrs[i] = 0;
    for (i = 0; i < 255 && copy[i]; i++)
        hi->name[i] = copy[i];
    if (i && hi->name[i - 1] == '.')
        hi->name[i - 1] = 0;
    if (!parse_quad(hi->name, &hi->addrs[0]))
        e = dns_lookup(ref, hi->name, hi->addrs);
    dbg("inet:   address", 0, hi->addrs[0]);
    dbg("inet:   result", 0, e);
    if (!(isSync(ref, 0, 0, 0, 0, 0, 0, 0) & 0xff)) {
        /* async: report through the client's notifier */
        int k = svc_notify_find(ref);
        if (k >= 0) {
            pend_post(svc_notify[k].proc, svc_notify[k].ctx, T_DNRSTRINGTOADDRCOMPLETE, e, (long)hi);
        } else {
            OTFN(notify, NCL, "Notify__15TNativeProviderDUllPv");
            notify(*(long *)ref, T_DNRSTRINGTOADDRCOMPLETE, e, (long)hi, 0, 0, 0, 0);
        }
        dbg("inet:   T_DNRSTRINGTOADDRCOMPLETE posted", 0, k);
        return 0;
    }
    return e;
}

long OTAsyncOpenInternetServicesPriv(long cfig, long oflag, long proc, long cptr, long ctx)
{
    long r;
    in_call++;
    r = async_open(cfig, oflag, proc, cptr, ctx);
    call_done();
    return r;
}

long OTInetStringToAddress(long ref, char *name, SInetHostInfo *hi)
{
    long r;
    in_call++;
    r = string_to_address(ref, name, hi);
    call_done();
    return r;
}
