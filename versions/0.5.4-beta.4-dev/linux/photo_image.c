#define _POSIX_C_SOURCE 200809L
#include "photo_image.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#include <png.h>
#include <jpeglib.h>
#include <webp/decode.h>

/* Bound both the compressed input and decoded RGBA allocation. */
enum { INPUT_LIMIT = 16 * 1024 * 1024, PIXEL_LIMIT = 4 * 1024 * 1024, SIDE_LIMIT = 8192 };
static PhotoResult allocate(PhotoImage *im, uint32_t w, uint32_t h) {
    if (!w || !h || w > SIDE_LIMIT || h > SIDE_LIMIT || w > PIXEL_LIMIT / h)
        return PHOTO_LIMIT;
    im->rgba = malloc((size_t)w * h * 4);
    if (!im->rgba) return PHOTO_MEMORY;
    im->width = w; im->height = h;
    return PHOTO_OK;
}
void photo_free(PhotoImage *im) {
    free(im->rgba); *im = (PhotoImage){0};
}
static PhotoResult decode_png(const unsigned char *p, size_t n, PhotoImage *im) {
    png_image image = {0}; image.version = PNG_IMAGE_VERSION;
    PhotoResult r = PHOTO_FORMAT;
    if (png_image_begin_read_from_memory(&image, p, n)) {
        r = allocate(im, image.width, image.height);
        if (r == PHOTO_OK) {
            image.format = PNG_FORMAT_RGBA;
            if (!png_image_finish_read(&image, NULL, im->rgba, 0, NULL)) r = PHOTO_FORMAT;
        }
    }
    png_image_free(&image);
    return r;
}
struct jpeg_state { struct jpeg_decompress_struct c; struct jpeg_error_mgr err; jmp_buf jump; };
static void jpeg_fail(j_common_ptr c) { struct jpeg_state *s = c->client_data; longjmp(s->jump, 1); }
static void jpeg_message(j_common_ptr c, int level) { if (level < 0) jpeg_fail(c); }
static PhotoResult decode_jpeg(const unsigned char *p, size_t n, PhotoImage *im) {
    struct jpeg_state *s = calloc(1, sizeof(*s));
    if (!s) return PHOTO_MEMORY;
    s->c.err = jpeg_std_error(&s->err); s->err.error_exit = jpeg_fail;
    s->err.emit_message = jpeg_message; s->c.client_data = s;
    if (setjmp(s->jump)) { jpeg_destroy_decompress(&s->c); free(s); return PHOTO_FORMAT; }
    jpeg_create_decompress(&s->c); jpeg_mem_src(&s->c, p, n);
    jpeg_read_header(&s->c, TRUE);
    PhotoResult r = allocate(im, s->c.image_width, s->c.image_height);
    if (r == PHOTO_OK) {
        s->c.out_color_space = JCS_RGB;
        jpeg_start_decompress(&s->c);
        JSAMPARRAY row = (*s->c.mem->alloc_sarray)((j_common_ptr)&s->c, JPOOL_IMAGE, im->width * 3, 1);
        while (s->c.output_scanline < s->c.output_height) {
            unsigned char *dst = im->rgba + (size_t)s->c.output_scanline * im->width * 4;
            if (jpeg_read_scanlines(&s->c, row, 1) != 1) jpeg_fail((j_common_ptr)&s->c);
            for (uint32_t x = 0; x < im->width; ++x) {
                memcpy(dst + x * 4, row[0] + x * 3, 3); dst[x * 4 + 3] = 255;
            }
        }
        jpeg_finish_decompress(&s->c);
    }
    jpeg_destroy_decompress(&s->c); free(s); return r;
}
static PhotoResult decode_webp(const unsigned char *p, size_t n, PhotoImage *im) {
    WebPBitstreamFeatures f;
    if (WebPGetFeatures(p, n, &f) != VP8_STATUS_OK || f.has_animation) return PHOTO_FORMAT;
    PhotoResult r = allocate(im, (uint32_t)f.width, (uint32_t)f.height);
    if (r == PHOTO_OK && !WebPDecodeRGBAInto(p, n, im->rgba, (size_t)im->width * im->height * 4, (int)im->width * 4))
        r = PHOTO_FORMAT;
    return r;
}
PhotoResult photo_load(const char *path, PhotoImage *out) {
    if (!path || !out) return PHOTO_IO;
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return PHOTO_IO;
    struct stat st;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode)) { close(fd); return PHOTO_IO; }
    if (st.st_size > INPUT_LIMIT) { close(fd); return PHOTO_LIMIT; }
    if (st.st_size <= 0) { close(fd); return PHOTO_FORMAT; }
    size_t n = (size_t)st.st_size;
    unsigned char *p = malloc(n);
    if (!p) { close(fd); return PHOTO_MEMORY; }
    FILE *file = fdopen(fd, "rb");
    if (!file) { close(fd); free(p); return PHOTO_IO; }
    size_t got = fread(p, 1, n, file);
    int extra = fgetc(file), failed = ferror(file);
    fclose(file);
    PhotoImage im = {0}; PhotoResult r = PHOTO_FORMAT;
    if (got != n || extra != EOF || failed) r = PHOTO_IO;
    else if (n >= 8 && !png_sig_cmp(p, 0, 8)) r = decode_png(p, n, &im);
    else if (n >= 2 && p[0] == 0xff && p[1] == 0xd8) r = decode_jpeg(p, n, &im);
    else if (n >= 12 && !memcmp(p, "RIFF", 4) && !memcmp(p + 8, "WEBP", 4)) r = decode_webp(p, n, &im);
    free(p);
    if (r == PHOTO_OK) { photo_free(out); *out = im; } else photo_free(&im);
    return r;
}
