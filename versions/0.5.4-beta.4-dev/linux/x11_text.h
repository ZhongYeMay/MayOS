/* Composited UTF-8 labels for the standalone MayOS X11 tools. */
#include <X11/Xft/Xft.h>

typedef struct {
    XftDraw *target;
    XftFont *normal, *strong, *small;
} MayText;

static MayText text_open(Display *display, Window window) {
    int screen = DefaultScreen(display);
    return (MayText){
        .target = XftDrawCreate(display, window, DefaultVisual(display, screen), DefaultColormap(display, screen)),
        .normal = XftFontOpenName(display, screen, "sans:pixelsize=15"),
        .strong = XftFontOpenName(display, screen, "sans:bold:pixelsize=20"),
        .small = XftFontOpenName(display, screen, "sans:pixelsize=13"),
    };
}

static void text_close(Display *display, MayText *text) {
    if (text->target) XftDrawDestroy(text->target);
    if (text->normal) XftFontClose(display, text->normal);
    if (text->strong) XftFontClose(display, text->strong);
    if (text->small) XftFontClose(display, text->small);
}

static void text_paint(MayText *text, XftFont *font, int x, int y, int width,
                       const char *value, unsigned long pixel) {
    if (!text->target || !font || width <= 0) return;
    XftColor color = {.pixel = pixel, .color = {
        ((pixel >> 16) & 255) * 257, ((pixel >> 8) & 255) * 257, (pixel & 255) * 257, 65535
    }};
    XRectangle clip = {(short)x, (short)(y - font->ascent - 1),
                       (unsigned short)width, (unsigned short)(font->height + 3)};
    XftDrawSetClipRectangles(text->target, 0, 0, &clip, 1);
    XftDrawStringUtf8(text->target, &color, font, x, y, (const FcChar8 *)value, (int)strlen(value));
    XftDrawSetClip(text->target, NULL);
}
