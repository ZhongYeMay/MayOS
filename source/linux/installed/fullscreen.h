/* Installed X11 only. Keep the WM's real geometry and focus history intact.
 * A short, input-transparent iris reveals the new live layout. This avoids
 * repeatedly resizing clients, reflowing documents or restarting video.
 * The old frame stays inside the X server; it is discarded on completion,
 * screen change, owner change or a reversal. No compositor is required. */
#pragma once

static Atom fullscreen_atom;
static KeyCode fullscreen_key;
static Window fullscreen_binding, fullscreen_client;
static int fullscreen_motion = 1;

#ifdef MAYOS_MENU_SHAPE
enum { FULL_DURATION_MS = 280, FULL_STEP_MS = 16 };
static struct {
    Window layer, owner;
    Pixmap backing;
    int entering, center_x, center_y;
    unsigned width, height;
    uint64_t start, next;
} transition;

static uint64_t fullscreen_ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static void fullscreen_finish(void) {
    if (!transition.layer) return;
    XDestroyWindow(x_display, transition.layer);
    transition.layer = None;
    if (transition.backing) {
        XSetWindowBackground(x_display, x_window, BlackPixel(x_display, DefaultScreen(x_display)));
        XFreePixmap(x_display, transition.backing);
        transition.backing = None;
    }
    XFlush(x_display);
}

/* Ease all four edges independently about the actual application's center.
 * Move the top and bottom boundaries a little ahead of the sides. */
static void fullscreen_step(void) {
    if (!transition.layer) return;
    uint64_t now = fullscreen_ms();
    if (now < transition.next) return;
    uint64_t ms = now - transition.start;
    if (ms >= FULL_DURATION_MS || x_focused != transition.owner ||
        transition.width != x_width || transition.height != x_height) {
        fullscreen_finish();
        return;
    }
    transition.next = now + FULL_STEP_MS;
    double t = (double)ms / FULL_DURATION_MS;
    if (!transition.entering) t = 1.0 - t;
    double p = t * t * (3.0 - 2.0 * t);
    double q = p + 0.38 * p * (1.0 - p);
    int cx = transition.center_x, cy = transition.center_y;
    int x = (int)(cx * (1.0 - p)), y = (int)(cy * (1.0 - q));
    int r = (int)(cx + (x_width - cx) * p), b = (int)(cy + (x_height - cy) * q);
    XRectangle rects[4];
    int count = 0;
    if (transition.entering) {
        rects[count++] = (XRectangle){0, 0, x_width, y};
        rects[count++] = (XRectangle){0, b, x_width, x_height - b};
        rects[count++] = (XRectangle){0, y, x, b - y};
        rects[count++] = (XRectangle){r, y, x_width - r, b - y};
    } else rects[count++] = (XRectangle){x, y, r - x, b - y};
    XShapeCombineRectangles(x_display, transition.layer, ShapeBounding, 0, 0,
                            rects, count, ShapeSet, Unsorted);
    XFlush(x_display);
}

/* The X server can expose dozens of thin bands while the iris opens.
 * Cache a single complete shell frame, so an exposed area is immediately
 * correct instead of briefly flashing black and queuing another full paint. */
static int fullscreen_present(void) {
    if (!transition.layer || transition.width != x_width || transition.height != x_height)
        return 0;
    int screen = DefaultScreen(x_display);
    if (!transition.backing) {
        transition.backing = XCreatePixmap(x_display, x_window, x_width, x_height,
                                           DefaultDepth(x_display, screen));
    }
    XPutImage(x_display, transition.backing, DefaultGC(x_display, screen),
              x_image, 0, 0, 0, 0, x_width, x_height);
    XSetWindowBackgroundPixmap(x_display, x_window, transition.backing);
    XClearWindow(x_display, x_window);
    return 1;
}

static int fullscreen_idle(void) {
    if (!transition.layer) return 10;
    fullscreen_step();
    if (!transition.layer) return 10;
    if (XPending(x_display)) return 0;
    uint64_t now = fullscreen_ms();
    if (transition.next <= now) return 0;
    uint64_t wait_ms = transition.next - now;
    return wait_ms < 10 ? (int)wait_ms : 10;
}

static void fullscreen_begin(Window owner, int entering, int cx, int cy) {
    fullscreen_finish();
    if (!fullscreen_motion || !menu_shape || !owner || owner != x_focused ||
        x_width > 4096 || x_height > 2400 || menu_origin_x || menu_origin_y) return;
    int screen = DefaultScreen(x_display), major, minor;
    if ((unsigned)DisplayWidth(x_display, screen) != x_width ||
        (unsigned)DisplayHeight(x_display, screen) != x_height ||
        !XShapeQueryVersion(x_display, &major, &minor) || (major == 1 && !minor)) return;
    Window root = RootWindow(x_display, screen);
    Pixmap old = XCreatePixmap(x_display, root, x_width, x_height, DefaultDepth(x_display, screen));
    XGCValues values = {.subwindow_mode = IncludeInferiors, .graphics_exposures = False};
    GC gc = XCreateGC(x_display, root, GCSubwindowMode | GCGraphicsExposures, &values);
    XCopyArea(x_display, root, old, gc, 0, 0, x_width, x_height, 0, 0);
    XFreeGC(x_display, gc);
    XSetWindowAttributes attrs = {.override_redirect = True, .background_pixmap = old};
    Window layer = XCreateWindow(x_display, root, 0, 0, x_width, x_height, 0,
                                 CopyFromParent, InputOutput, CopyFromParent,
                                 CWOverrideRedirect | CWBackPixmap, &attrs);
    XFreePixmap(x_display, old);
    XShapeCombineRectangles(x_display, layer, ShapeInput, 0, 0, NULL, 0, ShapeSet, Unsorted);
    XStoreName(x_display, layer, "MayOS Fullscreen Transition");
    XMapRaised(x_display, layer);
    transition.layer = layer;
    transition.owner = owner;
    transition.entering = entering;
    transition.width = x_width;
    transition.height = x_height;
    transition.center_x = cx > 0 && cx < (int)x_width ? cx : (int)x_width / 2;
    transition.center_y = cy > 0 && cy < (int)x_height ? cy : (int)x_height / 2;
    transition.start = fullscreen_ms();
    transition.next = transition.start + FULL_STEP_MS;
}
#else
static void fullscreen_finish(void) {}
static int fullscreen_idle(void) { return 10; }
static int fullscreen_present(void) { return 0; }
static void fullscreen_begin(Window owner, int entering, int cx, int cy) {
    (void)owner; (void)entering; (void)cx; (void)cy;
}
#endif

static int fullscreen_supported_app(void) {
    return !native_menu.dialog && native_menu.app >= NATIVE_FILES && native_menu.app <= NATIVE_DEVICES;
}

/* The installed desktop runs Openbox. In fullscreen it owns the entire
 * monitor, ignoring struts. Keep that exact outer frame, its EWMH state and
 * restore rectangle, but reserve space INSIDE it for the shell's live bar.
 * Never reparent a client, edit preferences, or change the work area.
 * Only operate on a verified decoration-free full-monitor frame, and never
 * resize toplevels on a non-reparenting WM or dialogs/popups. */
static Window inset_client;
static int inset_top;

#ifdef MAYOS_MENU_SHAPE
static Window inset_frame;

/* Openbox can mirror a GTK client's input rectangle at (0,0) in its
 * full-monitor frame. Translate that copy by our inset too: otherwise
 * clicks on the last rows reach the desktop. Never change GTK's own
 * shape, and never widen an intentionally nonrectangular input region. */
static void fullscreen_frame_shape(Window frame) {
    if (!frame || frame != inset_frame || inset_client != menu_owner ||
        !native_menu.fullscreen) return;
    int count = 0, order;
    XRectangle *area = XShapeGetRectangles(x_display, frame, ShapeInput, &count, &order);
    if (area && count == 1 && area->x <= 0 && area->y <= 0 &&
        area->x + area->width >= (int)x_width &&
        area->y + area->height >= (int)x_height - inset_top &&
        area->y + area->height < (int)x_height)
        XShapeCombineShape(x_display, frame, ShapeInput, 0, inset_top,
                           inset_client, ShapeInput, ShapeSet);
    if (area) XFree(area);
}

static void fullscreen_watch_frame(Window frame) {
    if (frame == inset_frame || !menu_shape) return;
    if (inset_frame) XShapeSelectInput(x_display, inset_frame, 0);
    inset_frame = frame;
    if (frame) XShapeSelectInput(x_display, frame, ShapeNotifyMask);
}
#endif

static void fullscreen_layout(Window client, int top) {
    if (!client || (!top && client != inset_client)) return;
    XWindowAttributes child, frame;
    Window root, parent, *children = NULL;
    unsigned count;
    int previous = client == inset_client ? inset_top : 0;
    if (!top) {
        inset_client = None;
#ifdef MAYOS_MENU_SHAPE
        fullscreen_watch_frame(None);
#endif
    }
    if (!XGetWindowAttributes(x_display, client, &child) ||
        child.override_redirect || child.x || (child.y && child.y != previous) ||
        child.y == top || top < 0 || (unsigned)top >= x_height ||
        (unsigned)child.width != x_width || (unsigned)(child.height + child.y) != x_height ||
        !XQueryTree(x_display, client, &root, &parent, &children, &count)) return;
    if (children) XFree(children);
    if (!parent || parent == root || !XGetWindowAttributes(x_display, parent, &frame) ||
        frame.x != menu_origin_x || frame.y != menu_origin_y ||
        (unsigned)frame.width != x_width || (unsigned)frame.height != x_height) return;

    /* An ordinary ConfigureRequest on this child would be redirected to
     * Openbox and treated as an attempt to resize the outer frame. Restrict
     * the override to this single child-layout request on our connection. */
#ifdef MAYOS_MENU_SHAPE
    if (top) fullscreen_watch_frame(native_menu.app == NATIVE_FIREFOX ? parent : None);
#endif
    XSetWindowAttributes opts = {.override_redirect = True};
    XChangeWindowAttributes(x_display, client, CWOverrideRedirect, &opts);
    XMoveResizeWindow(x_display, client, 0, top, x_width, x_height - (unsigned)top);
    opts.override_redirect = False;
    XChangeWindowAttributes(x_display, client, CWOverrideRedirect, &opts);
    inset_client = top ? client : None;
    inset_top = top;
}

/* F11 belongs to MayOS windows only. No root key grab: Firefox and other
 * clients handle their own shortcuts, even when they use the same key. */
static void fullscreen_bind(Window owner) {
    if (owner == fullscreen_binding || !fullscreen_key) return;
    const unsigned mods[] = {0, LockMask, Mod2Mask, LockMask | Mod2Mask};
    for (unsigned i = 0; i < sizeof mods / sizeof *mods; ++i) {
        if (fullscreen_binding) XUngrabKey(x_display, fullscreen_key, mods[i], fullscreen_binding);
        if (owner) XGrabKey(x_display, fullscreen_key, mods[i], owner, False, GrabModeAsync, GrabModeAsync);
    }
    fullscreen_binding = owner;
}

/* Openbox can keep an unfocused fullscreen window above the desktop even
 * after Alt+Tab. Release only our client's EWMH state, never Firefox's and
 * never while a dialog belonging to the same client has focus. */
static void fullscreen_focus(Window active) {
    if (!fullscreen_client || !active || fullscreen_client == active) return;
    Window parent = active;
    for (int depth = 0; depth < 6 && parent && parent != DefaultRootWindow(x_display); ++depth) {
        if (!XGetTransientForHint(x_display, parent, &parent)) break;
        if (parent == fullscreen_client) return;
    }
    x11_window_message(fullscreen_client, menu_state, 0, fullscreen_atom, 0);
    fullscreen_client = None;
}

static void fullscreen_native(void) {
    unsigned long count;
    Window *active = x11_windows(x_active, &count);
    int current = count && active[0] == menu_owner;
    if (active) XFree(active);
    gui_cancel_menu(1);
    if (!current || !menu_owner || x_focused != menu_owner || !fullscreen_supported_app()) {
        platform_menu_end(0);
        return;
    }
    static Window last;
    static int cx, cy;
    if (!native_menu.fullscreen || last != menu_owner) {
        cx = (menu_client_left + menu_client_right) / 2;
        cy = (menu_client_top + menu_client_bottom) / 2;
        last = menu_owner;
    }
    /* Capture the intact old scene before removing any popup. Removing
     * it first could capture a blank rectangle awaiting client Expose. */
    fullscreen_begin(menu_owner, !native_menu.fullscreen, cx, cy);
    platform_menu_end(0);
    if (!native_menu.fullscreen) fullscreen_client = menu_owner;
    /* WM toggle, not a guessed inverse: even back-to-back key presses before
     * PropertyNotify preserve parity and the WM's original restore rectangle. */
    x11_window_message(menu_owner, menu_state, 2, fullscreen_atom, 0);
}

void platform_fullscreen_motion(int enabled) {
    const char *reduce = getenv("MAYOS_REDUCE_MOTION");
    fullscreen_motion = enabled && !(reduce && !strcmp(reduce, "1"));
    if (!fullscreen_motion) fullscreen_finish();
}

void platform_fullscreen(int entering, int cx, int cy, int animate) {
    if (animate) fullscreen_begin(x_window, entering, x11_menu_edge(cx, 0), x11_menu_edge(cy, 1));
    else fullscreen_finish();
    x11_window_message(x_window, menu_state, entering, fullscreen_atom, 0);
}
