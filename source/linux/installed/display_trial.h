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

/* One read-only size catalog for the active output. IDs are the server's
 * original modes; several (e.g. different rates) may share a visible size. */
enum { RR_ADVERTISED_LIMIT = 256 };
typedef struct {
    RRMode id;
    unsigned width, height;
} RrAdvertised;
typedef struct {
    MayDisplayMode size;
    int legacy_index;
    short rate;
} RrOption;
typedef struct {
    ScreenMode current;
    RRCrtc crtc;
    Time changed, configured, legacy_changed, legacy_configured;
    int scale, count, advertised;
    RrAdvertised ids[RR_ADVERTISED_LIMIT];
    RrOption options[MAY_DISPLAY_OPTION_LIMIT];
} RrCatalog;

static RrCatalog rr_drawn;
static int rr_drawn_valid;
static u32 rr_catalog_tick, rr_catalog_revision;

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
    rr_cache_valid = rr_drawn_valid = 0;
    return 1;
}

static const XRRModeInfo *rr_mode(const XRRScreenResources *r, RRMode id) {
    for (int i = 0; i < r->nmode; ++i)
        if (r->modes[i].id == id) return &r->modes[i];
    return NULL;
}

/* Restrict the legacy whole-screen switch to a single untransformed output
 * at (0,0). Don't touch a docked, aggregated, panned or rotated desktop. */
static int rr_current_in(Display *d, XRRScreenResources *r, ScreenMode *out,
                         RRCrtc *active_crtc) {
    Window root = DefaultRootWindow(d);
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
    if (valid) {
        int queried = XRRGetCrtcTransform(d, crtc, &transform);
        if (active_crtc && (!queried || !transform)) valid = 0;
        if (transform) {
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) {
                    int identity = i == j ? 65536 : 0;
                    if (transform->currentTransform.matrix[i][j] != identity ||
                        (active_crtc && transform->pendingTransform.matrix[i][j] != identity))
                        valid = 0;
                }
            XFree(transform);
        }
    }
    XRRPanning *panning = valid ? XRRGetPanning(d, r, crtc) : NULL;
    if (panning) {
        if (panning->width || panning->height) valid = 0;
        XRRFreePanning(panning);
    }
    if (valid && active_crtc) *active_crtc = crtc;
done:
    return valid;
}

static int rr_current(Display *d, ScreenMode *out) {
    XRRScreenResources *r = XRRGetScreenResourcesCurrent(d, DefaultRootWindow(d));
    if (!r) return 0;
    int valid = rr_current_in(d, r, out, NULL);
    XRRFreeScreenResources(r);
    return valid;
}

static int rr_has_id(const RrCatalog *c, RRMode id, unsigned w, unsigned h) {
    for (int i = 0; i < c->advertised; ++i) {
        const RrAdvertised *m = &c->ids[i];
        if ((!id || m->id == id) && m->width == w && m->height == h) return 1;
    }
    return 0;
}

/* Intersect the single output's real IDs with sizes the existing legacy
 * trial can set. No refresh-only duplicates, fabricated EDID or setters. */
static int rr_catalog(Display *d, RrCatalog *menu, XRRScreenConfiguration **use) {
    Window root = DefaultRootWindow(d);
    XRRScreenResources *r = XRRGetScreenResourcesCurrent(d, root);
    XRROutputInfo *o = NULL;
    XRRScreenConfiguration *cfg = NULL;
    int ok = 0;
    if (!r) return 0;
    if (!rr_current_in(d, r, &menu->current, &menu->crtc)) goto done;
    menu->changed = r->timestamp;
    menu->configured = r->configTimestamp;
    menu->scale = display_scale_mode;
    o = XRRGetOutputInfo(d, r, menu->current.output);
    if (!o || o->connection != RR_Connected || o->crtc != menu->crtc ||
        !o->modes || o->nmode < 1 || o->nmode > RR_ADVERTISED_LIMIT) goto done;
    for (int i = 0; i < o->nmode; ++i) {
        const XRRModeInfo *m = rr_mode(r, o->modes[i]);
        if (!m || !m->id) goto done;
        menu->ids[menu->advertised++] = (RrAdvertised){m->id, m->width, m->height};
    }
    ScreenMode *old = &menu->current;
    if (!rr_has_id(menu, old->mode, old->width, old->height)) goto done;
    cfg = XRRGetScreenInfo(d, root);
    if (!cfg) goto done;
    menu->legacy_changed = XRRConfigTimes(cfg, &menu->legacy_configured);
    Rotation rotation;
    int n = 0, current = XRRConfigCurrentConfiguration(cfg, &rotation);
    XRRScreenSize *sizes = XRRConfigSizes(cfg, &n);
    old->rate = XRRConfigCurrentRate(cfg);
    if (!sizes || n < 1 || n > RR_ADVERTISED_LIMIT || current < 0 || current >= n ||
        rotation != RR_Rotate_0 || sizes[current].width != old->width ||
        sizes[current].height != old->height) goto done;

    for (int i = 0; i < n; ++i) {
        int w = sizes[i].width, h = sizes[i].height;
        if (!may_display_supported(w,h) || !rr_has_id(menu, None, w, h) ||
            !platform_scale_fits(w,h,menu->scale)) continue;
        int j = 0;
        while (j < menu->count &&
               (menu->options[j].size.width > (unsigned)w ||
                (menu->options[j].size.width == (unsigned)w &&
                 menu->options[j].size.height > (unsigned)h))) j++;
        if (j < menu->count && menu->options[j].size.width == (unsigned)w &&
            menu->options[j].size.height == (unsigned)h) continue;
        if (menu->count == MAY_DISPLAY_OPTION_LIMIT) goto done;
        int count = 0;
        short *rates = XRRConfigRates(cfg, i, &count);
        if (count < 0 || (count && (!rates || rates[0] < 0))) goto done;
        for (int k = menu->count; k > j; --k) menu->options[k] = menu->options[k-1];
        menu->options[j] = (RrOption){{w,h},i,count ? rates[0] : 0};
        menu->count++;
    }
    ok = 1;
    if (use) { *use = cfg; cfg = NULL; }
done:
    if (cfg) XRRFreeScreenConfigInfo(cfg);
    if (o) XRRFreeOutputInfo(o);
    XRRFreeScreenResources(r);
    return ok;
}

static int rr_catalog_same(const RrCatalog *a, const RrCatalog *b) {
    if (a->current.output != b->current.output || a->current.mode != b->current.mode ||
        a->current.width != b->current.width || a->current.height != b->current.height ||
        a->current.rate != b->current.rate || a->crtc != b->crtc || a->scale != b->scale ||
        a->changed != b->changed || a->configured != b->configured ||
        a->legacy_changed != b->legacy_changed || a->legacy_configured != b->legacy_configured ||
        a->count != b->count || a->advertised != b->advertised) return 0;
    for (int i = 0; i < a->advertised; ++i)
        if (a->ids[i].id != b->ids[i].id || a->ids[i].width != b->ids[i].width ||
            a->ids[i].height != b->ids[i].height) return 0;
    for (int i = 0; i < a->count; ++i)
        if (a->options[i].size.width != b->options[i].size.width ||
            a->options[i].size.height != b->options[i].size.height ||
            a->options[i].legacy_index != b->options[i].legacy_index ||
            a->options[i].rate != b->options[i].rate) return 0;
    return 1;
}

static int rr_option_target(const RrCatalog *menu, int index, ScreenMode *target) {
    if (index < 0 || index >= menu->count) return 0;
    const RrOption *item = &menu->options[index];
    int w = item->size.width, h = item->size.height;
    if (w == menu->current.width && h == menu->current.height) return 0;
    *target = (ScreenMode){menu->current.output, None, w, h, item->rate};
    return 1;
}

static int rr_options(MayDisplayMode choices[MAY_DISPLAY_OPTION_LIMIT], u32 *revision) {
    if (rr_event < 0 || rr_fd >= 0) return 0;
    if (!rr_drawn_valid || (u32)(ticks - rr_catalog_tick) >= 150 ||
        rr_drawn.scale != display_scale_mode) {
        RrCatalog fresh = {0};
        if (!rr_catalog(x_display, &fresh, NULL) || fresh.current.width != (int)x_width ||
            fresh.current.height != (int)x_height) fresh = (RrCatalog){0};
        if (!rr_drawn_valid || !rr_catalog_same(&rr_drawn, &fresh)) ++rr_catalog_revision;
        rr_drawn = fresh;
        rr_catalog_tick = ticks;
        rr_drawn_valid = 1;
    }
    *revision = rr_catalog_revision;
    int alternatives = 0;
    for (int i = 0; i < rr_drawn.count; ++i) {
        choices[i] = rr_drawn.options[i].size;
        ScreenMode target;
        if (rr_option_target(&rr_drawn, i, &target)) alternatives++;
    }
    return alternatives ? rr_drawn.count : 0;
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

/* The watchdog re-reads the exact painted catalog on its own X client.
 * Pass the refreshed legacy snapshot to the same RandR setter (no new mode
 * IDs/timings). The event timestamp also rejects intervening mode changes. */
static int rr_switch_option(Display *d, const RrCatalog *shown, int index,
                            ScreenMode *target, int *recoverable) {
    RrCatalog fresh = {0};
    XRRScreenConfiguration *cfg = NULL;
    if (!rr_catalog(d, &fresh, &cfg)) return 0;
    if (!rr_catalog_same(shown, &fresh) || !rr_option_target(&fresh, index, target)) {
        XRRFreeScreenConfigInfo(cfg);
        return 0;
    }
    int status = XRRSetScreenConfigAndRate(d, cfg, DefaultRootWindow(d),
        fresh.options[index].legacy_index, RR_Rotate_0, target->rate, fresh.legacy_changed);
    XRRFreeScreenConfigInfo(cfg);
    if (status != RRSetConfigSuccess && status != RRSetConfigFailed) return 0;
    ScreenMode now;
    if (!rr_current(d, &now) || now.output != target->output ||
        now.width != target->width || now.height != target->height) return 0;
    target->mode = now.mode; /* exact readback for confirmation and safe restoring */
    *recoverable = 1;
    return status == RRSetConfigSuccess &&
           rr_has_id(&fresh, now.mode, now.width, now.height);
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

static void rr_watch(int fd, ScreenMode old, ScreenMode target,
                     const RrCatalog *shown, int index) {
    /* Never call cleanup() on the inherited X socket. Use an independent
     * connection so SIGKILL of the shell cannot leave a failed preview on. */
    signal(SIGINT, SIG_IGN);
    signal(SIGTERM, SIG_IGN);
    signal(SIGHUP, SIG_IGN);
    close(ConnectionNumber(x_display));
    Display *d = XOpenDisplay(NULL);
    if (!d) _exit(1);
    char result = 'E';
    int recoverable = !shown;
    int switched = shown ? rr_switch_option(d, shown, index, &target, &recoverable) :
                           rr_switch(d, &old, &target);
    if (switched) {
        ScreenMode now;
        if (send(fd, "S", 1, MSG_NOSIGNAL) == 1 && rr_receive(fd, 15000) == 'K' &&
            rr_current(d, &now) && now.output == target.output && now.mode == target.mode)
            result = 'K';
        else if (rr_switch(d, &target, &old)) result = 'R';
    } else if (recoverable) {
        /* A rejected request may already have changed this exact scanout.
         * A stale named choice never changed it, so it must not restore. */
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
    rr_cache_valid = rr_drawn_valid = 0;
    /* The server may be slow to tear down a connection. Do not block the
     * desktop indefinitely on an unresponsive output while recovering. */
    if (reply) {
        while (waitpid(rr_guard, NULL, 0) < 0 && errno == EINTR) {}
    } else waitpid(rr_guard, NULL, WNOHANG);
    rr_guard = 0;
    return reply == 'K' ? 1 : reply == 'R' ? 0 : -1;
}

static int rr_trial_start(ScreenMode old, ScreenMode next,
                          const RrCatalog *shown, int index) {
    int channels[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, channels)) return 0;
    rr_guard = fork();
    if (!rr_guard) {
        close(channels[0]);
        rr_watch(channels[1], old, next, shown, index);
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

static int rr_start(int direction) {
    ScreenMode old, next;
    if (rr_fd >= 0 || rr_event < 0 || (direction != 1 && direction != -1) ||
        !rr_choose(x_display, direction, &old, &next)) return 0;
    return rr_trial_start(old, next, NULL, -1);
}

static int rr_select(int index) {
    ScreenMode next;
    if (rr_fd >= 0 || rr_event < 0 || !rr_drawn_valid || rr_drawn.scale != display_scale_mode ||
        rr_drawn.current.width != (int)x_width || rr_drawn.current.height != (int)x_height ||
        !rr_option_target(&rr_drawn, index, &next)) return 0;
    return rr_trial_start(rr_drawn.current, next, &rr_drawn, index);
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
