/* Test program for the watchdog.  Keys: H spins forever without calling
   WaitNextEvent, which hangs every cooperative application; C executes an
   illegal instruction (an ordinary application crash); Command-Q quits. */
#include <Quickdraw.h>
#include <Fonts.h>
#include <Windows.h>
#include <Menus.h>
#include <TextEdit.h>
#include <Dialogs.h>
#include <Events.h>

int main(void)
{
    EventRecord ev;
    Rect r;
    WindowPtr w;
    volatile unsigned long n = 0;

    InitGraf(&qd.thePort); InitFonts(); InitWindows(); InitMenus();
    TEInit(); InitDialogs(0); InitCursor();
    SetRect(&r, 460, 60, 760, 140);
    w = NewWindow(0, &r, (ConstStr255Param)"\pHog", true, documentProc, (WindowPtr)-1, true, 0);
    for (;;) {
        if (!WaitNextEvent(everyEvent, &ev, 30, 0))
            continue;
        if (ev.what == updateEvt) {
            BeginUpdate(w); SetPort(w);
            MoveTo(10, 30); DrawString((ConstStr255Param)"\pH: hang the system   C: crash   Cmd-Q: quit");
            EndUpdate(w);
        } else if (ev.what == mouseDown) {
            WindowPtr hit;
            short part = FindWindow(ev.where, &hit);
            if (part == inGoAway && TrackGoAway(hit, ev.where))
                break;
            else if (part == inDrag) {
                Rect b = qd.screenBits.bounds;
                DragWindow(hit, ev.where, &b);
            }
        } else if (ev.what == keyDown) {
            char c = ev.message & charCodeMask;
            if (ev.modifiers & cmdKey)
                break;
            if (c == 'h' || c == 'H')
                for (;;) n++;
            if (c == 'c' || c == 'C')
                __asm__ volatile(".long 0");    /* illegal instruction */
        }
    }
    return 0;
}
