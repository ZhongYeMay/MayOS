/* MayOS portable QA fixture. Two independent builds, private data read only. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/prctl.h>
#ifdef WINDOW
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#endif
#ifndef THEME
#define THEME 0
#endif
int main(void) {
    const char *title = THEME ? "MayOS Paper" : "MayOS Ink";
    char line[96] = {0};
    FILE *input = fopen("data/line.txt", "r");
    if (!input || !fgets(line, sizeof(line), input)) return 12;
    fclose(input);
    if (getuid() == 0 || getuid() != geteuid() || prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0) != 1) return 13;
    printf("Portable: %s | %s | uid=%ld nnp=1\n", title, line, (long)getuid());
    fflush(stdout);
#ifdef WINDOW
    Display *d = XOpenDisplay(NULL);
    if (!d) return 14;
    XSetWindowAttributes attr = {0};
    attr.background_pixel = 0x18181b;
    attr.event_mask = ExposureMask | KeyPressMask | ButtonPressMask;
    Window w = XCreateWindow(d, DefaultRootWindow(d), 160, 120, 360, 186, 0,
                             CopyFromParent, InputOutput, CopyFromParent, CWBackPixel | CWEventMask, &attr);
    XStoreName(d, w, title);
    XClassHint cls = {(char*)"mayospostcard", (char*)"MayOSPostcard"};
    XSetClassHint(d, w, &cls);
    XSizeHints size = {.flags=USPosition, .x=110, .y=150};
    XSetWMNormalHints(d, w, &size);
    Atom close = XInternAtom(d, "WM_DELETE_WINDOW", False);
    XSetWMProtocols(d, w, &close, 1);
    XMapWindow(d, w);
    GC gc = XCreateGC(d, w, 0, NULL);
    for (;;) {
        XEvent e;
        XNextEvent(d, &e);
        if (e.type == KeyPress || e.type == ButtonPress ||
             (e.type == ClientMessage && (Atom)e.xclient.data.l[0] == close)) break;
        if (e.type == Expose) {
            XSetForeground(d, gc, 0xf5f5f6);
            XDrawString(d, w, gc, 20, 32, title, (int)strlen(title));
            XDrawString(d, w, gc, 20, 161, line, (int)strlen(line));
            const unsigned colors[2][4] = {{0x395669,0x446f75,0x579ba0,0x88ced1},
                                           {0x956252,0xb88062,0xdaab7e,0xf5d7a6}};
            for (int i=0; i<4; i++) {
                XSetForeground(d, gc, colors[THEME][i]);
                XFillRectangle(d, w, gc, 20+81*i, 54, 76, 74);
            }
        }
    }
    XCloseDisplay(d);
#endif
    return 0;
}

