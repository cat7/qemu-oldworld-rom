/*
 * Watchdog for Copland D11E4.
 *
 * Copland runs every Toolbox application as a cooperative task: only one of
 * them may run at a time, and one that never calls WaitNextEvent freezes all
 * the others.  The microkernel itself still schedules preemptively, so a
 * preemptive task can see and stop the culprit.
 *
 *   heartbeat  this application's event loop (WaitNextEvent every 0.5 s,
 *              also in the background) counts gBeat up and refreshes the
 *              process list.  If another application hogs the cooperative
 *              world, gBeat stops.
 *   watcher    a preemptive kernel task in this application's process.  Every
 *              0.5 s it adds up the CPU time of each application's tasks.
 *              When gBeat has not moved for kStallMs, the application that
 *              used most of the CPU since the last beat (at least kHogPct) is
 *              stopped.  The Finder and the watchdog itself are never stopped.
 *   crashes    a D11E4 debug build sends every unhandled exception to its
 *              low-level nub, which waits for a host on the modem port: the
 *              machine freezes.  The watchdog switches the nub off
 *              (KernelDebugUtil 'LNUB'); the kernel then terminates the
 *              crashed task itself.  (A registered debugger is not asked for
 *              tasks that have an exception handler, and every application
 *              has one.)  The watcher registers itself as the system
 *              debugger only while it stops a hung application (the DS calls
 *              below need it) and passes every exception on: deciding for
 *              the system ends tasks that Copland would have cleaned up
 *              itself (e.g. cooperative interrupt exceptions in the Finder,
 *              leaving dead windows on screen).
 *
 * Stopping a hung application: KillProcess answers kernelIDErr on D11E4, and
 * TerminateTask from outside takes the application's memory away while the
 * Toolbox still uses it (kernel page fault).  Instead the spinning task is
 * held, an illegal instruction is written at its PC and it is released: it
 * then crashes in its own context and is terminated like any crashed
 * application.  Once it is gone the instruction is put back (it may be in a
 * shared library).
 *
 * The window lists the applications with their CPU share and the last action.
 *
 * Kernel calls and structures are from "Microkernel & Core System Services"
 * (D11E4 draft, 4/96); the Process Manager calls are not documented there:
 *   GetKernelProcessIDFromPSN(const PSN *, KernelProcessID *)
 *   KillProcess(const PSN *)
 */
#include <Quickdraw.h>
#include <Fonts.h>
#include <Windows.h>
#include <Menus.h>
#include <TextEdit.h>
#include <Dialogs.h>
#include <Events.h>
#include <Processes.h>
#include <Memory.h>
#include <TextUtils.h>
#include <ToolUtils.h>
#include <Sound.h>
#include <string.h>

/* ---- microkernel (no headers for these in Retro68) ---- */
typedef struct OpaqueTaskID *TaskID;
typedef struct OpaqueKernelProcessID *KernelProcessID;
typedef unsigned long long AbsTime;
typedef OSStatus (*TaskProc)(void *parameter);

typedef struct {
    OSType          name;
    KernelProcessID owningKernelProcess;
    UInt32          options;
    UInt32          priority;
    OSType          taskState;
    OSType          swiState;
    Boolean         isTerminating;
    Boolean         reserved2[3];
    UInt32          softwareInterrupts;
    void           *stackLimit;
    UInt32          stackSize;
    AbsTime         creationTime;
    AbsTime         cpuTime;
    void           *reserved;
    char            slack[64];          /* in case D11E4's structure is larger */
} TaskInformation;

enum { kTaskInformationVersion = 1 };

extern OSStatus CreateTask(OSType name, KernelProcessID owner, TaskProc entry, void *param,
                           void *stackBase, UInt32 stackSize, const void *notification,
                           UInt32 options, TaskID *task);
typedef struct OpaqueAddressSpaceID *AddressSpaceID;
typedef struct OpaqueMessageID *MessageID;
typedef struct OpaqueDSMemoryAccessID *DSMemoryAccessID;
enum { kTaskOnly = 0 };
enum { kIllegalInstructionException = 1, kTaskCreationException = 16 };

typedef struct {                        /* "Exception Handling Reference" */
    UInt32 ctrHi, ctr, lrHi, lr, pcHi, pc;
    UInt32 cr, xer, msr, exceptKind, dsisr;
    UInt32 darHi, dar, resHi, res;
} MachineInformation;

typedef struct {
    TaskID          exceptedTaskID;
    KernelProcessID exceptedKernelProcessID;
    AddressSpaceID  exceptedAddressSpaceID;
    MessageID       exceptionID;
    UInt32          theKind;
    MachineInformation *machineState;
    void           *registerImage;
    void           *FPUImage;
    void           *info;
    char            slack[64];
} DSExceptionRecord;

typedef struct { OSType kernelState; void *PC; void *SP; } DSKernelState;
typedef struct { DSKernelState taskState, swiState; } DSTaskState;

extern OSStatus DSRegisterDebugger(void);
extern OSStatus DSUnregisterDebugger(void);
extern OSStatus DSWaitForException(DSExceptionRecord *rec, long timeLimit);
extern OSStatus DSResumeFromException(MessageID id, OSStatus status);
extern OSStatus DSGetTaskState(TaskID task, DSTaskState *state);
extern OSStatus DSHoldTasks(TaskID task, UInt32 scope);
extern OSStatus DSReleaseTasks(TaskID task, UInt32 scope);
extern OSStatus DSReadMemory(AddressSpaceID space, void *src, void *dst, UInt32 n);
extern OSStatus DSCreateMemoryAccess(AddressSpaceID space, void *dst, DSMemoryAccessID *acc);
extern OSStatus DSDeleteMemoryAccess(DSMemoryAccessID acc);
extern OSStatus DSWriteMemory(DSMemoryAccessID acc, void *dst, void *src, UInt32 n);
extern AddressSpaceID CurrentAddressSpaceID(void);

/* KernelDebugUtil(0, block) with block = { 'LNUB', flags, 0, 0, 0, 0 } calls
   ConfigureLowLevelNub(flags) in KernelCore: bit 0 sends unhandled
   exceptions to the low-level nub, bit 2 is noZombieMode.  With bit 0 clear,
   RunExceptionHandler returns kernelExceptionErr and the task is terminated
   in its own exception, as the documentation describes for "no debugger". */
extern OSStatus KernelDebugUtil(UInt32 zero, void *block);
static OSStatus gNubErr = 1;
extern OSStatus GetTaskInformation(TaskID task, UInt32 version, TaskInformation *info);
extern OSStatus GetTasksInKernelProcess(KernelProcessID kp, UInt32 requested, UInt32 *total,
                                        TaskID *tasks);
extern KernelProcessID CurrentKernelProcessID(void);
extern OSStatus DelayFor(long duration);          /* > 0: milliseconds */
typedef struct { UInt32 hi, lo; } AbsoluteTimeRec;
extern AbsoluteTimeRec UpTime(void);   /* a struct: returned through a hidden pointer */

static AbsTime now_abs(void)
{
    AbsoluteTimeRec t = UpTime();
    return ((AbsTime)t.hi << 32) | t.lo;
}
extern OSStatus GetKernelProcessIDFromPSN(const ProcessSerialNumber *psn, KernelProcessID *kp);
extern OSStatus KillProcess(const ProcessSerialNumber *psn);

/* ---- shared between the event loop and the watcher task ---- */
enum { kMaxProcs = 24, kMaxTasks = 16, kStallMs = 20000, kHogPct = 60, kTickMs = 500 };

typedef struct {
    ProcessSerialNumber psn;
    KernelProcessID kp;
    OSType          sig;
    Str31           name;
    Boolean         protect;            /* Finder, ourselves */
    /* written by the watcher */
    AbsTime         cpu;                /* total CPU of its tasks, last sample */
    AbsTime         cpuAtBeat;          /* at the last heartbeat */
    UInt32          pct;                /* share of the last sample interval */
    UInt32          ntasks;
} Proc;

static volatile UInt32 gBeat;
static Proc gProc[kMaxProcs];
static volatile UInt32 gNProc;
static volatile Boolean gListBusy;      /* event loop is rewriting gProc */
static volatile Boolean gQuit;
static volatile UInt32 gTaskState;      /* diagnostics: 0 none, 1 running, 2 failed */
static OSStatus gTaskErr;
static Str255 gAction;                  /* last thing the watcher did */
static volatile Boolean gActionNew;
static OSType gSampleState;             /* a taskState seen, to check the layout */
static volatile long gFront = -1;       /* gProc index of the front process at the last beat */

/* diagnostics, found in a RAM dump by its magic */
static struct {
    char   magic[8];
    UInt32 ticks, beatsSeen, stallMs, nproc, perMs, decision, front;
    UInt32 cpuMs[kMaxProcs];
    UInt32 tiRaw[31];
    UInt32 dbgErr, exceptions, created, lastKind, lastPC, lastTask, plantPC, plantErr, plantState;
} gDiag = { "WDOGDIAG" };

static volatile Boolean gDebugger;      /* registered as the system debugger */

/* an illegal instruction planted in a hung task */
static struct {
    TaskID           task;
    void            *pc;
    UInt32           orig;
    AddressSpaceID   space;
    DSMemoryAccessID acc;
    Proc            *proc;
    Boolean          active;
} gPlant;


static void pstrcpy(unsigned char *d, const unsigned char *s)
{
    memcpy(d, s, s[0] + 1);
}

static void pcat(unsigned char *d, const char *s)
{
    while (*s && d[0] < 254)
        d[++d[0]] = *s++;
}

static void pcatp(unsigned char *d, const unsigned char *s)
{
    int i;
    for (i = 1; i <= s[0] && d[0] < 254; i++)
        d[++d[0]] = s[i];
}

static void pcatn(unsigned char *d, long n)
{
    Str255 t;
    NumToString(n, t);
    pcatp(d, t);
}

/* ---- watcher (preemptive: no Toolbox calls) ---- */

static AbsTime proc_cpu(Proc *p)
{
    TaskID tasks[kMaxTasks];
    UInt32 total = 0, i, n;
    AbsTime sum = 0;
    TaskInformation ti;

    if (GetTasksInKernelProcess(p->kp, kMaxTasks, &total, tasks) != noErr)
        return p->cpu;
    n = total < kMaxTasks ? total : kMaxTasks;
    p->ntasks = total;
    for (i = 0; i < n; i++) {
        memset(&ti, 0, sizeof ti);
        if (GetTaskInformation(tasks[i], kTaskInformationVersion, &ti) == noErr) {
            sum += ti.cpuTime;
            gSampleState = ti.taskState;
            if (i == 0 && p == &gProc[0])
                memcpy(gDiag.tiRaw, &ti, sizeof gDiag.tiRaw);
        }
    }
    return sum;
}

/* the task of a process that is using the CPU now */
static TaskID busiest_task(Proc *p)
{
    TaskID tasks[kMaxTasks], best = 0;
    AbsTime before[kMaxTasks], most = 0;
    UInt32 total = 0, i, n;
    TaskInformation ti;

    if (GetTasksInKernelProcess(p->kp, kMaxTasks, &total, tasks) != noErr)
        return 0;
    n = total < kMaxTasks ? total : kMaxTasks;
    for (i = 0; i < n; i++) {
        memset(&ti, 0, sizeof ti);
        before[i] = GetTaskInformation(tasks[i], kTaskInformationVersion, &ti) == noErr ?
                    ti.cpuTime : 0;
    }
    DelayFor(200);
    for (i = 0; i < n; i++) {
        memset(&ti, 0, sizeof ti);
        if (GetTaskInformation(tasks[i], kTaskInformationVersion, &ti) == noErr &&
            ti.cpuTime - before[i] > most) {
            most = ti.cpuTime - before[i];
            best = tasks[i];
        }
    }
    return best;
}

static void wait_ms(long ms);

static void say(const char *a, const unsigned char *name, const char *b)
{
    gAction[0] = 0;
    pcat(gAction, a);
    if (name)
        pcatp(gAction, name);
    pcat(gAction, b);
}

/* make a hung application crash in its own context */
static void stop_task(Proc *hog, UInt32 stallMs);

static void stop_hog(Proc *hog, UInt32 stallMs)
{
    if (hog->protect) {
        say("Not stopping ", hog->name, " (protected), although it hangs the system.");
        gActionNew = true;
        return;
    }
    if (gPlant.active)
        return;
    if (gDebugger) {                    /* already registered (WDOG_DIAG) */
        stop_task(hog, stallMs);
        return;
    }
    gDiag.dbgErr = DSRegisterDebugger();
    if (gDiag.dbgErr != noErr) {
        say("Cannot stop ", hog->name, ": cannot register as the debugger, error ");
        pcatn(gAction, (long)gDiag.dbgErr);
        gActionNew = true;
        return;
    }
    gDebugger = true;
    stop_task(hog, stallMs);
    gDebugger = false;
    DSUnregisterDebugger();
}

static void stop_task(Proc *hog, UInt32 stallMs)
{
    static const UInt32 illegal = 0;
    DSTaskState st;
    TaskID t;
    OSStatus e;

    t = busiest_task(hog);
    if (!t) {
        say("Cannot stop ", hog->name, ": no busy task found.");
        gActionNew = true;
        return;
    }
    e = DSHoldTasks(t, kTaskOnly);
    if (e == noErr) {
        memset(&st, 0, sizeof st);
        e = DSGetTaskState(t, &st);
        gDiag.plantState = st.taskState.kernelState;
        gDiag.plantPC = (UInt32)st.taskState.PC;
        if (e == noErr && !st.taskState.PC)
            e = paramErr;
        if (e == noErr) {
            gPlant.task = t;
            gPlant.pc = st.taskState.PC;
            gPlant.proc = hog;
            gPlant.space = CurrentAddressSpaceID();
            e = DSReadMemory(gPlant.space, gPlant.pc, &gPlant.orig, 4);
            if (e == noErr)
                e = DSCreateMemoryAccess(gPlant.space, gPlant.pc, &gPlant.acc);
            if (e == noErr) {
                gPlant.active = true;
                e = DSWriteMemory(gPlant.acc, gPlant.pc, (void *)&illegal, 4);
                if (e != noErr) {
                    gPlant.active = false;
                    DSDeleteMemoryAccess(gPlant.acc);
                }
            }
        }
        DSReleaseTasks(t, kTaskOnly);
    }
    gDiag.plantErr = e;
    if (e == noErr && gPlant.active) {
        /* wait for the task to crash, then put the instruction back if
           the code is still there */
        TaskInformation ti;
        UInt32 cur, k;
        for (k = 0; k < 300; k++) {
            wait_ms(10);
            memset(&ti, 0, sizeof ti);
            if (GetTaskInformation(t, kTaskInformationVersion, &ti) != noErr || ti.isTerminating)
                break;
        }
        if (gPlant.active) {
            if (DSReadMemory(gPlant.space, gPlant.pc, &cur, 4) == noErr && cur == illegal)
                DSWriteMemory(gPlant.acc, gPlant.pc, &gPlant.orig, 4);
            DSDeleteMemoryAccess(gPlant.acc);
            gPlant.active = false;
            gDiag.decision |= k < 300 ? 0x100 : 0x200;
        }
        if (k >= 300) {
            say("Could not stop ", hog->name, ": it did not crash.");
            gActionNew = true;
            return;
        }
        say("Force-quit ", hog->name, ": no response for ");
        pcatn(gAction, stallMs / 1000);
        pcat(gAction, " s.");
        gActionNew = true;
        return;
    }
    if (e != noErr) {
        say("Cannot stop ", hog->name, ", error ");
        pcatn(gAction, e);
        gActionNew = true;
        return;
    }
    say("Stopping ", hog->name, ": no response for ");
    pcatn(gAction, stallMs / 1000);
    pcat(gAction, " s");
    gActionNew = true;
}

#ifdef WDOG_DIAG
/* test builds: record every exception (found in RAM by "WDOGEXCP") */
static struct {
    char magic[8];
    UInt32 n;
    struct { UInt32 kind, pc, lr, dar, task, kp, space; char fn[36]; } e[8];
} gExc = { "WDOGEXCP" };

static void exc_name(AddressSpaceID sp, UInt32 pc, char *out)
{
    UInt32 buf[64], a = pc & ~3, k, j;
    out[0] = 0;
    for (k = 0; k < 64; k++, a += sizeof buf) {      /* up to 16 KB ahead */
        if (DSReadMemory(sp, (void *)a, buf, sizeof buf) != noErr)
            return;
        for (j = 0; j + 1 < 64; j++)
            if (buf[j] == 0 && (buf[j + 1] >> 16) == 0x0000 && (buf[j + 1] & 0xff00) == 0x2000) {
                unsigned char t[96];
                UInt32 o;
                if (DSReadMemory(sp, (void *)(a + 4 * j + 8), t, sizeof t) != noErr)
                    return;
                for (o = 0; o + 2 < 64; o++) {
                    UInt32 ln = (t[o] << 8) | t[o + 1], c;
                    if (ln > 2 && ln < 34 && o + 2 + ln <= sizeof t) {
                        for (c = 0; c < ln && t[o + 2 + c] > 32 && t[o + 2 + c] < 127; c++)
                            ;
                        if (c == ln) {
                            memcpy(out, t + o + 2, ln);
                            out[ln] = 0;
                            return;
                        }
                    }
                }
                return;
            }
    }
}
#endif

/* one exception from DSWaitForException: never decide for the system */
static void handle_exception(DSExceptionRecord *r)
{
    if (r->theKind == kTaskCreationException) {
        gDiag.created++;
        DSResumeFromException(r->exceptionID, noErr);
        return;
    }
    gDiag.exceptions++;
    gDiag.lastKind = r->theKind;
    gDiag.lastPC = r->machineState ? r->machineState->pc : 0;
    gDiag.lastTask = (UInt32)r->exceptedTaskID;
#ifdef WDOG_DIAG
    {
        UInt32 i = gExc.n++ % 8;
        gExc.e[i].kind = r->theKind;
        gExc.e[i].pc = gDiag.lastPC;
        gExc.e[i].lr = r->machineState ? r->machineState->lr : 0;
        gExc.e[i].dar = r->machineState ? r->machineState->dar : 0;
        gExc.e[i].task = (UInt32)r->exceptedTaskID;
        gExc.e[i].kp = (UInt32)r->exceptedKernelProcessID;
        gExc.e[i].space = (UInt32)r->exceptedAddressSpaceID;
        exc_name(r->exceptedAddressSpaceID, gDiag.lastPC, gExc.e[i].fn);
    }
#endif
    DSResumeFromException(r->exceptionID, -1);      /* to its own handlers */
}

/* wait ms milliseconds, handling exceptions meanwhile */
static void wait_ms(long ms)
{
    DSExceptionRecord r;
    AbsTime end, now;

    if (!gDebugger) {
        DelayFor(ms);
        return;
    }
    end = now_abs() + (AbsTime)ms * gDiag.perMs;
    for (;;) {
        now = now_abs();
        if (now >= end)
            return;
        memset(&r, 0, sizeof r);
        if (DSWaitForException(&r, (long)((end - now) / gDiag.perMs) + 1) == noErr && r.exceptionID)
            handle_exception(&r);
    }
}

static OSStatus watcher(void *unused)
{
    UInt32 lastBeat, i, n;
    AbsTime now, last, beatTime, perMs, a;

    (void)unused;
    /* time-base units per millisecond (UpTime and cpuTime use them) */
    a = now_abs();
    DelayFor(200);
    perMs = (now_abs() - a) / 200;
    if (!perMs)
        perMs = 1;
    gDiag.perMs = (UInt32)perMs;
#ifdef WDOG_DIAG
    gDiag.dbgErr = DSRegisterDebugger();
    gDebugger = gDiag.dbgErr == noErr;
#endif
    gTaskState = 1;
    lastBeat = gBeat;
    last = beatTime = now_abs();
    while (!gQuit) {
        wait_ms(kTickMs);
        gDiag.ticks++;
        if (gListBusy)
            continue;
        now = now_abs();
        n = gNProc;
        for (i = 0; i < n; i++) {
            Proc *p = &gProc[i];
            AbsTime c = proc_cpu(p);
            p->pct = (now > last && c >= p->cpu) ? (UInt32)((c - p->cpu) * 100 / (now - last)) : 0;
            p->cpu = c;
            gDiag.cpuMs[i] = (UInt32)(c / perMs);
        }
        gDiag.nproc = n;
        last = now;
        if (gBeat != lastBeat) {                /* the cooperative world is alive */
            lastBeat = gBeat;
            gDiag.beatsSeen++;
            beatTime = now;
            for (i = 0; i < n; i++)
                gProc[i].cpuAtBeat = gProc[i].cpu;
            continue;
        }
        gDiag.stallMs = (UInt32)((now - beatTime) / perMs);
        if ((now - beatTime) / perMs >= kStallMs) {
            AbsTime stall = now - beatTime, most = 0;
            Proc *hog = 0;
            for (i = 0; i < n; i++) {
                AbsTime d = gProc[i].cpu - gProc[i].cpuAtBeat;
                if (d > most) {
                    most = d;
                    hog = &gProc[i];
                }
            }
            gDiag.front = gFront;
            if (hog && most * 100 / stall >= kHogPct) {
                gDiag.decision = 1;
                stop_hog(hog, (UInt32)(stall / perMs));
            } else if (gFront >= 0 && gFront < (long)n) {
                /* no usable CPU figures: the frontmost application is the
                   one that took the last click or key */
                gDiag.decision = 2;
                stop_hog(&gProc[gFront], (UInt32)(stall / perMs));
            } else
                gDiag.decision = 3;
            beatTime = now;                     /* wait a full period before acting again */
            for (i = 0; i < n; i++)
                gProc[i].cpuAtBeat = gProc[i].cpu;
        }
    }
    gTaskState = 0;
    return noErr;
}

/* ---- event loop side (cooperative) ---- */

static ProcessSerialNumber gSelf;

static void refresh_procs(void)
{
    ProcessSerialNumber psn = { 0, kNoProcess };
    ProcessInfoRec info;
    Str31 name;
    Proc tmp[kMaxProcs];
    UInt32 n = 0, i, j;
    Boolean same;

    while (n < kMaxProcs && GetNextProcess(&psn) == noErr) {
        memset(&info, 0, sizeof info);
        info.processInfoLength = sizeof info;
        info.processName = name;
        name[0] = 0;
        if (GetProcessInformation(&psn, &info) != noErr)
            continue;
        memset(&tmp[n], 0, sizeof tmp[n]);
        tmp[n].psn = psn;
        tmp[n].sig = info.processSignature;
        pstrcpy(tmp[n].name, name);
        if (GetKernelProcessIDFromPSN(&psn, &tmp[n].kp) != noErr)
            tmp[n].kp = (KernelProcessID)psn.highLongOfPSN;
        SameProcess(&psn, &gSelf, &same);
        tmp[n].protect = same || info.processSignature == 'MACS' ||
                         info.processType == 'FNDR';
        n++;
    }
    /* keep the watcher's CPU history for processes we already knew */
    for (i = 0; i < n; i++)
        for (j = 0; j < gNProc; j++)
            if (gProc[j].psn.lowLongOfPSN == tmp[i].psn.lowLongOfPSN &&
                gProc[j].psn.highLongOfPSN == tmp[i].psn.highLongOfPSN) {
                tmp[i].cpu = gProc[j].cpu;
                tmp[i].cpuAtBeat = gProc[j].cpuAtBeat;
                tmp[i].pct = gProc[j].pct;
                tmp[i].ntasks = gProc[j].ntasks;
            }
    gListBusy = true;
    memcpy(gProc, tmp, sizeof(Proc) * n);
    gNProc = n;
    gListBusy = false;
}

static WindowPtr gWin;

static void draw(void)
{
    Str255 s;
    UInt32 i;
    short y = 16;
    Rect r;

    SetPort(gWin);
    r = gWin->portRect;
    EraseRect(&r);
    TextFont(kFontIDGeneva);
    TextSize(9);
    s[0] = 0;
    pcat(s, gTaskState == 1 ? "Watching: an application that hangs the others for " :
            "Watcher task not running, error ");
    if (gTaskState == 1) {
        pcatn(s, kStallMs / 1000);
        pcat(s, " s is force-quit.");
        MoveTo(8, y); DrawString(s); y += 12;
        s[0] = 0;
        if (gNubErr == noErr)
            pcat(s, "Low-level debugger off: a crashed application is closed.");
        else {
            pcat(s, "Could not switch the low-level debugger off (error ");
            pcatn(s, (long)gNubErr);
            pcat(s, "): crashes freeze the machine.");
        }

    } else
        pcatn(s, gTaskErr);
    MoveTo(8, y); DrawString(s); y += 16;
    for (i = 0; i < gNProc; i++) {
        Proc *p = &gProc[i];
        s[0] = 0;
        pcatp(s, p->name);
        MoveTo(8, y); DrawString(s);
        s[0] = 0;
        pcatn(s, p->pct); pcat(s, "% CPU, ");
        pcatn(s, p->ntasks); pcat(s, p->ntasks == 1 ? " task" : " tasks");
        if (p->protect) pcat(s, ", protected");
        MoveTo(170, y); DrawString(s);
        y += 12;
    }
    y += 6;
    MoveTo(8, y);
    if (gAction[0])
        DrawString(gAction);
    else {
        s[0] = 0;
        pcat(s, "No action taken.  Task state sample: ");
        if (gSampleState) {
            s[++s[0]] = gSampleState >> 24; s[++s[0]] = gSampleState >> 16;
            s[++s[0]] = gSampleState >> 8;  s[++s[0]] = gSampleState;
        }
        DrawString(s);
    }
}

int main(void)
{
    EventRecord ev;
    Rect r;
    TaskID task;
    UInt32 lastDraw = 0;

    InitGraf(&qd.thePort);
    InitFonts();
    InitWindows();
    InitMenus();
    TEInit();
    InitDialogs(0);
    InitCursor();
    GetCurrentProcess(&gSelf);

    SetRect(&r, 40, 60, 420, 330);
    gWin = NewWindow(0, &r, (ConstStr255Param)"\pWatchdog", true, documentProc, (WindowPtr)-1, true, 0);
    refresh_procs();

    {
        UInt32 blk[6] = { 'LNUB', 0, 0, 0, 0, 0 };
        gNubErr = KernelDebugUtil(0, blk);
    }
    gTaskErr = CreateTask('Wdog', CurrentKernelProcessID(), watcher, 0, 0, 16384, 0, 0, &task);
    if (gTaskErr != noErr)
        gTaskState = 2;

    while (!gQuit) {
        if (WaitNextEvent(everyEvent, &ev, 30, 0)) {
            switch (ev.what) {
            case mouseDown: {
                WindowPtr w;
                short part = FindWindow(ev.where, &w);
                if (w == gWin) {
                    if (part == inGoAway && TrackGoAway(w, ev.where))
                        gQuit = true;
                    else if (part == inDrag) {
                        Rect b = qd.screenBits.bounds;
                        DragWindow(w, ev.where, &b);
                    } else if (part == inContent && w != FrontWindow())
                        SelectWindow(w);
                }
                break;
            }
            case keyDown:
                if ((ev.modifiers & cmdKey) && (ev.message & charCodeMask) == 'q')
                    gQuit = true;
                break;
            case updateEvt:
                BeginUpdate(gWin);
                draw();
                EndUpdate(gWin);
                break;
            }
        }
        gBeat++;
        {
            ProcessSerialNumber fp;
            Boolean same;
            long k = -1;
            UInt32 i;
            if (GetFrontProcess(&fp) == noErr)
                for (i = 0; i < gNProc; i++)
                    if (SameProcess(&fp, &gProc[i].psn, &same) == noErr && same)
                        k = i;
            gFront = k;
        }
        if (TickCount() - lastDraw > 60 || gActionNew) {
            if (gActionNew) {
                gActionNew = false;
                SysBeep(10);
            }
            refresh_procs();
            draw();
            lastDraw = TickCount();
        }
    }
    gQuit = true;
    DelayFor(2 * kTickMs);       /* let the watcher see gQuit */
    return 0;
}
