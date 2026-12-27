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
#include "may_xim.h"
#include "system_apps.h"
#include "chrome_metrics.h"
#include "../kernel/files_place.h"

/* Keep drawing, paging and hit-testing on the same compact grid. */
enum {
    SIDE = 164, ROW = 32, LIMIT = 12000,
    SIDE_ROW = 36, TOOL_LEFT = SIDE + 13, TOOL_H = 26,
    MENU_WIDTH = 184, MENU_ROW = 32, ADDRESS_H = 29, SEARCH_WIDTH = 184
};
#define SIDE_TOP (chrome_height() + 36)
#define TOOL_TOP (chrome_toolbar())
#define MENU_TOP (TOOL_TOP + TOOL_H + 4)
#define ADDRESS_TOP (TOOL_TOP + TOOL_H + 8)
#define TOP (ADDRESS_TOP + ADDRESS_H + 34)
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
enum { FILE_QUERY_CAP = 256 };
static char query[FILE_QUERY_CAP], input[PATH_MAX], status[256];
static char trash_path[PATH_MAX];

static int inside_trash(void) {
    size_t n = strlen(trash_path);
    return n && !strncmp(current, trash_path, n) && (!current[n] || current[n] == '/');
}
static int running = 1, width = 1020, height = 610, last_row = -1;
static Time last_click;
static Display *d;
static Window win;
static GC gc;
static MayXim files_ime;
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

/* Search only the names/modes already listed in this folder. No index,
 * recursive traversal, link following, file reads or persistent history.
 * Each token is ANDed; quoting makes the whole token literal, including
 * strings which would otherwise be operators. Unclosed quotes work live. */
enum SearchKind { SEARCH_NAME, SEARCH_EXT, SEARCH_FILE, SEARCH_DIR, SEARCH_LINK };
typedef struct {
    enum SearchKind kind;
    const char *text;
    size_t len;
} SearchTerm;
typedef struct {
    char bytes[FILE_QUERY_CAP];
    SearchTerm terms[(FILE_QUERY_CAP + 1) / 2];
    size_t used;
} FileQuery;

static int search_space(char ch) { return ch == ' ' || ch == '\t'; }

static int prepare_query(FileQuery *plan, const char *r) {
    plan->used = 0;
    if (strnlen(r, FILE_QUERY_CAP) == FILE_QUERY_CAP) return 0;
    char *w = plan->bytes;
    while (*r) {
        while (search_space(*r)) r++;
        if (!*r) break;
        char *start = w;
        int quoted = 0, literal = 0;
        while (*r && (quoted || !search_space(*r))) {
            if (*r == '"') { quoted = !quoted; literal = 1; r++; continue; }
            if (quoted && *r == '\\' && (r[1] == '"' || r[1] == '\\')) r++;
            *w++ = *r++;
        }
        if (w == start) continue;
        *w++ = '\0';
        /* At most 128 nonempty tokens in the 255-byte query: each
         * adjacent pair consumed at least one separator. */
        SearchTerm *t = &plan->terms[plan->used++];
        t->kind = SEARCH_NAME;
        t->text = start;
        if (!literal) {
            if (!strcasecmp(start, "kind:file")) t->kind = SEARCH_FILE;
            else if (!strcasecmp(start, "kind:folder")) t->kind = SEARCH_DIR;
            else if (!strcasecmp(start, "kind:link")) t->kind = SEARCH_LINK;
            else if (!strncasecmp(start, "ext:", 4)) {
                const char *suffix = start + 4;
                if (*suffix == '.') suffix++;
                if (*suffix) { t->kind = SEARCH_EXT; t->text = suffix; }
            }
        }
        t->len = strlen(t->text);
    }
    return 1;
}

static int matches_query(const FileQuery *plan, const char *name, mode_t mode) {
    if (!plan->used) return 1;
    size_t n = strlen(name);
    for (size_t i = 0; i < plan->used; i++) {
        const SearchTerm *t = &plan->terms[i];
        switch (t->kind) {
        case SEARCH_NAME: if (!strcasestr(name, t->text)) return 0; break;
        case SEARCH_FILE: if (!S_ISREG(mode)) return 0; break;
        case SEARCH_DIR:  if (!S_ISDIR(mode)) return 0; break;
        case SEARCH_LINK: if (!S_ISLNK(mode)) return 0; break;
        case SEARCH_EXT:
            /* A bare dotfile is not an extension. Never inspect a link's target. */
            if (!S_ISREG(mode) || n <= t->len + 1 ||
                name[n - t->len - 1] != '.' || strcasecmp(name + n - t->len, t->text)) return 0;
            break;
        }
    }
    return 1;
}

static void filter(void) {
    FileQuery plan;
    visible_count = scroll = 0;
    last_row = selected = -1;
    if (!prepare_query(&plan, query)) return;
    for (size_t i = 0; i < count; i++)
        if (matches_query(&plan, entries[i].name, entries[i].mode))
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
        if (errno != ENOENT || !trash_path[0] || strcmp(path, trash_path)) {
            note(strerror(errno));
            return;
        }
        /* GIO creates the Trash lazily. Show an empty view, not the home folder. */
        strcpy(target, trash_path);
        count = 0;
        limited = 0;
    } else if (!load_directory(target)) return;
    if (strcmp(current, target)) strcpy(previous, current);
    strcpy(current, target);
    query[0] = 0;
    filter();
    edit = VIEW;
    note("");
}

static void up(void) {
    if (inside_trash() && !strcmp(current, trash_path)) {
        navigate(home);
        return;
    }
    char parent[PATH_MAX];
    strcpy(parent, current);
    char *slash = strrchr(parent, '/');
    if (!slash) return;
    slash[slash == parent ? 1 : 0] = 0;
    navigate(parent);
}

static void show_place(long place) {
    if (edit == RENAME || edit == FOLDER || operation) {
        note("Finish the current operation first.");
        return;
    }
    open_menu = 0;
    char path[PATH_MAX];
    switch (place) {
    case FILES_DOCUMENTS:
    case FILES_DESKTOP:
        if (join(path, home, place == FILES_DESKTOP ? "Desktop" : "Documents")) navigate(path);
        break;
    case FILES_HOME: navigate(home); break;
    case FILES_PARENT: up(); break;
    case FILES_TRASH:
        if (trash_path[0]) navigate(trash_path);
        else note("Trash is unavailable.");
        break;
    }
}

static int page_rows(void) {
    int rows = (height - TOP - 36) / ROW;
    return rows > 0 ? rows : 1;
}

/* Keyboard and toolbar operations must never act on a hidden row. */
static Entry *marked(void) {
    if (selected < scroll || selected >= scroll + page_rows() || selected >= visible_count)
        return NULL;
    return &entries[visible[selected]];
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

static const struct { const char *label; char *program; } open_apps[] = {
    {"Default application", "xdg-open"},
    {"MayOS Photos", "mayos-photos"},
    {"Archive Manager", "mayos-archive"},
    {"MayOS Paint", MAYOS_PAINT_PATH},
    {"Media Player", MAYOS_PLAYER_PATH},
};
static int open_indices[sizeof(open_apps) / sizeof(open_apps[0])];

static int open_choice_count(void) {
    int count = 0;
    for (unsigned i = 0; i < sizeof(open_apps) / sizeof(open_apps[0]); i++)
        if (open_apps[i].program[0] != '/' || access(open_apps[i].program, X_OK) == 0)
            open_indices[count++] = (int)i;
    return count;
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
        const char *ext = strrchr(entry->name,'.');
        if (!application && ext && (!strcasecmp(ext, ".mayapp") || !strcasecmp(ext, ".deb") ||
                                    !strcasecmp(ext, ".maylink"))) {
            if (!S_ISREG(entry->mode) || inside_trash() || !geteuid()) {
                note("Select an ordinary package outside Trash as a normal user.");
                return;
            }
            /* One path argument, no shell, package script, URL or generic executable handler. */
            char *args[] = {MAYOS_PORTABLE_PATH, !strcasecmp(ext,".maylink") ? "--shortcut" : "--open",
                            path, NULL};
            pid_t child;
            if (spawn(args, &child)) note("");
            return;
        }
        if (application < 0 || application >= open_choice_count()) return;
        char *args[] = {open_apps[open_indices[application]].program, path, NULL};
        pid_t child;
        if (spawn(args, &child)) note("");
    }
}

static int valid_name(const char *name) {
    return *name && strlen(name) <= NAME_MAX && !strchr(name, '/') &&
           strcmp(name, ".") && strcmp(name, "..");
}

static void begin_edit(enum Edit action) {
    if (inside_trash() && (action == RENAME || action == FOLDER)) return;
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
    if (inside_trash() && action == CUT) return;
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
    if (inside_trash() || !clipboard || global_action_busy()) return;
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
    if (inside_trash() || !entry || global_action_busy() || !join(path, current, entry->name)) return;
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

static void scroll_rows(int change) {
    int maximum = visible_count - page_rows();
    scroll += change;
    if (scroll > maximum) scroll = maximum;
    if (scroll < 0) scroll = 0;
    last_row = -1;
    if (!marked()) {
        selected = -1;
        open_menu = 0;
    }
}

static void select_row(int row) {
    if (row < 0 || row >= visible_count) return;
    if (row < scroll) scroll_rows(row - scroll);
    if (row >= scroll + page_rows()) scroll_rows(row - scroll - page_rows() + 1);
    selected = row;
}

static void page_move(int direction) {
    int change = direction * page_rows();
    int target = selected + change;
    int had_selection = marked() != NULL;
    scroll_rows(change);
    if (had_selection)
        select_row(target < 0 ? 0 : target >= visible_count ? visible_count - 1 : target);
}

static const char *const tools[] = {"Back", "Up", "New folder", "Rename", "Copy", "Cut", "Paste", "Trash", "Open with"};
static const int tool_widths[] = {50, 38, 90, 69, 53, 44, 57, 59, 86};
static const char *const sidebar[] = {"Home", "Desktop", "Documents", "Downloads", "Pictures", "Root disk"};
static const int side_icons[] = {LINUX_ICON_FOLDER, LINUX_ICON_DESKTOP, LINUX_ICON_DOCUMENT,
                                LINUX_ICON_TARGET_DISK, LINUX_ICON_PHOTOS, LINUX_ICON_DRIVE};

static int open_menu_left(void) {
    int anchor = TOOL_LEFT;
    for (int i = 0; i < 8; i++) anchor += tool_widths[i];
    int limit = width - MENU_WIDTH - 12;
    return anchor > limit ? limit : anchor;
}

static int tool_enabled(int index) {
    if (inside_trash() && index != 0 && index != 1 && index != 4 && index != 8) return 0;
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

/* Classic detail panes are recessed, not a separate raised button
 * for every list item. Keep the existing paging and hit coordinates. */
static void files_inset(int x,int y,int w,int h){
    if(w<4||h<4)return;
    fill(x,y,w,h,from_hex(MAY_DARK_BACKGROUND));
    unsigned long a=from_hex(chrome_high_contrast?0xffffff:MAY_CLASSIC_SHADOW);
    unsigned long b=from_hex(0xffffff);
    fill(x,y,w,1,a);fill(x,y,1,h,a);fill(x,y+h-1,w,1,b);fill(x+w-1,y,1,h,b);
    if(w>6&&h>6){a=from_hex(MAY_DARK_LINE);fill(x+1,y+1,w-2,1,a);fill(x+1,y+1,1,h-2,a);}
}
static void draw_sidebar(void) {
    files_inset(4,chrome_height()+3,SIDE-8,height-chrome_height()-7);
    fill(SIDE, chrome_height(), 1, height - chrome_height() - 1, from_hex(MAY_DARK_LINE));
    rounded(7,chrome_height()+6,SIDE-14,24,0,from_hex(MAY_DARK_PANEL));
    text_paint(&typography, typography.small,18,chrome_height()+25,SIDE-36,"Locations",fg);
    for (unsigned i = 0; i < sizeof sidebar / sizeof *sidebar; i++) {
        int y = SIDE_TOP + (int)i * SIDE_ROW;
        char location[PATH_MAX];
        if (i == 0) strcpy(location, home);
        else if (i == 5) strcpy(location, "/");
        else if (!join(location, home, sidebar[i])) continue;
        int active = !strcmp(current, location);
        unsigned color=active?MAY_DARK_SELECTION:MAY_DARK_BACKGROUND;
        if(active)fill(11,y,SIDE-22,31,from_hex(color));
        chrome_mask(19, y + 6, 18, side_icons[i], color, active ? MAY_DARK_ON_ACTION : MAY_DARK_INK);
        label(44, y + 20, sidebar[i], active ? from_hex(MAY_DARK_ON_ACTION) : muted);
    }
    rounded(11, height - 48, SIDE - 22, 31, 7, from_hex(hidden ? MAY_DARK_SELECTION : MAY_DARK_PANEL));
    text_paint(&typography, typography.small, 20, height - 26, SIDE - 40,
               hidden ? "Hidden files shown" : "Show hidden files", hidden ? from_hex(MAY_DARK_ON_ACTION) : muted);
}

static int file_icon(const Entry *entry) {
    if (S_ISDIR(entry->mode)) return LINUX_ICON_FOLDER;
    const char *extension = strrchr(entry->name, '.');
    if (extension) {
        if (!strcasecmp(extension, ".png") || !strcasecmp(extension, ".jpg") ||
            !strcasecmp(extension, ".jpeg") || !strcasecmp(extension, ".webp"))
            return LINUX_ICON_PHOTOS;
        if (!strcasecmp(extension, ".mp3") || !strcasecmp(extension, ".flac") ||
            !strcasecmp(extension, ".mp4"))
            return LINUX_ICON_PLAYER;
        if (!strcasecmp(extension, ".zip") || !strcasecmp(extension, ".7z") ||
            !strcasecmp(extension, ".tar") || !strcasecmp(extension, ".gz"))
            return LINUX_ICON_ARCHIVE;
    }
    return LINUX_ICON_DOCUMENT;
}

static void draw(void) {
    panel=from_hex(MAY_DARK_PANEL);fg=from_hex(MAY_DARK_INK);muted=from_hex(MAY_DARK_MUTED);

    unsigned actions = 0;
    if (edit == VIEW && !operation) {
        actions = MAY_BIT(MAY_CMD_SEARCH) | MAY_BIT(MAY_CMD_LOCATION) |
                  MAY_BIT(MAY_CMD_REFRESH) | MAY_BIT(MAY_CMD_HIDDEN);
        if (!inside_trash()) actions |= MAY_BIT(MAY_CMD_NEW_FOLDER);
    }
    chrome_menu(actions);
    chrome_draw(LINUX_ICON_FOLDER, "Files");
    draw_sidebar();
    int x = TOOL_LEFT;
    for (int i = 0; i < 9; i++) {
        rounded(x, TOOL_TOP, tool_widths[i] - 4, TOOL_H, 7, from_hex(MAY_DARK_SURFACE));
        text_paint(&typography, typography.small, x + 7, TOOL_TOP + 18, tool_widths[i] - 10, tools[i],
                   tool_enabled(i) ? fg : muted);
        x += tool_widths[i];
    }
    int search_x = width - SEARCH_WIDTH;
    files_inset(TOOL_LEFT,ADDRESS_TOP,search_x-TOOL_LEFT-7,ADDRESS_H);
    files_inset(search_x,ADDRESS_TOP,SEARCH_WIDTH-14,ADDRESS_H);
    char short_path[PATH_MAX + 1];
    const char *address = current;
    size_t home_length = strlen(home);
    if (home_length > 1 && !strncmp(current, home, home_length) &&
        (current[home_length] == '/' || !current[home_length])) {
        snprintf(short_path, sizeof short_path, "~%s", current + home_length);
        address = short_path;
    }
    if (inside_trash() && !strcmp(current, trash_path)) address = "Trash";
    text_paint(&typography, typography.normal, SIDE + 23, ADDRESS_TOP + 19, search_x - SIDE - 38,
               edit == ADDRESS ? input : address, fg);
    chrome_mask(search_x + 7, ADDRESS_TOP + 7, 15, LINUX_ICON_SEARCH,MAY_DARK_BACKGROUND,MAY_DARK_MUTED);
    text_paint(&typography, typography.small, search_x + 28, ADDRESS_TOP + 19, SEARCH_WIDTH - 48,
               query[0] ? query : "Search this folder", query[0] ? fg : muted);

    files_inset(SIDE+10,TOP-29,width-SIDE-22,height-TOP-6);
    rounded(SIDE+12,TOP-27,width-SIDE-223,24,0,from_hex(MAY_DARK_PANEL));
    rounded(width-203,TOP-27,93,24,0,from_hex(MAY_DARK_PANEL));
    rounded(width-110,TOP-27,96,24,0,from_hex(MAY_DARK_PANEL));
    text_paint(&typography, typography.small, SIDE + 24, TOP - 10, width - SIDE - 240, "Name", muted);
    text_paint(&typography, typography.small, width - 201, TOP - 10, 80, "Size", muted);
    text_paint(&typography, typography.small, width - 110, TOP - 10, 94, "Modified", muted);
    fill(SIDE + 12, TOP - 3, width - SIDE - 25, 1, from_hex(MAY_DARK_LINE));
    for (int i = 0; i < page_rows() && scroll + i < visible_count; i++) {
        int row = scroll + i, y = TOP + i * ROW;
        Entry *entry = &entries[visible[row]];
        unsigned background=row==selected?MAY_DARK_SELECTION:MAY_DARK_BACKGROUND;
        fill(SIDE+12,y,width-SIDE-26,ROW-1,from_hex(background));
        int icon = file_icon(entry);
        chrome_mask(SIDE+19,y+6,19,icon,background,row==selected?MAY_DARK_ON_ACTION:MAY_DARK_INK);
        text_paint(&typography, typography.normal, SIDE + 45, y + 20, width - SIDE - 255, entry->name, row == selected ? from_hex(MAY_DARK_ON_ACTION) : fg);
        char bytes[40], date[36];
        struct tm local;
        if (S_ISDIR(entry->mode)) strcpy(bytes, "Folder");
        else if (entry->bytes >= 1024 * 1024) snprintf(bytes, sizeof bytes, "%.1f MB", (double)entry->bytes / (1024 * 1024));
        else if (entry->bytes >= 1024) snprintf(bytes, sizeof bytes, "%.1f KB", (double)entry->bytes / 1024);
        else snprintf(bytes, sizeof bytes, "%lld B", (long long)entry->bytes);
        if (!localtime_r(&entry->modified, &local) || !strftime(date, sizeof date, "%Y-%m-%d", &local)) date[0] = 0;
        text_paint(&typography, typography.small, width - 201, y + 20, 80, bytes, row == selected ? from_hex(MAY_DARK_ON_ACTION) : muted);
        text_paint(&typography, typography.small, width - 110, y + 20, 94, date, row == selected ? from_hex(MAY_DARK_ON_ACTION) : muted);
    }
    if (!visible_count) label(SIDE + 30, TOP + 36, query[0] ? "No matching files" : "This folder is empty", muted);
    rounded(SIDE+10,height-33,width-SIDE-22,28,0,from_hex(MAY_DARK_PANEL));
    char footer[300];
    const char *message = status[0] ? status : edit == FIND ? "Find: words · ext:pdf · kind:folder · \"phrase\"" :
                          inside_trash() ? "Local Trash · Copy items out to recover them." : "";
    snprintf(footer, sizeof footer, "%d item%s%s%s%s", visible_count, visible_count == 1 ? "" : "s",
             limited ? " (first 12,000)" : "", message[0] ? "   ·   " : "", message);
    text_paint(&typography, typography.small, SIDE + 23, height - 13, width - SIDE - 38, footer, muted);
    if (edit == FOLDER || edit == RENAME) {
        int left = SIDE + (width - SIDE - 440) / 2, top = height / 2 - 55;
        rounded(left, top, 440, 126, 14, from_hex(MAY_DARK_LINE));
        rounded(left + 1, top + 1, 438, 124, 13, from_hex(MAY_DARK_PANEL));
        text_paint(&typography, typography.strong, left + 15, top + 31, 405,
                   edit == FOLDER ? "New folder" : "Rename", fg);
        files_inset(left+14,top+44,412,34);
        text_paint(&typography, typography.normal, left + 24, top + 67, 390, input, fg);
        text_paint(&typography, typography.small, left + 16, top + 104, 400,
                   status[0] ? status : "Enter to confirm · Esc to cancel", muted);
    }
    if (open_menu) {
        int left = open_menu_left();
        int choices = open_choice_count();
        rounded(left, MENU_TOP, MENU_WIDTH, choices * MENU_ROW + 6, 10, from_hex(MAY_DARK_LINE));
        rounded(left + 1, MENU_TOP + 1, MENU_WIDTH - 2, choices * MENU_ROW + 4, 9, from_hex(MAY_DARK_PANEL));
        for (int i = 0; i < choices; i++)
            label(left + 11, MENU_TOP + 22 + i * MENU_ROW, open_apps[open_indices[i]].label, fg);
    }
    XFlush(d);
}

static void files_ime_focus(void) {
    if (!files_ime.ic) return;
    int field = chrome_focused && !open_menu && edit != VIEW ? (int)edit : 0;
    int x = SIDE + 23, y = ADDRESS_TOP + 29, limit = width - SEARCH_WIDTH - 30;
    if (field == FOLDER || field == RENAME) {
        x = SIDE + (width - SIDE - 440) / 2 + 24;
        y = height / 2 + 21;
        limit = x + 390;
    } else if (field == FIND) {
        x = width - SEARCH_WIDTH + 28;
        limit = width - 24;
    }
    if (field && typography.normal) {
        const char *p = input;
        while (*p && x < limit) {
            FcChar32 cp = may_utf8_next(&p);
            XftFont *face = text_face(&typography, d, typography.normal, cp);
            XGlyphInfo size;
            XftTextExtents32(d, face, &cp, 1, &size);
            x += size.xOff;
        }
    }
    may_xim_focus(&files_ime, field, x < limit ? x : limit, y);
}

static void key_press(XKeyEvent *event) {
    KeySym key = NoSymbol;
    char bytes[PATH_MAX];
    Status status_code = 0;
    int n = files_ime.active ? Xutf8LookupString(files_ime.ic, event, bytes, sizeof bytes, &key, &status_code) :
                            XLookupString(event, bytes, sizeof bytes, &key, NULL);
    if (status_code == XBufferOverflow || (!files_ime.active && !event->keycode)) return;
    int control = status_code != XLookupChars && (event->state & ControlMask);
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
                may_utf8_backspace(input);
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
    case XK_Up:
        select_row(selected >= 0 ? selected - 1 :
                   scroll + page_rows() < visible_count ? scroll + page_rows() - 1 : visible_count - 1);
        break;
    case XK_Down: select_row(selected >= 0 ? selected + 1 : scroll); break;
    case XK_Page_Up: page_move(-1); break;
    case XK_Page_Down: page_move(1); break;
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
        if (event->button == Button1 && x >= left && x < left + MENU_WIDTH &&
            y >= MENU_TOP + 3 && y < MENU_TOP + 3 + MENU_ROW * open_choice_count())
            open_marked((y - MENU_TOP - 3) / MENU_ROW);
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
    if (x < SIDE && y >= SIDE_TOP && y < SIDE_TOP + 6 * SIDE_ROW) {
        int item = (y - SIDE_TOP) / SIDE_ROW;
        char path[PATH_MAX];
        if (item == 0) navigate(home);
        else if (item == 5) navigate("/");
        else if (join(path, home, sidebar[item])) navigate(path);
    } else if (x < SIDE && y >= height - 48) {
        hidden = !hidden;
        load_directory(current);
    } else if (x >= SIDE && y >= ADDRESS_TOP && y < ADDRESS_TOP + ADDRESS_H) {
        begin_edit(x >= width - SEARCH_WIDTH ? FIND : ADDRESS);
    } else if (x >= SIDE && y >= TOOL_TOP && y < TOOL_TOP + TOOL_H) {
        int left = TOOL_LEFT;
        for (int i = 0; i < 9; i++) {
            if (x >= left && x < left + tool_widths[i] - 4) { toolbar_action(i); break; }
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
    const char *data = getenv("XDG_DATA_HOME");
    char raw[PATH_MAX];
    int available = data && data[0] == '/' ? join(raw, data, "Trash/files")
                                            : join(raw, home, ".local/share/Trash/files");
    if (available) {
        char resolved[PATH_MAX];
        if (realpath(raw, resolved)) strcpy(trash_path, resolved);
        else if (errno == ENOENT) strcpy(trash_path, raw);
    }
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
    XSizeHints minimum = {.flags = PMinSize, .min_width = 752, .min_height = 405};
    chrome_place(&minimum);
    Atom place = XInternAtom(d, MAYOS_FILES_NAVIGATE, False);
    may_xim_open(&files_ime, d, win);
    XSelectInput(d, win, files_ime.mask | KeyReleaseMask | ExposureMask | StructureNotifyMask | KeyPressMask | ButtonPressMask | ButtonReleaseMask |
                         PointerMotionMask | LeaveWindowMask | FocusChangeMask | PropertyChangeMask);
    XMapWindow(d, win);
    XFlush(d);
    while (running) {
        files_ime_focus();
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
        if (may_xim_filtered(&files_ime, win, &event)) continue;
        switch (event.type) {
        case Expose: if (event.xexpose.count) continue; break;
        case ClientMessage:
            if (event.xclient.format != 32) continue;
            if (event.xclient.message_type == place) show_place(event.xclient.data.l[0]);
            else {
                open_menu = 0;
                switch (chrome_command(&event.xclient)) {
                case MAY_CMD_NEW_FOLDER: begin_edit(FOLDER); break;
                case MAY_CMD_SEARCH: begin_edit(FIND); break;
                case MAY_CMD_LOCATION: begin_edit(ADDRESS); break;
                case MAY_CMD_HIDDEN: hidden = !hidden; load_directory(current); break;
                case MAY_CMD_REFRESH: load_directory(current); break;
                case MAY_CMD_CLOSE: running = 0; break;
                default: continue;
                }
            }
            break;
        case ConfigureNotify:
            width = event.xconfigure.width;
            height = event.xconfigure.height;
            chrome_shape();
            /* Keep an in-progress rename bound to the same visible entry. */
            if (edit == RENAME && selected >= 0) select_row(selected);
            scroll_rows(0);
            break;
        case PropertyNotify:
            if (chrome_frame_event(&event.xproperty)) break;
            if (event.xproperty.atom != chrome_state) continue;
            chrome_update_state();
            if (edit == RENAME && selected >= 0) select_row(selected);
            scroll_rows(0);
            break;
        case FocusIn: case FocusOut:
            if (event.xfocus.mode == NotifyGrab || event.xfocus.mode == NotifyUngrab) continue;
            chrome_focused = event.type == FocusIn;
            if (!chrome_focused) chrome_cancel();
            break;
        case MotionNotify: {
            if (chrome_drag(&event.xmotion)) continue;
            int hover = chrome_hit(event.xmotion.x, event.xmotion.y);
            if (hover == chrome_hover) continue;
            chrome_hover = hover;
            break;
        }
        case LeaveNotify: chrome_hover = -1; break;
        case KeyPress: key_press(&event.xkey); break;
        case ButtonPress: mouse_press(&event.xbutton); break;
        case ButtonRelease: chrome_release(&event.xbutton); continue;
        default: continue;
        }
        if (running) draw();
    }
    may_xim_close(&files_ime, d);
    text_close(d, &typography);
    XFreeGC(d, gc);
    XCloseDisplay(d);
    return 0;
}
