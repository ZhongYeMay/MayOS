/* MayOS native X11 chrome. Reuses the installed desktop's palette and icon atlas. */
#include "../kernel/design_palette.h"
#include "linux_icons.h"
#include <X11/Xatom.h>
#include <X11/extensions/shape.h>

enum { CHROME_TITLE = 32, CHROME_CONTROL = 25, CHROME_GAP = 3, CHROME_RADIUS = 12 };
static int chrome_hover = -1, chrome_focused = 1, chrome_maximized;
static Atom chrome_state, chrome_horz, chrome_vert, chrome_move;
static unsigned long from_hex(unsigned n) { return rgb((n>>16)&255,(n>>8)&255,n&255); }
static void rounded(int x,int y,int w,int h,int r,unsigned long c) {
    if(w<2*r || h<2*r){fill(x,y,w,h,c);return;}
    fill(x+r,y,w-2*r,h,c);fill(x,y+r,w,h-2*r,c);
    XSetForeground(d,gc,c);
    for(int i=0;i<4;i++)XFillArc(d,win,gc,x+(i&1?w-2*r:0),y+(i&2?h-2*r:0),(unsigned)(2*r),(unsigned)(2*r),0,360*64);
}
static void chrome_shape(void) {
    int event,error;
    if(!XShapeQueryExtension(d,&event,&error))return;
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
    Atom type;int format;unsigned long n,after;unsigned char *raw=NULL;int h=0,v=0;
    if(XGetWindowProperty(d,win,chrome_state,0,64,False,XA_ATOM,&type,&format,&n,&after,&raw)==Success && type==XA_ATOM && format==32){
        Atom *values=(Atom *)raw;for(unsigned long i=0;i<n;i++){h|=values[i]==chrome_horz;v|=values[i]==chrome_vert;}
    }
    if(raw)XFree(raw);
    chrome_maximized=h&&v;chrome_shape();
}
static void chrome_message(Atom type,long a,long b,long c,long e,long f) {
    XEvent ev={0};ev.xclient.type=ClientMessage;ev.xclient.window=win;ev.xclient.message_type=type;ev.xclient.format=32;
    ev.xclient.data.l[0]=a;ev.xclient.data.l[1]=b;ev.xclient.data.l[2]=c;ev.xclient.data.l[3]=e;ev.xclient.data.l[4]=f;
    XSendEvent(d,DefaultRootWindow(d),False,SubstructureRedirectMask|SubstructureNotifyMask,&ev);XFlush(d);
}
static void chrome_init(int app_icon) {
    Atom motif=XInternAtom(d,"_MOTIF_WM_HINTS",False);unsigned long hints[]={2,0,0,0,0};
    XChangeProperty(d,win,motif,motif,32,PropModeReplace,(unsigned char *)hints,5);
    chrome_state=XInternAtom(d,"_NET_WM_STATE",False);
    chrome_horz=XInternAtom(d,"_NET_WM_STATE_MAXIMIZED_HORZ",False);
    chrome_vert=XInternAtom(d,"_NET_WM_STATE_MAXIMIZED_VERT",False);
    chrome_move=XInternAtom(d,"_NET_WM_MOVERESIZE",False);
    unsigned long icon[2 + LINUX_ICON_SIZE * LINUX_ICON_SIZE] = {LINUX_ICON_SIZE, LINUX_ICON_SIZE};
    for (unsigned i = 0; i < LINUX_ICON_SIZE * LINUX_ICON_SIZE; i++)
        icon[i + 2] = ((unsigned long)linux_icons[app_icon][i] << 24) | 0xffffff;
    Atom net_icon = XInternAtom(d, "_NET_WM_ICON", False);
    XChangeProperty(d, win, net_icon, XA_CARDINAL, 32, PropModeReplace,
                    (const unsigned char *)icon, 2 + LINUX_ICON_SIZE * LINUX_ICON_SIZE);
    chrome_shape();
}
static int control_x(int index) {return width-14-CHROME_CONTROL-(2-index)*(CHROME_CONTROL+CHROME_GAP);}
static int chrome_hit(int x,int y) {
    if(y<5 || y>=5+CHROME_CONTROL)return -1;
    for(int i=0;i<3;i++)if(x>=control_x(i)&&x<control_x(i)+CHROME_CONTROL)return i;
    return -1;
}
static void chrome_mask(int x,int y,int size,int icon,unsigned base,unsigned ink) {
    for(int j=0;j<size;j++)for(int i=0;i<size;i++){
        unsigned a=linux_icons[icon][(j*48/size)*48+i*48/size];if(!a)continue;
        unsigned r=(((base>>16)&255)*(255-a)+((ink>>16)&255)*a)/255;
        unsigned g=(((base>>8)&255)*(255-a)+((ink>>8)&255)*a)/255;
        unsigned b=((base&255)*(255-a)+(ink&255)*a)/255;
        XSetForeground(d,gc,rgb(r,g,b));XDrawPoint(d,win,gc,x+i,y+j);
    }
}
static void chrome_draw(int app_icon, const char *app_title) {
    unsigned edge=chrome_focused?0x5b5c64:MAY_DARK_LINE;
    fill(0,0,width,height,from_hex(edge));fill(1,1,width-2,height-2,panel);
    chrome_mask(18,7,16,app_icon,MAY_DARK_PANEL,MAY_DARK_MUTED);
    label(44,21,app_title,chrome_focused?fg:muted);
    fill(24,CHROME_TITLE-1,width-48,1,from_hex(MAY_DARK_LINE));
    int icons[]={LINUX_ICON_MINIMIZE,chrome_maximized?LINUX_ICON_RESTORE:LINUX_ICON_MAXIMIZE,LINUX_ICON_CLOSE};
    for(int i=0;i<3;i++){
        unsigned base=chrome_hover==i?MAY_DARK_SELECTION:MAY_DARK_PANEL;
        if(chrome_hover==i)rounded(control_x(i),5,CHROME_CONTROL,CHROME_CONTROL,7,from_hex(base));
        chrome_mask(control_x(i)+5,10,15,icons[i],base,chrome_hover==i?MAY_DARK_INK:MAY_DARK_MUTED);
    }
}
static int chrome_click(XButtonEvent *e) {
    if(e->button!=Button1 || e->y>=CHROME_TITLE)return 0;
    int i=chrome_hit(e->x,e->y);
    if(i==0)XIconifyWindow(d,win,DefaultScreen(d));
    else if(i==1)chrome_message(chrome_state,2,(long)chrome_horz,(long)chrome_vert,1,0);
    else if(i==2)running=0;
    else {XUngrabPointer(d,CurrentTime);chrome_message(chrome_move,e->x_root,e->y_root,8,Button1,1);}
    return 1;
}
