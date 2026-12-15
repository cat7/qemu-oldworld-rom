/*
 * OTClientLib pass-through for Copland: in-order, after-the-call delivery of
 * Open Transport notifier events.
 *
 * Copland's OT calls an endpoint's notifier with T_OPENCOMPLETE,
 * T_BINDCOMPLETE, T_CONNECT ... while the OT call that caused the event is
 * still running (OTAsyncOpenEndpoint, OTBind, OTConnect).  Classic OT
 * delivers them later, after the call has returned.  Applications written
 * for classic OT (IE 4's Microsoft Internet Library) store the call's return
 * value into the same status word their notifier sets; an early completion
 * is overwritten and the application waits for ever: IE looks up the name
 * and never connects.  (Found with suite/ot.c, test ot.tcp_async.)
 *
 * This fragment is named OTClientLib; Copland's own is renamed OTClientLiX
 * in OpenTransportLib's cfrg (mactools/buildpkg.py), and OT's internal users
 * import OTClientLiX directly, so only applications come through here.
 * Every call is forwarded.  Notifiers given to OTAsyncOpen* and
 * OTInstallNotifier are wrapped: an event that arrives while this process
 * is inside an OT call (or while earlier events for the same provider are
 * still queued) is queued and delivered from an OT timer task a few ms
 * later, in order.  kOTSyncIdleEvent and the stream/signal/protocol/close
 * events pass straight through.
 */
#include <CodeFragments.h>

typedef long (*Fn8)(long, long, long, long, long, long, long, long);
typedef void (*NotifyProc)(void *ctx, unsigned long code, long result, void *cookie);

/* GCC may emit calls to these; no C library is linked */
void *memset(void *d, int c, unsigned long n)
{
    volatile unsigned char *p = d;
    while (n--) *p++ = (unsigned char)c;
    return d;
}

void *memcpy(void *d, const void *s, unsigned long n)
{
    volatile unsigned char *p = d;
    const unsigned char *q = s;
    while (n--) *p++ = *q++;
    return d;
}

static void dbg(const char *a, long n)
{
#ifdef SHIM_DEBUG
    unsigned char s[128];
    int i = 1, k;
    const char *hex = "0123456789abcdef";
    while (*a && i < 100) s[i++] = *a++;
    s[i++] = ' ';
    for (k = 28; k >= 0; k -= 4) s[i++] = hex[(n >> k) & 15];
    s[0] = i - 1;
    __asm__ volatile("mr 3,%0\n\ttw 31,1,1" : : "r"(s) : "r3", "memory");
#else
    (void)a; (void)n;
#endif
}

static void c2p(const char *c, unsigned char *p)
{
    int n = 0;
    while (c[n] && n < 255) { p[n + 1] = c[n]; n++; }
    p[0] = n;
}

static void *lookup(CFragConnectionID conn, const char *sym)
{
    Str255 psym;
    Ptr addr = 0;
    CFragSymbolClass cls;
    c2p(sym, psym);
    if (FindSymbol(conn, psym, &addr, &cls))
        return 0;
    return addr;
}

static CFragConnectionID connect_lib(const char *lib)
{
    Str63 plib;
    Str255 err;
    Ptr main_;
    CFragConnectionID conn = 0;
    c2p(lib, plib);
    if (GetSharedLibrary(plib, kPowerPCCFragArch, kReferenceCFrag, &conn, &main_, err))
        return 0;
    return conn;
}

/* ---- forwarding table ---- */

static const char *const names[] = {
#define X(i, n) #n,
#include "otclient_names.h"
#undef X
};
#define NFN ((int)(sizeof names / sizeof names[0]))
static Fn8 tab[NFN];
static volatile int resolved;

static Fn8 atomicAdd, lifoEnq, lifoDeq, lifoSteal, tCreate, tSched, sCreate, sSched;

static void resolve(void)
{
    CFragConnectionID c;
    int i;
    if (resolved)
        return;
    c = connect_lib("OTClientLiX");
    for (i = 0; i < NFN; i++)
        tab[i] = c ? (Fn8)lookup(c, names[i]) : 0;
    c = connect_lib("OTUtilityLib");
    if (c) {
        atomicAdd = (Fn8)lookup(c, "OTAtomicAdd32");
        lifoEnq = (Fn8)lookup(c, "OTLIFOEnqueue");
        lifoDeq = (Fn8)lookup(c, "OTLIFODequeue");
        lifoSteal = (Fn8)lookup(c, "OTLIFOStealAndReverseList");
    }
    if (c) {
        sCreate = (Fn8)lookup(c, "OTCreateSystemTask");
        sSched = (Fn8)lookup(c, "OTScheduleSystemTask");
    }
    c = connect_lib("OTNtvUtilLib");
    if (c) {
        tCreate = (Fn8)lookup(c, "OTCreateTimerTask");
        tSched = (Fn8)lookup(c, "OTScheduleTimerTask");
    }
    resolved = 1;
    dbg("otclient: resolved, timer", (long)tCreate);
}

/* calls into OT in progress in this process (any task) */
static volatile long in_call;

static void enter(void)
{
    if (atomicAdd) atomicAdd(1, (long)&in_call, 0, 0, 0, 0, 0, 0);
    else in_call++;
}

static void leave(void)
{
    if (atomicAdd) atomicAdd(-1, (long)&in_call, 0, 0, 0, 0, 0, 0);
    else in_call--;
}

#ifdef SHIM_DEBUG
static long traced(int i, long a, long b, long c, long d, long e, long f, long g, long h)
{
    long r;
    dbg(names[i], a);
    if (i >= 5 && i <= 10) {
        dbg("  b", b); dbg("  c", c); dbg("  d", d); dbg("  e", e); dbg("  f", f);
    }
    r = tab[i] ? tab[i](a, b, c, d, e, f, g, h) : -3211L;
    dbg("  returns", r);
    return r;
}
#define CALL(i) traced(i, a, b, c, d, e, f, g, h)
#else
#define CALL(i) (tab[i] ? tab[i](a, b, c, d, e, f, g, h) : -3211L)
#endif

/* ---- wrapped notifiers ---- */

#define NREC 64
#define NEV 256
typedef struct {
    volatile long used, gen;
    volatile long ref;           /* provider, once known */
    NotifyProc proc;
    void *ctx;
    volatile long queued;        /* events of this record not yet delivered */
} Rec;
typedef struct Ev {
    struct Ev *next;             /* OTLink */
    Rec *rec;
    long gen;
    unsigned long code;
    long result;
    void *cookie;
} Ev;

static Rec recs[NREC];
static Ev evs[NEV];
static struct { Ev *head; } freelist, queue;   /* OTLIFOs */
static long timer, systask;

#define T_OPENCOMPLETE   0x20000007UL
#define kOTSyncIdleEvent 0x20000011UL

static int deferrable(unsigned long code)
{
    if (code == kOTSyncIdleEvent)
        return 0;
    if (code < 0x10000)                          /* T_CONNECT, T_DATA ... */
        return 1;
    return (code & 0xff000000UL) == 0x20000000UL ||   /* completions */
           (code & 0x70000000UL) == 0x10000000UL;     /* private (DNR ...) */
}

static void kick(void)
{
    if (timer && tSched)
        tSched(timer, 5, 0, 0, 0, 0, 0, 0);
}

static void post(Rec *r, unsigned long code, long result, void *cookie)
{
    Ev *e = (Ev *)lifoDeq((long)&freelist, 0, 0, 0, 0, 0, 0, 0);
    if (!e) {                    /* out of events: deliver now rather than lose it */
        dbg("otclient: event pool empty", code);
        r->proc(r->ctx, code, result, cookie);
        return;
    }
    e->rec = r; e->gen = r->gen;
    e->code = code; e->result = result; e->cookie = cookie;
    if (atomicAdd) atomicAdd(1, (long)&r->queued, 0, 0, 0, 0, 0, 0); else r->queued++;
    lifoEnq((long)&queue, (long)e, 0, 0, 0, 0, 0, 0);
    dbg("otclient: deferred", code);
    kick();
}

static void wrapper(void *ctx, unsigned long code, long result, void *cookie)
{
    Rec *r = ctx;
    dbg("otclient: event", code);
    if (code == T_OPENCOMPLETE && result == 0)
        r->ref = (long)cookie;
    if (!r->proc)
        return;
    if (deferrable(code) && (in_call > 0 || r->queued > 0) && lifoEnq && timer) {
        post(r, code, result, cookie);
        return;
    }
    r->proc(r->ctx, code, result, cookie);
}

/*
 * Delivery runs in the application's own context: the timer (which fires
 * after the OT call has returned) only schedules an OT system task, run at
 * the application's next event-loop pass.  Notifiers often make the next OT
 * call (IE opens its TCP endpoint from the name-lookup notifier); on
 * Copland an async open made from a timer task never completes.
 */
static void deliver_queue(void *arg);

static void on_timer(void *arg)
{
    (void)arg;
    if (systask && sSched)
        sSched(systask, 0, 0, 0, 0, 0, 0, 0);
    else
        deliver_queue(0);
}

static void deliver_queue(void *arg)
{
    Ev *list;
    (void)arg;
    if (in_call > 0) {           /* the app is inside an OT call: later */
        kick();
        return;
    }
    list = (Ev *)lifoSteal((long)&queue, 0, 0, 0, 0, 0, 0, 0);   /* oldest first */
    while (list) {
        Ev *n = list->next;
        Rec *r = list->rec;
        if (r->used && r->gen == list->gen && r->proc) {
            dbg("otclient: deliver", list->code);
            r->proc(r->ctx, list->code, list->result, list->cookie);
        }
        if (atomicAdd) atomicAdd(-1, (long)&r->queued, 0, 0, 0, 0, 0, 0); else r->queued--;
        lifoEnq((long)&freelist, (long)list, 0, 0, 0, 0, 0, 0);
        list = n;
    }
}

static void setup(void)
{
    static int done;
    int i;
    if (done)
        return;
    done = 1;
    if (lifoEnq)
        for (i = 0; i < NEV; i++)
            lifoEnq((long)&freelist, (long)&evs[i], 0, 0, 0, 0, 0, 0);
    if (tCreate)
        timer = tCreate((long)on_timer, 0, 0, 0, 0, 0, 0, 0);
    if (sCreate)
        systask = sCreate((long)deliver_queue, 0, 0, 0, 0, 0, 0, 0);
    dbg("otclient: timer", timer);
}

/* a record for (ref, proc, ctx); 0 = none free (then the notifier is not wrapped) */
static Rec *rec_for(long ref, NotifyProc proc, void *ctx)
{
    int i;
    Rec *r = 0;
    setup();
    if (!timer || !lifoEnq || !lifoDeq || !lifoSteal)
        return 0;
    if (ref)
        for (i = 0; i < NREC; i++)
            if (recs[i].used && recs[i].ref == ref) { r = &recs[i]; break; }
    if (!r)
        for (i = 0; i < NREC; i++)
            if (!recs[i].used) { r = &recs[i]; r->gen++; r->queued = 0; break; }
    if (!r)
        return 0;
    r->ref = ref;
    r->proc = proc;
    r->ctx = ctx;
    r->used = 1;
    return r;
}

static void rec_release(long ref)
{
    int i;
    for (i = 0; i < NREC; i++)
        if (recs[i].used && recs[i].ref == ref) {
            recs[i].proc = 0;
            recs[i].used = 0;
            recs[i].gen++;
        }
}

/* ---- exports ---- */

#define ARGS long a, long b, long c, long d, long e, long f, long g, long h

#define FWD(i, name)                                                          \
    long name(ARGS)                                                           \
    {                                                                         \
        long r;                                                               \
        resolve();                                                            \
        enter();                                                              \
        r = CALL(i);                                                          \
        leave();                                                              \
        return r;                                                             \
    }
#include "otclient_plain.h"

/* async opens: the notifier is argument 4 (endpoints) or 3 (mappers,
 * providers), its context the next one */
#define OPEN4(i, name)                                                        \
    long name(ARGS)                                                           \
    {                                                                         \
        long r;                                                               \
        Rec *w;                                                               \
        resolve();                                                            \
        w = d ? rec_for(0, (NotifyProc)d, (void *)e) : 0;                     \
        if (w) { d = (long)wrapper; e = (long)w; }                            \
        enter();                                                              \
        r = CALL(i);                                                          \
        leave();                                                              \
        if (r && w) w->used = 0;                                              \
        return r;                                                             \
    }
#define OPEN3(i, name)                                                        \
    long name(ARGS)                                                           \
    {                                                                         \
        long r;                                                               \
        Rec *w;                                                               \
        resolve();                                                            \
        w = c ? rec_for(0, (NotifyProc)c, (void *)d) : 0;                     \
        if (w) { c = (long)wrapper; d = (long)w; }                            \
        enter();                                                              \
        r = CALL(i);                                                          \
        leave();                                                              \
        if (r && w) w->used = 0;                                              \
        return r;                                                             \
    }
OPEN4(5, OTAsyncOpenEndpoint)
OPEN4(6, OTAsyncOpenEndpointPriv)
OPEN3(7, OTAsyncOpenMapper)
OPEN3(8, OTAsyncOpenMapperPriv)
OPEN3(9, OTAsyncOpenProvider)
OPEN3(10, OTAsyncOpenProviderPriv)

long OTInstallNotifier(ARGS)
{
    long r;
    Rec *w = 0;
    resolve();
    if (b)
        w = rec_for(a, (NotifyProc)b, (void *)c);
    if (w) { b = (long)wrapper; c = (long)w; }
    enter();
    r = CALL(36);
    leave();
    if (r && w) w->used = 0;
    return r;
}

long OTRemoveNotifier(ARGS)
{
    long r;
    int i;
    resolve();
    enter();
    r = CALL(66);
    leave();
    for (i = 0; i < NREC; i++)
        if (recs[i].used && recs[i].ref == a)
            recs[i].proc = 0;
    return r;
}

long OTCloseProvider(ARGS)
{
    long r;
    resolve();
    enter();
    r = CALL(17);
    leave();
    rec_release(a);
    return r;
}

long OTCloseProviderPriv(ARGS)
{
    long r;
    resolve();
    enter();
    r = CALL(18);
    leave();
    rec_release(a);
    return r;
}
