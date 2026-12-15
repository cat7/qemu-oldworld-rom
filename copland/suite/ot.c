/*
 * CTS group "ot": Open Transport TCP/IP the way applications use it.
 *
 * Every OT call is resolved at run time (cts_sym), so a missing export is a
 * reported result instead of a launch failure.  The TCP tests talk HTTP/1.0
 * to a server the host script starts (default 10.0.2.2:8471 = the host's
 * 127.0.0.1:8471 through QEMU user networking), so they need no Internet.
 *
 * The async tests record every notifier call and flag any that arrives while
 * the OT call that caused it is still running: applications such as IE 4
 * store the call's return value into the same status their notifier sets,
 * so an early completion is lost and they wait for ever.
 */
#include <string.h>
#include <stdio.h>
#include "cts.h"
#include "cfg.h"

#define T_LISTEN        0x0001
#define T_CONNECT       0x0002
#define T_DATA          0x0004
#define T_EXDATA        0x0008
#define T_DISCONNECT    0x0010
#define T_ORDREL        0x0080
#define T_GODATA        0x0100
#define T_BINDCOMPLETE      0x20000001UL
#define T_UNBINDCOMPLETE    0x20000002UL
#define T_OPENCOMPLETE      0x20000007UL
#define T_DNRSTRINGTOADDRCOMPLETE 0x10000001UL
#define kOTNoDataErr    (-3162)
#define kOTLookErr      (-3158)
#define kOTFlowErr      (-3161)
#define T_UNBND 1
#define kDefaultInternetServicesPath (-3)

typedef struct { unsigned long maxlen, len; unsigned char *buf; } TNetbuf;
typedef struct { TNetbuf addr, opt, udata; long sequence; } TCall;
typedef struct { unsigned short family, port; unsigned long host; unsigned char unused[8]; } InetAddress;
typedef struct { char name[256]; unsigned long addrs[10]; } InetHostInfo;

#define CL  "OTClientLib"
#define CUL "OTClientUtilLib"
#define ICL "OTInetClientLib"

static struct {
    Fn8 init, create, open, aopen, close, setSync, setAsync, setBlock, setNonBlock,
        bind, unbind, connect, rcvConnect, snd, rcv, look, sndOrd, rcvOrd, rcvDis,
        state, svcOpen, svcAOpen, str2addr, aopenPriv;
} f;

static int resolve(void)
{
    static int done, ok;
    if (done)
        return ok;
    done = 1;
    f.init = cts_sym(CL, "InitOpenTransport");
    f.create = cts_sym(CUL, "OTCreateConfiguration");
    f.open = cts_sym(CL, "OTOpenEndpoint");
    f.aopen = cts_sym(CL, "OTAsyncOpenEndpoint");
    f.aopenPriv = cts_sym(CL, "OTAsyncOpenEndpointPriv");
    f.close = cts_sym(CL, "OTCloseProvider");
    f.setSync = cts_sym(CL, "OTSetSynchronous");
    f.setAsync = cts_sym(CL, "OTSetAsynchronous");
    f.setBlock = cts_sym(CL, "OTSetBlocking");
    f.setNonBlock = cts_sym(CL, "OTSetNonBlocking");
    f.bind = cts_sym(CL, "OTBind");
    f.unbind = cts_sym(CL, "OTUnbind");
    f.connect = cts_sym(CL, "OTConnect");
    f.rcvConnect = cts_sym(CL, "OTRcvConnect");
    f.snd = cts_sym(CL, "OTSnd");
    f.rcv = cts_sym(CL, "OTRcv");
    f.look = cts_sym(CL, "OTLook");
    f.sndOrd = cts_sym(CL, "OTSndOrderlyDisconnect");
    f.rcvOrd = cts_sym(CL, "OTRcvOrderlyDisconnect");
    f.rcvDis = cts_sym(CL, "OTRcvDisconnect");
    f.state = cts_sym(CL, "OTGetEndpointState");
    f.svcOpen = cts_sym(ICL, "OTOpenInternetServicesPriv");
    f.svcAOpen = cts_sym(ICL, "OTAsyncOpenInternetServicesPriv");
    f.str2addr = cts_sym(ICL, "OTInetStringToAddress");
    ok = f.init && f.create && f.open && f.close && f.bind && f.connect && f.snd &&
         f.rcv && f.look && f.setSync && f.setAsync && f.setBlock && f.setNonBlock;
    return ok;
}

#define C1(fn, a)             (fn)((long)(a), 0, 0, 0, 0, 0, 0, 0)
#define C2(fn, a, b)          (fn)((long)(a), (long)(b), 0, 0, 0, 0, 0, 0)
#define C3(fn, a, b, c)       (fn)((long)(a), (long)(b), (long)(c), 0, 0, 0, 0, 0)
#define C4(fn, a, b, c, d)    (fn)((long)(a), (long)(b), (long)(c), (long)(d), 0, 0, 0, 0)
#define C5(fn, a, b, c, d, e) (fn)((long)(a), (long)(b), (long)(c), (long)(d), (long)(e), 0, 0, 0)

/* ---- notifier event log ---- */

#define NEV 64
static volatile struct { unsigned long code; long result, cookie; int early; } ev[NEV];
static volatile int nev, in_call, early_total;

static void notifier(void *ctx, unsigned long code, long result, void *cookie)
{
    (void)ctx;
    if (in_call)
        early_total++;
    if (nev < NEV) {
        ev[nev].code = code; ev[nev].result = result;
        ev[nev].cookie = (long)cookie; ev[nev].early = in_call;
        nev++;
    }
}

static void ev_reset(void) { nev = 0; early_total = 0; }

static void ev_report_early(void)
{
    int i;
    for (i = 0; i < nev; i++)
        if (ev[i].early)
            cts_info("early event #%d (%lx result %ld) of %d", i, ev[i].code, ev[i].result, nev);
}

/* wait for an event with this code (any of mask for codes < 0x10000) */
static int ev_wait(unsigned long code, unsigned long ticks, long *result, long *cookie)
{
    unsigned long t0 = cts_ticks();
    static int seen;
    int i;
    for (;;) {
        for (i = 0; i < nev; i++)
            if (ev[i].code == code ||
                (code < 0x10000 && ev[i].code < 0x10000 && (ev[i].code & code))) {
                if (result) *result = ev[i].result;
                if (cookie) *cookie = ev[i].cookie;
                if (ev[i].early)
                    cts_info("event %lx delivered inside the OT call", ev[i].code);
                ev[i].code = 0xffffffffUL;      /* consumed */
                return 1;
            }
        if (cts_ticks() - t0 > ticks)
            break;
        cts_idle();
    }
    for (i = 0, seen = 0; i < nev; i++)
        if (ev[i].code != 0xffffffffUL)
            cts_info("pending event %lx result %ld", ev[i].code, ev[i].result), seen++;
    return 0;
}

/* ---- helpers ---- */

static void set_addr(InetAddress *a, TCall *c)
{
    memset(a, 0, sizeof *a);
    a->family = 2;
    a->port = cfg.http_port;
    a->host = cfg.http_host;
    memset(c, 0, sizeof *c);
    c->addr.buf = (unsigned char *)a;
    c->addr.len = c->addr.maxlen = sizeof *a;
}

static const char req[] = "GET /cts HTTP/1.0\r\nHost: cts\r\n\r\n";

static int check_reply(const char *buf, long n)
{
    if (n < 12 || memcmp(buf, "HTTP/1.", 7))
        return cts_fail("reply does not start with HTTP/1.x (%ld bytes)", n);
    return 1;
}

/* ---- tests ---- */

static void t_init(void)
{
    long e;
    cts_begin("ot.init");
    if (!resolve())
        return (void)cts_fail("required OT client symbols missing");
    e = f.init(0, 0, 0, 0, 0, 0, 0, 0);
    if (e)
        return (void)cts_fail("InitOpenTransport %ld", e);
    cts_pass("");
}

static int sync_http(int quiet)
{
    long err = 0, n, total = 0, flags, e;
    long cf, ep;
    InetAddress a;
    TCall call;
    static char buf[8192];

    cf = C1(f.create, "tcp");
    if (!cf)
        return cts_fail("OTCreateConfiguration(tcp) = 0");
    ep = C4(f.open, cf, 0, 0, &err);
    if (!ep || err)
        return cts_fail("OTOpenEndpoint err %ld", err);
    C1(f.setSync, ep);
    C1(f.setBlock, ep);
    if ((e = C3(f.bind, ep, 0, 0)))
        return C1(f.close, ep), cts_fail("OTBind %ld", e);
    set_addr(&a, &call);
    if ((e = C3(f.connect, ep, &call, 0)))
        return C1(f.close, ep), cts_fail("OTConnect %ld", e);
    if ((n = C4(f.snd, ep, req, sizeof req - 1, 0)) != (long)sizeof req - 1)
        return C1(f.close, ep), cts_fail("OTSnd %ld", n);
    for (;;) {
        flags = 0;
        n = C4(f.rcv, ep, buf + total, sizeof buf - 1 - total, &flags);
        if (n > 0) {
            total += n;
            if (total >= (long)sizeof buf - 1)
                total = 0;
            continue;
        }
        if (n == kOTLookErr) {
            long l = C1(f.look, ep);
            if (l == T_ORDREL) {
                C1(f.rcvOrd, ep);
                break;
            }
            if (l == T_DISCONNECT) {
                C2(f.rcvDis, ep, 0);
                break;
            }
            return C1(f.close, ep), cts_fail("OTLook %lx", l);
        }
        return C1(f.close, ep), cts_fail("OTRcv %ld", n);
    }
    buf[total] = 0;
    C1(f.sndOrd, ep);
    C1(f.unbind, ep);
    C1(f.close, ep);
    if (!check_reply(buf, total))
        return 0;
    if (!quiet)
        cts_info("%ld bytes", total);
    return 1;
}

static void t_tcp_sync(void)
{
    cts_begin("ot.tcp_sync");
    if (sync_http(0))
        cts_pass("");
}

/* the IE 4 way: async open, bind, connect, notifier-driven I/O */
static int use_info, use_priv;   /* pass a TEndpointInfo to the async open, as IE 4 does */

static int async_http(void)
{
    static long info[8];
    long ep = 0, r, ck, n, total = 0, flags;
    long cf;
    InetAddress a;
    TCall call;
    static char buf[8192];
    int sent = 0, gotord = 0;

    ev_reset();
    cf = C1(f.create, "tcp");
    if (!f.aopen)
        return cts_fail("no OTAsyncOpenEndpoint");
    in_call = 1;
    if (use_priv && f.aopenPriv)
        r = f.aopenPriv(cf, 0, (long)info, (long)notifier, 0x43545321, 0x12345678, 0, 0);
    else
        r = C5(f.aopen, cf, 0, use_info ? (long)info : 0, notifier, 0x43545321);
    in_call = 0;
    if (r)
        return cts_fail("OTAsyncOpenEndpoint %ld", r);
    if (!ev_wait(T_OPENCOMPLETE, 600, &r, &ep))
        return cts_fail("no T_OPENCOMPLETE");
    if (r || !ep)
        return cts_fail("T_OPENCOMPLETE result %ld ep %lx", r, ep);
    C1(f.setNonBlock, ep);

    in_call = 1;
    r = C3(f.bind, ep, 0, 0);
    in_call = 0;
    if (r)
        return C1(f.close, ep), cts_fail("async OTBind %ld", r);
    if (!ev_wait(T_BINDCOMPLETE, 600, &r, 0))
        return C1(f.close, ep), cts_fail("no T_BINDCOMPLETE (state %ld)", C1(f.state, ep));
    if (r)
        return C1(f.close, ep), cts_fail("T_BINDCOMPLETE %ld", r);

    set_addr(&a, &call);
    in_call = 1;
    r = C3(f.connect, ep, &call, 0);
    in_call = 0;
    if (r != kOTNoDataErr && r != 0)
        return C1(f.close, ep), cts_fail("async OTConnect %ld", r);
    if (!ev_wait(T_CONNECT | T_DISCONNECT, 600, &r, &ck))
        return C1(f.close, ep), cts_fail("no T_CONNECT (state %ld)", C1(f.state, ep));
    if ((r = C2(f.rcvConnect, ep, 0)))
        return C1(f.close, ep), cts_fail("OTRcvConnect %ld", r);

    while (!gotord) {
        if (!sent) {
            n = C4(f.snd, ep, req, sizeof req - 1, 0);
            if (n == (long)sizeof req - 1)
                sent = 1;
            else if (n != kOTFlowErr)
                return C1(f.close, ep), cts_fail("async OTSnd %ld", n);
        }
        flags = 0;
        n = C4(f.rcv, ep, buf + total, sizeof buf - 1 - total, &flags);
        if (n > 0) {
            total += n;
            if (total >= (long)sizeof buf - 1)
                total = 0;
            continue;
        }
        if (n == kOTLookErr) {
            long l = C1(f.look, ep);
            if (l == T_ORDREL) { C1(f.rcvOrd, ep); gotord = 1; break; }
            if (l == T_DISCONNECT) { C2(f.rcvDis, ep, 0); gotord = 1; break; }
            if (l == T_DATA || l == T_GODATA) continue;
            return C1(f.close, ep), cts_fail("OTLook %lx", l);
        }
        if (n != kOTNoDataErr)
            return C1(f.close, ep), cts_fail("async OTRcv %ld", n);
        if (!ev_wait(T_DATA | T_ORDREL | T_DISCONNECT | T_GODATA, 600, 0, 0))
            return C1(f.close, ep), cts_fail("no data events (%ld bytes so far)", total);
    }
    buf[total] = 0;
    C1(f.sndOrd, ep);
    C1(f.close, ep);
    if (!check_reply(buf, total))
        return 0;
    if (early_total)
        return cts_fail("%d completions delivered inside the OT call", early_total);
    return 1;
}

static void t_tcp_async(void)
{
    cts_begin("ot.tcp_async");
    if (async_http())
        cts_pass("");
}

static void t_tcp_async_info(void)
{
    cts_begin("ot.tcp_async_info");
    use_info = 1;
    if (async_http())
        cts_pass("");
    use_info = 0;
}

static void t_tcp_async_priv(void)
{
    cts_begin("ot.tcp_async_priv");
    use_priv = 1;
    if (async_http())
        cts_pass("");
    use_priv = 0;
}

static void t_tcp_repeat(void)
{
    int i;
    char name[48];
    for (i = 0; i < cfg.repeat; i++) {
        snprintf(name, sizeof name, "ot.tcp_async_repeat.%d", i + 1);
        cts_begin(name);
        if (!async_http())
            return;
        cts_pass("");
    }
}

static void t_endpoint_churn(void)
{
    int i;
    long err, ep, cf;
    cts_begin("ot.endpoint_churn");
    for (i = 0; i < 64; i++) {
        err = 0;
        cf = C1(f.create, "tcp");
        ep = C4(f.open, cf, 0, 0, &err);
        if (!ep || err)
            return (void)cts_fail("open #%d err %ld", i, err);
        if ((err = C3(f.bind, ep, 0, 0)))
            return (void)cts_fail("bind #%d err %ld", i, err);
        C1(f.unbind, ep);
        C1(f.close, ep);
        cts_idle();
    }
    cts_pass("64 endpoints opened, bound, closed");
}

static void t_dns_sync(void)
{
    long err = 0, ref, e;
    static InetHostInfo hi;
    cts_begin("ot.dns_sync");
    if (!cfg.dns[0])
        return (void)cts_skip("no dns= name configured");
    if (!f.svcOpen || !f.str2addr)
        return (void)cts_fail("services calls missing");
    ref = C4(f.svcOpen, kDefaultInternetServicesPath, 0, &err, 0);
    if (!ref || err)
        return (void)cts_fail("OTOpenInternetServices err %ld", err);
    e = C3(f.str2addr, ref, cfg.dns, &hi);
    C1(f.close, ref);
    if (e)
        return (void)cts_fail("OTInetStringToAddress %ld", e);
    cts_pass("%s = %lx", cfg.dns, hi.addrs[0]);
}

static void t_dns_async(void)
{
    long ref = 0, r;
    static InetHostInfo hi;
    cts_begin("ot.dns_async");
    if (!cfg.dns[0])
        return (void)cts_skip("no dns= name configured");
    if (!f.svcAOpen || !f.str2addr)
        return (void)cts_fail("services calls missing");
    ev_reset();
    in_call = 1;
    r = C5(f.svcAOpen, kDefaultInternetServicesPath, 0, notifier, 0x43545322, 0);
    in_call = 0;
    if (r)
        return (void)cts_fail("OTAsyncOpenInternetServices %ld", r);
    if (!ev_wait(T_OPENCOMPLETE, 600, &r, &ref) || !ref)
        return (void)cts_fail("no T_OPENCOMPLETE");
    in_call = 1;
    r = C3(f.str2addr, ref, cfg.dns, &hi);
    in_call = 0;
    if (r)
        return C1(f.close, ref), (void)cts_fail("async OTInetStringToAddress %ld", r);
    if (!ev_wait(T_DNRSTRINGTOADDRCOMPLETE, 900, &r, 0))
        return C1(f.close, ref), (void)cts_fail("no T_DNRSTRINGTOADDRCOMPLETE");
    C1(f.close, ref);
    if (r)
        return (void)cts_fail("lookup result %ld", r);
    if (early_total)
        return ev_report_early(), (void)cts_fail("%d completions delivered inside the call", early_total);
    cts_pass("%s = %lx", cfg.dns, hi.addrs[0]);
}

/* the IE 4 sequence: async name lookup, then async TCP to the host server */
static void t_dns_then_tcp(void)
{
    if (!cfg.dns[0])
        return;
    t_dns_async();          /* reports itself; then the TCP part */
    cts_begin("ot.dns_then_tcp");
    if (async_http())
        cts_pass("");
}

void group_ot(void)
{
    t_init();
    if (!resolve())
        return;
    /* first TCP open of the boot is asynchronous, as in IE 4: the stack is
     * loaded and configured during that open */
    t_tcp_async_priv();
    t_tcp_async();
    t_tcp_async_info();
    t_tcp_sync();
    t_dns_sync();
    t_dns_async();
    t_dns_then_tcp();
    t_tcp_repeat();
    t_endpoint_churn();
    t_tcp_sync();           /* still works after all that? */
}
