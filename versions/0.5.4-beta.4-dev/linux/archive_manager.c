#define _POSIX_C_SOURCE 200809L
#include "archive_tool.h"

#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <inttypes.h>
#include <locale.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

enum { PATH_CAP = MAY_ARCHIVE_PATH, FILES_MAX = 4096, ROW_HEIGHT = 28 };
enum { PREVIEW, EXTRACT, CREATE };
static Display *d;
static Window win;
static GC gc;
static XFontSet fonts;
static XIC input;
static int width = 900, height = 600, running = 1;
static unsigned long bg, fg, muted, panel, button;
static char source[PATH_CAP], destination[PATH_CAP], status[MAY_ARCHIVE_ERROR];
static char archive_path[PATH_CAP];
static int field, mode, row_count, scroll, result_fd = -1;
static pid_t worker;
static struct { char name[256]; int64_t bytes; } rows[FILES_MAX];

static unsigned long rgb(unsigned r, unsigned g, unsigned b) {
    return (r << 16) | (g << 8) | b;
}

static void fill(int x, int y, int w, int h, unsigned long color) {
    if (w <= 0 || h <= 0) return;
    XSetForeground(d, gc, color);
    XFillRectangle(d, win, gc, x, y, (unsigned)w, (unsigned)h);
}

static void label(int x, int y, const char *string, unsigned long color) {
    XSetForeground(d, gc, color);
    int length = (int)strlen(string);
    if (fonts) Xutf8DrawString(d, win, fonts, gc, x, y, string, length);
    else XDrawString(d, win, gc, x, y, string, length);
}

#include "app_chrome.h"

static void clear_text(char *out, size_t cap, const char *text) {
    size_t i = 0;
    for (; i + 1 < cap && text[i]; i++)
        out[i] = ((unsigned char)text[i] < 32 || text[i] == 127) ? ' ' : text[i];
    if (text[i]) {
        while (i && ((unsigned char)text[i] & 0xc0) == 0x80) i--;
    }
    out[i] = 0;
}

static void collect_row(const char *name, int64_t size, void *unused) {
    (void)unused;
    if (row_count == FILES_MAX) return;
    clear_text(rows[row_count].name, sizeof(rows[row_count].name), name);
    rows[row_count++].bytes = size;
}

static void print_row(const char *name, int64_t size, void *unused) {
    (void)unused;
    printf("%" PRId64 "\t%s\n", size, name);
}

static void say(const char *text) { clear_text(status, sizeof(status), text); }

static void preview(const char *path) {
    row_count = scroll = 0;
    archive_path[0] = 0;
    if (!may_archive_list(path, collect_row, NULL, status)) {
        row_count = 0;
        return;
    }
    snprintf(archive_path, sizeof(archive_path), "%s", path);
    snprintf(status, sizeof(status), "%d entries", row_count);
}

static int visible_rows(void) {
    return (height - 254) / ROW_HEIGHT;
}

static void move_scroll(int change) {
    int max = row_count - visible_rows();
    scroll += change;
    if (scroll > max) scroll = max;
    if (scroll < 0) scroll = 0;
}

static void paint_field(int y, const char *text, int active) {
    rounded(24, y, width - 48, 34, 9, active ? from_hex(MAY_DARK_SELECTION) : button);
    XRectangle clip = {34, (short)y, (unsigned short)(width - 68), 34};
    XSetClipRectangles(d, gc, 0, 0, &clip, 1, Unsorted);
    size_t length = strlen(text);
    const char *start = length > (size_t)(width / 9) ? text + length - width / 9 : text;
    while (((unsigned char)*start & 0xc0) == 0x80) start++;
    label(34, y + 22, start, fg);
    XSetClipMask(d, gc, None);
}

static void draw(void) {
    chrome_draw(LINUX_ICON_ARCHIVE, "Archive Manager");
    const char *tabs[] = {"Browse & extract", "Create ZIP"};
    for (int i = 0; i < 2; i++) {
        rounded(24 + i * 170, 56, 159, 34, 9, (mode == CREATE) == i ? from_hex(MAY_DARK_SELECTION) : button);
        label(37 + i * 170, 78, tabs[i], fg);
    }
    label(25, 110, mode == CREATE ? "Local file path" : "Archive path (ZIP, 7z, tar, tar.gz)", muted);
    paint_field(120, source, field == 0);
    label(25, 174, mode == CREATE ? "New ZIP file path" : "New folder for extraction", muted);
    paint_field(184, destination, field == 1);

    int right = width - 136;
    rounded(right, 56, 112, 34, 9, worker ? button : from_hex(MAY_DARK_SELECTION));
    label(right + 15, 78, mode == CREATE ? "Create" : "Extract", worker ? muted : fg);
    if (mode != CREATE) {
        rounded(right - 104, 56, 94, 34, 9, button);
        label(right - 89, 78, "Open", worker ? muted : fg);
        if (archive_path[0]) {
            rounded(24, 228, width - 48, height - 266, 12, bg);
            XRectangle clip = {34, 229, (unsigned short)(width - 165), (unsigned short)(height - 269)};
            for (int i = 0; i < visible_rows() && scroll + i < row_count; i++) {
                int y = 247 + i * ROW_HEIGHT;
                if (i & 1) fill(26, y - 16, width - 52, 26, panel);
                XSetClipRectangles(d, gc, 0, 0, &clip, 1, Unsorted);
                label(35, y, rows[scroll + i].name, fg);
                XSetClipMask(d, gc, None);
                char size[40];
                snprintf(size, sizeof(size), "%" PRId64 " B", rows[scroll + i].bytes);
                label(width - 118, y, size, muted);
            }
        }
    }
    XRectangle footer = {24, (short)(height - 30), (unsigned short)(width - 48), 25};
    XSetClipRectangles(d, gc, 0, 0, &footer, 1, Unsorted);
    label(25, height - 12, status, muted);
    XSetClipMask(d, gc, None);
    XFlush(d);
}

static void start_job(void) {
    if (!source[0] || !destination[0]) {
        say("Enter the source and a new output path.");
        return;
    }
    int pipe_fd[2];
    if (pipe(pipe_fd)) {
        say("Could not start the operation.");
        return;
    }
    worker = fork();
    if (!worker) {
        close(pipe_fd[0]);
        close(ConnectionNumber(d));
        char message[MAY_ARCHIVE_ERROR] = "";
        const char *paths[] = {source};
        int ok = mode == CREATE ? may_archive_zip(destination, 1, paths, message) :
                                  may_archive_extract(source, destination, message);
        if (ok) snprintf(message, sizeof(message), "%s", mode == CREATE ? "ZIP created." : "Extraction complete.");
        ssize_t sent = write(pipe_fd[1], message, strlen(message));
        (void)sent;
        _exit(ok ? 0 : 1);
    }
    close(pipe_fd[1]);
    if (worker < 0) {
        worker = 0;
        close(pipe_fd[0]);
        say("Could not start the operation.");
        return;
    }
    result_fd = pipe_fd[0];
    say(mode == CREATE ? "Creating ZIP…" : "Extracting…");
}

static void finish_job(void) {
    char message[MAY_ARCHIVE_ERROR];
    ssize_t n = read(result_fd, message, sizeof(message) - 1);
    if (n > 0) {
        message[n] = 0;
        say(message);
    } else say("Operation stopped before completion.");
    close(result_fd);
    result_fd = -1;
    waitpid(worker, NULL, 0);
    worker = 0;
}

static void key_press(XKeyEvent *event) {
    KeySym key = NoSymbol;
    char bytes[64];
    Status lookup = 0;
    int n = input ? Xutf8LookupString(input, event, bytes, sizeof(bytes), &key, &lookup) :
                    XLookupString(event, bytes, sizeof(bytes), &key, NULL);
    if (key == XK_Escape) {
        running = 0;
        return;
    }
    if (worker) return;
    if (key == XK_Tab) field = !field;
    else if (key == XK_Up || key == XK_Down) move_scroll(key == XK_Up ? -1 : 1);
    else if (key == XK_Page_Up || key == XK_Page_Down)
        move_scroll((key == XK_Page_Up ? -1 : 1) * visible_rows());
    else if (key == XK_Return || key == XK_KP_Enter) {
        if (mode == CREATE || field == 1) start_job();
        else preview(source);
    } else {
        char *value = field ? destination : source;
        size_t length = strlen(value);
        if (key == XK_u && (event->state & ControlMask)) {
            value[0] = 0;
        } else if (key == XK_BackSpace && length) {
            do { length--; } while (length && ((unsigned char)value[length] & 0xc0) == 0x80);
            value[length] = 0;
        } else if (n > 0 && lookup != XBufferOverflow && length + (size_t)n < PATH_CAP &&
                   (unsigned char)bytes[0] >= 32 && !(event->state & ControlMask)) {
            memcpy(value + length, bytes, (size_t)n);
            value[length + n] = 0;
        } else return;
        if (field == 0) {
            archive_path[0] = 0;
            row_count = scroll = 0;
        }
    }
}

static void mouse_press(XButtonEvent *event) {
    if (chrome_click(event) || worker) return;
    if (event->button == Button4 || event->button == Button5) {
        move_scroll(event->button == Button4 ? -3 : 3);
        return;
    }
    if (event->button != Button1) return;
    int x = event->x, y = event->y;
    if (y >= 56 && y < 90) {
        int right = width - 136;
        if (x >= right && x < width - 24) start_job();
        else if (mode != CREATE && x >= right - 104 && x < right - 10) preview(source);
        else if (x >= 24 && x < 353 && (x < 183 || x >= 194)) {
            mode = x < 183 ? PREVIEW : CREATE;
            field = 0;
            source[0] = destination[0] = archive_path[0] = 0;
            row_count = scroll = 0;
            say(mode == CREATE ? "Enter a local file and a new ZIP path." : "Open a local archive to preview its contents.");
        }
    } else if (x >= 24 && x < width - 24) {
        if (y >= 120 && y < 154) field = 0;
        else if (y >= 184 && y < 218) field = 1;
    }
}

static int cli(int argc, char **argv) {
    char error[MAY_ARCHIVE_ERROR];
    int ok;
    if (argc == 3 && !strcmp(argv[1], "--list"))
        ok = may_archive_list(argv[2], print_row, NULL, error);
    else if (argc == 4 && !strcmp(argv[1], "--extract"))
        ok = may_archive_extract(argv[2], argv[3], error);
    else if (argc >= 4 && !strcmp(argv[1], "--zip"))
        ok = may_archive_zip(argv[2], argc - 3, (const char *const *)argv + 3, error);
    else {
        fprintf(stderr, "Usage: %s [archive] | --list archive | --extract archive new-folder | --zip new.zip file...\n", argv[0]);
        return 2;
    }
    if (!ok) fprintf(stderr, "%s\n", error);
    return !ok;
}

int main(int argc, char **argv) {
    setlocale(LC_ALL, "");
    if (argc > 2 || (argc == 2 && argv[1][0] == '-')) return cli(argc, argv);
    d = XOpenDisplay(NULL);
    if (!d) {
        fputs("Cannot open X11 display\n", stderr);
        return 1;
    }
    int screen = DefaultScreen(d);
    Visual *visual = DefaultVisual(d, screen);
    if (visual->red_mask != 0xff0000 || visual->green_mask != 0xff00 || visual->blue_mask != 0xff) {
        XCloseDisplay(d);
        return 1;
    }
    bg = from_hex(MAY_DARK_BACKGROUND);
    panel = from_hex(MAY_DARK_PANEL);
    button = from_hex(MAY_DARK_SURFACE);
    fg = from_hex(MAY_DARK_INK);
    muted = from_hex(MAY_DARK_MUTED);
    win = XCreateSimpleWindow(d, RootWindow(d, screen), 40, 40, (unsigned)width, (unsigned)height, 0, 0, bg);
    gc = XCreateGC(d, win, 0, NULL);
    XStoreName(d, win, "MayOS Archive Manager");
    XClassHint app = {.res_name = "mayos-archive", .res_class = "MayOSArchive"};
    XSetClassHint(d, win, &app);
    chrome_init(LINUX_ICON_ARCHIVE);
    XSizeHints sizing = {.flags = PMinSize, .min_width = 690, .min_height = 360};
    XSetWMNormalHints(d, win, &sizing);
    Atom close_window = XInternAtom(d, "WM_DELETE_WINDOW", False);
    XSetWMProtocols(d, win, &close_window, 1);
    char **missing = NULL, *fallback = NULL;
    int count;
    fonts = XCreateFontSet(d, "-*-*-medium-r-normal--14-*-*-*-*-*-*-*", &missing, &count, &fallback);
    if (missing) XFreeStringList(missing);
    XSetLocaleModifiers("");
    XIM method = XOpenIM(d, NULL, NULL, NULL);
    if (method) input = XCreateIC(method, XNInputStyle, XIMPreeditNothing | XIMStatusNothing,
                                  XNClientWindow, win, XNFocusWindow, win, NULL);
    say("Open a local archive to preview its contents.");
    if (argc == 2 && strlen(argv[1]) < sizeof(source)) {
        strcpy(source, argv[1]);
        preview(source);
    }
    XSelectInput(d, win, ExposureMask | StructureNotifyMask | KeyPressMask | ButtonPressMask |
                         FocusChangeMask | PointerMotionMask | LeaveWindowMask | PropertyChangeMask);
    XMapWindow(d, win);
    XFlush(d);
    while (running || worker) {
        if (result_fd >= 0) {
            struct pollfd result = {.fd = result_fd, .events = POLLIN};
            if (poll(&result, 1, 0) > 0) {
                finish_job();
                if (running) draw();
            }
        }
        if (!XPending(d)) {
            struct pollfd ready[] = {
                {.fd = ConnectionNumber(d), .events = POLLIN},
                {.fd = result_fd, .events = POLLIN}
            };
            if (running || worker) (void)poll(ready, 2, -1);
            continue;
        }
        XEvent event;
        XNextEvent(d, &event);
        if (XFilterEvent(&event, win)) continue;
        if (event.type == ClientMessage && (Atom)event.xclient.data.l[0] == close_window) running = 0;
        else if (event.type == ConfigureNotify) {
            width = event.xconfigure.width;
            height = event.xconfigure.height;
            chrome_shape();
            move_scroll(0);
        } else if (event.type == PropertyNotify && event.xproperty.atom == chrome_state) chrome_update_state();
        else if (event.type == KeyPress) key_press(&event.xkey);
        else if (event.type == ButtonPress) mouse_press(&event.xbutton);
        else if (event.type == MotionNotify) {
            int hover = chrome_hit(event.xmotion.x, event.xmotion.y);
            if (hover == chrome_hover) continue;
            chrome_hover = hover;
        } else if (event.type == LeaveNotify) chrome_hover = -1;
        else if (event.type == FocusIn || event.type == FocusOut) {
            chrome_focused = event.type == FocusIn;
            if (input) {
                if (chrome_focused) XSetICFocus(input);
                else XUnsetICFocus(input);
            }
        } else if (event.type != Expose || event.xexpose.count) continue;
        if (running) draw();
        else XUnmapWindow(d, win);
    }
    if (input) XDestroyIC(input);
    if (method) XCloseIM(method);
    if (fonts) XFreeFontSet(d, fonts);
    XFreeGC(d, gc);
    XCloseDisplay(d);
    return 0;
}
