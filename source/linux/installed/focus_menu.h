/* The installed shell draws its own menu bar. A normal click on its canvas
 * would activate/raise the wallpaper before the application could respond.
 * Instead, present just the bar and its open popup above the focused client.
 * These windows never enter the WM client list and never accept X focus. */
#include <X11/cursorfont.h>
#ifdef MAYOS_MENU_SHAPE
#include <X11/extensions/shape.h>
static int menu_shape, menu_shape_event;
#endif
#include "../menu_protocols.h"

typedef struct { Window window; int x, y, width, height; } MenuSurface;
static MenuSurface menu_bar, menu_popup;
static Cursor menu_arrow;
static NativeMenu native_menu;
static Window menu_owner, menu_grab;
static Atom menu_state, menu_horz, menu_vert, menu_allowed, menu_min, menu_max_h, menu_max_v;
static int menu_origin_x, menu_origin_y, menu_client_left, menu_client_top;
static int menu_client_right, menu_client_bottom;
static int menu_revealed, menu_clear_buttons;

const NativeMenu *platform_menu(void) { return &native_menu; }

static void x11_menu_init(void) {
#ifdef MAYOS_MENU_SHAPE
    int error;
    menu_shape = XShapeQueryExtension(x_display, &menu_shape_event, &error);
#endif
    menu_protocols_init(x_display);
    menu_state = XInternAtom(x_display, "_NET_WM_STATE", False);
    menu_horz = XInternAtom(x_display, "_NET_WM_STATE_MAXIMIZED_HORZ", False);
    menu_vert = XInternAtom(x_display, "_NET_WM_STATE_MAXIMIZED_VERT", False);
    menu_allowed = XInternAtom(x_display, "_NET_WM_ALLOWED_ACTIONS", False);
    menu_min = XInternAtom(x_display, "_NET_WM_ACTION_MINIMIZE", False);
    menu_max_h = XInternAtom(x_display, "_NET_WM_ACTION_MAXIMIZE_HORZ", False);
    menu_max_v = XInternAtom(x_display, "_NET_WM_ACTION_MAXIMIZE_VERT", False);
    menu_arrow = XCreateFontCursor(x_display, XC_left_ptr);
    XSetWindowAttributes options = {
        .override_redirect = True, .save_under = True, .cursor = menu_arrow,
        .event_mask = ButtonPressMask | ButtonReleaseMask | PointerMotionMask |
                      EnterWindowMask | LeaveWindowMask | ExposureMask
    };
    MenuSurface *layers[] = {&menu_bar, &menu_popup};
    for (int i = 0; i < 2; i++) {
        layers[i]->window = XCreateWindow(x_display, DefaultRootWindow(x_display), 0, 0, 1, 1, 0,
            CopyFromParent, InputOutput, CopyFromParent,
            CWOverrideRedirect | CWSaveUnder | CWCursor | CWEventMask, &options);
        XStoreName(x_display, layers[i]->window, i ? "MayOS Application Menu" : "MayOS Menu Bar");
    }
}

static void x11_menu_size(MenuSurface *s, int x, int y, int w, int h) {
    if (w <= 0 || h <= 0) {
        if (s->width) XUnmapWindow(x_display, s->window);
        s->width = 0;
        return;
    }
    if (s->x != x || s->y != y || s->width != w || s->height != h)
        XMoveResizeWindow(x_display, s->window, menu_origin_x + x, menu_origin_y + y, w, h);
    if (!s->width) XMapRaised(x_display, s->window);
    s->x = x; s->y = y; s->width = w; s->height = h;
}

static void x11_menu_present(void) {
    MenuSurface *layers[] = {&menu_bar, &menu_popup};
    for (int i = 0; i < 2; i++) {
        MenuSurface *s = layers[i];
        if (s->width)
            XPutImage(x_display, s->window, DefaultGC(x_display, DefaultScreen(x_display)),
                      x_image, s->x, s->y, 0, 0, s->width, s->height);
    }
}

void platform_menu_end(int activate_desktop) {
    if (menu_grab) {
        XUngrabKeyboard(x_display, CurrentTime);
        XUngrabPointer(x_display, CurrentTime);
        XFlush(x_display);  /* Give the next key back before painting. */
        menu_grab = None;
        menu_clear_buttons = 1; /* The matching release can go to another client. */
        menu_revealed = 0;
    }
    x11_menu_size(&menu_popup, 0, 0, 0, 0);
    if (activate_desktop)
        x11_window_message(x_window, x_active, 2, CurrentTime, x_focused);
}

/* Convert logical edges, rather than rounding a size separately. Shares the
 * desktop's existing scale and letterbox; never reserves a new work area. */
static int x11_menu_edge(int pos, int vertical) {
    u32 w, h;
    int x, y;
    surface_layout(&display, display_scale_mode, &w, &h, &x, &y);
    int value = vertical ? y + (pos * (int)h + H - 1) / H : x + (pos * (int)w + W - 1) / W;
    int limit = vertical ? (int)x_height : (int)x_width;
    return value < 0 ? 0 : value > limit ? limit : value;
}

#include "fullscreen.h"

static void x11_menu_popup(int x, int y, int width, int height) {
    int px = x11_menu_edge(x, 0), py = x11_menu_edge(y, 1);
    int w = x11_menu_edge(x + width, 0) - px, h = x11_menu_edge(y + height, 1) - py;
    if (menu_popup.x == px && menu_popup.y == py && menu_popup.width == w && menu_popup.height == h)
        return;
    x11_menu_size(&menu_popup, px, py, w, h);
#ifdef MAYOS_MENU_SHAPE
    if (!menu_shape || !menu_popup.width) return;
    /* Only expose the card, not the desktop behind its rounded corners.
     * Use the same logical radius and pixel sampling as ui_card. */
    enum { R = 13 };
    XRectangle bands[R];
    int count = 0;
    for (int row = 0; row < R; row++) {
        int dy = R - row - 1, inset = 0;
        while ((R - inset - 1) * (R - inset - 1) + dy * dy > R * R) inset++;
        int left = x11_menu_edge(x + inset, 0), right = x11_menu_edge(x + width - inset, 0);
        int top = x11_menu_edge(y + row, 1), bottom = x11_menu_edge(y + height - row, 1);
        if (right > left && bottom > top)
            bands[count++] = (XRectangle){left - px, top - py, right - left, bottom - top};
        if (!inset) break;
    }
    XShapeCombineRectangles(x_display, menu_popup.window, ShapeBounding, 0, 0,
                            bands, count, ShapeSet, Unsorted);
#endif
}

static void x11_menu_bar(int bar_end, int open) {
    int left = x11_menu_edge(0, 0), top = x11_menu_edge(0, 1);
    int bottom = x11_menu_edge(32, 1), right = x11_menu_edge(bar_end, 0);
    int x1 = menu_client_left > left ? menu_client_left : left;
    int y1 = menu_client_top > top ? menu_client_top : top + 1;
    int x2 = menu_client_right < right ? menu_client_right : right;
    int y2 = menu_client_bottom < bottom ? menu_client_bottom : bottom;
    int collapsed = !native_menu.fullscreen && !menu_revealed && !open && x1 < x2 && y1 < y2;
#ifdef MAYOS_MENU_SHAPE
    /* A partially overlapping title bar must not turn the *visible* menu
     * labels into clicks on the wallpaper. Leave only the overlap uncovered. */
    static XRectangle last;
    XRectangle clip = {0};
    if (menu_shape && collapsed && (x1 > left || y1 > top + 1 || x2 < right || y2 < bottom)) {
        clip = (XRectangle){x1 - left, y1 - top, x2 - x1, y2 - y1};
        collapsed = 0;
    }
    int reshape = menu_shape && (memcmp(&clip, &last, sizeof clip) ||
                                 (clip.width && (menu_bar.width != right - left ||
                                                 menu_bar.height != bottom - top)));
#endif
    /* A maximized window keeps all its original title controls. Touch the
     * top edge to reveal the menus; they retract after dismissal. */
    x11_menu_size(&menu_bar, left, top, right - left, collapsed ? 1 : bottom - top);
#ifdef MAYOS_MENU_SHAPE
    if (reshape) {
        XShapeCombineMask(x_display, menu_bar.window, ShapeBounding, 0, 0, None, ShapeSet);
        if (clip.width)
            XShapeCombineRectangles(x_display, menu_bar.window, ShapeBounding, 0, 0,
                                    &clip, 1, ShapeSubtract, Unsorted);
        last = clip;
    }
#endif
}

int platform_menu_overlay(int bar_end, int x, int y, int width, int height) {
    if (native_menu.fullscreen && bar_end) bar_end = W;
    if (!menu_owner || !bar_end || !width) platform_menu_end(0);
    if (!menu_owner || !bar_end) {
        x11_menu_size(&menu_bar, 0, 0, 0, 0);
        return 0;
    }
    x11_menu_bar(bar_end, width != 0);
    if (native_menu.fullscreen && menu_bar.width) XRaiseWindow(x_display, menu_bar.window);
    if (width) {
        if (!menu_grab) {
            unsigned mask = ButtonPressMask | ButtonReleaseMask | PointerMotionMask;
            if (XGrabPointer(x_display, x_window, False, mask, GrabModeAsync, GrabModeAsync,
                             None, menu_arrow, CurrentTime) != GrabSuccess) return -1;
            if (XGrabKeyboard(x_display, x_window, False, GrabModeAsync,
                              GrabModeAsync, CurrentTime) != GrabSuccess) {
                XUngrabPointer(x_display, CurrentTime);
                return -1;
            }
            menu_grab = menu_owner;
        }
        x11_menu_popup(x, y, width, height);
    }
    return 1;
}

/* Only the active XID, not the app's last Dock slot, may receive a command.
 * Check focus at dispatch too: a pending root property event may be queued
 * behind the click. Never retarget an old popup to a surviving sibling. */
void platform_menu_invoke(int action, enum FilesPlace place) {
    Window target = menu_grab;
    if (place == FILES_RESUME && action == MAY_CMD_FULLSCREEN &&
        target && target == menu_owner && (native_menu.actions & MAY_BIT(action))) {
        fullscreen_native();
        return;
    }
    platform_menu_end(0);
    if (!target || target != menu_owner || native_menu.dialog) return;
    unsigned long count;
    Window *active = x11_windows(x_active, &count);
    int current = count && active[0] == target;
    if (active) XFree(active);
    if (!current) return;
    if (place != FILES_RESUME) {
        if (native_menu.app != NATIVE_FILES) return;
        if (platform_files_thunar_places()) {
            /* The active, non-modal Thunar gets only fixed folder requests;
             * never send the in-house IPC or synthesize a key into a client. */
            if ((place == FILES_HOME || place == FILES_DOCUMENTS || place == FILES_DESKTOP ||
                 place == FILES_TRASH) && !platform_files_location(place))
                gui_files_launch_failed();
            return;
        }
        if (!(native_menu.actions & MAY_BIT(MAY_CMD_LOCATION))) return;
    } else {
        if (action < 0 || action > MAY_CMD_CLOSE || !(native_menu.actions & MAY_BIT(action))) return;
        if (action == MAY_CMD_MINIMIZE) {
            XIconifyWindow(x_display, target, DefaultScreen(x_display));
            return;
        }
        if (action == MAY_CMD_MAXIMIZE) {
            x11_window_message(target, menu_state, !native_menu.maximized, menu_horz, menu_vert);
            return;
        }
        if (action == MAY_CMD_CLOSE) {
            x11_window_message(target, x_request_close, CurrentTime, 2, 0);
            return;
        }
    }
    XEvent event = {0};
    event.xclient.type = ClientMessage;
    event.xclient.window = target;
    event.xclient.format = 32;
    event.xclient.message_type = place ? XInternAtom(x_display, MAYOS_FILES_NAVIGATE, False) : menu_protocols;
    event.xclient.data.l[0] = place ? (long)place : (long)menu_atoms[action];
    XSendEvent(x_display, target, False, NoEventMask, &event);
    XFlush(x_display);
}

static enum NativeApp x11_menu_app(Window window) {
    if (window == x_files) return NATIVE_FILES;
    if (window == x_photos) return NATIVE_PHOTOS;
    if (window == x_archive) return NATIVE_ARCHIVE;
    if (window == x_firefox) return NATIVE_FIREFOX;
    for (unsigned i = 0; i < SYSTEM_APP_COUNT; i++)
        if (window == x_system_apps[i]) return NATIVE_PDF + i;
    return NATIVE_OTHER;
}

static void x11_menu_actions(void) {
    if (!menu_owner || native_menu.dialog) return;
    int was_fullscreen = native_menu.fullscreen;
    native_menu.fullscreen = 0;
    native_menu.actions = 0;
    Atom *protocols = NULL;
    int n = 0;
    if (XGetWMProtocols(x_display, menu_owner, &protocols, &n)) {
        for (int i = 0; i < n; i++) {
            int command = menu_command(protocols[i]);
            if (command >= 0) native_menu.actions |= MAY_BIT(command);
        }
        XFree(protocols);
    }
    Atom props[] = { menu_state, menu_allowed };
    for (int i = 0; i < 2; i++) {
        Atom type;
        int format;
        unsigned long count, tail;
        unsigned char *data = NULL;
        int horizontal = 0, vertical = 0, minimize = 0;
        if (XGetWindowProperty(x_display, menu_owner, props[i], 0, 64, False, XA_ATOM,
                               &type, &format, &count, &tail, &data) == Success &&
            type == XA_ATOM && format == 32) {
            for (unsigned long j = 0; j < count; j++) {
                Atom a = ((Atom *)data)[j];
                horizontal |= a == (i ? menu_max_h : menu_horz);
                vertical |= a == (i ? menu_max_v : menu_vert);
                minimize |= a == menu_min;
                if (!i && a == fullscreen_atom) native_menu.fullscreen = 1;
            }
        }
        if (data) XFree(data);
        if (!i) native_menu.maximized = horizontal && vertical;
        else {
            if (minimize) native_menu.actions |= MAY_BIT(MAY_CMD_MINIMIZE);
            if (horizontal && vertical) native_menu.actions |= MAY_BIT(MAY_CMD_MAXIMIZE);
        }
    }
    if (fullscreen_supported_app()) {
        native_menu.actions |= MAY_BIT(MAY_CMD_FULLSCREEN);
        if (native_menu.fullscreen) fullscreen_client = menu_owner;
        else if (menu_owner == fullscreen_client) fullscreen_client = None;
    }
    if (native_menu.fullscreen) native_menu.actions &= ~MAY_BIT(MAY_CMD_MAXIMIZE);
    if (was_fullscreen != native_menu.fullscreen) {
        gui_cancel_menu(1);
        platform_menu_end(0);
        menu_revealed = 0;
    }
    if (fullscreen_supported_app() || native_menu.app == NATIVE_FIREFOX)
        fullscreen_layout(menu_owner, native_menu.fullscreen ? x11_menu_edge(32, 1) : 0);
}

static void x11_menu_position(const XConfigureEvent *event) {
    Window child;
    int left, top;
    if (!menu_owner || !XTranslateCoordinates(x_display, menu_owner, x_window, 0, 0,
                                               &left, &top, &child)) return;
    XWindowAttributes attr;
    if (!event && !XGetWindowAttributes(x_display, menu_owner, &attr)) return;
    menu_client_left = left;
    menu_client_top = top;
    menu_client_right = left + (event ? event->width : attr.width);
    menu_client_bottom = top + (event ? event->height : attr.height);
    if (native_menu.fullscreen && !native_menu.dialog &&
        (fullscreen_supported_app() || native_menu.app == NATIVE_FIREFOX))
        fullscreen_layout(menu_owner, x11_menu_edge(32, 1));
}

static void x11_menu_refresh(void) {
    Window target = x_focused == x_window ? None : x_focused;
    fullscreen_focus(x_focused);
    if (menu_owner != target) {
        fullscreen_finish();
        fullscreen_bind(None);
        if (target) gui_exit_fullscreen();
        /* A click on an ordinary desktop status icon focuses the desktop
         * itself. Do not dismiss the panel that click has just opened. */
        gui_cancel_menu(native_menu.fullscreen || target != None);
        platform_menu_end(0);
        menu_revealed = 0;
        if (menu_owner) {
            long mask = 0;
            for (int i = 0; i < X_DOCK_COUNT; i++)
                if (x_dock[i].window == menu_owner) mask = PropertyChangeMask;
            XSelectInput(x_display, menu_owner, mask);
        }
        menu_owner = target;
        native_menu = (NativeMenu){0};
        if (!target) return;
        XSelectInput(x_display, target, PropertyChangeMask | StructureNotifyMask);
        x11_menu_position(NULL);
    }
    if (!target) return;
    /* Use the owner resolved by this x11_refresh_apps pass. A focused
     * dialog borrows only its application's identity, never its actions. */
    Window owner = x_focused_dialog_owner ? x_focused_dialog_owner : target;
    native_menu.app = x11_menu_app(owner);
    native_menu.dialog = owner != target;
    if (native_menu.app == NATIVE_OTHER) {
        XClassHint hint;
        native_menu.name[0] = 0;
        if (XGetClassHint(x_display, owner, &hint)) {
            /* Use only a bounded class name, never a document title/path. */
            for (int i = 0; hint.res_class && i < (int)sizeof(native_menu.name) - 1; i++) {
                unsigned char c = hint.res_class[i];
                if (c < 32 || c >= 127) break;
                native_menu.name[i] = c;
                native_menu.name[i + 1] = 0;
            }
            if (hint.res_name) XFree(hint.res_name);
            if (hint.res_class) XFree(hint.res_class);
        }
    }
    if (native_menu.dialog) {
        /* An application modal can sit above its immersive parent. */
        Atom type;
        int format;
        unsigned long count, tail;
        unsigned char *data = NULL;
        native_menu.fullscreen = 0;
        if (XGetWindowProperty(x_display, owner, menu_state, 0, 64, False, XA_ATOM,
                               &type, &format, &count, &tail, &data) == Success &&
            type == XA_ATOM && format == 32)
            for (unsigned long i = 0; i < count; ++i)
                if (((Atom *)data)[i] == fullscreen_atom) native_menu.fullscreen = 1;
        if (data) XFree(data);
    }
    x11_menu_actions();
    fullscreen_bind(fullscreen_supported_app() ? target : None);
}
