#!/usr/bin/env python3
"""Embed the nine MayOS Classic installer/OOBE PNGs in the native desktop painter."""
from argparse import ArgumentParser
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
NAMES = "region keyboard display disk network account privacy appearance warning".split()
SIZE = 128

DRAW = r"""
/* Pixel positions and sizes are logical desktop coordinates.  Accumulate
 * premultiplied samples so transparent padding cannot dim small line art.
 * This header is included after pixels[], blend(), and the clip state. */
static void installer_icon(int x, int y, int icon, int side) {
    if ((unsigned)icon >= INSTALL_ICON_COUNT || side < 1 || side > INSTALL_ICON_SIZE) return;
    for (int j = 0; j < side; ++j) {
        int py = y+j;
        if ((unsigned)py >= H || (draw_clip_active && (py < draw_clip_top || py >= draw_clip_bottom))) continue;
        for (int i = 0; i < side; ++i) {
            int px = x+i;
            if ((unsigned)px >= W || (draw_clip_active && (px < draw_clip_left || px >= draw_clip_right))) continue;
            unsigned r=0, g=0, b=0, a=0;
            for (int v = 0; v < 6; ++v) {
                int sy=(j*12+v*2+1)*INSTALL_ICON_SIZE/(side*12);
                for (int u = 0; u < 6; ++u) {
                    int sx=(i*12+u*2+1)*INSTALL_ICON_SIZE/(side*12);
                    const unsigned char *p = installer_rgba[icon]+4*(sy*INSTALL_ICON_SIZE+sx);
                    r+=p[0]*p[3]; g+=p[1]*p[3]; b+=p[2]*p[3]; a+=p[3];
                }
            }
            if (a) {
                unsigned color=((r/a)<<16)|((g/a)<<8)|(b/a);
                pixels[py*W+px]=blend(pixels[py*W+px],color,a/36);
            }
        }
    }
}
"""


def generate(dest):
    dest.parent.mkdir(exist_ok=True, parents=True)
    with dest.open('w', encoding='ascii') as out:
        out.write('#pragma once\nenum {\n')
        for name in NAMES:
            out.write(f'    INSTALL_ICON_{name.upper()},\n')
        out.write(f'    INSTALL_ICON_COUNT, INSTALL_ICON_SIZE = {SIZE}\n}};\n')
        out.write('static const unsigned char installer_rgba[INSTALL_ICON_COUNT]'
                  '[INSTALL_ICON_SIZE*INSTALL_ICON_SIZE*4] = {\n')
        for name in NAMES:
            with Image.open(ROOT/'assets'/'installer'/f'{name}.png') as image:
                if image.mode != 'RGBA' or image.size != (SIZE, SIZE) or not image.getbbox():
                    raise ValueError(f'{name}: expected nonempty RGBA {SIZE}x{SIZE}')
                data = image.tobytes()
            out.write('    {\n')
            for start in range(0, len(data), 96):
                out.write('        ' + ','.join(map(str, data[start:start+96])) + ',\n')
            out.write('    },\n')
        out.write('};\n' + DRAW)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, nargs='?', default=ROOT/'build/installer_icons.h')
    generate(parser.parse_args().output)
