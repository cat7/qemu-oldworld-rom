/*
 * Copland test suite runner (CTS).  See cts.h for the output format and
 * host/cts.py for the host side.
 *
 * Optional "cts.cfg" in the app's folder, one key=value per line:
 *   groups=core,ot        groups to run (default: all)
 *   http=10.0.2.2:8471    host HTTP server for the TCP tests
 *   dns=example.com       name for the DNS tests (empty: skip them)
 *   repeat=10             rounds for the repeat tests
 *   launch=Vol:Folder:App start this app (may repeat; in order)
 *   load=Vol:Folder:Lib   load this library's fragments (group cfm; may repeat)
 *   wait=60               seconds each launched app must stay alive
 *   quit=1                quit each launched app (Apple event) after its check
 */
#include <Quickdraw.h>
#include <Fonts.h>
#include <Windows.h>
#include <Menus.h>
#include <TextEdit.h>
#include <Dialogs.h>
#include <Events.h>
#include <Processes.h>
#include <Files.h>
#include <CodeFragments.h>
#include <Gestalt.h>
#include <AppleEvents.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "cts.h"
#include "cfg.h"

struct cts_cfg cfg = { "", 0x0a000202UL, 8471, "", 10, {{0}}, 0, 60, {{0}}, 0 };

static char cur[64];
static int npass, nfail, nskip, open_test;

static void trap(const char *s)
{
    unsigned char p[256];
    int n = strlen(s);
    if (n > 250) n = 250;
    p[0] = n;
    memcpy(p + 1, s, n);
    __asm__ volatile("mr 3,%0\n\ttw 31,1,1" : : "r"(p) : "r3", "memory");
}

static void vsay(const char *pre, const char *fmt, va_list ap)
{
    char b[256];
    int n = snprintf(b, sizeof b, "CTS %s", pre);
    if (n < 0 || n >= (int)sizeof b) n = 0;
    vsnprintf(b + n, sizeof b - n, fmt, ap);
    trap(b);
}

void cts_say(const char *fmt, ...)
{
    va_list ap; va_start(ap, fmt); vsay("", fmt, ap); va_end(ap);
}

void cts_begin(const char *test)
{
    snprintf(cur, sizeof cur, "%s%s", cfg.prefix, test);
    open_test = 1;
    cts_say("BEGIN %s", cur);
}

void cts_info(const char *fmt, ...)
{
    char pre[80];
    va_list ap;
    snprintf(pre, sizeof pre, "INFO %s ", cur);
    va_start(ap, fmt); vsay(pre, fmt, ap); va_end(ap);
}

int cts_pass(const char *fmt, ...)
{
    char pre[80];
    va_list ap;
    snprintf(pre, sizeof pre, "PASS %s ", cur);
    va_start(ap, fmt); vsay(pre, fmt, ap); va_end(ap);
    npass++; open_test = 0;
    return 1;
}

int cts_fail(const char *fmt, ...)
{
    char pre[80];
    va_list ap;
    snprintf(pre, sizeof pre, "FAIL %s ", cur);
    va_start(ap, fmt); vsay(pre, fmt, ap); va_end(ap);
    nfail++; open_test = 0;
    return 0;
}

int cts_skip(const char *fmt, ...)
{
    char pre[80];
    va_list ap;
    snprintf(pre, sizeof pre, "SKIP %s ", cur);
    va_start(ap, fmt); vsay(pre, fmt, ap); va_end(ap);
    nskip++; open_test = 0;
    return 1;
}

void cts_shot(const char *label)
{
    unsigned long t = TickCount();
    cts_say("SHOT %s", label);
    while (TickCount() - t < 300)       /* host polls every 2 s */
        cts_idle();
}

void cts_done(void)
{
    cts_say("DONE %d %d %d", npass, nfail, nskip);
}

static void c2p(const char *c, unsigned char *p)
{
    int n = strlen(c);
    if (n > 255) n = 255;
    p[0] = n;
    memcpy(p + 1, c, n);
}

Fn8 cts_sym(const char *lib, const char *sym)
{
    Str63 plib;
    Str255 psym, err;
    Ptr main_, addr = 0;
    CFragConnectionID conn;
    CFragSymbolClass cls;
    OSErr e;

    c2p(lib, plib);
    e = GetSharedLibrary(plib, kPowerPCCFragArch, kReferenceCFrag, &conn, &main_, err);
    if (e) {
        cts_info("no library %s (%d)", lib, e);
        return 0;
    }
    c2p(sym, psym);
    e = FindSymbol(conn, psym, &addr, &cls);
    if (e) {
        cts_info("no symbol %s:%s (%d)", lib, sym, e);
        return 0;
    }
    return (Fn8)addr;
}

void cts_idle(void)
{
    EventRecord ev;
    if (WaitNextEvent(everyEvent, &ev, 1, 0) && ev.what == kHighLevelEvent)
        AEProcessAppleEvent(&ev);
}

unsigned long cts_ticks(void)
{
    return TickCount();
}

/* ---- configuration ---- */

static int want(const char *g)
{
    const char *p = cfg.groups;
    int n = strlen(g);
    if (!*p)
        return 1;
    while (*p) {
        if (!strncmp(p, g, n) && (p[n] == 0 || p[n] == ','))
            return 1;
        while (*p && *p != ',') p++;
        if (*p) p++;
    }
    return 0;
}

static void read_cfg(void)
{
    ProcessSerialNumber psn = { 0, kCurrentProcess };
    ProcessInfoRec info;
    FSSpec app, f;
    short ref;
    char buf[4096], *line, *next;
    long n = sizeof buf - 1;

    memset(&info, 0, sizeof info);
    info.processInfoLength = sizeof info;
    info.processAppSpec = &app;
    if (GetProcessInformation(&psn, &info) ||
        FSMakeFSSpec(app.vRefNum, app.parID, (const unsigned char *)"\pcts.cfg", &f) ||
        FSpOpenDF(&f, fsRdPerm, &ref))
        return;
    FSRead(ref, &n, buf);
    FSClose(ref);
    buf[n] = 0;
    for (line = buf; line && *line; line = next) {
        char *eq, *end;
        next = strpbrk(line, "\r\n");
        if (next) *next++ = 0;
        eq = strchr(line, '=');
        if (!eq) continue;
        *eq++ = 0;
        if (!strcmp(line, "groups"))
            snprintf(cfg.groups, sizeof cfg.groups, "%s", eq);
        else if (!strcmp(line, "dns"))
            snprintf(cfg.dns, sizeof cfg.dns, "%s", eq);
        else if (!strcmp(line, "repeat"))
            cfg.repeat = strtol(eq, 0, 10);
        else if (!strcmp(line, "quit"))
            cfg.quit = strtol(eq, 0, 10);
        else if (!strcmp(line, "wait"))
            cfg.wait = strtol(eq, 0, 10);
        else if (!strcmp(line, "load") && *eq && cfg.nload < 24)
            snprintf(cfg.load[cfg.nload++], sizeof cfg.load[0], "%s", eq);
        else if ((!strcmp(line, "launch") || !strcmp(line, "run")) && *eq && cfg.nlaunch < 12) {
            cfg.run[cfg.nlaunch] = line[0] == 'r';
            snprintf(cfg.launch[cfg.nlaunch++], sizeof cfg.launch[0], "%s", eq);
        }
        else if (!strcmp(line, "prefix"))
            snprintf(cfg.prefix, sizeof cfg.prefix, "%s", eq);
        else if (!strcmp(line, "aeprobe"))
            cfg.aeprobe = strtol(eq, 0, 10);
        else if (!strcmp(line, "launchparams"))
            cfg.launchparams = strtol(eq, 0, 10);
        else if (!strcmp(line, "helper"))
            cfg.helper = strtol(eq, 0, 10);
        else if (!strcmp(line, "http")) {
            unsigned long a = 0;
            int i;
            for (i = 0; i < 4; i++) {
                a = (a << 8) | (strtoul(eq, &end, 10) & 0xff);
                eq = end + (*end == '.');
            }
            cfg.http_host = a;
            if (*end == ':')
                cfg.http_port = strtoul(end + 1, 0, 10);
        }
    }
}

int main(void)
{
    long sysv = 0;

    InitGraf(&qd.thePort); InitFonts(); InitWindows(); InitMenus();
    TEInit(); InitDialogs(0); InitCursor();
    FlushEvents(everyEvent, 0);

    Gestalt('sysv', &sysv);
    read_cfg();
    if (!cfg.helper)
        cts_say("START sysv=%lx", sysv);
    if (!cfg.helper) cts_say("CONFIG groups=%s http=%lx:%d dns=%s repeat=%d",
            cfg.groups[0] ? cfg.groups : "all", cfg.http_host, cfg.http_port,
            cfg.dns, cfg.repeat);

    if (want("core"))
        group_core();
    if (want("ot"))
        group_ot();
    if (cfg.nload)
        group_cfm();
    if (cfg.nlaunch)
        group_launch();
    if (open_test)
        cts_fail("test ended without a result");
    if (!cfg.helper)
        cts_done();
    return 0;
}
