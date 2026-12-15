/*
 * Tracing shims for the TCP/IP libraries on Copland.
 *
 * Listed in the cfrg as OTInetConfiguratorLib and OTInetClientLib; every
 * call is logged through the debugger trap (QEMU logs it with -d
 * guest_errors) and forwarded to the real library, which the cfrg lists
 * as OTInetConfiguratorLiX and OTInetClientLiX.
 */
#include <CodeFragments.h>
#include <stdarg.h>
#include <Folders.h>
#include <Files.h>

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

/*
 * Trace through the debugger trap (QEMU logs it with -d guest_errors).
 * Only with -DSHIM_DEBUG: on a real machine the trap enters the debugger.
 */
static void dbg(const char *a, const char *b, long n)
{
#ifdef SHIM_DEBUG
    unsigned char s[256];
    int i = 1;
    const char *hex = "0123456789abcdef";
    int k;

    while (*a && i < 200) s[i++] = *a++;
    while (b && *b && i < 240) s[i++] = *b++;
    s[i++] = ' ';
    for (k = 28; k >= 0; k -= 4) s[i++] = hex[(n >> k) & 15];
    s[0] = i - 1;
    __asm__ volatile("mr 3,%0\n\ttw 31,1,1" : : "r"(s) : "r3", "memory");
#else
    (void)a; (void)b; (void)n;
#endif
}

static void c2p(const char *c, unsigned char *p)
{
    int n = 0;
    while (c[n] && n < 255) {
        p[n + 1] = c[n];
        n++;
    }
    p[0] = n;
}

typedef long (*Fn8)(long, long, long, long, long, long, long, long);

static void *real(const char *lib, const char *sym)
{
    Str63 plib;
    Str255 psym, err;
    Ptr main, addr = 0;
    CFragConnectionID conn;
    CFragSymbolClass cls;
    OSErr e;

    c2p(lib, plib);
    e = GetSharedLibrary(plib, kPowerPCCFragArch, kReferenceCFrag, &conn, &main, err);
    if (e != noErr) {
        dbg("shim: cannot load ", lib, e);
        return 0;
    }
    c2p(sym, psym);
    e = FindSymbol(conn, psym, &addr, &cls);
    if (e != noErr) {
        dbg("shim: no symbol ", sym, e);
        return 0;
    }
    dbg("shim: symbol ", sym, (long)addr);
    return addr;
}

/* ---- OTInetClientLib ---- */

#define CLIENT(name)                                                        \
    long name(long a, long b, long c, long d, long e, long f, long g, long h) \
    {                                                                       \
        static Fn8 fn;                                                      \
        long r;                                                             \
        if (!fn)                                                            \
            fn = (Fn8)real("OTInetClientLiX", #name);                       \
        dbg("inet: " #name " a=", 0, a);                                    \
        r = fn ? fn(a, b, c, d, e, f, g, h) : -3211;                        \
        dbg("inet: " #name " returns", 0, r);                               \
        return r;                                                           \
    }

CLIENT(OTInetStringToHost)
CLIENT(OTInitInetAddress)
CLIENT(OTInetGetInterfaceInfo)
CLIENT(OTInetQuery)
CLIENT(OTInetAddressToName)
CLIENT(OTInetSysInfo)
CLIENT(OTInetHostToString)
CLIENT(OTInitDNSAddress)
CLIENT(OTInetMailExchange)

/* ---- OTInetConfiguratorLib ---- */

typedef unsigned char (*MatchProc)(void *cfg);
typedef long (*CreateProc)(void *out);
typedef long (*SetupProc)(void *matcher, void *creator, unsigned char *flag);

static MatchProc realMatch;
static CreateProc realCreate;

static unsigned char shim_match(void *cfg)
{
    unsigned char r = realMatch(cfg);
    char name[40];
    int i;

    for (i = 0; i < 39 && ((char *)cfg)[0x34 + i]; i++)
        name[i] = ((char *)cfg)[0x34 + i];
    name[i] = 0;
    dbg("inetcfg: match ", name, r);
    return r;
}

/*
 * ---- ASLM replacements for the OT 1.2 controller ----
 *
 * The controller was built for the Apple Shared Library Manager, which
 * Copland lacks.  It uses two ASLM entries, bound lazily through
 * descriptors in its data section: the constructor and destructor of a
 * semaphore class ("!$sema", a member at configurator+0x30, locked through
 * vtable+0x24 and unlocked through vtable+0x28).  Fill those descriptors
 * before the controller runs.
 */
static long aslm_nop(void) { return 0; }
static void *sema_vtable[16];
static long aslm_refcount[4];
static void *aslm_chain_b[4] = { 0, 0, 0, aslm_refcount };
static void *aslm_chain_a[2] = { 0, aslm_chain_b };

static void *sema_ctor(void **obj)
{
    int i;
    for (i = 0; i < 16; i++)
        sema_vtable[i] = (void *)aslm_nop;
    obj[0] = sema_vtable;
    return obj;
}

static void sema_dtor(void **obj)
{
    obj[0] = 0;
}

/* logging thunks for the controller's imports (src/ctlimports.h) */
#define NIMP 64
static Fn8 imp_real[NIMP];

/*
 * The controller names interfaces by their Copland port name ("macegrc-0"),
 * but OT 1.2's ip names each one after the STREAMS id of the driver below
 * it plus a unit number: Copland's MACE driver is "mace", so "mace0"
 * (read from ip's interface list in a memory dump).
 * Rename the interface in socket ioctls (MIOC_SIOC, 'j') sent down I_STR.
 */
static void fix_ifname(long c, long d)
{
    long *ic = (long *)d;
    char *n;
    const char *from = "macegrc-0", *to = "mace0";
    int i;

    if (c != 0x4108 || !d || ((ic[0] >> 8) & 0xff) != 'j' || ic[2] < 16 || !ic[3])
        return;
    n = (char *)ic[3];
    for (i = 0; from[i] && n[i] == from[i]; i++)
        ;
    if (from[i] || n[i])
        return;
    for (i = 0; to[i]; i++)
        n[i] = to[i];
    for (; i < 16; i++)
        n[i] = 0;
}

static void log_ioctl(long c, long d)
{
    fix_ifname(c, d);
    if (c == 0x4102 && d) dbg("ctl>   I_PUSH ", (const char *)d, 0);
    if (c == 0x4108 && d) {
        long *ic = (long *)d;
        int q;
        dbg("ctl>   I_STR cmd", 0, ic[0]);
        dbg("ctl>   I_STR len", 0, ic[2]);
        if (ic[3])
            for (q = 0; q < 8 && q * 4 < ic[2]; q++)
                dbg("ctl>   I_STR data", 0, ((long *)ic[3])[q]);
    }
}

#define IMP_STREAMIOCTL 31   /* OTStreamIoctl in ctlimports.h */
#define IMP_UNLOADMODULE 28
#define IMP_LOADMODULE 32

/*
 * Before an asynchronous open (IE 4) the controller loads its modules up
 * front: tcpm udpm rawipm ip ipm arpm dnr macip arp_ddp ip_ddp.  The last
 * three are IP over AppleTalk, not in this package.  A failed load sends the
 * controller into an error path that never completes, and the open hangs.
 * Report them as loaded; their unloads are then no-ops as well.
 */
static int str_eq(const char *s, const char *t)
{
    while (*t && *s == *t) { s++; t++; }
    return *s == *t;
}

static int is_macip(long name)
{
    const char *s = (const char *)name;
    return s && (str_eq(s, "macip") || str_eq(s, "arp_ddp") || str_eq(s, "ip_ddp"));
}
#define MISS(off, name)
#define IMP(n, off, name)                                                     \
    static long imp##n(long a, long b, long c, long d, long e, long f, long g, long h) \
    {                                                                         \
        long r;                                                               \
        dbg("ctl> " name " a1", 0, a);                                        \
        dbg("ctl>   a2", 0, b); dbg("ctl>   a3", 0, c); dbg("ctl>   a4", 0, d); \
        if (n == IMP_STREAMIOCTL) log_ioctl(b, c);                            \
        if ((n == IMP_LOADMODULE || n == IMP_UNLOADMODULE) && is_macip(a))   \
            r = 0;                                                            \
        else                                                                  \
            r = imp_real[n](a, b, c, d, e, f, g, h);                          \
        dbg("ctl< " name, 0, r);                                              \
        return r;                                                             \
    }
#include "ctlimports.h"
#undef IMP
#undef MISS

#include "otsm.h"
#include "inetsvc.h"

static void hook_imports(char *data)
{
#define IMP(n, off, name)                                                     \
    imp_real[n] = *(Fn8 *)(data + off);                                       \
    if (imp_real[n]) *(Fn8 *)(data + off) = imp##n;
#define MISS(off, name) *(void **)(data + off) = (void *)x_##name;
#include "ctlimports.h"
#undef IMP
#undef MISS
}

static void patch_controller(void)
{
    static int done;
    unsigned long *tv;
    char *data;

    if (done)
        return;
    tv = real("OTInetControllerLib", "OTCreateInetConfigurator");
    if (!tv)
        return;
    data = (char *)tv[1] - 0x248;            /* TOC is data + 0x248 */
    *(void **)(data + 0x93c) = aslm_chain_a; /* ASLM class record (use count) */
    *(void **)(data + 0x954) = (void *)sema_ctor;
    *(void **)(data + 0x964) = (void *)sema_dtor;
    hook_imports(data);
    done = 1;
    dbg("inetcfg: controller patched, data at", 0, (long)data);
}

/*
 * Copland's configurator creator calls the controller's create entry with
 *   +4 unload callback (in), +8 configurator object (out), +0xc system task (out);
 * the OT 1.2 controller (like OT 1.1) wants
 *   +0 object (out), +8 unload callback (in), +0xc system task (out),
 *   byte +0x12 "start now" flag (in, cleared on return).
 */
/* logging thunks in front of the configurator's 10 virtual methods */
static Fn8 vt_real[11];
static void *vt_copy[12];

#define VT(n)                                                                \
    static long vt##n(long a, long b, long c, long d, long e, long f, long g, long h) \
    {                                                                        \
        long r;                                                              \
        dbg("inetcfg: method +" #n " caller", 0, (long)__builtin_return_address(0)); \
        dbg("inetcfg:   arg1", 0, b); dbg("inetcfg:   arg2", 0, c);          \
        dbg("inetcfg:   arg3", 0, d); dbg("inetcfg:   arg4", 0, e);          \
        dbg("inetcfg:   arg5", 0, f);                                        \
        r = vt_real[n](a, b, c, d, e, f, g, h);                              \
        dbg("inetcfg: method +" #n " returns", 0, r);                        \
        return r;                                                            \
    }
VT(1) VT(2) VT(3) VT(4) VT(5) VT(6) VT(7) VT(8) VT(9) VT(10)
static Fn8 vt_thunk[11] = { 0, vt1, vt2, vt3, vt4, vt5, vt6, vt7, vt8, vt9, vt10 };

static void trace_vtable(long obj)
{
    void **vt = *(void ***)obj;
    int i;

    vt_copy[0] = vt[0];
    for (i = 1; i <= 10; i++) {
        vt_real[i] = (Fn8)vt[i];
        vt_copy[i] = (void *)vt_thunk[i];
    }
    vt_copy[11] = vt[11];
    *(void ***)obj = vt_copy;
}

typedef long (*CtlCreateProc)(long *req);

long OTCreateInetConfigurator(long *req)
{
    static CtlCreateProc ctl;
    long s[8];
    long r;
    int i;

    patch_controller();
    if (!ctl)
        ctl = (CtlCreateProc)real("OTInetControllerLib", "OTCreateInetConfigurator");
    if (!ctl)
        return -3211;
    for (i = 0; i < 8; i++)
        ((volatile long *)s)[i] = 0;
    s[2] = req[1];
    ((unsigned char *)s)[0x12] = 0;   /* no "start now" task */
    r = ctl(s);
    if (r == 0 && s[0])
        trace_vtable(s[0]);
    req[2] = s[0];
    req[3] = s[3];
    dbg("inetcfg: controller create returns", 0, r);
    dbg("inetcfg: configurator object", 0, s[0]);
    return r;
}

static long shim_create(void *out)
{
    long r;

    patch_controller();

    dbg("inetcfg: create", 0, (long)out);
    r = realCreate(out);
    dbg("inetcfg: create returns", 0, r);
    return r;
}

static void log_addr(const char *lib, const char *sym)
{
    long *tv = real(lib, sym);
    dbg("addr ", sym, tv ? tv[0] : 0);
}

long OTSetupConfigurator(void *matcher, void *creator, unsigned char *flag)
{
    static int logged;
    SetupProc setup = (SetupProc)real("OTInetConfiguratorLiX", "OTSetupConfigurator");
    long r;

    if (!setup)
        return -3211;
    if (!logged) {
        logged = 1;
        log_addr("OTClientUtilLib", "OTCreateConfiguration");
        log_addr("OTClientUtilLib", "InitOpenTransportPriv");
        log_addr("OTClientLib", "OTOpenEndpointPriv");
        log_addr("OTClientLib", "OTAsyncOpenEndpointPriv");
        log_addr("OTNativeClientLib", "OTOpenProvider");
        log_addr("OTNtvUtilLib", "OTCfigNewConfiguration");
    }
    r = setup(&realMatch, &realCreate, flag);
    dbg("inetcfg: setup returns", 0, r);
    *(void **)matcher = (void *)shim_match;
    *(void **)creator = (void *)shim_create;
    return r;
}
