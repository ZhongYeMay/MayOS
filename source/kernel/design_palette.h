#ifndef MAYOS_DESIGN_PALETTE_H
#define MAYOS_DESIGN_PALETTE_H

/* Values shared by the desktop, startup, installer and first-run setup. */
#define MAY_DARK_BACKGROUND 0x050506
#define MAY_DARK_PANEL 0x101013
#define MAY_DARK_SURFACE 0x18181b
#define MAY_DARK_INK 0xf5f5f6
#define MAY_DARK_MUTED 0xa8a8b0
#define MAY_DARK_LINE 0x35353c
#define MAY_DARK_SELECTION 0x29292e
#define MAY_DARK_ACTION 0xececef
#define MAY_DARK_ON_ACTION 0x151519

/* Mandatory installed MayOS classic workspace. Keep original user colors
 * and wallpapers independent; semantic error/success/media pixels never map. */
#define MAY_CLASSIC_BACKGROUND 0xffffff
#define MAY_CLASSIC_PANEL 0xd4d0c8
#define MAY_CLASSIC_SURFACE 0xe4e0d8
#define MAY_CLASSIC_INK 0x141414
#define MAY_CLASSIC_MUTED 0x444444
#define MAY_CLASSIC_LINE 0x808080
#define MAY_CLASSIC_SELECTION 0x0a246a
#define MAY_CLASSIC_ACTION 0x0a246a
#define MAY_CLASSIC_ON_ACTION 0xffffff
#define MAY_CLASSIC_HIGHLIGHT 0xffffff
#define MAY_CLASSIC_SIDEBAR 0xd4d0c8
#define MAY_CLASSIC_ON_SELECTION 0xffffff
#define MAY_CLASSIC_CAPTION_START 0x0a246a
#define MAY_CLASSIC_CAPTION_END 0xa6caf0
#define MAY_CLASSIC_INACTIVE_START 0x808080
#define MAY_CLASSIC_INACTIVE_END 0xc0c0c0
#define MAY_CLASSIC_SHADOW 0x404040
#define MAY_CLASSIC_BEVEL_LIGHT 0xe9e6df
#define MAY_CLASSIC_HC_ACTION 0xffff00
static inline unsigned may_classic_color(unsigned value) {
    switch(value) {
      case MAY_DARK_BACKGROUND:return MAY_CLASSIC_BACKGROUND;
      case MAY_DARK_PANEL:return MAY_CLASSIC_PANEL;
      case MAY_DARK_SURFACE:return MAY_CLASSIC_SURFACE;
      case MAY_DARK_INK:return MAY_CLASSIC_INK;
      case MAY_DARK_MUTED:return MAY_CLASSIC_MUTED;
      case MAY_DARK_LINE:return MAY_CLASSIC_LINE;
      case MAY_DARK_SELECTION:return MAY_CLASSIC_SELECTION;
      case MAY_DARK_ACTION:return MAY_CLASSIC_ACTION;
      case MAY_DARK_ON_ACTION:return MAY_CLASSIC_ON_ACTION;
      default:return value;
    }
}
/* Miku / Aqua Splash: sampled from the supplied reference swatch. */
#define MAY_MIKU_AQUA 0x88ced1
#define MAY_MIKU_LIGHT_ACCENT 0x28676c
#define MAY_MIKU_DARK_SELECTION 0x23464b
#define MAY_MIKU_LIGHT_SELECTION 0xd2eff0

#endif
