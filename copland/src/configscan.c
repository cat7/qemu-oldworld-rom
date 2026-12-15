/*
 * OTConfigScanLib for Copland D11E4, rewritten so it loads more than one
 * configurator library.
 *
 * Copland's original loads only OTATalkConfiguratorLib.  This version does
 * the same steps (from its disassembly) for each name in kConfigurators:
 * GetSharedLibrary, FindSymbol("OTSetupConfigurator"), allocate a 0x18 byte
 * record, let the library fill in its matcher and creator, append the record
 * to the client context's configurator list, then call the optional
 * OTStartupConfigurator.
 */
#include <CodeFragments.h>

/* From Copland's OTGlobalLib, OTClientContextLib, OTUtilityLib and Pools */
extern unsigned long __gOTGlobal;
extern char __gOTClientContext[];
extern void OTAddLast(void *list, void *link);
extern void *PoolAllocateGlobal(unsigned long size, unsigned long flags);
extern void PoolDeallocate(void *p);

typedef long (*SetupProc)(void *matcher, void *creator, unsigned char *flag);
typedef void (*StartupProc)(void);

/*
 * The record Copland's scanner builds; OT walks the list at context + 8.
 * +0x0c..+0x17 is what OTFindConfigurator copies out for a match;
 * OTCreateConfigurator then finds the record again by its id and calls its
 * creator, which stores the configurator object at +0x0c.  Copland's own
 * scanner made one record and left the id alone, so every record needs a
 * distinct id here.
 */
typedef struct {
    void *link;               /* +0x00 OTLink */
    CFragConnectionID conn;   /* +0x04 */
    void *creator;            /* +0x08 */
    void *configurator;       /* +0x0c object, made by the creator */
    void *matcher;            /* +0x10 */
    unsigned short id;        /* +0x14 */
    unsigned char flag;       /* +0x16 */
    unsigned char pad;
} ConfigRecord;

/*
 * Each library and the Gestalt 'otan' bit it stands for.  The word at
 * __gOTGlobal is the 'otan' value: 0x04 AppleTalk present (what Copland's
 * own scanner sets), 0x10 TCP/IP present (what Netscape checks for).
 */
static const struct {
    const char *lib;
    unsigned long gestaltBit;
} kConfigurators[] = {
    { "OTATalkConfiguratorLib", 0x04 },
    { "OTInetConfiguratorLib", 0x10 },
    { 0, 0 }
};

/*
 * Log through the debugger trap: QEMU's pm9500 (skip-debug-traps) logs the
 * Pascal string in r3 with -d guest_errors and continues.  Only with
 * -DSHIM_DEBUG: on a real machine the trap enters the debugger.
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

static void *find_tvector(CFragConnectionID conn, const char *name)
{
    Str255 pname;
    Ptr addr = 0;
    CFragSymbolClass cls;

    c2p(name, pname);
    if (FindSymbol(conn, pname, &addr, &cls) != noErr || cls != kTVectorCFragSymbol)
        return 0;
    return addr;
}

static void *load_tvector(const char *lib, const char *sym, CFragConnectionID *conn)
{
    Str63 plib;
    Str255 err;
    Ptr main;
    void *p;

    OSErr e;

    c2p(lib, plib);
    e = GetSharedLibrary(plib, kPowerPCCFragArch, kReferenceCFrag, conn, &main, err);
    dbg("OTConfigScan: GetSharedLibrary ", lib, e);
    if (e != noErr) {
        *conn = 0;
        return 0;
    }
    p = find_tvector(*conn, sym);
    dbg("OTConfigScan: FindSymbol ", sym, (long)p);
    if (!p) {
        CloseConnection(conn);
        *conn = 0;
    }
    return p;
}

static void scan_one(const char *lib, unsigned long gestaltBit, unsigned short id,
                     unsigned char doRegister)
{
    CFragConnectionID conn = 0;
    unsigned char closeIt = 1;
    SetupProc setup = (SetupProc)load_tvector(lib, "OTSetupConfigurator", &conn);
    StartupProc startup;

    if (setup) {
        __gOTGlobal |= gestaltBit;
        if (doRegister) {
            ConfigRecord *rec = PoolAllocateGlobal(sizeof(ConfigRecord), 0);
            if (rec) {
                long e = setup(&rec->matcher, &rec->creator, &rec->flag);
                dbg("OTConfigScan: setup returned ", lib, e);
                if (e == 0) {
                    rec->configurator = 0;
                    rec->id = id;
                    rec->conn = conn;
                    OTAddLast(__gOTClientContext + 8, rec);
                    closeIt = 0;
                } else {
                    PoolDeallocate(rec);
                }
            }
        }
        if (closeIt && conn) {
            CloseConnection(&conn);
            conn = 0;
        }
    }
    if (conn) {
        startup = (StartupProc)find_tvector(conn, "OTStartupConfigurator");
        if (startup)
            startup();
    }
}

void OTConfigScan(unsigned char doRegister)
{
    int i;

    dbg("OTConfigScan: called, register=", 0, doRegister);
    for (i = 0; kConfigurators[i].lib; i++)
        scan_one(kConfigurators[i].lib, kConfigurators[i].gestaltBit, i, doRegister);
    dbg("OTConfigScan: otan gestalt =", 0, __gOTGlobal);
}
