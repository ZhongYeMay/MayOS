#ifndef MAYOS_PHOTO_IMAGE_H
#define MAYOS_PHOTO_IMAGE_H
#include <stdint.h>
typedef struct { uint32_t width, height; unsigned char *rgba; } PhotoImage;
typedef enum { PHOTO_OK, PHOTO_IO, PHOTO_FORMAT, PHOTO_LIMIT, PHOTO_MEMORY } PhotoResult;
/* Initialize out to zero. On failure preserve the existing image. */
PhotoResult photo_load(const char *path, PhotoImage *out);
void photo_free(PhotoImage *image);
#endif
