#define _POSIX_C_SOURCE 200809L
#include "photo_image.h"
#include <X11/Xlib.h>
#include <X11/Xatom.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <dirent.h>
#include <locale.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

#include "x11_text.h"

#define PATH_CAP 4096
#define TOOLBAR (chrome_toolbar() + 34)
#define TOOL_STEP 59
#define TOOL_X 22
#define FOOTER 30
static Display *d;
static Window win;
static GC gc;
static MayText typography;
static XIM im;
static XIC ic;
static Atom clipboard, utf8, paste_property;
static XImage *preview;
static int preview_dirty = 1;
static int pan_x, pan_y, panning, mouse_x, mouse_y;
enum PhotoAction { OPEN, PREVIOUS, NEXT, ZOOM_OUT, ZOOM_IN, FIT, ROTATE, ACTION_COUNT };
static const char *const captions[] = {"Open", "Previous", "Next", "−", "+", "Fit", "Rotate"};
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
    text_paint(&typography, typography.normal, x, y, width - x - 10, s, color);
}
#include "app_chrome.h"
static void title(void) {
    char s[160]; snprintf(s,sizeof(s),"MayOS Photos | %u x %u | %d%% | %d deg",photo.width,photo.height,zoom,rotation*90);
    XStoreName(d,win,s);
}
static int load(const char *name) {
    if (!name || !*name || strlen(name) >= sizeof(path)) {
        snprintf(status, sizeof(status), "Enter a valid local image path.");
        return 0;
    }
    PhotoResult r=photo_load(name,&photo);
    if(r!=PHOTO_OK) {
        const char *errors[]={"","Cannot open file","Invalid or unsupported image","Image exceeds memory limit","Not enough memory"};
        snprintf(status,sizeof(status),"%s",errors[r]); return 0;
    }
    snprintf(path, sizeof(path), "%s", name);
    rotation = pan_x = pan_y = 0;
    zoom = 100;
    preview_dirty = 1;
    snprintf(status,sizeof(status),"%u x %u  |  Arrow keys: browse  |  Drag: pan",photo.width,photo.height);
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
static int clamp(int value, int low, int high) {
    return value < low ? low : value > high ? high : value;
}

static void render_preview(void) {
    if (preview) {
        XDestroyImage(preview);
        preview = NULL;
    }
    preview_dirty = 0;
    if (!photo.rgba) return;

    int available_width = clamp(width - 26, 1, 1600);
    int available_height = clamp(height - TOOLBAR - FOOTER - 12, 1, 1000);
    int source_width = (int)(rotation % 2 ? photo.height : photo.width);
    int source_height = (int)(rotation % 2 ? photo.width : photo.height);
    double scale = (double)available_width / source_width;
    if ((double)available_height / source_height < scale)
        scale = (double)available_height / source_height;
    scale *= zoom / 100.0;
    int image_width = clamp((int)(source_width * scale), 1, 6400);
    int image_height = clamp((int)(source_height * scale), 1, 4000);
    int view_width = clamp(image_width, 1, available_width);
    int view_height = clamp(image_height, 1, available_height);
    int midpoint_x = (image_width - view_width) / 2;
    int midpoint_y = (image_height - view_height) / 2;
    pan_x = clamp(pan_x, -midpoint_x, image_width - view_width - midpoint_x);
    pan_y = clamp(pan_y, -midpoint_y, image_height - view_height - midpoint_y);
    int origin_x = midpoint_x + pan_x, origin_y = midpoint_y + pan_y;

    XImage *image = XCreateImage(d, visual, (unsigned)depth, ZPixmap, 0, NULL,
                                 (unsigned)view_width, (unsigned)view_height, 32, 0);
    if (!image) return;
    image->data = calloc((size_t)image->bytes_per_line, (size_t)view_height);
    if (!image->data) {
        XDestroyImage(image);
        return;
    }

    for (int y = 0; y < view_height; y++) {
        int sy = (y + origin_y) * source_height / image_height;
        for (int x = 0; x < view_width; x++) {
            int sx = (x + origin_x) * source_width / image_width;
            int ix = sx, iy = sy;
            switch (rotation) {
            case 1: ix = sy; iy = (int)photo.height - 1 - sx; break;
            case 2: ix = (int)photo.width - 1 - sx; iy = (int)photo.height - 1 - sy; break;
            case 3: ix = (int)photo.width - 1 - sy; iy = sx; break;
            }
            const unsigned char *pixel = photo.rgba + ((size_t)iy * photo.width + (unsigned)ix) * 4;
            unsigned alpha = pixel[3], shade = ((x / 12 + y / 12) % 2) ? 72 : 48;
            XPutPixel(image, x, y, rgb((pixel[0] * alpha + shade * (255 - alpha)) / 255,
                                      (pixel[1] * alpha + shade * (255 - alpha)) / 255,
                                      (pixel[2] * alpha + shade * (255 - alpha)) / 255));
        }
    }
    preview = image;
}

static void clipped_label(int x, int y, const char *text, unsigned long ink) {
    text_paint(&typography, typography.normal, x, y, width - x - 18, text, ink);
}

static void draw(void) {
    panel=from_hex(MAY_DARK_PANEL);fg=from_hex(MAY_DARK_INK);muted=from_hex(MAY_DARK_MUTED);
    bg=from_hex(MAY_DARK_BACKGROUND);button=from_hex(MAY_DARK_SURFACE);

    unsigned actions = MAY_BIT(MAY_CMD_OPEN);
    if (photo.rgba) {
        actions |= MAY_BIT(MAY_CMD_PREVIOUS) | MAY_BIT(MAY_CMD_NEXT) |
                   MAY_BIT(MAY_CMD_FIT) | MAY_BIT(MAY_CMD_ROTATE);
        if (zoom < 400) actions |= MAY_BIT(MAY_CMD_ZOOM_IN);
        if (zoom > 25) actions |= MAY_BIT(MAY_CMD_ZOOM_OUT);
    }
    chrome_menu(editing ? 0 : actions);
    chrome_draw(LINUX_ICON_PHOTOS, "Photos");
    rounded(12, TOOLBAR, width - 24, height - TOOLBAR - FOOTER, 12, bg);
    for (int i = 0; i < ACTION_COUNT; i++) {
        unsigned fill = i == OPEN ? MAY_DARK_ACTION : MAY_DARK_SURFACE;
        unsigned ink = i == OPEN ? MAY_DARK_ON_ACTION : photo.rgba ? MAY_DARK_INK : MAY_DARK_MUTED;
        rounded(TOOL_X + i * TOOL_STEP, chrome_toolbar(), TOOL_STEP - 4, 27, 8, from_hex(fill));
        text_paint(&typography, typography.small, TOOL_X + 4 + i * TOOL_STEP, chrome_toolbar() + 18, TOOL_STEP - 8, captions[i], from_hex(ink));
    }
    if (width > 620) {
        char detail[64];
        snprintf(detail, sizeof(detail), "%d%%  |  %d deg", zoom, rotation * 90);
        rounded(width - 137, chrome_toolbar(), 115, 27, 8, button);
        text_paint(&typography, typography.small, width - 126, chrome_toolbar() + 18, 100, detail, muted);
    }
    if (preview_dirty) render_preview();
    if (preview) {
        XPutImage(d, win, gc, preview, 0, 0, (width - preview->width) / 2,
                  TOOLBAR + (height - TOOLBAR - FOOTER - preview->height) / 2,
                  (unsigned)preview->width, (unsigned)preview->height);
    } else if (!photo.rgba) {
        chrome_mask(30, TOOLBAR + 26, 46, LINUX_ICON_PHOTOS, MAY_DARK_BACKGROUND, MAY_DARK_MUTED);
        text_paint(&typography, typography.strong, 92, TOOLBAR + 47, width - 120, "Open a photo", fg);
        label(92, TOOLBAR + 72, "JPG, PNG or WebP  ·  Ctrl+O", muted);
    } else label(26, TOOLBAR + 36, "Unable to draw the image.", muted);
    fill(24, height - 28, width - 48, 1, from_hex(MAY_DARK_LINE));
    if (photo.rgba && !editing) {
        const char *name = strrchr(path, '/');
        text_paint(&typography, typography.small, 24, height - 10, (width - 48) / 2,
                   name ? name + 1 : path, fg);
        text_paint(&typography, typography.small, width / 2, height - 10, width / 2 - 24, status, muted);
    } else clipped_label(24, height - 10, status, muted);
    if (editing) {
        rounded(24, TOOLBAR + 12, width - 48, 75, 12, panel);
        label(38, TOOLBAR + 37, "Local path   •   Enter: open   •   Esc: cancel", fg);
        clipped_label(38, TOOLBAR + 64, entry[0] ? entry : "Paste or type a file path", entry[0] ? fg : muted);
    }
    XFlush(d);
}

static void action(enum PhotoAction action) {
    if (action != OPEN && !photo.rgba) return;
    switch (action) {
    case OPEN:
        editing = 1;
        entry[0] = 0;
        break;
    case PREVIOUS: browse(-1); break;
    case NEXT: browse(1); break;
    case ZOOM_OUT: zoom = clamp(zoom - 25, 25, 400); preview_dirty = 1; break;
    case ZOOM_IN: zoom = clamp(zoom + 25, 25, 400); preview_dirty = 1; break;
    case FIT:
        zoom = 100;
        pan_x = pan_y = 0;
        preview_dirty = 1;
        break;
    case ROTATE:
        rotation = (rotation + 1) % 4;
        pan_x = pan_y = 0;
        preview_dirty = 1;
        break;
    case ACTION_COUNT: break;
    }
    title();
}

static void paste_path(const XSelectionEvent *event) {
    if (!editing || event->property != paste_property) return;
    Atom type;
    int format;
    unsigned long count, remaining;
    unsigned char *data = NULL;
    if (XGetWindowProperty(d, win, paste_property, 0, PATH_CAP / 4, True, utf8,
                           &type, &format, &count, &remaining, &data) == Success &&
        type == utf8 && format == 8 && !remaining && count < sizeof(entry)) {
        size_t length = 0;
        while (length < count && data[length] >= 32 && data[length] != 127) length++;
        memcpy(entry, data, length);
        entry[length] = 0;
    }
    if (data) XFree(data);
    XDeleteProperty(d, win, paste_property);
}

static void key_press(XKeyEvent *event) {
    KeySym key = NoSymbol;
    char bytes[128];
    Status status_code = 0;
    int count = ic ? Xutf8LookupString(ic, event, bytes, sizeof(bytes), &key, &status_code) :
                     XLookupString(event, bytes, sizeof(bytes), &key, NULL);
    if (editing) {
        size_t length = strlen(entry);
        if (key == XK_Escape) editing = 0;
        else if (key == XK_Return || key == XK_KP_Enter) {
            if (load(entry)) editing = 0;
        } else if ((key == XK_v || key == XK_V) && (event->state & ControlMask)) {
            XConvertSelection(d, clipboard, utf8, paste_property, win, event->time);
        } else if (key == XK_BackSpace && length) {
            do { length--; } while (length && ((unsigned char)entry[length] & 0xc0) == 0x80);
            entry[length] = 0;
        } else if (count > 0 && status_code != XBufferOverflow &&
                   length + (size_t)count < sizeof(entry) && (unsigned char)bytes[0] >= 32) {
            memcpy(entry + length, bytes, (size_t)count);
            entry[length + count] = 0;
        }
        return;
    }
    switch (key) {
    case XK_Escape: running = 0; break;
    case XK_o: if (event->state & ControlMask) action(OPEN); break;
    case XK_Left: action(PREVIOUS); break;
    case XK_Right: action(NEXT); break;
    case XK_minus: action(ZOOM_OUT); break;
    case XK_plus: case XK_equal: action(ZOOM_IN); break;
    case XK_0: action(FIT); break;
    case XK_r: action(ROTATE); break;
    }
}

static void mouse_press(XButtonEvent *event) {
    if (chrome_click(event)) return;
    int x = event->x, y = event->y;
    if (event->button == Button1 && y >= chrome_toolbar() && y < chrome_toolbar() + 27 &&
        x >= TOOL_X && x < TOOL_X + ACTION_COUNT * TOOL_STEP && (x - TOOL_X) % TOOL_STEP < TOOL_STEP - 4)
        action((enum PhotoAction)((x - TOOL_X) / TOOL_STEP));
    else if (editing) return;
    else if (event->button == Button4) action(ZOOM_IN);
    else if (event->button == Button5) action(ZOOM_OUT);
    else if (event->button == Button1 && photo.rgba && zoom > 100 &&
             y >= TOOLBAR && y < height - FOOTER) {
        panning = 1;
        mouse_x = x;
        mouse_y = y;
    }
}

static int handle_event(XEvent *event) {
    switch (event->type) {
    case Expose: return event->xexpose.count == 0;
    case ConfigureNotify:
        if (width != event->xconfigure.width || height != event->xconfigure.height) {
            width = event->xconfigure.width;
            height = event->xconfigure.height;
            preview_dirty = 1;
            chrome_shape();
        }
        break;
    case PropertyNotify:
        if (chrome_frame_event(&event->xproperty)) { preview_dirty=1; break; }
        if (event->xproperty.atom != chrome_state) return 0;
        chrome_update_state();
        break;
    case MotionNotify:
        if (chrome_drag(&event->xmotion)) return 0;
        if (panning) {
            pan_x -= event->xmotion.x - mouse_x;
            pan_y -= event->xmotion.y - mouse_y;
            mouse_x = event->xmotion.x;
            mouse_y = event->xmotion.y;
            preview_dirty = 1;
        } else {
            int hover = chrome_hit(event->xmotion.x, event->xmotion.y);
            if (hover == chrome_hover) return 0;
            chrome_hover = hover;
        }
        break;
    case LeaveNotify:
        if (chrome_hover == -1) return 0;
        chrome_hover = -1;
        break;
    case FocusIn: case FocusOut:
        chrome_focused = event->type == FocusIn;
        if (ic && chrome_focused) XSetICFocus(ic);
        if (ic && !chrome_focused) XUnsetICFocus(ic);
        if (!chrome_focused) {
            panning = 0;
            chrome_cancel();
        }
        break;
    case ClientMessage:
        switch (chrome_command(&event->xclient)) {
        case MAY_CMD_OPEN: action(OPEN); break;
        case MAY_CMD_PREVIOUS: action(PREVIOUS); break;
        case MAY_CMD_NEXT: action(NEXT); break;
        case MAY_CMD_ZOOM_IN: action(ZOOM_IN); break;
        case MAY_CMD_ZOOM_OUT: action(ZOOM_OUT); break;
        case MAY_CMD_FIT: action(FIT); break;
        case MAY_CMD_ROTATE: action(ROTATE); break;
        case MAY_CMD_CLOSE: running = 0; break;
        default: return 0;
        }
        break;
    case ButtonPress: mouse_press(&event->xbutton); break;
    case ButtonRelease:
        chrome_release(&event->xbutton);
        if (event->xbutton.button == Button1) panning = 0;
        return 0;
    case KeyPress: key_press(&event->xkey); break;
    case SelectionNotify: paste_path(&event->xselection); break;
    default: return 0;
    }
    return 1;
}

int main(int argc, char **argv) {
    if (argc > 2) {
        fprintf(stderr, "Usage: %s [local-image]\n", argv[0]);
        return 2;
    }
    setlocale(LC_CTYPE, "");
    XSetLocaleModifiers("");
    d = XOpenDisplay(NULL);
    if (!d) {
        fputs("Cannot open X11 display\n", stderr);
        return 1;
    }
    int screen = DefaultScreen(d);
    visual = DefaultVisual(d, screen);
    depth = DefaultDepth(d, screen);
    if (visual->class != TrueColor) {
        XCloseDisplay(d);
        return 1;
    }
    bg = from_hex(MAY_DARK_BACKGROUND);
    panel = from_hex(MAY_DARK_PANEL);
    button = from_hex(MAY_DARK_SURFACE);
    fg = from_hex(MAY_DARK_INK);
    muted = from_hex(MAY_DARK_MUTED);
    win = XCreateSimpleWindow(d, RootWindow(d, screen), 20, 20, (unsigned)width, (unsigned)height, 0, 0, bg);
    XClassHint class_hint = {.res_name = "mayos-photos", .res_class = "MayOSPhotos"};
    XSetClassHint(d, win, &class_hint);
    chrome_init(LINUX_ICON_PHOTOS);
    gc = XCreateGC(d, win, 0, NULL);
    typography = text_open(d, win);
    im = XOpenIM(d, NULL, NULL, NULL);
    if (im) ic = XCreateIC(im, XNInputStyle, XIMPreeditNothing | XIMStatusNothing,
                          XNClientWindow, win, XNFocusWindow, win, NULL);
    clipboard = XInternAtom(d, "CLIPBOARD", False);
    utf8 = XInternAtom(d, "UTF8_STRING", False);
    paste_property = XInternAtom(d, "_MAYOS_PHOTO_PATH", False);
    XSizeHints hints = {.flags = PMinSize, .min_width = 500, .min_height = 240};
    chrome_place(&hints);
    XSelectInput(d, win, ExposureMask | StructureNotifyMask | KeyPressMask | ButtonPressMask |
                        ButtonReleaseMask | FocusChangeMask | PointerMotionMask | LeaveWindowMask |
                        PropertyChangeMask);
    if (argc == 2) load(argv[1]);
    title();
    XMapWindow(d, win);
    while (running) {
        XEvent event;
        XNextEvent(d, &event);
        if (!XFilterEvent(&event, win) && handle_event(&event) && running) draw();
    }
    if (preview) XDestroyImage(preview);
    photo_free(&photo);
    if (ic) XDestroyIC(ic);
    if (im) XCloseIM(im);
    text_close(d, &typography);
    XFreeGC(d, gc);
    XDestroyWindow(d, win);
    XCloseDisplay(d);
    return 0;
}
