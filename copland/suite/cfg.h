#ifndef CTS_CFG_H
#define CTS_CFG_H
struct cts_cfg {
    char groups[128];
    unsigned long http_host;
    int http_port;
    char dns[128];
    int repeat;
    char launch[12][200];   /* full HFS paths, in order */
    int nlaunch;
    int wait;
    char load[24][200];     /* libraries for group cfm */
    int nload;
    int quit;                /* quit each launched app after its check */
    char run[12];            /* launch[i] is a helper: wait for it to finish */
    char prefix[16];         /* before every test name (helpers) */
    int helper;              /* no START/DONE: the main CTS reports those */
    int aeprobe;             /* Apple event to each app right after its launch */
    int launchparams;        /* launch with an 'oapp' event as launchAppParameters */
};
extern struct cts_cfg cfg;
#endif
