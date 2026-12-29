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
#include "portable_links.h"
#include "../may_xim.h"
#include "notes_clipboard.h"
#include "notifications_client.h"

static MayXim x_ime;
static int x_ime_focused;
static MayXNotesClipboard x_notes;
static Time x_notes_action_time;

static uint64_t x11_notes_clock(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now)) return 0;
    return (uint64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static int x11_notes_focused(void) {
    Window focus_window;
    int revert;
    XGetInputFocus(x_notes.display, &focus_window, &revert);
    return focus_window == x_notes.window;
}

static void x11_notes_reply(enum MayNotesClipResult result, const char *text, int size) {
    if (x11_notes_focused()) gui_notes_clip_result(result, text, size);
    else gui_notes_clip_cancel();
}

int platform_notes_clip_available(void) { return x_notes.window != None; }

int platform_notes_clip_copy(const char *text, int size) {
    return x11_notes_focused() && may_notes_clip_copy(&x_notes, x_notes_action_time, text, size);
}

void platform_notes_clip_paste(void) {
    if (x11_notes_focused()) may_notes_clip_paste(&x_notes, x_notes_action_time,
                                                x11_notes_clock(), x11_notes_reply);
    else gui_notes_clip_cancel();
}

void platform_notes_clip_cancel(void) {
    may_notes_clip_cancel(&x_notes);
}

static Display *x_display;
static Window x_window;
static XImage *x_image;
static Atom x_close, x_clients, x_active, x_request_close, x_appearance;
/* Application owner of the focused transient chain, if any. Only for
 * identity and document selection: never dispatch menu actions to it. */
static Window x_focused_dialog_owner;
static Window x_firefox, x_photos, x_files, x_archive, x_focused;
/* Actual _NET_ACTIVE_WINDOW must also occur in the WM's managed client list.
 * A third-party app or its dialog need not have a Dock slot (or WM_CLASS). */
static int x_focused_external;
static int firefox_ready;
static unsigned int x_width, x_height;
static unsigned int x_canvas_width, x_canvas_height;
static Atom x_wm_state;
static Window x_classic_dock; /* managed EWMH taskbar; excluded from application identities */
static MayClassicTask x_classic_tasks[MAY_CLASSIC_TASK_LIMIT];
static int x_classic_count, x_battery_percent=-1;
static pid_t firefox_children[8];
static pid_t photos_child, screenshot_child, archive_child, files_child;
/* Thunar can forward a folder request to the running instance. Reap each
 * short-lived CLI child by its own PID, never another desktop app's. */
static pid_t thunar_children[8];
static pid_t system_app_children[SYSTEM_APP_COUNT];
static Window x_system_apps[SYSTEM_APP_COUNT];
static int screenshot_pending;

static int keycode(unsigned int code, int value);

#include "classic_xsettings.h"
static Atom x_frame_style, x_theme_selection;
static Window x_theme_owner;
static int x_theme_contrast;
/* Acquire only when there is no session settings daemon. No config file
 * edits, environment override, external service launch or profile mutation. */
static unsigned x_theme_serial;
static void x11_classic_toolkit(int mode) {
    if(!x_display)return;
    if(!mode){
        if(x_theme_owner){XDestroyWindow(x_display,x_theme_owner);x_theme_owner=None;XFlush(x_display);}
        return;
    }
    char name[48];snprintf(name,sizeof name,"_XSETTINGS_S%d",DefaultScreen(x_display));
    x_theme_selection=XInternAtom(x_display,name,False);
    XGrabServer(x_display);
    Window owner=XGetSelectionOwner(x_display,x_theme_selection);
    /* If another program took over our selection, do not write its window,
     * overwrite its profile, or announce ourselves as the owner again. */
    if(x_theme_owner && owner!=x_theme_owner){
        XDestroyWindow(x_display,x_theme_owner);x_theme_owner=None;
    }
    if(owner==None || (x_theme_owner && owner==x_theme_owner)){
        Window root=DefaultRootWindow(x_display);
        int fresh=!x_theme_owner;
        if(fresh)x_theme_owner=XCreateSimpleWindow(x_display,root,-2,-2,1,1,0,0,0);
        unsigned char data[64];unsigned len=classic_xsettings_packet(data,mode,++x_theme_serial);
        Atom settings=XInternAtom(x_display,"_XSETTINGS_SETTINGS",False);
        XChangeProperty(x_display,x_theme_owner,settings,settings,8,PropModeReplace,data,(int)len);
        if(fresh){
            XSetSelectionOwner(x_display,x_theme_selection,x_theme_owner,CurrentTime);
            XEvent e={0};e.xclient.type=ClientMessage;e.xclient.window=root;
            e.xclient.message_type=XInternAtom(x_display,"MANAGER",False);e.xclient.format=32;
            e.xclient.data.l[0]=CurrentTime;e.xclient.data.l[1]=(long)x_theme_selection;
            e.xclient.data.l[2]=(long)x_theme_owner;
            XSendEvent(x_display,root,False,StructureNotifyMask,&e);
        }
    }
    XUngrabServer(x_display);XFlush(x_display);
}
static void x11_close(void) {
    if (x_image) XDestroyImage(x_image);
    if (x_display) {
        x11_classic_toolkit(0);
        if (x_frame_style) XDeleteProperty(x_display, DefaultRootWindow(x_display), x_frame_style);
        if (x_appearance) XDeleteProperty(x_display, DefaultRootWindow(x_display), x_appearance);
        may_xim_close(&x_ime, x_display);
        XCloseDisplay(x_display);
    }
}

/* The style hint never carries text, commands, paths or authorization. */
void platform_native_appearance(int dark, int contrast) {
    static int last = -1;
    int value = (dark != 0) + 2 * (contrast != 0);
    x_theme_contrast=!!contrast;
    if (!x_appearance || last == value) return;
    last = value;
    unsigned long hint[] = {1, (unsigned long)!!dark, (unsigned long)!!contrast};
    XChangeProperty(x_display, DefaultRootWindow(x_display), x_appearance, XA_CARDINAL, 32,
                    PropModeReplace, (const unsigned char *)hint, sizeof hint / sizeof hint[0]);
}

void platform_classic_hint(int classic) {
    static int last=-1, last_toolkit=-1;
    if (!x_display || !x_window) return;
    /* Wallpaper and old style preferences cannot switch the toolkit out of Classic. */
    (void)classic;
    int toolkit=x_theme_contrast ? 2 : 1;
    if(last_toolkit!=toolkit){x11_classic_toolkit(toolkit);last_toolkit=toolkit;}
    if (last==1) return;
    if (!x_frame_style) x_frame_style=XInternAtom(x_display,"_MAYOS_CLASSIC_WINDOWS",False);
    unsigned long value=1;
    XChangeProperty(x_display,DefaultRootWindow(x_display),x_frame_style,XA_CARDINAL,32,
                    PropModeReplace,(const unsigned char *)&value,1);
    last=(int)value;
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

/* The ordinary maximized desktop client becomes shorter when the WM honors
 * the taskbar strut. Keep one full-screen logical canvas, crop only the
 * desktop blit, and present the same pixels in the separate dock window. */
static int x11_canvas(unsigned int width,unsigned int height) {
    XWindowAttributes screen;
    if(XGetWindowAttributes(x_display,DefaultRootWindow(x_display),&screen)){
        unsigned int w=(unsigned int)screen.width,h=(unsigned int)screen.height;
        if((w!=x_width || h!=x_height) && !x11_surface(w,h)) return 0;
    }else if((width!=x_width || height!=x_height) && !x11_surface(width,height))return 0;
    x_canvas_width=width; x_canvas_height=height;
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

/* Enumerate actual top-level managed windows; do not infer that a pinned
 * shortcut is running. Use bounded class labels rather than document titles. */
static int classic_window_task(Window window) {
    if(!window || window==x_window || window==x_classic_dock)return 0;
    Window parent;
    if(XGetTransientForHint(x_display,window,&parent)&&parent&&parent!=window&&
       parent!=DefaultRootWindow(x_display))return 0;
    Atom prop=XInternAtom(x_display,"_NET_WM_WINDOW_TYPE",False);
    Atom skip=XInternAtom(x_display,"_NET_WM_STATE_SKIP_TASKBAR",False);
    Atom normal=XInternAtom(x_display,"_NET_WM_WINDOW_TYPE_NORMAL",False);
    Atom dialog=XInternAtom(x_display,"_NET_WM_WINDOW_TYPE_DIALOG",False);
    Atom kind; int format;unsigned long n,tail;unsigned char *data=NULL;
    int include=1;
    if(XGetWindowProperty(x_display,window,prop,0,32,False,XA_ATOM,&kind,&format,&n,&tail,&data)==Success
       && kind==XA_ATOM&&format==32&&n){
        include=0;
        for(unsigned long i=0;i<n;i++)if(((Atom *)data)[i]==normal||((Atom *)data)[i]==dialog)include=1;
    }
    if(data)XFree(data);
    data=NULL;
    if(XGetWindowProperty(x_display,window,XInternAtom(x_display,"_NET_WM_STATE",False),0,64,False,
       XA_ATOM,&kind,&format,&n,&tail,&data)==Success&&kind==XA_ATOM&&format==32)
        for(unsigned long i=0;i<n;i++)if(((Atom *)data)[i]==skip)include=0;
    if(data)XFree(data);
    return include;
}

static int x11_classic_refresh_tasks(void) {
    MayClassicTask next[MAY_CLASSIC_TASK_LIMIT]={0};
    unsigned long n=0;Window *clients=x11_windows(x_clients,&n);
    int count=0;
    Window focused=x_focused_dialog_owner?x_focused_dialog_owner:x_focused;
    for(unsigned long i=0;i<n&&count<MAY_CLASSIC_TASK_LIMIT;i++){
        Window window=clients[i];
        if(!classic_window_task(window))continue;
        MayClassicTask *row=&next[count++];
        row->id=(uptr)window;row->state=window==focused?MAY_WINDOW_FOCUSED:MAY_WINDOW_RUNNING;
        strcpy(row->name,"Application");
        XClassHint hint;
        if(XGetClassHint(x_display,window,&hint)){
            unsigned int at=0;
            for(;hint.res_class&&hint.res_class[at]&&at<sizeof row->name-1;at++){
                unsigned char c=hint.res_class[at];
                if(c<32||c>=127)break;
                row->name[at]=(char)c;
            }
            if(at)row->name[at]=0;
            if(hint.res_name)XFree(hint.res_name);
            if(hint.res_class)XFree(hint.res_class);
        }
        Atom kind;int format; unsigned long items,tail;unsigned char *bytes=NULL;
        if(XGetWindowProperty(x_display,window,x_wm_state,0,1,False,x_wm_state,&kind,&format,
            &items,&tail,&bytes)==Success&&kind==x_wm_state&&format==32&&items&&
            ((long *)bytes)[0]==IconicState)row->state=MAY_WINDOW_MINIMIZED;
        if(bytes)XFree(bytes);
    }
    if(clients)XFree(clients);
    int changed=count!=x_classic_count;
    for(int i=0;i<count&&!changed;i++)changed=next[i].id!=x_classic_tasks[i].id||
         next[i].state!=x_classic_tasks[i].state||strcmp(next[i].name,x_classic_tasks[i].name);
    if(changed){memcpy(x_classic_tasks,next,sizeof next);x_classic_count=count;}
    return changed;
}

const MayClassicTask *platform_classic_tasks(int *count){
    *count=x_classic_count;
    return x_classic_tasks;
}

static int classic_read_battery(void) {
    /* Multiple battery packs require a weighted capacity and are not
     * represented by a fictitious aggregate percentage. */
    DIR *dir=opendir("/sys/class/power_supply");
    if(!dir)return -1;
    struct dirent *e;int found=0,value=-1;
    while((e=readdir(dir))!=NULL){
        if(e->d_name[0]=='.'||strchr(e->d_name,'/'))continue;
        char path[512],kind[32];int n=snprintf(path,sizeof path,"/sys/class/power_supply/%s/type",e->d_name);
        if(n<0||(size_t)n>=sizeof path)continue;
        FILE *f=fopen(path,"r");if(!f)continue;
        int battery=fgets(kind,sizeof kind,f)&&!strcmp(kind,"Battery\n");
        fclose(f);if(!battery)continue;
        if(++found!=1){value=-1;break;}
        n=snprintf(path,sizeof path,"/sys/class/power_supply/%s/capacity",e->d_name);
        if(n<0||(size_t)n>=sizeof path)continue;
        f=fopen(path,"r"); if(!f)continue;
        int v; if(fscanf(f,"%d",&v)==1&&v>=0&&v<=100)value=v;
        fclose(f);
    }
    closedir(dir);return value;
}
int platform_classic_battery(void){return x_battery_percent;}

/* Openbox does not change _NET_CLIENT_LIST when a background window is
 * minimized. Watch ICCCM WM_STATE on the selected client of each Dock app;
 * drawing, hit testing and hover animation must never query X synchronously. */
enum { X_DOCK_FILES = SYSTEM_APP_COUNT, X_DOCK_PHOTOS, X_DOCK_ARCHIVE, X_DOCK_FIREFOX, X_DOCK_COUNT };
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

static long x11_menu_event_mask(Window window);

static void x11_watch_dock(unsigned slot, Window window) {
    if (x_dock[slot].window == window) return;
    Window old = x_dock[slot].window;
    if (old) XSelectInput(x_display, old, x11_menu_event_mask(old));
    x_dock[slot].window = window;
    if (!window) return;
    XSelectInput(x_display, window, PropertyChangeMask | x11_menu_event_mask(window));
    x11_read_dock_state(slot);
}

static int x11_dock_state(unsigned slot) {
    if (!x_dock[slot].window) return MAY_WINDOW_CLOSED;
    if (x_dock[slot].minimized) return MAY_WINDOW_MINIMIZED;
    Window app_focus = x_focused_dialog_owner ? x_focused_dialog_owner : x_focused;
    return x_dock[slot].window == app_focus ? MAY_WINDOW_FOCUSED : MAY_WINDOW_RUNNING;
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
    const char *provider = getenv("MAYOS_FILE_MANAGER");
    if (provider && strcmp(provider, "native")) return;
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
    Window next_focus=count?active[0]:None;
    if(next_focus!=x_classic_dock)x_focused=next_focus;
    if (active) XFree(active);
    x_focused_dialog_owner = None;
    Window app_focus = x_focused;
    if (x_focused && x_focused != x_window) {
        /* A file chooser or its nested confirmation can use a toolkit class
         * unrelated to its parent. The menu and all Dock slots must follow
         * the same document; mapping or stacking order cannot tell us which. */
        Window parent;
        for (int depth = 0; depth < 6 && XGetTransientForHint(x_display, app_focus, &parent) &&
             parent && parent != app_focus && parent != DefaultRootWindow(x_display); ++depth)
            app_focus = parent;
        if (app_focus != x_focused) x_focused_dialog_owner = app_focus;
    }
    /* Prefer the active client, then the last selected client still alive.
     * Opening the launcher itself must not change the document to be restored. */
    const char *provider = getenv("MAYOS_FILE_MANAGER");
    /* Bare development desktops retain the legacy class. Packaged sessions
     * explicitly export the staged build choice, including 'unconfigured'. */
    const char *files_class = !provider || !strcmp(provider, "native") ? "MayOSFiles" :
                              !strcmp(provider, "thunar") ? "Thunar" : "";
    struct { const char *name; Window *slot; Window previous; } managed[] = {
        {files_class, &x_files, x_files},
        {"MayOSPhotos", &x_photos, x_photos},
        {"MayOSArchive", &x_archive, x_archive},
        {"MayOSPDFReader", &x_system_apps[SYSTEM_APP_PDF], x_system_apps[SYSTEM_APP_PDF]},
        {"MayOSClock", &x_system_apps[SYSTEM_APP_CLOCK], x_system_apps[SYSTEM_APP_CLOCK]},
        {"MayOSPaint", &x_system_apps[SYSTEM_APP_PAINT], x_system_apps[SYSTEM_APP_PAINT]},
        {"MayOSMediaPlayer", &x_system_apps[SYSTEM_APP_PLAYER], x_system_apps[SYSTEM_APP_PLAYER]},
        {"MayOSDevices", &x_system_apps[SYSTEM_APP_DEVICES], x_system_apps[SYSTEM_APP_DEVICES]},
        {"MayOSPortableApps", &x_system_apps[SYSTEM_APP_PORTABLE], x_system_apps[SYSTEM_APP_PORTABLE]},
    };
    const unsigned app_count = sizeof managed / sizeof managed[0];
    /* Keep the selected browser document through a click on the shell or
     * another app. Prefer a transient dialog's managed owner, so a chooser
     * does not replace its document as the Dock's target. No Firefox chrome or
     * key bindings are changed. Fall back to mapping order if it closed. */
    Window previous_firefox = x_firefox;
    x_firefox = None;
    for (unsigned i = 0; i < app_count; i++) *managed[i].slot = None;
    Window *clients = x11_windows(x_clients, &count);
    x_focused_external = 0;
    Window *stack = NULL;
    unsigned long layers = 0;
    while (count > 0) {
        Window window = clients[--count];
        if (window != x_window && window!=x_classic_dock && window == x_focused) x_focused_external = 1;
        if(window==x_classic_dock)continue;
        XClassHint hint;
        if (!XGetClassHint(x_display, window, &hint)) continue;
        int firefox = hint.res_class && (!strcasecmp(hint.res_class, "firefox") ||
                                         !strcasecmp(hint.res_class, "firefox-esr"));
        for (unsigned i = 0; hint.res_class && i < app_count; i++) {
            if (!managed[i].name[0] || strcasecmp(hint.res_class, managed[i].name)) continue;
            Window *slot = managed[i].slot;
            if (!*slot || window == app_focus) {
                *slot = window;
            } else if (*slot != app_focus) {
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
        if (firefox && (!x_firefox || window == app_focus ||
                        (x_firefox != app_focus && window == previous_firefox)))
            x_firefox = window;
    }
    if (stack) XFree(stack);
    send_files_place();
    if (clients) XFree(clients);
    x11_watch_dock(X_DOCK_FILES, x_files);
    x11_watch_dock(X_DOCK_PHOTOS, x_photos);
    x11_watch_dock(X_DOCK_ARCHIVE, x_archive);
    x11_watch_dock(X_DOCK_FIREFOX, x_firefox);
    for (unsigned i = 0; i < SYSTEM_APP_COUNT; i++) x11_watch_dock(i, x_system_apps[i]);
    x11_classic_refresh_tasks();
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

void platform_classic_task_activate(uptr id) {
    if(!x_display||!id)return;
    unsigned long n=0;Window *clients=x11_windows(x_clients,&n);
    int present=0;
    for(unsigned long i=0;i<n;i++)if(clients[i]==(Window)id){present=1;break;}
    if(clients)XFree(clients);
    if(!present||!classic_window_task((Window)id))return;
    /* Never activate a stale row's replacement by index. If the application
     * owns an active modal, let Openbox preserve the modal focus chain. */
    x11_window_message((Window)id,x_active,2,CurrentTime,x_focused);
}

#include "focus_menu.h"
#include "display_trial.h"

/* Dock and focus-menu subscriptions use the same X connection. Changing
 * the selected Dock document must not clear an active menu's geometry watch. */
static long x11_menu_event_mask(Window window) {
    return window == menu_owner ? PropertyChangeMask | StructureNotifyMask : NoEventMask;
}

/* The shell is also a maximized X client. Keep its wallpaper underneath
 * standalone apps; promote it only for embedded UI and popups. */
void platform_desktop_layer(int foreground) {
    static int below;
    if (!x_display) return;
    /* An embedded document can keep its internal selection while a real
     * managed external client is focused. Never promote the wallpaper over
     * that client on a repaint. An actual desktop click restores the WM
     * focus and the original launcher/panel behavior below. */
    int want_below = x_focused_external;
    if (!want_below && !foreground && !x_firefox)
        for (unsigned i = 0; i < X_DOCK_COUNT; i++)
            if (x_dock[i].window && !x_dock[i].minimized) want_below = 1;
    if (below == want_below) return;
    below = want_below;
    x11_window_message(x_window, XInternAtom(x_display, "_NET_WM_STATE", False),
                       below, XInternAtom(x_display, "_NET_WM_STATE_BELOW", False), 0);
    if (foreground && !x_focused_external) x11_window_message(x_window, x_active, 2, CurrentTime, x_focused);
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

/* desktop-session launches Openbox concurrently. If the desktop maps before
 * the WM takes root redirection, Openbox can treat it as an existing, unfocused
 * client. Do not show an interactive wizard until the client is viewable and
 * owns keyboard focus. Keep both waits bounded for recovery without a WM.
 * Query state rather than consuming the first key or queued ConfigureNotify. */
static int x11_wait_manager(void) {
    XWindowAttributes root;
    for (int i=0;i<120;i++) {
        if (XGetWindowAttributes(x_display,DefaultRootWindow(x_display),&root) &&
            (root.all_event_masks & SubstructureRedirectMask)) return 1;
        poll(NULL,0,50);
    }
    return 0;
}

static void x11_wait_desktop(int managed) {
    /* A cold software-emulated boot can spend over six seconds loading
     * fonts/themes after redirection but before the first MapRequest. */
    int requested=-1;
    for (int i=0;i<120;i++) {
        XWindowAttributes attr;
        if (!XGetWindowAttributes(x_display,x_window,&attr)) return;
        if (attr.map_state==IsUnmapped && managed && i>0 && i%10==0) {
            /* Openbox can miss the initial MapRequest during startup.
             * Re-submit while the WM has no other client to activate. */
            unsigned long n=0;
            Window *clients=x11_windows(x_clients,&n);
            if (clients) XFree(clients);
            if (n) return;
            XMapWindow(x_display,x_window);
            x11_window_message(x_window,x_active,1,CurrentTime,None);
        }
        if (attr.map_state==IsViewable) {
            Window target;
            int revert;
            XGetInputFocus(x_display,&target,&revert);
            if (target==x_window) {
                if ((unsigned)attr.width!=x_width || (unsigned)attr.height!=x_height)
                    x11_canvas(attr.width,attr.height);
                char line[96];
                snprintf(line,sizeof(line),"MayOS X11: keyboard ready at %ux%u\n",x_width,x_height);
                serial(line);
                return;
            }
            if (requested<0 || i==requested+5) {
                unsigned long n=0;
                Window *active=x11_windows(x_active,&n);
                int other=n && *active!=None && *active!=x_window;
                if (active) XFree(active);
                if (other) return; /* Never take focus from another application. */
                if (requested<0 && managed) {
                    x11_window_message(x_window,x_active,1,CurrentTime,None);
                } else {
                    /* Openbox can leave focus on its startup sink and ignore
                     * an early activation. Only use a direct focus request
                     * for the sole visible shell on this dedicated display. */
                    Window *clients=x11_windows(x_clients,&n);
                    for (unsigned long j=0;j<n;j++) if (clients[j]!=x_window) other=1;
                    if (clients) XFree(clients);
                    if (other || (!managed && target!=None && target!=PointerRoot &&
                                  target!=DefaultRootWindow(x_display))) return;
                    XSetInputFocus(x_display,x_window,RevertToPointerRoot,CurrentTime);
                }
                if (requested<0) requested=i;
            }
        }
        poll(NULL,0,50);
    }
    serial("MayOS X11: initial focus pending; continuing with event loop\n");
}

static int x11_open(void) {
    x_display = XOpenDisplay(NULL);
    if (!x_display) return 0;
    XSetErrorHandler(x11_ignore_stale_window);
    int screen = DefaultScreen(x_display);
    const char *request = getenv("MAYOS_FIRST_RUN");
    int setup = request && !strcmp(request,"MayOS-OOBE-v1");
    unsigned int width = setup ? DisplayWidth(x_display,screen) : W;
    unsigned int height = setup ? DisplayHeight(x_display,screen) : H;
    if (!x11_surface(width,height) && !x11_surface(W,H)) return 0;
    x_canvas_width=x_width;x_canvas_height=x_height;
    x_window = XCreateSimpleWindow(x_display, RootWindow(x_display, screen),
                                   0, 0, x_width, x_height, 0, 0, BlackPixel(x_display, screen));
    if (!x_window) return 0;
    may_notes_clip_init(&x_notes, x_display, x_window);
    XStoreName(x_display, x_window, "MayOS Desktop");
    x11_set_icon();
    Atom decorations = XInternAtom(x_display, "_MOTIF_WM_HINTS", False);
    unsigned long hints[] = {2, 0, 0, 0, 0};
    XChangeProperty(x_display, x_window, decorations, decorations, 32,
                    PropModeReplace, (const unsigned char *)hints, 5);
    x_appearance = XInternAtom(x_display, "_MAYOS_NATIVE_APPEARANCE", False);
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
    if (getenv("MAYOS_XIM_SESSION")) may_xim_open(&x_ime, x_display, x_window);
    XSelectInput(x_display, x_window, x_ime.mask | KeyReleaseMask | ExposureMask | StructureNotifyMask | KeyPressMask |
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
    int wait_keyboard = setup || !access("/usr/sbin/mayos-wifi",X_OK);
    int managed = wait_keyboard && x11_wait_manager();
    XMapWindow(x_display, x_window);
    if (wait_keyboard) {
        XSync(x_display,False);
        x11_wait_desktop(managed);
    } else XFlush(x_display);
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
                  x_image, 0, 0, 0, 0,
                  x_canvas_width<x_width?x_canvas_width:x_width,
                  x_canvas_height<x_height?x_canvas_height:x_height);
    x11_menu_present();
    XFlush(x_display);
    x11_start_screenshot();
}

static void x11_mouse(int x, int y, int *mouse_x, int *mouse_y) {
    *mouse_x = surface_screen_to_desktop(&display, display_scale_mode, x < 0 ? 0 : (u32)x, 0);
    *mouse_y = surface_screen_to_desktop(&display, display_scale_mode, y < 0 ? 0 : (u32)y, 1);
}

/* The managed taskbar is anchored in the root screen, unlike the ordinary
 * document canvas and its transient popup. Use the matching inverse map. */
static void x11_event_mouse(Window window,int x,int y,int *mouse_x,int *mouse_y) {
    if(!x_classic_dock || window!=x_classic_dock){x-=menu_origin_x;y-=menu_origin_y;}
    x11_mouse(x,y,mouse_x,mouse_y);
}

int platform_ime_available(void) { return x_ime.ic != NULL; }

static void x11_sync_ime(void) {
    if (!x_ime.ic) return;
    int x = 0, y = 0;
    int field = x_ime_focused && x_focused == x_window && !menu_grab ?
                gui_ime_target(&x, &y) : 0;
    u32 dw, dh;
    i32 left, top;
    surface_layout(&display, display_scale_mode, &dw, &dh, &left, &top);
    may_xim_focus(&x_ime, field, left + x * (int)dw / W, top + y * (int)dh / H);
}

static int x11_decode_key(XKeyEvent *event, int *key) {
    left_shift = !!(event->state & ShiftMask);
    left_ctrl = !!(event->state & ControlMask);
    right_shift = right_ctrl = 0;
    caps_lock = !!(event->state & LockMask);
    KeySym symbol = NoSymbol;
    char characters[8] = {0};
    int length = -1;
    if (event->keycode >= 8 && event->window == x_window && x_focused == x_window && !menu_grab &&
        !(event->state & (ControlMask | Mod1Mask | Mod3Mask | Mod4Mask | Mod5Mask)) &&
        gui_settings_backtab_ready()) {
        /* The normal scan-code mapping folds Shift+Tab into Tab. First
         * recognize the effective X11 keysym in this one focus route. */
        length = XLookupString(event, characters, sizeof(characters), &symbol, NULL);
        if (symbol == XK_ISO_Left_Tab || (symbol == XK_Tab && left_shift)) {
            *key = MAYOS_KEY_SETTINGS_BACKTAB;
            return 1;
        }
    }
    if (event->keycode >= 8 && (*key = keycode(event->keycode - 8, 1)))
        return 1;
    if (length < 0) length = XLookupString(event, characters, sizeof(characters), &symbol, NULL);
    if (symbol == XK_KP_Enter) {
        *key = '\n';
        return 1;
    }
    if (length == 1 && (symbol == XK_KP_Equal || (symbol >= XK_KP_0 && symbol <= XK_KP_9) ||
                        (symbol >= XK_KP_Multiply && symbol <= XK_KP_Divide))) {
        *key = characters[0];
        return 1;
    }
    return 0;
}

/* The executable may fail after posix_spawn succeeds (for example a moved
 * XDG folder). Surface that failure in MayOS instead of a silent Dock click. */
static int x11_reap_thunar(void) {
    int failed = 0;
    for (unsigned i = 0; i < sizeof(thunar_children) / sizeof(thunar_children[0]); i++) {
        int status;
        if (thunar_children[i] && waitpid(thunar_children[i], &status, WNOHANG) == thunar_children[i]) {
            if (WIFEXITED(status) && WEXITSTATUS(status) != 0) failed = 1;
            thunar_children[i] = 0;
        }
    }
    return failed;
}

/* Openbox sends WM_DELETE_WINDOW for Alt+F4, including to the shared
 * desktop surface. A queued close is not authority to tear down a session
 * or act on an embedded window after focus has moved to an external app. */
static int x11_wm_close(const XClientMessageEvent *event) {
    if (event->window != x_window || event->message_type != menu_protocols ||
        event->format != 32 || (Atom)event->data.l[0] != x_close) return 0;
    unsigned long count = 0;
    Window *active = x11_windows(x_active, &count);
    int owns_focus = active && count == 1 && active[0] == x_window;
    if (active) XFree(active);
    if (owns_focus) gui_close_from_wm();
    return 1;
}

static int x11_input(int *mouse_x, int *mouse_y, int *buttons, int *key) {
    may_notice_reap();
    x_notes_action_time = CurrentTime;
    int repaint = x_notes.requestor && may_notes_clip_expire(&x_notes, x11_notes_clock(), x11_notes_reply);
    if (menu_clear_buttons) {
        menu_clear_buttons = 0;
        *buttons = 0;
        return 1;
    }
    for (unsigned i = 0; i < sizeof(firefox_children) / sizeof(firefox_children[0]); i++)
        if (firefox_children[i] && waitpid(firefox_children[i], NULL, WNOHANG) == firefox_children[i])
            firefox_children[i] = 0;
    if (x11_reap_thunar()) {
        gui_files_launch_failed();
        repaint = 1;
    }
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
        repaint |= x11_classic_refresh_tasks();
        int battery=classic_read_battery();
        if(battery!=x_battery_percent){x_battery_percent=battery;repaint=1;}
        may_links_reap();
        if (may_links_refresh()) return 1;
        int ready = geteuid() != 0 && access("/usr/bin/firefox-esr", X_OK) == 0;
        if (ready != firefox_ready) {
            firefox_ready = ready;
            return 1;
        }
    }
    /* A fullscreen transition exposes many rectangles and changes state
     * and geometry together. Apply all queued bookkeeping before painting
     * once; never defer a button or key behind dozens of full-frame uploads. */
    x11_sync_ime();
    int budget = 64;
    while (budget-- && XPending(x_display)) {
        XEvent event;
        XNextEvent(x_display, &event);
        if ((event.type == SelectionNotify || event.type == SelectionRequest || event.type == SelectionClear) &&
            may_notes_clip_event(&x_notes, &event, x11_notes_clock(), x11_notes_reply)) {
            repaint = 1;
            continue;
        }
        /* An edit, a new command or a click supersedes a pending paste.
         * Do this before XIM filtering: composition may not reach key_event. */
        if (event.type == KeyPress || event.type == ButtonPress) gui_notes_clip_cancel();
        if (x_ime.ic && may_xim_filtered(&x_ime, x_window, &event)) continue;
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
        if(x11_taskbar_geometry_event(&event)){
            repaint=1;
            continue;
        }
        switch (event.type) {
        case PropertyNotify:
            if (event.xproperty.window == menu_owner &&
                (event.xproperty.atom == menu_protocols || event.xproperty.atom == menu_state ||
                 event.xproperty.atom == menu_allowed)) {
                x11_menu_actions();
                x11_menu_update_frame();
                repaint = 1; break;
            }
            if (event.xproperty.window == menu_owner && x11_menu_stock_files_owner() &&
                (event.xproperty.atom == menu_frame_extents || event.xproperty.atom == menu_window_type ||
                 event.xproperty.atom == menu_window_role)) {
                x11_menu_update_frame();
                repaint = 1; break;
            }
            if (event.xproperty.window == DefaultRootWindow(x_display) &&
                (event.xproperty.atom == x_clients || event.xproperty.atom == x_active)) {
                x11_refresh_apps();
                x11_sync_ime();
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
        case ReparentNotify:
            if (event.xreparent.window == menu_owner && x11_menu_stock_files_owner()) {
                x11_menu_update_frame();
                repaint = 1;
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
                /* Avoid unmapping/recreating the dock in response to its own
                 * strut-induced desktop resize; otherwise Openbox can loop. */
                x11_menu_size(&menu_popup, 0, 0, 0, 0);
            }
            x11_canvas(event.xconfigure.width,event.xconfigure.height);
            x11_menu_position(NULL);
            repaint = 1; break;
        case EnterNotify: case LeaveNotify:
            if (event.xcrossing.window != menu_bar.window || menu_grab) break;
            x11_event_mouse(event.xcrossing.window,event.xcrossing.x_root,event.xcrossing.y_root,mouse_x,mouse_y);
            return 1;
        case Expose:
            if (event.xexpose.count) break;
#ifdef MAYOS_MENU_SHAPE
            if (event.xexpose.window == x_window && transition.backing) break;
#endif
            repaint = 1; break;
        case FocusIn:
            if (event.xfocus.window == x_window && event.xfocus.mode != NotifyGrab) {
                x_ime_focused = 1;
                x11_sync_ime();
            }
            break;
        case FocusOut:
            if (event.xfocus.window == x_window && event.xfocus.mode != NotifyGrab) {
                x_ime_focused = 0;
                x11_sync_ime();
                gui_desktop_lost_focus();
            }
            gui_cancel_title_press();
            *buttons = 0;
            return 1;
        case MotionNotify:
            x11_event_mouse(event.xmotion.window,event.xmotion.x_root,event.xmotion.y_root,mouse_x,mouse_y);
            return 1;
        case ButtonPress: case ButtonRelease: {
            x_notes_action_time = event.xbutton.time;
            unsigned int click = event.xbutton.button;
            if(event.xbutton.window==x_classic_dock && (click==Button4||click==Button5))break;
            int bit = click == Button1 ? 1 : click == Button3 ? 2 : click == Button2 ? 4 : 0;
            x11_event_mouse(event.xbutton.window,event.xbutton.x_root,event.xbutton.y_root,mouse_x,mouse_y);
            if (event.type == ButtonPress) *buttons |= bit; else *buttons &= ~bit;
            if (event.type == ButtonPress && (click == Button4 || click == Button5))
                *key = click == Button4 ? 0x101 : 0x102;
            return 1;
        }
        case KeyPress: {
            x_notes_action_time = event.xkey.time;
            if (event.xkey.window == x_window && x_ime.active) {
                char utf8[4097];
                KeySym sym = NoSymbol;
                Status st;
                int n = Xutf8LookupString(x_ime.ic, &event.xkey, utf8, sizeof(utf8) - 1, &sym, &st);
                if (st == XBufferOverflow) return 1;
                if (n > 0 && (st == XLookupChars || (st == XLookupBoth &&
                    (unsigned char)utf8[0] >= 128 &&
                    !(event.xkey.state & (ControlMask | Mod1Mask | Mod4Mask))))) {
                    utf8[n] = 0;
                    gui_ime_commit(x_ime.active, utf8, n);
                    return 1;
                }
            }
            if (!event.xkey.keycode) break;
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
            if (event.xkey.window == x_window && x_focused == x_window && gui_native_terminal_front()) {
                KeySym native_symbol = XLookupKeysym(&event.xkey, 0);
                if (native_symbol == XK_F6) {
                    *key = MAYOS_KEY_TERM_SWITCH;
                    return 1;
                }
                if (gui_native_shell_front()) {
                    if (native_symbol == XK_Page_Up || native_symbol == XK_Page_Down) {
                        *key = native_symbol == XK_Page_Up ? MAYOS_KEY_TERM_PREV : MAYOS_KEY_TERM_NEXT;
                        return 1;
                    }
                    if (event.xkey.state & ControlMask) {
                        if (!(event.xkey.state & (ShiftMask | Mod1Mask | Mod4Mask)) &&
                            native_symbol >= XK_a && native_symbol <= XK_z)
                            *key = MAYOS_KEY_TERM_CTRL + (int)(native_symbol - XK_a) + 1;
                        return 1;
                    }
                }
            }
            if (x11_decode_key(&event.xkey, key)) return 1;
            break;
        }
        case ClientMessage:
            if (x11_wm_close(&event.xclient)) return 1;
            break;
        }
    }
    return repaint;
}

int platform_files_ready(void) {
    const char *provider = getenv("MAYOS_FILE_MANAGER");
    if (geteuid() == 0) return 0;
    if (provider && !strcmp(provider, "thunar"))
        return access("/usr/bin/thunar", X_OK) == 0 && access("/usr/lib/mayos/thunar-place", X_OK) == 0;
    return (!provider || !strcmp(provider, "native")) && access(MAYOS_FILES_PATH, X_OK) == 0;
}

int platform_files_state(void) {
    return x11_dock_state(X_DOCK_FILES);
}

int platform_files_thunar_places(void) {
    const char *provider = getenv("MAYOS_FILE_MANAGER");
    return provider && !strcmp(provider, "thunar");
}

int platform_files_parent_ready(void) {
    const char *provider = getenv("MAYOS_FILE_MANAGER");
    return (!provider || !strcmp(provider, "native")) && platform_files_state() != 0;
}

void platform_files_window_action(int close) {
    if (!x_files) return;
    if (close) x11_window_message(x_files, x_request_close, CurrentTime, 2, 0);
    else XIconifyWindow(x_display, x_files, DefaultScreen(x_display));
}

int platform_files_location(enum FilesPlace place) {
    const char *provider = getenv("MAYOS_FILE_MANAGER");
    if (provider && strcmp(provider, "native") && strcmp(provider, "thunar")) return 0;
    x11_refresh_apps();
    if (provider && !strcmp(provider, "thunar")) {
        if (!platform_files_ready()) return 0;
        if (place == FILES_RESUME && x_files) {
            x11_window_message(x_files, x_active, 2, CurrentTime, x_focused);
            return 1;
        }
        char *where;
        switch (place) {
        case FILES_RESUME: case FILES_HOME: where = "home"; break;
        case FILES_DOCUMENTS: where = "documents"; break;
        case FILES_DESKTOP: where = "desktop"; break;
        case FILES_TRASH: where = "trash"; break;
        default: return 0; /* parent needs Thunar's own active view */
        }
        /* A duplicate Dock click before the first window maps is not a new
         * document request. An explicit destination must never be dropped. */
        const unsigned limit = sizeof(thunar_children) / sizeof(thunar_children[0]);
        unsigned free_slot = limit;
        for (unsigned i = 0; i < limit; i++) {
            if (thunar_children[i] && place == FILES_RESUME) return 1;
            if (!thunar_children[i] && free_slot == limit)
                free_slot = i;
        }
        if (free_slot == limit) return 0;
        char *args[] = {"thunar-place", where, NULL};
        pid_t child;
        if (posix_spawn(&child, "/usr/lib/mayos/thunar-place", NULL, NULL, args, environ)) return 0;
        thunar_children[free_slot] = child;
        return 1;
    }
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
    return x11_dock_state(X_DOCK_FIREFOX);
}

static int x11_raise_app_dialog(Window app);

void platform_browser_window_action(int close) {
    if (!x_firefox) return;
    /* Do not close the underlying document while Firefox has an open chooser. */
    if (close && x11_raise_app_dialog(x_firefox)) return;
    if (close) x11_window_message(x_firefox, x_request_close, CurrentTime, 2, 0);
    else
        XIconifyWindow(x_display, x_firefox, DefaultScreen(x_display));
}

int platform_browser_open(void) {
    if (!platform_browser_ready()) return 0;
    x11_refresh_apps();
    if (x_firefox) {
        if (x11_raise_app_dialog(x_firefox)) return 1;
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
        [SYSTEM_APP_PORTABLE] = MAYOS_PORTABLE_PATH,
        [SYSTEM_APP_DEVICES] = MAYOS_DEVICES_PATH,
    };
    return paths[app];
}

int platform_system_app_ready(enum PlatformSystemApp app) {
    return geteuid() != 0 && access(system_app_path(app), X_OK) == 0;
}

int platform_system_app_state(enum PlatformSystemApp app) {
    return x11_dock_state(app);
}

/* The Dock and launcher should restore the current modal before its owner. */
static int x11_raise_app_dialog(Window app) {
    unsigned long count;
    Window *clients = x11_windows(x_clients, &count);
    Window dialog = None;
    while (count && !dialog) {
        Window child = clients[--count], owner;
        if (XGetTransientForHint(x_display, child, &owner) && owner == app)
            dialog = child;
    }
    if (clients) XFree(clients);
    if (!dialog) return 0;
    if (app == x_system_apps[SYSTEM_APP_PORTABLE])
        x11_window_message(app, x_active, 2, CurrentTime, x_focused);
    x11_window_message(dialog, x_active, 2, CurrentTime, x_focused);
    return 1;
}

void platform_system_app_window_action(enum PlatformSystemApp app, int close) {
    Window window = x_system_apps[app];
    if (!window) return;
    if (close && (app == SYSTEM_APP_PAINT || app == SYSTEM_APP_PORTABLE)) {
        if (x11_raise_app_dialog(window)) return;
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
        if ((app == SYSTEM_APP_PAINT || app == SYSTEM_APP_PORTABLE) &&
            x11_raise_app_dialog(x_system_apps[app])) return 1;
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
