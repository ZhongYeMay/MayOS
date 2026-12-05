#define _POSIX_C_SOURCE 200809L
#include "photo_image.h"
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <dirent.h>
#include <locale.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

#define PATH_CAP 4096
#define TOOLBAR 94
#define FOOTER 30
static Display *d;
static Window win;
static GC gc;
static XFontSet fonts;
static XIM im;
static XIC ic;
static Atom wm_delete;
static Visual *visual;
static int depth, width = 900, height = 620, rotation, zoom = 100, editing, running = 1;
static PhotoImage photo;
static char path[PATH_CAP], entry[PATH_CAP], status[256] = "Open a local JPG, PNG or WebP image.";
static unsigned long bg, fg, muted, panel, button;
static unsigned long rgb(unsigned r, unsigned g, unsigned b) {
    unsigned long masks[] = {visual->red_mask, visual->green_mask, visual->blue_mask};
    unsigned values[] = {r,g,b}; unsigned long pixel = 0;
    for (int i = 0; i < 3; ++i) {
        unsigned long m = masks[i]; if (!m) continue;
        unsigned shift = 0; while (!(m & 1)) { ++shift; m >>= 1; }
        pixel |= ((values[i] * m + 127) / 255 << shift) & masks[i];
    }
    return pixel;
}
static void fill(int x,int y,int w,int h,unsigned long color) {
    if(w <= 0 || h <= 0) return;
    XSetForeground(d,gc,color); XFillRectangle(d,win,gc,x,y,(unsigned)w,(unsigned)h);
}
static void label(int x,int y,const char *s,unsigned long color) {
    XSetForeground(d,gc,color);
    if(fonts) Xutf8DrawString(d,win,fonts,gc,x,y,s,(int)strlen(s));
    else XDrawString(d,win,gc,x,y,s,(int)strlen(s));
}
#include "app_chrome.h"
static void title(void) {
    char s[160]; snprintf(s,sizeof(s),"MayOS Photos | %u x %u | %d%% | %d deg",photo.width,photo.height,zoom,rotation*90);
    XStoreName(d,win,s);
}
static int load(const char *name) {
    if (!name || !*name || strlen(name)>=sizeof(path)) return 0;
    PhotoResult r=photo_load(name,&photo);
    if(r!=PHOTO_OK) {
        const char *errors[]={"","Cannot open file","Invalid or unsupported image","Image exceeds memory limit","Not enough memory"};
        snprintf(status,sizeof(status),"%s",errors[r]); return 0;
    }
    snprintf(path,sizeof(path),"%s",name); rotation=0; zoom=100;
    snprintf(status,sizeof(status),"%u x %u  |  JPG / PNG / WebP  |  arrows: browse",photo.width,photo.height);
    title(); return 1;
}
static int supported(const char *s) {
    const char *p=strrchr(s,'.'); return p && (!strcasecmp(p,".jpg")||!strcasecmp(p,".jpeg")||!strcasecmp(p,".png")||!strcasecmp(p,".webp"));
}
static void browse(int direction) {
    if(!*path) return;
    char folder[PATH_CAP], candidate[PATH_CAP], next[PATH_CAP]="", edge[PATH_CAP]="";
    const char *slash=strrchr(path,'/'), *base=slash?slash+1:path;
    size_t n=slash?(size_t)(slash-path):0;
    if(!slash) strcpy(folder,"."); else if(!n) strcpy(folder,"/"); else {memcpy(folder,path,n);folder[n]=0;}
    DIR *dir=opendir(folder); if(!dir){snprintf(status,sizeof(status),"Cannot read folder");return;}
    struct dirent *e;
    while((e=readdir(dir))) {
        const char *s=e->d_name;
        if(!supported(s)||!strcmp(s,base))continue;
        int len=snprintf(candidate,sizeof(candidate),"%s/%s",folder,s); struct stat st;
        if(len<0||len>=(int)sizeof(candidate)||stat(candidate,&st)||!S_ISREG(st.st_mode))continue;
        int cmp=strcmp(s,base);
        if(!*edge || direction*strcmp(s,edge)<0) snprintf(edge,sizeof(edge),"%s",s);
        if(direction*cmp>0 && (!*next || direction*strcmp(s,next)<0))snprintf(next,sizeof(next),"%s",s);
    }
    closedir(dir);
    const char *name=*next?next:edge;
    if(!*name){snprintf(status,sizeof(status),"No other images in this folder");return;}
    int len=snprintf(candidate,sizeof(candidate),"%s/%s",folder,name);
    if(len>0&&len<(int)sizeof(candidate))load(candidate);
}
static void draw_photo(void) {
    if(!photo.rgba)return;
    int aw=width-26, ah=height-TOOLBAR-FOOTER-12;
    if(aw>1600)aw=1600;
    if(ah>1000)ah=1000;
    if(aw<1||ah<1)return;
    int sw=(int)(rotation%2?photo.height:photo.width), sh=(int)(rotation%2?photo.width:photo.height);
    double scale=(double)aw/sw; if((double)ah/sh<scale)scale=(double)ah/sh;
    scale*=zoom/100.0;
    int dw=(int)(sw*scale),dh=(int)(sh*scale); if(dw<1)dw=1;if(dh<1)dh=1;
    int vw=dw<aw?dw:aw,vh=dh<ah?dh:ah;
    XImage *image=XCreateImage(d,visual,(unsigned)depth,ZPixmap,0,NULL,(unsigned)vw,(unsigned)vh,32,0);
    if(!image)return;
    image->data=calloc((size_t)image->bytes_per_line,(size_t)vh);
    if(!image->data){XDestroyImage(image);return;}
    for(int y=0;y<vh;y++)for(int x=0;x<vw;x++){
        int sx=(int)((long long)(x+(dw-vw)/2)*sw/dw), sy=(int)((long long)(y+(dh-vh)/2)*sh/dh),ix=sx,iy=sy;
        switch(rotation){case 1:ix=sy;iy=(int)photo.height-1-sx;break;case 2:ix=(int)photo.width-1-sx;iy=(int)photo.height-1-sy;break;case 3:ix=(int)photo.width-1-sy;iy=sx;break;}
        const unsigned char *p=photo.rgba+((size_t)iy*photo.width+(unsigned)ix)*4;
        unsigned a=p[3], back=((x/12+y/12)%2)?72:48;
        XPutPixel(image,x,y,rgb((p[0]*a+back*(255-a))/255,(p[1]*a+back*(255-a))/255,(p[2]*a+back*(255-a))/255));
    }
    XPutImage(d,win,gc,image,0,0,(width-vw)/2,TOOLBAR+(height-TOOLBAR-FOOTER-vh)/2,(unsigned)vw,(unsigned)vh);
    XDestroyImage(image);
}
static void draw(void) {
    chrome_draw(LINUX_ICON_PHOTOS, "Photos");
    rounded(12,TOOLBAR,width-24,height-TOOLBAR-FOOTER,12,bg);
    const char *buttons[]={"Open","Prev","Next","-","+","Fit","Rotate"};
    for(int i=0;i<7;i++){rounded(24+i*65,56,60,30,9,button);label(31+i*65,76,buttons[i],fg);}
    char detail[64];snprintf(detail,sizeof(detail),"%d%%  |  %d deg",zoom,rotation*90);
    if(width>620)label(width-130,76,detail,muted);
    if(!photo.rgba)label(24,110,"Open an image with Ctrl+O or pass a local path.",muted);else draw_photo();
    label(24,height-10,status,muted);
    if(editing){fill(12,TOOLBAR+12,width-24,64,panel);label(22,TOOLBAR+32,"Local path (Enter: open, Esc: cancel)",fg);label(22,TOOLBAR+57,entry,fg);}
    XFlush(d);
}
static void action(int k){
    switch(k){case 0: editing=1;entry[0]=0;break;case 1:browse(-1);break;case 2:browse(1);break;
    case 3:if(zoom>25)zoom-=25;break;case 4:if(zoom<400)zoom+=25;break;case 5:zoom=100;break;case 6:rotation=(rotation+1)%4;break;}
    title();draw();
}
int main(int argc,char **argv){
    if(argc>2){fprintf(stderr,"Usage: %s [local-image]\n",argv[0]);return 2;}
    setlocale(LC_CTYPE, ""); XSetLocaleModifiers("");
    d=XOpenDisplay(NULL);if(!d){fputs("Cannot open X11 display\n",stderr);return 1;}
    int screen=DefaultScreen(d);visual=DefaultVisual(d,screen);depth=DefaultDepth(d,screen);
    if(visual->class!=TrueColor){XCloseDisplay(d);return 1;}
    bg=from_hex(MAY_DARK_BACKGROUND);panel=from_hex(MAY_DARK_PANEL);button=from_hex(MAY_DARK_SURFACE);fg=from_hex(MAY_DARK_INK);muted=from_hex(MAY_DARK_MUTED);
    win=XCreateSimpleWindow(d,RootWindow(d,screen),20,20,(unsigned)width,(unsigned)height,0,0,bg);
    XClassHint class_hint = {.res_name = "mayos-photos", .res_class = "MayOSPhotos"};
    XSetClassHint(d,win,&class_hint);
    chrome_init(LINUX_ICON_PHOTOS);
    gc=XCreateGC(d,win,0,NULL);char **missing=NULL,*def=NULL;int count=0;
    fonts=XCreateFontSet(d,"-*-*-medium-r-normal--14-*-*-*-*-*-*-*",&missing,&count,&def);if(missing)XFreeStringList(missing);
    im=XOpenIM(d,NULL,NULL,NULL);if(im)ic=XCreateIC(im,XNInputStyle,XIMPreeditNothing|XIMStatusNothing,XNClientWindow,win,XNFocusWindow,win,NULL);
    wm_delete=XInternAtom(d,"WM_DELETE_WINDOW",False);XSetWMProtocols(d,win,&wm_delete,1);
    XSizeHints hints={0};hints.flags=PMinSize;hints.min_width=500;hints.min_height=240;XSetWMNormalHints(d,win,&hints);
    XSelectInput(d,win,ExposureMask|StructureNotifyMask|KeyPressMask|ButtonPressMask|FocusChangeMask|PointerMotionMask|LeaveWindowMask|PropertyChangeMask);XMapWindow(d,win);
    if(argc==2)load(argv[1]);
    title();
    while(running){XEvent ev;XNextEvent(d,&ev);if(XFilterEvent(&ev,win))continue;
        if(ev.type==Expose&&ev.xexpose.count==0)draw();
        else if(ev.type==ConfigureNotify){width=ev.xconfigure.width;height=ev.xconfigure.height;chrome_shape();draw();}
        else if(ev.type==PropertyNotify&&ev.xproperty.atom==chrome_state){chrome_update_state();draw();}
        else if(ev.type==MotionNotify){int h=chrome_hit(ev.xmotion.x,ev.xmotion.y);if(h!=chrome_hover){chrome_hover=h;draw();}}
        else if(ev.type==LeaveNotify&&chrome_hover!=-1){chrome_hover=-1;draw();}
        else if(ev.type==FocusIn){chrome_focused=1;if(ic)XSetICFocus(ic);draw();}else if(ev.type==FocusOut){chrome_focused=0;if(ic)XUnsetICFocus(ic);draw();}
        else if(ev.type==ClientMessage&&(Atom)ev.xclient.data.l[0]==wm_delete)running=0;
        else if(ev.type==ButtonPress){int x=ev.xbutton.x,y=ev.xbutton.y;if(chrome_click(&ev.xbutton))continue;if(ev.xbutton.button==Button1&&y>=56&&y<86&&x>=24&&x<479&&(x-24)%65<60)action((x-24)/65);else if(ev.xbutton.button==4)action(4);else if(ev.xbutton.button==5)action(3);}
        else if(ev.type==KeyPress){KeySym key=NoSymbol;char buf[128];int n;Status s=0;
            if(ic){n=Xutf8LookupString(ic,&ev.xkey,buf,sizeof(buf),&key,&s);if(s==XBufferOverflow)n=0;}else n=XLookupString(&ev.xkey,buf,sizeof(buf),&key,NULL);
            if(editing){size_t len=strlen(entry);if(key==XK_Escape)editing=0;else if(key==XK_Return){editing=0;load(entry);}else if(key==XK_BackSpace&&len){do{--len;}while(len&&((unsigned char)entry[len]&0xc0)==0x80);entry[len]=0;}
                else if(n>0&&len+(size_t)n<sizeof(entry)&&(unsigned char)buf[0]>=32){memcpy(entry+len,buf,(size_t)n);entry[len+n]=0;}
                draw();}
            else if(key==XK_Escape)running=0;else if(key==XK_o&&(ev.xkey.state&ControlMask))action(0);else if(key==XK_Left)action(1);else if(key==XK_Right)action(2);else if(key==XK_minus)action(3);else if(key==XK_plus||key==XK_equal)action(4);else if(key==XK_0)action(5);else if(key==XK_r)action(6);
        }
    }
    photo_free(&photo);if(ic)XDestroyIC(ic);if(im)XCloseIM(im);if(fonts)XFreeFontSet(d,fonts);XFreeGC(d,gc);XDestroyWindow(d,win);XCloseDisplay(d);return 0;
}
