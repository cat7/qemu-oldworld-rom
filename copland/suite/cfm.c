/*
 * CTS group "cfm": load every code fragment of the files given with load=
 * (full HFS paths) through GetDiskFragment and report the Code Fragment
 * Manager's error and the name it could not resolve.  Explains "cannot load
 * the shared libraries" alerts.  Application fragments are skipped (loading
 * them would run their initialisation).
 */
#include <Files.h>
#include <Resources.h>
#include <CodeFragments.h>
#include <Aliases.h>
#include <string.h>
#include <stdio.h>
#include "cts.h"
#include "cfg.h"

static unsigned long be32(const unsigned char *p)
{
    return ((unsigned long)p[0] << 24) | ((unsigned long)p[1] << 16) | (p[2] << 8) | p[3];
}

static void p2c(const unsigned char *p, char *c, int max)
{
    int n = p[0] < max - 1 ? p[0] : max - 1;
    memcpy(c, p + 1, n);
    c[n] = 0;
}

static void report(OSErr e, Str255 errName, Ptr mainAddr)
{
    char en[64];
    if (e) {
        p2c(errName, en, sizeof en);
        cts_fail("error %d, unresolved: %s", e, en);
    } else {
        cts_pass("loaded, main %08lx", (unsigned long)mainAddr);
    }
}

static void load_whole(FSSpec *spec, const char *what)
{
    char test[96];
    Str255 errName;
    CFragConnectionID conn;
    Ptr mainAddr = 0;
    OSErr e;

    snprintf(test, sizeof test, "cfmw.%s", what);
    cts_begin(test);
    errName[0] = 0;
    e = GetDiskFragment(spec, 0, 0, spec->name, kReferenceCFrag, &conn, &mainAddr, errName);
    report(e, errName, mainAddr);
}

static void load_by_name(Str63 name, const char *what)
{
    char test[96];
    Str255 errName;
    CFragConnectionID conn;
    Ptr mainAddr = 0;
    OSErr e;

    snprintf(test, sizeof test, "cfmn.%s", what);
    cts_begin(test);
    errName[0] = 0;
    e = GetSharedLibrary(name, kPowerPCCFragArch, kReferenceCFrag, &conn, &mainAddr, errName);
    report(e, errName, mainAddr);
}

/* every 'alis' resource of the file, resolved relative to the file (Office 98
   apps find their Office folder this way) */
static void resolve_aliases(FSSpec *spec, const char *what)
{
    int i, n = Count1Resources('alis');
    for (i = 1; i <= n; i++) {
        Handle h = Get1IndResource('alis', i);
        short id;
        ResType t;
        Str255 rname;
        char test[96], tn[64];
        FSSpec target;
        Boolean changed = 0;
        OSErr e;

        if (!h) continue;
        GetResInfo(h, &id, &t, rname);
        snprintf(test, sizeof test, "alis.%s.%d", what, id);
        cts_begin(test);
        HLock(h);
        e = ResolveAlias(spec, (AliasHandle)h, &target, &changed);
        HUnlock(h);
        if (e) {
            cts_fail("ResolveAlias %d", e);
        } else {
            p2c(target.name, tn, sizeof tn);
            cts_pass("-> vol %d dir %ld \"%s\"%s", target.vRefNum, target.parID, tn,
                     changed ? " (changed)" : "");
        }
    }
}

static void load_file(const char *path)
{
    unsigned char pp[256];
    FSSpec spec;
    short ref, save = CurResFile();
    Handle h;
    OSErr e;
    int n = strlen(path), i, count, off = 32, bad = 0, done = 0;
    Str63 first;
    char test[96];
    const char *b = strrchr(path, ':');

    snprintf(test, sizeof test, "cfm.%s", b ? b + 1 : path);
    for (i = 4; test[i]; i++)
        if (test[i] == ' ') test[i] = '_';
    if (n > 255) n = 255;
    pp[0] = n;
    memcpy(pp + 1, path, n);
    if ((e = FSMakeFSSpec(0, 0, pp, &spec)))
        return (void)(cts_begin(test), cts_fail("FSMakeFSSpec %d", e));
    ref = FSpOpenResFile(&spec, fsRdPerm);
    if (ref == -1)
        return (void)(cts_begin(test), cts_fail("no resource fork (%d)", ResError()));
    UseResFile(ref);
    resolve_aliases(&spec, test + 4);
    cts_begin(test);
    h = Get1Resource('cfrg', 0);
    if (!h) {
        CloseResFile(ref);
        UseResFile(save);
        return (void)cts_fail("no cfrg 0");
    }
    HLock(h);
    first[0] = 0;
    count = ((unsigned char)(*h)[30] << 8) | (unsigned char)(*h)[31];
    for (i = 0; i < count && off + 42 < GetHandleSize(h); i++) {
        const unsigned char *m = (const unsigned char *)*h + off;
        int size = (m[40] << 8) | m[41];
        unsigned char usage = m[22], where = m[23];
        char name[64];
        Str63 pname;
        Str255 errName;
        CFragConnectionID conn;
        Ptr mainAddr;

        p2c(m + 42, name, sizeof name);
        memcpy(pname, m + 42, m[42] + 1);
        if (be32(m) == 'pwpc' && where == 1 && usage != 1) {
            if (!first[0])
                memcpy(first, pname, pname[0] + 1);
            errName[0] = 0;
            e = GetDiskFragment(&spec, be32(m + 24), be32(m + 28), pname, kReferenceCFrag,
                                &conn, &mainAddr, errName);
            if (e) {
                char en[64];
                p2c(errName, en, sizeof en);
                cts_info("fragment %s: error %d, unresolved: %s", name, e, en);
                bad++;
            } else {
                done++;
            }
        }
        off += size ? size : 64;
    }
    HUnlock(h);
    CloseResFile(ref);
    UseResFile(save);
    if (bad)
        cts_fail("%d of %d fragments failed to load", bad, bad + done);
    else
        cts_pass("%d fragments loaded", done);
    if (first[0]) {
        /* the way Office 98 apps load their libraries: whole data fork, file name */
        load_whole(&spec, test + 4);
        /* the way a (weak) import finds it: by name on CFM's search path */
        load_by_name(first, test + 4);
    }
}

void group_cfm(void)
{
    int i;
    for (i = 0; i < cfg.nload; i++)
        load_file(cfg.load[i]);
}
