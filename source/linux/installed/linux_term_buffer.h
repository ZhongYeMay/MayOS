#ifndef MAYOS_LINUX_TERM_BUFFER_H
#define MAYOS_LINUX_TERM_BUFFER_H

#include <stdint.h>
#include <stddef.h>

/* A bounded TERM=dumb transcript, not a VT emulation. Never execute,
 * copy, hyperlink, or interpret control strings from a process. */
#define MAY_TERM_COLS 192
#define MAY_TERM_LINES 240
#define MAY_TERM_WIDE UINT32_MAX

typedef struct {
    uint32_t cell[MAY_TERM_LINES][MAY_TERM_COLS];
    unsigned length[MAY_TERM_LINES];
    unsigned first, count, col, cols, scroll;
    unsigned esc, continuation;
    uint32_t rune, minimum;
} MayTermBuffer;

static inline unsigned may_term_width(uint32_t cp) {
    /* Match MayOS's bitmap font cell metrics, not a full Unicode width table. */
    return cp < 0x250 || cp == 0x2019 ? 1u : 2u;
}

static inline void may_term_reset(MayTermBuffer *b, unsigned cols) {
    b->first = b->col = b->scroll = b->esc = b->continuation = 0;
    b->count = 1;
    b->length[0] = 0;
    b->cols = cols < 4 ? 4 : cols > MAY_TERM_COLS ? MAY_TERM_COLS : cols;
}

static inline unsigned may_term_slot(const MayTermBuffer *b, unsigned row) {
    return (b->first + row) % MAY_TERM_LINES;
}

static inline void may_term_line(MayTermBuffer *b) {
    if (b->count == MAY_TERM_LINES) b->first = (b->first + 1) % MAY_TERM_LINES;
    else ++b->count;
    b->length[may_term_slot(b, b->count - 1)] = 0;
    b->col = 0;
    if (b->scroll && b->scroll < b->count - 1) ++b->scroll;
}

static inline void may_term_clear_cell(MayTermBuffer *b, unsigned row, unsigned col) {
    if (col >= b->length[row]) return;
    if (b->cell[row][col] == MAY_TERM_WIDE && col)
        b->cell[row][col - 1] = ' ';
    if (col + 1 < b->length[row] && b->cell[row][col + 1] == MAY_TERM_WIDE)
        b->cell[row][col + 1] = ' ';
    b->cell[row][col] = ' ';
}

static inline void may_term_print(MayTermBuffer *b, uint32_t cp) {
    if (cp < 32 || (cp >= 0x7f && cp <= 0x9f) || (cp >= 0x202a && cp <= 0x202e) ||
        (cp >= 0x2066 && cp <= 0x2069)) return;
    unsigned width = may_term_width(cp);
    if (b->col + width > b->cols) may_term_line(b);
    unsigned row = may_term_slot(b, b->count - 1);
    unsigned at = b->col;
    for (unsigned i = b->length[row]; i < at; ++i) b->cell[row][i] = ' ';
    if (width == 2) may_term_clear_cell(b, row, at + 1);
    may_term_clear_cell(b, row, at);
    b->cell[row][at] = cp;
    if (width == 2) b->cell[row][at + 1] = MAY_TERM_WIDE;
    b->col += width;
    if (b->length[row] < b->col) b->length[row] = b->col;
}

static inline void may_term_byte(MayTermBuffer *b, unsigned char byte) {
    /* States: ESC, CSI, discarded OSC/DCS/SOS/PM/APC, and string ESC. */
    if (b->esc) {
        if (b->esc == 1) {
            if (byte == '[') b->esc = 2;
            else if (byte == ']' || byte == 'P' || byte == 'X' ||
                     byte == '^' || byte == '_') b->esc = 3;
            else if (byte != 27) b->esc = 0;
        } else if (b->esc == 2) {
            if (byte >= 0x40 && byte <= 0x7e) b->esc = 0;
            else if (byte == 27) b->esc = 1;
        } else if (byte == 7 || (b->esc == 4 && byte == '\\')) b->esc = 0;
        else b->esc = byte == 27 ? 4 : 3;
        if (byte == '\n' || byte == '\r') {
            /* Recover from an unfinished sequence at a line boundary. */
            b->esc = 0;
            if (byte == '\n') may_term_line(b);
            else b->col = 0;
        }
        return;
    }
    if (b->continuation) {
        if ((byte & 0xc0) == 0x80) {
            b->rune = (b->rune << 6) | (byte & 0x3f);
            if (--b->continuation) return;
            uint32_t cp = b->rune;
            if (cp < b->minimum || (cp >= 0xd800 && cp <= 0xdfff) || cp > 0x10ffff) cp = '?';
            may_term_print(b, cp);
            return;
        }
        b->continuation = 0;
        may_term_print(b, '?');
    }
    if (byte == '\n') may_term_line(b);
    else if (byte == '\r') b->col = 0;
    else if (byte == '\b') {
        if (b->col) --b->col;
    } else if (byte == '\t') {
        unsigned spaces = 8 - b->col % 8;
        while (spaces--) may_term_print(b, ' ');
    } else if (byte == 27) b->esc = 1;
    else if (byte < 128) may_term_print(b, byte);
    else if (byte >= 0xc2 && byte <= 0xdf) {
        b->continuation = 1; b->rune = byte & 0x1f; b->minimum = 0x80;
    } else if (byte >= 0xe0 && byte <= 0xef) {
        b->continuation = 2; b->rune = byte & 0x0f; b->minimum = 0x800;
    } else if (byte >= 0xf0 && byte <= 0xf4) {
        b->continuation = 3; b->rune = byte & 7; b->minimum = 0x10000;
    } else may_term_print(b, '?');
}

static inline void may_term_feed(MayTermBuffer *b, const unsigned char *in, size_t len) {
    for (size_t i = 0; i < len; ++i) may_term_byte(b, in[i]);
}

static inline void may_term_scroll(MayTermBuffer *b, int rows) {
    if (!b->count) return;
    int desired = (int)b->scroll + rows;
    b->scroll = desired < 0 ? 0 : (unsigned)desired >= b->count ? b->count - 1 : (unsigned)desired;
}

static inline void may_term_row(const MayTermBuffer *b, unsigned row, char out[MAY_TERM_COLS * 4 + 1]) {
    unsigned idx = may_term_slot(b, row), n = 0;
    for (unsigned x = 0; x < b->length[idx] && x < b->cols; ++x) {
        uint32_t cp = b->cell[idx][x];
        if (cp == MAY_TERM_WIDE) continue;
        if (x + may_term_width(cp) > b->cols) break;
        if (cp < 128) out[n++] = (char)cp;
        else if (cp < 0x800) {
            out[n++] = (char)(0xc0 | (cp >> 6));
            out[n++] = (char)(0x80 | (cp & 63));
        } else if (cp < 0x10000) {
            out[n++] = (char)(0xe0 | (cp >> 12));
            out[n++] = (char)(0x80 | ((cp >> 6) & 63));
            out[n++] = (char)(0x80 | (cp & 63));
        } else {
            out[n++] = (char)(0xf0 | (cp >> 18));
            out[n++] = (char)(0x80 | ((cp >> 12) & 63));
            out[n++] = (char)(0x80 | ((cp >> 6) & 63));
            out[n++] = (char)(0x80 | (cp & 63));
        }
    }
    out[n] = 0;
}
#endif
