#ifndef CORE_H
#define CORE_H
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed int i32;
typedef unsigned long long u64;
/* Host-size unsigned pointer type, including the freestanding x86_64 ABI. */
typedef unsigned long uptr;
#define W 1280
#define H 720
#define MAYOS_KEY_LAUNCHER 0x104
#define MAYOS_KEY_LEFT 0x108
#define MAYOS_KEY_RIGHT 0x109
#define MAYOS_KEY_IME 0x10a
#define MAYOS_KEY_HOME 0x10b
#define MAYOS_KEY_END 0x10c
#define MAYOS_KEY_COPY 0x10d
#define MAYOS_KEY_CUT 0x10e
#define MAYOS_KEY_PASTE 0x10f
#define MAYOS_KEY_UNDO 0x110
#define MAYOS_KEY_SELECT_ALL 0x111
#define MAYOS_KEY_REDO 0x112
#define MAYOS_KEY_SCREENSHOT 0x113
#define MAYOS_KEY_FULLSCREEN 0x114
#ifdef MAYOS_INSTALLED_X11
/* Installed Classic has one bottom taskbar and no independent top strip. */
#define MAY_CLASSIC_TASKBAR_HEIGHT 43
#define MAY_CLASSIC_TASK_LIMIT 128
typedef struct { uptr id; int state; char name[48]; } MayClassicTask;
const MayClassicTask *platform_classic_tasks(int *count);
void platform_classic_task_activate(uptr id);
int platform_classic_battery(void);
#define MAYOS_KEY_TERM_SWITCH 0x115
#define MAYOS_KEY_TERM_PREV 0x116
#define MAYOS_KEY_TERM_NEXT 0x117
#define MAYOS_KEY_TERM_CTRL 0x140
int gui_native_terminal_front(void);
int gui_native_shell_front(void);
#endif
int platform_display_cycle(int direction);
int platform_display_finish(int keep);
int platform_display_has_modes(void);
int platform_audio_volume(void);
#ifdef MAYOS_INSTALLED_X11
#include "display_modes.h"
enum { MAY_DISPLAY_OPTION_LIMIT = 64 };
/* -1 means use this backend's legacy navigation; 0 means no safe choices. */
int platform_display_options(MayDisplayMode choices[MAY_DISPLAY_OPTION_LIMIT], u32 *revision);
int platform_display_select(int index);
int platform_audio_rescan(void);
int platform_audio_mute_state(void);
int platform_audio_set_mute(int expected, int desired);
int platform_scale_fits(unsigned width, unsigned height, int mode);
#endif
int platform_audio_set_volume(int level);
int platform_web_start(const char *url);
void platform_web_cancel(void);
int platform_web_poll(char *destination, int capacity);
#define MAYOS_KEY_EXTEND 0x200
#ifdef MAYOS_INSTALLED_X11
/* X11 emits this internal key only for the normal Settings body. */
#define MAYOS_KEY_SETTINGS_BACKTAB ('\t' | MAYOS_KEY_EXTEND)
int gui_settings_backtab_ready(void);
#endif
static inline int may_control_key(int key, int shift) {
    switch (key | 32) {
    case 's': return 0x106;
    case 'a': return MAYOS_KEY_SELECT_ALL;
    case 'c': return MAYOS_KEY_COPY;
    case 'x': return MAYOS_KEY_CUT;
    case 'v': return MAYOS_KEY_PASTE;
    case 'z': return shift ? MAYOS_KEY_REDO : MAYOS_KEY_UNDO;
    case 'y': return MAYOS_KEY_REDO;
    default: return 0;
    }
}
#define LEGACY_FS_MAX 48
#define LEGACY_FILE_CAP 4096
#define FS_MAX 96
#define FILE_CAP 32768
enum MayWindowState { MAY_WINDOW_CLOSED, MAY_WINDOW_RUNNING, MAY_WINDOW_FOCUSED, MAY_WINDOW_MINIMIZED };
#ifdef MAYOS_LINUX
#include <string.h>
/* Keep freestanding helper names separate from libc's size_t ABI. */
#define memset mayos_memset
#define memcpy mayos_memcpy
#define strlen mayos_strlen
#define strcmp mayos_strcmp
#define reboot mayos_reboot
const char *platform_kernel(void);
typedef struct {
    char device[32], ipv4[16], ipv6[46], gateway[16], dns[64];
} MayNetworkSnapshot;
int platform_network_snapshot(MayNetworkSnapshot *info);
int platform_network_status(char *destination, int capacity);
int platform_media_start(const char *url, const char *digest, u32 bytes);
int platform_media_poll(int *percent);
int platform_install_target(char *destination, int capacity);
int platform_install_start(const char *url, const char *digest, u32 bytes, const char *tag);
int platform_fastfetch(char *destination, int capacity);
int platform_system_summary(char *destination, int capacity);
int platform_browser_ready(void);
int platform_browser_open(void);
/* 0: closed, 1: running, 2: focused. */
int platform_browser_state(void);
void platform_browser_window_action(int close);
#ifdef MAYOS_INSTALLED_X11
#include "files_place.h"
#include "app_menu.h"
enum NativeApp {
    NATIVE_NONE, NATIVE_FILES, NATIVE_PHOTOS, NATIVE_ARCHIVE,
    NATIVE_PDF, NATIVE_CLOCK, NATIVE_PAINT, NATIVE_PLAYER, NATIVE_PORTABLE, NATIVE_DEVICES, NATIVE_FIREFOX, NATIVE_OTHER
};
typedef struct {
    enum NativeApp app;
    char name[25];
    unsigned actions;
    int maximized, dialog, fullscreen;
} NativeMenu;
const NativeMenu *platform_menu(void);
int platform_menu_overlay(int bar_end, int x, int y, int width, int height);
void platform_menu_invoke(int action, enum FilesPlace place);
void platform_menu_end(int activate_desktop);
void gui_cancel_menu(int dismiss_status);
void gui_cancel_title_press(void);
int gui_notes_close_from_wm(void);
int gui_terminal_close_from_wm(void);
void gui_close_from_wm(void);
void gui_desktop_lost_focus(void);
enum MayNotesClipResult {
    MAY_NOTES_CLIP_TEXT, MAY_NOTES_CLIP_EMPTY, MAY_NOTES_CLIP_UNSUPPORTED,
    MAY_NOTES_CLIP_TOO_LARGE, MAY_NOTES_CLIP_TIMEOUT, MAY_NOTES_CLIP_UNAVAILABLE
};
int platform_notes_clip_available(void);
int platform_notes_clip_copy(const char *text, int size);
void platform_notes_clip_paste(void);
void platform_notes_clip_cancel(void);
void gui_notes_clip_cancel(void);
void gui_notes_clip_result(enum MayNotesClipResult result, const char *text, int size);
int platform_ime_available(void);
int gui_ime_target(int *x, int *y);
void gui_ime_commit(int field, const char *utf8, int bytes);
void gui_exit_fullscreen(void);
void platform_fullscreen(int entering, int cx, int cy, int animate);
void platform_fullscreen_motion(int enabled);
/* Frame style is independent of the wallpaper, scaling, and existing palette protocol. */
void platform_native_appearance(int dark, int contrast);
int platform_classic_read(void);
int platform_classic_save(int classic);
void platform_classic_hint(int classic);
int platform_files_location(enum FilesPlace place);
enum { MAY_LINK_LIMIT=15 };
typedef struct { char id[132], name[193]; unsigned char mask[64]; } MayPortableLink;
const MayPortableLink *platform_portable_links(int *count);
int platform_portable_launch(const char *id);
int platform_files_ready(void);
int platform_files_open(void);
int platform_files_state(void);
int platform_files_parent_ready(void);
int platform_files_thunar_places(void);
void gui_files_launch_failed(void);
void platform_files_window_action(int close);
int platform_photos_ready(void);
int platform_photos_open(void);
int platform_photos_state(void);
void platform_photos_window_action(int close);
int platform_archive_ready(void);
int platform_archive_open(void);
int platform_archive_state(void);
void platform_archive_window_action(int close);
int platform_screenshot_ready(void);
int platform_screenshot_open(void);
#ifdef MAYOS_INSTALLED_X11
int platform_notice_post(const char *text, int driver);
int platform_notice_center(void);
int platform_notice_configured(void);
#endif
enum PlatformSystemApp { SYSTEM_APP_PDF, SYSTEM_APP_CLOCK, SYSTEM_APP_PAINT, SYSTEM_APP_PLAYER, SYSTEM_APP_PORTABLE, SYSTEM_APP_DEVICES, SYSTEM_APP_COUNT };
int platform_system_app_open(enum PlatformSystemApp app);
int platform_system_app_ready(enum PlatformSystemApp app);
int platform_system_app_state(enum PlatformSystemApp app);
void platform_system_app_window_action(enum PlatformSystemApp app, int close);
int platform_desktop_focused(void);
void platform_desktop_layer(int foreground);
int platform_miku_wallpaper_load(u32 *pixels);
int platform_bing_is_enabled(void);
void platform_bing_enable(void);
void platform_bing_disable(void);
int platform_appearance_picture_available(int slot);
int platform_appearance_legacy_available(void);
int platform_appearance_picture_load(int slot,u32 *pixels);
int platform_appearance_preview_tick(int visible);
const u32 *platform_appearance_preview(int slot);
int platform_appearance_import_open(int slot);
#endif
void platform_idle(void);
#else
static inline const char *platform_kernel(void) { return "MayKernel x86_64 (custom)"; }
#ifdef MAYOS_RUST_CORE
void platform_idle(void);
#else
static inline void platform_idle(void) { __asm__ volatile("hlt"); }
#endif
#endif
void *memset(void *, int, u32);
void *memcpy(void *, const void *, u32);
u32 strlen(const char *);
int strcmp(const char *, const char *);
void copy(char *, const char *, int);
void serial(const char *);
void number(char *, u32);
extern volatile u32 ticks;
extern u32 memory_mb, free_pages;
extern char cpu_name[64];
void *page_alloc(void);
void page_free(void *);
#ifndef MAYOS_LINUX
int page_stress_test(void);
#endif
void hardware_init(u32, u32);
void boot_splash_begin(const char *kernel);
void boot_splash_log(const char *message);
void boot_splash_step(const char *message);
void boot_splash_finish(const char *message);
int input_poll(int *, int *, int *, int *);
void poweroff(void);
void reboot(void);
void present(u32 *);
typedef struct {
    u32 width, height, bpp, refresh_hz, scale_percent;
    int refresh_known, scale_mode;
} MayDisplayInfo;
void display_get_info(MayDisplayInfo *);
int platform_wallpaper_poll(u32 *pixels, char date[9], int active);
void display_set_scale_mode(int);
typedef struct {
    u32 used, dir, parent, size;
    char name[48];
    u8 data[FILE_CAP];
} File;
typedef struct {
    u32 used, dir, parent, size;
    char name[48];
    u8 data[LEGACY_FILE_CAP];
} LegacyFile;
extern File files[FS_MAX];
u32 fs_file_limit(void);
int fs_validate_records(const File *records, u32 count, u32 file_limit);
int fs_load_legacy_records(File *destination, const LegacyFile *source);
int fs_copy_tree(int source, int destination);
int fs_put_file(int parent, const char *name, const u8 *data, u32 size);
#define MAYOS_IMPORT_FILES 16
#define MAYOS_IMPORT_BYTES (12u + MAYOS_IMPORT_FILES * (52u + FILE_CAP))
const u8 *platform_import_pack(u32 *size);
int fs_import_pack(int parent, const u8 *data, u32 size);
extern int disk_ready;
int platform_ram_only(void);
enum MayBootDiskSelector {
    MAY_BOOT_DISK_INVALID = -1, MAY_BOOT_DISK_LEGACY, MAY_BOOT_DISK_GUID, MAY_BOOT_ESP_GUID
};
enum MayBootDiskSelector platform_boot_disk(u8 disk_id[16]);
void fs_init(void);
/* Separate checksummed record in the unused tail of a MayFS snapshot. */
int fs_prefs_read(u8 *destination, u32 bytes);
int fs_prefs_write(const u8 *source, u32 bytes);
#ifndef MAYOS_LINUX
int fs_installed_setup_pending(void);
#endif
int fs_sync(void);
int fs_find(int, const char *);
int fs_create(int, const char *, int);
int fs_remove(int);
int fs_move(int, int);
#endif
