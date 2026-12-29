/* MayOS native X11 chrome. Reuses the installed desktop's palette and icon atlas. */
#include "native_classic_palette.h"
#include "linux_classic_icons.h"
#include <X11/Xatom.h>
#include <X11/extensions/shape.h>
#include "menu_protocols.h"

/* Expose only actions usable in the current app state. Don't rewrite the
 * property on every repaint: it is watched by both Openbox and MayOS. */
static unsigned chrome_actions;
static void chrome_menu(unsigned enabled) {
    enabled |= MAY_BIT(MAY_CMD_CLOSE);
    if (enabled == chrome_actions) return;
    chrome_actions = enabled;
    Atom protocols[MAY_CMD_COUNT + 1] = {menu_delete};
    int count = 1;
    for (int i = 0; i < MAY_CMD_COUNT; i++)
        if (enabled & MAY_BIT(i)) protocols[count++] = menu_atoms[i];
    XSetWMProtocols(d, win, protocols, count);
}

static int chrome_command(const XClientMessageEvent *event) {
    if (event->window != win || event->format != 32 || event->message_type != menu_protocols) return -1;
    int id = menu_command((Atom)event->data.l[0]);
    return id >= 0 && (chrome_actions & MAY_BIT(id)) ? id : -1;
}

#include "chrome_metrics.h"
static int chrome_hover = -1, chrome_focused = 1, chrome_maximized, chrome_fullscreen;
static Atom chrome_state, chrome_horz, chrome_vert, chrome_full;
static void chrome_cancel(void);
static Atom chrome_frame_preference;
static int chrome_native_frame, chrome_high_contrast;
static Atom chrome_appearance;
static unsigned chrome_color(unsigned value) {
    return native_classic_color(value, chrome_high_contrast);
}
static int chrome_height(void) { return (chrome_fullscreen || chrome_native_frame) ? 0 : CHROME_TITLE; }
static int chrome_toolbar(void) { return chrome_height() + CHROME_TOOL_TOP - CHROME_TITLE; }
static unsigned long from_hex(unsigned n) { n=chrome_color(n);return rgb((n>>16)&255,(n>>8)&255,n&255); }
static void rounded(int x,int y,int w,int h,int r,unsigned long c) {
    (void)r;
    if(w<=0||h<=0)return;
    fill(x,y,w,h,c);
    if(w>4&&h>4) {
        unsigned long highlight=from_hex(0xffffff);
        unsigned long shadow=from_hex(chrome_high_contrast?0xffffff:0x404040);
        fill(x,y,w,1,highlight);fill(x,y,1,h,highlight);
        fill(x,y+h-1,w,1,shadow);fill(x+w-1,y,1,h,shadow);
    }
}
static void chrome_shape(void) {
    int event,error;
    if(!XShapeQueryExtension(d,&event,&error))return;
    /* Openbox mirrors a custom client shape at the frame origin. The
     * full-screen client starts below the menu bar, so an explicit
     * rectangle would wrongly clip its bottom by the same amount. */
    if (chrome_fullscreen || chrome_native_frame) {
        XShapeCombineMask(d, win, ShapeBounding, 0, 0, None, ShapeSet);
        return;
    }
    Region region=XCreateRegion();int r=chrome_maximized?0:CHROME_RADIUS;
    for(int y=0;y<height;y++){
        int dy=y<r?r-y-1:y>=height-r?y-(height-r):0, inset=0;
        while(inset<r && (r-inset-1)*(r-inset-1)+dy*dy>=r*r)inset++;
        XRectangle row={(short)inset,(short)y,(unsigned short)(width-2*inset),1};
        XUnionRectWithRegion(&row,region,region);
    }
    XShapeCombineRegion(d,win,ShapeBounding,0,0,region,ShapeSet);XDestroyRegion(region);
}
static void chrome_update_state(void) {
    Atom type;int format;unsigned long n,after;unsigned char *raw=NULL;int h=0,v=0,full=0;
    if(XGetWindowProperty(d,win,chrome_state,0,64,False,XA_ATOM,&type,&format,&n,&after,&raw)==Success && type==XA_ATOM && format==32){
        Atom *values=(Atom *)raw;for(unsigned long i=0;i<n;i++){h|=values[i]==chrome_horz;v|=values[i]==chrome_vert;full|=values[i]==chrome_full;}
    }
    if(raw)XFree(raw);
    if (chrome_fullscreen != full) {
        chrome_fullscreen = full;
        chrome_cancel();
        chrome_hover = -1;
    }
    chrome_maximized=h&&v;chrome_shape();
}
static void chrome_message(Atom type,long a,long b,long c,long e,long f) {
    XEvent ev={0};ev.xclient.type=ClientMessage;ev.xclient.window=win;ev.xclient.message_type=type;ev.xclient.format=32;
    ev.xclient.data.l[0]=a;ev.xclient.data.l[1]=b;ev.xclient.data.l[2]=c;ev.xclient.data.l[3]=e;ev.xclient.data.l[4]=f;
    XSendEvent(d,DefaultRootWindow(d),False,SubstructureRedirectMask|SubstructureNotifyMask,&ev);XFlush(d);
}
/* Classic framing is supplied by the real WM. Do not paint a second caption,
 * resize the client, or override the owner's chosen Openbox configuration. */
static int chrome_contrast(void) {
    Atom type; int format; unsigned long n,left; unsigned char *raw=NULL;
    int hc=0;
    if(XGetWindowProperty(d,DefaultRootWindow(d),chrome_appearance,0,3,False,
        XA_CARDINAL,&type,&format,&n,&left,&raw)==Success &&
        type==XA_CARDINAL && format==32 && n==3 && !left && raw &&
        ((unsigned long *)raw)[0]==1 && ((unsigned long *)raw)[1]<=1)hc=((unsigned long *)raw)[2]==1;
    if(raw)XFree(raw);
    return hc;
}
static void chrome_frame_apply(int native) {
    Atom motif=XInternAtom(d,"_MOTIF_WM_HINTS",False);
    unsigned long hints[]={2,0,(unsigned long)native,0,0};
    chrome_native_frame=native; chrome_cancel(); chrome_hover=-1;
    XChangeProperty(d,win,motif,motif,32,PropModeReplace,(unsigned char *)hints,5);
    chrome_shape();
}
static int chrome_frame_event(XPropertyEvent *e) {
    if (e->window!=DefaultRootWindow(d) || (e->atom!=chrome_frame_preference && e->atom!=chrome_appearance)) return 0;
    chrome_high_contrast=chrome_contrast();
    return 1;
}
static void chrome_init(int app_icon) {
    menu_protocols_init(d);
    chrome_menu(0);
    chrome_frame_preference=XInternAtom(d,"_MAYOS_CLASSIC_WINDOWS",False);
    chrome_appearance=XInternAtom(d,"_MAYOS_NATIVE_APPEARANCE",False);
    Window root=DefaultRootWindow(d);
    XWindowAttributes attr;
    if (XGetWindowAttributes(d,root,&attr))XSelectInput(d,root,attr.your_event_mask|PropertyChangeMask);
    chrome_high_contrast=chrome_contrast();
    chrome_frame_apply(1);
    chrome_state=XInternAtom(d,"_NET_WM_STATE",False);
    chrome_full=XInternAtom(d,"_NET_WM_STATE_FULLSCREEN",False);
    chrome_horz=XInternAtom(d,"_NET_WM_STATE_MAXIMIZED_HORZ",False);
    chrome_vert=XInternAtom(d,"_NET_WM_STATE_MAXIMIZED_VERT",False);
    /* Native WM icon in the real titlebar, Alt-Tab and task switchers.
     * Supply small pixel grids directly instead of letting each WM blur
     * the 48px atlas independently. Never override third-party window icons. */
    unsigned long icon[6+16*16+24*24+LINUX_ICON_SIZE*LINUX_ICON_SIZE];
    unsigned at=0;const unsigned sizes[]={16,24,LINUX_ICON_SIZE};
    for(unsigned i=0;i<3;i++){
        unsigned size=sizes[i];icon[at++]=size;icon[at++]=size;
        for(unsigned y=0;y<size;y++)for(unsigned x=0;x<size;x++){
            unsigned ix=(2*x+1)*LINUX_ICON_SIZE/(2*size), iy=(2*y+1)*LINUX_ICON_SIZE/(2*size);
            icon[at++]=(unsigned long)linux_classic_icon_rgba[app_icon][iy*LINUX_ICON_SIZE+ix];
        }
    }
    Atom net_icon = XInternAtom(d, "_NET_WM_ICON", False);
    XChangeProperty(d, win, net_icon, XA_CARDINAL, 32, PropModeReplace,
                    (const unsigned char *)icon, (int)at);
    chrome_shape();
}
/* The installed classic desktop has only a bottom taskbar: no phantom
 * top strip when centering a newly created native window.
 * WM maximization and subsequent user positioning are left untouched. */
static void chrome_place(XSizeHints *hints) {
    int screen = DefaultScreen(d);
    int sw = DisplayWidth(d, screen), sh = DisplayHeight(d, screen);
    int top = 0, bottom = sh * 677 / 720;
    if (height > bottom - top && bottom - top >= hints->min_height) height = bottom - top;
    if (width > sw && sw >= hints->min_width) width = sw;
    hints->flags |= PPosition;
    hints->x = sw > width ? (sw - width) / 2 : 0;
    hints->y = bottom + top > height ? (top + bottom - height) / 2 : 0;
    XSetWMNormalHints(d, win, hints);
    XMoveResizeWindow(d, win, hints->x, hints->y, (unsigned)width, (unsigned)height);
    chrome_shape();
}

static int control_x(int index) { return width - chrome_control_offset(index); }
static int chrome_hit(int x,int y) {
    if (chrome_fullscreen || chrome_native_frame || y < CHROME_CONTROL_TOP || y >= CHROME_CONTROL_TOP + CHROME_CONTROL) return -1;
    for(int i=0;i<3;i++)if(x>=control_x(i)&&x<control_x(i)+CHROME_CONTROL)return i;
    return -1;
}
static void chrome_mask(int x,int y,int size,int icon,unsigned base,unsigned ink) {
    if (size<=0 || (unsigned)icon>=LINUX_ICON_COUNT) return;
    /* A selected list cell must keep its readable background. Icon pixels
     * retain app color except high-contrast mode and action glyphs. */
    int as_glyph=chrome_high_contrast || icon==LINUX_ICON_MINIMIZE || icon==LINUX_ICON_MAXIMIZE ||
        icon==LINUX_ICON_RESTORE || icon==LINUX_ICON_CLOSE || icon==LINUX_ICON_SEARCH ||
        icon==LINUX_ICON_BACK || icon==LINUX_ICON_FORWARD || icon==LINUX_ICON_RELOAD;
    if(base==MAY_DARK_SELECTION)ink=MAY_DARK_ON_ACTION;
    base=chrome_color(base);ink=chrome_color(ink);
    for(int j=0;j<size;j++)for(int i=0;i<size;i++){
        /* Sample each pixel center, as Tk's title bar does with the same atlas. */
        int sy = (2 * j + 1) * LINUX_ICON_SIZE / (2 * size);
        int sx = (2 * i + 1) * LINUX_ICON_SIZE / (2 * size);
        int offset=sy*LINUX_ICON_SIZE+sx;
        uint32_t pixel=linux_classic_icon_rgba[icon][offset];
        unsigned a=as_glyph?linux_classic_icon_alpha[icon][offset]:(pixel>>24);
        unsigned paint=as_glyph?ink:(pixel&0xffffff);
        if (!a) continue;
        unsigned r=(((base>>16)&255)*(255-a)+((paint>>16)&255)*a)/255;
        unsigned g=(((base>>8)&255)*(255-a)+((paint>>8)&255)*a)/255;
        unsigned b=((base&255)*(255-a)+(paint&255)*a)/255;
        XSetForeground(d,gc,rgb(r,g,b));XDrawPoint(d,win,gc,x+i,y+j);
    }
}
static void chrome_draw(int app_icon, const char *app_title) {
    if (chrome_fullscreen || chrome_native_frame) {
        fill(0, 0, width, height, panel);
        return;
    }
    unsigned edge=chrome_focused?0x5b5c64:MAY_DARK_LINE;
    fill(0,0,width,height,from_hex(edge));fill(1,1,width-2,height-2,panel);
    int icon_y = (CHROME_TITLE - CHROME_ICON) / 2;
    chrome_mask(CHROME_INSET, icon_y, CHROME_ICON, app_icon, MAY_DARK_PANEL, MAY_DARK_MUTED);
    XftFont *font = typography.title ? typography.title : typography.normal;
    if (font) {
        int baseline = (CHROME_TITLE + font->ascent - font->descent) / 2;
        text_paint(&typography, font, CHROME_TEXT, baseline, control_x(0) - CHROME_TEXT - 8,
                   app_title, chrome_focused ? fg : muted);
    }
    fill(CHROME_INSET, CHROME_TITLE - 1, width - 2 * CHROME_INSET, 1, from_hex(MAY_DARK_LINE));
    int icons[]={LINUX_ICON_MINIMIZE,chrome_maximized?LINUX_ICON_RESTORE:LINUX_ICON_MAXIMIZE,LINUX_ICON_CLOSE};
    for(int i=0;i<3;i++){
        unsigned base=chrome_hover==i?MAY_DARK_SELECTION:MAY_DARK_PANEL;
        if (chrome_hover == i)
            rounded(control_x(i), CHROME_CONTROL_TOP, CHROME_CONTROL, CHROME_CONTROL,
                    CHROME_HOVER_RADIUS, from_hex(base));
        chrome_mask(control_x(i) + (CHROME_CONTROL - CHROME_ICON + 1) / 2, icon_y, CHROME_ICON,
                    icons[i], base, chrome_hover == i ? MAY_DARK_INK : MAY_DARK_MUTED);
    }
}
/* Keep the original grab through a double-click. Moving on the first motion
 * also handles a fast drag that delivers just one MotionNotify before release. */
static int pending_drag, press_x, press_y, drag_offset_x, drag_offset_y;
static Time title_time;
static int chrome_drag(XMotionEvent *e) {
    if (!(e->state & Button1Mask)) pending_drag = 0;
    if (!pending_drag) return 0;
    int dx = e->x_root - press_x, dy = e->y_root - press_y;
    if (dx >= -3 && dx <= 3 && dy >= -3 && dy <= 3) return 1;
    title_time = 0;
    int x = e->x_root - drag_offset_x, y = e->y_root - drag_offset_y;
    int right = DisplayWidth(d, DefaultScreen(d)) - 80;
    int bottom = DisplayHeight(d, DefaultScreen(d)) - CHROME_TITLE;
    XMoveWindow(d, win, x < 0 ? 0 : x > right ? right : x, y < 0 ? 0 : y > bottom ? bottom : y);
    XFlush(d);
    return 1;
}

/* Like the Tk title bar, commit a control only on release over the same
 * button. Moving away while holding the pointer must be safe, even for Close. */
static int chrome_pressed = -1;
static void chrome_cancel(void) {
    chrome_pressed = -1;
    pending_drag = 0;
    title_time = 0;
}
static void chrome_release(XButtonEvent *e) {
    if (e->button != Button1) return;
    pending_drag = 0;
    int action = chrome_pressed;
    chrome_pressed = -1;
    if (action < 0 || chrome_hit(e->x, e->y) != action) return;
    if (action == 0) XIconifyWindow(d, win, DefaultScreen(d));
    else if (action == 1) chrome_message(chrome_state, 2, (long)chrome_horz, (long)chrome_vert, 1, 0);
    else running = 0;
}

static int chrome_click(XButtonEvent *e) {
    if (e->button != Button1) return 0;
    pending_drag = 0;
    chrome_pressed = -1;
    if (e->y >= chrome_height()) {
        title_time = 0;
        return 0;
    }
    chrome_pressed = chrome_hit(e->x, e->y);
    if (chrome_pressed >= 0) title_time = 0;
    else {
        int dx = e->x_root - press_x, dy = e->y_root - press_y;
        if (title_time && e->time - title_time <= 400 && dx >= -4 && dx <= 4 && dy >= -4 && dy <= 4) {
            title_time = 0;
            chrome_message(chrome_state, 2, (long)chrome_horz, (long)chrome_vert, 1, 0);
        } else {
            title_time = e->time;
            press_x = e->x_root;
            press_y = e->y_root;
            drag_offset_x = e->x;
            drag_offset_y = e->y;
            pending_drag = !chrome_maximized;
        }
    }
    return 1;
}
