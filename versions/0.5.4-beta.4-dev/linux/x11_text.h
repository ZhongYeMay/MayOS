/* Composited UTF-8 labels for the standalone MayOS X11 tools. */
#include <X11/Xft/Xft.h>
#include "../kernel/utf8.h"

#define APP_TEXT_NORMAL "pixelsize=14"
#define APP_TEXT_STRONG "bold:pixelsize=18"
#define APP_TEXT_SMALL "pixelsize=12"
#define APP_TEXT_CJK "Noto Sans CJK SC,WenQuanYi Micro Hei,Noto Sans CJK JP:"

typedef struct {
    XftDraw *target;
    XftFont *normal, *strong, *small, *title;
    XftFont *fallback[3];
    int attempted[3];
} MayText;

static MayText text_open(Display *display, Window window) {
    int screen = DefaultScreen(display);
    return (MayText){
        .target = XftDrawCreate(display, window, DefaultVisual(display, screen), DefaultColormap(display, screen)),
        .title = XftFontOpenName(display, screen, "sans:pixelsize=15"),
        .normal = XftFontOpenName(display, screen, "sans:" APP_TEXT_NORMAL),
        .strong = XftFontOpenName(display, screen, "sans:" APP_TEXT_STRONG),
        .small = XftFontOpenName(display, screen, "sans:" APP_TEXT_SMALL),
    };
}

static void text_close(Display *display, MayText *text) {
    if (text->target) XftDrawDestroy(text->target);
    if (text->title) XftFontClose(display, text->title);
    if (text->normal) XftFontClose(display, text->normal);
    if (text->strong) XftFontClose(display, text->strong);
    if (text->small) XftFontClose(display, text->small);
    for (int i = 0; i < 3; i++)
        if (text->fallback[i]) XftFontClose(display, text->fallback[i]);
}

/* Xft does not provide automatic fallback. Keep Latin text on the user's
 * normal face; pay for another face only when a label needs a missing glyph. */
static XftFont *text_face(MayText *text, Display *display, XftFont *base, FcChar32 cp) {
    if (cp < 128 || XftCharExists(display, base, cp)) return base;
    int index = base == text->small ? 2 : base == text->strong ? 1 : 0;
    static const char *const faces[] = {
        APP_TEXT_CJK APP_TEXT_NORMAL, APP_TEXT_CJK APP_TEXT_STRONG, APP_TEXT_CJK APP_TEXT_SMALL
    };
    if (!text->attempted[index]) {
        text->attempted[index] = 1;
        text->fallback[index] = XftFontOpenName(display, DefaultScreen(display), faces[index]);
    }
    XftFont *other = text->fallback[index];
    return other && XftCharExists(display, other, cp) ? other : base;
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
    Display *display = XftDrawDisplay(text->target);
    FcChar32 run[128];
    XftFont *face = NULL;
    int length = 0, right = x + width;
    while (*value) {
        FcChar32 cp = may_utf8_next(&value);
        XftFont *next = text_face(text, display, font, cp);
        if (length && (next != face || length == (int)(sizeof run / sizeof *run))) {
            XGlyphInfo size;
            XftDrawString32(text->target, &color, face, x, y, run, length);
            XftTextExtents32(display, face, run, length, &size);
            x += size.xOff;
            length = 0;
            if (x >= right) break;
        }
        face = next;
        run[length++] = cp;
    }
    if (length) XftDrawString32(text->target, &color, face, x, y, run, length);
    XftDrawSetClip(text->target, NULL);
}
