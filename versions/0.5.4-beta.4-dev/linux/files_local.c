#define _GNU_SOURCE
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <ftw.h>
#include <limits.h>
#include <locale.h>
#include <spawn.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "x11_text.h"

enum { SIDE = 182, TOP = 164, ROW = 36, LIMIT = 12000 };
enum Edit { VIEW, FIND, ADDRESS, FOLDER, RENAME };
enum Clipboard { NO_CLIP, COPY, CUT };
typedef struct {
    char name[256];
    mode_t mode;
    off_t bytes;
    time_t modified;
} Entry;
static Entry entries[LIMIT];
static size_t count;
static int visible[LIMIT], visible_count, selected = -1, scroll, hidden, limited;
static enum Edit edit;
static enum Clipboard clipboard;
static char home[PATH_MAX], current[PATH_MAX], previous[PATH_MAX], copied[PATH_MAX];
static char query[256], input[PATH_MAX], status[256];
static int running = 1, width = 1020, height = 610, last_row = -1;
static Time last_click;
static Display *d;
static Window win;
static GC gc;
static XIC input_context;
static MayText typography;
static unsigned long panel, fg, muted;
static pid_t operation;
static int open_menu;

extern char **environ;

static unsigned long rgb(unsigned r, unsigned g, unsigned b) { return r << 16 | g << 8 | b; }

static void fill(int x, int y, int w, int h, unsigned long color) {
    if (w <= 0 || h <= 0) return;
    XSetForeground(d, gc, color);
    XFillRectangle(d, win, gc, x, y, (unsigned)w, (unsigned)h);
}

static void label(int x, int y, const char *value, unsigned long color) {
    text_paint(&typography, typography.normal, x, y, width - x - 12, value, color);
}
#include "app_chrome.h"

static void note(const char *message) { snprintf(status, sizeof status, "%s", message); }

static int join(char path[PATH_MAX], const char *directory, const char *name) {
    int n = snprintf(path, PATH_MAX, "%s%s%s", directory, !strcmp(directory, "/") ? "" : "/", name);
    return n >= 0 && n < PATH_MAX;
}

static void filter(void) {
    visible_count = scroll = 0;
    last_row = selected = -1;
    for (size_t i = 0; i < count; i++)
        if ((!query[0] || strcasestr(entries[i].name, query)))
            visible[visible_count++] = (int)i;
}

static int compare_entries(const void *a, const void *b) {
    const Entry *left = a, *right = b;
    int same_kind = S_ISDIR(left->mode) == S_ISDIR(right->mode);
    return same_kind ? strcasecmp(left->name, right->name) : S_ISDIR(left->mode) ? -1 : 1;
}

static int load_directory(const char *directory) {
    DIR *dir = opendir(directory);
    if (!dir) {
        note(strerror(errno));
        return 0;
    }
    count = 0;
    limited = 0;
    struct dirent *item;
    while ((item = readdir(dir))) {
        const char *name = item->d_name;
        if (!strcmp(name, ".") || !strcmp(name, "..") || (!hidden && name[0] == '.')) continue;
        if (count == LIMIT) {
            limited = 1;
            break;
        }
        struct stat info;
        if (strlen(name) >= sizeof(entries[count].name) ||
            fstatat(dirfd(dir), name, &info, AT_SYMLINK_NOFOLLOW)) continue;
        Entry *entry = &entries[count++];
        strcpy(entry->name, name);
        entry->mode = info.st_mode;
        entry->modified = info.st_mtime;
        entry->bytes = info.st_size;
    }
    closedir(dir);
    qsort(entries, count, sizeof *entries, compare_entries);
    filter();
    return 1;
}

static void navigate(const char *path) {
    char target[PATH_MAX];
    if (!realpath(path, target)) {
        note(strerror(errno));
        return;
    }
    if (!load_directory(target)) return;
    if (strcmp(current, target)) strcpy(previous, current);
    strcpy(current, target);
    query[0] = 0;
    filter();
    edit = VIEW;
    note("");
}

static void up(void) {
    char parent[PATH_MAX];
    strcpy(parent, current);
    char *slash = strrchr(parent, '/');
    if (!slash) return;
    slash[slash == parent ? 1 : 0] = 0;
    navigate(parent);
}

static Entry *marked(void) {
    return selected >= 0 && selected < visible_count ? &entries[visible[selected]] : NULL;
}

static int spawn(char *const *args, pid_t *pid) {
    int error = posix_spawnp(pid, args[0], NULL, NULL, args, environ);
    if (error) note(strerror(error));
    return !error;
}

static int global_action_busy(void) {
    if (!operation) return 0;
    note("A file operation is in progress.");
    return 1;
}

static const char *const open_labels[] = {"Default application", "MayOS Photos", "Archive Manager", "MayOS Paint"};

enum { OPEN_MENU_WIDTH = 195 };

static int open_menu_left(void) {
    int right_aligned = width - OPEN_MENU_WIDTH - 8;
    return right_aligned < SIDE + 525 ? right_aligned : SIDE + 525;
}

static int open_choice_count(void) {
    return access("/usr/lib/mayos/apps/mayos_paint.py", X_OK) == 0 ? 4 : 3;
}

static void open_marked(int application) {
    Entry *entry = marked();
    char path[PATH_MAX];
    if (!entry || !join(path, current, entry->name)) return;
    struct stat info;
    if (stat(path, &info)) {
        note(strerror(errno));
        return;
    }
    if (S_ISDIR(info.st_mode)) {
        navigate(path);
    } else if (S_ISREG(info.st_mode)) {
        if (global_action_busy()) return;
        char *programs[] = {"xdg-open", "mayos-photos", "mayos-archive", "/usr/lib/mayos/apps/mayos_paint.py"};
        char *args[] = {programs[application], path, NULL};
        pid_t child;
        if (spawn(args, &child)) note("Opening…");
    }
}

static int valid_name(const char *name) {
    return *name && strlen(name) <= NAME_MAX && !strchr(name, '/') &&
           strcmp(name, ".") && strcmp(name, "..");
}

static void begin_edit(enum Edit action) {
    Entry *entry = marked();
    if (action == RENAME && !entry) return;
    edit = action;
    note("");
    input[0] = 0;
    if (action == ADDRESS) strcpy(input, current);
    if (action == FIND) strcpy(input, query);
    if (action == RENAME) strcpy(input, entry->name);
}

static void complete_edit(void) {
    if (edit == ADDRESS) {
        char path[PATH_MAX];
        if (input[0] == '/' || join(path, current, input)) navigate(input[0] == '/' ? input : path);
        return;
    }
    if (edit == FIND) {
        edit = VIEW;
        return;
    }
    char path[PATH_MAX];
    if (!valid_name(input) || !join(path, current, input)) {
        note("Enter a single valid name.");
        return;
    }
    if (edit == FOLDER) {
        if (mkdir(path, 0755)) {
            note(strerror(errno));
            return;
        }
        note("Folder created.");
    } else if (edit == RENAME) {
        char from[PATH_MAX];
        Entry *entry = marked();
        if (!entry || !join(from, current, entry->name)) return;
        if (strcmp(from, path) && renameat2(AT_FDCWD, from, AT_FDCWD, path, RENAME_NOREPLACE)) {
            note(strerror(errno));
            return;
        }
        note("Renamed.");
    }
    edit = VIEW;
    load_directory(current);
}

static void remember(enum Clipboard action) {
    Entry *entry = marked();
    if (entry && join(copied, current, entry->name)) {
        clipboard = action;
        note(action == CUT ? "Cut. Open a folder and press Ctrl+V." : "Copied. Open a folder and press Ctrl+V.");
    }
}

static int remove_staging(const char *path, const struct stat *info, int flag, struct FTW *state) {
    (void)info;
    (void)flag;
    (void)state;
    return remove(path);
}

static int copy_item(const char *source, const char *target) {
    char stage[PATH_MAX], payload[PATH_MAX];
    const char *slash = strrchr(target, '/');
    int prefix = (int)(slash - target + 1);
    int length = snprintf(stage, sizeof stage, "%.*s.mayos-copy-XXXXXX", prefix, target);
    if (length < 0 || length >= PATH_MAX || !mkdtemp(stage)) return 0;
    int ok = 0;
    if (join(payload, stage, "item")) {
        char *args[] = {"cp", "-aT", "--", (char *)source, payload, NULL};
        pid_t child;
        if (!posix_spawnp(&child, "cp", NULL, NULL, args, environ)) {
            int code;
            pid_t result;
            do { result = waitpid(child, &code, 0); } while (result < 0 && errno == EINTR);
            if (result == child && WIFEXITED(code) && !WEXITSTATUS(code))
                ok = !renameat2(AT_FDCWD, payload, AT_FDCWD, target, RENAME_NOREPLACE);
        }
    }
    nftw(stage, remove_staging, 16, FTW_DEPTH | FTW_PHYS);
    return ok;
}

static void paste(void) {
    if (!clipboard || global_action_busy()) return;
    char target[PATH_MAX];
    if (!join(target, current, strrchr(copied, '/') + 1)) return;
    struct stat info;
    if (!lstat(target, &info)) {
        note("A file with that name already exists.");
        return;
    }
    if (clipboard == CUT) {
        if (renameat2(AT_FDCWD, copied, AT_FDCWD, target, RENAME_NOREPLACE)) {
            note(errno == EXDEV ? "Use Copy to transfer files between disks." : strerror(errno));
            return;
        }
        clipboard = NO_CLIP;
        load_directory(current);
        note("Moved.");
        return;
    }
    size_t length = strlen(copied);
    if (!strncmp(current, copied, length) && (current[length] == '/' || !current[length])) {
        note("Choose a folder outside the item being copied.");
        return;
    }
    pid_t child = fork();
    if (!child) {
        close(ConnectionNumber(d));
        _exit(copy_item(copied, target) ? 0 : 1);
    }
    if (child < 0) note(strerror(errno));
    else {
        operation = child;
        note("Copying…");
    }
}

static void trash(void) {
    Entry *entry = marked();
    char path[PATH_MAX];
    if (!entry || global_action_busy() || !join(path, current, entry->name)) return;
    char *args[] = {"gio", "trash", "--", path, NULL};
    if (spawn(args, &operation)) {
        note("Moving to Trash…");
    }
}

static void reap_children(void) {
    int result;
    pid_t child;
    while ((child = waitpid(-1, &result, WNOHANG)) > 0) {
        if (child == operation) {
            operation = 0;
            int operation_failed = !WIFEXITED(result) || WEXITSTATUS(result);
            load_directory(current);
            note(operation_failed ? "Operation failed. Check access and available space." : "Done.");
        } else if (!WIFEXITED(result) || WEXITSTATUS(result)) {
            note("No available application could open this file.");
        }
    }
}

static int page_rows(void) { return (height - TOP - 36) / ROW; }

static void scroll_rows(int change) {
    int maximum = visible_count - page_rows();
    scroll += change;
    if (scroll > maximum) scroll = maximum;
    if (scroll < 0) scroll = 0;
    last_row = -1;
}

static void select_row(int row) {
    if (row < 0 || row >= visible_count) return;
    selected = row;
    if (row < scroll) scroll_rows(row - scroll);
    if (row >= scroll + page_rows()) scroll_rows(row - scroll - page_rows() + 1);
}

static const char *const tools[] = {"Back", "Up", "New folder", "Rename", "Copy", "Cut", "Paste", "Trash", "Open with"};
static const int tool_widths[] = {55, 42, 100, 77, 59, 49, 63, 65, 96};
static const char *const sidebar[] = {"Home", "Desktop", "Documents", "Downloads", "Pictures", "Root disk"};
static const int side_icons[] = {LINUX_ICON_FOLDER, LINUX_ICON_DESKTOP, LINUX_ICON_DOCUMENT,
                                LINUX_ICON_TARGET_DISK, LINUX_ICON_PHOTOS, LINUX_ICON_DRIVE};

static int tool_enabled(int index) {
    return (index == 0 && previous[0]) || index == 1 || index == 2 ||
           ((index == 3 || index == 4 || index == 5 || index == 7 || index == 8) && marked()) ||
           (index == 6 && clipboard != NO_CLIP);
}

static void toolbar_action(int index) {
    if (!tool_enabled(index)) return;
    switch (index) {
    case 0: navigate(previous); break;
    case 1: up(); break;
    case 2: begin_edit(FOLDER); break;
    case 3: begin_edit(RENAME); break;
    case 4: remember(COPY); break;
    case 5: remember(CUT); break;
    case 6: paste(); break;
    case 7: trash(); break;
    case 8: open_menu = !open_menu; break;
    }
}

static void draw_sidebar(void) {
    fill(1, 44, SIDE - 1, height - 45, MAY_DARK_SURFACE);
    fill(SIDE, 44, 1, height - 45, MAY_DARK_LINE);
    text_paint(&typography, typography.small, 20, 72, SIDE - 40, "Locations", muted);
    for (unsigned i = 0; i < sizeof sidebar / sizeof *sidebar; i++) {
        int y = 84 + (int)i * 40;
        char location[PATH_MAX];
        if (i == 0) strcpy(location, home);
        else if (i == 5) strcpy(location, "/");
        else if (!join(location, home, sidebar[i])) continue;
        int active = !strcmp(current, location);
        unsigned color = active ? MAY_DARK_SELECTION : MAY_DARK_SURFACE;
        if (active) rounded(11, y, SIDE - 22, 34, 8, color);
        chrome_mask(20, y + 7, 20, side_icons[i], color, active ? MAY_DARK_INK : MAY_DARK_MUTED);
        label(48, y + 22, sidebar[i], active ? fg : muted);
    }
    rounded(11, height - 48, SIDE - 22, 34, 8, hidden ? MAY_DARK_SELECTION : MAY_DARK_PANEL);
    text_paint(&typography, typography.small, 20, height - 26, SIDE - 40,
               hidden ? "Hidden files shown" : "Show hidden files", muted);
}

static int file_icon(const Entry *entry) {
    if (S_ISDIR(entry->mode)) return LINUX_ICON_FOLDER;
    const char *extension = strrchr(entry->name, '.');
    if (extension) {
        if (!strcasecmp(extension, ".png") || !strcasecmp(extension, ".jpg") ||
            !strcasecmp(extension, ".jpeg") || !strcasecmp(extension, ".webp"))
            return LINUX_ICON_PHOTOS;
        if (!strcasecmp(extension, ".zip") || !strcasecmp(extension, ".7z") ||
            !strcasecmp(extension, ".tar") || !strcasecmp(extension, ".gz"))
            return LINUX_ICON_ARCHIVE;
    }
    return LINUX_ICON_DOCUMENT;
}

static void draw(void) {
    chrome_draw(LINUX_ICON_FOLDER, "Files");
    draw_sidebar();
    int x = SIDE + 14;
    for (int i = 0; i < 9; i++) {
        rounded(x, 56, tool_widths[i] - 5, 29, 7, MAY_DARK_SURFACE);
        text_paint(&typography, typography.small, x + 8, 75, tool_widths[i] - 12, tools[i],
                   tool_enabled(i) ? fg : muted);
        x += tool_widths[i];
    }
    int search_x = width - 204;
    rounded(SIDE + 14, 94, search_x - SIDE - 22, 32, 8, MAY_DARK_SURFACE);
    rounded(search_x, 94, 189, 32, 8, MAY_DARK_SURFACE);
    char short_path[PATH_MAX + 1];
    const char *address = current;
    size_t home_length = strlen(home);
    if (home_length > 1 && !strncmp(current, home, home_length) &&
        (current[home_length] == '/' || !current[home_length])) {
        snprintf(short_path, sizeof short_path, "~%s", current + home_length);
        address = short_path;
    }
    text_paint(&typography, typography.normal, SIDE + 25, 115, search_x - SIDE - 38,
               edit == ADDRESS ? input : address, fg);
    chrome_mask(search_x + 8, 101, 17, LINUX_ICON_SEARCH, MAY_DARK_SURFACE, MAY_DARK_MUTED);
    text_paint(&typography, typography.small, search_x + 31, 115, 149,
               query[0] ? query : "Search this folder", query[0] ? fg : muted);

    text_paint(&typography, typography.small, SIDE + 24, TOP - 10, width - SIDE - 240, "Name", muted);
    text_paint(&typography, typography.small, width - 201, TOP - 10, 80, "Size", muted);
    text_paint(&typography, typography.small, width - 110, TOP - 10, 94, "Modified", muted);
    fill(SIDE + 12, TOP - 3, width - SIDE - 25, 1, MAY_DARK_LINE);
    for (int i = 0; i < page_rows() && scroll + i < visible_count; i++) {
        int row = scroll + i, y = TOP + i * ROW;
        Entry *entry = &entries[visible[row]];
        unsigned background = row == selected ? MAY_DARK_SELECTION : (i % 2 ? MAY_DARK_SURFACE : MAY_DARK_PANEL);
        rounded(SIDE + 10, y, width - SIDE - 22, ROW - 2, 6, background);
        int icon = file_icon(entry);
        chrome_mask(SIDE + 20, y + 7, 21, icon, background, MAY_DARK_MUTED);
        text_paint(&typography, typography.normal, SIDE + 50, y + 22, width - SIDE - 260, entry->name, fg);
        char bytes[40], date[36];
        struct tm local;
        if (S_ISDIR(entry->mode)) strcpy(bytes, "Folder");
        else if (entry->bytes >= 1024 * 1024) snprintf(bytes, sizeof bytes, "%.1f MB", (double)entry->bytes / (1024 * 1024));
        else if (entry->bytes >= 1024) snprintf(bytes, sizeof bytes, "%.1f KB", (double)entry->bytes / 1024);
        else snprintf(bytes, sizeof bytes, "%lld B", (long long)entry->bytes);
        if (!localtime_r(&entry->modified, &local) || !strftime(date, sizeof date, "%Y-%m-%d", &local)) date[0] = 0;
        text_paint(&typography, typography.small, width - 201, y + 22, 80, bytes, muted);
        text_paint(&typography, typography.small, width - 110, y + 22, 94, date, muted);
    }
    if (!visible_count) label(SIDE + 30, TOP + 36, query[0] ? "No matching files" : "This folder is empty", muted);
    fill(SIDE + 12, height - 34, width - SIDE - 25, 1, MAY_DARK_LINE);
    char footer[300];
    snprintf(footer, sizeof footer, "%d item%s%s%s%s", visible_count, visible_count == 1 ? "" : "s",
             limited ? " (first 12,000)" : "", status[0] ? "   ·   " : "", status);
    text_paint(&typography, typography.small, SIDE + 23, height - 13, width - SIDE - 38, footer, muted);
    if (edit == FOLDER || edit == RENAME) {
        int left = SIDE + (width - SIDE - 440) / 2, top = height / 2 - 55;
        rounded(left, top, 440, 126, 14, MAY_DARK_LINE);
        rounded(left + 1, top + 1, 438, 124, 13, MAY_DARK_PANEL);
        text_paint(&typography, typography.strong, left + 15, top + 31, 405,
                   edit == FOLDER ? "New folder" : "Rename", fg);
        rounded(left + 14, top + 44, 412, 34, 8, MAY_DARK_SURFACE);
        text_paint(&typography, typography.normal, left + 24, top + 67, 390, input, fg);
        text_paint(&typography, typography.small, left + 16, top + 104, 400,
                   status[0] ? status : "Enter to confirm · Esc to cancel", muted);
    }
    if (open_menu) {
        int left = open_menu_left();
        int choices = open_choice_count();
        rounded(left, 89, OPEN_MENU_WIDTH, choices * 35 + 6, 10, MAY_DARK_LINE);
        rounded(left + 1, 90, OPEN_MENU_WIDTH - 2, choices * 35 + 4, 9, MAY_DARK_PANEL);
        for (int i = 0; i < choices; i++)
            label(left + 12, 111 + i * 35, open_labels[i], fg);
    }
    XFlush(d);
}

static void key_press(XKeyEvent *event) {
    KeySym key = NoSymbol;
    char bytes[64];
    Status status_code = 0;
    int n = input_context ? Xutf8LookupString(input_context, event, bytes, sizeof bytes, &key, &status_code) :
                            XLookupString(event, bytes, sizeof bytes, &key, NULL);
    int control = event->state & ControlMask;
    if (open_menu) {
        open_menu = 0;
        if (key == XK_Escape) return;
    }
    if (edit != VIEW) {
        if (key == XK_Escape) {
            if (edit == FIND) { query[0] = 0; filter(); }
            edit = VIEW;
        } else if (key == XK_Return || key == XK_KP_Enter) complete_edit();
        else {
            size_t length = strlen(input);
            size_t cap = edit == FIND ? sizeof query : sizeof input;
            if (control && (key == XK_a || key == XK_u)) input[0] = 0;
            else if (key == XK_BackSpace && length) {
                do { length--; } while (length && ((unsigned char)input[length] & 0xc0) == 0x80);
                input[length] = 0;
            } else if (n > 0 && !control && status_code != XBufferOverflow &&
                       length + (size_t)n < cap && (unsigned char)bytes[0] >= 32) {
                memcpy(input + length, bytes, (size_t)n);
                input[length + n] = 0;
            }
            if (edit == FIND) { snprintf(query, sizeof query, "%.255s", input); filter(); }
        }
        return;
    }
    if (control) {
        switch (key) {
        case XK_l: begin_edit(ADDRESS); break;
        case XK_f: begin_edit(FIND); break;
        case XK_n: begin_edit(FOLDER); break;
        case XK_c: remember(COPY); break;
        case XK_x: remember(CUT); break;
        case XK_v: paste(); break;
        case XK_r: load_directory(current); break;
        case XK_h: hidden = !hidden; load_directory(current); break;
        }
        return;
    }
    switch (key) {
    case XK_Escape:
        query[0] = 0;
        filter();
        break;
    case XK_F2: begin_edit(RENAME); break;
    case XK_Delete: trash(); break;
    case XK_BackSpace: up(); break;
    case XK_Up: select_row(selected - 1); break;
    case XK_Down: select_row(selected + 1); break;
    case XK_Page_Up: scroll_rows(-page_rows()); break;
    case XK_Page_Down: scroll_rows(page_rows()); break;
    case XK_Return: case XK_KP_Enter: open_marked(0); break;
    }
}

static void mouse_press(XButtonEvent *event) {
    if (chrome_click(event) || edit == FOLDER || edit == RENAME) return;
    if (event->button == Button4 || event->button == Button5) {
        scroll_rows(event->button == Button4 ? -3 : 3);
        return;
    }
    int x = event->x, y = event->y;
    if (open_menu) {
        int left = open_menu_left();
        open_menu = 0;
        if (event->button == Button1 && x >= left && x < left + OPEN_MENU_WIDTH && y >= 92 && y < 92 + 35 * open_choice_count())
            open_marked((y - 92) / 35);
        return;
    }
    if (event->button == Button3 && x >= SIDE && y >= TOP && y < TOP + page_rows() * ROW) {
        int row = (y - TOP) / ROW + scroll;
        if (row < visible_count) {
            select_row(row);
            open_menu = 1;
        }
        return;
    }
    if (event->button != Button1) return;
    if (x < SIDE && y >= 84 && y < 324) {
        int item = (y - 84) / 40;
        char path[PATH_MAX];
        if (item == 0) navigate(home);
        else if (item == 5) navigate("/");
        else if (join(path, home, sidebar[item])) navigate(path);
    } else if (x < SIDE && y >= height - 48) {
        hidden = !hidden;
        load_directory(current);
    } else if (x >= SIDE && y >= 94 && y < 126) {
        begin_edit(x >= width - 204 ? FIND : ADDRESS);
    } else if (x >= SIDE && y >= 56 && y < 85) {
        int left = SIDE + 14;
        for (int i = 0; i < 9; i++) {
            if (x >= left && x < left + tool_widths[i] - 5) { toolbar_action(i); break; }
            left += tool_widths[i];
        }
    } else if (x >= SIDE && y >= TOP && y < TOP + page_rows() * ROW) {
        int row = (y - TOP) / ROW + scroll;
        if (row >= visible_count) return;
        edit = VIEW;
        select_row(row);
        if (row == last_row && event->time - last_click <= 400) {
            last_row = -1;
            open_marked(0);
        } else {
            last_click = event->time;
            last_row = row;
        }
    }
}

int main(int argc, char **argv) {
    if (argc > 2) return 2;
    setlocale(LC_CTYPE, "");
    XSetLocaleModifiers("");
    const char *user_home = getenv("HOME");
    if (!user_home || !realpath(user_home, home)) strcpy(home, "/");
    navigate(argc == 2 ? argv[1] : home);
    if (!current[0]) navigate(home);
    d = XOpenDisplay(NULL);
    if (!d) return 1;
    int screen = DefaultScreen(d);
    Visual *visual = DefaultVisual(d, screen);
    if (visual->red_mask != 0xff0000 || visual->green_mask != 0xff00 || visual->blue_mask != 0xff) {
        XCloseDisplay(d);
        return 1;
    }
    panel = MAY_DARK_PANEL;
    fg = MAY_DARK_INK;
    muted = MAY_DARK_MUTED;
    win = XCreateSimpleWindow(d, RootWindow(d, screen), 30, 30, (unsigned)width, (unsigned)height, 0, 0, panel);
    gc = XCreateGC(d, win, 0, NULL);
    typography = text_open(d, win);
    XStoreName(d, win, "MayOS Files");
    XClassHint app = {.res_name = "mayos-files", .res_class = "MayOSFiles"};
    XSetClassHint(d, win, &app);
    chrome_init(LINUX_ICON_FOLDER);
    XSizeHints minimum = {.flags = PMinSize, .min_width = 820, .min_height = 405};
    XSetWMNormalHints(d, win, &minimum);
    Atom close = XInternAtom(d, "WM_DELETE_WINDOW", False);
    XSetWMProtocols(d, win, &close, 1);
    XIM method = XOpenIM(d, NULL, NULL, NULL);
    if (method) input_context = XCreateIC(method, XNInputStyle, XIMPreeditNothing | XIMStatusNothing,
                                           XNClientWindow, win, XNFocusWindow, win, NULL);
    XSelectInput(d, win, ExposureMask | StructureNotifyMask | KeyPressMask | ButtonPressMask |
                         PointerMotionMask | LeaveWindowMask | FocusChangeMask | PropertyChangeMask);
    XMapWindow(d, win);
    XFlush(d);
    while (running) {
        if (!XPending(d)) {
            struct timespec delay = {.tv_nsec = 30000000};
            nanosleep(&delay, NULL);
            pid_t pending = operation;
            reap_children();
            if (pending && !operation) draw();
            continue;
        }
        XEvent event;
        XNextEvent(d, &event);
        if (XFilterEvent(&event, win)) continue;
        switch (event.type) {
        case Expose: if (event.xexpose.count) continue; break;
        case ClientMessage: if ((Atom)event.xclient.data.l[0] == close) running = 0; break;
        case ConfigureNotify:
            width = event.xconfigure.width;
            height = event.xconfigure.height;
            chrome_shape();
            scroll_rows(0);
            break;
        case PropertyNotify:
            if (event.xproperty.atom != chrome_state) continue;
            chrome_update_state();
            break;
        case FocusIn: case FocusOut:
            chrome_focused = event.type == FocusIn;
            if (input_context && chrome_focused) XSetICFocus(input_context);
            else if (input_context) XUnsetICFocus(input_context);
            break;
        case MotionNotify: {
            int hover = chrome_hit(event.xmotion.x, event.xmotion.y);
            if (hover == chrome_hover) continue;
            chrome_hover = hover;
            break;
        }
        case LeaveNotify: chrome_hover = -1; break;
        case KeyPress: key_press(&event.xkey); break;
        case ButtonPress: mouse_press(&event.xbutton); break;
        default: continue;
        }
        if (running) draw();
    }
    if (input_context) XDestroyIC(input_context);
    if (method) XCloseIM(method);
    text_close(d, &typography);
    XFreeGC(d, gc);
    XCloseDisplay(d);
    return 0;
}
