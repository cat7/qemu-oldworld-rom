/*
 * TCP/IP Setup: edit the manual TCP/IP settings in
 * "Preferences:TCP/IP Preferences" (Open Transport's resource file).
 *
 * A classic Toolbox application: Copland D11E4 runs those, while classic
 * control panels ('cdev') crash it.  Only the bytes the user edits are
 * changed; every other resource in the file is left as it is.  If the file
 * is missing it is created from the copies of its resources that are built
 * into this application.
 *
 *   iitf 128: count.w, method.b, address.l, mask.l, ...
 *   irte 128: count.w, { destination.l, router.l, mask.l } * count
 *   idns 128: count.w, server.l * count
 */
#include <Quickdraw.h>
#include <Fonts.h>
#include <Windows.h>
#include <Menus.h>
#include <TextEdit.h>
#include <Dialogs.h>
#include <Resources.h>
#include <Files.h>
#include <Folders.h>
#include <Memory.h>
#include <TextUtils.h>
#include <ToolUtils.h>
#include <string.h>

enum {
    kDlg = 128,
    iSave = 1, iCancel, iAddrLbl, iAddr, iMaskLbl, iMask,
    iRouterLbl, iRouter, iDNSLbl, iDNS, iNote, iStatus
};

static const unsigned char kPrefsName[] = "\pTCP/IP Preferences";
static const ResType kCopied[] = {
    'ccfg', 'cnam', 'cvrs', 'dtyp', 'idns', 'ihst', 'iitf', 'irte', 'isdm',
    'port', 'prot', 'pwrd', 'stng', 'ulvl', 'unld', 'wpos'
};

static short gAppRes;

static unsigned long get32(const unsigned char *p)
{
    return ((unsigned long)p[0] << 24) | ((unsigned long)p[1] << 16) |
           ((unsigned long)p[2] << 8) | p[3];
}

static void put32(unsigned char *p, unsigned long v)
{
    p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v;
}

static void addr_to_str(unsigned long a, Str255 s)
{
    Str255 n;
    int i, k;

    s[0] = 0;
    for (i = 3; i >= 0; i--) {
        NumToString((a >> (i * 8)) & 0xff, n);
        for (k = 1; k <= n[0]; k++)
            s[++s[0]] = n[k];
        if (i)
            s[++s[0]] = '.';
    }
}

/* Dotted quad -> address; returns 0 if s is not one. */
static int str_to_addr(const unsigned char *s, unsigned long *a)
{
    unsigned long v = 0, part = 0;
    int i, parts = 0, digits = 0;

    for (i = 1; i <= s[0] + 1; i++) {
        unsigned char c = i <= s[0] ? s[i] : '.';
        if (c == ' ' && (i == 1 || i == s[0]))
            continue;
        if (c >= '0' && c <= '9') {
            part = part * 10 + (c - '0');
            if (++digits > 3 || part > 255)
                return 0;
        } else if (c == '.') {
            if (!digits || ++parts > 4)
                return 0;
            v = (v << 8) | part;
            part = 0;
            digits = 0;
        } else {
            return 0;
        }
    }
    if (parts != 4)
        return 0;
    *a = v;
    return 1;
}

static void set_text(DialogPtr d, short item, const unsigned char *s)
{
    short type;
    Handle h;
    Rect r;

    GetDialogItem(d, item, &type, &h, &r);
    SetDialogItemText(h, s);
}

static void get_text(DialogPtr d, short item, Str255 s)
{
    short type;
    Handle h;
    Rect r;

    GetDialogItem(d, item, &type, &h, &r);
    GetDialogItemText(h, s);
}

static void status(DialogPtr d, const char *msg)
{
    Str255 s;
    int n = 0;

    while (msg[n] && n < 255) {
        s[n + 1] = msg[n];
        n++;
    }
    s[0] = n;
    set_text(d, iStatus, s);
}

static OSErr prefs_spec(FSSpec *spec)
{
    short vref;
    long dir;
    OSErr err;

    err = FindFolder(kOnSystemDisk, kPreferencesFolderType, kCreateFolder,
                     &vref, &dir);
    if (err)
        return err;
    return FSMakeFSSpec(vref, dir, kPrefsName, spec);
}

/* Create the preferences file from the resources built into the app. */
static OSErr create_prefs(const FSSpec *spec)
{
    short ref, i;
    OSErr err;

    FSpCreateResFile(spec, 'ztcp', 'pref', smSystemScript);
    err = ResError();
    if (err)
        return err;
    ref = FSpOpenResFile(spec, fsRdWrPerm);
    if (ref == -1)
        return ResError();
    for (i = 0; i < (short)(sizeof kCopied / sizeof kCopied[0]); i++) {
        short n, k;

        UseResFile(gAppRes);
        n = Count1Resources(kCopied[i]);
        for (k = 1; k <= n; k++) {
            Handle h;
            short id;
            ResType t;
            Str255 name;

            UseResFile(gAppRes);
            h = Get1IndResource(kCopied[i], k);
            if (!h)
                continue;
            GetResInfo(h, &id, &t, name);
            DetachResource(h);
            UseResFile(ref);
            AddResource(h, t, id, name);
        }
    }
    UpdateResFile(ref);
    err = ResError();
    CloseResFile(ref);
    return err;
}

static short open_prefs(DialogPtr d)
{
    FSSpec spec;
    OSErr err;
    short ref;

    err = prefs_spec(&spec);
    if (err == fnfErr)
        err = create_prefs(&spec);
    if (err) {
        status(d, "Cannot find or create TCP/IP Preferences.");
        return -1;
    }
    ref = FSpOpenResFile(&spec, fsRdWrPerm);
    if (ref == -1)
        status(d, "Cannot open TCP/IP Preferences.");
    return ref;
}

static Handle prefs_res(short ref, ResType t)
{
    UseResFile(ref);
    return Get1Resource(t, 128);
}

static void load(DialogPtr d, short ref)
{
    Handle h;
    Str255 s;

    h = prefs_res(ref, 'iitf');
    if (h && GetHandleSize(h) >= 11) {
        addr_to_str(get32((unsigned char *)*h + 3), s);
        set_text(d, iAddr, s);
        addr_to_str(get32((unsigned char *)*h + 7), s);
        set_text(d, iMask, s);
    }
    h = prefs_res(ref, 'irte');
    if (h && GetHandleSize(h) >= 14 && (*h)[1]) {
        addr_to_str(get32((unsigned char *)*h + 6), s);
        set_text(d, iRouter, s);
    }
    h = prefs_res(ref, 'idns');
    if (h && GetHandleSize(h) >= 6 && (*h)[1]) {
        addr_to_str(get32((unsigned char *)*h + 2), s);
        set_text(d, iDNS, s);
    }
}

/* Read one field; empty is allowed only if optional.  Returns 0 on error. */
static int field(DialogPtr d, short item, int optional, unsigned long *a,
                 int *empty, const char *what)
{
    Str255 s;
    char msg[80];
    int i = 0;

    get_text(d, item, s);
    *empty = s[0] == 0;
    if (*empty && optional)
        return 1;
    if (str_to_addr(s, a))
        return 1;
    while (*what)
        msg[i++] = *what++;
    {
        const char *t = " is not an address like 10.0.2.15.";
        while (*t)
            msg[i++] = *t++;
    }
    msg[i] = 0;
    status(d, msg);
    SelectDialogItemText(d, item, 0, 32767);
    return 0;
}

static int save(DialogPtr d, short ref)
{
    unsigned long addr, mask, router = 0, dns = 0;
    int e1, e2, noRouter, noDNS;
    Handle h;

    if (!field(d, iAddr, 0, &addr, &e1, "The IP address") ||
        !field(d, iMask, 0, &mask, &e2, "The subnet mask") ||
        !field(d, iRouter, 1, &router, &noRouter, "The router address") ||
        !field(d, iDNS, 1, &dns, &noDNS, "The name server"))
        return 0;

    h = prefs_res(ref, 'iitf');
    if (!h || GetHandleSize(h) < 11) {
        status(d, "TCP/IP Preferences has no interface settings.");
        return 0;
    }
    (*h)[2] = 0;                        /* configure manually */
    put32((unsigned char *)*h + 3, addr);
    put32((unsigned char *)*h + 7, mask);
    ChangedResource(h);

    h = prefs_res(ref, 'irte');
    if (h) {
        SetHandleSize(h, noRouter ? 2 : 14);
        memset(*h, 0, noRouter ? 2 : 14);
        if (!noRouter) {
            (*h)[1] = 1;
            put32((unsigned char *)*h + 6, router);
        }
        ChangedResource(h);
    }

    h = prefs_res(ref, 'idns');
    if (h) {
        SetHandleSize(h, noDNS ? 2 : 6);
        memset(*h, 0, noDNS ? 2 : 6);
        if (!noDNS) {
            (*h)[1] = 1;
            put32((unsigned char *)*h + 2, dns);
        }
        ChangedResource(h);
    }

    UpdateResFile(ref);
    if (ResError()) {
        status(d, "Could not save TCP/IP Preferences.");
        return 0;
    }
    return 1;
}

int main(void)
{
    DialogPtr d;
    short item, ref;

    InitGraf(&qd.thePort);
    InitFonts();
    InitWindows();
    InitMenus();
    TEInit();
    InitDialogs(NULL);
    InitCursor();
    FlushEvents(everyEvent, 0);

    gAppRes = CurResFile();
    d = GetNewDialog(kDlg, NULL, (WindowPtr)-1);
    if (!d)
        return 1;
    SetPort(d);
    ref = open_prefs(d);
    if (ref != -1)
        load(d, ref);
    UseResFile(gAppRes);
    SelectDialogItemText(d, iAddr, 0, 32767);
    ShowWindow(d);

    for (;;) {
        ModalDialog(NULL, &item);
        if (item == iCancel)
            break;
        if (item == iSave) {
            if (ref == -1)
                break;
            if (save(d, ref))
                break;
            UseResFile(gAppRes);
        }
    }
    if (ref != -1)
        CloseResFile(ref);
    DisposeDialog(d);
    return 0;
}
