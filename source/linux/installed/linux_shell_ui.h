/* Included by gui.c after its native desktop draw helpers. */
#include "linux_pty.h"
#include "linux_term_buffer.h"
#include <sys/wait.h>

#define LINUX_TERM_TOP 49
#define LINUX_TERM_ROW APP_PX(21)
#define LINUX_TERM_EDGE 18
#define LINUX_TERM_MODE_Y 7

static MayLinuxPty linux_pty = MAY_LINUX_PTY_INIT;
static MayTermBuffer linux_term;
static int linux_term_view, linux_term_failed, linux_term_full, linux_term_showed_exit;
static unsigned linux_term_rows, linux_term_cols;

int gui_native_terminal_front(void) {
    return focus == 2 && windows[2].open && !windows[2].min && !start_open &&
           active_menu < 0 && !top_panel && !context_open && !modal && !egg_open && !display_trial_deadline;
}

int gui_native_shell_front(void) {
    return gui_native_terminal_front() && linux_term_view;
}

static void linux_shell_geometry(const Window *w, unsigned *rows, unsigned *cols) {
    int r = (w->h - APP_ORIGIN - LINUX_TERM_TOP - 36) / LINUX_TERM_ROW;
    int c = (w->w - 2 * LINUX_TERM_EDGE - 6) / APP_CELL;
    *rows = r < 3 ? 3u : (unsigned)r;
    *cols = c < 10 ? 10u : c > MAY_TERM_COLS ? MAY_TERM_COLS : (unsigned)c;
}

static void linux_shell_open(void) {
    linux_term_view = 1;
    if (linux_pty.pid > 0 || linux_pty.fd >= 0) return;
    Window w = client_window(2);
    linux_shell_geometry(&w, &linux_term_rows, &linux_term_cols);
    may_term_reset(&linux_term, linux_term_cols);
    linux_term_full = linux_term_showed_exit = 0;
    linux_term_failed = may_linux_pty_start(&linux_pty, linux_term_rows, linux_term_cols) < 0;
    if (!linux_term_failed) serial("MayOS: native Linux shell requested\n");
}

static void linux_shell_close(void) {
    linux_term_view = 0;
    if (linux_pty.pid > 0 || linux_pty.fd >= 0) may_linux_pty_close(&linux_pty);
}

static void linux_shell_output(void *context, const unsigned char *data, size_t len) {
    (void)context;
    may_term_feed(&linux_term, data, len);
    if (linux_term_view && windows[2].open && !windows[2].min) dirty = 1;
}

static void linux_shell_tick(void) {
    if (linux_pty.fd >= 0 && windows[2].open && !windows[2].min) {
        Window w = client_window(2);
        unsigned rows, cols;
        linux_shell_geometry(&w, &rows, &cols);
        if ((rows != linux_term_rows || cols != linux_term_cols) &&
            may_linux_pty_resize(&linux_pty, rows, cols) == 0) {
            linux_term_rows = rows;
            linux_term_cols = linux_term.cols = cols;
            if (linux_term_view) dirty = 1;
        }
    }
    if (linux_pty.fd >= 0 || linux_pty.pid > 0)
        may_linux_pty_pump(&linux_pty, linux_shell_output, NULL);
    if (linux_pty.exited && !linux_term_showed_exit) {
        linux_term_showed_exit = 1;
        if (linux_term_view && windows[2].open) dirty = 1;
        serial("MayOS: native Linux shell exited\n");
    }
}

static int linux_shell_click(const Window *w) {
    int x = w->x + LINUX_TERM_EDGE;
    int y = w->y + APP_ORIGIN + LINUX_TERM_MODE_Y;
    if (inside(mx, my, x, y, 143, 33)) {
        linux_term_view = 0;
        return 1;
    }
    if (inside(mx, my, x + 155, y, 145, 33)) {
        linux_shell_open();
        return 1;
    }
    return 0;
}

static int linux_shell_key(int key) {
    if (key == MAYOS_KEY_TERM_SWITCH) {
        if (linux_term_view) linux_term_view = 0;
        else linux_shell_open();
        return 1;
    }
    if (!linux_term_view) return 0;
    if (key == MAYOS_KEY_TERM_PREV || key == MAYOS_KEY_TERM_NEXT ||
        key == 0x101 || key == 0x102) {
        int step = key == 0x101 || key == 0x102 ? 3 : (int)linux_term_rows;
        may_term_scroll(&linux_term, key == MAYOS_KEY_TERM_PREV || key == 0x101 ? step : -step);
        return 1;
    }
    unsigned char input;
    if (key > MAYOS_KEY_TERM_CTRL && key <= MAYOS_KEY_TERM_CTRL + 26)
        input = (unsigned char)(key - MAYOS_KEY_TERM_CTRL);
    else if (key == '\b') input = 127;
    else if (key == '\n' || key == '\t' || (key >= 32 && key < 127)) input = (unsigned char)key;
    else return 1;
    if (linux_pty.fd >= 0 && !linux_pty.exited) {
        linux_term.scroll = 0;
        linux_term_full = may_linux_pty_send(&linux_pty, &input, 1) != 1;
    }
    return 1;
}

static void linux_shell_tabs(const Window *w) {
    int x = w->x + LINUX_TERM_EDGE;
    int y = w->y + APP_ORIGIN + LINUX_TERM_MODE_Y;
    /* Notebook tabs share the pre-existing Linux PTY/MayShell hit targets:
     * only the active tab opens into the recessed console. */
    classic_rule(x,y+31,w->w-2*LINUX_TERM_EDGE);
    for(int k=0;k<2;k++){
        int active=(linux_term_view!=0)==k;
        int xx=x+(k?155:0),ww=k?145:143,dy=active?0:3;
        ui_bevel(xx,y+dy,ww,32-dy,panel,0);
        if(active){
            rect(xx+2,y+29,ww-4,4,panel);
            /* A solid inner keyline is the native "current default" cue.
             * Leave the text layout and clickable bounds unchanged. */
            int old_height=COMPACT_CONTENT?APP_PX(30):30;
            rect(xx+3,y+3,ww-6,1,accent);
            rect(xx+3,y+old_height-4,ww-6,1,accent);
        }
        text(xx+12,y+4,k?"Linux Shell":pointer_label("MayOS 命令","MayOS commands"),ink);
    }
    if (linux_term_view) {
        char grid[24];
        snprintf(grid, sizeof grid, "%u x %u", linux_term_cols, linux_term_rows);
        text(x + 317, y + 8, grid, muted);
    }
}

static void linux_shell_draw(const Window *w) {
    int x = w->x + LINUX_TERM_EDGE;
    int y = w->y + APP_ORIGIN + LINUX_TERM_TOP;
    unsigned rows, cols;
    linux_shell_geometry(w, &rows, &cols);
    /* Empty PTY output must still expose its real start/error/exit status. */
    unsigned bottom = !linux_term.count ? 0u : linux_term.count > linux_term.scroll ? linux_term.count - linux_term.scroll : 1u;
    unsigned begin = bottom > rows ? bottom - rows : 0;
    char row[MAY_TERM_COLS * 4 + 1];
    for (unsigned i = begin; i < bottom; ++i) {
        may_term_row(&linux_term, i, row);
        text(x,y+(int)(i-begin)*LINUX_TERM_ROW,row,classic_ui()?0xe8e8e8:ink);
    }
    if (bottom>begin && linux_pty.fd >= 0 && !linux_pty.exited && gui_native_shell_front() &&
        !linux_term.scroll && ticks % 100 < 55 && linux_term.col < cols)
        rect(x + (int)linux_term.col * APP_CELL, y + (int)(bottom - begin - 1) * LINUX_TERM_ROW + 2,
             APP_PX(7),APP_PX(15),classic_ui()?(high_contrast?0xffff00:0xffffff):accent);
    int footer = w->y + w->h - 29;
    ui_bevel(w->x+5,footer-1,w->w-10,26,panel,1);
    char status[80];const char *message;
    if (linux_term_failed) {
        message=pointer_label("Linux Shell 未能启动", "Linux Shell could not start");
    } else if (linux_pty.exited) {
        const char *s = pointer_label("已结束。点 Linux Shell 重开。", "Exited. Click Linux Shell to restart.");
        if (linux_pty.status >= 0 && WIFEXITED(linux_pty.status)) {
            snprintf(status, sizeof status, "%s: %d",
                     pointer_label("退出码", "Exit code"), WEXITSTATUS(linux_pty.status));
            s = status;
        } else if (linux_pty.status >= 0 && WIFSIGNALED(linux_pty.status)) {
            snprintf(status, sizeof status, "%s: %d",
                     pointer_label("信号结束", "Exited by signal"), WTERMSIG(linux_pty.status));
            s = status;
        }
        message=s;
    } else if (linux_term_full) {
        message=pointer_label("输入暂满","Input queue full");
    } else {
        message=pointer_label("普通用户 · 不提权","User shell, no elevation");
    }
    const char *keys = pointer_label("Ctrl+C 中断  ·  PgUp/Dn 回看  ·  F6 切换",
                                     "Ctrl+C interrupt  /  PgUp/Dn scroll  /  F6 switch");
    text(x,footer+6,message,muted);
    if(text_width(message)+text_width(keys)+12<=w->w-2*LINUX_TERM_EDGE)
        text(w->x+w->w-LINUX_TERM_EDGE-text_width(keys),footer+6,keys,muted);
}
