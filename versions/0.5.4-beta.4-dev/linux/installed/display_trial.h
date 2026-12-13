/* Single-output RandR preview for the installed desktop. No modelines,
 * shell commands or xorg.conf changes. A separate client owns the trial:
 * if the desktop disappears, stalls, or never confirms, it puts the
 * original screen mode back. Confirmed output changes are session-only. */
#pragma once
#ifdef MAYOS_XRANDR
#include <X11/extensions/Xrandr.h>
#include <sys/socket.h>

typedef struct {
    RROutput output;
    RRMode mode;
    int width, height;
    short rate;
} ScreenMode;

static int rr_event = -1;
static int rr_fd = -1;
static pid_t rr_guard;
static int rr_target_width, rr_target_height;
static int rr_cache_valid, rr_available;
static u32 rr_checked;

static void rr_init(void) {
    int event, error, major, minor;
    if (XRRQueryExtension(x_display, &event, &error) &&
        XRRQueryVersion(x_display, &major, &minor) &&
        (major > 1 || (major == 1 && minor >= 3))) {
        rr_event = event;
        XRRSelectInput(x_display, DefaultRootWindow(x_display),
                       RRScreenChangeNotifyMask | RROutputChangeNotifyMask | RRCrtcChangeNotifyMask);
    }
}

static int rr_changed(XEvent *event) {
    if (rr_event < 0 || (event->type != rr_event + RRScreenChangeNotify &&
                         event->type != rr_event + RRNotify)) return 0;
    if (event->type == rr_event + RRScreenChangeNotify) XRRUpdateConfiguration(event);
    rr_cache_valid = 0;
    return 1;
}

static const XRRModeInfo *rr_mode(const XRRScreenResources *r, RRMode id) {
    for (int i = 0; i < r->nmode; ++i)
        if (r->modes[i].id == id) return &r->modes[i];
    return NULL;
}

/* Restrict the legacy whole-screen switch to a single untransformed output
 * at (0,0). Don't touch a docked, aggregated, panned or rotated desktop. */
static int rr_current(Display *d, ScreenMode *out) {
    Window root = DefaultRootWindow(d);
    XRRScreenResources *r = XRRGetScreenResourcesCurrent(d, root);
    if (!r) return 0;
    int valid = 0;
    RRCrtc crtc = None;
    RROutput output = None;
    for (int i = 0; i < r->noutput; ++i) {
        XRROutputInfo *o = XRRGetOutputInfo(d, r, r->outputs[i]);
        if (!o) goto done;
        int skip = o->connection == RR_Disconnected && !o->crtc;
        int ok = o->connection == RR_Connected && o->crtc && !output;
        if (ok) { crtc = o->crtc; output = r->outputs[i]; }
        XRRFreeOutputInfo(o);
        if (!skip && !ok) goto done;
    }
    if (!output) goto done;
    XRRCrtcInfo *c = XRRGetCrtcInfo(d, r, crtc);
    if (!c) goto done;
    const XRRModeInfo *mode = rr_mode(r, c->mode);
    XWindowAttributes a;
    valid = mode && c->noutput == 1 && c->outputs[0] == output &&
            c->rotation == RR_Rotate_0 && !c->x && !c->y &&
            XGetWindowAttributes(d, root, &a) &&
            (unsigned)a.width == mode->width && (unsigned)a.height == mode->height;
    if (valid) *out = (ScreenMode){output, c->mode, a.width, a.height, 0};
    XRRFreeCrtcInfo(c);
    XRRCrtcTransformAttributes *transform = NULL;
    if (valid && XRRGetCrtcTransform(d, crtc, &transform) && transform) {
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j)
                if (transform->currentTransform.matrix[i][j] != (i == j ? 65536 : 0)) valid = 0;
        XFree(transform);
    }
    XRRPanning *panning = valid ? XRRGetPanning(d, r, crtc) : NULL;
    if (panning) {
        if (panning->width || panning->height) valid = 0;
        XRRFreePanning(panning);
    }
done:
    XRRFreeScreenResources(r);
    return valid;
}

/* XRRConfigSizes is the server's list, not a hard-coded mode table.
 * The active output is checked again in the watchdog before switching. */
static int rr_choose(Display *d, int direction, ScreenMode *old, ScreenMode *target) {
    if (!rr_current(d, old) || old->width != (int)x_width || old->height != (int)x_height)
        return 0;
    XRRScreenConfiguration *cfg = XRRGetScreenInfo(d, DefaultRootWindow(d));
    if (!cfg) return 0;
    Rotation rotation;
    int n = 0, current = XRRConfigCurrentConfiguration(cfg, &rotation), ok = 0;
    XRRScreenSize *list = XRRConfigSizes(cfg, &n);
    old->rate = XRRConfigCurrentRate(cfg);
    if (list && current < n && rotation == RR_Rotate_0 &&
        list[current].width == old->width && list[current].height == old->height) {
        for (int step = 1; step < n; ++step) {
            int index = (current + n + direction * step) % n;
            int w = list[index].width, h = list[index].height;
            if (!may_display_supported(w,h) || (w == old->width && h == old->height) ||
                !platform_scale_fits(w, h, display_scale_mode)) continue;
            int count = 0;
            short *rates = XRRConfigRates(cfg, index, &count);
            *target = (ScreenMode){old->output, None, w, h, count && rates ? rates[0] : 0};
            ok = 1;
            break;
        }
    }
    XRRFreeScreenConfigInfo(cfg);
    return ok;
}

static int rr_switch(Display *d, const ScreenMode *from, ScreenMode *to) {
    ScreenMode now;
    if (!rr_current(d, &now) || now.output != from->output || now.width != from->width ||
        now.height != from->height || (from->mode && now.mode != from->mode)) return 0;
    Window root = DefaultRootWindow(d);
    XRRScreenConfiguration *cfg = XRRGetScreenInfo(d, root);
    if (!cfg) return 0;
    int n = 0, ok = 0;
    XRRScreenSize *list = XRRConfigSizes(cfg, &n);
    for (int i = 0; list && i < n; ++i) {
        if (list[i].width != to->width || list[i].height != to->height) continue;
        ok = XRRSetScreenConfigAndRate(d, cfg, root, i, RR_Rotate_0, to->rate,
                                       CurrentTime) == RRSetConfigSuccess;
        break;
    }
    XRRFreeScreenConfigInfo(cfg);
    if (!ok || !rr_current(d, &now) || now.output != to->output ||
        now.width != to->width || now.height != to->height ||
        (to->mode && now.mode != to->mode)) return 0;
    to->mode = now.mode;
    return 1;
}

static int64_t rr_ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static char rr_receive(int fd, int timeout) {
    int64_t deadline = rr_ms() + timeout;
    struct pollfd pfd = {.fd = fd, .events = POLLIN};
    char result;
    for (;;) {
        int left = (int)(deadline - rr_ms());
        if (left <= 0) return 0;
        int n = poll(&pfd, 1, left);
        if (n < 0 && errno == EINTR) continue;
        return n > 0 && rr_ms() < deadline &&
               recv(fd, &result, 1, MSG_DONTWAIT) == 1 ? result : 0;
    }
}

static void rr_watch(int fd, ScreenMode old, ScreenMode target) {
    /* Never call cleanup() on the inherited X socket. Use an independent
     * connection so SIGKILL of the shell cannot leave a failed preview on. */
    signal(SIGINT, SIG_IGN);
    signal(SIGTERM, SIG_IGN);
    signal(SIGHUP, SIG_IGN);
    close(ConnectionNumber(x_display));
    Display *d = XOpenDisplay(NULL);
    if (!d) _exit(1);
    char result = 'E';
    if (rr_switch(d, &old, &target)) {
        ScreenMode now;
        if (send(fd, "S", 1, MSG_NOSIGNAL) == 1 && rr_receive(fd, 15000) == 'K' &&
            rr_current(d, &now) && now.output == target.output && now.mode == target.mode)
            result = 'K';
        else if (rr_switch(d, &target, &old)) result = 'R';
    } else {
        /* A driver may have changed resolution even on a rejected request. */
        rr_switch(d, &target, &old);
    }
    XCloseDisplay(d);
    send(fd, &result, 1, MSG_NOSIGNAL);
    _exit(0);
}

static int rr_finish(int keep) {
    if (rr_fd < 0) return -1;
    /* Don't commit if the window manager hasn't fitted our surface to the
     * new root, or XCreateImage failed during the transition. */
    if (x_width != (unsigned)rr_target_width || x_height != (unsigned)rr_target_height)
        keep = 0;
    send(rr_fd, keep ? "K" : "R", 1, MSG_NOSIGNAL);
    char reply = rr_receive(rr_fd, 2000);
    close(rr_fd);
    rr_fd = -1;
    rr_cache_valid = 0;
    /* The server may be slow to tear down a connection. Do not block the
     * desktop indefinitely on an unresponsive output while recovering. */
    if (reply) {
        while (waitpid(rr_guard, NULL, 0) < 0 && errno == EINTR) {}
    } else waitpid(rr_guard, NULL, WNOHANG);
    rr_guard = 0;
    return reply == 'K' ? 1 : reply == 'R' ? 0 : -1;
}

static int rr_start(int direction) {
    ScreenMode old, next;
    if (rr_fd >= 0 || rr_event < 0 || (direction != 1 && direction != -1) ||
        !rr_choose(x_display, direction, &old, &next)) return 0;
    int channels[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, channels)) return 0;
    rr_guard = fork();
    if (!rr_guard) {
        close(channels[0]);
        rr_watch(channels[1], old, next);
        _exit(1);
    }
    close(channels[1]);
    if (rr_guard < 0) { close(channels[0]); return 0; }
    rr_target_width = next.width;
    rr_target_height = next.height;
    rr_fd = channels[0];
    if (rr_receive(rr_fd, 2500) == 'S') return 1;
    rr_finish(0);
    return 0;
}

static int rr_has_modes(void) {
    if (rr_event < 0) return 0;
    if (!rr_cache_valid || (u32)(ticks - rr_checked) >= 150) {
        ScreenMode old, next;
        rr_available = rr_choose(x_display, 1, &old, &next);
        rr_checked = ticks;
        rr_cache_valid = 1;
    }
    return rr_available;
}
#endif
