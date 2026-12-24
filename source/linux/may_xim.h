/*
 * MayOS X11 text client. Route only explicit text fields to the input method.
 * Window shortcuts and the optional embedded F3 engine remain independent.
 */
#ifndef MAYOS_XIM_H
#define MAYOS_XIM_H
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <locale.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    XIM im;
    XIC ic;
    int active, x, y;
    XFontSet fonts;
    long mask;
    int spot;
} MayXim;

static inline void may_xim_forget(XIM im, XPointer client, XPointer call) {
    (void)im; (void)call;
    MayXim *m = (MayXim *)client;
    m->im = NULL;
    m->ic = NULL;
    m->active = 0;
}

static inline void may_xim_open(MayXim *m, Display *d, Window win) {
    if (!setlocale(LC_CTYPE, "")) setlocale(LC_CTYPE, "C.UTF-8");
    if (!XSupportsLocale() || !XSetLocaleModifiers("")) return;
    m->im = XOpenIM(d, NULL, NULL, NULL);
    if (!m->im) return;
    XIMCallback destroyed = {(XPointer)m, may_xim_forget};
    XSetIMValues(m->im, XNDestroyCallback, &destroyed, NULL);
    XIMStyles *styles = NULL;
    XGetIMValues(m->im, XNQueryInputStyle, &styles, NULL);
    int position = 0;
    if (styles) {
        for (int i = 0; i < styles->count_styles; ++i)
            if (styles->supported_styles[i] == (XIMPreeditPosition|XIMStatusNothing))
                position = 1;
        XFree(styles);
    }
    if (position) {
        char **missing = NULL, *def = NULL;
        int n = 0;
        m->fonts = XCreateFontSet(d, "fixed", &missing, &n, &def);
        if (missing) XFreeStringList(missing);
        XPoint point = {1,1};
        XVaNestedList attr = m->fonts ?
            XVaCreateNestedList(0, XNSpotLocation, &point, XNFontSet, m->fonts, NULL) :
            XVaCreateNestedList(0, XNSpotLocation, &point, NULL);
        if (attr) {
            m->ic = XCreateIC(m->im, XNInputStyle, XIMPreeditPosition|XIMStatusNothing,
                              XNClientWindow, win, XNFocusWindow, win, XNPreeditAttributes, attr, NULL);
            XFree(attr);
            m->spot = !!m->ic;
        }
    }
    if (!m->ic) m->ic = XCreateIC(m->im, XNInputStyle, XIMPreeditNothing|XIMStatusNothing,
                                   XNClientWindow, win, XNFocusWindow, win, NULL);
    if (m->ic) {
        XGetICValues(m->ic, XNFilterEvents, &m->mask, NULL);
        XUnsetICFocus(m->ic);
    }
}

static inline void may_xim_close(MayXim *m, Display *d) {
    if (m->ic) XDestroyIC(m->ic);
    if (m->im) XCloseIM(m->im);
    if (m->fonts) XFreeFontSet(d,m->fonts);
    *m = (MayXim){0};
}

/* A logical focus change may occur without any X focus change. Drop the
 * old preedit instead of inserting it into a different field or a password. */
static inline void may_xim_focus(MayXim *m, int field, int x, int y) {
    if (!m->ic) return;
    if (m->active && m->active != field) {
        m->active = 0;
        char *stale = Xutf8ResetIC(m->ic);
        if (stale) XFree(stale);
        if (m->ic) XUnsetICFocus(m->ic);
        m->x = m->y = -1;
    }
    if (!field || !m->ic) return;
    if (!m->active) {
        XSetICFocus(m->ic);
        if (!m->ic) return;
        m->active = field;
    }
    if (!m->spot || (m->x == x && m->y == y)) return;
    XPoint point = {(short)x,(short)y};
    XVaNestedList attr = XVaCreateNestedList(0,XNSpotLocation,&point,NULL);
    if (attr) {
        XSetICValues(m->ic,XNPreeditAttributes,attr,NULL);
        XFree(attr);
    }
    m->x = x;
    m->y = y;
}

static inline int may_xim_filtered(MayXim *m, Window win, XEvent *ev) {
    if ((ev->type == KeyPress || ev->type == KeyRelease) &&
        (ev->xkey.window != win || !m->active)) return 0;
    return XFilterEvent(ev,None);
}
#endif
