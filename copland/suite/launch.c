/*
 * CTS group "launch": start applications (cfg launch=) one after another,
 * check each is still running after cfg.wait seconds, have the host take a
 * screenshot.  Apps are left running: later ones start on top of them, as a
 * user would.  Put the Watchdog first so a crashing app is terminated
 * instead of freezing the machine in the low-level debugger.
 */
#include <Processes.h>
#include <Files.h>
#include <Events.h>
#include <AppleEvents.h>
#include <string.h>
#include <stdio.h>
#include "cts.h"
#include "cfg.h"

static void p2c(const unsigned char *p, char *c, int max)
{
    int n = p[0] < max - 1 ? p[0] : max - 1;
    memcpy(c, p + 1, n);
    c[n] = 0;
}

/* is a process with this file still running? */
static int alive(const FSSpec *app, ProcessSerialNumber *psn_out)
{
    ProcessSerialNumber psn = { 0, kNoProcess };
    while (GetNextProcess(&psn) == noErr) {
        ProcessInfoRec info;
        FSSpec spec;
        memset(&info, 0, sizeof info);
        info.processInfoLength = sizeof info;
        info.processAppSpec = &spec;
        if (GetProcessInformation(&psn, &info) == noErr &&
            spec.vRefNum == app->vRefNum && spec.parID == app->parID &&
            !memcmp(spec.name, app->name, app->name[0] + 1)) {
            if (psn_out) *psn_out = psn;
            return 1;
        }
    }
    return 0;
}

static void processes(void)
{
    ProcessSerialNumber psn = { 0, kNoProcess };
    char line[400];
    int n = 0;
    line[0] = 0;
    while (GetNextProcess(&psn) == noErr && n < 20) {
        ProcessInfoRec info;
        Str255 name;
        char c[56];
        memset(&info, 0, sizeof info);
        info.processInfoLength = sizeof info;
        info.processName = name;
        if (GetProcessInformation(&psn, &info) == noErr) {
            unsigned long t = info.processType, k = info.processSignature;
            int l;
            p2c(name, c, 28);
            l = strlen(c);
            snprintf(c + l, sizeof c - l, " (%c%c%c%c/%c%c%c%c #%lu)",
                     (int)(t >> 24) & 0xff, (int)(t >> 16) & 0xff, (int)(t >> 8) & 0xff, (int)t & 0xff,
                     (int)(k >> 24) & 0xff, (int)(k >> 16) & 0xff, (int)(k >> 8) & 0xff, (int)k & 0xff,
                     (unsigned long)psn.lowLongOfPSN);
            if (strlen(line) + strlen(c) + 3 < sizeof line) {
                strcat(line, c);
                strcat(line, ", ");
            }
        }
        n++;
    }
    cts_info("processes: %s", line);
}

/* An Apple event round trip: any reply (even "not handled") shows the app
 * is taking events; none within 10 s means it is stuck, typically in a modal
 * alert.  The reply is queued and waited for here: on Copland, AESend with
 * kAEWaitReply ignores its timeout and blocks for ever on a stuck target. */
static volatile int answered;
static long answer_err;

static pascal OSErr on_answer(const AppleEvent *ae, AppleEvent *reply, long refcon)
{
    DescType t;
    Size n;
    (void)reply; (void)refcon;
    answer_err = 0;
    AEGetParamPtr(ae, keyErrorNumber, typeLongInteger, &t, &answer_err, sizeof answer_err, &n);
    answered = 1;
    return noErr;
}

static OSErr send_event(ProcessSerialNumber *psn, AEEventClass cls, AEEventID id);

static OSErr ping(ProcessSerialNumber *psn)
{
    return send_event(psn, 'CTS!', 'ping');
}

/* what an installer does right after LaunchApplication(launchContinue): send
   the new process an event, addressed by signature and by PSN, no reply */
static OSErr probe_send(DescType type, void *data, long size)
{
    AEAddressDesc target;
    AppleEvent ae, reply;
    OSErr e;
    if ((e = AECreateDesc(type, data, size, &target)))
        return e;
    e = AECreateAppleEvent('CTS!', 'prob', &target, kAutoGenerateReturnID, kAnyTransactionID, &ae);
    AEDisposeDesc(&target);
    if (e)
        return e;
    e = AESend(&ae, &reply, kAENoReply, kAENormalPriority, kNoTimeOut, 0, 0);
    AEDisposeDesc(&ae);
    return e;
}

static void ae_probe(FSSpec *spec, ProcessSerialNumber *psn)
{
    FInfo fi;
    OSErr es = -1, ep;
    unsigned long t = TickCount(), n = 0;
    if (FSpGetFInfo(spec, &fi) == noErr)
        es = probe_send(typeApplSignature, &fi.fdCreator, 4);
    ep = probe_send(typeProcessSerialNumber, psn, sizeof *psn);
    cts_info("aeprobe at once: by signature %d, by PSN %d", es, ep);
    /* retry, yielding with WaitNextEvent(no events) between tries */
    do {
        EventRecord ev;
        es = probe_send(typeApplSignature, &fi.fdCreator, 4);
        n++;
        if (es == -609 || es == -600)
            WaitNextEvent(0, &ev, 1, 0);
    } while ((es == -609 || es == -600) && TickCount() - t < 600);
    cts_info("aeprobe yielding: by signature %d after %lu tries, %lu ticks", es, n, TickCount() - t);
}

static OSErr send_event(ProcessSerialNumber *psn, AEEventClass cls, AEEventID id)
{
    static AEEventHandlerUPP upp;
    AEAddressDesc target;
    AppleEvent ae, reply;
    unsigned long t0;
    OSErr e;
    if (!upp) {
        upp = NewAEEventHandlerUPP(on_answer);
        AEInstallEventHandler(kCoreEventClass, kAEAnswer, upp, 0, false);
    }
    if ((e = AECreateDesc(typeProcessSerialNumber, psn, sizeof *psn, &target)))
        return e;
    e = AECreateAppleEvent(cls, id, &target, kAutoGenerateReturnID, kAnyTransactionID, &ae);
    AEDisposeDesc(&target);
    if (e)
        return e;
    answered = 0;
    reply.descriptorType = typeNull;
    reply.dataHandle = 0;
    e = AESend(&ae, &reply, kAEQueueReply | kAENeverInteract, kAENormalPriority, kNoTimeOut, 0, 0);
    AEDisposeDesc(&ae);
    if (e)
        return e;
    t0 = TickCount();
    while (!answered && TickCount() - t0 < 600)
        cts_idle();
    return answered ? (OSErr)answer_err : errAETimeout;
}

static void label_of(const char *path, char *out, int max)
{
    const char *b = strrchr(path, ':');
    int i, j = 0;
    b = b ? b + 1 : path;
    for (i = 0; b[i] && j < max - 1; i++)
        out[j++] = (b[i] == ' ' || (unsigned char)b[i] > 126) ? '_' : b[i];
    out[j] = 0;
}

void group_launch(void)
{
    int i;
    for (i = 0; i < cfg.nlaunch; i++) {
        char name[64], test[80];
        unsigned char p[256];
        FSSpec spec;
        LaunchParamBlockRec lp;
        OSErr e;
        unsigned long t0, last;
        int n = strlen(cfg.launch[i]);

        label_of(cfg.launch[i], name, sizeof name);
        snprintf(test, sizeof test, "launch.%s", name);
        {
            int k, nth = 1;
            for (k = 0; k < i; k++)
                if (!strcmp(cfg.launch[k], cfg.launch[i]))
                    nth++;
            if (nth > 1)
                snprintf(test + strlen(test), sizeof test - strlen(test), ".%d", nth);
        }
        cts_begin(test);
        if (n > 255) n = 255;
        p[0] = n;
        memcpy(p + 1, cfg.launch[i], n);
        if ((e = FSMakeFSSpec(0, 0, p, &spec))) {
            cts_fail("FSMakeFSSpec %d for %s", e, cfg.launch[i]);
            continue;
        }
        memset(&lp, 0, sizeof lp);
        lp.launchBlockID = extendedBlock;
        lp.launchEPBLength = extendedBlockLen;
        lp.launchControlFlags = launchContinue | launchNoFileFlags;
        lp.launchAppSpec = &spec;
        {
            /* Mac OS way to pass a first event: an 'oapp' to self, coerced to
               typeAppParameters (what Office's helpers do) */
            static AEDesc params;
            if (cfg.launchparams && !params.dataHandle) {
                AppleEvent ae;
                AEAddressDesc self;
                ProcessSerialNumber me = {0, kCurrentProcess};
                OSErr pe = AECreateDesc(typeProcessSerialNumber, &me, sizeof me, &self);
                if (!pe)
                    pe = AECreateAppleEvent(kCoreEventClass, kAEOpenApplication, &self,
                                            kAutoGenerateReturnID, kAnyTransactionID, &ae);
                if (!pe)
                    pe = AECoerceDesc(&ae, typeAppParameters, &params);
                cts_info("launchparams: coerce %d, %ld bytes", pe,
                         params.dataHandle ? GetHandleSize(params.dataHandle) : 0L);
            }
            if (cfg.launchparams && params.dataHandle) {
                HLock(params.dataHandle);
                lp.launchAppParameters = (AppParametersPtr)*params.dataHandle;
            }
        }
        t0 = last = TickCount();
        e = LaunchApplication(&lp);
        if (e) {
            cts_fail("LaunchApplication %d", e);
            continue;
        }
        cts_info("launched");
        if (cfg.aeprobe)
            ae_probe(&spec, &lp.launchProcessSN);
        if (cfg.run[i]) {
            /* a helper (another CTS): it reports its own tests and quits */
            while (TickCount() - t0 < (unsigned long)cfg.wait * 60 * 4 && alive(&spec, 0))
                cts_idle();
            if (alive(&spec, 0))
                cts_fail("still running after %d s", cfg.wait * 4);
            else
                cts_pass("ran and quit after %lu s", (TickCount() - t0) / 60);
            continue;
        }
        while (TickCount() - t0 < (unsigned long)cfg.wait * 60) {
            cts_idle();
            if (TickCount() - last >= 600) {
                last = TickCount();
                if (!alive(&spec, 0))
                    break;
                cts_info("running %lu s", (TickCount() - t0) / 60);
                processes();
            }
        }
        processes();
        cts_shot(name);
        {
            ProcessSerialNumber psn;
            if (!alive(&spec, &psn)) {
                cts_fail("not running after %lu s (quit, refused or crashed)", (TickCount() - t0) / 60);
                continue;
            }
            e = ping(&psn);
            if (e == errAETimeout) {
                cts_fail("running, but no answer to an Apple event in 10 s (modal alert or hung): see screenshot");
                continue;
            }
            if (e && e != errAEEventNotHandled && e != errAEReplyNotArrived)
                cts_info("Apple event check inconclusive (%d)", e);
            if (cfg.quit && strcmp(name, "Watchdog")) {
                /* a quit app's OT resources go with its process: the next
                 * launch of a networking app must still work */
                unsigned long tq = TickCount();
                send_event(&psn, kCoreEventClass, kAEQuitApplication);
                while (alive(&spec, 0) && TickCount() - tq < 30 * 60)
                    cts_idle();
                if (alive(&spec, 0)) {
                    cts_fail("does not quit within 30 s of a quit event");
                    continue;
                }
                cts_info("quit after %lu s", (TickCount() - tq) / 60);
            }
            cts_pass("running after %d s, answers Apple events (%d)", cfg.wait, e);
        }
    }
}
