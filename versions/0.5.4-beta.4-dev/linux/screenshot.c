#define _POSIX_C_SOURCE 200809L
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <png.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
#include <time.h>
#include <limits.h>

/* One user-initiated capture. Never capture after the overlay is mapped. */
static Display *d;
static Window win;
static GC gc;
static XImage *shot;
static int sw, sh, x0, y0, x1, y1, dragging, selected;
static const char *output;
static char default_output[PATH_MAX];
static char status[160] = "Drag to select an area. F: full screen | Enter: save | Esc: cancel";
static unsigned long color(unsigned r, unsigned g, unsigned b) {
    unsigned long masks[] = {shot->red_mask, shot->green_mask, shot->blue_mask};
    unsigned values[] = {r,g,b}; unsigned long pixel = 0;
    for (int i=0; i<3; i++) {
        unsigned long m=masks[i]; if (!m) continue;
        unsigned shift=0; while (!(m&1)) {m>>=1; shift++;}
        pixel |= (((values[i]*m+127)/255)<<shift)&masks[i];
    }
    return pixel;
}
static unsigned char component(unsigned long pixel, unsigned long mask) {
    if (!mask) return 0;
    pixel &= mask;
    while (!(mask&1)) {mask>>=1; pixel>>=1;}
    return (unsigned char)((pixel*255+mask/2)/mask);
}
static int bound(int n, int max) { return n<0?0:n>max?max:n; }
static int min(int a,int b) {return a<b?a:b;}
static int max(int a,int b) {return a>b?a:b;}
static void box(int *x,int *y,int *w,int *h) {
    *x=min(x0,x1); *y=min(y0,y1); *w=max(x0,x1)-*x; *h=max(y0,y1)-*y;
}
static void draw(void) {
    XPutImage(d,win,gc,shot,0,0,0,0,(unsigned)sw,(unsigned)sh);
    if (selected || dragging) {
        int x,y,w,h; box(&x,&y,&w,&h);
        XSetForeground(d,gc,color(136,206,209));
        if (w>0 && h>0) XDrawRectangle(d,win,gc,x,y,(unsigned)(w-1),(unsigned)(h-1));
        char size[64]; snprintf(size,sizeof(size),"%d x %d",w,h);
        int yy=y>75?y-8:min(y+h+18,sh-4);
        int xx=min(x,sw-100);
        XSetForeground(d,gc,color(16,16,19)); XFillRectangle(d,win,gc,xx,yy-14,98,19);
        XSetForeground(d,gc,color(245,245,246)); XDrawString(d,win,gc,xx+5,yy,size,(int)strlen(size));
    }
    int bar=sw>720?720:sw-16, bx=(sw-bar)/2;
    XSetForeground(d,gc,color(16,16,19)); XFillRectangle(d,win,gc,bx,8,(unsigned)bar,72);
    XSetForeground(d,gc,color(136,206,209)); XDrawString(d,win,gc,bx+12,26,"MayOS Screenshot",16);
    XSetForeground(d,gc,color(245,245,246)); XDrawString(d,win,gc,bx+12,46,status,(int)strlen(status));
    const char *name=strrchr(output,'/'); name=name?name+1:output;
    char save_hint[120];snprintf(save_hint,sizeof(save_hint),"%s%.82s",output==default_output?"Save to home: ":"Save: ",name);
    XDrawString(d,win,gc,bx+12,65,save_hint,(int)strlen(save_hint));
    XFlush(d);
}
/* Exclusive creation: never replace an existing file or follow a symlink. */
static int save_png(int x,int y,int w,int h) {
    if (w<=0 || h<=0) return 0;
    size_t stride=(size_t)w*3, bytes=stride*(size_t)h;
    unsigned char *rgb=malloc(bytes);
    if (!rgb) {snprintf(status,sizeof(status),"Out of memory; Esc to cancel");return 0;}
    for (int j=0;j<h;j++) for (int i=0;i<w;i++) {
        unsigned long p=XGetPixel(shot,x+i,y+j);
        unsigned char *dst=rgb+(size_t)j*stride+(size_t)i*3;
        dst[0]=component(p,shot->red_mask); dst[1]=component(p,shot->green_mask); dst[2]=component(p,shot->blue_mask);
    }
    int fd=open(output,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
    if(fd<0){snprintf(status,sizeof(status),"Cannot create output: %s",strerror(errno));free(rgb);return 0;}
    FILE *fp=fdopen(fd,"wb");
    if(!fp){close(fd);unlink(output);free(rgb);return 0;}
    png_image im={0};im.version=PNG_IMAGE_VERSION;im.width=(png_uint_32)w;im.height=(png_uint_32)h;im.format=PNG_FORMAT_RGB;
    int ok=png_image_write_to_stdio(&im,fp,0,rgb,0,NULL);
    if (fflush(fp)!=0 || fsync(fd)!=0) ok=0;
    if (fclose(fp)!=0) ok=0;
    png_image_free(&im);free(rgb);
    if(!ok){unlink(output);snprintf(status,sizeof(status),"PNG write failed; Esc to cancel");return 0;}
    printf("Saved %dx%d PNG: %s\n",w,h,output);return 1;
}
static int choose_default_output(void) {
    const char *home=getenv("HOME");
    if(!home || home[0]!='/') return 0;
    time_t now=time(NULL); struct tm local;
    char stamp[32];
    if(!localtime_r(&now,&local) || !strftime(stamp,sizeof(stamp),"%Y%m%d-%H%M%S",&local)) return 0;
    int n=snprintf(default_output,sizeof(default_output),"%s/MayOS-Screenshot-%s-%ld.png",home,stamp,(long)getpid());
    if(n<0 || (size_t)n>=sizeof(default_output)) return 0;
    output=default_output;
    return 1;
}
int main(int argc,char **argv) {
    if(argc>2 || (argc==2 && !*argv[1])){fprintf(stderr,"Usage: %s [OUTPUT.png]\n",argv[0]);return 2;}
    if(argc==2) output=argv[1];
    else if(!choose_default_output()){fputs("Cannot determine screenshot save path\n",stderr);return 2;}
    d=XOpenDisplay(NULL);if(!d){fputs("Cannot open X11 display\n",stderr);return 1;}
    int screen=DefaultScreen(d);Window root=RootWindow(d,screen);
    sw=DisplayWidth(d,screen);sh=DisplayHeight(d,screen);
    if(sw<320||sh<200||(uint64_t)sw*sh>UINT64_C(8388608)||DefaultVisual(d,screen)->class!=TrueColor){fputs("Unsupported screen size or visual\n",stderr);XCloseDisplay(d);return 1;}
    shot=XGetImage(d,root,0,0,(unsigned)sw,(unsigned)sh,AllPlanes,ZPixmap);
    if(!shot){XCloseDisplay(d);return 1;}
    XSetWindowAttributes attr={0};attr.override_redirect=True;
    win=XCreateWindow(d,root,0,0,(unsigned)sw,(unsigned)sh,0,CopyFromParent,InputOutput,CopyFromParent,CWOverrideRedirect,&attr);
    gc=XCreateGC(d,win,0,NULL);XStoreName(d,win,"MayOS Screenshot");
    XClassHint hint={.res_name="mayos-screenshot",.res_class="MayOSScreenshot"};XSetClassHint(d,win,&hint);
    XSelectInput(d,win,ExposureMask|ButtonPressMask|ButtonReleaseMask|PointerMotionMask|KeyPressMask);
    XMapRaised(d,win);XSync(d,False);
    int pointer=XGrabPointer(d,win,False,ButtonPressMask|ButtonReleaseMask|PointerMotionMask,GrabModeAsync,GrabModeAsync,None,None,CurrentTime);
    int keyboard=XGrabKeyboard(d,win,False,GrabModeAsync,GrabModeAsync,CurrentTime);
    int result=1,done=0;
    if(pointer!=GrabSuccess||keyboard!=GrabSuccess){fputs("Could not acquire interactive selection\n",stderr);done=1;}
    while(!done){XEvent e;XNextEvent(d,&e);
        if(e.type==Expose&&e.xexpose.count==0)draw();
        else if(e.type==ButtonPress&&e.xbutton.button==Button1){x0=x1=bound(e.xbutton.x,sw);y0=y1=bound(e.xbutton.y,sh);dragging=1;selected=0;draw();}
        else if(e.type==MotionNotify&&dragging){x1=bound(e.xmotion.x,sw);y1=bound(e.xmotion.y,sh);draw();}
        else if(e.type==ButtonRelease&&e.xbutton.button==Button1&&dragging){x1=bound(e.xbutton.x,sw);y1=bound(e.xbutton.y,sh);dragging=0;selected=x0!=x1&&y0!=y1;draw();}
        else if(e.type==KeyPress){KeySym key=XLookupKeysym(&e.xkey,0);
            if(key==XK_Escape){result=0;done=1;}
            else if(key==XK_f||key==XK_F){x0=y0=0;x1=sw;y1=sh;selected=1;dragging=0;draw();}
            else if((key==XK_Return||key==XK_KP_Enter)&&selected&&!dragging){int x,y,w,h;box(&x,&y,&w,&h);if(save_png(x,y,w,h)){result=0;done=1;}else draw();}
        }
    }
    if(pointer==GrabSuccess)XUngrabPointer(d,CurrentTime);
    if(keyboard==GrabSuccess)XUngrabKeyboard(d,CurrentTime);
    XFreeGC(d,gc);XDestroyWindow(d,win);XDestroyImage(shot);XCloseDisplay(d);return result;
}
