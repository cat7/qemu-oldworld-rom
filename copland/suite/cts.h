/*
 * Copland test suite (CTS): reporting and symbol lookup shared by the groups.
 *
 * Results leave the guest through the debugger trap (tw 31,1,1, r3 = Pascal
 * string).  The pm9500 machine in our QEMU logs every such trap with
 * -d guest_errors and continues, on Copland and on Mac OS 8 alike, so no
 * driver, file or serial setup is needed and a hang or crash still leaves
 * everything reported so far in qemu.log.
 *
 * Line format (host/cts.py parses it):
 *   CTS BEGIN <test>
 *   CTS INFO  <test> <text>
 *   CTS PASS  <test> [<text>]
 *   CTS FAIL  <test> <text>
 *   CTS SKIP  <test> <text>
 *   CTS DONE  <passed> <failed> <skipped>
 */
#ifndef CTS_H
#define CTS_H

typedef long (*Fn8)(long, long, long, long, long, long, long, long);

void cts_say(const char *fmt, ...);
void cts_begin(const char *test);
void cts_info(const char *fmt, ...);
int  cts_pass(const char *fmt, ...);    /* return 1 */
int  cts_fail(const char *fmt, ...);    /* return 0 */
int  cts_skip(const char *fmt, ...);    /* return 1 */
void cts_done(void);

/* resolve lib:sym through the Code Fragment Manager; 0 if missing (and the
 * miss is reported as INFO) */
Fn8  cts_sym(const char *lib, const char *sym);

/* give time to the system (cooperative world, OT system tasks) */
void cts_idle(void);
unsigned long cts_ticks(void);

/* groups */
void group_core(void);
void group_ot(void);
void group_launch(void);
void group_cfm(void);

/* ask the host for a screenshot (host polls every 2 s) */
void cts_shot(const char *label);

#endif
