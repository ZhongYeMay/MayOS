/* The installed shell draws its own bottom taskbar. The managed EWMH dock
 * reserves the screen work area and no-focus popup remains shell-relative.
 * Never rely on the WM to place a new program-positioned dock for us. */
#include <X11/cursorfont.h>
#include <limits.h>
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
static Atom menu_frame_extents, menu_window_type, menu_type_normal, menu_window_role;
enum { MENU_FRAME_LIMIT = 256 };
/* Only for the active, ordinary stock Thunar window; never used by the
 * fullscreen layout or any other application's existing client clipping. */
static int menu_frame_valid, menu_frame_bounds[4];
static int menu_origin_x, menu_origin_y, menu_client_left, menu_client_top;
static int menu_client_right, menu_client_bottom;
static int menu_clear_buttons;
/* A genuinely changed requested rectangle or show epoch gets one correction. */
static int taskbar_fresh, taskbar_correction_used;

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
    menu_frame_extents = XInternAtom(x_display, "_NET_FRAME_EXTENTS", False);
    menu_window_type = XInternAtom(x_display, "_NET_WM_WINDOW_TYPE", False);
    menu_type_normal = XInternAtom(x_display, "_NET_WM_WINDOW_TYPE_NORMAL", False);
    menu_window_role = XInternAtom(x_display, "WM_WINDOW_ROLE", False);
    menu_arrow = XCreateFontCursor(x_display, XC_left_ptr);
    XSetWindowAttributes options = {
        .override_redirect = True, .save_under = True, .cursor = menu_arrow,
        .event_mask = ButtonPressMask | ButtonReleaseMask | PointerMotionMask |
                      EnterWindowMask | LeaveWindowMask | ExposureMask
    };
    menu_popup.window = XCreateWindow(x_display, DefaultRootWindow(x_display), 0, 0, 1, 1, 0,
        CopyFromParent, InputOutput, CopyFromParent,
        CWOverrideRedirect | CWSaveUnder | CWCursor | CWEventMask, &options);
    XStoreName(x_display,menu_popup.window,"MayOS Application Menu");
}

/* Create the real managed dock only once its physical root-space geometry is
 * known, before publishing the strut or mapping. A ConfigureWindow request
 * on an unmapped managed root child can be redirected by the WM, so a 1x1
 * placeholder plus a pre-map move is not sufficient. */
static int x11_taskbar_create(int x,int y,int w,int h) {
    if(menu_bar.window)return 1;
    if(w<=0 || h<=0)return 0;
    XSetWindowAttributes options = {
        .override_redirect=False,.save_under=True,.cursor=menu_arrow,
        .event_mask=ButtonPressMask|ButtonReleaseMask|PointerMotionMask|
                    EnterWindowMask|LeaveWindowMask|ExposureMask|StructureNotifyMask
    };
    Window root=DefaultRootWindow(x_display);
    menu_bar.window=XCreateWindow(x_display,root,x,y,w,h,0,
        CopyFromParent,InputOutput,CopyFromParent,
        CWOverrideRedirect|CWSaveUnder|CWCursor|CWEventMask,&options);
    if(!menu_bar.window)return 0;
    x_classic_dock=menu_bar.window;
    taskbar_fresh=1;
    XStoreName(x_display,x_classic_dock,"MayOS Taskbar");
    Atom type=XInternAtom(x_display,"_NET_WM_WINDOW_TYPE",False);
    Atom dock=XInternAtom(x_display,"_NET_WM_WINDOW_TYPE_DOCK",False);
    XChangeProperty(x_display,x_classic_dock,type,XA_ATOM,32,PropModeReplace,(unsigned char *)&dock,1);
    XWMHints hints={.flags=InputHint,.input=False};
    XSetWMHints(x_display,x_classic_dock,&hints);
    Atom states[]={XInternAtom(x_display,"_NET_WM_STATE_SKIP_TASKBAR",False),
                   XInternAtom(x_display,"_NET_WM_STATE_SKIP_PAGER",False),
                   XInternAtom(x_display,"_NET_WM_STATE_ABOVE",False)};
    XChangeProperty(x_display,x_classic_dock,menu_state,XA_ATOM,32,PropModeReplace,
                   (unsigned char *)states,3);
    Atom motif=XInternAtom(x_display,"_MOTIF_WM_HINTS",False);
    unsigned long noframe[]={2,0,0,0,0};
    XChangeProperty(x_display,x_classic_dock,motif,motif,32,PropModeReplace,
                   (unsigned char *)noframe,5);
    return 1;
}

/* PPosition correctly describes a program-selected physical geometry, not a
 * user positioning action. Without it Openbox Smart placement may place even
 * a DOCK at the least-overlap work-area origin. PSize records the native size. */
static void x11_taskbar_position_hint(int x,int y,int w,int h) {
    XSizeHints hints={.flags=PPosition|PSize,.x=x,.y=y,.width=w,.height=h};
    XSetWMNormalHints(x_display,x_classic_dock,&hints);
}

static void x11_menu_size(MenuSurface *s, int x, int y, int w, int h) {
    if (w <= 0 || h <= 0) {
        if (s->width) XUnmapWindow(x_display, s->window);
        s->width = 0;
        return;
    }
    int changed=s->x!=x || s->y!=y || s->width!=w || s->height!=h;
    if (s==&menu_bar) {
        if(changed) {
            x11_taskbar_position_hint(x,y,w,h);
            taskbar_correction_used=0;
            /* Creation already set the first exact root-space rectangle. */
            if(!taskbar_fresh)XMoveResizeWindow(x_display,s->window,x,y,w,h);
        }
        taskbar_fresh=0;
    } else if(changed)
        XMoveResizeWindow(x_display,s->window,menu_origin_x+x,menu_origin_y+y,w,h);
    if (!s->width) XMapRaised(x_display, s->window);
    s->x = x; s->y = y; s->width = w; s->height = h;
}

/* The managed WM may still reparent or relocate our program-positioned dock.
 * Verify actual client geometry, never frame-relative ConfigureNotify data.
 * At most one correction per changed target/show epoch; no repaint-time
 * polling, focus change, repeated strut update or unmap/remap cycle. */
static void x11_taskbar_reconcile(void) {
    if(!x_classic_dock || !menu_bar.width || taskbar_correction_used)return;
    XWindowAttributes attr;
    int x,y;
    Window child;
    if(!XGetWindowAttributes(x_display,x_classic_dock,&attr) || attr.map_state!=IsViewable ||
       !XTranslateCoordinates(x_display,x_classic_dock,DefaultRootWindow(x_display),0,0,&x,&y,&child))return;
    if(x==menu_bar.x && y==menu_bar.y && attr.width==menu_bar.width && attr.height==menu_bar.height)return;
    taskbar_correction_used=1;
    XMoveResizeWindow(x_display,x_classic_dock,menu_bar.x,menu_bar.y,menu_bar.width,menu_bar.height);
}

static int x11_taskbar_geometry_event(const XEvent *event) {
    if(!x_classic_dock)return 0;
    if(!((event->type==MapNotify && event->xmap.window==x_classic_dock) ||
         (event->type==ConfigureNotify && event->xconfigure.window==x_classic_dock)))return 0;
    x11_taskbar_reconcile();
    return 1;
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
    if(menu_shape&&menu_popup.width)XShapeCombineMask(x_display,menu_popup.window,ShapeBounding,0,0,None,ShapeSet);
#endif
}

static void x11_taskbar_strut(int reserve) {
    static int previous=-1; static unsigned previous_width;
    if(!x_classic_dock)return;
    if(reserve==previous && previous_width==x_width)return;
    previous=reserve;previous_width=x_width;
    unsigned long strut[12]={0,0,0,(unsigned long)reserve,0,0,0,0,0,0,0,x_width?x_width-1:0};
    Atom simple=XInternAtom(x_display,"_NET_WM_STRUT",False);
    Atom partial=XInternAtom(x_display,"_NET_WM_STRUT_PARTIAL",False);
    XChangeProperty(x_display,x_classic_dock,simple,XA_CARDINAL,32,PropModeReplace,(unsigned char *)strut,4);
    XChangeProperty(x_display,x_classic_dock,partial,XA_CARDINAL,32,PropModeReplace,(unsigned char *)strut,12);
}

int platform_menu_overlay(int bar_end, int x, int y, int width, int height) {
    if(!bar_end || native_menu.fullscreen) {
        platform_menu_end(0);
        x11_taskbar_strut(0);
        x11_menu_size(&menu_bar,0,0,0,0);
        return 0;
    }
    int top=x11_menu_edge(H-MAY_CLASSIC_TASKBAR_HEIGHT,1);
    /* Strut covers the reserved physical bottom including possible letterbox
     * rows. The canvas and inverse hit transform remain full-screen-sized. */
    int reserve=(int)x_height-top;
    int left=x11_menu_edge(0,0),right=x11_menu_edge(W,0),bottom=x11_menu_edge(H,1);
    if(!x11_taskbar_create(left,top,right-left,bottom-top)){
        platform_menu_end(0);
        return 0;
    }
    x11_taskbar_strut(reserve);
    x11_menu_size(&menu_bar,left,top,right-left,bottom-top);
    if(!menu_owner || !width){
        platform_menu_end(0);
        return 0; /* shell itself draws its popup; no need for duplicate overlay */
    }
    if(!menu_grab){
        unsigned mask=ButtonPressMask|ButtonReleaseMask|PointerMotionMask;
        if(XGrabPointer(x_display,x_window,False,mask,GrabModeAsync,GrabModeAsync,
                        None,menu_arrow,CurrentTime)!=GrabSuccess)return -1;
        if(XGrabKeyboard(x_display,x_window,False,GrabModeAsync,GrabModeAsync,CurrentTime)!=GrabSuccess){
            XUngrabPointer(x_display,CurrentTime);
            return -1;
        }
        menu_grab=menu_owner;
    }
    x11_menu_popup(x,y,width,height);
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
    }
    if (fullscreen_supported_app() || native_menu.app == NATIVE_FIREFOX)
        fullscreen_layout(menu_owner,0);
}

/* The _NET_FRAME_EXTENTS property has CARDINAL[4] order left/right/top/bottom.
 * Do not accept unbounded values or overflow. All rectangle edges are in the
 * same desktop coordinates as the client (not assumed to start at root 0,0). */
static int x11_menu_expand_frame(const int client[4], const unsigned long edge[4], int out[4]) {
    if (client[0] >= client[2] || client[1] >= client[3]) return 0;
    for (int i = 0; i < 4; ++i)
        if (edge[i] > MENU_FRAME_LIMIT) return 0;
    long long rect[] = {(long long)client[0] - (long long)edge[0],
                        (long long)client[1] - (long long)edge[2],
                        (long long)client[2] + (long long)edge[1],
                        (long long)client[3] + (long long)edge[3]};
    for (int i = 0; i < 4; ++i)
        if (rect[i] < INT_MIN || rect[i] > INT_MAX) return 0;
    for (int i = 0; i < 4; ++i) out[i] = (int)rect[i];
    return 1;
}

static int x11_menu_stock_files_owner(void) {
    return menu_owner && menu_owner == x_files && native_menu.app == NATIVE_FILES &&
           !native_menu.dialog && platform_files_thunar_places();
}

static int x11_menu_thunar_role(const unsigned char *data, unsigned long count) {
    if (!data || count < 10 || count > 28 || memcmp(data, "Thunar-", 7)) return 0;
    unsigned long i = 7;
    while (i < count && data[i] >= '0' && data[i] <= '9') ++i;
    if (i == 7 || i - 7 > 10 || i == count || data[i++] != '-') return 0;
    unsigned long start = i;
    while (i < count && data[i] >= '0' && data[i] <= '9') ++i;
    return i == count && i > start && i - start <= 10;
}

static int x11_menu_stock_thunar(void) {
    if (!x11_menu_stock_files_owner() || native_menu.fullscreen) return 0;
    Window parent;
    if (XGetTransientForHint(x_display, menu_owner, &parent)) return 0;
    Atom type;
    int format;
    unsigned long count, tail;
    unsigned char *data = NULL;
    int normal = XGetWindowProperty(x_display, menu_owner, menu_window_type, 0, 1, False, XA_ATOM,
                    &type, &format, &count, &tail, &data) == Success &&
                 type == XA_ATOM && format == 32 && count == 1 && !tail && data &&
                 ((Atom *)data)[0] == menu_type_normal;
    if (data) XFree(data);
    if (!normal) return 0;
    /* Stock Thunar creates each real file-manager main window with its unique
     * role Thunar-<time>-<random>. Do not match arbitrary dialogs/tools. */
    data = NULL;
    int valid = XGetWindowProperty(x_display, menu_owner, menu_window_role, 0, 8, False, XA_STRING,
                    &type, &format, &count, &tail, &data) == Success &&
                type == XA_STRING && format == 8 && !tail && x11_menu_thunar_role(data, count);
    if (data) XFree(data);
    return valid;
}

/* If Openbox has not supplied a valid extents property (or its old values
 * disagree after a decoration change), look at the bounded reparenting frame
 * itself. Never accept an unrelated root/window or a huge ancestor. */
static int x11_menu_actual_frame(const int client[4], int out[4]) {
    Window root = DefaultRootWindow(x_display), frame = menu_owner;
    int found = 0;
    for (int depth = 0; depth < 8; ++depth) {
        Window top, parent, *children = NULL;
        unsigned count;
        Status ok = XQueryTree(x_display, frame, &top, &parent, &children, &count);
        if (children) XFree(children);
        if (!ok || top != root || parent == None || parent == frame) return 0;
        if (parent == root) { found = frame != menu_owner; break; }
        if (parent == x_window) return 0;
        frame = parent;
    }
    if (!found) return 0;
    XWindowAttributes attr;
    Window child;
    int x, y;
    if (!XGetWindowAttributes(x_display, frame, &attr) || attr.map_state != IsViewable ||
        !XTranslateCoordinates(x_display, frame, x_window, 0, 0, &x, &y, &child)) return 0;
    long long delta[] = {(long long)client[0] - x + attr.border_width,
                         (long long)x + attr.width + attr.border_width - client[2],
                         (long long)client[1] - y + attr.border_width,
                         (long long)y + attr.height + attr.border_width - client[3]};
    unsigned long edge[4];
    for (int i = 0; i < 4; ++i) {
        if (delta[i] < 0 || delta[i] > MENU_FRAME_LIMIT) return 0;
        edge[i] = (unsigned long)delta[i];
    }
    return x11_menu_expand_frame(client, edge, out);
}

static void x11_menu_update_frame(void) {
    menu_frame_valid = 0;
    if (!x11_menu_stock_thunar()) return;
    /* Re-read current stock-client geometry rather than reuse a queued
     * ConfigureNotify or another focused window's old coordinates. */
    XWindowAttributes attr;
    Window child;
    int left, top;
    if (!XTranslateCoordinates(x_display, menu_owner, x_window, 0, 0, &left, &top, &child) ||
        !XGetWindowAttributes(x_display, menu_owner, &attr) ||
        attr.width <= 0 || attr.height <= 0 ||
        left > INT_MAX - attr.width || top > INT_MAX - attr.height) {
        /* No verified geometry yet: leave only top-edge reveal. */
        menu_frame_bounds[0] = menu_frame_bounds[1] = 0;
        menu_frame_bounds[2] = x_width;
        menu_frame_bounds[3] = x_height;
        menu_frame_valid = 1;
        return;
    }
    const int client[] = {left, top, left + attr.width, top + attr.height};
    Atom type;
    int format;
    unsigned long count, tail;
    unsigned char *data = NULL;
    int from_property[4], from_frame[4];
    int prop = XGetWindowProperty(x_display, menu_owner, menu_frame_extents, 0, 4, False, XA_CARDINAL,
                    &type, &format, &count, &tail, &data) == Success &&
               type == XA_CARDINAL && format == 32 && count == 4 && !tail && data &&
               x11_menu_expand_frame(client, (unsigned long *)data, from_property);
    if (data) XFree(data);
    int actual = x11_menu_actual_frame(client, from_frame);
    if (prop && (!actual || !memcmp(from_property, from_frame, sizeof from_frame))) {
        memcpy(menu_frame_bounds, from_property, sizeof from_property);
        menu_frame_valid = 1;
    } else if (actual) {
        memcpy(menu_frame_bounds, from_frame, sizeof from_frame);
        menu_frame_valid = 1;
    } else {
        /* There is not yet verifiable chrome, e.g. during reparenting. Do not
         * paint a potentially overlapping title; once Configure/Property
         * arrives the normal precise frame clipping resumes. Top-edge reveal
         * still works. These are only a temporary conservative exclusion. */
        const unsigned long guard[4] = {MENU_FRAME_LIMIT, MENU_FRAME_LIMIT,
                                        MENU_FRAME_LIMIT, MENU_FRAME_LIMIT};
        menu_frame_valid = x11_menu_expand_frame(client, guard, menu_frame_bounds);
    }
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
    x11_menu_update_frame();
    if (native_menu.fullscreen && !native_menu.dialog &&
        (fullscreen_supported_app() || native_menu.app == NATIVE_FIREFOX))
        fullscreen_layout(menu_owner,0);
}

static void x11_menu_refresh(void) {
    Window target = x_focused==x_window || x_focused==x_classic_dock ? None : x_focused;
    fullscreen_focus(x_focused);
    if (menu_owner != target) {
        fullscreen_finish();
        fullscreen_bind(None);
        if (target) gui_exit_fullscreen();
        /* A click on an ordinary desktop status icon focuses the desktop
         * itself. Do not dismiss the panel that click has just opened. */
        gui_cancel_menu(native_menu.fullscreen || target != None);
        platform_menu_end(0);
        if (menu_owner) {
            long mask = 0;
            for (int i = 0; i < X_DOCK_COUNT; i++)
                if (x_dock[i].window == menu_owner) mask = PropertyChangeMask;
            XSelectInput(x_display, menu_owner, mask);
        }
        menu_owner = target;
        menu_frame_valid = 0;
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
    x11_menu_update_frame();
    fullscreen_bind(fullscreen_supported_app() ? target : None);
}
