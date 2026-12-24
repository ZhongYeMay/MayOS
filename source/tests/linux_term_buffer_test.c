#include "../linux/installed/linux_term_buffer.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static MayTermBuffer stream;
static void feed(const char *in) {
    may_term_feed(&stream, (const unsigned char *)in, strlen(in));
}
static void check(unsigned row, const char *expected) {
    char text[MAY_TERM_COLS * 4 + 1];
    may_term_row(&stream, row, text);
    assert(!strcmp(text, expected));
}
int main(void) {
    may_term_reset(&stream, 10);
    feed("abc\b \b!\rX\n");
    check(0, "Xb!");
    feed("A\033[31mB\033]52;clipboard;ignored");
    feed("\aC\033Pignored\033\\D\n");
    check(1, "ABCD");
    feed("E\344");
    feed("\270");
    feed("\255\n");
    check(2, "E\344\270\255");
    feed("\360\200\200\200!");
    check(3, "?!");
    may_term_reset(&stream, 5);
    feed("abcdef\r#\nnext");
    check(0, "abcde");
    check(1, "#");
    check(2, "next");
    may_term_scroll(&stream, 500);
    assert(stream.scroll == 2);
    feed("\nnew");
    assert(stream.scroll == 3);
    may_term_scroll(&stream, -200);
    assert(stream.scroll == 0);
    for (int i = 0; i < MAY_TERM_LINES + 23; ++i) feed("\nmark");
    assert(stream.count == MAY_TERM_LINES);
    check(0, "mark");
    check(MAY_TERM_LINES - 1, "mark");
    puts("PASS: bounded transcript, UTF-8, wrapping, scrollback, and no escape side effects");
}
