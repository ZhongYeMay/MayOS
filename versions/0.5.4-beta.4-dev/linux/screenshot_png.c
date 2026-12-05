#include "screenshot_png.h"

#include <X11/Xutil.h>
#include <png.h>
#include <stdlib.h>

static unsigned char component(unsigned long pixel, unsigned long mask) {
    if (!mask) return 0;
    pixel &= mask;
    while (!(mask & 1)) {
        mask >>= 1;
        pixel >>= 1;
    }
    return (unsigned char)((pixel * 255 + mask / 2) / mask);
}

int capture_write_png(FILE *file, XImage *image, CaptureRect rect) {
    if (rect.width <= 0 || rect.height <= 0 || rect.x < 0 || rect.y < 0 ||
        rect.width > image->width - rect.x || rect.height > image->height - rect.y)
        return 0;
    unsigned char *row = malloc((size_t)rect.width * 3);
    if (!row) return 0;
    png_structp png = png_create_write_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL);
    png_infop info = png ? png_create_info_struct(png) : NULL;
    int success = 0;
    if (info && !setjmp(png_jmpbuf(png))) {
        png_init_io(png, file);
        png_set_IHDR(png, info, (png_uint_32)rect.width, (png_uint_32)rect.height, 8,
                     PNG_COLOR_TYPE_RGB, PNG_INTERLACE_NONE, PNG_COMPRESSION_TYPE_DEFAULT,
                     PNG_FILTER_TYPE_DEFAULT);
        png_write_info(png, info);
        for (int y = 0; y < rect.height; y++) {
            for (int x = 0; x < rect.width; x++) {
                unsigned long pixel = XGetPixel(image, rect.x + x, rect.y + y);
                row[x * 3] = component(pixel, image->red_mask);
                row[x * 3 + 1] = component(pixel, image->green_mask);
                row[x * 3 + 2] = component(pixel, image->blue_mask);
            }
            png_write_row(png, row);
        }
        png_write_end(png, info);
        success = 1;
    }
    if (png) png_destroy_write_struct(&png, &info);
    free(row);
    return success;
}
