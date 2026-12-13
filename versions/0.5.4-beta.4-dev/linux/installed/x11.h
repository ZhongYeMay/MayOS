/* X11 backend for the hard-disk desktop. The live image still uses fbdev. */
#include <X11/Xlib.h>
#include <X11/Xatom.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <strings.h>
#include <spawn.h>
#include "boot_logo.h"
#include "icon_mask.h"
#include "../system_apps.h"

static Display *x_display;
static Window x_window;
static XImage *x_image;
static Atom x_close, x_clients, x_active, x_request_close;
static Window x_firefox, x_photos, x_files, x_archive, x_focused;
static int firefox_ready;
static unsigned int x_width, x_height;
static pid_t firefox_children[8];
static pid_t photos_child, screenshot_child, archive_child, files_child;
static pid_t system_app_children[SYSTEM_APP_COUNT];
static Window x_system_apps[SYSTEM_APP_COUNT];
static int screenshot_pending;

static int keycode(unsigned int code, int value);

static void x11_close(void) {
    if (x_image) XDestroyImage(x_image);
    if (x_display) XCloseDisplay(x_display);
}

static int x11_surface(unsigned int width, unsigned int height) {
    if (width < 200 || height < 150 || width > 8192 || height > 4320) return 0;
    Visual *visual = DefaultVisual(x_display, DefaultScreen(x_display));
    if (visual->red_mask != 0xff0000 || visual->green_mask != 0xff00 || visual->blue_mask != 0xff)
        return 0;
    XImage *image = XCreateImage(x_display, visual, DefaultDepth(x_display, DefaultScreen(x_display)),
                                 ZPixmap, 0, NULL, width, height, 32, 0);
    if (!image) return 0;
    if (image->bits_per_pixel != 32 || image->byte_order != LSBFirst ||
        !(image->data = calloc(height, (size_t)image->bytes_per_line))) {
        XDestroyImage(image);
        return 0;
    }
    if (x_image) XDestroyImage(x_image);
    x_image = image;
    x_width = width;
    x_height = height;
    if (!platform_scale_fits(width, height, display_scale_mode)) display_scale_mode = 0;
    display = (MaySurface){.data = (u8 *)image->data, .width = width, .height = height,
        .pitch = image->bytes_per_line, .bpp = 32,
        .red = 16, .red_bits = 8, .green = 8, .green_bits = 8, .blue_bits = 8};
    return 1;
}

static Window *x11_windows(Atom property, unsigned long *count) {
    Atom type;
    int format;
    unsigned long tail;
    unsigned char *data = NULL;
    Window root = DefaultRootWindow(x_display);
    if (XGetWindowProperty(x_display, root, property, 0, 4096, False, XA_WINDOW,
                          &type, &format, count, &tail, &data) == Success &&
        type == XA_WINDOW && format == 32)
        return (Window *)data;
    if (data) XFree(data);
    *count = 0;
    return NULL;
}

/* Openbox does not change _NET_CLIENT_LIST when a background window is
 * minimized. Watch ICCCM WM_STATE on the selected client of each Dock app;
 * drawing, hit testing and hover animation must never query X synchronously. */
enum { X_DOCK_FILES = SYSTEM_APP_COUNT, X_DOCK_PHOTOS, X_DOCK_ARCHIVE, X_DOCK_COUNT };
static Atom x_wm_state;
static struct { Window window; int minimized; } x_dock[X_DOCK_COUNT];

static void x11_read_dock_state(unsigned slot) {
    Atom type;
    int format;
    unsigned long count, tail;
    unsigned char *data = NULL;
    x_dock[slot].minimized =
        XGetWindowProperty(x_display, x_dock[slot].window, x_wm_state, 0, 1, False,
                           x_wm_state, &type, &format, &count, &tail, &data) == Success &&
        type == x_wm_state && format == 32 && count == 1 && *(long *)data == IconicState;
    if (data) XFree(data);
}

static void x11_watch_dock(unsigned slot, Window window) {
    if (x_dock[slot].window == window) return;
    if (x_dock[slot].window) XSelectInput(x_display, x_dock[slot].window, NoEventMask);
    x_dock[slot].window = window;
    if (!window) return;
    XSelectInput(x_display, window, PropertyChangeMask);
    x11_read_dock_state(slot);
}

static int x11_dock_state(unsigned slot) {
    if (!x_dock[slot].window) return MAY_WINDOW_CLOSED;
    if (x_dock[slot].minimized) return MAY_WINDOW_MINIMIZED;
    return x_dock[slot].window == x_focused ? MAY_WINDOW_FOCUSED : MAY_WINDOW_RUNNING;
}

int platform_desktop_focused(void) {
    return x_focused == x_window;
}

static int x11_ignore_stale_window(Display *display, XErrorEvent *event) {
    (void)display;
    if (event->error_code != BadWindow)
        fprintf(stderr, "MayOS X11 error %u (request %u)\n",
                event->error_code, event->request_code);
    return 0;
}

/* Deliver a requested folder only once the WM has registered the Files client. */
static enum FilesPlace pending_place;
static void send_files_place(void) {
    if (!x_files || pending_place == FILES_RESUME) return;
    XEvent ev = {0};
    ev.xclient.type = ClientMessage;
    ev.xclient.window = x_files;
    ev.xclient.message_type = XInternAtom(x_display, MAYOS_FILES_NAVIGATE, False);
    ev.xclient.format = 32;
    ev.xclient.data.l[0] = pending_place;
    XSendEvent(x_display, x_files, False, NoEventMask, &ev);
    XFlush(x_display);
    pending_place = FILES_RESUME;
}

static void x11_menu_refresh(void);
static void x11_refresh_apps(void) {
    unsigned long count;
    Window *active = x11_windows(x_active, &count);
    x_focused = count ? active[0] : None;
    if (active) XFree(active);
    /* Prefer the active client, then the last selected client still alive.
     * Opening the launcher itself must not change the document to be restored. */
    struct { const char *name; Window *slot; Window previous; } managed[] = {
        {"MayOSFiles", &x_files, x_files},
        {"MayOSPhotos", &x_photos, x_photos},
        {"MayOSArchive", &x_archive, x_archive},
        {"MayOSPDFReader", &x_system_apps[SYSTEM_APP_PDF], x_system_apps[SYSTEM_APP_PDF]},
        {"MayOSClock", &x_system_apps[SYSTEM_APP_CLOCK], x_system_apps[SYSTEM_APP_CLOCK]},
        {"MayOSPaint", &x_system_apps[SYSTEM_APP_PAINT], x_system_apps[SYSTEM_APP_PAINT]},
        {"MayOSMediaPlayer", &x_system_apps[SYSTEM_APP_PLAYER], x_system_apps[SYSTEM_APP_PLAYER]},
    };
    const unsigned app_count = sizeof managed / sizeof managed[0];
    x_firefox = None;
    for (unsigned i = 0; i < app_count; i++) *managed[i].slot = None;
    Window *clients = x11_windows(x_clients, &count);
    Window *stack = NULL;
    unsigned long layers = 0;
    while (count > 0) {
        Window window = clients[--count];
        XClassHint hint;
        if (!XGetClassHint(x_display, window, &hint)) continue;
        int firefox = hint.res_class && (!strcasecmp(hint.res_class, "firefox") ||
                                         !strcasecmp(hint.res_class, "firefox-esr"));
        for (unsigned i = 0; hint.res_class && i < app_count; i++) {
            if (strcasecmp(hint.res_class, managed[i].name)) continue;
            Window *slot = managed[i].slot;
            if (!*slot || window == x_focused) {
                *slot = window;
            } else if (*slot != x_focused) {
                /* Openbox can coalesce focus notifications before a launcher
                 * request. Use actual stacking order, not mapping order. */
                if (!stack)
                    stack = x11_windows(XInternAtom(x_display, "_NET_CLIENT_LIST_STACKING", False), &layers);
                Window top = managed[i].previous;
                for (unsigned long j = layers; j > 0; j--) {
                    if (stack[j-1] == *slot || stack[j-1] == window) {
                        top = stack[j-1];
                        break;
                    }
                }
                if (top == window) *slot = window;
            }
            break;
        }
        if (hint.res_name) XFree(hint.res_name);
        if (hint.res_class) XFree(hint.res_class);
        if (firefox && (!x_firefox || window == x_focused)) x_firefox = window;
    }
    if (stack) XFree(stack);
    send_files_place();
    if (clients) XFree(clients);
    x11_watch_dock(X_DOCK_FILES, x_files);
    x11_watch_dock(X_DOCK_PHOTOS, x_photos);
    x11_watch_dock(X_DOCK_ARCHIVE, x_archive);
    for (unsigned i = 0; i < SYSTEM_APP_COUNT; i++) x11_watch_dock(i, x_system_apps[i]);
    x11_menu_refresh();
}

static void x11_window_message(Window target, Atom message, long first, long second, long third) {
    XEvent event = {0};
    event.xclient.type = ClientMessage;
    event.xclient.window = target;
    event.xclient.message_type = message;
    event.xclient.format = 32;
    event.xclient.data.l[0] = first;
    event.xclient.data.l[1] = second;
    event.xclient.data.l[2] = third;
    XSendEvent(x_display, DefaultRootWindow(x_display), False,
               SubstructureRedirectMask | SubstructureNotifyMask, &event);
    XFlush(x_display);
}

#include "focus_menu.h"
#include "display_trial.h"

/* The shell is also a maximized X client. Keep its wallpaper underneath
 * standalone apps; promote it only for embedded UI and popups. */
void platform_desktop_layer(int foreground) {
    static int below;
    int want_below = 0;
    if (!x_display) return;
    if (!foreground && !x_firefox)
        for (unsigned i = 0; i < X_DOCK_COUNT; i++)
            if (x_dock[i].window && !x_dock[i].minimized) want_below = 1;
    if (below == want_below) return;
    below = want_below;
    x11_window_message(x_window, XInternAtom(x_display, "_NET_WM_STATE", False),
                       below, XInternAtom(x_display, "_NET_WM_STATE_BELOW", False), 0);
    if (foreground) x11_window_message(x_window, x_active, 2, CurrentTime, x_focused);
}

static void x11_set_icon(void) {
    enum { SIZE = 48, MARK_WIDTH = 40, MARK_HEIGHT = MARK_WIDTH * BOOT_LOGO_H / BOOT_LOGO_W };
    unsigned long icon[2 + SIZE * SIZE] = {SIZE, SIZE};
    for (unsigned y = 0; y < SIZE; y++) {
        for (unsigned x = 0; x < SIZE; x++) {
            unsigned shade = 17;
            int mx = (int)x - (SIZE - MARK_WIDTH) / 2;
            int my = (int)y - (SIZE - MARK_HEIGHT) / 2;
            if (mx >= 0 && mx < MARK_WIDTH && my >= 0 && my < MARK_HEIGHT) {
                unsigned alpha = icon_mask_opacity(boot_logo, BOOT_LOGO_W, BOOT_LOGO_H,
                                                   MARK_WIDTH, MARK_HEIGHT, mx, my);
                shade += 235 * alpha / 255;
            }
            icon[2 + y * SIZE + x] = 0xff000000UL | shade * 0x010101UL;
        }
    }
    Atom name = XInternAtom(x_display, "_NET_WM_ICON", False);
    XChangeProperty(x_display, x_window, name, XA_CARDINAL, 32, PropModeReplace,
                    (const unsigned char *)icon, 2 + SIZE * SIZE);
}

static int x11_open(void) {
    x_display = XOpenDisplay(NULL);
    if (!x_display) return 0;
    XSetErrorHandler(x11_ignore_stale_window);
    int screen = DefaultScreen(x_display);
    x_window = XCreateSimpleWindow(x_display, RootWindow(x_display, screen),
                                   0, 0, W, H, 0, 0, BlackPixel(x_display, screen));
    if (!x_window || !x11_surface(W, H)) return 0;
    XStoreName(x_display, x_window, "MayOS Desktop");
    x11_set_icon();
    Atom decorations = XInternAtom(x_display, "_MOTIF_WM_HINTS", False);
    unsigned long hints[] = {2, 0, 0, 0, 0};
    XChangeProperty(x_display, x_window, decorations, decorations, 32,
                    PropModeReplace, (const unsigned char *)hints, 5);
    x_clients = XInternAtom(x_display, "_NET_CLIENT_LIST", False);
    x_active = XInternAtom(x_display, "_NET_ACTIVE_WINDOW", False);
    x_wm_state = XInternAtom(x_display, "WM_STATE", False);
    x_request_close = XInternAtom(x_display, "_NET_CLOSE_WINDOW", False);
    x11_menu_init();
#ifdef MAYOS_XRANDR
    rr_init();
#endif
    fullscreen_atom = XInternAtom(x_display, "_NET_WM_STATE_FULLSCREEN", False);
    fullscreen_key = XKeysymToKeycode(x_display, XK_F11);
    XSelectInput(x_display, DefaultRootWindow(x_display), PropertyChangeMask);
    x11_refresh_apps();
    x_close = XInternAtom(x_display, "WM_DELETE_WINDOW", False);
    XSetWMProtocols(x_display, x_window, &x_close, 1);
    XSelectInput(x_display, x_window, ExposureMask | StructureNotifyMask | KeyPressMask |
                 PointerMotionMask | ButtonPressMask | ButtonReleaseMask | FocusChangeMask);
    Atom window_state = XInternAtom(x_display, "_NET_WM_STATE", False);
    Atom maximized[] = {XInternAtom(x_display, "_NET_WM_STATE_MAXIMIZED_HORZ", False),
                        XInternAtom(x_display, "_NET_WM_STATE_MAXIMIZED_VERT", False)};
    XChangeProperty(x_display, x_window, window_state, XA_ATOM, 32,
                    PropModeReplace, (const unsigned char *)maximized, 2);
    /* The MayOS content renders the cursor to match its configured style. */
    char clear = 0;
    Pixmap bitmap = XCreateBitmapFromData(x_display, x_window, &clear, 1, 1);
    XColor color = {0};
    Cursor invisible = XCreatePixmapCursor(x_display, bitmap, bitmap, &color, &color, 0, 0);
    XDefineCursor(x_display, x_window, invisible);
    XFreeCursor(x_display, invisible);
    XFreePixmap(x_display, bitmap);
    XMapWindow(x_display, x_window);
    XFlush(x_display);
    return 1;
}

/* Launch only after the desktop has repainted and hidden its launcher. */
static void x11_start_screenshot(void) {
    if (!screenshot_pending) return;
    screenshot_pending = 0;
    XSync(x_display, False);
    pid_t pid = fork();
    if (pid == 0) {
        execl("/usr/bin/mayos-screenshot", "mayos-screenshot", (char *)NULL);
        _exit(127);
    }
    if (pid > 0) screenshot_child = pid;
    else serial("MayOS: screenshot launch failed\n");
}

static void x11_present(u32 *pixels) {
    surface_present(&display, pixels, display_scale_mode);
    /* The foreground client covers the desktop, but the menu/status bar
     * and an optional popover above it still need their current pixels. */
    if ((!native_menu.fullscreen || screenshot_pending) && !fullscreen_present())
        XPutImage(x_display, x_window, DefaultGC(x_display, DefaultScreen(x_display)),
                  x_image, 0, 0, 0, 0, x_width, x_height);
    x11_menu_present();
    XFlush(x_display);
    x11_start_screenshot();
}

static void x11_mouse(int x, int y, int *mouse_x, int *mouse_y) {
    *mouse_x = surface_screen_to_desktop(&display, display_scale_mode, x < 0 ? 0 : (u32)x, 0);
    *mouse_y = surface_screen_to_desktop(&display, display_scale_mode, y < 0 ? 0 : (u32)y, 1);
}

static int x11_input(int *mouse_x, int *mouse_y, int *buttons, int *key) {
    if (menu_clear_buttons) {
        menu_clear_buttons = 0;
        *buttons = 0;
        return 1;
    }
    for (unsigned i = 0; i < sizeof(firefox_children) / sizeof(firefox_children[0]); i++)
        if (firefox_children[i] && waitpid(firefox_children[i], NULL, WNOHANG) == firefox_children[i])
            firefox_children[i] = 0;
    if (files_child && waitpid(files_child, NULL, WNOHANG) == files_child) {
        files_child = 0;
        pending_place = FILES_RESUME;
    }
    if (photos_child && waitpid(photos_child, NULL, WNOHANG) == photos_child)
        photos_child = 0;
    if (archive_child && waitpid(archive_child, NULL, WNOHANG) == archive_child)
        archive_child = 0;
    if (screenshot_child && waitpid(screenshot_child, NULL, WNOHANG) == screenshot_child)
        screenshot_child = 0;
    for (unsigned i = 0; i < sizeof(system_app_children) / sizeof(system_app_children[0]); i++)
        if (system_app_children[i] && waitpid(system_app_children[i], NULL, WNOHANG) == system_app_children[i])
            system_app_children[i] = 0;
    static time_t last_check;
    time_t now = time(NULL);
    if (now != last_check) {
        last_check = now;
        int ready = geteuid() != 0 && access("/usr/bin/firefox-esr", X_OK) == 0;
        if (ready != firefox_ready) {
            firefox_ready = ready;
            return 1;
        }
    }
    /* A fullscreen transition exposes many rectangles and changes state
     * and geometry together. Apply all queued bookkeeping before painting
     * once; never defer a button or key behind dozens of full-frame uploads. */
    int budget = 64, repaint = 0;
    while (budget-- && XPending(x_display)) {
        XEvent event;
        XNextEvent(x_display, &event);
#ifdef MAYOS_XRANDR
        if (rr_changed(&event)) { repaint = 1; continue; }
#endif
#ifdef MAYOS_MENU_SHAPE
        if (menu_shape && event.type == menu_shape_event + ShapeNotify) {
            XShapeEvent *shape = (XShapeEvent *)&event;
            if (shape->kind == ShapeInput && shape->shaped)
                fullscreen_frame_shape(shape->window);
            continue;
        }
#endif
        switch (event.type) {
        case PropertyNotify:
            if (event.xproperty.window == menu_owner &&
                (event.xproperty.atom == menu_protocols || event.xproperty.atom == menu_state ||
                 event.xproperty.atom == menu_allowed)) {
                x11_menu_actions();
                repaint = 1; break;
            }
            if (event.xproperty.window == DefaultRootWindow(x_display) &&
                (event.xproperty.atom == x_clients || event.xproperty.atom == x_active)) {
                x11_refresh_apps();
                repaint = 1; break;
            }
            if (event.xproperty.atom == x_wm_state) {
                for (unsigned i = 0; i < X_DOCK_COUNT; i++)
                    if (event.xproperty.window == x_dock[i].window) {
                        x11_read_dock_state(i);
                        repaint = 1; break;
                    }
            }
            break;
        case ConfigureNotify:
            if (event.xconfigure.window != x_window) {
                if (event.xconfigure.window != menu_owner) break;
                x11_menu_position(&event.xconfigure);
                repaint = 1; break;
            }
            {
                Window child;
                XTranslateCoordinates(x_display, x_window, DefaultRootWindow(x_display), 0, 0,
                                      &menu_origin_x, &menu_origin_y, &child);
                x11_menu_size(&menu_bar, 0, 0, 0, 0);
                x11_menu_size(&menu_popup, 0, 0, 0, 0);
            }
            if ((unsigned)event.xconfigure.width != x_width || (unsigned)event.xconfigure.height != x_height)
                x11_surface(event.xconfigure.width, event.xconfigure.height);
            x11_menu_position(NULL);
            repaint = 1; break;
        case EnterNotify: case LeaveNotify:
            if (event.xcrossing.window != menu_bar.window || menu_grab) break;
            menu_revealed = event.type == EnterNotify;
            if (menu_revealed)
                x11_mouse(event.xcrossing.x_root - menu_origin_x, event.xcrossing.y_root - menu_origin_y,
                          mouse_x, mouse_y);
            else *mouse_y = 32;
            return 1;
        case Expose:
            if (event.xexpose.count) break;
#ifdef MAYOS_MENU_SHAPE
            if (event.xexpose.window == x_window && transition.backing) break;
#endif
            repaint = 1; break;
        case FocusOut:
            if (event.xfocus.window == x_window && event.xfocus.mode != NotifyGrab)
                gui_desktop_lost_focus();
            gui_cancel_title_press();
            *buttons = 0;
            return 1;
        case MotionNotify:
            x11_mouse(event.xmotion.x_root - menu_origin_x, event.xmotion.y_root - menu_origin_y, mouse_x, mouse_y);
            return 1;
        case ButtonPress: case ButtonRelease: {
            unsigned int click = event.xbutton.button;
            int bit = click == Button1 ? 1 : click == Button3 ? 2 : click == Button2 ? 4 : 0;
            x11_mouse(event.xbutton.x_root - menu_origin_x, event.xbutton.y_root - menu_origin_y, mouse_x, mouse_y);
            if (event.type == ButtonPress) *buttons |= bit; else *buttons &= ~bit;
            if (event.type == ButtonPress && (click == Button4 || click == Button5))
                *key = click == Button4 ? 0x101 : 0x102;
            return 1;
        }
        case KeyPress: {
            if (menu_grab && XLookupKeysym(&event.xkey, 0) == XK_Escape) {
                gui_cancel_menu(1);
                platform_menu_end(0);
                return 1;
            }
            if (XLookupKeysym(&event.xkey, 0) == XK_F11) {
                if (fullscreen_binding && (event.xkey.window == fullscreen_binding ||
                    (event.xkey.window == x_window && menu_grab == fullscreen_binding)))
                    fullscreen_native();
                else if (event.xkey.window == x_window && x_focused == x_window)
                    *key = MAYOS_KEY_FULLSCREEN;
                return 1;
            }
            if (XLookupKeysym(&event.xkey, 0) == XK_Print) {
                *key = MAYOS_KEY_SCREENSHOT;
                return 1;
            }
            left_shift = !!(event.xkey.state & ShiftMask);
            left_ctrl = !!(event.xkey.state & ControlMask);
            right_shift = right_ctrl = 0;
            caps_lock = !!(event.xkey.state & LockMask);
            if (event.xkey.keycode >= 8 && (*key = keycode(event.xkey.keycode - 8, 1)))
                return 1;
            KeySym symbol;
            char characters[8];
            int length = XLookupString(&event.xkey, characters, sizeof(characters), &symbol, NULL);
            if (symbol == XK_KP_Enter) {
                *key = '\n';
                return 1;
            }
            if (length == 1 && (symbol == XK_KP_Equal || (symbol >= XK_KP_0 && symbol <= XK_KP_9) ||
                                (symbol >= XK_KP_Multiply && symbol <= XK_KP_Divide))) {
                *key = characters[0];
                return 1;
            }
            break;
        }
        case ClientMessage:
            if (event.xclient.message_type == menu_protocols && event.xclient.format == 32 &&
                (Atom)event.xclient.data.l[0] == x_close) exit(0);
            break;
        }
    }
    return repaint;
}

int platform_files_ready(void) {
    return geteuid() != 0 && access(MAYOS_FILES_PATH, X_OK) == 0;
}

int platform_files_state(void) {
    return x11_dock_state(X_DOCK_FILES);
}

void platform_files_window_action(int close) {
    if (!x_files) return;
    if (close) x11_window_message(x_files, x_request_close, CurrentTime, 2, 0);
    else XIconifyWindow(x_display, x_files, DefaultScreen(x_display));
}

int platform_files_location(enum FilesPlace place) {
    x11_refresh_apps();
    if (x_files) {
        pending_place = place;
        send_files_place();
        x11_window_message(x_files, x_active, 2, CurrentTime, x_focused);
        return 1;
    }
    if (files_child) {
        if (place != FILES_RESUME) pending_place = place;
        return 1;
    }
    if (!platform_files_ready()) return 0;
    char *args[] = {"mayos-files", NULL};
    pid_t child;
    if (posix_spawn(&child, MAYOS_FILES_PATH, NULL, NULL, args, environ)) return 0;
    files_child = child;
    pending_place = place;
    return 1;
}

int platform_files_open(void) {
    return platform_files_location(FILES_RESUME);
}

/* Only expose Photos when its optional executable has been installed. */
int platform_photos_ready(void) {
    return geteuid() != 0 && access("/usr/bin/mayos-photos", X_OK) == 0;
}

int platform_photos_state(void) {
    return x11_dock_state(X_DOCK_PHOTOS);
}

void platform_photos_window_action(int close) {
    if (!x_photos) return;
    if (close) x11_window_message(x_photos, x_request_close, CurrentTime, 2, 0);
    else XIconifyWindow(x_display, x_photos, DefaultScreen(x_display));
}

int platform_photos_open(void) {
    x11_refresh_apps();
    if (x_photos) {
        x11_window_message(x_photos, x_active, 2, CurrentTime, x_focused);
        return 1;
    }
    if (photos_child) return 1;
    if (!platform_photos_ready()) return 0;
    pid_t pid = fork();
    if (pid < 0) return 0;
    if (!pid) {
        execl("/usr/bin/mayos-photos", "mayos-photos", (char *)NULL);
        _exit(127);
    }
    photos_child = pid;
    return 1;
}

int platform_archive_ready(void) {
    return geteuid() != 0 && access("/usr/bin/mayos-archive", X_OK) == 0;
}

int platform_archive_state(void) {
    return x11_dock_state(X_DOCK_ARCHIVE);
}

void platform_archive_window_action(int close) {
    if (!x_archive) return;
    if (close) x11_window_message(x_archive, x_request_close, CurrentTime, 2, 0);
    else XIconifyWindow(x_display, x_archive, DefaultScreen(x_display));
}

int platform_archive_open(void) {
    x11_refresh_apps();
    if (x_archive) {
        x11_window_message(x_archive, x_active, 2, CurrentTime, x_focused);
        return 1;
    }
    if (!platform_archive_ready()) return 0;
    if (archive_child) return 1;
    pid_t pid = fork();
    if (pid < 0) return 0;
    if (!pid) {
        execl("/usr/bin/mayos-archive", "mayos-archive", (char *)NULL);
        _exit(127);
    }
    /* Reap in the event loop, as with the Photos viewer. */
    archive_child = pid;
    return 1;
}

int platform_screenshot_ready(void) {
    return geteuid() != 0 && access("/usr/bin/mayos-screenshot", X_OK) == 0;
}

int platform_screenshot_open(void) {
    if (!platform_screenshot_ready()) return 0;
    if (!screenshot_child && !screenshot_pending) screenshot_pending = 1;
    return 1;
}

int platform_browser_ready(void) {
    return firefox_ready;
}

int platform_browser_state(void) {
    return !x_firefox ? 0 : x_firefox == x_focused ? 2 : 1;
}

void platform_browser_window_action(int close) {
    if (!x_firefox) return;
    if (close) x11_window_message(x_firefox, x_request_close, CurrentTime, 2, 0);
    else
        XIconifyWindow(x_display, x_firefox, DefaultScreen(x_display));
}

int platform_browser_open(void) {
    if (!platform_browser_ready()) return 0;
    if (x_firefox) {
        x11_window_message(x_firefox, x_active, 2, CurrentTime, x_focused);
        serial("MayOS Linux: Firefox restored from the desktop\n");
        return 1;
    }
    for (unsigned i = 0; i < sizeof(firefox_children) / sizeof(firefox_children[0]); i++) {
        if (firefox_children[i]) continue;
        pid_t pid = fork();
        if (pid < 0) return 0;
        if (!pid) {
            execl("/usr/bin/firefox-esr", "firefox-esr", "about:blank", (char *)NULL);
            _exit(127);
        }
        firefox_children[i] = pid;
        serial("MayOS Linux: Firefox launched from the desktop\n");
        return 1;
    }
    return 0;
}

static const char *system_app_path(enum PlatformSystemApp app) {
    static const char *const paths[SYSTEM_APP_COUNT] = {
        [SYSTEM_APP_PDF] = MAYOS_PDF_PATH,
        [SYSTEM_APP_CLOCK] = MAYOS_CLOCK_PATH,
        [SYSTEM_APP_PAINT] = MAYOS_PAINT_PATH,
        [SYSTEM_APP_PLAYER] = MAYOS_PLAYER_PATH,
    };
    return paths[app];
}

int platform_system_app_ready(enum PlatformSystemApp app) {
    return geteuid() != 0 && access(system_app_path(app), X_OK) == 0;
}

int platform_system_app_state(enum PlatformSystemApp app) {
    return x11_dock_state(app);
}

/* A Dock click raises the desktop. Bring Paint's existing modal forward
 * rather than closing its parent again while a save decision is pending. */
static int x11_raise_paint_dialog(Window paint) {
    unsigned long count;
    Window *clients = x11_windows(x_clients, &count);
    Window dialog = None;
    while (count && !dialog) {
        Window child = clients[--count], owner;
        if (XGetTransientForHint(x_display, child, &owner) && owner == paint)
            dialog = child;
    }
    if (clients) XFree(clients);
    if (!dialog) return 0;
    x11_window_message(dialog, x_active, 2, CurrentTime, x_focused);
    return 1;
}

void platform_system_app_window_action(enum PlatformSystemApp app, int close) {
    Window window = x_system_apps[app];
    if (!window) return;
    if (close && app == SYSTEM_APP_PAINT) {
        if (x11_raise_paint_dialog(window)) return;
        /* Let the WM activate the owner before it delivers WM_DELETE_WINDOW,
         * so Openbox doesn't leave the new confirmation behind the desktop. */
        x11_window_message(window, x_active, 2, CurrentTime, x_focused);
    }
    if (close) x11_window_message(window, x_request_close, CurrentTime, 2, 0);
    else XIconifyWindow(x_display, window, DefaultScreen(x_display));
}

int platform_system_app_open(enum PlatformSystemApp app) {
    x11_refresh_apps();
    if (x_system_apps[app]) {
        if (app == SYSTEM_APP_PAINT && x11_raise_paint_dialog(x_system_apps[app])) return 1;
        x11_window_message(x_system_apps[app], x_active, 2, CurrentTime, x_focused);
        return 1;
    }
    pid_t *child = &system_app_children[app];
    if (*child) return 1;
    if (!platform_system_app_ready(app)) return 0;
    const char *path = system_app_path(app);
    pid_t pid = fork();
    if (pid < 0) return 0;
    if (!pid) {
        execl(path, path, (char *)NULL);
        _exit(127);
    }
    *child = pid;
    return 1;
}
