#ifndef MAYOS_CHROME_METRICS_H
#define MAYOS_CHROME_METRICS_H

/* Native X11 pixels. The embedded desktop converts these at the frame
 * boundary only. The Tk implementation mirrors them in mayos_ui.TitleBar. */
enum {
    CHROME_TITLE = 36,
    CHROME_CONTROL = 33,
    CHROME_CONTROL_TOP = (CHROME_TITLE - CHROME_CONTROL) / 2,
    CHROME_STEP = 36,
    CHROME_RIGHT = 14,
    CHROME_INSET = 16,
    CHROME_ICON = 20,
    CHROME_TEXT = CHROME_INSET + CHROME_ICON + 8,
    CHROME_RADIUS = 12,
    CHROME_HOVER_RADIUS = 8,
    CHROME_TOOL_TOP = CHROME_TITLE + 11
};

static inline int chrome_control_offset(int index) {
    return CHROME_RIGHT + CHROME_CONTROL + (2 - index) * CHROME_STEP;
}

#endif
