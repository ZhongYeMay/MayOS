#ifndef MAYOS_NATIVE_CLASSIC_PALETTE_H
#define MAYOS_NATIVE_CLASSIC_PALETTE_H
#include "../kernel/design_palette.h"
/* Map only existing semantic UI colors, never image content. All clients
 * use classic from process startup, even before the shell publishes hints. */
static inline unsigned native_classic_color(unsigned value,int hc) {
    if (!hc) return may_classic_color(value);
    switch(value) {
      case MAY_DARK_BACKGROUND:case MAY_DARK_PANEL:case MAY_DARK_SURFACE:return 0x000000;
      case MAY_DARK_INK:case MAY_DARK_MUTED:case MAY_DARK_LINE:return 0xffffff;
      case MAY_DARK_SELECTION:case MAY_DARK_ACTION:return 0xffff00;
      case MAY_DARK_ON_ACTION:return 0x000000;
      default:return value;
    }
}
#endif
