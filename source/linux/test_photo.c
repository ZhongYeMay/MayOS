#include "photo_image.h"
#include <assert.h>
#include <stdio.h>
int main(int argc, char **argv) {
    assert(argc == 9);
    PhotoImage im = {0};
    for (int i = 1; i <= 3; ++i) {
        assert(photo_load(argv[i], &im) == PHOTO_OK);
        assert(im.width == 16 && im.height == 12 && im.rgba[3] == 255);
        printf("PASS: %s\n", argv[i]);
    }
    unsigned char *previous = im.rgba;
    const PhotoResult expected[] = {PHOTO_FORMAT, PHOTO_LIMIT, PHOTO_LIMIT, PHOTO_IO, PHOTO_IO};
    for (int i = 4; i < argc; ++i) {
        assert(photo_load(argv[i], &im) == expected[i - 4]);
        assert(im.rgba == previous && im.width == 16 && im.height == 12);
        printf("PASS: rejection preserves prior image: %s\n", argv[i]);
    }
    photo_free(&im); assert(!im.rgba && !im.width && !im.height);
    return 0;
}
