#ifndef MAYOS_SCREENSHOT_PNG_H
#define MAYOS_SCREENSHOT_PNG_H

#include <X11/Xlib.h>
#include <stdio.h>

typedef struct { int x, y, width, height; } CaptureRect;

int capture_write_png(FILE *file, XImage *image, CaptureRect rect);

#endif
