#pragma once

/* Sample four points inside the target pixel for clean small icons. */
static inline unsigned icon_mask_opacity(const unsigned char *mask, unsigned sw,
                                         unsigned sh, unsigned w, unsigned h,
                                         unsigned x, unsigned y) {
    unsigned left = (x * 4 + 1) * sw / (w * 4);
    unsigned right = (x * 4 + 3) * sw / (w * 4);
    unsigned top = (y * 4 + 1) * sh / (h * 4);
    unsigned bottom = (y * 4 + 3) * sh / (h * 4);
    return (mask[top * sw + left] + mask[top * sw + right] +
            mask[bottom * sw + left] + mask[bottom * sw + right] + 2) / 4;
}
