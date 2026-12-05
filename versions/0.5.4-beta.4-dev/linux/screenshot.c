#define _POSIX_C_SOURCE 200809L
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include "screenshot_png.h"
#include "linux_icons.h"
#include "../kernel/design_palette.h"
#include <X11/cursorfont.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
#include <time.h>
#include <limits.h>
#include <spawn.h>
#include <sys/wait.h>

extern char **environ;

/* One user-initiated capture. Never capture after the overlay is mapped. */
static Display *d;
static Window win;
static GC gc;
static XImage *shot;
static int sw, sh, x0, y0, x1, y1, dragging, selected;
enum CaptureAction { REGION, FULL, COPY, SAVE, CANCEL, ACTION_COUNT };
static const char *const captions[] = {"Region", "Full screen", "Copy PNG", "Save PNG", "Cancel"};
static Cursor crosshair;
static const char *output;
static char default_output[PATH_MAX];
static char status[160] = "Drag an area, or capture the full screen.";
static unsigned long color(unsigned r, unsigned g, unsigned b) {
    unsigned long masks[] = {shot->red_mask, shot->green_mask, shot->blue_mask};
    unsigned values[] = {r,g,b}; unsigned long pixel = 0;
    for (int i=0; i<3; i++) {
        unsigned long m=masks[i]; if (!m) continue;
        unsigned shift=0; while (!(m&1)) {m>>=1; shift++;}
        pixel |= (((values[i]*m+127)/255)<<shift)&masks[i];
    }
    return pixel;
}
static int bound(int value, int limit) {
    return value < 0 ? 0 : value > limit ? limit : value;
}

static CaptureRect selection(void) {
    int left = x0 < x1 ? x0 : x1, top = y0 < y1 ? y0 : y1;
    return (CaptureRect){left, top, abs(x1 - x0), abs(y1 - y0)};
}

static void fill(int x, int y, int width, int height, unsigned hex) {
    if (width <= 0 || height <= 0) return;
    XSetForeground(d, gc, color(hex >> 16, (hex >> 8) & 255, hex & 255));
    XFillRectangle(d, win, gc, x, y, (unsigned)width, (unsigned)height);
}

static void label(int x, int y, const char *text, unsigned hex) {
    XSetForeground(d, gc, color(hex >> 16, (hex >> 8) & 255, hex & 255));
    XDrawString(d, win, gc, x, y, text, (int)strlen(text));
}

static int bar_width(void) { return sw > 656 ? 640 : sw - 16; }
static int bar_left(void) { return (sw - bar_width()) / 2; }
static int button_width(void) { return (bar_width() - 18) / ACTION_COUNT; }

static void draw(void) {
    XPutImage(d, win, gc, shot, 0, 0, 0, 0, (unsigned)sw, (unsigned)sh);
    if (selected || dragging) {
        CaptureRect box = selection();
        XSetForeground(d, gc, color(136, 206, 209));
        if (box.width && box.height)
            XDrawRectangle(d, win, gc, box.x, box.y,
                           (unsigned)box.width - 1, (unsigned)box.height - 1);
        char dimensions[40];
        snprintf(dimensions, sizeof(dimensions), "%d × %d", box.width, box.height);
        int x = bound(box.x, sw - 95), y = bound(box.y + box.height + 6, sh - 23);
        fill(x, y, 94, 22, MAY_DARK_PANEL);
        label(x + 7, y + 15, dimensions, MAY_DARK_INK);
    }
    if (!dragging) {
        int left = bar_left(), span = bar_width(), step = button_width();
        fill(left, 8, span, 81, MAY_DARK_LINE);
        fill(left + 1, 9, span - 2, 79, MAY_DARK_PANEL);
        for (int y = 0; y < 18; y++)
            for (int x = 0; x < 18; x++)
                if (linux_icons[LINUX_ICON_SCREENSHOT][y * LINUX_ICON_SIZE / 18 * LINUX_ICON_SIZE +
                                                       x * LINUX_ICON_SIZE / 18] > 110)
                    fill(left + 9 + x, 13 + y, 1, 1, MAY_DARK_INK);
        label(left + 34, 26, "MayOS Screenshot", MAY_DARK_INK);
        for (int i = 0; i < ACTION_COUNT; i++) {
            int x = left + 9 + step * i;
            fill(x, 35, step - 4, 23, i == SAVE && selected ? MAY_DARK_SELECTION : MAY_DARK_SURFACE);
            label(x + 4, 50, sw < 420 && i == FULL ? "Full" : captions[i],
                  (i == SAVE || i == COPY) && !selected ? MAY_DARK_MUTED : MAY_DARK_INK);
        }
        XRectangle clip = {(short)(left + 8), 61, (unsigned short)(span - 16), 23};
        XSetClipRectangles(d, gc, 0, 0, &clip, 1, Unsorted);
        label(left + 10, 76, status, MAY_DARK_MUTED);
        XSetClipMask(d, gc, None);
    }
    XFlush(d);
}

static int save_png(void) {
    int fd = open(output, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) {
        snprintf(status, sizeof(status), "Cannot create output: %s", strerror(errno));
        return 0;
    }
    FILE *fp = fdopen(fd, "wb");
    if (!fp) {
        close(fd);
        unlink(output);
        snprintf(status, sizeof(status), "Cannot open output stream.");
        return 0;
    }
    CaptureRect rect = selection();
    int ok = capture_write_png(fp, shot, rect);
    if (fflush(fp) || fsync(fd)) ok = 0;
    if (fclose(fp)) ok = 0;
    if (!ok) {
        unlink(output);
        snprintf(status, sizeof(status), "PNG write failed.");
        return 0;
    }
    printf("Saved %dx%d PNG: %s\n", rect.width, rect.height, output);
    return 1;
}

static int copy_png(void) {
    FILE *stream = tmpfile();
    if (!stream) return 0;
    int ok = capture_write_png(stream, shot, selection()) && !fflush(stream) &&
             !fseek(stream, 0, SEEK_SET);
    posix_spawn_file_actions_t actions;
    if (ok && !posix_spawn_file_actions_init(&actions)) {
        char *args[] = {"xclip", "-selection", "clipboard", "-t", "image/png", "-i", NULL};
        pid_t child;
        ok = !posix_spawn_file_actions_adddup2(&actions, fileno(stream), STDIN_FILENO) &&
             !posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, "/dev/null", O_WRONLY, 0) &&
             !posix_spawn_file_actions_addopen(&actions, STDERR_FILENO, "/dev/null", O_WRONLY, 0) &&
             !posix_spawnp(&child, "xclip", &actions, NULL, args, environ);
        posix_spawn_file_actions_destroy(&actions);
        if (ok) {
            int code;
            pid_t waited;
            do { waited = waitpid(child, &code, 0); } while (waited < 0 && errno == EINTR);
            ok = waited == child && WIFEXITED(code) && WEXITSTATUS(code) == 0;
        }
    } else ok = 0;
    fclose(stream);
    if (!ok) snprintf(status, sizeof(status), "Clipboard copy failed. You can still save the PNG.");
    return ok;
}

static int perform(enum CaptureAction action) {
    switch (action) {
    case CANCEL: return 1;
    case REGION:
        selected = dragging = 0;
        snprintf(status, sizeof(status), "Drag to select an area.");
        break;
    case FULL:
        x0 = y0 = 0;
        x1 = sw;
        y1 = sh;
        selected = 1;
        dragging = 0;
        snprintf(status, sizeof(status), "Full screen selected. Copy or save the PNG.");
        break;
    case SAVE: return selected && !dragging && save_png();
    case COPY: return selected && !dragging && copy_png();
    case ACTION_COUNT: break;
    }
    return 0;
}

static int choose_default_output(void) {
    const char *home=getenv("HOME");
    if(!home || home[0]!='/') return 0;
    time_t now=time(NULL); struct tm local;
    char stamp[32];
    if(!localtime_r(&now,&local) || !strftime(stamp,sizeof(stamp),"%Y%m%d-%H%M%S",&local)) return 0;
    int n=snprintf(default_output,sizeof(default_output),"%s/MayOS-Screenshot-%s-%ld.png",home,stamp,(long)getpid());
    if(n<0 || (size_t)n>=sizeof(default_output)) return 0;
    output=default_output;
    return 1;
}
static void capture_event(XEvent *event, int *done) {
    if (event->type == ButtonPress && event->xbutton.button == Button1) {
        int x = event->xbutton.x, y = event->xbutton.y;
        if (y >= 8 && y < 89 && x >= bar_left() && x < bar_left() + bar_width()) {
            int button = (x - bar_left() - 9) / button_width();
            if (y >= 35 && y < 58 && x >= bar_left() + 9 && button < ACTION_COUNT)
                *done = perform((enum CaptureAction)button);
            return;
        }
        x0 = x1 = bound(x, sw);
        y0 = y1 = bound(y, sh);
        dragging = 1;
        selected = 0;
    } else if (event->type == MotionNotify && dragging) {
        x1 = bound(event->xmotion.x, sw);
        y1 = bound(event->xmotion.y, sh);
    } else if (event->type == ButtonRelease && event->xbutton.button == Button1 && dragging) {
        x1 = bound(event->xbutton.x, sw);
        y1 = bound(event->xbutton.y, sh);
        dragging = 0;
        selected = x0 != x1 && y0 != y1;
        if (selected) snprintf(status, sizeof(status), "Area selected. Copy or save the PNG.");
    } else if (event->type == KeyPress) {
        switch (XLookupKeysym(&event->xkey, 0)) {
        case XK_Escape: *done = perform(CANCEL); break;
        case XK_f: *done = perform(FULL); break;
        case XK_r: *done = perform(REGION); break;
        case XK_c: *done = perform(COPY); break;
        case XK_Return: case XK_KP_Enter: *done = perform(SAVE); break;
        }
    }
}

int main(int argc, char **argv) {
    if (argc > 2 || (argc == 2 && !*argv[1])) {
        fprintf(stderr, "Usage: %s [OUTPUT.png]\n", argv[0]);
        return 2;
    }
    if (argc == 2) output = argv[1];
    else if (!choose_default_output()) {
        fputs("Cannot determine screenshot save path\n", stderr);
        return 2;
    }
    d = XOpenDisplay(NULL);
    if (!d) {
        fputs("Cannot open X11 display\n", stderr);
        return 1;
    }
    int screen = DefaultScreen(d);
    Window root = RootWindow(d, screen);
    sw = DisplayWidth(d, screen);
    sh = DisplayHeight(d, screen);
    if (sw < 320 || sh < 200 || (uint64_t)sw * sh > UINT64_C(8388608) ||
        DefaultVisual(d, screen)->class != TrueColor) {
        fputs("Unsupported screen size or visual\n", stderr);
        XCloseDisplay(d);
        return 1;
    }
    shot = XGetImage(d, root, 0, 0, (unsigned)sw, (unsigned)sh, AllPlanes, ZPixmap);
    if (!shot) {
        XCloseDisplay(d);
        return 1;
    }
    XSetWindowAttributes attr = {.override_redirect = True};
    win = XCreateWindow(d, root, 0, 0, (unsigned)sw, (unsigned)sh, 0, CopyFromParent,
                        InputOutput, CopyFromParent, CWOverrideRedirect, &attr);
    gc = XCreateGC(d, win, 0, NULL);
    crosshair = XCreateFontCursor(d, XC_crosshair);
    XStoreName(d, win, "MayOS Screenshot");
    XClassHint hint = {.res_name = "mayos-screenshot", .res_class = "MayOSScreenshot"};
    XSetClassHint(d, win, &hint);
    unsigned events = ButtonPressMask | ButtonReleaseMask | PointerMotionMask;
    XSelectInput(d, win, ExposureMask | events | KeyPressMask);
    XMapRaised(d, win);
    XSync(d, False);
    int pointer = XGrabPointer(d, win, False, events, GrabModeAsync, GrabModeAsync,
                               None, crosshair, CurrentTime);
    int keyboard = XGrabKeyboard(d, win, False, GrabModeAsync, GrabModeAsync, CurrentTime);
    int ok = pointer == GrabSuccess && keyboard == GrabSuccess;
    if (!ok) fputs("Could not acquire interactive selection\n", stderr);
    for (int done = !ok; !done;) {
        XEvent event;
        XNextEvent(d, &event);
        if (event.type == MotionNotify) {
            while (XPending(d)) {
                XEvent next;
                XPeekEvent(d, &next);
                if (next.type != MotionNotify) break;
                XNextEvent(d, &event);
            }
            if (!dragging) continue;
        }
        capture_event(&event, &done);
        if (!done && (event.type != Expose || event.xexpose.count == 0)) draw();
    }
    if (pointer == GrabSuccess) XUngrabPointer(d, CurrentTime);
    if (keyboard == GrabSuccess) XUngrabKeyboard(d, CurrentTime);
    XFreeCursor(d, crosshair);
    XFreeGC(d, gc);
    XDestroyWindow(d, win);
    XDestroyImage(shot);
    XCloseDisplay(d);
    return !ok;
}
