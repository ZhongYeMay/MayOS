/* Explicit Notes actions only. ICCCM CLIPBOARD, never PRIMARY.
 * Paste accepts a bounded, single UTF8_STRING (or legacy Latin-1 STRING);
 * no INCR, rich text, file transfer, background cache, or clipboard manager. */
#ifndef MAYOS_NOTES_CLIPBOARD_H
#define MAYOS_NOTES_CLIPBOARD_H

enum { MAY_NOTES_CLIP_TIMEOUT_MS = 750 };

typedef struct {
    Display *display;
    Window window, requestor, source;
    Atom selection, utf8, targets, timestamp, payload, requested;
    Time claim, when;
    uint64_t deadline;
    int owned_size;
    unsigned char owned[FILE_CAP];
} MayXNotesClipboard;

typedef void (*MayNotesClipReply)(enum MayNotesClipResult, const char *, int);

/* Strict UTF-8: the editor stores length-delimited text, not commands or NUL.
 * Keep tabs and original CR/LF bytes. Reject the entire payload on failure. */
static int may_notes_clip_text(const unsigned char *p, int size) {
    if (!p || size <= 0 || size >= FILE_CAP) return 0;
    for (int at = 0; at < size;) {
        unsigned cp = p[at++], lead = cp, next = 0, minimum = 0;
        if (lead >= 0xc2 && lead <= 0xdf) next = 1, cp &= 31, minimum = 0x80;
        else if (lead >= 0xe0 && lead <= 0xef) next = 2, cp &= 15, minimum = 0x800;
        else if (lead >= 0xf0 && lead <= 0xf4) next = 3, cp &= 7, minimum = 0x10000;
        else if (lead >= 0x80) return 0;
        if (next > (unsigned)(size - at)) return 0;
        for (; next; --next) {
            unsigned byte = p[at++];
            if ((byte & 0xc0) != 0x80) return 0;
            cp = (cp << 6) | (byte & 0x3f);
        }
        if (cp < minimum || cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff) ||
            (cp < 0x20 && cp != '\t' && cp != '\n' && cp != '\r') ||
            (cp >= 0x7f && cp <= 0x9f)) return 0;
    }
    return 1;
}

/* Called only on already-validated UTF-8. Legacy clients get exact Latin-1
 * if representable, not replacement '?' characters in somebody's document. */
static int may_notes_clip_to_latin(const unsigned char *utf8, int size, unsigned char *latin) {
    int out = 0;
    for (int i = 0; i < size; i++) {
        unsigned ch = utf8[i];
        if (ch >= 0x80) {
            if (ch != 0xc2 && ch != 0xc3) return 0;
            ch = ((ch & 31) << 6) | (utf8[++i] & 63);
        }
        latin[out++] = ch;
    }
    return out;
}

static int may_notes_clip_time_before(Time a, Time b) {
    /* X server timestamps are 32-bit even on LP64. */
    return (uint32_t)(a - b) > UINT32_MAX / 2;
}

static void may_notes_clip_init(MayXNotesClipboard *c, Display *display, Window window) {
    c->display = display;
    c->window = window;
    c->selection = XInternAtom(display, "CLIPBOARD", False);
    c->utf8 = XInternAtom(display, "UTF8_STRING", False);
    c->targets = XInternAtom(display, "TARGETS", False);
    c->timestamp = XInternAtom(display, "TIMESTAMP", False);
    c->payload = XInternAtom(display, "_MAYOS_NOTES_PASTE", False);
}

static void may_notes_clip_cancel(MayXNotesClipboard *c) {
    if (!c->requestor) return;
    /* Every explicit paste gets its own unmapped requestor. Late replies
     * cannot append to a new paste or survive an edit, close or focus move. */
    XDestroyWindow(c->display, c->requestor);
    c->requestor = c->source = None;
    c->requested = None;
    c->when = CurrentTime;
    c->deadline = 0;
    XFlush(c->display);
}

static int may_notes_clip_copy(MayXNotesClipboard *c, Time when, const char *text, int size) {
    if (when == CurrentTime || (c->owned_size && may_notes_clip_time_before(when, c->claim)) ||
        !may_notes_clip_text((const unsigned char *)text, size)) return 0;
    XSetSelectionOwner(c->display, c->selection, c->window, when);
    if (XGetSelectionOwner(c->display, c->selection) != c->window) return 0;
    /* On cut, the GUI deletes only after X confirms that Notes owns it. */
    memset(c->owned, 0, sizeof(c->owned));
    memcpy(c->owned, text, size);
    c->owned_size = size;
    c->claim = when;
    return 1;
}

static void may_notes_clip_convert(MayXNotesClipboard *c, Atom type) {
    c->requested = type;
    XConvertSelection(c->display, c->selection, type, c->payload, c->requestor, c->when);
    XFlush(c->display);
}

static void may_notes_clip_paste(MayXNotesClipboard *c, Time when, uint64_t now, MayNotesClipReply reply) {
    may_notes_clip_cancel(c);
    if (when == CurrentTime) {
        reply(MAY_NOTES_CLIP_UNAVAILABLE, NULL, 0);
        return;
    }
    Window source = XGetSelectionOwner(c->display, c->selection);
    if (!source) {
        reply(MAY_NOTES_CLIP_EMPTY, NULL, 0);
        return;
    }
    c->requestor = XCreateWindow(c->display, c->window, 0, 0, 1, 1, 0, 0,
                                 InputOnly, CopyFromParent, 0, NULL);
    if (!c->requestor) {
        reply(MAY_NOTES_CLIP_UNAVAILABLE, NULL, 0);
        return;
    }
    c->source = source;
    c->when = when;
    c->deadline = now + MAY_NOTES_CLIP_TIMEOUT_MS;
    may_notes_clip_convert(c, c->utf8);
}

static int may_notes_clip_expire(MayXNotesClipboard *c, uint64_t now, MayNotesClipReply reply) {
    if (!c->requestor || now < c->deadline) return 0;
    may_notes_clip_cancel(c);
    reply(MAY_NOTES_CLIP_TIMEOUT, NULL, 0);
    return 1;
}

static void may_notes_clip_serve(MayXNotesClipboard *c, const XSelectionRequestEvent *q) {
    XEvent answer = {0};
    answer.xselection = (XSelectionEvent){.type = SelectionNotify, .display = c->display,
        .requestor = q->requestor, .selection = q->selection, .target = q->target,
        .property = None, .time = q->time};
    if (c->owned_size && (q->time == CurrentTime ||
        !may_notes_clip_time_before(q->time, c->claim)) &&
        XGetSelectionOwner(c->display, c->selection) == c->window) {
        Atom property = q->property ? q->property : q->target;
        unsigned char latin[FILE_CAP];
        int count = 0;
        if (q->target == XA_STRING || q->target == c->targets)
            count = may_notes_clip_to_latin(c->owned, c->owned_size, latin);
        if (q->target == c->targets) {
            Atom kinds[] = {c->targets, c->timestamp, c->utf8, XA_STRING};
            XChangeProperty(c->display, q->requestor, property, XA_ATOM, 32, PropModeReplace,
                            (const unsigned char *)kinds, count ? 4 : 3);
            answer.xselection.property = property;
        } else if (q->target == c->timestamp) {
            unsigned long stamp = c->claim;
            XChangeProperty(c->display, q->requestor, property, XA_INTEGER, 32, PropModeReplace,
                            (const unsigned char *)&stamp, 1);
            answer.xselection.property = property;
        } else if (q->target == c->utf8 || (q->target == XA_STRING && count)) {
            const unsigned char *content = q->target == c->utf8 ? c->owned : latin;
            XChangeProperty(c->display, q->requestor, property, q->target, 8, PropModeReplace,
                            content, q->target == c->utf8 ? c->owned_size : count);
            answer.xselection.property = property;
        }
    }
    XSendEvent(c->display, q->requestor, False, NoEventMask, &answer);
    XFlush(c->display);
}

static int may_notes_clip_event(MayXNotesClipboard *c, XEvent *event, uint64_t now,
                                MayNotesClipReply reply) {
    switch (event->type) {
    case SelectionRequest:
        if (event->xselectionrequest.owner != c->window ||
            event->xselectionrequest.selection != c->selection) return 0;
        if (!event->xselectionrequest.send_event) may_notes_clip_serve(c, &event->xselectionrequest);
        return 1;
    case SelectionClear:
        if (event->xselectionclear.window != c->window ||
            event->xselectionclear.selection != c->selection) return 0;
        if (!event->xselectionclear.send_event &&
            !may_notes_clip_time_before(event->xselectionclear.time, c->claim) &&
            XGetSelectionOwner(c->display, c->selection) != c->window) {
            c->owned_size = 0;
            memset(c->owned, 0, sizeof(c->owned));
        }
        return 1;
    case SelectionNotify:
        break;
    default:
        return 0;
    }
    const XSelectionEvent *q = &event->xselection;
    if (!c->requestor || q->requestor != c->requestor || q->selection != c->selection ||
        q->time != c->when || q->target != c->requested ||
        (q->property != None && q->property != c->payload)) return 0;
    if (may_notes_clip_expire(c, now, reply)) return 1;
    if (XGetSelectionOwner(c->display, c->selection) != c->source) {
        may_notes_clip_cancel(c);
        reply(MAY_NOTES_CLIP_UNAVAILABLE, NULL, 0);
        return 1;
    }
    if (!q->property && c->requested == c->utf8) {
        /* The same requestor and deadline, but stale UTF8 replies no longer match. */
        may_notes_clip_convert(c, XA_STRING);
        return 1;
    }
    unsigned char *raw = NULL;
    unsigned char text[FILE_CAP];
    Atom type = None;
    int format = 0, size = 0;
    unsigned long count = 0, remaining = 0;
    enum MayNotesClipResult result = MAY_NOTES_CLIP_UNSUPPORTED;
    if (q->property && XGetWindowProperty(c->display, c->requestor, c->payload, 0,
        (FILE_CAP + 3) / 4, True, c->requested, &type, &format, &count, &remaining, &raw) == Success) {
        if (type == c->requested && format == 8 && (remaining || count >= FILE_CAP)) {
            result = MAY_NOTES_CLIP_TOO_LARGE;
        } else if (type == c->requested && format == 8 && raw && count) {
            if (type == c->utf8) {
                memcpy(text, raw, count);
                size = (int)count;
            } else {
                for (unsigned long i = 0; i < count; ++i) {
                    unsigned ch = raw[i];
                    if (size + (ch < 0x80 ? 1 : 2) >= FILE_CAP) {
                        result = MAY_NOTES_CLIP_TOO_LARGE;
                        break;
                    }
                    if (ch < 0x80) text[size++] = ch;
                    else {
                        text[size++] = 0xc0 | (ch >> 6);
                        text[size++] = 0x80 | (ch & 63);
                    }
                }
            }
            if (result != MAY_NOTES_CLIP_TOO_LARGE && may_notes_clip_text(text, size)) {
                text[size] = 0;
                result = MAY_NOTES_CLIP_TEXT;
            }
        } else if (type == c->requested && format == 8 && !count) {
            result = MAY_NOTES_CLIP_EMPTY;
        }
    }
    if (raw) XFree(raw);
    if (result == MAY_NOTES_CLIP_TEXT && XGetSelectionOwner(c->display, c->selection) != c->source)
        result = MAY_NOTES_CLIP_UNAVAILABLE;
    may_notes_clip_cancel(c);
    reply(result, result == MAY_NOTES_CLIP_TEXT ? (const char *)text : NULL,
          result == MAY_NOTES_CLIP_TEXT ? size : 0);
    return 1;
}
#endif

