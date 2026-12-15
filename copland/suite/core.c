/*
 * CTS group "core": Toolbox basics every application relies on.
 */
#include <MacTypes.h>
#include <MacMemory.h>
#include <Resources.h>
#include <Files.h>
#include <Folders.h>
#include <Gestalt.h>
#include <Events.h>
#include <Fonts.h>
#include <string.h>
#include <stdio.h>
#include "cts.h"

static unsigned long rnd = 12345;
static unsigned long next_rnd(void)
{
    rnd = rnd * 1103515245UL + 12345;
    return rnd >> 8;
}

static void t_gestalt(void)
{
    long v;
    static const OSType sel[] = { 'sysv', 'cfrg', 'thds', 'otan', 'drag', 'appr', 'qdrw', 'tmgr' };
    int i;
    cts_begin("core.gestalt");
    if (Gestalt('sysv', &v))
        return (void)cts_fail("Gestalt('sysv') failed");
    for (i = 0; i < (int)(sizeof sel / sizeof sel[0]); i++) {
        long r = 0;
        OSErr e = Gestalt(sel[i], &r);
        cts_info("%c%c%c%c %s %lx", (char)(sel[i] >> 24), (char)(sel[i] >> 16),
                 (char)(sel[i] >> 8), (char)sel[i], e ? "absent" : "=", r);
    }
    cts_pass("sysv %lx", v);
}

static void t_ticks(void)
{
    unsigned long t0, t1;
    cts_begin("core.ticks");
    t0 = TickCount();
    while (TickCount() - t0 < 30 && TickCount() - t0 < 1000)
        cts_idle();
    t1 = TickCount();
    if (t1 - t0 < 30 || t1 - t0 > 300)
        return (void)cts_fail("30 ticks took %lu", t1 - t0);
    cts_pass("%lu ticks", t1 - t0);
}

/* many pointers and handles with patterns; resize; verify every byte */
static void t_memory(void)
{
    enum { N = 400 };
    static Ptr p[N];
    static Handle h[N];
    static long sz[N], hsz[N];
    int i, bad = 0;
    long j;

    cts_begin("core.memory");
    cts_info("FreeMem %ld MaxBlock %ld", FreeMem(), MaxBlock());
    for (i = 0; i < N; i++) {
        sz[i] = 1 + next_rnd() % 3000;
        p[i] = NewPtr(sz[i]);
        if (!p[i])
            return (void)cts_fail("NewPtr(%ld) #%d: MemError %d", sz[i], i, MemError());
        memset(p[i], (char)i, sz[i]);
        hsz[i] = 1 + next_rnd() % 3000;
        h[i] = NewHandle(hsz[i]);
        if (!h[i])
            return (void)cts_fail("NewHandle(%ld) #%d: MemError %d", hsz[i], i, MemError());
        memset(*h[i], (char)~i, hsz[i]);
    }
    for (i = 0; i < N; i += 2) {        /* free half, grow/shrink the rest */
        DisposePtr(p[i]); p[i] = 0;
        DisposeHandle(h[i]); h[i] = 0;
    }
    for (i = 1; i < N; i += 2) {
        long ns = 1 + next_rnd() % 6000, keep = ns < hsz[i] ? ns : hsz[i];
        SetHandleSize(h[i], ns);
        if (MemError())
            return (void)cts_fail("SetHandleSize(%ld) #%d: %d", ns, i, MemError());
        for (j = 0; j < keep; j++)
            if ((*h[i])[j] != (char)~i) { bad++; break; }
        memset(*h[i], (char)~i, ns);
        hsz[i] = ns;
    }
    CompactMem(maxSize);
    for (i = 1; i < N; i += 2) {
        for (j = 0; j < sz[i]; j++)
            if (p[i][j] != (char)i) { bad++; break; }
        for (j = 0; j < hsz[i]; j++)
            if ((*h[i])[j] != (char)~i) { bad++; break; }
        DisposePtr(p[i]);
        DisposeHandle(h[i]);
    }
    if (bad)
        return (void)cts_fail("%d blocks changed", bad);
    cts_pass("FreeMem %ld", FreeMem());
}

static void t_resource(void)
{
    Handle r;
    cts_begin("core.resource");
    r = Get1Resource('SIZE', -1);
    if (!r)
        return (void)cts_fail("Get1Resource('SIZE',-1): ResError %d", ResError());
    cts_pass("SIZE %ld bytes", GetHandleSize(r));
}

/* Office 98 reads font families with SetResLoad(false) + GetResource('FOND')
 * and then ReadPartialResource: Mac OS returns an empty handle. */
static void t_fond(void)
{
    static const char *names[] = { "\pTruth", "\pGeneva", "\pTimes New Roman", "\pChicago" };
    char line[200];
    int bad = 0;
    line[0] = 0;
    cts_begin("core.fond");
    for (int i = 0; i < 4; i++) {
        short fam = -1, n = -1;
        Handle hl, hn;
        OSErr el, en, ep = 1;
        GetFNum((ConstStr255Param)names[i], &fam);
        hl = GetResource('FOND', fam);
        el = ResError();
        SetResLoad(false);
        hn = GetResource('FOND', fam);
        en = ResError();
        SetResLoad(true);
        if (hn) {
            ReadPartialResource(hn, 0x34, &n, 2);
            ep = ResError();
        }
        snprintf(line + strlen(line), sizeof line - strlen(line),
                 "%d:%s/%d,%s/%d,%d/%d ", fam, hl ? "h" : "nil", el,
                 hn ? (*hn ? "h" : "empty") : "nil", en, n, ep);
        if (!hl || !hn)
            bad++;
    }
    {
        Handle h0 = GetResource('FOND', 0);
        snprintf(line + strlen(line), sizeof line - strlen(line), "FOND 0 (System): %s",
                 h0 ? "h" : "nil");
    }
    if (bad)
        return (void)cts_fail("GetResource('FOND') nil (family:ResLoad on/err,off/err,numAssoc/err): %s", line);
    cts_pass("%s", line);
}

static void t_files(void)
{
    short vref, ref;
    long dir, n, i;
    FSSpec s;
    OSErr e;
    static char out[65536], in[65536];

    cts_begin("core.files");
    if ((e = FindFolder(kOnSystemDisk, kPreferencesFolderType, kDontCreateFolder, &vref, &dir)))
        return (void)cts_fail("FindFolder prefs %d", e);
    e = FSMakeFSSpec(vref, dir, (const unsigned char *)"\pCTS scratch", &s);
    if (e == noErr)
        FSpDelete(&s);
    else if (e != fnfErr)
        return (void)cts_fail("FSMakeFSSpec %d", e);
    if ((e = FSpCreate(&s, 'CTS!', 'TEXT', 0)))
        return (void)cts_fail("FSpCreate %d", e);
    if ((e = FSpOpenDF(&s, fsRdWrPerm, &ref)))
        return (void)cts_fail("FSpOpenDF %d", e);
    for (i = 0; i < (long)sizeof out; i++)
        out[i] = (char)next_rnd();
    n = sizeof out;
    if ((e = FSWrite(ref, &n, out)) || n != (long)sizeof out)
        return (void)cts_fail("FSWrite %d n=%ld", e, n);
    SetFPos(ref, fsFromStart, 0);
    n = sizeof in;
    if ((e = FSRead(ref, &n, in)) || n != (long)sizeof in)
        return (void)cts_fail("FSRead %d n=%ld", e, n);
    FSClose(ref);
    if ((e = FSpDelete(&s)))
        return (void)cts_fail("FSpDelete %d", e);
    if (memcmp(in, out, sizeof in))
        return (void)cts_fail("data read back differs");
    cts_pass("64K written, read, deleted");
}

void group_core(void)
{
    t_gestalt();
    t_ticks();
    t_memory();
    t_resource();
    t_fond();
    t_files();
}
