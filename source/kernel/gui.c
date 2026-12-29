#ifdef MAYOS_INSTALLED_X11
#define _POSIX_C_SOURCE 200809L
#include "../linux/installed/hardware_probe.h"
#include "../linux/installed/wifi_client.h"
#include "../linux/installed/driver_disc_client.h"
#endif
#ifndef MAYOS_PUBLIC_QA_NO_EASTER_ART
#include "cat_image.h"
#endif
#ifdef MAYOS_INSTALLED_X11
#include <stdio.h>
#include <stdlib.h>
#include "../linux/calculator.h"
#include "../linux/chrome_metrics.h"
#endif
#include "design_palette.h"
#include "fluent_pointer.h"
#include "boot_logo.h"
#include "core.h"
#include "cursor.h"
#include "wallpaper.h"
#include "font.h"
#include "locale.h"
#define MAY_IME_RENDER
#include "ime.h"
#undef MAY_IME_RENDER
#include "procfs.h"
#include "task_manager.h"
#ifdef MAYOS_LINUX
#include "linux_icons.h"
#ifdef MAYOS_INSTALLED_X11
#include "linux_classic_icons.h"
#endif
#include "../linux/desktop_clock.h"
#include "icon_mask.h"
#else
#include "material_icons.h"
#endif
#ifndef MAYOS_LINUX
#include "galgame.h"
#include "hda.h"
#include "nvme.h"
#include "pci.h"
#include "xhci.h"
#endif
#include "explorer_history.h"
#include "release_feed.h"
#include "version.h"
#ifndef MAYOS_LINUX
#include "update.h"
#include "update_stage_disk.h"
#include "rust_bridge.h"
#include "update_stream_integrity.h"
#include "net.h"
#include "net_stream.h"
#include "security_tls.h"
#include "security_tls_provider.h"
#include "security_trusted_time.h"
#ifdef MAYOS_TLS_WIRE_DIAGNOSTIC
extern int may_tls_wire_test(const char *scenario, const char *port);
extern void may_tls_wire_poll(void);
#endif
#ifdef MAYOS_TLS_X509_DIAGNOSTIC
extern int may_tls_x509_fixture_selftest(void);
#endif
#endif
#define MAYOS_RELEASE MAYOS_VERSION
#ifdef MAYOS_LINUX
#define PLATFORM_SHORT "Linux / x86_64"
#define PLATFORM_BADGE "LINUX SESSION"
#define PLATFORM_ARCH "x86_64 / userspace"
#else
#define PLATFORM_SHORT "MayKernel / x86_64"
#define PLATFORM_BADGE "CUSTOM KERNEL"
#define PLATFORM_ARCH "x86_64 / 64-bit"
#endif
static u32 pixels[W * H];
/* MayOS 0.5.0: approved pure-black/charcoal visual system. */
static u32 bg = 0x050506, panel = 0x080809, ink = 0xf5f5f6, muted = 0xa1a1a5, line = 0x303033,
           accent = 0xececef, surface_high = 0x18181b, on_accent = 0x111113, selected_fill = 0x29292d;
static int dark = 1, accent_choice = 0;
#ifdef MAYOS_INSTALLED_X11
static int legacy_dark_preference=1;
#endif
enum { DESKTOP_GRADIENT, DESKTOP_SOLID, DESKTOP_GRID, DESKTOP_BING, DESKTOP_MIKU,
#ifdef MAYOS_INSTALLED_X11
       DESKTOP_FACTORY, DESKTOP_LOCAL, DESKTOP_ANIME_FIRST, DESKTOP_ANIME_LAST=DESKTOP_ANIME_FIRST+6,
#endif
       DESKTOP_STYLE_COUNT };
#ifdef MAYOS_INSTALLED_X11
static int desktop_style=DESKTOP_FACTORY;
#define MAYOS_CLASSIC_CHROME_FIXED 1
#define classic_windows 1 /* All installed wallpaper themes share the same chrome. */
static int appearance_theme=0; /* zero is MayOS; 1..7 correspond to the seven work presets. */
static u32 factory_wallpaper[W * H];
static int factory_state;
static u32 local_wallpaper[W * H];
static int local_slot=-1,local_picture_ready;
static u32 local_attempt;
#include "factory_wallpaper.h"
static const u32 *factory_frame(void) {
    if (factory_state) return factory_state>0?factory_wallpaper:NULL;
    unsigned out=0;
    for (unsigned i=0;i+2<sizeof(mayos_factory_runs);i+=3) {
        unsigned n=1u+mayos_factory_runs[i+1]+(unsigned)mayos_factory_runs[i+2]*256u;
        if (n>W*H-out) break;
        u32 shade=(u32)mayos_factory_runs[i]*0x010101u;
        while (n--) factory_wallpaper[out++]=shade;
        if (i+3==sizeof(mayos_factory_runs) && out==W*H) {
            factory_state=1;
            return factory_wallpaper;
        }
    }
    factory_state=-1;
    return NULL;
}
static int appearance_slot(int style) {
    if (style==DESKTOP_LOCAL) return 0;
    return style>=DESKTOP_ANIME_FIRST && style<=DESKTOP_ANIME_LAST ? style-DESKTOP_ANIME_FIRST+1 : -1;
}
#else
#define classic_windows 0
static int desktop_style=DESKTOP_BING;
#endif
static int pointer_size=0, show_brand=1, high_contrast=0;
static int classic_ui(void) { return classic_windows; }
/* Contrast or theme preferences are kept, but Classic is a complete light
 * appearance. High contrast always takes priority. */
static u32 ui_surface(u32 legacy,u32 classic) {
    if (!classic_ui()) return legacy;
    if (!high_contrast) return classic;
    if (classic==MAY_CLASSIC_INK || classic==MAY_CLASSIC_MUTED || classic==MAY_CLASSIC_LINE) return ink;
    if (classic==MAY_CLASSIC_SELECTION) return selected_fill;
    return panel;
}
static u32 selection_ink(void) { return classic_ui()?(high_contrast?0x000000:MAY_CLASSIC_ON_SELECTION):ink; }
static u32 hover_fill(void) { return classic_ui()?(high_contrast?panel:0xbecbd9):selected_fill; }
static char wallpaper_date[9];
static u32 daily_wallpaper[W * H];
#ifdef MAYOS_INSTALLED_X11
static int miku_wallpaper_ready;
static u32 miku_wallpaper_retry;
#endif
#ifdef MAYOS_LINUX
static int low_memory_mode(void) {
#ifdef MAYOS_INSTALLED_X11
    return 0;  /* The installed session retains wallpaper and animations. */
#else
    return memory_mb <= 256;
#endif
}
#endif
_Static_assert(W == MAY_WALLPAPER_WIDTH && H == MAY_WALLPAPER_HEIGHT, "wallpaper dimensions");
static char profile_name[21] = "may";
static enum MayLocale display_language = MAY_ZH_HANS;
static enum MayLocale language_choice = MAY_ZH_HANS;
static int language_save_failed;
#define L(key) (translations[MAY_MSG_##key][display_language])

static const char locale_file[] = "MayOS-Language.txt";
static const char locale_header[] = "MAYLANG1\n";

static int locale_record(const File *file) {
    u32 size = sizeof(locale_header) - 1;
    if (file->dir || file->size <= size || file->size >= size + 16) return 0;
    for (u32 i = 0; i < size; i++)
        if (file->data[i] != (u8)locale_header[i]) return 0;
    return 1;
}

static void locale_load(void) {
    int index = fs_find(0, locale_file);
    if (index < 0 || !locale_record(&files[index])) return;
    const File *file = &files[index];
    u32 offset = sizeof(locale_header) - 1;
    display_language = MAY_EN;
    for (int i = 0; i < MAY_LOCALE_COUNT; i++) {
        const char *tag = languages[i].tag;
        if (file->size - offset != strlen(tag)) continue;
        u32 k = 0;
        while (tag[k] && file->data[offset + k] == (u8)tag[k]) k++;
        if (!tag[k]) {
            display_language = (enum MayLocale)i;
            break;
        }
    }
    serial("MayOS: display language loaded: ");
    serial(languages[display_language].tag);
    serial("\n");
}

/* Stage a regular MayFS file so older builds retain it during updates. */
typedef struct {
    int index, created;
    u32 old_size;
    u8 old_record[sizeof(locale_header) + 16];
} LocaleEdit;

static int locale_stage(enum MayLocale locale, LocaleEdit *edit) {
    edit->index = fs_find(0, locale_file);
    if (edit->index < 0) {
        edit->index = fs_create(0, locale_file, 0);
        if (edit->index < 0) return 0;
        edit->created = 1;
    } else if (!locale_record(&files[edit->index])) {
        return 0;
    }
    File *file = &files[edit->index];
    edit->old_size = file->size;
    u32 offset = sizeof(locale_header) - 1;
    const char *tag = languages[locale].tag;
    u32 tag_size = strlen(tag);
    u32 new_size = offset + tag_size;
    memcpy(edit->old_record, file->data, new_size);
    memcpy(file->data, locale_header, offset);
    memcpy(file->data + offset, tag, tag_size);
    file->size = new_size;
    return 1;
}

static void locale_unstage(const LocaleEdit *edit) {
    if (edit->created) fs_remove(edit->index);
    else {
        File *file = &files[edit->index];
        memcpy(file->data, edit->old_record, file->size);
        file->size = edit->old_size;
    }
}

static int sync_changes(void);

static void locale_apply(void) {
    if (language_choice == display_language) return;
    language_save_failed = 0;
    if (disk_ready) {
        LocaleEdit edit = {0};
        if (!locale_stage(language_choice, &edit)) {
            language_save_failed = 1;
            return;
        }
        if (!fs_sync()) {
            locale_unstage(&edit);
            language_save_failed = 1;
            return;
        }
    }
    display_language = language_choice;
    serial("MayOS: display language applied: ");
    serial(languages[display_language].tag);
    serial("\n");
}
#ifndef MAYOS_LINUX
static const char profile_file[] = "MayOS-Profile.txt";
static const char profile_header[] = "MAYPROFILE1\n";
static int profile_character(int key) {
    return (key >= 'a' && key <= 'z') || (key >= 'A' && key <= 'Z') ||
           (key >= '0' && key <= '9') || key == '-' || key == '_';
}
static int profile_valid(const File *file) {
    u32 start = sizeof(profile_header) - 1;
    if (file->dir || file->size <= start || file->size >= start + sizeof(profile_name)) return 0;
    for (u32 i = 0; i < start; i++)
        if (file->data[i] != (u8)profile_header[i]) return 0;
    for (u32 i = start; i < file->size; i++)
        if (!profile_character(file->data[i])) return 0;
    return 1;
}
static void profile_load(void) {
    int index = fs_find(0, profile_file);
    if (index < 0 || !profile_valid(&files[index])) return;
    u32 start = sizeof(profile_header) - 1;
    u32 length = files[index].size - start;
    memcpy(profile_name, files[index].data + start, length);
    profile_name[length] = 0;
}
#endif
static int draw_clip_active, draw_clip_left, draw_clip_top, draw_clip_right, draw_clip_bottom;
/* Saved style 2 remains the legacy custom style. The source is stored separately. */
enum { POINTER_PPM, POINTER_CUR, POINTER_ANI, POINTER_ISO, POINTER_SOURCES };
static const char *const cursor_source_names[] = {"Cursor.ppm", "Cursor.cur", "Cursor.ani", "ISO"};
enum { POINTER_DARK, POINTER_LIGHT, POINTER_CUSTOM };
static int cursor_style = POINTER_LIGHT, cursor_active_source, cursor_choice = POINTER_CUR;
#ifndef MAYOS_INSTALLED_X11
static int desktop_options;
#endif
static u32 cursor_started, cursor_preview_start;
static MayCursor custom_cursor, preview_cursor;
static void draw_pointer_frame(const MayCursorFrame *frame, int x, int y, int side);
/* Parse bounded, plain-text P3 image tokens; "#..." comments are supported. */
static int cursor_ppm_int(const u8 **at, const u8 *end) {
    while (*at < end) {
        u8 ch = **at;
        if (ch == '#') {
            while (*at < end && **at != '\n') (*at)++;
        } else if (ch == ' ' || ch == '\n' || ch == '\t' || ch == '\r') {
            (*at)++;
        } else break;
    }
    if (*at >= end || **at < '0' || **at > '9') return -1;
    int n = 0;
    while (*at < end && **at >= '0' && **at <= '9') {
        n = n * 10 + (**at - '0');
        if (n > 65535) return -1;
        (*at)++;
    }
    return n;
}
static int cursor_ppm_load(MayCursor *out, int create_sample) {
    int i = fs_find(1, "Cursor.ppm");
    if (i < 0 && create_sample) {
        /* Create a sample only on explicit user selection, not at cold boot.
         * Pre-seeding files changed the original file manager row positions. */
        static const char sample[] =
            "P3\n"
            "8 8\n"
            "255\n"
            "255 0 255 255 0 255 20 184 166 20 184 166 20 184 166 20 184 166 255 0 255 255 0 255\n"
            "255 0 255 20 184 166 16 16 16 16 16 16 16 16 16 16 16 16 20 184 166 255 0 255\n"
            "20 184 166 16 16 16 255 255 255 255 255 255 255 255 255 255 255 255 16 16 16 20 184 166\n"
            "20 184 166 16 16 16 255 255 255 20 184 166 20 184 166 255 255 255 16 16 16 20 184 166\n"
            "20 184 166 16 16 16 255 255 255 20 184 166 20 184 166 255 255 255 16 16 16 20 184 166\n"
            "20 184 166 16 16 16 255 255 255 255 255 255 255 255 255 255 255 255 16 16 16 20 184 166\n"
            "255 0 255 20 184 166 16 16 16 16 16 16 16 16 16 16 16 16 20 184 166 255 0 255\n"
            "255 0 255 255 0 255 20 184 166 20 184 166 20 184 166 20 184 166 255 0 255 255 0 255\n";
        i = fs_create(1, "Cursor.ppm", 0);
        if (i < 0 || sizeof(sample) > FILE_CAP) return 0;
        copy((char *)files[i].data, sample, FILE_CAP);
        files[i].size = (u32)(sizeof(sample) - 1);
        sync_changes();
    }
    if (i < 0 || files[i].dir || files[i].size < 12 ||
        files[i].size >= FILE_CAP) return 0;
    const u8 *at = files[i].data;
    const u8 *end = at + files[i].size;
    if (at[0] != 'P' || at[1] != '3') return 0;
    at += 2;
    int width = cursor_ppm_int(&at, end);
    int height = cursor_ppm_int(&at, end);
    int peak = cursor_ppm_int(&at, end);
    if (width < 1 || width > 16 || height < 1 || height > 16 || peak != 255)
        return 0;
    MayCursorFrame *frame = &out->frames[0];
    for (int n = 0; n < width * height; n++) {
        int red = cursor_ppm_int(&at, end);
        int green = cursor_ppm_int(&at, end);
        int blue = cursor_ppm_int(&at, end);
        if (red < 0 || red > 255 || green < 0 || green > 255 ||
            blue < 0 || blue > 255) return 0;
        u32 rgb = (u32)red << 16 | (u32)green << 8 | (u32)blue;
        frame->pixels[n] = rgb == 0xff00ff ? 0 : 0xff000000u | rgb;
    }
    frame->width = (u16)width;
    frame->height = (u16)height;
    frame->hotspot_x = frame->hotspot_y = 0;
    out->count = out->steps = out->duration = 1;
    out->step_time[0] = 1;
    out->sequence[0] = 0;
    return 1;
}

static int cursor_source_load(int source, MayCursor *out, int sample) {
    out->count = out->steps = out->duration = 0;
    if (source == POINTER_PPM) return cursor_ppm_load(out, sample);
    if (source == POINTER_ISO) {
        u32 size;
        const u8 *data = platform_pointer_asset(&size);
        return may_cursor_decode(data, size, out);
    }
    int index = fs_find(1, cursor_source_names[source]);
    if (index < 0 || files[index].dir) return 0;
    const u8 *data = files[index].data;
    u32 size = files[index].size;
    if (size < 4 || (source == POINTER_CUR ? data[0] || data[1] || data[2] != 2 || data[3] :
                    data[0] != 'R' || data[1] != 'I' || data[2] != 'F' || data[3] != 'F')) return 0;
    return may_cursor_decode(data, size, out);
}

static const char pointer_record[] = "MayOS-Pointer.txt";
static const char pointer_magic[] = "MAYCUR1\n";

static int cursor_pref_valid(const File *file) {
    if (file->dir || file->size != sizeof(pointer_magic)) return 0;
    for (u32 i = 0; i < sizeof(pointer_magic) - 1; i++)
        if (file->data[i] != (u8)pointer_magic[i]) return 0;
    u8 source = file->data[sizeof(pointer_magic) - 1];
    return source >= '0' && source < '0' + POINTER_SOURCES;
}

static int cursor_source_saved(void) {
    int index = fs_find(0, pointer_record);
    return index >= 0 && cursor_pref_valid(&files[index]) ?
        files[index].data[sizeof(pointer_magic) - 1] - '0' : POINTER_PPM;
}

static int cursor_source_save(int source) {
    int index = fs_find(0, pointer_record);
    if (index < 0 && source == POINTER_PPM) return 1;
    if (index < 0) index = fs_create(0, pointer_record, 0);
    else if (!cursor_pref_valid(&files[index])) return 0;
    if (index < 0) return 0;
    memcpy(files[index].data, pointer_magic, sizeof(pointer_magic) - 1);
    files[index].data[sizeof(pointer_magic) - 1] = (u8)('0' + source);
    files[index].size = sizeof(pointer_magic);
    return 1;
}

static void cursor_select(int source, int sample) {
    cursor_choice = source;
    cursor_preview_start = ticks;
    cursor_source_load(source, &preview_cursor, sample);
}
#ifdef MAYOS_INSTALLED_X11
/* Temporary scale is visual only. Even unrelated preference snapshots
 * must continue to use the last accepted selection. */
static int trial_old_scale = -1;
#endif
#define MAYOS_PREFS_MAGIC 0x4d505246u
static int preferences_save(void) {
    MayDisplayInfo display_info;
    display_get_info(&display_info);
#ifdef MAYOS_INSTALLED_X11
    if (trial_old_scale >= 0) display_info.scale_mode = trial_old_scale;
#endif
    u32 raw[8] = {MAYOS_PREFS_MAGIC,
#ifdef MAYOS_INSTALLED_X11
                  (u32)legacy_dark_preference,
#else
                  (u32)dark,
#endif
                  (u32)accent_choice,
                  (u32)desktop_style, (u32)pointer_size, (u32)show_brand,
                  (u32)high_contrast | ((u32)cursor_style << 8) |
                      ((u32)display_info.scale_mode << 16)
#ifdef MAYOS_INSTALLED_X11
                      | ((u32)appearance_theme << 24)
#endif
                      , 1};
    /* Linux and diskless MayKernel keep the new values for this session. */
    return fs_prefs_write((const u8 *)raw, sizeof(raw));
}
static void preferences_load(void) {
    u32 raw[8];
#ifdef MAYOS_INSTALLED_X11
    const u32 supported_flags=0x7030301u;
#else
    const u32 supported_flags=0x30301u;
#endif
    if (!fs_prefs_read((u8 *)raw, sizeof(raw)) || raw[0] != MAYOS_PREFS_MAGIC ||
        raw[7] != 1 || raw[1] > 1 || raw[2] >= 7 || raw[3] >= DESKTOP_STYLE_COUNT ||
        raw[4] >= 3 || raw[5] > 1 || (raw[6] & ~supported_flags) != 0 ||
        ((raw[6] >> 8) & 3u) >= 3)
        return;
    dark = (int)raw[1];
#ifdef MAYOS_INSTALLED_X11
    legacy_dark_preference=dark;
#endif
    accent_choice = (int)raw[2];
    desktop_style = (int)raw[3];
#ifdef MAYOS_INSTALLED_X11
    appearance_theme=(int)((raw[6]>>24)&7u);
    if (desktop_style<=DESKTOP_GRID || (desktop_style==DESKTOP_BING && !platform_bing_is_enabled()))
        desktop_style=DESKTOP_FACTORY;
#else
    if (desktop_style == DESKTOP_MIKU) desktop_style = DESKTOP_GRADIENT;
#endif
    pointer_size = (int)raw[4];
    show_brand = (int)raw[5];
    high_contrast = (int)(raw[6] & 1u);
    cursor_style = (int)((raw[6] >> 8) & 3u);
    display_set_scale_mode((int)((raw[6] >> 16) & 3u));
    if (cursor_style == POINTER_CUSTOM) {
        cursor_active_source = cursor_source_saved();
        if (cursor_source_load(cursor_active_source, &custom_cursor, 0)) {
            cursor_started = ticks;
            serial("MayOS: custom pointer restored: ");
            serial(cursor_source_names[cursor_active_source]);
            serial("\n");
        } else {
            cursor_style = POINTER_LIGHT;
            serial("MayOS: custom pointer unavailable; using default\n");
        }
    }
    serial("MayOS: desktop preferences applied\n");
}
static void preferences_reset(void) {
    dark = 1;
    accent_choice = 0;
    show_brand = 1;
#ifdef MAYOS_INSTALLED_X11
    /* Appearance reset never disables accessibility, deletes imports, or scales the display. */
    platform_bing_disable();
    appearance_theme=0;
    desktop_style=DESKTOP_FACTORY;
    wallpaper_date[0]=0;
#else
    high_contrast=0;
    desktop_style = 0;
    pointer_size = 0;
    cursor_style = POINTER_LIGHT;
    display_set_scale_mode(0);
#endif
    preferences_save();
}
static void rect(int x, int y, int w, int h, u32 c) {
    if (x < 0) {
        w += x;
        x = 0;
    }
    if (y < 0) {
        h += y;
        y = 0;
    }
    if (x + w > W)
        w = W - x;
    if (y + h > H)
        h = H - y;
    if (draw_clip_active) {
        if (x < draw_clip_left) { w -= draw_clip_left - x; x = draw_clip_left; }
        if (y < draw_clip_top) { h -= draw_clip_top - y; y = draw_clip_top; }
        if (x + w > draw_clip_right) w = draw_clip_right - x;
        if (y + h > draw_clip_bottom) h = draw_clip_bottom - y;
    }
    if (w <= 0 || h <= 0)
        return;
    for (int j = y; j < y + h; j++)
        for (int i = x; i < x + w; i++)
            pixels[j * W + i] = c;
}
#if !defined(MAYOS_LINUX) || defined(MAYOS_INSTALLED_X11)
static void border(int x, int y, int w, int h, u32 c) {
    rect(x, y, w, 1, c);
    rect(x, y + h - 1, w, 1, c);
    rect(x, y, 1, h, c);
    rect(x + w - 1, y, 1, h, c);
}
#endif
static void roundrect(int x, int y, int w, int h, u32 c) {
    /* M3 medium-radius surface. No anti-aliasing or external dependencies. */
    int r = 10;
    if (w < 2 * r || h < 2 * r) {
        r = (w < h ? w : h) / 4;
    }
    if (r < 1) { rect(x, y, w, h, c); return; }
    rect(x + r, y, w - 2 * r, h, c);
    rect(x, y + r, r, h - 2 * r, c);
    rect(x + w - r, y + r, r, h - 2 * r, c);
    for (int yy = 0; yy < r; yy++)
        for (int xx = 0; xx < r; xx++) {
            int dx = r - xx - 1, dy = r - yy - 1;
            if (dx * dx + dy * dy <= r * r) {
                rect(x + xx, y + yy, 1, 1, c);
                rect(x + w - 1 - xx, y + yy, 1, 1, c);
                rect(x + xx, y + h - 1 - yy, 1, 1, c);
                rect(x + w - 1 - xx, y + h - 1 - yy, 1, 1, c);
            }
        }
}
static void circle(int cx, int cy, int r, u32 c) {
    for (int y = -r; y <= r; y++)
        for (int x = -r; x <= r; x++)
            if (x * x + y * y <= r * r)
                rect(cx + x, cy + y, 1, 1, c);
}
static int glyph(int c) {
    int lo = 0, hi = FONT_COUNT - 1;
    while (lo <= hi) {
        int m = (lo + hi) / 2;
        if (font_code[m] == c)
            return m;
        if (font_code[m] < c)
            lo = m + 1;
        else
            hi = m - 1;
    }
    return -1;
}
static int glyph_width(int c) {
    return c < 0x250 || c == 0x2019 ? 8 : 16;
}
typedef struct {
    const u8 *pixels;
    int packed;
} MayGlyph;
static MayGlyph glyph_pixels(int cp, enum MayLocale locale) {
    int glyph_id = glyph(cp);
    if (glyph_id < 0) {
        int lo = 0, hi = (int)(sizeof(ime_glyph_codes) / sizeof(ime_glyph_codes[0])) - 1;
        while (lo <= hi) {
            int mid = lo + (hi - lo) / 2;
            if (ime_glyph_codes[mid] == cp) return (MayGlyph){ime_glyphs[mid], 1};
            if (ime_glyph_codes[mid] < cp) lo = mid + 1;
            else hi = mid - 1;
        }
        /* The font atlas is bounded. Keep the actual UTF-8 intact on disk. */
        return (MayGlyph){font_bits[31], 0};
    }
    if (locale == MAY_JA && font_ja_index[glyph_id])
        return (MayGlyph){font_ja_bits[font_ja_index[glyph_id]], 0};
    if (locale == MAY_KO && font_ko_index[glyph_id])
        return (MayGlyph){font_ko_bits[font_ko_index[glyph_id]], 0};
    if (locale == MAY_ZH_HANT && font_tw_index[glyph_id])
        return (MayGlyph){font_tw_bits[font_tw_index[glyph_id]], 0};
    return (MayGlyph){font_bits[glyph_id], 0};
}
static u8 glyph_alpha(MayGlyph glyph, int index) {
    if (!glyph.packed) return glyph.pixels[index];
    return ((glyph.pixels[index / 4] >> (6 - 2 * (index % 4))) & 3) * 85;
}
/* Only the installed desktop's clipped client area uses compact metrics.
 * The frame, system menus and Dock render outside this scope. Layout and
 * input use the same constants even when an event occurs between frames. */
#ifdef MAYOS_INSTALLED_X11
#define APP_PX(n) (((n) * 9 + 5) / 10)
#define COMPACT_CONTENT draw_clip_active
#else
#define APP_PX(n) (n)
#define COMPACT_CONTENT 0
#endif
enum { APP_CELL = APP_PX(8), APP_LINE = APP_PX(22), APP_GLYPH_HEIGHT = APP_PX(20) };

static int app_advance(int cp) { return glyph_width(cp) / 8 * APP_CELL; }

static int text_width(const char *s) {
    int width = 0;
    while (*s) {
        unsigned cp = may_utf8_next(&s);
        width += COMPACT_CONTENT ? app_advance(cp) : glyph_width(cp);
    }
    return width;
}
static u32 blend(u32 b, u32 f, u32 a) {
    u32 r = (((b >> 16 & 255) * (255 - a) + (f >> 16 & 255) * a) / 255),
        g = (((b >> 8 & 255) * (255 - a) + (f >> 8 & 255) * a) / 255),
        v = (((b & 255) * (255 - a) + (f & 255) * a) / 255);
    return r << 16 | g << 8 | v;
}
/* Radius-aware antialiased native surfaces; same code path on MayKernel and Linux. */
static void soft_roundrect(int x, int y, int w, int h, int radius, u32 c) {
    if (w <= 0 || h <= 0) return;
    int r = radius;
    if (r > w / 2) r = w / 2;
    if (r > h / 2) r = h / 2;
    if (!r) { rect(x, y, w, h, c); return; }
    rect(x + r, y, w - 2 * r, h, c);
    rect(x, y + r, r, h - 2 * r, c);
    rect(x + w - r, y + r, r, h - 2 * r, c);
    for (int yy = 0; yy < r; yy++)
        for (int xx = 0; xx < r; xx++) {
            int dx = r - xx - 1, dy = r - yy - 1;
            int samples = 0;
            for (int sy = 0; sy < 2; sy++)
                for (int sx = 0; sx < 2; sx++) {
                    int u = dx * 2 + sx, v = dy * 2 + sy;
                    if (u*u + v*v <= 4*r*r) samples++;
                }
            if (!samples) continue;
            int xs[2] = {x + xx, x + w - 1 - xx};
            int ys[2] = {y + yy, y + h - 1 - yy};
            for (int j = 0; j < 2; j++)
                for (int i = 0; i < 2; i++) {
                    int px = xs[i], py = ys[j];
                    if (px < 0 || py < 0 || px >= W || py >= H) continue;
                    u32 *dst = &pixels[py * W + px];
                    *dst = samples == 4 ? c : blend(*dst, c, (u32)samples * 255 / 4);
                }
        }
}
/* Rectangular controls with a shallow keyline and top/bottom bevel. Draw
 * only UI surfaces, never the image/icon primitive or the wallpaper. */
static void ui_rect(int x,int y,int w,int h,int r,u32 c) {
    if (classic_ui()) rect(x,y,w,h,c);
    else soft_roundrect(x,y,w,h,r,c);
}
static void ui_bevel(int x,int y,int w,int h,u32 fill,int recess) {
    if(w<=0 || h<=0) return;
    u32 hi=high_contrast?ink:MAY_CLASSIC_HIGHLIGHT, hi2=high_contrast?ink:MAY_CLASSIC_BEVEL_LIGHT;
    u32 lo=high_contrast?ink:MAY_CLASSIC_SHADOW, lo2=high_contrast?muted:MAY_CLASSIC_LINE;
    rect(x,y,w,h,fill);
    if(w<4 || h<4) return;
    rect(x,y,w,1,recess?lo:hi); rect(x,y,1,h,recess?lo:hi);
    rect(x,y+h-1,w,1,recess?hi:lo);rect(x+w-1,y,1,h,recess?hi:lo);
    rect(x+1,y+1,w-2,1,recess?lo2:hi2);rect(x+1,y+1,1,h-2,recess?lo2:hi2);
    rect(x+1,y+h-2,w-2,1,recess?hi2:lo2);rect(x+w-2,y+1,1,h-2,recess?hi2:lo2);
}
static void ui_card(int x, int y, int w, int h, int r, u32 fill) {
    if (classic_ui()) {
        ui_bevel(x,y,w,h,fill,fill==bg || fill==selected_fill);
        return;
    }
    soft_roundrect(x, y, w, h, r, line);
    soft_roundrect(x + 1, y + 1, w - 2, h - 2, r - 1, fill);
}
#ifndef MAYOS_LINUX
/* Independently implemented software RGBA renderer for MayKernel game artwork.
   Pixel data is packed from the unchanged original WebP source at build time. */
static void maygame_blit(int x,int y,int width,int height,
                         const u8 *rgba,int srcw,int srch) {
    if(!rgba||width<=0||height<=0||srcw<=0||srch<=0)return;
    for(int dy=0;dy<height;dy++){
        int py=y+dy;
        if(py<0||py>=H)continue;
        int sy=(dy*srch)/height;
        for(int dx=0;dx<width;dx++){
            int px=x+dx;
            if(px<0||px>=W)continue;
            int sx=(dx*srcw)/width;
            const u8 *source=rgba+((u32)sy*(u32)srcw+(u32)sx)*4u;
            u32 alpha=source[3];
            if(!alpha)continue;
            u32 color=((u32)source[0]<<16)|((u32)source[1]<<8)|(u32)source[2];
            if(alpha==255) pixels[py*W+px]=color;
            else pixels[py*W+px]=blend(pixels[py*W+px],color,alpha);
        }
    }
}
#endif
/* Sample the alpha atlas directly into the framebuffer. Do not scale a
 * finished window: borders, media, charts and the pointer stay pixel-aligned. */
#ifdef MAYOS_INSTALLED_X11
static void app_glyph(int x, int y, MayGlyph bits, int stride, int sw, int sh,
                      int width, int height, u32 color) {
    if (width < 1 || height < 1) return;
    int step_x = (sw << 8) / width, step_y = (sh << 8) / height;
    for (int j = 0; j < height; ++j) {
        int py = y + j;
        if (py < 0 || py >= H || (draw_clip_active && (py < draw_clip_top || py >= draw_clip_bottom))) continue;
        int fy = j * step_y + step_y / 2 - 128;
        if (fy < 0) fy = 0;
        int sy = fy >> 8, sy1 = sy + 1 < sh ? sy + 1 : sy;
        fy &= 255;
        for (int i = 0; i < width; ++i) {
            int px = x + i;
            if (px < 0 || px >= W || (draw_clip_active && (px < draw_clip_left || px >= draw_clip_right))) continue;
            int fx = i * step_x + step_x / 2 - 128;
            if (fx < 0) fx = 0;
            int sx = fx >> 8, sx1 = sx + 1 < sw ? sx + 1 : sx;
            fx &= 255;
            unsigned top = glyph_alpha(bits, sy * stride + sx) * (256 - fx)
                         + glyph_alpha(bits, sy * stride + sx1) * fx;
            unsigned bottom = glyph_alpha(bits, sy1 * stride + sx) * (256 - fx)
                            + glyph_alpha(bits, sy1 * stride + sx1) * fx;
            unsigned alpha = (top * (256 - fy) + bottom * fy + 32768) >> 16;
            if (alpha) pixels[py * W + px] = blend(pixels[py * W + px], color, alpha);
        }
    }
}
#endif

static int text_face(int x, int y, const char *s, u32 color, enum MayLocale locale) {
    int start = x;
    while (*s) {
        int c = may_utf8_next(&s);
        if (c == '\n') {
            y += COMPACT_CONTENT ? APP_LINE : 22;
            x = start;
            continue;
        }
        MayGlyph bits = glyph_pixels(c, locale);
        int width = glyph_width(c);
#ifdef MAYOS_INSTALLED_X11
        if (COMPACT_CONTENT) {
            app_glyph(x, y, bits, 16, width, 20, app_advance(c), APP_GLYPH_HEIGHT, color);
            x += app_advance(c);
            continue;
        }
#endif
        for (int j = 0; j < 20; j++)
            for (int i = 0; i < width; i++) {
                int px = x + i, py = y + j;
                if (px >= 0 && px < W && py >= 0 && py < H &&
                    (!draw_clip_active || (px >= draw_clip_left && px < draw_clip_right &&
                                           py >= draw_clip_top && py < draw_clip_bottom))) {
                    u8 a = glyph_alpha(bits, j * 16 + i);
                    if (a)
                        pixels[py * W + px] = blend(pixels[py * W + px], color, a);
                }
            }
        x += width;
    }
    return x;
}
static int text(int x, int y, const char *s, u32 color) {
    return text_face(x, y, s, color, display_language);
}
static void center_text(int x, int width, int y, const char *s, u32 color) {
    text(x + (width - text_width(s)) / 2, y, s, color);
}

#ifdef MAYOS_INSTALLED_X11
/* Display-only backing for desktop file and portable-link captions. Keep the
 * normal text raster/origin, input cells, and high-contrast mode intact. */
enum { CAPTION_CORE_ALPHA = 200, CAPTION_SHADE_ALPHA = 196 };
static const u16 desktop_caption_srgb[256] = {
    0, 20, 40, 60, 80, 99, 119, 139, 159, 179, 199, 219,
    241, 264, 288, 313, 340, 367, 396, 427, 458, 491, 526, 562,
    599, 637, 677, 718, 761, 805, 851, 898, 947, 997, 1048, 1101,
    1156, 1212, 1270, 1330, 1391, 1453, 1517, 1583, 1651, 1720, 1790, 1863,
    1937, 2013, 2090, 2170, 2250, 2333, 2418, 2504, 2592, 2681, 2773, 2866,
    2961, 3058, 3157, 3258, 3360, 3464, 3570, 3678, 3788, 3900, 4014, 4129,
    4247, 4366, 4488, 4611, 4736, 4864, 4993, 5124, 5257, 5392, 5530, 5669,
    5810, 5953, 6099, 6246, 6395, 6547, 6700, 6856, 7014, 7174, 7335, 7500,
    7666, 7834, 8004, 8177, 8352, 8528, 8708, 8889, 9072, 9258, 9445, 9635,
    9828, 10022, 10219, 10417, 10619, 10822, 11028, 11235, 11446, 11658, 11873, 12090,
    12309, 12530, 12754, 12980, 13209, 13440, 13673, 13909, 14146, 14387, 14629, 14874,
    15122, 15371, 15623, 15878, 16135, 16394, 16656, 16920, 17187, 17456, 17727, 18001,
    18277, 18556, 18837, 19121, 19407, 19696, 19987, 20281, 20577, 20876, 21177, 21481,
    21787, 22096, 22407, 22721, 23038, 23357, 23678, 24002, 24329, 24658, 24990, 25325,
    25662, 26001, 26344, 26688, 27036, 27386, 27739, 28094, 28452, 28813, 29176, 29542,
    29911, 30282, 30656, 31033, 31412, 31794, 32179, 32567, 32957, 33350, 33745, 34143,
    34544, 34948, 35355, 35764, 36176, 36591, 37008, 37429, 37852, 38278, 38706, 39138,
    39572, 40009, 40449, 40891, 41337, 41785, 42236, 42690, 43147, 43606, 44069, 44534,
    45002, 45473, 45947, 46423, 46903, 47385, 47871, 48359, 48850, 49344, 49841, 50341,
    50844, 51349, 51858, 52369, 52884, 53401, 53921, 54445, 54971, 55500, 56032, 56567,
    57105, 57646, 58190, 58737, 59287, 59840, 60396, 60955, 61517, 62082, 62650, 63221,
    63795, 64372, 64952, 65535,
};
static u32 desktop_caption_luma(u32 rgb) {
    return (2126u * desktop_caption_srgb[rgb >> 16 & 255] +
            7152u * desktop_caption_srgb[rgb >> 8 & 255] +
             722u * desktop_caption_srgb[rgb & 255] + 5000u) / 10000u;
}
static int desktop_caption_has_contrast(u32 background, u32 foreground) {
    u32 a = desktop_caption_luma(background);
    /* Measure a solid stroke core, not the nominal ink on the backdrop. */
    u32 b = desktop_caption_luma(blend(background, foreground, CAPTION_CORE_ALPHA));
    u32 lo = a < b ? a : b, hi = a < b ? b : a;
    /* Q16 luminance, WCAG-type ratio plus a small fixed-point margin. */
    return 20u * (hi + 3277u) >= 91u * (lo + 3277u);
}
static int desktop_caption_clip(int *l, int *t, int *r, int *b) {
    if (*l < 0) *l = 0;
    if (*t < 0) *t = 0;
    if (*r > W) *r = W;
    if (*b > H) *b = H;
    if (draw_clip_active) {
        if (*l < draw_clip_left) *l = draw_clip_left;
        if (*t < draw_clip_top) *t = draw_clip_top;
        if (*r > draw_clip_right) *r = draw_clip_right;
        if (*b > draw_clip_bottom) *b = draw_clip_bottom;
    }
    return *l < *r && *t < *b;
}
static void desktop_caption_backing(int x, int y, int width, int height, u32 foreground) {
    int l = x, t = y, r = x + width, b = y + height;
    if (!desktop_caption_clip(&l, &t, &r, &b)) return;
    int needed = 0;
    for (int py = t; !needed && py < b; ++py)
        for (int px = l; px < r; ++px)
            if (!desktop_caption_has_contrast(pixels[py * W + px], foreground)) {
                needed = 1;
                break;
            }
    if (!needed) return;
    /* Choose the neutral with the better available contrast. Rounded padding
     * stays outside the glyph bounds, so it never weakens a stroke core. */
    u32 backing = desktop_caption_luma(foreground) >= 11740u ? 0x000000 : 0xffffff;
    l = x - 3; t = y - 1; r = x + width + 3; b = y + height + 1;
    if (!desktop_caption_clip(&l, &t, &r, &b)) return;
    for (int py = t; py < b; ++py) {
        int edge = py == y - 1 || py == y + height;
        int first = l, past = r;
        if (edge && first < x - 1) first = x - 1;
        if (edge && past > x + width + 1) past = x + width + 1;
        for (int px = first; px < past; ++px) {
            u32 *dst = &pixels[py * W + px];
            *dst = blend(*dst, backing, edge ? CAPTION_SHADE_ALPHA / 2 : CAPTION_SHADE_ALPHA);
        }
    }
}
static void desktop_caption_shade(int x, int y, const char *s, u32 foreground) {
    if (high_contrast) return;
    const int advance_y = COMPACT_CONTENT ? APP_LINE : 22;
    const int height = COMPACT_CONTENT ? APP_GLYPH_HEIGHT : 20;
    int width = 0;
    /* Match the same UTF-8 advances and existing line breaks as text_face. */
    while (*s) {
        int c = may_utf8_next(&s);
        if (c == '\n') {
            if (width) desktop_caption_backing(x, y, width, height, foreground);
            y += advance_y;
            width = 0;
        } else {
            width += COMPACT_CONTENT ? app_advance(c) : glyph_width(c);
        }
    }
    if (width) desktop_caption_backing(x, y, width, height, foreground);
}
static void desktop_caption(int x, int y, const char *s) {
    desktop_caption_shade(x, y, s, ink);
    text(x, y, s, ink);
}
#endif

#ifdef MAYOS_TASK_MANAGER
static void reference_text(int x, int y, const char *s, u32 color, int title);
void may_task_text(int x, int y, const char *label, u32 color) {
    reference_text(x, y - 2, label, color, 2);
}
void may_task_status(int x, int y, u32 status, u32 color) {
    static const char *const en[] = {"Sampling...", "No device detected", "Cannot read counters", "No GPU usage counter"};
    static const char *const zh[] = {"正在采样", "未检测到设备", "无法读取计数器", "驱动未提供占用率"};
    if (status >= sizeof(en) / sizeof(en[0])) return;
    if (display_language == MAY_ZH_HANS || display_language == MAY_ZH_HANT)
        text(x, y, zh[status], color);
    else
        reference_text(x, y - 2, en[status], color, 2);
}
void may_task_heading(int x, int y, const char *label, u32 color) {
    reference_text(x, y - 4, label, color, 1);
}
void may_task_cpu_name(char *destination, u32 size) {
    copy(destination, cpu_name, size);
}
void may_task_gpu_name(char *destination, u32 size) {
#ifdef MAYOS_LINUX
    copy(destination, "DRM graphics", size);
#else
    for (int index = 0; index < pci_device_count(); index++) {
        const PciDevice *device = pci_device_at(index);
        if (device->class_code != 3) continue;
        char label[32] = "PCI ";
        static const char hex[] = "0123456789ABCDEF";
        for (int i = 0; i < 4; i++) {
            label[4 + i] = hex[(device->vendor_id >> (12 - i * 4)) & 15];
            label[9 + i] = hex[(device->device_id >> (12 - i * 4)) & 15];
        }
        label[8] = ':';
        copy(destination, label, size);
        return;
    }
    copy(destination, "Firmware framebuffer", size);
#endif
}
void may_task_selected_device(u32 index) {
    static const char *const devices[] = {"CPU", "Memory", "Disk", "Network", "GPU"};
    if (index >= sizeof(devices) / sizeof(devices[0])) return;
    serial("MayOS Task Manager: showing ");
    serial(devices[index]);
    serial("\n");
}
void may_task_rect(int x, int y, int w, int h, u32 color) {
    rect(x, y, w, h, color);
}
void may_task_card(int x, int y, int w, int h, int radius, u32 color) {
    ui_rect(x,y,w,h,radius,color);
}
#endif

enum { BOOT_LOG_ROWS = 8, BOOT_LOG_WIDTH = 106 };
static char boot_lines[BOOT_LOG_ROWS][BOOT_LOG_WIDTH + 1];
static char boot_line[BOOT_LOG_WIDTH + 1];
static unsigned int boot_line_length, boot_log_count;
static int boot_log_closed;
static u32 boot_splash_started;
static const char *boot_splash_kernel;

void boot_splash_log(const char *message) {
    if (boot_log_closed) return;
    for (; *message; message++) {
        unsigned char ch = (unsigned char)*message;
        if (ch == '\r') continue;
        if (ch == '\n') {
            if (!boot_line_length) continue;
            boot_line[boot_line_length] = 0;
            if (boot_log_count == BOOT_LOG_ROWS) {
                for (unsigned int i = 1; i < BOOT_LOG_ROWS; i++)
                    memcpy(boot_lines[i - 1], boot_lines[i], sizeof(boot_line));
                boot_log_count--;
            }
            copy(boot_lines[boot_log_count++], boot_line, sizeof(boot_line));
            boot_line_length = 0;
        } else if (boot_line_length < BOOT_LOG_WIDTH) {
            boot_line[boot_line_length++] = ch == '\t' ? ' ' : (ch < 32 || ch > 126 ? '?' : (char)ch);
        }
    }
}

static void boot_draw_mask(int left, int top, int width, int height,
                           const u8 *mask, u32 foreground) {
    for (int y = 0; y < height; y++)
        for (int x = 0; x < width; x++)
            pixels[(top + y) * W + left + x] =
                blend(0, foreground, mask[y * width + x]);
}

static void boot_draw_screen(const char *message, int show_log) {
    rect(0, 0, W, H, 0);
    if (show_log) {
        text(199, 167, "Startup log", MAY_DARK_INK);
        text(908, 167, boot_splash_kernel, MAY_DARK_MUTED);
        soft_roundrect(174, 203, 932, 255, 16, MAY_DARK_LINE);
        soft_roundrect(175, 204, 930, 253, 15, MAY_DARK_PANEL);
        for (unsigned int i = 0; i < boot_log_count; i++)
            text(199, 223 + (int)i * 25, boot_lines[i], MAY_DARK_MUTED);
        text(199, 469, message, MAY_DARK_MUTED);
    } else {
        boot_draw_mask((W - BOOT_LOGO_W) / 2, (H - BOOT_LOGO_H) / 2 - 46,
                       BOOT_LOGO_W, BOOT_LOGO_H, boot_logo, MAY_DARK_INK);
    }
    if (show_log) center_text(0, W, 673, "Tab  ·  MayOS", MAY_DARK_MUTED);
    present(pixels);
}

void boot_splash_step(const char *message) {
    if (boot_splash_kernel && !boot_log_closed) boot_draw_screen(message, 0);
}

void boot_splash_begin(const char *kernel) {
    boot_splash_kernel = kernel;
    boot_splash_started = ticks;
    boot_splash_step("Framebuffer ready");
    serial("MayOS: startup splash ready\n");
}

void boot_splash_finish(const char *message) {
    boot_splash_step(message);
    serial("MayOS: startup splash complete\n");
    u32 completed = ticks;
    int show_log = 0, x = W / 2, y = H / 2, mouse = 0;
    while (ticks - boot_splash_started < 130 || ticks - completed < 60) {
        int key = 0;
        if (input_poll(&x, &y, &mouse, &key) && key == '\t') {
            show_log = !show_log;
            boot_draw_screen(message, show_log);
        }
        platform_idle();
    }
    boot_log_closed = 1;
}

#ifndef MAYOS_LINUX
static int large_text(int x, int y, const char *s, u32 color) {
    while (*s) {
        int c = may_utf8_next(&s), width = glyph_width(c);
        MayGlyph bits = glyph_pixels(c, display_language);
        for (int j = 0; j < 20; j++)
            for (int i = 0; i < width; i++) {
                u8 a = glyph_alpha(bits, j * 16 + i);
                if (a)
                    for (int yy = 0; yy < 2; yy++)
                        for (int xx = 0; xx < 2; xx++) {
                            int px = x + i * 2 + xx, py = y + j * 2 + yy;
                            if (px >= 0 && px < W && py >= 0 && py < H &&
                                (!draw_clip_active || (px >= draw_clip_left && px < draw_clip_right &&
                                                       py >= draw_clip_top && py < draw_clip_bottom)))
                                pixels[py * W + px] = blend(pixels[py * W + px], color, a);
                        }
            }
        x += width * 2;
    }
    return x;
}
#endif
/* Smooth 3:2 text scaling for the monochrome UI's primary headings.
 * Bilinear alpha interpolation, drawn into the native framebuffer. */
static int heading_text(int x, int y, const char *s, u32 color) {
    while (*s) {
        int cp = may_utf8_next(&s);
        MayGlyph bits = glyph_pixels(cp, display_language);
        int src_width = glyph_width(cp);
        int out_width = src_width * 3 / 2;
#ifdef MAYOS_INSTALLED_X11
        if (COMPACT_CONTENT) {
            app_glyph(x, y, bits, 16, src_width, 20, APP_PX(out_width), APP_PX(30), color);
            x += APP_PX(out_width);
            continue;
        }
#endif
        for (int py = 0; py < 30; py++) {
            int sy = py * 2 / 3, fy = (py * 2) % 3;
            int sy1 = sy + 1 < 20 ? sy + 1 : sy;
            for (int px = 0; px < out_width; px++) {
                int sx = px * 2 / 3, fx = (px * 2) % 3;
                int sx1 = sx + 1 < src_width ? sx + 1 : sx;
            int a00 = glyph_alpha(bits, sy * 16 + sx);
            int a10 = glyph_alpha(bits, sy * 16 + sx1);
            int a01 = glyph_alpha(bits, sy1 * 16 + sx);
            int a11 = glyph_alpha(bits, sy1 * 16 + sx1);
                u32 a = (u32)(a00 * (3 - fx) * (3 - fy) +
                              a10 * fx * (3 - fy) +
                              a01 * (3 - fx) * fy +
                              a11 * fx * fy) / 9;
                int dx = x + px, dy = y + py;
                if (a && dx >= 0 && dy >= 0 && dx < W && dy < H &&
                    (!draw_clip_active || (dx >= draw_clip_left && dx < draw_clip_right &&
                                           dy >= draw_clip_top && dy < draw_clip_bottom)))
                    pixels[dy * W + dx] = blend(pixels[dy * W + dx], color, a);
            }
        }
        x += out_width;
    }
    return x;
}
/* Separate proportional Sans alpha atlas; generated from installed
 * DejaVu Sans at BUILD TIME. No font engine or browser in MayKernel runtime.
 * One fixed baseline for every glyph avoids uneven letter heights. */
static int reference_font_glyph(int codepoint) {
    int lo = 0, hi = PREMIUM_FONT_COUNT - 1;
    while (lo <= hi) {
        int middle = (lo + hi) / 2;
        if (premium_font_code[middle] == codepoint) return middle;
        if (premium_font_code[middle] < codepoint) lo = middle + 1;
        else hi = middle - 1;
    }
    return -1;
}
static int reference_font_width(const char *s, int title) {
    int total = 0;
    while (*s) {
        int codepoint = may_utf8_next(&s), g = reference_font_glyph(codepoint);
        int advance = g >= 0 ? (title ? premium_title_advance[g] : premium_body_advance[g]) : 12;
        total += COMPACT_CONTENT ? APP_PX(advance) : advance;
    }
    return total;
}
static void reference_text(int x, int y, const char *s, u32 color, int title) {
    int small = title == 2, large = title == 1;
    int stride = large ? 36 : 28, height = large ? 40 : small ? 23 : 30;
    while (*s) {
        int codepoint = may_utf8_next(&s), g = reference_font_glyph(codepoint);
        if (g < 0) { x += COMPACT_CONTENT ? APP_PX(12) : 12; continue; }
        const u8 *bitmap = large ? premium_title_bitmap[g] : premium_body_bitmap[g];
        int advance = large ? premium_title_advance[g] : premium_body_advance[g];
#ifdef MAYOS_INSTALLED_X11
        if (COMPACT_CONTENT) {
            int source_width = advance + 3 < stride ? advance + 3 : stride;
            int drawn = small ? (source_width * 3 + 2) / 4 : source_width;
            app_glyph(x, y, (MayGlyph){bitmap, 0}, stride, source_width, large ? 40 : 30,
                      APP_PX(drawn), APP_PX(height), color);
            x += APP_PX(small ? (advance * 3 + 2) / 4 : advance);
            continue;
        }
#endif
        if (small) advance = (advance * 3 + 2) / 4;
        for (int yy = 0; yy < height; yy++) {
            int py = y + yy;
            if (py < 0 || py >= H ||
                (draw_clip_active && (py < draw_clip_top || py >= draw_clip_bottom))) continue;
            for (int xx = 0; xx < stride && xx < advance + 3; xx++) {
                int px = x + xx;
                if (px < 0 || px >= W ||
                    (draw_clip_active && (px < draw_clip_left || px >= draw_clip_right))) continue;
                int source_y = small ? yy * 4 / 3 : yy;
                int source_x = small ? xx * 4 / 3 : xx;
                u8 alpha = bitmap[source_y * stride + source_x];
                if (alpha)
                    pixels[py * W + px] = blend(pixels[py * W + px], color, alpha);
            }
        }
        x += advance;
    }
}
static void reference_right_label(int right, int y, const char *label, u32 color) {
    reference_text(right - reference_font_width(label, 0), y, label, color, 0);
}
#ifndef MAYOS_LINUX
static void reference_monitor_icon(int x, int y, u32 color, u32 background) {
    /* A flat outlined monitor, matching the supplied reference instead
       of an unrelated Settings gear icon. */
    soft_roundrect(x, y, 25, 20, 4, color);
    soft_roundrect(x + 2, y + 2, 21, 16, 2, background);
    rect(x + 11, y + 20, 3, 3, color);
    rect(x + 7, y + 23, 11, 2, color);
}
#endif
static void numtext(int x, int y, u32 n, u32 c) {
    char b[16];
    number(b, n);
    text(x, y, b, c);
}
static int inside(int px, int py, int x, int y, int w, int h) {
    return px >= x && py >= y && px < x + w && py < y + h;
}
/* Locally rasterized Material-style outline symbols. No emoji or icon font. */
static void stroke(int x0, int y0, int x1, int y1, int thickness, u32 c) {
    int dx = x1 > x0 ? x1 - x0 : x0 - x1;
    int dy = y1 > y0 ? y1 - y0 : y0 - y1;
    int sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
    int err = dx - dy;
    for (;;) {
        rect(x0 - thickness / 2, y0 - thickness / 2, thickness, thickness, c);
        if (x0 == x1 && y0 == y1) break;
        int e2 = err * 2;
        if (e2 > -dy) { err -= dy; x0 += sx; }
        if (e2 < dx) { err += dx; y0 += sy; }
    }
}
#ifndef MAYOS_LINUX
static void ring(int cx, int cy, int r, int thickness, u32 c) {
    if (r < 1) return;
    int inner = r - thickness, rr = r * r, ii = inner * inner;
    for (int yy = -r; yy <= r; yy++)
        for (int xx = -r; xx <= r; xx++) {
            int d = xx * xx + yy * yy;
            if (d <= rr && (inner < 0 || d >= ii))
                rect(cx + xx, cy + yy, 1, 1, c);
        }
}
static void document_symbol(int x, int y, int size, u32 color);
#endif
#ifdef MAYOS_LINUX
/* Translate shared desktop roles to the approved Linux64 artwork. */
static const unsigned char linux_icon_roles[] = {
    LINUX_ICON_FOLDER, LINUX_ICON_SETTINGS, LINUX_ICON_TERMINAL, LINUX_ICON_TRASH,
    LINUX_ICON_EXPLORER, LINUX_ICON_EDITOR, LINUX_ICON_APPS, LINUX_ICON_NOTIFICATIONS,
    LINUX_ICON_WIFI, LINUX_ICON_APPEARANCE, LINUX_ICON_ABOUT, LINUX_ICON_TASKS,
    LINUX_ICON_POWER, LINUX_ICON_OFFLINE, LINUX_ICON_CLOSE, LINUX_ICON_MINIMIZE,
    LINUX_ICON_MAXIMIZE, LINUX_ICON_APPEARANCE, LINUX_ICON_APPEARANCE, LINUX_ICON_SEARCH,
    LINUX_ICON_FAVORITES, LINUX_ICON_START, LINUX_ICON_SEARCH, LINUX_ICON_DISPLAY,
    LINUX_ICON_SOUND, LINUX_ICON_APPEARANCE, LINUX_ICON_UPDATES, LINUX_ICON_ABOUT,
    LINUX_ICON_LANGUAGE, LINUX_ICON_RESTORE,
};
enum { LINUX_ICON_DIRECT = sizeof(linux_icon_roles) / sizeof(linux_icon_roles[0]) };
#ifdef MAYOS_INSTALLED_X11
enum { LINUX_ICON_EXTRA=LINUX_ICON_DIRECT+LINUX_ICON_COUNT };
static void classic_rgba(int x,int y,int size,const uint32_t *data,int mono,u32 color){
    if(size<=0)return;
    for(int j=0;j<size;j++)for(int i=0;i<size;i++){
        int px=x+i,py=y+j;
        if(px<0||px>=W||py<0||py>=H || (draw_clip_active &&
            (px<draw_clip_left||px>=draw_clip_right||py<draw_clip_top||py>=draw_clip_bottom)))continue;
        unsigned sy=(2*j+1)*48/(2*size),sx=(2*i+1)*48/(2*size);
        u32 rgba=data[sy*48+sx],a=rgba>>24;
        if(a)pixels[py*W+px]=blend(pixels[py*W+px],mono?color:rgba&0xffffff,a);
    }
}
#endif

static void linux_paint_mask(int x, int y, int w, int h, const u8 *mask,
                             unsigned sw, unsigned sh, u32 color) {
    for (int j = 0; j < h; j++)
        for (int i = 0; i < w; i++) {
            int px = x + i, py = y + j;
            if (px < 0 || px >= W || py < 0 || py >= H || (draw_clip_active &&
                (px < draw_clip_left || px >= draw_clip_right || py < draw_clip_top || py >= draw_clip_bottom))) continue;
            unsigned alpha = icon_mask_opacity(mask, sw, sh, w, h, i, j);
            if (alpha) pixels[py * W + px] = blend(pixels[py * W + px], color, alpha);
        }
}

static void linux_wordmark(int x, int y, int width, u32 color) {
    linux_paint_mask(x, y, width, width * BOOT_LOGO_H / BOOT_LOGO_W,
                     boot_logo, BOOT_LOGO_W, BOOT_LOGO_H, color);
}
#endif

static void symbol(int x, int y, int kind, int size, u32 c) {
#ifdef MAYOS_LINUX
#ifdef MAYOS_INSTALLED_X11
    if(kind>=LINUX_ICON_EXTRA && kind<LINUX_ICON_EXTRA+CLASSIC_EXTRA_COUNT){
        if(high_contrast) {
            int idx=kind==LINUX_ICON_EXTRA+CLASSIC_EXTRA_PACKAGE?LINUX_ICON_ARCHIVE:LINUX_ICON_DISPLAY;
            linux_paint_mask(x,y,size,size,linux_classic_icon_alpha[idx],48,48,c);
        } else classic_rgba(x,y,size,linux_classic_extra_rgba[kind-LINUX_ICON_EXTRA],0,c);
        return;
    }
#endif
    if (kind < 0 || kind >= LINUX_ICON_DIRECT + LINUX_ICON_COUNT) return;
    int index = kind < LINUX_ICON_DIRECT ? linux_icon_roles[kind] : kind - LINUX_ICON_DIRECT;
#ifdef MAYOS_INSTALLED_X11
    /* State symbols and title controls remain crisp/tintable; apps, folders and
     * device categories use their newly generated, licensed original pixels. */
    int mono=high_contrast || index==LINUX_ICON_CLOSE || index==LINUX_ICON_MINIMIZE ||
        index==LINUX_ICON_MAXIMIZE || index==LINUX_ICON_RESTORE || index==LINUX_ICON_WIFI ||
        index==LINUX_ICON_OFFLINE || index==LINUX_ICON_POWER || index==LINUX_ICON_NOTIFICATIONS ||
        index==LINUX_ICON_COMPLETE || index==LINUX_ICON_SEARCH;
    if(mono)linux_paint_mask(x,y,size,size,linux_classic_icon_alpha[index],48,48,c);
    else classic_rgba(x,y,size,linux_classic_icon_rgba[index],0,c);
#else
    linux_paint_mask(x,y,size,size,linux_icons[index],LINUX_ICON_SIZE,LINUX_ICON_SIZE,c);
#endif
#else
#if MAYOS_MATERIAL_ICONS
    if (kind >= 0 && kind < (int)(sizeof(material_icons) / sizeof(material_icons[0])) && size > 0) {
        for (int j = 0; j < size; j++)
            for (int i = 0; i < size; i++) {
                int px = x + i, py = y + j;
                if (px >= 0 && px < W && py >= 0 && py < H) {
                    u8 opacity = material_icons[kind][(j * 48 / size) * 48 + i * 48 / size];
                    if (opacity)
                        pixels[py * W + px] = blend(pixels[py * W + px], c, opacity);
                }
            }
        return;
    }
#endif
    int cx = x + size / 2, cy = y + size / 2;
    int m = size / 5, thick = size >= 30 ? 3 : 2;
    if (kind == 0) {
        /* folder */
        stroke(x + m, y + m + 3, x + m + size / 3, y + m + 3, thick, c);
        stroke(x + m + size / 3, y + m + 3, x + m + size / 3 + size / 8, y + m + 7, thick, c);
        stroke(x + m, y + m + 3, x + m, y + size - m, thick, c);
        stroke(x + m, y + size - m, x + size - m, y + size - m, thick, c);
        stroke(x + size - m, y + m + 7, x + size - m, y + size - m, thick, c);
        stroke(x + m, y + m + 7, x + size - m, y + m + 7, thick, c);
    } else if (kind == 1) {
        /* settings */
        ring(cx, cy, size / 4, thick, c);
        ring(cx, cy, size / 9, thick, c);
        for (int n = -1; n <= 1; n += 2) {
            stroke(cx + n * size / 3, cy, cx + n * size / 4, cy, thick, c);
            stroke(cx, cy + n * size / 3, cx, cy + n * size / 4, thick, c);
        }
    } else if (kind == 2) {
        /* terminal */
        stroke(x + m, y + m, x + size - m, y + m, thick, c);
        stroke(x + size - m, y + m, x + size - m, y + size - m, thick, c);
        stroke(x + size - m, y + size - m, x + m, y + size - m, thick, c);
        stroke(x + m, y + size - m, x + m, y + m, thick, c);
        stroke(x + m + 4, cy - 4, x + m + 9, cy, thick, c);
        stroke(x + m + 9, cy, x + m + 4, cy + 4, thick, c);
        stroke(cx, cy + 6, cx + size / 5, cy + 6, thick, c);
    } else if (kind == 3) {
        /* delete */
        stroke(x + m, y + m + 4, x + size - m, y + m + 4, thick, c);
        stroke(cx - size / 6, y + m, cx + size / 6, y + m, thick, c);
        stroke(x + m + 3, y + m + 5, x + m + 5, y + size - m, thick, c);
        stroke(x + size - m - 3, y + m + 5, x + size - m - 5, y + size - m, thick, c);
        stroke(x + m + 5, y + size - m, x + size - m - 5, y + size - m, thick, c);
    } else if (kind == 4) {
        /* network / globe */
        ring(cx, cy, size / 3, thick, c);
        stroke(x + m, cy, x + size - m, cy, thick, c);
        stroke(cx, y + m, cx, y + size - m, thick, c);
    } else if (kind == 5) {
        document_symbol(x, y, size, c);
    } else if (kind == 6) {
        /* Material Symbols apps: nine individually separated circular dots. */
        for (int row = 0; row < 3; row++)
            for (int col = 0; col < 3; col++)
                circle(x + m + 2 + col * (size / 5),
                       y + m + 2 + row * (size / 5), size / 16 + 1, c);
    } else if (kind == 7) {
        /* Notifications bell, outline with clapper. */
        ring(cx, cy + 1, size / 4, thick, c);
        rect(cx - size / 4, cy + size / 12, size / 2 + 1, thick + 2,
             dark ? 0x211f23 : 0xf6f6f8);
        stroke(cx - size / 3, cy + size / 4, cx + size / 3, cy + size / 4, thick, c);
        circle(cx, cy + size / 3, thick, c);
    } else if (kind == 8 || kind == 13) {
        /* Connected and disconnected Wi-Fi states. */
        stroke(x + m, y + m + 3, cx, y + m - 2, thick - 1, c);
        stroke(cx, y + m - 2, x + size - m, y + m + 3, thick - 1, c);
        stroke(x + m + 4, cy + 1, cx, cy - 3, thick - 1, c);
        stroke(cx, cy - 3, x + size - m - 4, cy + 1, thick - 1, c);
        circle(cx, y + size - m - 2, 2, c);
        if (kind == 13)
            stroke(x + 3, y + 3, x + size - 3, y + size - 3, 2, c);
    } else if (kind == 9) {
        /* Brightness control icon. */
        ring(cx, cy, size / 5, thick, c);
        for (int i = -1; i <= 1; i += 2) {
            stroke(cx + i * size / 3, cy, cx + i * size / 4, cy, thick, c);
            stroke(cx, cy + i * size / 3, cx, cy + i * size / 4, thick, c);
        }
        stroke(cx - size / 4, cy - size / 4, cx - size / 3, cy - size / 3, 1, c);
        stroke(cx + size / 4, cy + size / 4, cx + size / 3, cy + size / 3, 1, c);
    } else if (kind == 10) {
        ring(cx, cy, size / 3, thick, c);
        stroke(cx, cy, cx, cy - size / 5, 2, c);
        stroke(cx, cy, cx + size / 5, cy + size / 6, 2, c);
    } else if (kind == 12) {
        ring(cx, cy, size / 3, thick, c);
        rect(cx - 3, cy - size / 3 - 1, 6, size / 4,
             dark ? 0x211f23 : 0xf6f6f8);
        stroke(cx, cy - size / 3 - 2, cx, cy, 2, c);
    } else if (kind == 14) {
        stroke(x + m, y + m, x + size - m, y + size - m, thick, c);
        stroke(x + m, y + size - m, x + size - m, y + m, thick, c);
    } else if (kind == 15) {
        rect(x + m, cy, size - 2 * m, thick, c);
    } else if (kind == 16 || kind == 29) {
        if (kind == 29) border(x + m + 3, y + m - 2, size - 2 * m, size - 2 * m, c);
        border(x + m, y + m, size - 2 * m, size - 2 * m, c);
    } else if (kind == 19) {
        ring(cx - 1, cy - 1, size / 4, thick, c);
        stroke(cx + 2, cy + 2, x + size - m, y + size - m, thick, c);
    } else if (kind == 23) {
        border(x + m, y + m, size - 2 * m, size / 2, c);
        rect(cx - 1, y + m + size / 2, 2, 3, c);
        rect(cx - 4, y + m + size / 2 + 3, 8, 1, c);
    } else if (kind == 24) {
        rect(x + m, cy - 2, 4, 5, c);
        stroke(x + m + 3, cy - 2, cx, y + m, 1, c);
        stroke(cx, y + m, cx, y + size - m, 1, c);
        stroke(cx, y + size - m, x + m + 3, cy + 2, 1, c);
        stroke(cx + 3, cy - 3, cx + 5, cy, 1, c);
        stroke(cx + 5, cy, cx + 3, cy + 3, 1, c);
    } else if (kind == 25) {
        ring(cx, cy, size / 3, thick, c);
        circle(cx - 3, cy - 1, 1, c);
        circle(cx, cy - 3, 1, c);
        circle(cx + 3, cy - 1, 1, c);
    } else if (kind == 26) {
        rect(cx, y + m, 2, size / 2, c);
        stroke(cx - 3, cy, cx, cy + 3, thick, c);
        stroke(cx, cy + 3, cx + 3, cy, thick, c);
        rect(x + m, y + size - m, size - 2 * m, 1, c);
    } else if (kind == 27) {
        ring(cx, cy, size / 3, thick, c);
        rect(cx, cy - 3, 1, 1, c);
        rect(cx, cy, 1, 4, c);
    } else if (kind == 28) {
        ring(cx, cy, size / 3, thick, c);
        stroke(x + m, cy, x + size - m, cy, 1, c);
        rect(cx, y + m, 1, size - 2 * m, c);
    }
#endif
}
static void icon(int x, int y, int kind, int size) {
    symbol(x + 4, y + 4, kind, size - 8, ink);
}
static void button(int x, int y, int w, const char *s, int primary) {
    int height = COMPACT_CONTENT ? APP_PX(30) : 30;
    if (classic_ui()) {
        ui_bevel(x,y,w,height,panel,0);
        if(primary && w>8) { rect(x+3,y+3,w-6,1,accent);rect(x+3,y+height-4,w-6,1,accent); }
        text(x+12,y+4,s,ink); return;
    }
    if (primary) soft_roundrect(x,y,w,height,10,accent);
    else ui_card(x, y, w, height, 10, surface_high);
    text(x + 12, y + 4, s, primary ? on_accent : ink);
}
enum { LANGUAGE_CELL_H = 47, LANGUAGE_ROW_H = 52, LANGUAGE_GAP = 12 };
static void language_grid(int x, int y, int width, int choice, u32 foreground, u32 secondary) {
    int cell = (width - LANGUAGE_GAP) / 2;
    for (int i = 0; i < MAY_LOCALE_COUNT; i++) {
        int xx = x + (i % 2) * (cell + LANGUAGE_GAP);
        int yy = y + (i / 2) * LANGUAGE_ROW_H;
        ui_card(xx, yy, cell, LANGUAGE_CELL_H, 11, choice == i ? selected_fill : surface_high);
        text_face(xx + 13, yy + 4, languages[i].name, choice==i&&classic_ui()?selection_ink():foreground, (enum MayLocale)i);
        text(xx + 13, yy + 24, languages[i].tag, choice==i&&classic_ui()?selection_ink():secondary);
        if (choice == i) {
            stroke(xx + cell - 30, yy + 22, xx + cell - 25, yy + 27, 2, classic_ui()?selection_ink():foreground);
            stroke(xx + cell - 25, yy + 27, xx + cell - 16, yy + 17, 2, classic_ui()?selection_ink():foreground);
        }
    }
}
#ifndef MAYOS_INSTALLED_X11
static int language_hit(int px, int py, int x, int y, int width) {
    int cell = (width - LANGUAGE_GAP) / 2;
    for (int i = 0; i < MAY_LOCALE_COUNT; i++) {
        int xx = x + (i % 2) * (cell + LANGUAGE_GAP);
        int yy = y + (i / 2) * LANGUAGE_ROW_H;
        if (px >= xx && px < xx + cell && py >= yy && py < yy + LANGUAGE_CELL_H) return i;
    }
    return -1;
}
#endif
static enum MayLocale language_move(enum MayLocale choice, int key) {
    int next = choice;
    if (key == 0x101) next -= 2;       /* Up */
    else if (key == 0x102) next += 2;  /* Down */
    else if (key == MAYOS_KEY_LEFT && next % 2) next--;
    else if (key == MAYOS_KEY_RIGHT && !(next % 2)) next++;
    return next >= 0 && next < MAY_LOCALE_COUNT ? (enum MayLocale)next : choice;
}
typedef struct {
    int x, y, w, h, open, min, max, ox, oy, ow, oh;
    const char *title;
} Window;
#ifdef MAYOS_TASK_MANAGER
#define TASK_WINDOW 5
#define BASE_WINDOW_COUNT 6
#else
#define BASE_WINDOW_COUNT 5
#endif
#ifdef MAYOS_INSTALLED_X11
#define CALCULATOR_WINDOW BASE_WINDOW_COUNT
#define CONTROL_PANEL_WINDOW (BASE_WINDOW_COUNT + 1)
#define WINDOW_COUNT (BASE_WINDOW_COUNT + 2)
#else
#define WINDOW_COUNT BASE_WINDOW_COUNT
#endif
/* Nonblocking 180ms fades. Geometry and input targets never move. */
static u32 animation_started[WINDOW_COUNT];
static int animation_running[WINDOW_COUNT];
static u32 animation_underlay[W * H];
/* Immersive is a view, not a second maximize. Never overwrite the saved
 * geometry (including an ordinary maximized window's restore rectangle). */
#ifdef MAYOS_INSTALLED_X11
static int immersive = -1;
#else
enum { immersive = -1 };
#endif
enum SettingsTab {
    SETTINGS_GENERAL, SETTINGS_DISPLAY, SETTINGS_SOUND, SETTINGS_NETWORK,
    SETTINGS_PERSONAL, SETTINGS_UPDATES, SETTINGS_ABOUT, SETTINGS_LANGUAGE,
    SETTINGS_CREDITS,
#ifdef MAYOS_INSTALLED_X11
    SETTINGS_POINTER, SETTINGS_DATETIME, SETTINGS_HARDWARE,
#endif
    SETTINGS_TAB_COUNT
};
enum DesktopMenu {
    MENU_MAYOS, MENU_APP, MENU_FILE, MENU_EDIT, MENU_GO, MENU_SECTIONS,
    MENU_INPUT, MENU_SHELL, MENU_NAVIGATE, MENU_VIEW, MENU_WINDOW, MENU_HELP,
#ifdef MAYOS_INSTALLED_X11
    MENU_CATEGORIES,
#endif
    MENU_COUNT
};

#ifdef MAYOS_INSTALLED_X11
#define DOCK_TOP (H - MAY_CLASSIC_TASKBAR_HEIGHT)
#define DOCK_HEIGHT MAY_CLASSIC_TASKBAR_HEIGHT
#define CLASSIC_START_X 4
#define CLASSIC_START_W 93
#define CLASSIC_MENU_X 103
#define CLASSIC_MENU_W 155
#define CLASSIC_TASK_X 264
#define CLASSIC_TRAY_X (W-322)
#define CLASSIC_TASK_RIGHT (CLASSIC_TRAY_X-7)
#define CLASSIC_TASK_PAGE 7
#define CLASSIC_STATUS_STEP 30
#define CLASSIC_CLOCK_X (W-157)
#else
#define DOCK_TOP (H - 80)
#define DOCK_HEIGHT 70
#endif
enum DockItem {
    DOCK_LAUNCHER, DOCK_FILES, DOCK_SETTINGS, DOCK_TERMINAL,
    DOCK_EDITOR, DOCK_EXPLORER, DOCK_TASK, DOCK_TRASH, DOCK_FIREFOX,
#ifdef MAYOS_INSTALLED_X11
    DOCK_CALCULATOR, DOCK_PHOTOS, DOCK_SCREENSHOT, DOCK_ARCHIVE,
    /* Running-only slots, in PlatformSystemApp order. */
    DOCK_PDF, DOCK_CLOCK, DOCK_PAINT, DOCK_PLAYER, DOCK_PORTABLE, DOCK_DEVICES,
#endif
    DOCK_COUNT
};
#define DOCK_SLOT_COUNT DOCK_COUNT
#ifdef MAYOS_INSTALLED_X11
_Static_assert(DOCK_COUNT - DOCK_PDF == SYSTEM_APP_COUNT, "Missing system app Dock slot");
#endif

static int dock_level[DOCK_COUNT], dock_popup = -1;
static int dock_layout(int items[DOCK_SLOT_COUNT]);
static int dock_hit(int x, int y);
static int dock_slot_x(int slot, int count) {
#ifdef MAYOS_INSTALLED_X11
    return 8+slot*57+(slot==count-1?14:0);
#else
    return (W - (16 + count * 57 + 14)) / 2 + 9 + slot * 57 +
           (slot == count - 1 ? 14 : 0);
#endif
}
/* Keep the original logical client layouts in one coordinate space.
 * Installed windows shorten only their title strip, not the outer bounds. */
enum { SETTINGS_ORIGIN = 36, APP_ORIGIN = 43 };
typedef struct {
    int height, scale, button, top, icon, radius;
} WindowBar;

#ifdef MAYOS_INSTALLED_X11
static int title_px(int pixels, int scale) {
    return (pixels * 100 + scale / 2) / scale;
}
#endif

static WindowBar window_bar(int id) {
#ifdef MAYOS_INSTALLED_X11
    if (id == immersive) return (WindowBar){.scale = 100};
    MayDisplayInfo display;
    display_get_info(&display);
    /* Match native clients at 100–150%. Retain readable glyphs at high
     * DPI and adequate logical drag space on the smaller desktop modes. */
    int scale = display.scale_percent;
    scale = scale < 100 ? 100 : scale > 150 ? 150 : scale;
    if (classic_windows) {
        int h=title_px(25,scale), b=title_px(20,scale);
        return (WindowBar){h,scale,b,(h-b)/2,title_px(13,scale),0};
    }
    int height = title_px(CHROME_TITLE, scale), button = title_px(CHROME_CONTROL, scale);
    return (WindowBar){height, scale, button, (height - button) / 2,
                       title_px(CHROME_ICON, scale), title_px(CHROME_HOVER_RADIUS, scale)};
#else
    return (WindowBar){id == 1 ? SETTINGS_ORIGIN : 42, 100, 33, 5, 20, 9};
#endif
}
static u32 animation_frame;
static void animate_window(int id) {
    animation_started[id] = ticks;
    animation_running[id] = !high_contrast;
}
static int animation_step(int mx, int my) {
    u32 now = ticks;
    if ((u32)(now - animation_frame) < 2) return 0;
    animation_frame = now;
    int changed = 0;
    for (int i = 0; i < WINDOW_COUNT; i++)
        if (animation_running[i]) changed = 1;
    int hovered = dock_hit(mx, my);
    for (int i = 0; i < DOCK_COUNT; i++) {
        int target = !high_contrast && i == hovered ? 256 : 0;
        int delta = target - dock_level[i];
        if (delta) {
            int step = delta / 3;
            if (!step) step = delta;
            dock_level[i] += step;
            changed = 1;
        }
    }
    return changed;
}
static Window windows[WINDOW_COUNT] = {{275, 105, 730, 510, 0, 0, 0, 0, 0, 0, 0, "Files"},
#ifdef MAYOS_INSTALLED_X11
                            {455, 45, 792, 586, 0, 0, 0, 0, 0, 0, 0, "Settings"},
#else
                            {228, 128, 824, 436, 0, 0, 0, 0, 0, 0, 0, "Settings"},
#endif
                            {290, 136, 700, 448, 0, 0, 0, 0, 0, 0, 0, "终端 / Terminal"},
                            {315, 112, 650, 490, 0, 0, 0, 0, 0, 0, 0, "文本编辑器 / Editor"},
                            {240, 100, 800, 520, 0, 0, 0, 0, 0, 0, 0, "MayOS Explorer (Preview)"},
#ifdef MAYOS_TASK_MANAGER
                            {62, 56, 1156, 570, 0, 0, 0, 0, 0, 0, 0, "MayOS Task Manager"},
#endif
#ifdef MAYOS_INSTALLED_X11
                            {356, 112, 568, 445, 0, 0, 0, 0, 0, 0, 0, "Calculator"},
                            {309, 97, 662, 445, 0, 0, 0, 0, 0, 0, 0, "MayOS Control Panel"},
#endif
};
static int order[WINDOW_COUNT] = {0, 2, 3, 4,
#ifdef MAYOS_TASK_MANAGER
                                 TASK_WINDOW,
#endif
#ifdef MAYOS_INSTALLED_X11
                                 CALCULATOR_WINDOW, CONTROL_PANEL_WINDOW,
#endif
                                 1}, focus = -1, dirty = 1;
static int mx = 640, my = 360, buttons, oldbuttons, drag = -1, dragx, dragy;
static int start_open = 0, context_open = 0, ctxx, ctxy, folder = 1, selected = -1, clip = -1,
           cut = 0;
#ifdef MAYOS_INSTALLED_X11
static int settings_tab = SETTINGS_GENERAL;
static int settings_focus = -1, settings_reveal, settings_grid, pref_reset_armed;
static int pref_snapshot_valid;
static void wf_cancel(void);
static void wf_leave(void);
static void disc_cancel(void);
static void disc_leave(void);
static int disc_installing(void);
static int disc_notice;
#else
static int settings_tab = SETTINGS_ABOUT;
#endif
static int active_menu = -1, menu_row = -1;
static int top_panel = 0;  /* 1=clock, 2=network, 3=display, 4=alerts, 5=power, 6=sound */
#ifndef MAYOS_INSTALLED_X11
static int menu_left[MENU_COUNT], menu_right[MENU_COUNT];
#endif
#ifdef MAYOS_INSTALLED_X11
void gui_cancel_menu(int dismiss_status) {
    active_menu = menu_row = -1;
    if (dismiss_status) top_panel = 0;
}
#endif
static int settings_search_active = 0;
static u32 display_trial_deadline;
static unsigned display_trial_seconds;

#ifndef MAYOS_INSTALLED_X11
static void display_trial_finish(int keep) {
    if (!display_trial_deadline) return;
    if (!platform_display_finish(keep)) return;
    display_trial_deadline = 0;
    dirty = 1;
}
#endif

static int sound_level = -1;
#ifdef MAYOS_INSTALLED_X11
static int sound_mute = -1;
static u32 sound_mute_checked;
static void sound_mute_refresh(void) {
    sound_mute = sound_level >= 0 ? platform_audio_mute_state() : -1;
    sound_mute_checked = ticks;
}
#endif
static char settings_search[36];
static int contains(const char *a, const char *b);
static const char *pointer_label(const char *zh, const char *en);
static int file_scroll = 0;
static int desktop_note_selected = 0;
#define TOP_STATUS_LEFT 964
#define TOP_STATUS_STEP 34
#define STATUS_PANEL_X (W - 336)
enum { STATUS_PANEL_WIDTH = 318, STATUS_PANEL_HEIGHT = 235 };
#ifdef MAYOS_INSTALLED_X11
#define STATUS_PANEL_Y (DOCK_TOP-STATUS_PANEL_HEIGHT-3)
#else
#define STATUS_PANEL_Y 51
#endif
static int modal = 0, modal_target = -1;
enum EasterEgg { EGG_CLOSED, EGG_CAT, EGG_TENSHI };
static enum EasterEgg egg_open;
static int egg_clicks;
static u32 egg_last_click;
static void open_easter(enum EasterEgg artwork) {
#ifdef MAYOS_PUBLIC_QA_NO_EASTER_ART
    (void)artwork;
#else
    egg_open = artwork;
    egg_clicks = 0;
    start_open = context_open = modal = 0;
    active_menu = -1;
    drag = -1;
    dirty = 1;
    serial(artwork == EGG_CAT ? "MayOS: meow easter egg opened\n"
                             : "MayOS: angelkawaii easter egg opened\n");
#endif
}
enum { MODAL_POWER = 7 };
enum PowerAction { POWER_RESTART, POWER_SHUTDOWN };
enum PowerRisk { POWER_EDITOR_CHANGES, POWER_SESSION_FILES, POWER_WRITE_FAILED };
static enum PowerRisk power_risk;
static int workspace_pending;
static char modal_text[64], notice[120], search[48], device[48] = "MayOS Workstation";
static u32 notice_until = 0, last_click_tick;
static int last_clicked = -1;
static int editor_file = -1, editor_changed = 0;
static void notify(const char *s);
static char editor_buf[FILE_CAP], editor_clipboard[FILE_CAP];
static int editor_caret, editor_anchor, editor_scroll_row, editor_dragging;
#define EDITOR_HISTORY 12
typedef struct { char text[FILE_CAP]; int caret, anchor; } EditorRevision;
static EditorRevision editor_undo[EDITOR_HISTORY], editor_redo[EDITOR_HISTORY];
static int editor_undo_count, editor_redo_count;
#ifdef MAYOS_INSTALLED_X11
static struct { int pending, file, caret, anchor; } editor_paste;
void gui_notes_clip_cancel(void) {
    if (!editor_paste.pending) return;
    editor_paste.pending = 0;
    platform_notes_clip_cancel();
}
#endif

static void editor_reset_view(void) {
#ifdef MAYOS_INSTALLED_X11
    gui_notes_clip_cancel();
#endif
    editor_anchor = editor_caret = strlen(editor_buf);
    editor_scroll_row = editor_dragging = editor_undo_count = editor_redo_count = 0;
}

static void editor_check_dirty(void) {
    editor_changed = strcmp(editor_buf, (char *)files[editor_file].data) != 0;
}

static void editor_remember(EditorRevision *stack, int *count) {
    if (*count == EDITOR_HISTORY) {
        for (int i = 1; i < *count; i++) stack[i - 1] = stack[i];
        (*count)--;
    }
    EditorRevision *saved = &stack[(*count)++];
    copy(saved->text, editor_buf, sizeof(saved->text));
    saved->caret = editor_caret;
    saved->anchor = editor_anchor;
}

static void editor_recover(int redo) {
    EditorRevision *source = redo ? editor_redo : editor_undo;
    int *count = redo ? &editor_redo_count : &editor_undo_count;
    if (!*count) return;
    editor_remember(redo ? editor_undo : editor_redo, redo ? &editor_undo_count : &editor_redo_count);
    const EditorRevision *saved = &source[--*count];
    copy(editor_buf, saved->text, sizeof(editor_buf));
    editor_caret = saved->caret;
    editor_anchor = saved->anchor;
    editor_check_dirty();
}

static int editor_replace(int begin, int end, const char *value, int size) {
    int old_size = strlen(editor_buf), delta = size - (end - begin);
    if ((u32)(old_size + delta) > fs_file_limit()) {
        notify("文稿已达到容量上限 / Document size limit reached");
        return 0;
    }
    if (begin == end && !size) return 1;
#ifdef MAYOS_INSTALLED_X11
    gui_notes_clip_cancel();
#endif
    editor_remember(editor_undo, &editor_undo_count);
    editor_redo_count = 0;
    if (delta > 0)
        for (int i = old_size; i >= end; i--) editor_buf[i + delta] = editor_buf[i];
    else if (delta < 0)
        for (int i = end; i <= old_size; i++) editor_buf[i + delta] = editor_buf[i];
    memcpy(editor_buf + begin, value, size);
    editor_anchor = editor_caret = begin + size;
    editor_check_dirty();
    return 1;
}

static int editor_insert(const char *value, int size) {
    int begin = editor_caret < editor_anchor ? editor_caret : editor_anchor;
    int end = editor_caret > editor_anchor ? editor_caret : editor_anchor;
    return editor_replace(begin, end, value, size);
}

/* Enter follows the edited line's terminator; on the unterminated last
 * line inherit the previous one, or use LF for a new document. Mixed
 * documents and pasted text are not normalized. */
static void editor_insert_line_break(void) {
    int begin = editor_caret < editor_anchor ? editor_caret : editor_anchor;
    int end = editor_caret > editor_anchor ? editor_caret : editor_anchor;
    /* Pasting a trailing CR just before an LF can leave the caret inside a
     * newly formed CRLF. Treat it as one cell, as editor_layout does. */
    if (begin == end) {
        if (begin && editor_buf[begin - 1] == '\r' && editor_buf[begin] == '\n')
            begin = ++end;
    } else {
        if (begin && editor_buf[begin - 1] == '\r' && editor_buf[begin] == '\n') --begin;
        if (end && editor_buf[end - 1] == '\r' && editor_buf[end] == '\n') ++end;
    }

    const char *eol = "\n";
    int length = 1;
    for (int i = 0; editor_buf[i];) {
        char c = editor_buf[i++];
        if (c != '\r' && c != '\n') continue;
        length = (c == '\r' && editor_buf[i] == '\n') ? 2 : 1;
        eol = length == 2 ? "\r\n" : c == '\r' ? "\r" : "\n";
        if (length == 2) ++i;
        if (i > begin) break;
    }
    editor_replace(begin, end, eol, length);
}

static MayIme editor_ime, modal_ime;
static char output[180][100], command[160], history[160];
static int out_count, cmdlen, cwd = 0, scroll = 0;
#ifdef MAYOS_INSTALLED_X11
static int notice_pending, missed_count, missed_head;
static struct { char text[120]; int driver; } missed[8];
void gui_notice_failed(const char *s,int driver) {
    /* Keep undelivered local system notices accessible via the bell. Do not
     * show an unsolicited fallback while we cannot verify the user's DND. */
    if (missed_count==8) { missed_count--; missed_head=(missed_head+1)%8; }
    int at=(missed_head+missed_count++)%8;
    copy(missed[at].text,s,sizeof missed[at].text);
    missed[at].driver=driver;
    dirty=1;
}
static void notice_dispatch(void) {
    if (!notice_pending) return;
    notice_pending=0;
    if (platform_notice_post(notice,disc_notice)) notice_until=0;
    else if (platform_notice_configured()) { gui_notice_failed(notice,disc_notice); notice_until=0; }
}
void gui_notice_center_failed(void) { top_panel=4; dirty=1; }
#endif
static void notify(const char *s) {
#ifdef MAYOS_INSTALLED_X11
    notice_dispatch();
    notice_pending=1;
    disc_notice=0;
#endif
    copy(notice, s, sizeof(notice));
    notice_until = ticks + 350;
    dirty = 1;
}
#ifdef MAYOS_INSTALLED_X11
static const char *settings_label(int tab);
static const char *pref_sheet_caption(void);
static const char *cp_title(void);
static void cp_mark(int tab);
#endif
static const char *window_menu_name(int id) {
    switch (id) {
    case 0: return L(FILES);
#ifdef MAYOS_INSTALLED_X11
    case 1: return pref_sheet_caption();
    case CONTROL_PANEL_WINDOW: return cp_title();
#else
    case 1: return L(SETTINGS);
#endif
    case 2: return L(TERMINAL);
    case 3: return L(EDITOR);
    case 4: return "MayOS Explorer";
#ifdef MAYOS_INSTALLED_X11
    case CALCULATOR_WINDOW: return pointer_label("计算器", "Calculator");
#endif
    default: return id >= 0 && id < WINDOW_COUNT ? windows[id].title : pointer_label("桌面", "Desktop");
    }
}

#ifdef MAYOS_INSTALLED_X11
static void fullscreen_set(int id, int animate) {
    if (id == immersive) return;
    const Window *w = &windows[id >= 0 ? id : immersive];
    if (id >= 0) animation_running[id] = 0;
    immersive = id;
    drag = dock_popup = -1;
    editor_dragging = start_open = context_open = top_panel = 0;
    gui_cancel_title_press();
    gui_cancel_menu(1);
    platform_menu_end(0);
    platform_fullscreen_motion(!high_contrast);
    platform_fullscreen(id >= 0, w->x + w->w / 2, w->y + w->h / 2, animate);
    dirty = 1;
    serial(id >= 0 ? "MayOS: fullscreen entered\n" : "MayOS: fullscreen exited\n");
}
void gui_exit_fullscreen(void) { fullscreen_set(-1, 0); }
#endif

static void set_focus(int id) {
    if (focus == id) return;
#ifdef MAYOS_INSTALLED_X11
    if (focus==1) { wf_cancel(); disc_cancel(); }
    if (focus == 3) gui_notes_clip_cancel();
    gui_exit_fullscreen();
#endif
    static const char *const names[] = {"files", "settings", "terminal", "editor", "explorer"
#ifdef MAYOS_TASK_MANAGER
        , "task-manager"
#endif
#ifdef MAYOS_INSTALLED_X11
        , "calculator", "control-panel"
#endif
    };
    _Static_assert(sizeof(names)/sizeof(*names)==WINDOW_COUNT,"Missing focus name");
    focus = id;
    active_menu = menu_row = -1;
    settings_search_active = 0;
#ifdef MAYOS_INSTALLED_X11
    settings_focus = -1;
    settings_search[0] = 0;
    settings_grid = settings_reveal = pref_reset_armed = 0;
#endif
    serial("MayOS: active application menu: ");
    serial(id < 0 ? "desktop" : names[id]);
    serial("\n");
}

static void focus_visible_window(void) {
    for (int i = WINDOW_COUNT - 1; i >= 0; i--) {
        int id = order[i];
        if (windows[id].open && !windows[id].min) {
            set_focus(id);
            return;
        }
    }
    set_focus(-1);
}

static void minimize_window(int id) {
    windows[id].min = 1;
    if (id == focus) focus_visible_window();
}

#ifdef MAYOS_INSTALLED_X11
void gui_files_launch_failed(void) {
    serial("MayOS: could not open Files location\n");
    notify(pointer_label("无法打开文件夹", "Could not open folder"));
}

static void show_files(enum FilesPlace place) {
    int opened = place == FILES_RESUME ? platform_files_open() : platform_files_location(place);
    if (opened) return;
    if (platform_files_ready()) {
        serial("MayOS: Files launch failed\n");
        notify(pointer_label("文件管理器启动失败", "Could not launch Files"));
    } else {
        serial("MayOS: Files unavailable\n");
        notify(pointer_label("文件管理器不可用", "Files is not available"));
    }
}
#endif

static void raise_window(int id) {
#ifdef MAYOS_INSTALLED_X11
    if (id == 0) {
        show_files(FILES_RESUME);
        return;
    }
#endif
    if (id == 1 && !windows[id].open) {
        language_choice = display_language;
        language_save_failed = 0;
        settings_search[0] = 0;
#ifdef MAYOS_INSTALLED_X11
        settings_focus = -1;
        settings_reveal = 0;
#endif
    }
    if (!windows[id].open || windows[id].min) animate_window(id);
    int at = 0;
    for (; at < WINDOW_COUNT && order[at] != id; at++)
        ;
    for (int i = at; i < WINDOW_COUNT - 1; i++)
        order[i] = order[i + 1];
    order[WINDOW_COUNT - 1] = id;
    windows[id].open = 1;
    windows[id].min = 0;
    set_focus(id);
    start_open = context_open = 0;
    active_menu = -1;
#ifdef MAYOS_INSTALLED_X11
    if (id != CONTROL_PANEL_WINDOW) settings_search_active = 0;
#else
    if (id != 1) settings_search_active = 0;
#endif
    dirty = 1;
}
#ifdef MAYOS_TASK_MANAGER
static void task_manager_open(void) {
#ifdef MAYOS_LINUX
    if (!windows[TASK_WINDOW].open || windows[TASK_WINDOW].min) may_task_cancel();
#endif
    raise_window(TASK_WINDOW);
    serial("MayOS: Task Manager opened\n");
}
#endif
static void emit(const char *s) {
    serial(s);
    serial("\n");
    while (*s) {
        if (out_count == 180) {
            memcpy(output, output + 1, 179 * 100);
            out_count--;
        }
        char *b = output[out_count++];
        int n = 0;
        while (*s && *s != '\n' && n < 82)
            b[n++] = *s++;
        b[n] = 0;
        if (*s == '\n')
            s++;
    }
    scroll = 0;
    dirty = 1;
}
#ifndef MAYOS_LINUX
static void emitnum(const char *label, u32 value, const char *tail) {
    char b[100], n[16];
    copy(b, label, 100);
    number(n, value);
    copy(b + strlen(b), n, 100 - strlen(b));
    copy(b + strlen(b), tail, 100 - strlen(b));
    emit(b);
}
#endif
static void terminal_init(void) {
    emit("MayOS Workstation " MAYOS_RELEASE " / MayShell");
    emit(platform_kernel());
    emit("Type help for commands. F1 opens this terminal.");
    emit(" ");
}
static MayVfsReader vfs_reader;
static int read_text_file(int node, char *buffer) {
    if (!may_vfs_open(node, &vfs_reader)) return 0;
    u32 length = may_vfs_read(&vfs_reader, (u8 *)buffer, FILE_CAP - 1);
    buffer[length] = 0;
    return 1;
}

static int path_parent(const char *p, int *parent, char *name) {
    int n = strlen(p), split = -1;
    for (int i = 0; i < n; i++)
        if (p[i] == '/')
            split = i;
    *parent = cwd;
    if (split >= 0) {
        char prefix[160];
        copy(prefix, p, split + 2);
        *parent = may_vfs_lookup(prefix, cwd);
    }
    if (strlen(p + split + 1) >= 48) return 0;
    copy(name, p + split + 1, 48);
    MayVfsNode node;
    return may_vfs_info(*parent, &node) && node.directory && name[0];
}
static void pwd(void) {
    char path[180] = "/";
    const char *chain[FS_MAX];
    int n = 0, a = cwd;
    MayVfsNode node;
    while (a && n < FS_MAX && may_vfs_info(a, &node)) {
        chain[n++] = node.name;
        a = node.parent;
    }
    while (n) {
        copy(path + strlen(path), chain[--n], 180 - strlen(path));
        if (n)
            copy(path + strlen(path), "/", 180 - strlen(path));
    }
    emit(path);
}
static int sync_workspace(void) {
    int ok = fs_sync();
    if (ok) workspace_pending = 0;
    return ok;
}

static int sync_changes(void) {
    workspace_pending = 1;
    return sync_workspace();
}

static int sync_notice(void) {
    int ok = sync_changes();
    if (!ok) {
        notify(disk_ready ?
            pointer_label("写入磁盘失败，修改仍在内存中", "Disk write failed. Changes are still in memory.") :
            pointer_label("修改仅保存在当前会话", "Changes are saved for this session only."));
    }
    return ok;
}
static void begin_modal(int kind, int target);

static void run_power_action(enum PowerAction action) {
    if (action == POWER_RESTART) reboot();
    else poweroff();
}

#ifdef MAYOS_LINUX
static int media_state, media_percent;
#endif
static void request_power_action(enum PowerAction action) {
#ifdef MAYOS_INSTALLED_X11
    if (disc_installing()) {
        notify(pointer_label("正在安装驱动，请稍候。","Please wait for driver installation."));
        return;
    }
#endif
#ifdef MAYOS_LINUX
    if (media_state == 3) {
        notify(pointer_label("正在安装更新，请稍候", "Wait for update installation to finish."));
        return;
    }
#endif
    if (editor_changed || editor_ime.size) {
        power_risk = POWER_EDITOR_CHANGES;
    } else if (!workspace_pending || (disk_ready && sync_workspace())) {
        run_power_action(action);
        return;
    } else {
        power_risk = disk_ready ? POWER_WRITE_FAILED : POWER_SESSION_FILES;
    }
    begin_modal(MODAL_POWER, action);
    serial("MayOS: power action awaiting confirmation\n");
}

static void shell(void) {
    char full[200];
    copy(full, profile_name, sizeof(full));
    copy(full + strlen(full), "@mayos:~ $ ", sizeof(full) - strlen(full));
    copy(full + strlen(full), command, sizeof(full) - strlen(full));
    emit(full);
    copy(history, command, 160);
    char buf[160];
    copy(buf, command, 160);
    char *argv[5];
    int argc = 0;
    char *p = buf;
    while (*p && argc < 5) {
        while (*p == ' ')
            p++;
        if (!*p)
            break;
        argv[argc++] = p;
        if (argc == 3 && !strcmp(argv[0], "write"))
            break;
        while (*p && *p != ' ')
            p++;
        if (*p)
            *p++ = 0;
    }
    if (!argc)
        return;
    char *c = argv[0];
    int target = argc > 1 ? may_vfs_lookup(argv[1], cwd) : -1;
    MayVfsNode info;
    if (!strcmp(c, "help")) {
        emit("help  fastfetch  clear  pwd  ls [path]  cd <path>");
        emit("cat <file>  mkdir <path>  touch <path>  write <file> <text>");
        emit("cp <path> <folder>  mv <path> <new-name>  rm <path>  save");
        emit("theme light|dark  net status|dhcp|resolve DOMAIN|tcp-echo|qemu-probe|udp-probe|dns-probe|tcp-probe|tcp-loss-probe");
        emit("tls status|check <host> (native MayKernel HTTPS security check)");
        emit("hardware  storage  lspci  reboot  shutdown");
#ifdef MAYOS_TASK_MANAGER
        emit("taskmgr  (F2 opens MayOS Task Manager)");
#endif
        emit("F1 opens Terminal. F3 cycles input methods in the editor and name dialogs.");
#ifdef MAYOS_TASK_MANAGER
    } else if (!strcmp(c, "taskmgr")) {
        task_manager_open();
#endif
    } else if (!strcmp(c, "clear"))
        out_count = 0;
    else if (!strcmp(c, "pwd"))
        pwd();
    else if (!strcmp(c, "ls")) {
        int d = argc > 1 ? target : cwd;
        if (!may_vfs_info(d, &info) || !info.directory)
            emit("ls: directory not found");
        else {
            for (int i = may_vfs_next(d, -1); i >= 0; i = may_vfs_next(d, i)) {
                if (may_vfs_info(i, &info)) {
                    char b[100];
                    copy(b, info.directory ? "[dir]  " : "       ", 100);
                    copy(b + 7, info.name, 93);
                    emit(b);
                }
            }
        }
    } else if (!strcmp(c, "cp")) {
        int destination = argc == 3 ? may_vfs_lookup(argv[2], cwd) : -1;
        if (fs_copy_tree(target, destination) < 0)
            emit("cp: conflict, capacity, or invalid destination");
        else {
            sync_notice();
            emit("Copied");
        }
    } else if (!strcmp(c, "cd")) {
        if (argc < 2)
            cwd = 0;
        else if (may_vfs_info(target, &info) && info.directory)
            cwd = target;
        else
            emit("cd: directory not found");
    } else if (!strcmp(c, "cat")) {
        static char contents[FILE_CAP];
        if (read_text_file(target, contents))
            emit(contents);
        else
            emit("cat: file not found");
    } else if (!strcmp(c, "mkdir") || !strcmp(c, "touch") || !strcmp(c, "write")) {
        int par;
        char name[48];
        if (argc < 2 || (!strcmp(c, "write") && argc < 3) || !path_parent(argv[1], &par, name)) {
            emit("usage: mkdir/touch <path> | write <file> <text>");
        } else if (may_vfs_read_only(par) || may_vfs_read_only(target)) {
            emit("Read-only filesystem");
        } else {
            int i = fs_find(par, name);
            if (i >= 0 && (!strcmp(c, "mkdir") || files[i].dir)) {
                emit("Cannot create file: name already exists or is a directory");
            } else {
                if (i < 0)
                    i = fs_create(par, name, !strcmp(c, "mkdir"));
                if (i < 0)
                    emit("Cannot create file: invalid name or no space");
                else {
                    if (!strcmp(c, "write")) {
                        copy((char *)files[i].data, argv[2], FILE_CAP);
                        files[i].size = strlen((char *)files[i].data);
                    }
                    emit(sync_notice() ? "OK" : disk_ready ?
                         "OK in memory (disk write failed)" : "OK (RAM only; disk sync unavailable)");
                }
            }
        }
    } else if (!strcmp(c, "rm")) {
        if (may_vfs_read_only(target))
            emit("Read-only filesystem");
        else if (target < 4)
            emit("rm: missing path or protected system folder");
        else if (!fs_move(target, 3))
            emit("rm: cannot move to Trash (name already exists?)");
        else {
            sync_notice();
            emit("Moved to Trash");
        }
    } else if (!strcmp(c, "mv")) {
        if (may_vfs_read_only(target))
            emit("Read-only filesystem");
        else if (argc < 3 || !fs_rename(target, argv[2]))
            emit("mv: invalid or duplicate name");
        else {
            sync_notice();
            emit("Renamed");
        }
    } else if (!strcmp(c, "save")) {
#ifdef MAYOS_LINUX
        emit(sync_workspace() ? "MayOS Linux: persistent desktop snapshot committed" :
                         "MayOS Linux: RAM session or profile write unavailable");
#else
        emit(sync_workspace() ? "MayFS: synchronized to disk" : "MayFS: disk unavailable");
#endif
    } else if (!strcmp(c, "fastfetch") || !strcmp(c, "neofetch")) {
#ifdef MAYOS_LINUX
        char result[1536];
        if (platform_fastfetch(result, sizeof(result))) {
            emit("Fastfetch output:");
            emit(result);
        } else {
#ifdef MAYOS_INSTALLED_X11
            emit(pointer_label("已安装系统无法运行 Fastfetch。", "Fastfetch unavailable in the installed system."));
#else
            emit(pointer_label("试用环境无法运行 Fastfetch。", "Fastfetch unavailable in the live system."));
#endif
            emit(pointer_label("MayOS 内置系统摘要（非 Fastfetch）", "MayOS built-in system summary (not Fastfetch):"));
            if (platform_system_summary(result, sizeof(result))) emit(result);
        }
#else
        emit("MayOS / native x86 kernel");
        emit("Fastfetch requires the Linux boot environment.");
        emit("OS: MayOS " MAYOS_RELEASE);
        emit("Kernel: MayKernel x86_64 (custom)");
        emit("Desktop canvas: 1280 x 720 / native 16:9");
        emitnum("Memory: ", memory_mb, " MiB");
        emitnum("Uptime: ", ticks / 100, " seconds");
        emit(disk_ready ? "Disk: ATA / MayFS" : "Disk: RAM fallback");
        emit(cpu_name);
#endif
    } else if (!strcmp(c, "update")) {
#ifndef MAYOS_LINUX
        if (argc > 1 && !strcmp(argv[1], "check"))
            may_update_check();
        else if (argc > 1 && !strcmp(argv[1], "verify"))
            may_update_verify_local();
        else if (argc > 1 && !strcmp(argv[1], "auth"))
            may_update_authenticate_local();
        else if (argc > 1 && !strcmp(argv[1], "auth-stage"))
            may_update_authenticate_staged();
        else if (argc > 1 && !strcmp(argv[1], "auth-stream-stage-test")) {
#ifdef MAYOS_SIGNED_ATA_STREAM_DIAGNOSTIC
            int passed=may_update_signed_ata_stream_diagnostic();
            emit(passed ? "Signed stream-to-ATA QEMU diagnostic PASS (NO INSTALL)"
                        : "Signed stream-to-ATA QEMU diagnostic REJECTED (NO INSTALL)");
            emit(may_update_signed_ata_stream_status());
#else
            emit("Signed ATA streaming: disabled outside isolated QEMU diagnostic");
#endif
        }
        else if (argc > 1 && !strcmp(argv[1], "auth-stream-test")) {
#ifdef MAYOS_SIGNED_STREAM_DIAGNOSTIC
            int passed=may_update_signed_stream_diagnostic();
            emit(passed ? "Signed 64KiB HTTP stream diagnostic PASS (NO DOWNLOAD)"
                        : "Signed 64KiB HTTP stream diagnostic REJECTED (NO DOWNLOAD)");
            emit(may_update_signed_stream_status());
#else
            emit("Signed stream: disabled outside isolated QEMU diagnostic");
#endif
        }
        else if (argc > 1 &&
            (!strcmp(argv[1], "stage-begin") ||
             !strcmp(argv[1], "stage-half") ||
             !strcmp(argv[1], "stage-rest") ||
             !strcmp(argv[1], "stage-verify") ||
             !strcmp(argv[1], "stage-status"))) {
#ifdef MAYOS_STAGE_DISK_DIAGNOSTIC
            int result=0;
            if(!strcmp(argv[1],"stage-begin"))
                result=may_stage_diag_fixture_begin();
            else if(!strcmp(argv[1],"stage-half"))
                result=may_stage_diag_fixture_append(8u);
            else if(!strcmp(argv[1],"stage-rest"))
                result=may_stage_diag_fixture_append(16u);
            else if(!strcmp(argv[1],"stage-verify"))
                result=may_stage_diag_verify();
            else result=may_stage_diag_status();
            emit(result ? "QEMU large-image staging diagnostic PASS (NO INSTALL)"
                        : "QEMU large-image staging diagnostic REJECTED/FAILED");
#else
            emit("Large-image streaming: production path disabled (no secure transport)");
#endif
        } else if (argc > 1 &&
            (!strcmp(argv[1], "journal-status") ||
             !strcmp(argv[1], "journal-init") ||
             !strcmp(argv[1], "journal-stage"))) {
#ifdef MAYOS_AB_DISK_DIAGNOSTIC
            int mode=!strcmp(argv[1],"journal-init") ? 1 :
                     !strcmp(argv[1],"journal-stage") ? 2 : 0;
            int result=may_ab_journal_diagnostic(mode);
            emit(result ? "QEMU A/B journal diagnostic PASS (no installation)"
                        : "QEMU A/B journal diagnostic REFUSED/FAILED");
#else
            emit("A/B persistent journal: disabled outside opt-in QEMU test build");
#endif
        } else if (argc > 1 && !strcmp(argv[1], "recovery-test")) {
#ifdef MAYOS_RUST_CORE
            int passed=mayrs_ab_selftest();
            emit(passed ? "A/B boot policy PASS (memory only; no installation)"
                        : "A/B boot policy FAIL (memory only; no installation)");
            serial(passed ? "MayOS: Rust A/B recovery policy self-test PASSED\n"
                          : "MayOS: Rust A/B recovery policy self-test FAILED\n");
#else
            emit("A/B boot policy: requires optional Rust kernel build");
#endif
        } else if (argc > 1 && strcmp(argv[1], "status")) {
            emit("Usage: update check|verify|auth|auth-stage|auth-stream-test|auth-stream-stage-test|recovery-test|stage-begin|stage-half|stage-rest|stage-verify|stage-status|status");
            return;
        }
        emit(may_update_status());
        emit(may_update_verify_status());
        emit(may_update_auth_status());
        emit(may_update_auth_staged_status());
        const MayUpdateInfo *info = may_update_info();
        if (info->state == MAY_UPDATE_CANDIDATE ||
            info->state == MAY_UPDATE_CURRENT) {
            emit(info->name);
            emit(info->version);
            emit(info->architecture);
            emit(info->kernel);
            emit(info->release_date);
            emit(info->changelog);
            emit("SHA-256 in manifest is NOT an authenticated image hash.");
        }
        emit("HTTPS remains BLOCKED: native trusted TLS not implemented.");
        emit("Ed25519 auth needs owner-pinned key + .sig + matching image.");
        emit("No download/install; rollback-capable installer not ready.");
#else
        emit("Native MayKernel update check requires the MayKernel boot option.");
#endif
    } else if (!strcmp(c, "tls")) {
#ifdef MAYOS_LINUX
        emit("TLS preflight: MayKernel-native only");
#else
        const MayTlsSecurityReport *state=may_tls_security_report();
        if (argc > 1 && !strcmp(argv[1], "time-challenge")) {
            char challenge[65];
            if (may_time_challenge(challenge)) {
                emit("MayOS UTC challenge:");
                emit(challenge);
            } else emit("Trusted time enrollment unavailable (authority key or RDSEED missing)");
            return;
        }
        if (argc == 3 && !strcmp(argv[1], "time-begin")) {
            emit(may_time_begin(argv[2]) ? "Trusted time epoch staged" : "Trusted time epoch rejected");
            return;
        }
        if (argc == 3 && !strcmp(argv[1], "time-part")) {
            emit(may_time_part(argv[2]) ? "Trusted time signature fragment staged" : "Trusted time signature fragment rejected");
            return;
        }
        if (argc == 2 && !strcmp(argv[1], "time-apply")) {
            emit(may_time_apply() ? "Trusted UTC accepted for this boot" : "Trusted UTC signature rejected");
            return;
        }

#ifdef MAYOS_TLS_WIRE_DIAGNOSTIC
        if(argc == 4 && !strcmp(argv[1], "wire-test")) {
            emit(may_tls_wire_test(argv[2], argv[3]) ? "TLS wire diagnostic started" :
                 "TLS wire diagnostic unavailable");
            return;
        }
#endif
        if(argc>1 && !strcmp(argv[1],"x509-test")) {
#ifdef MAYOS_TLS_X509_DIAGNOSTIC
            int passed=may_tls_x509_fixture_selftest();
            emit(passed
                ? "BearSSL X.509 test CA and hostname PASS (NO TLS HANDSHAKE)"
                : "BearSSL X.509 test CA and hostname FAIL (NO TLS HANDSHAKE)");
#else
            emit("BearSSL X.509 test CA: not linked in production build");
#endif
        } else if(argc>1 && !strcmp(argv[1],"digest-test")) {
#ifdef MAYOS_RUST_CORE
            int passed=may_update_stream_selftest();
            emit(passed ? "HTTP stream SHA-256 and exact-length PASS (NO INSTALL)"
                        : "HTTP stream SHA-256 and exact-length FAIL (NO INSTALL)");
            serial(passed ? "MayOS: HTTP stream digest self-test PASSED (NO DOWNLOAD)\n"
                          : "MayOS: HTTP stream digest self-test FAILED (NO DOWNLOAD)\n");
#else
            emit("HTTP stream SHA-256 test requires optional Rust kernel build");
#endif
        } else if(argc>1 && !strcmp(argv[1],"body-test")) {
#ifdef MAYOS_RUST_CORE
            int passed=mayrs_http_body_selftest();
            emit(passed ? "HTTP body streaming budget PASS (NO DOWNLOAD)"
                        : "HTTP body streaming budget FAIL (NO DOWNLOAD)");
            serial(passed ? "MayOS: strict HTTP body budget self-test PASSED (NO CONNECT)\n"
                          : "MayOS: strict HTTP body budget self-test FAILED (NO CONNECT)\n");
#else
            emit("HTTP body budget needs optional Rust kernel build");
#endif
        } else if(argc>1 && !strcmp(argv[1],"http-test")) {
#ifdef MAYOS_RUST_CORE
            int passed=mayrs_http_headers_selftest();
            emit(passed ? "HTTP/1.1 update response preflight PASS (NO CONNECT)"
                        : "HTTP/1.1 update response preflight FAIL (NO CONNECT)");
            serial(passed ? "MayOS: HTTP framing strict no_std self-test PASSED (NO CONNECT)\n"
                          : "MayOS: HTTP framing strict no_std self-test FAILED (NO CONNECT)\n");
#else
            emit("HTTP update framing requires optional Rust kernel build");
#endif
        } else if(argc>1 && !strcmp(argv[1],"url-test")) {
#ifdef MAYOS_RUST_CORE
            int ok=mayrs_release_url_selftest();
            emit(ok ? "GitHub Release URL policy PASS (offline; NO HTTPS)"
                    : "GitHub Release URL policy FAILED (NO HTTPS)");
            serial(ok
                ? "MayOS: GitHub Release URL policy self-test PASSED (NO CONNECT)\n"
                : "MayOS: GitHub Release URL policy self-test FAILED (NO CONNECT)\n");
#else
            emit("GitHub Release URL policy needs optional Rust kernel build");
#endif
        } else if(argc>1 && !strcmp(argv[1],"check")) {
            if(argc<3)emit("Usage: tls check api.github.com");
            else {
                int reason=may_tls_update_preflight(argv[2]);
                emit(may_tls_block_reason(reason));
                serial("MayOS: TLS preflight fail-closed (no HTTPS request sent)\n");
            }
        } else if(argc>1 && strcmp(argv[1],"status")) {
            emit("Usage: tls status|check <host>|url-test|x509-test|http-test|body-test|digest-test");
        }
        emit(state->trusted_time_ready && state->certificate_roots_ready && state->cryptographic_drbg_ready
            ? "Native Bing HTTPS prerequisites: ready"
            : "Native Bing HTTPS prerequisites: pending");
        emit(may_tls_provider_is_linked()
            ? "BearSSL TLS engine: linked"
            : "BearSSL TLS engine: not linked in this build");
        emit(state->hardware_entropy_observed
            ? "CPU RDRAND: sampled (NOT a cryptographic DRBG)"
            : "CPU RDRAND: unavailable or health check failed");
        emit(state->rtc_observed
            ? "CMOS clock: observed but UNTRUSTED"
            : "CMOS clock: unavailable or invalid");
        emit(state->cryptographic_drbg_ready
            ? "BearSSL HMAC-DRBG: RDSEED ready"
            : "BearSSL HMAC-DRBG: RDSEED unavailable");
        emit(state->trusted_time_ready ? "Trusted TLS time: signed UTC active" :
#ifdef MAYOS_ROUGHTIME
            "Trusted TLS time: awaiting a signed network clock");
#else
            may_time_available() ? "Trusted TLS time: awaiting a signed UTC credential" :
            "Trusted TLS time: no authority configured");
#endif
        emit(state->certificate_roots_ready ? "Trusted CA roots: Mozilla installed" : "Trusted CA roots: not installed");
        emit(state->x509_engine_ready ? "X.509 chain and hostname verifier: available" : "X.509 verifier unavailable");
        emit("System update downloads are disabled");
#endif
    } else if (!strcmp(c, "storage")) {
#ifdef MAYOS_LINUX
        emit(disk_ready
             ? "Linux desktop storage: marked ext4 A/B persistence enabled"
             : "Linux desktop storage: RAM only; files disappear after restart");
#else
        emit(disk_ready ? "MayKernel: writable MayFS" : "MayKernel: RAM fallback");
#endif
    } else if (!strcmp(c, "hardware")) {
#ifdef MAYOS_LINUX
        emit("Linux desktop: MayKernel hardware diagnostics unavailable");
#else
        MayDisplayInfo display;
        display_get_info(&display);
        char width[12], height[12], message[80] = "Firmware framebuffer: ";
        number(width, display.width);
        number(height, display.height);
        copy(message + strlen(message), width, sizeof(message) - strlen(message));
        copy(message + strlen(message), "x", sizeof(message) - strlen(message));
        copy(message + strlen(message), height, sizeof(message) - strlen(message));
        emit(message);
        emitnum("xHCI controllers: ", (u32)xhci_controller_count(), "");
        emitnum("USB boot keyboards: ", (u32)xhci_boot_input_count(1), "");
        emitnum("USB boot mice: ", (u32)xhci_boot_input_count(2), "");
        emitnum("NVMe namespaces: ", nvme_namespace_count(), "");
        if (platform_ram_only()) emit("Storage: RAM-only hardware trial");
        else emit(disk_ready ? "Storage: writable MayFS" : "Storage: RAM fallback");
#endif
    } else if (!strcmp(c, "lspci")) {
#ifdef MAYOS_LINUX
        emit("lspci: use the Linux pciutils package when included in the image");
#else
        emitnum("PCI devices: ", (u32)pci_device_count(), "");
        for (int i = 0; i < pci_device_count(); i++) {
            char description[96];
            pci_describe(pci_device_at(i), description, sizeof(description));
            emit(description);
        }
#endif
    } else if (!strcmp(c, "net") || !strcmp(c, "network")) {
#ifdef MAYOS_LINUX
        char report[384];
        platform_network_status(report, sizeof(report));
        emit(report);
        emit("Explorer: HTTP(S), certificate-verified TLS, HTTP/2 and IPv6 (Linux).");
#else
        if (argc > 1 && !strcmp(argv[1], "tcp-echo")) {
            if (argc != 4 || !may_stream_echo_check(argv[2], argv[3]))
                emit("Usage: net tcp-echo <IPv4> <port> (requires DHCP and an idle TCP client)");
            else emit("MayOS TCP echo check started");
        } else if (argc > 1 && !strcmp(argv[1], "resolve")) {
            if(argc<3)
                emit("Usage: net resolve <hostname>");
            else if(!may_net_dns_lookup(argv[2]))
                emit("DNS: obtain DHCP lease first or invalid hostname/busy NIC");
            else
                emit("DNS: resolving via the DHCP-provided resolver");
        } else if (argc > 1 && !strcmp(argv[1], "dhcp")) {
            if (!may_net_dhcp_start())
                emit("DHCP: no active Ethernet link");
            else
                emit("DHCP: automatic address acquisition is enabled");
        } else if (argc > 1 && !strcmp(argv[1], "qemu-probe")) {
            if (!may_net_qemu_arp_probe())
                emit("QEMU ARP probe: NIC unavailable or transmit busy");
        } else if (argc > 1 && !strcmp(argv[1], "udp-probe")) {
            if (!may_net_qemu_udp_probe())
                emit("UDP probe: send ARP probe first; adapter may be busy");
        } else if (argc > 1 && !strcmp(argv[1], "tcp-loss-probe")) {
            if (!may_net_qemu_tcp_loss_probe())
                emit("TCP loss test: existing session busy or no ARP");
        } else if (argc > 1 && !strcmp(argv[1], "tcp-probe")) {
            if (!may_net_qemu_tcp_http_probe())
                emit("TCP QEMU test: send ARP probe first; NIC may be busy");
        } else if (argc > 1 && !strcmp(argv[1], "dns-probe")) {
            if (!may_net_qemu_dns_fixture())
                emit("DNS fixture: send ARP probe first; adapter may be busy");
        } else if (argc > 1 && strcmp(argv[1], "status"))
            emit("Usage: net status|dhcp|resolve DOMAIN|tcp-echo|qemu-probe|udp-probe|dns-probe|tcp-probe|tcp-loss-probe");
        may_net_poll();
        const MayNetInfo *nic = may_net_info();
        if (nic->present) {
            emit(nic->io_base ? "Network: RTL8139 PCI Ethernet ready (polled, L2 only)."
                              : "Network: E1000/E1000e PCI Ethernet ready.");
            emit("IPv4/UDP: QEMU-only driver, DHCP and untrusted DNS A support.");
            emitnum("RX frames: ", nic->packets_rx, "");
            emitnum("TX frames: ", nic->packets_tx, "");
            emit(nic->gateway_arp_reply
                ? "QEMU gateway ARP: reply received"
                : "QEMU gateway ARP: not confirmed");
            emit(nic->ipv4_udp_reply
                ? "QEMU IPv4 UDP echo: validated"
                : "QEMU IPv4 UDP echo: not confirmed");
            emit(nic->dns_fixture_reply
                ? "QEMU synthetic DNS A response: validated"
                : "QEMU synthetic DNS A response: not confirmed");
            if(nic->dns_native_reply) {
                emit("DNS (DHCP resolver): A answer received");
                emit(may_net_format_ipv4(nic->dns_native_address));
            } else if(nic->dns_native_timeout)
                emit("DNS (DHCP resolver): query failed or timed out");
            else
                emit("DNS (DHCP resolver): no valid answer yet");
            emit(nic->tcp_fixture_connected
                ? "QEMU TCP: 3-way handshake complete"
                : "QEMU TCP: not connected");
            emit(nic->tcp_fixture_reply
                ? "QEMU HTTP: plaintext fixture response validated"
                : "QEMU HTTP: no validated test response");
            emit(nic->tcp_fixture_closed
                ? "QEMU TCP: clean FIN close confirmed"
                : "QEMU TCP: close not confirmed");
            emitnum("QEMU TCP retransmissions: ",nic->tcp_fixture_retries,"");
            if(nic->tcp_fixture_timeout)
                emit("QEMU TCP: connection timed out / aborted");
            const MayDhcpClient *lease=may_net_dhcp_info();
            if (lease->state==MAY_DHCP_BOUND) {
                emit("DHCP: bound");
                emit("Assigned IPv4:");
                emit(may_net_format_ipv4(lease->address));
                emit("Subnet:");
                emit(may_net_format_ipv4(lease->subnet));
                emit("Gateway:");
                emit(may_net_format_ipv4(lease->router));
                emit("DNS:");
                emit(may_net_format_ipv4(lease->dns));
                emitnum("Lease (seconds): ",lease->lease_seconds,"");
            } else if (lease->state==MAY_DHCP_REQUEST)
                emit("DHCP: REQUEST sent, waiting for ACK");
            else if (lease->state==MAY_DHCP_DISCOVER)
                emit("DHCP: DISCOVER sent, waiting for OFFER");
            else if (lease->state==MAY_DHCP_NAK)
                emit("DHCP: rejected by server");
        } else
            emit("Network: no supported PCI Ethernet adapter.");
        const char *stream_states[] = {"TCP stream: idle", "TCP stream: connecting",
            "TCP stream: connected", "TCP stream: remote closed",
            "TCP stream: closed", "TCP stream: failed"};
        emit(stream_states[may_stream_status()]);
        emit("MayKernel: native TCP preview. net tcp-echo <IPv4> <port>.");
        emit("QEMU fixture UDP/DNS probes are separate from real DNS.");
#endif
    } else if (!strcmp(c, "memstress")) {
#ifndef MAYOS_LINUX
        emit(page_stress_test() ? "memstress: PASS" : "memstress: FAIL");
#else
        emit("memstress: native MayKernel only");
#endif
    } else if (!strcmp(c, "memtest")) {
        u32 before = free_pages;
        u32 *a = page_alloc(), *b = page_alloc();
        int ok = a && b && a != b;
        if (ok) {
            a[0] = 0x12345678;
            b[1023] = 0xaabbccdd;
            ok = a[0] == 0x12345678 && b[1023] == 0xaabbccdd;
        }
        if (a)
            page_free(a);
        if (b)
            page_free(b);
        emit(ok && before == free_pages ? "memtest: PASS (allocate, isolate, write, free)"
                                        : "memtest: FAIL");
    } else if (!strcmp(c, "meow")) {
        emit("meow! You found a little resident of MayOS.");
        open_easter(EGG_CAT);
    } else if (!strcmp(c, "angelkawaii") && argc == 1) {
        open_easter(EGG_TENSHI);
    } else if (!strcmp(c, "theme") && argc > 1) {
#ifdef MAYOS_INSTALLED_X11
        if (!strcmp(argv[1],"classic") || !strcmp(argv[1],"contrast")) {
            high_contrast=!strcmp(argv[1],"contrast"); preferences_save();
        } else emit("Usage: theme classic|contrast");
#else
        if (!strcmp(argv[1], "light") || !strcmp(argv[1], "dark")) {
            dark = !strcmp(argv[1], "dark");
            preferences_save();
        } else emit("Usage: theme light|dark");
#endif
    } else if (!strcmp(c, "reboot")) {
        request_power_action(POWER_RESTART);
    } else if (!strcmp(c, "shutdown")) {
        request_power_action(POWER_SHUTDOWN);
    } else
        emit("Unknown command. Type help.");
}
static void open_file(int i) {
    MayVfsNode info;
    if (!may_vfs_info(i, &info)) return;
    if (info.directory) {
#ifdef MAYOS_INSTALLED_X11
        if (i == 0) show_files(FILES_HOME);
        else if (i >= 1 && i <= 3) show_files((enum FilesPlace)i);
        else notify(pointer_label("这是 MayFS 工作区目录", "This folder belongs to the MayFS workspace"));
#else
        folder = i;
        file_scroll = 0;
        selected = -1;
#endif
        return;
    }
    if (editor_changed || editor_ime.size) {
        notify("请先保存编辑器中的修改");
        return;
    }
    if (!info.read_only && info.size >= FILE_CAP) {
        notify("文件超出文本编辑器容量");
        return;
    }
    if (!info.read_only) {
        for (u32 at = 0; at < info.size; at++) {
            if (files[i].data[at] != 0) continue;
            notify("文件包含零字节，无法按文本编辑");
            return;
        }
    }
    if (!read_text_file(i, editor_buf)) return;
    editor_file = i;
    editor_reset_view();
    ime_clear(&editor_ime);
    editor_changed = 0;
    raise_window(3);
}
static void save_editor(void) {
    if (may_vfs_read_only(editor_file)) {
        notify("只读文件");
        return;
    }
    if (editor_file < 0 || editor_file >= FS_MAX || !files[editor_file].used) {
        notify("文件已不存在");
        return;
    }
    int changed = strcmp((char *)files[editor_file].data, editor_buf) != 0;
    copy((char *)files[editor_file].data, editor_buf, FILE_CAP);
    files[editor_file].size = strlen(editor_buf);
    int ok = changed ? sync_changes() : disk_ready && sync_workspace();
    editor_changed = 0;
#ifdef MAYOS_LINUX
    notify(ok ? "已写入 Linux 持久化快照"
              : disk_ready ? "持久化写入失败：修改仍留在 RAM"
                           : "已保存到当前 RAM 会话；重启后丢失");
#else
    notify(ok           ? "已保存到 MayFS 磁盘"
           : disk_ready ? "保存失败：修改保留在内存中"
                        : "已保存到内存（磁盘未连接）");
#endif
}
static void begin_modal(int kind, int target) {
    modal = kind;
    modal_target = target;
    modal_text[0] = 0;
    ime_clear(&modal_ime);
    if (kind == 3 && target >= 0)
        copy(modal_text, files[target].name, 64);
    if (kind == 4)
        copy(modal_text, device, 64);
    context_open = 0;
}
static void accept_modal(void) {
    if (modal >= 5) {
        modal = 0;
        return;
    }
    if (modal == 4) {
        if (modal_text[0])
            copy(device, modal_text, 48);
        modal = 0;
        return;
    }
    if (!modal_text[0]) {
        notify("请输入名称");
        return;
    }
    if (!strcmp(modal_text, ".") || !strcmp(modal_text, "..")) {
        notify("名称不能为 . 或 ..");
        return;
    }
    if (strlen(modal_text) >= 48) {
        notify("名称最长 47 字节");
        return;
    }
    if (modal == 3) {
        if (modal_target < 4) {
            notify("系统文件夹不可重命名");
            return;
        }
        if (!fs_rename(modal_target, modal_text)) {
            notify("名称不可用或已存在");
            return;
        }
    } else {
        int i = fs_create(folder, modal_text, modal == 2);
        if (i < 0) {
            notify("创建失败：同名文件或目录已满");
            return;
        }
        selected = i;
    }
    sync_notice();
#ifdef MAYOS_INSTALLED_X11
    /* The editor keeps MayFS documents; new notes need no legacy Files window. */
    if (modal == 1) open_file(selected);
#endif
    modal = 0;
}
static u32 theme_accent(int dark_theme, int choice) {
    const u32 dark_primary[] = {MAY_DARK_ACTION, 0x80d5ce, 0xafc6ff, 0xffb4a6, 0xf5ca6e, 0xcba9f8, MAY_MIKU_AQUA};
    const u32 light_primary[] = {0x252529, 0x006a64, 0x415f91, 0x904b40, 0x805700, 0x72518c, MAY_MIKU_LIGHT_ACCENT};
    return dark_theme ? dark_primary[choice] : light_primary[choice];
}
static void palette(void) {
#ifdef MAYOS_INSTALLED_X11
    dark=!!high_contrast; /* Any old theme-dependent branch has one visual preference. */
#endif
    bg = dark ? MAY_DARK_BACKGROUND : 0xf5f5f6;
    panel = dark ? MAY_DARK_PANEL : 0xffffff;
    surface_high = dark ? MAY_DARK_SURFACE : 0xf0f0f2;
    ink = dark ? MAY_DARK_INK : 0x19191c;
    muted = dark ? MAY_DARK_MUTED : 0x626268;
    line = dark ? MAY_DARK_LINE : 0xd9d9dd;
    accent = theme_accent(dark, accent_choice);
    on_accent = dark ? MAY_DARK_ON_ACTION : 0xffffff;
    selected_fill = dark ? MAY_DARK_SELECTION : 0xe4e4e8;
    if (accent_choice == 6)
        selected_fill = dark ? MAY_MIKU_DARK_SELECTION : MAY_MIKU_LIGHT_SELECTION;
    if (classic_ui()) {
        bg=MAY_CLASSIC_BACKGROUND; panel=MAY_CLASSIC_PANEL; surface_high=MAY_CLASSIC_SURFACE;
        ink=MAY_CLASSIC_INK;muted=MAY_CLASSIC_MUTED;line=MAY_CLASSIC_LINE;
        accent=MAY_CLASSIC_ACTION;on_accent=MAY_CLASSIC_ON_ACTION;selected_fill=MAY_CLASSIC_SELECTION;
    }
    if (classic_ui() && high_contrast) {
        bg=panel=surface_high=0x000000;ink=muted=line=0xffffff;
        accent=MAY_CLASSIC_HC_ACTION;on_accent=0x000000;selected_fill=0xffffff;
        return;
    }
    if (high_contrast) {
        ink = dark ? 0xffffff : 0x08080a;
        muted = dark ? 0xf1f1f3 : 0x222225;
        line = dark ? 0x88888c : 0x66666a;
        selected_fill = dark ? 0x404045 : 0xc7c7ca;
    }
}
/* Reference desktop: macOS-like top menu and dock, with existing MD3 windows.
 * No misleading system APIs are exposed: status icons are informative.
 * Wallpaper lines and Notes.txt remain part of the default desktop. */
#ifndef MAYOS_LINUX
static void document_symbol(int x, int y, int size, u32 color) {
    int x0 = x + size / 4, y0 = y + size / 8;
    int x1 = x + size * 3 / 4, y1 = y + size * 7 / 8;
    stroke(x0, y0, x1 - size / 5, y0, 2, color);
    stroke(x1 - size / 5, y0, x1, y0 + size / 5, 2, color);
    stroke(x1, y0 + size / 5, x1, y1, 2, color);
    stroke(x1, y1, x0, y1, 2, color);
    stroke(x0, y1, x0, y0, 2, color);
    stroke(x1 - size / 5, y0, x1 - size / 5, y0 + size / 5, 2, color);
    stroke(x1 - size / 5, y0 + size / 5, x1, y0 + size / 5, 2, color);
    stroke(x0 + 6, y0 + size / 2, x1 - 5, y0 + size / 2, 2, color);
    stroke(x0 + 6, y0 + size / 2 + 7, x1 - 5, y0 + size / 2 + 7, 2, color);
}
#endif
static void desktop_wallpaper(void) {
#ifdef MAYOS_LINUX
    if (low_memory_mode() && (desktop_style == DESKTOP_GRADIENT || desktop_style == DESKTOP_BING)) {
        rect(0, 0, W, H, dark ? 0x14171b : 0xe4e9ef);
        return;
    }
#endif
#ifdef MAYOS_INSTALLED_X11
    if (desktop_style==DESKTOP_FACTORY || appearance_slot(desktop_style)>=0 ||
        (desktop_style==DESKTOP_BING && (high_contrast || !wallpaper_date[0]))) {
        int slot=appearance_slot(desktop_style);
        const u32 *frame=high_contrast?NULL:slot>=0 && local_slot==slot && local_picture_ready
                         ?local_wallpaper:factory_frame();
        if (frame) memcpy(pixels,frame,sizeof(factory_wallpaper));
        else rect(0,0,W,H,high_contrast?bg:dark?MAY_DARK_BACKGROUND:0xf5f5f6);
        return;
    }
    if (desktop_style == DESKTOP_MIKU) {
        if (!high_contrast && miku_wallpaper_ready)
            memcpy(pixels, daily_wallpaper, sizeof(daily_wallpaper));
        else
            rect(0, 0, W, H, high_contrast ? bg : dark ? 0x23464b : MAY_MIKU_AQUA);
        return;
    }
#endif
    /* Pure-black monochrome with two thin silver arcs; native framebuffer only. */
    if (!high_contrast && desktop_style == DESKTOP_BING && wallpaper_date[0]) {
        memcpy(pixels, daily_wallpaper, sizeof(daily_wallpaper));
    } else if (desktop_style == DESKTOP_GRADIENT || desktop_style == DESKTOP_BING) {
        for (int y = 0; y < H; y++)
            rect(0, y, W, 1, blend(dark ? 0x030304 : 0xf9f9fb,
                                   dark ? 0x151518 : 0xe7e7eb, (u32)y * 120 / H));
        for (int x = 0; x < W; x++) {
            /* Two broad, softly shaded waves matching the reference wallpaper. */
            int upper = 128 - x / 3 + (x * x) / 4200;
            int lower = 692 - x / 4 - ((W - x) * (W - x)) / 5000;
            for (int d = -8; d <= 8; d++) {
                u32 a = (u32)(8 - (d < 0 ? -d : d)) * 17;
                if (upper + d > 31 && upper + d < H)
                    rect(x, upper + d, 1, 1, blend(0x050506, 0x56565a, a));
                if (lower + d > 31 && lower + d < H)
                    rect(x, lower + d, 1, 1, blend(0x050506, 0x414145, a));
            }
        }
    } else if (desktop_style == DESKTOP_SOLID) {
        rect(0, 0, W, H, dark?MAY_DARK_BACKGROUND:0xf5f5f6);
    } else {
        rect(0, 0, W, H, dark?MAY_DARK_BACKGROUND:0xf5f5f6);
        for (int x = 0; x < W; x += 64) rect(x, 42, 1, H - 42, line);
        for (int y = 42; y < H; y += 64) rect(0, y, W, 1, line);
    }
}
#ifdef MAYOS_INSTALLED_X11
static const char *native_menu_name(enum NativeApp app) {
    switch (app) {
    case NATIVE_FILES: return L(FILES);
    case NATIVE_PHOTOS: return pointer_label("照片", "Photos");
    case NATIVE_ARCHIVE: return pointer_label("压缩包", "Archives");
    case NATIVE_PDF: return pointer_label("PDF 阅读器", "PDF Reader");
    case NATIVE_CLOCK: return pointer_label("时钟", "Clock");
    case NATIVE_PAINT: return pointer_label("画图", "Paint");
    case NATIVE_PLAYER: return pointer_label("媒体播放器", "Media Player");
    case NATIVE_DEVICES: return pointer_label("设备管理器", "Device Manager");
    case NATIVE_PORTABLE: return pointer_label("软件包安装器", "Package Installer");
    case NATIVE_FIREFOX: return "Firefox";
    default: return platform_menu()->name[0] ? platform_menu()->name : pointer_label("应用", "Application");
    }
}

static const int native_dock[] = {
    [NATIVE_FILES] = DOCK_FILES, [NATIVE_PHOTOS] = DOCK_PHOTOS, [NATIVE_ARCHIVE] = DOCK_ARCHIVE,
    [NATIVE_PDF] = DOCK_PDF, [NATIVE_CLOCK] = DOCK_CLOCK, [NATIVE_PAINT] = DOCK_PAINT,
    [NATIVE_PLAYER] = DOCK_PLAYER, [NATIVE_PORTABLE] = DOCK_PORTABLE,
    [NATIVE_DEVICES] = DOCK_DEVICES, [NATIVE_FIREFOX] = DOCK_FIREFOX
};
static int dock_state(int item);
static void dock_action(int item, int row);
#endif
static const char *menu_label(enum DesktopMenu menu) {
#ifdef MAYOS_INSTALLED_X11
    const NativeMenu *native = platform_menu();
    if (native->app != NATIVE_NONE) {
        switch (menu) {
        case MENU_MAYOS: return "MayOS";
        case MENU_APP: return native_menu_name(native->app);
        case MENU_GO: return native->app == NATIVE_FILES ? pointer_label("前往", "Go") : 0;
        case MENU_WINDOW: return L(WINDOW);
        case MENU_HELP: return L(HELP);
        default: return 0;
        }
    }
#endif
    switch (menu) {
    case MENU_MAYOS: return "MayOS";
    case MENU_APP: return window_menu_name(focus);
    case MENU_FILE: return focus == 0 || focus == 3 ? L(FILE) : 0;
    case MENU_EDIT: return focus == 0 || focus == 3 ? L(EDIT) : 0;
    case MENU_GO:
#ifdef MAYOS_INSTALLED_X11
        return focus < 0 ? pointer_label("前往", "Go") : 0;
#else
        return focus == 0 ? pointer_label("前往", "Go") : 0;
#endif
    case MENU_SECTIONS: return (focus == 1
#ifdef MAYOS_INSTALLED_X11
                                || focus == CONTROL_PANEL_WINDOW
#endif
                               ) ? pointer_label("分类", "Sections") : 0;
    case MENU_INPUT: return focus == 3 ? pointer_label("输入", "Input") : 0;
    case MENU_SHELL: return focus == 2 ? "Shell" : 0;
    case MENU_NAVIGATE: return focus == 4 ? pointer_label("导航", "Navigate") : 0;
    case MENU_VIEW: return focus < 0 ? L(VIEW) : 0;
    case MENU_WINDOW:
#ifdef MAYOS_INSTALLED_X11
        for (int i = NATIVE_FILES; i <= NATIVE_FIREFOX; i++)
            if (dock_state(native_dock[i])) return L(WINDOW);
#endif
        for (int i = 0; i < WINDOW_COUNT; i++)
            if (windows[i].open) return L(WINDOW);
        return 0;
    case MENU_HELP: return L(HELP);
    default: return 0;
    }
}

/* The live menu and status strip are shared with full-screen apps.
 * Only wallpaper and desktop shortcuts belong to the background. */
#ifdef MAYOS_INSTALLED_X11
static char link_previous[132];
static u32 link_click;
static int link_x(int i) { return W-139-(i/5)*124; }
static int link_y(int i) { return 96+(i%5)*101; }
static void desktop_links(void) {
    int count;
    const MayPortableLink *links = platform_portable_links(&count);
    for (int i=0; i<count; ++i) {
        int x=link_x(i), y=link_y(i);
        if (inside(mx,my,x,y,114,85)) ui_card(x,y-4,114,88,14,selected_fill);
        ui_bevel(x+31,y,52,52,surface_high,0);
        for (int pixel=0; pixel<256; ++pixel)
            if (links[i].mask[pixel/4] & (8>>(pixel%4)))
                rect(x+33+pixel%16*3,y+2+pixel/16*3,3,3,ink);
        const char *label=links[i].name;
        while (*label && text_width(label)>110) may_utf8_next(&label);
        desktop_caption(x + (114 - text_width(label)) / 2, y + 58, label);
    }
}
static int desktop_link_click(void) {
    int count;
    const MayPortableLink *links = platform_portable_links(&count);
    for (int i=0; i<count; ++i) {
        if (!inside(mx,my,link_x(i),link_y(i),114,85)) continue;
        if (!strcmp(link_previous,links[i].id) && ticks-link_click < 45) {
            if (!platform_portable_launch(links[i].id))
                notify(pointer_label("无法启动快捷方式","Shortcut unavailable"));
            link_previous[0]=0;
        } else {
            copy(link_previous,links[i].id,sizeof link_previous);
            link_click=ticks;
        }
        return 1;
    }
    link_previous[0]=0;
    return 0;
}
#endif
static void desktop(int background) {
    if (background) desktop_wallpaper();
#ifndef MAYOS_INSTALLED_X11
    rect(0, 0, W, 32, ui_surface(dark ? 0x050506 : 0xf9f9fb,panel));
    rect(0,31,W,1,ui_surface(accent_choice==6 && !high_contrast?MAY_MIKU_AQUA:dark?0x171719:line,line));
    if(classic_ui())rect(0,0,W,1,ink==0xffffff?ink:MAY_CLASSIC_HIGHLIGHT);
    /* Compact monitor mark and dynamically spaced menus.  Never place a
       label at a guessed x coordinate: font metrics decide the next origin. */
    int menu_x = 6;
    for (int i = 0; i < MENU_COUNT; i++) {
        const char *label = menu_label(i);
        if (!label) {
            menu_left[i] = menu_right[i] = 0;
            continue;
        }
#ifdef MAYOS_LINUX
        int branded = i == MENU_MAYOS && show_brand;
        int padding = 11;
        int width = (branded ? 62 : text_width(label)) + 22;
#else
        int padding = i == MENU_MAYOS ? 40 : 11;
        int width = text_width(label) + padding + 11;
#endif
        menu_left[i] = menu_x;
        menu_right[i] = menu_x + width;
        int menu_hot=active_menu==i || (active_menu<0 && inside(mx,my,menu_x,1,width,30));
        if(menu_hot) ui_rect(menu_x,2,width,28,8,selected_fill);
#ifdef MAYOS_LINUX
        if (branded) linux_wordmark(menu_x + 11, 7, 62, menu_hot?selection_ink():ink);
        else
#endif
            text(menu_x + padding, 6, label, menu_hot?selection_ink():i==MENU_APP?ink:muted);
        menu_x += width + 2;
    }
#ifndef MAYOS_LINUX
    soft_roundrect(18, 8, 18, 14, 3, ink);
    soft_roundrect(20, 10, 14, 10, 2,
                   active_menu == MENU_MAYOS || (active_menu < 0 &&
                   inside(mx, my, menu_left[0], 1, menu_right[0] - menu_left[0], 30))
                   ? selected_fill : dark ? 0x050506 : 0xf9f9fb);
    rect(25, 22, 4, 2, ink);
    rect(22, 24, 10, 1, ink);
#endif
#endif /* independent top strip belongs only to the legacy desktop */
    int count = 0;
    for (int i = 4; background && i < FS_MAX && count < 15; i++) {
        if (!files[i].used || files[i].parent != 2) continue;
        int x = 125 + (count % 5) * 124, y = 96 + (count / 5) * 100;
        int hover = inside(mx, my, x, y, 104, 90);
        int highlighted=selected==i || hover || (desktop_note_selected && !strcmp(files[i].name,"Notes.txt"));
        if (classic_ui()) {
            /* The classic dark glyph needs its own neutral surface on both
             * dark factory and busy anime/photo wallpapers. Keep the
             * original pointer/selection bounds and the adaptive caption. */
            if(highlighted)ui_card(x,y-3,104,82,2,selected_fill);
            ui_card(x+21,y,50,50,2,panel);
        } else if ((desktop_style == DESKTOP_BING && wallpaper_date[0]) || desktop_style == DESKTOP_MIKU || highlighted)
            ui_card(x + 12, y - 3, 68, 79, 17, selected_fill);
        icon(x + 21, y, files[i].dir ? 0 : 5, 50);
#ifdef MAYOS_INSTALLED_X11
        int caption_width=text_width(files[i].name);
        desktop_caption(classic_ui()&&caption_width<104?x+(104-caption_width)/2:x,y+58,files[i].name);
#else
        text(x, y + 58, files[i].name, ink);
#endif
        count++;
    }
#ifdef MAYOS_INSTALLED_X11
    if (background) desktop_links();
#endif
#ifndef MAYOS_INSTALLED_X11
    const int status_icons[] = {4, 8, 7, 12};
    for (int i = 0; i < 4; i++)
        symbol(TOP_STATUS_LEFT + i * TOP_STATUS_STEP, 7, status_icons[i], 18, muted);
#endif
#ifdef MAYOS_LINUX
    /* One snapshot per frame, shared by the strip, popover and settings. */
    const char *days[]={pointer_label("周日","Sun"),pointer_label("周一","Mon"),
        pointer_label("周二","Tue"),pointer_label("周三","Wed"),pointer_label("周四","Thu"),
        pointer_label("周五","Fri"),pointer_label("周六","Sat")};
    clock_face(&desktop_time,clock_prefs,time(NULL),days);
#ifndef MAYOS_INSTALLED_X11
    text(W-18-text_width(desktop_time.bar),6,desktop_time.bar,muted);
#endif
#else
    /* The freestanding desktop has no wall-clock source. */
    text(W-154,6,"Uptime (s)",muted);
    numtext(W-70,6,ticks/100,muted);
#endif
}
/* Give every client the reclaimed rows at its top. Drawing and mouse,
 * keyboard, selection drag and paging all use this same temporary viewport;
 * geometry, maximize/restore, position and the bottom edge never move. */
static Window window_bounds(int id) {
    Window w = windows[id];
    if (id == immersive) {
        /* Client coordinates normally exclude a one-pixel outer border. */
        w.x = -1;
#ifdef MAYOS_INSTALLED_X11
        w.y = 0;
#else
        w.y = 32;
#endif
        w.w = W + 2;
        w.h = H - w.y + 1;
    }
    return w;
}

static Window client_window(int id) {
    Window client = window_bounds(id);
#ifdef MAYOS_INSTALLED_X11
    int recovered = (id == 1 ? SETTINGS_ORIGIN : APP_ORIGIN) - window_bar(id).height;
    client.y -= recovered;
    client.h += recovered;
#endif
    return client;
}

static int window_control_x(const Window *w, WindowBar bar, int index) {
#ifdef MAYOS_INSTALLED_X11
    if (classic_windows) return w->w-title_px(4,bar.scale)-(3-index)*(bar.button+title_px(2,bar.scale));
    return w->w - title_px(chrome_control_offset(index), bar.scale);
#else
    return w->w - 14 - bar.button - (2 - index) * (bar.button + 3);
#endif
}

static int window_control_hit(const Window *w, WindowBar bar, int index, int x, int y) {
    return inside(x - w->x, y - w->y, window_control_x(w, bar, index),
                  bar.top, bar.button, bar.button);
}

#ifdef MAYOS_INSTALLED_X11
/* Painted edges do not expand mouse targets. System and client coordinates
 * remain independent, including when an app is maximized or clipped. */
static void classic_focus_rect(int x,int y,int w,int h,u32 color) {
    if(w<4 || h<4)return;
    for(int i=1;i<w-1;i+=2){rect(x+i,y,1,1,color);rect(x+i,y+h-1,1,1,color);}
    for(int j=1;j<h-1;j+=2){rect(x,y+j,1,1,color);rect(x+w-1,y+j,1,1,color);}
}
static void classic_rule(int x,int y,int width) {
    if(width<=0)return;
    rect(x,y,width,1,high_contrast?ink:MAY_CLASSIC_LINE);
    if(!high_contrast)rect(x,y+1,width,1,MAY_CLASSIC_HIGHLIGHT);
}
static void classic_grip(int x,int y,int height) {
    for(int j=0;j<height-1;j+=4){
        rect(x,y+j,1,1,high_contrast?ink:MAY_CLASSIC_LINE);
        if(!high_contrast)rect(x+1,y+j+1,1,1,MAY_CLASSIC_HIGHLIGHT);
    }
}
static int pressed_title_window = -1, pressed_title_control;
/* The in-shell frame mirrors MayOS Classic's native WM decorations. */
static void classic_strip(int x,int y,int w,int h,int active) {
    if (high_contrast) { rect(x,y,w,h,active?ink:panel); return; }
    /* The darker initial half keeps the left-aligned caption legible.
     * Avoid a new framebuffer allocation for every title or popup. */
    u32 a=active?0x0a2867:0x687687, m=active?0x234c88:0x8a96a0;
    u32 b=active?0x819ec1:0xa5afb8;
    for(int i=0;i<w;i++){
        unsigned k=(unsigned)i*255u/(unsigned)(w>1?w-1:1);
        rect(x+i,y,1,h,k<135u?blend(a,m,k*255u/135u):blend(m,b,(k-135u)*255u/120u));
    }
}
static void window_caption(const Window *w, WindowBar bar, int id) {
    int inset = title_px(CHROME_INSET, bar.scale);
    int hot=focus==id && platform_menu()->app==NATIVE_NONE;
    if (classic_windows) {
        inset=title_px(5,bar.scale);
        classic_strip(w->x+3,w->y+3,w->w-6,bar.height-3,hot);
        rect(w->x+1,w->y+bar.height-1,w->w-2,1,high_contrast?ink:MAY_CLASSIC_SHADOW);
    } else rect(w->x + inset, w->y + bar.height - 1, w->w - 2 * inset, 1, line);
    const int icons[] = {0, 1, 2, 5, 4,
#ifdef MAYOS_TASK_MANAGER
                         11,
#endif
                         LINUX_ICON_DIRECT + LINUX_ICON_CALCULATOR, 1};
    _Static_assert(sizeof(icons) / sizeof(*icons) == WINDOW_COUNT, "Missing title icon");
    u32 caption=classic_windows?(high_contrast?(hot?panel:ink):hot?0xffffff:0x141414):(focus==id?ink:muted);
    symbol(w->x + inset, w->y + (bar.height - bar.icon) / 2, icons[id], bar.icon, classic_windows?caption:muted);
    int x = w->x + title_px(CHROME_TEXT, bar.scale);
    int right = w->x + window_control_x(w, bar, 0) - title_px(8, bar.scale);
    int h = title_px(19, bar.scale), cell = title_px(8, bar.scale);
    const char *title = window_menu_name(id);
    if (classic_windows) {
        h=title_px(17,bar.scale); cell=title_px(8,bar.scale);
        int left=w->x+inset+bar.icon+title_px(5,bar.scale), span=0;
        for(const char *p=title;*p;)span+=glyph_width(may_utf8_next(&p))/8*cell;
        x=left;
        if(x+span>right)x=right-span;
        if(x<left)x=left;
    }
    while (*title) {
        int cp = may_utf8_next(&title), src = glyph_width(cp), advance = src / 8 * cell;
        if (x + advance > right) break;
        app_glyph(x, w->y + (bar.height - h) / 2, glyph_pixels(cp, display_language),
                  16, src, 20, advance, h, caption);
        x += advance;
    }
}
#endif
#ifdef MAYOS_LINUX
enum { WINDOW_RADIUS = 12, WINDOW_INNER_RADIUS = WINDOW_RADIUS - 1 };

/* Keep background and antialiased borders where the rectangular client
 * surface meets either bottom corner. The title bar reserves the top corners. */
static void window_bottom_corners(const Window *w,
    u32 saved[2][WINDOW_INNER_RADIUS][WINDOW_INNER_RADIUS], int restore) {
    const int r = WINDOW_INNER_RADIUS;
    for (int row = 0; row < r; row++) {
        int y = w->y + w->h - 2 - row;
        if (y < 0 || y >= H) continue;
        int dy = (r - row - 1) * 2 + 1;
        for (int col = 0; col < r; col++) {
            int dx = (r - col - 1) * 2 + 1;
            if (dx * dx + dy * dy <= 4 * r * r) break;
            int columns[] = {w->x + 1 + col, w->x + w->w - 2 - col};
            for (int side = 0; side < 2; side++) {
                int x = columns[side];
                if (x < 0 || x >= W) continue;
                if (restore) pixels[y * W + x] = saved[side][row][col];
                else saved[side][row][col] = pixels[y * W + x];
            }
        }
    }
}
#endif

static void frame(int id) {
    Window *w = &windows[id];
#ifdef MAYOS_LINUX
    u32 edge = focus == id && !high_contrast
        ? (dark ? 0x5b5c64 : 0xa6a8b0) : line;
    if (classic_windows) {
        ui_bevel(w->x,w->y,w->w,w->h,panel,0);
    } else {
        soft_roundrect(w->x, w->y, w->w, w->h, WINDOW_RADIUS, edge);
        soft_roundrect(w->x + 1, w->y + 1, w->w - 2, w->h - 2, WINDOW_RADIUS - 1, panel);
    }
#else
    soft_roundrect(w->x + 8, w->y + 12, w->w, w->h, 25,
                   dark ? 0x010102 : 0xcccdd1);
    ui_card(w->x, w->y, w->w, w->h, 25, panel);
#endif
    WindowBar bar = window_bar(id);
#ifdef MAYOS_INSTALLED_X11
    window_caption(w, bar, id);
#else
    if (id != 1) {
        rect(w->x + 24, w->y + APP_ORIGIN, w->w - 48, 1, line);
        int icon = id == 0 ? 0 : id == 4 ? 4 : id == 3 ? 5 : 2;
        const char *title = id < 4 ? window_menu_name(id) : w->title;
        symbol(w->x + 18, w->y + 11, icon, 22, muted);
        text(w->x + 48, w->y + 11, title, focus == id ? ink : muted);
#ifndef MAYOS_LINUX
        for (int i = 0; i < 3; i++)
            stroke(w->x + w->w - 8 - i * 5, w->y + w->h - 4,
                   w->x + w->w - 4, w->y + w->h - 8 - i * 5, 1, muted);
#endif
    }
#endif
    const int kinds[] = {15, w->max ? 29 : 16, 14};
    for (int i = 0; i < 3; i++) {
        int x = w->x + window_control_x(w, bar, i), y = w->y + bar.top;
        int hover = focus == id && window_control_hit(w, bar, i, mx, my);
#ifdef MAYOS_INSTALLED_X11
        if (classic_windows) {
            int hot=focus==id && platform_menu()->app==NATIVE_NONE;
            u32 fg=ink;
            int down=hover && hot && pressed_title_window==id && pressed_title_control==i;
            ui_bevel(x,y,bar.button,bar.button,hover&&hot&&!high_contrast?MAY_CLASSIC_BEVEL_LIGHT:panel,down);
            symbol(x+(bar.button-bar.icon+1)/2+down,w->y+(bar.height-bar.icon)/2+down,kinds[i],bar.icon,fg);
            continue;
        }
#endif
        if (hover) soft_roundrect(x, y, bar.button, bar.button, bar.radius, selected_fill);
#ifdef MAYOS_INSTALLED_X11
        symbol(x + (bar.button - bar.icon + 1) / 2, w->y + (bar.height - bar.icon) / 2,
               kinds[i], bar.icon, hover ? ink : muted);
#else
        symbol(x + 6, y + 6, kinds[i], 20, hover ? ink : muted);
#endif
    }
#ifndef MAYOS_LINUX
    if (high_contrast)
        border(w->x + 2, w->y + 2, w->w - 4, w->h - 4, line);
#endif
}
static const char *pointer_label(const char *zh, const char *en) {
    return display_language == MAY_ZH_HANS || display_language == MAY_ZH_HANT ? zh : en;
}

#ifndef MAYOS_INSTALLED_X11
/* Keep the legacy desktop controls and Windows pointer choices in one Settings tab. */
static void personalization(int x, int y, int width) {
    heading_text(x, y - 8, pointer_label("个性化", "Personalization"), ink);
    button(x, y + 33, 142, pointer_label("鼠标指针", "Mouse pointer"), !desktop_options);
    button(x + 154, y + 33, 142, pointer_label("桌面", "Desktop"), desktop_options);
    if (desktop_options) {
        text(x, y + 81, pointer_label("桌面背景", "Background"), ink);
        const char *styles[] = {pointer_label("柔和渐变", "Gradient"), pointer_label("纯色背景", "Solid"),
                                pointer_label("网格背景", "Grid"), pointer_label("Bing 每日", "Bing daily")};
        for (int i = 0; i < DESKTOP_MIKU; i++)
            button(x + i * 132, y + 108, 122, styles[i], desktop_style == i);
#ifdef MAYOS_INSTALLED_X11
        button(x, y + 150, 122, "Miku", desktop_style == DESKTOP_MIKU);
        if (desktop_style == DESKTOP_MIKU)
            text(x + 132, y + 155, miku_wallpaper_ready
                 ? pointer_label("本地 Miku 壁纸", "Local Miku wallpaper")
                 : pointer_label("请先导入高清壁纸", "Import HD wallpaper first"), muted);
        if (desktop_style == DESKTOP_BING)
            text(x + 132, y + 155, wallpaper_date[0]
                 ? wallpaper_date : pointer_label("等待 Bing 壁纸", "Waiting for Bing"), muted);
#else
        if (desktop_style == DESKTOP_BING) {
            if (wallpaper_date[0]) {
                int end = text(x, y + 150, pointer_label("Bing 壁纸 · ", "Bing wallpaper · "), muted);
                text(end, y + 150, wallpaper_date, muted);
            } else {
#ifdef MAYOS_LINUX
                const char *status = low_memory_mode()
                    ? pointer_label("低内存模式已暂停 Bing 壁纸。", "Bing wallpaper is paused in low-memory mode.")
                    : pointer_label("等待 Bing，暂用自带背景。", "Waiting for Bing. Using the built-in background.");
                text(x, y + 150, status, muted);
#elif defined(MAYOS_USE_BEARSSL)
                unsigned days, seconds;
                const char *status = may_time_read(&days, &seconds)
                    ? pointer_label("等待 Bing，暂用自带背景。", "Waiting for Bing. Using the built-in background.")
#ifdef MAYOS_ROUGHTIME
                    : pointer_label("正在等待已签名的网络时间。", "Waiting for signed network time.");
#else
                    : pointer_label("验签 UTC 后自动下载。", "Verify signed UTC to start automatic downloads.");
#endif
                text(x, y + 150, status, muted);
#else
                text(x, y + 150, pointer_label("当前构建使用离线壁纸。", "This build uses offline wallpapers."), muted);
#endif
            }
        }
#endif
        text(x, y + 188, pointer_label("桌面版本标识", "Desktop version label"), ink);
        button(x, y + 216, 142, pointer_label("显示", "Show"), show_brand);
        button(x + 154, y + 216, 142, pointer_label("隐藏", "Hide"), !show_brand);
        button(x, y + 290, 174, pointer_label("恢复默认设置", "Restore defaults"), 0);
        button(x + 190, y + 290, 174, pointer_label("Miku 主题色", "Miku accent"), accent_choice == 6);
        return;
    }
    text(x, y + 80, pointer_label("样式", "Style"), muted);
    button(x + 96, y + 75, 128, pointer_label("黑色指针", "Dark pointer"), cursor_style == POINTER_DARK);
    button(x + 230, y + 75, 128, pointer_label("白色默认", "White default"), cursor_style == POINTER_LIGHT);
    button(x + 364, y + 75, 148, pointer_label("恢复默认", "Restore default"), 0);
    text(x, y + 118, pointer_label("大小", "Size"), muted);
    const char *sizes[] = {pointer_label("小", "Small"), pointer_label("标准", "Standard"),
                           pointer_label("大", "Large")};
    for (int i = 0; i < 3; i++)
        button(x + 96 + i * 101, y + 113, 94, sizes[i], pointer_size == i);

    int card_y = y + 158;
    ui_card(x, card_y, width, 155, 16, bg);
    text(x + 14, card_y + 9, pointer_label("自定义指针", "Custom pointer"), ink);
    const char *sources[] = {"Cursor.ppm", "Cursor.cur", "Cursor.ani",
                             pointer_label("镜像导入", "ISO import")};
    for (int i = 0; i < POINTER_SOURCES; i++)
        button(x + 14 + i % 2 * 142, card_y + 38 + i / 2 * 36, 133,
               sources[i], cursor_choice == i);

    int preview_x = x + width - 170, preview_y = card_y + 18;
    ui_card(preview_x, preview_y, 150, 115, 10, panel);
    for (int row = 0; row < 5; row++)
        for (int col = 0; col < 8; col++)
            rect(preview_x + 10 + col * 16, preview_y + 10 + row * 16, 16, 16,
                 (row + col) & 1 ? surface_high : selected_fill);
    if (preview_cursor.count) {
        u32 index = may_cursor_frame(&preview_cursor, ticks - cursor_preview_start);
        const MayCursorFrame *frame = &preview_cursor.frames[index];
        draw_pointer_frame(frame, preview_x + 74, preview_y + 45, 36);
        text(preview_x + 10, preview_y + 93, preview_cursor.steps > 1 ?
            pointer_label("动画预览", "Animated preview") : pointer_label("静态预览", "Static preview"), muted);
    } else {
        text(preview_x + 10, preview_y + 93, pointer_label("没有预览", "No preview"), muted);
    }
    text(x + 14, card_y + 116, preview_cursor.count ?
         pointer_label("点击应用以更换指针", "Apply to change the pointer") :
         pointer_label("文件缺失或格式不支持", "Missing or unsupported file"), muted);
    button(x + width - 138, y + 326, 138, pointer_label("应用指针", "Apply pointer"),
           preview_cursor.count != 0);
    text(x, y + 333, cursor_style == POINTER_CUSTOM && cursor_active_source == cursor_choice ?
         pointer_label("当前使用此自定义指针", "Current custom pointer") :
         pointer_label("CUR、ANI 或旧版 PPM", "CUR, ANI or legacy PPM"), muted);
}

#endif
static const char *settings_label(int tab) {
    const char *labels[] = {L(GENERAL), L(DISPLAY), L(SOUND), L(NETWORK),
#ifdef MAYOS_INSTALLED_X11
        L(APPEARANCE), L(UPDATES), L(ABOUT), L(LANG_REGION), pointer_label("开源组件", "Open source"),
        pointer_label("鼠标指针", "Pointer"), pointer_label("日期与时间", "Date & Time"),
        pointer_label("硬件兼容性", "Hardware")};
#else
        pointer_label("个性化", "Personalization"), L(UPDATES), L(ABOUT),
        L(LANG_REGION), pointer_label("开源组件", "Open source")};
#endif
    return labels[tab];
}
static int settings_match(int tab) {
#ifdef MAYOS_INSTALLED_X11
    if (tab==SETTINGS_HARDWARE && hw_build() &&
        contains("disc driver-disc driver iso guangpan",settings_search)) return 1;
    if (tab==SETTINGS_NETWORK && hw_build() &&
        contains("wifi wi-fi wlan wireless wuxian wififix zhushou",settings_search)) return 1;
    const char *keywords[] = {"general device storage MayFS profile rename session tongyong shebei",
        "display resolution scale monitor xianshi suofang", "sound audio volume shengyin yinliang",
        "network ethernet ip address dns gateway wangluo", "personalization appearance dark light theme accent desktop wallpaper miku bing motion contrast waiguan bizhi zhuti",
        "updates update github gengxin", "about version kernel cpu memory guanyu", "language region locale yuyan",
        "open source licenses kaiyuan", "mouse pointer size cursor shubiao zhizhen",
        "clock time date timezone zone utc ntp format 12h 24h riqi shijian shiqu",
        "hardware devices device manager pnp usb sdio shebei compatibility driver firmware wifi wi-fi gpu audio pci wlan diagnostics yingjian qudong gujian jianrong xianka wangka"};
    _Static_assert(sizeof(keywords)/sizeof(*keywords) == SETTINGS_TAB_COUNT, "Missing settings keywords");
#else
    const char *keywords[] = {"general device storage MayFS", "display resolution scale",
        "sound audio", "network ethernet ip", "personalization desktop pointer mouse",
        "updates update", "about version kernel", "language region locale", "open source licenses"};
#endif
    return contains(settings_label(tab), settings_search) || contains(keywords[tab], settings_search);
}
static void select_settings(int tab) {
#ifdef MAYOS_INSTALLED_X11
    cp_mark(tab);
    wf_leave();
    disc_leave();
    settings_focus = -1;
    settings_grid = tab == SETTINGS_LANGUAGE;
    settings_reveal = pref_reset_armed = pref_snapshot_valid = 0;
#endif
    if (tab != settings_tab) {
#ifndef MAYOS_INSTALLED_X11
        animate_window(1);
#endif
        language_choice = display_language;
        language_save_failed = 0;
#ifdef MAYOS_INSTALLED_X11
        if (tab == SETTINGS_POINTER) {
#else
        if (tab == SETTINGS_PERSONAL) {
#endif
            u32 size;
            int preset = cursor_style == POINTER_CUSTOM ? cursor_active_source :
                platform_pointer_asset(&size) ? POINTER_ISO : POINTER_CUR;
            cursor_select(preset, 0);
        }
    }
    settings_tab = tab;
#ifdef MAYOS_INSTALLED_X11
    if (tab == SETTINGS_SOUND) {
        sound_level = platform_audio_rescan();
        sound_mute_refresh();
    }
#else
    if (tab == SETTINGS_SOUND) sound_level = platform_audio_volume();
#endif
}
#ifdef MAYOS_INSTALLED_X11
/* Keep the panel and property sheet separate shell-managed clients. Tile only
 * the untouched factory panel; never overwrite a user-moved or maximized window. */
static void cp_pair(void) {
    Window *p=&windows[CONTROL_PANEL_WINDOW];
    if(!p->max && p->x==309 && p->y==97 && p->w==662 && p->h==445){
        p->x=27;p->y=124;p->w=408;p->h=430;
    }
    if(!p->open)raise_window(CONTROL_PANEL_WINDOW);
}
#endif
static void open_settings(int tab) {
    settings_search[0] = 0;
    settings_search_active = 0;
#ifdef MAYOS_INSTALLED_X11
    if(tab==SETTINGS_GENERAL){raise_window(CONTROL_PANEL_WINDOW);return;}
    cp_pair();
#endif
    raise_window(1);
    select_settings(tab);
}
#ifndef MAYOS_INSTALLED_X11
#define SETTINGS_SEARCH_Y 82
#define SETTINGS_ROW_Y (SETTINGS_SEARCH_Y + 46)
#define SETTINGS_ROW_HEIGHT APP_PX(32)
#define SETTINGS_ITEM_HEIGHT APP_PX(29)
#endif

static MayReleasePreview remote_release;
static int remote_loading, remote_result = -2;
#ifdef MAYOS_LINUX
static char update_target[24];
static int install_available;
#endif
/* The latest feed fits both transports and has an explicit end marker. */
static char remote_response[2048];
static int explorer_loading;

static void remote_update_start(void) {
    static const char url[] =
        "https://raw.githubusercontent.com/ZhongYeMay/MayOS/main/website/update-latest-beta-v1.txt";
    if (explorer_loading) {
        copy(remote_response, "Explorer is loading a page. Try again shortly.", sizeof(remote_response));
        remote_result = -1;
        return;
    }
    remote_loading = platform_web_start(url);
    if (!remote_loading) {
        platform_web_poll(remote_response, sizeof(remote_response));
        remote_result = -1;
    }
}

static void remote_update_poll(void) {
    if (!remote_loading) return;
    remote_loading = platform_web_poll(remote_response, sizeof(remote_response));
    if (!remote_loading) {
#ifdef MAYOS_LINUX
        int linux_desktop = 1;
#else
        int linux_desktop = 0;
#endif
        remote_result = feed_parse(remote_response, MAYOS_VERSION, linux_desktop, &remote_release);
#ifdef MAYOS_LINUX
        install_available = platform_install_target(update_target, sizeof(update_target)) &&
            feed_parse(remote_response, "0.0.0", 2, &remote_release) == 1 && remote_release.url[0];
        if (install_available) remote_result = 1;
#endif
        if (remote_result >= 0) serial("MayOS: GitHub release feed parsed\n");
        dirty = 1;
    }
}

static void update_notes(int x, int y, int width, const char *value) {
    for (int row = 0; row < 2 && *value; row++) {
        char line_text[110];
        int length = 0, last_space = 0;
        while (value[length] && length < (int)sizeof(line_text) - 1) {
            int bytes = 1;
            while (bytes < 4 && (value[length + bytes] & 0xc0) == 0x80) bytes++;
            if (length + bytes >= (int)sizeof(line_text)) break;
            memcpy(line_text + length, value + length, (u32)bytes);
            line_text[length + bytes] = 0;
            if (text_width(line_text) > width) break;
            if (value[length] == ' ') last_space = length;
            length += bytes;
        }
        if (!length) return;
        if (value[length] && last_space) length = last_space;
        line_text[length] = 0;
        text(x, y + 18 * row, line_text, muted);
        value += length;
        while (*value == ' ') value++;
    }
}

static const char *browser_button(void) {
#ifdef MAYOS_LINUX
    if (platform_browser_ready()) return pointer_label("打开 Firefox", "Open Firefox");
#endif
    return pointer_label("打开 Explorer", "Open Explorer");
}

#ifdef MAYOS_INSTALLED_X11
#include "../linux/installed/settings.h"

static int settings_keyboard_front(void) {
    return !start_open && !top_panel && focus == 1 && windows[1].open && !windows[1].min;
}

int gui_settings_backtab_ready(void) {
    if(active_menu>=0||context_open||dock_popup>=0||modal||egg_open||display_trial_deadline)return 0;
    if(!start_open&&!top_panel&&focus==CONTROL_PANEL_WINDOW&&windows[focus].open&&!windows[focus].min)return 1;
    return settings_keyboard_front() && !settings_search_active && !wf_help && !wf_view &&
           !disc_showing() && pref_count > pref_body;
}
#else
static void settings(Window *w) {
    int x = w->x, y = w->y, cx = x + 264, cy = y + 53, cw = w->w - 286;
    rect(x + 1, y + SETTINGS_ORIGIN, 240, w->h - SETTINGS_ORIGIN - 2, dark ? 0x080809 : 0xf7f7f9);
    rect(x + 240, y + SETTINGS_ORIGIN, 1, w->h - SETTINGS_ORIGIN - 2, line);
#ifndef MAYOS_INSTALLED_X11
    heading_text(x + 20, y + 49, L(SETTINGS), ink);
#endif
    int search_y = y + SETTINGS_SEARCH_Y;
    ui_card(x + 18, search_y, 207, APP_PX(34), APP_PX(17), settings_search_active ? selected_fill :
            dark ? 0x111113 : surface_high);
    symbol(x + 28, search_y + 8, 19, 15, muted);
    text(x + 51, search_y + 9, settings_search[0] ? settings_search : L(SEARCH_SETTINGS),
         settings_search[0] ? ink : muted);
    if (settings_search[0]) symbol(x + 204, search_y + 9, 14, 14, muted);
    const int tab_icons[] = {1, 23, 24, 8, 25, 26, 27, 28, 5};
    int row = 0;
    for (int i = 0; i < SETTINGS_TAB_COUNT; i++) {
        if (!settings_match(i)) continue;
        int yy = y + SETTINGS_ROW_Y + row++ * SETTINGS_ROW_HEIGHT;
        if (settings_tab == i)
            soft_roundrect(x + 18, yy, 207, SETTINGS_ITEM_HEIGHT, 9, selected_fill);
        symbol(x + 29, yy + 5, tab_icons[i], APP_PX(18), settings_tab == i ? ink : muted);
        text(x + 61, yy + 4, settings_label(i), settings_tab == i ? ink : muted);
    }
    if (!row) text(x + 18, y + SETTINGS_ROW_Y + 7, pointer_label("没有匹配项目", "No matching settings"), muted);

    if (settings_tab == SETTINGS_LANGUAGE) {
        heading_text(cx, cy - 8, L(LANG_REGION), ink);
        text(cx, cy + 28, L(DISPLAY_LANGUAGE), muted);
        text_face(cx + cw - text_width(languages[display_language].name), cy + 28,
                  languages[display_language].name, ink, display_language);
        language_grid(cx, cy + 57, cw, language_choice, ink, muted);
        int changed = language_choice != display_language;
        if (changed) {
            button(cx, cy + 273, 118, L(CANCEL), 0);
            button(cx + cw - 136, cy + 273, 136, L(APPLY), 1);
        }
        if (language_save_failed) text(cx, cy + 316, L(SAVE_ERROR), ink);
        else if (!disk_ready) text(cx, cy + 316, L(SESSION_ONLY), muted);
    } else if (settings_tab == SETTINGS_ABOUT) {
        heading_text(cx, cy - 8, L(ABOUT), ink);
        /*
         * Supplied reference: 1320x580 card with black #000 interior,
         * #292929 rounded outline, white monitor+name and muted gray version.
         * Native 1280x720 layout follows the approved 16:9 reference.
         */
        const int card_top = cy + 48, card_height = 230;
        u32 card_bg = dark ? 0x000000 : 0xffffff;
        ui_card(cx, card_top, cw, card_height, 24, card_bg);
#ifdef MAYOS_LINUX
        linux_wordmark(cx + 18, card_top + 18, 126, ink);
        reference_text(cx + 18, card_top + 55, "Version " MAYOS_RELEASE, muted, 0);
#else
        /* Draw the monitor directly (no generic gear tile).
         * Original Easter-egg click region at (220,190) is unchanged. */
        reference_monitor_icon(cx + 18, card_top + 31, ink, card_bg);
        reference_text(cx + 57, card_top + 18, "MayOS", ink, 1);
        reference_text(cx + 57, card_top + 48, "Version " MAYOS_RELEASE, muted, 0);
#endif
        rect(cx + 18, card_top + 96, cw - 36, 1, line);
        /* The three rows intentionally have no icons, chips or secondary
           descriptions: exact hierarchy of the approved reference. */
        reference_text(cx + 18, card_top + 126, "Kernel", muted, 0);
#ifdef MAYOS_LINUX
        reference_right_label(cx + cw - 18, card_top + 126, "Linux x86_64", ink);
#else
        reference_right_label(cx + cw - 18, card_top + 126, "MayKernel x86_64", ink);
#endif
        reference_text(cx + 18, card_top + 158, "Build", muted, 0);
        reference_right_label(cx + cw - 18, card_top + 158, "Development Preview", ink);
        reference_text(cx + 18, card_top + 190, "Architecture", muted, 0);
        reference_right_label(cx + cw - 18, card_top + 190, "64-bit", ink);
        /* Device rename/Credits remain available beneath the card,
           outside the screenshot-specific component. */
    } else if (settings_tab == SETTINGS_UPDATES) {
        heading_text(cx, cy - 8, L(UPDATES), ink);
        ui_card(cx, cy + 29, cw, 103, 18, bg);
#ifdef MAYOS_LINUX
        linux_wordmark(cx + 18, cy + 50, 104, ink);
        reference_text(cx + 136, cy + 44, MAYOS_VERSION, ink, 1);
#else
        reference_text(cx + 18, cy + 42, "MayOS " MAYOS_VERSION, ink, 1);
#endif
        text(cx + 18, cy + 88, platform_kernel(), muted);
#ifdef MAYOS_LINUX
        cy -= 12;
#endif
        button(cx, cy + 149, 200,
               remote_loading ? pointer_label("检查中…", "Checking…") :
               pointer_label("从 GitHub 检查", "Check GitHub"), !remote_loading);
        if (!remote_loading) {
            const char *state = remote_result == -2 ? pointer_label("尚未检查", "Not checked") :
                remote_result < 0 ? pointer_label("无法验证 GitHub 更新列表", "Could not read GitHub release feed") :
                remote_result == 0 ? pointer_label("没有更新版本", "No newer version") :
                #ifdef MAYOS_LINUX
                install_available ? pointer_label("可安装的 MayKernel 版本", "MayKernel release for selected disk") :
#endif
                pointer_label("发现新版本", "New version available");
            text(cx, cy + 197, state, ink);
            if (remote_result == 1) {
                text(cx, cy + 225, remote_release.name, ink);
                text(cx + 256, cy + 225, remote_release.tag, muted);
                text(cx, cy + 250, remote_release.date, muted);
                text(cx + 132, cy + 250, "x86_64", muted);
                text(cx + 230, cy + 250, remote_release.kernel, muted);
                text(cx, cy + 275, pointer_label("镜像大小", "Image size"), muted);
                u32 size_tenths = (u32)(((u64)remote_release.bytes * 10u + 524288u) / 1048576u);
                char size[28], fraction[12];
                number(size, size_tenths / 10u);
                copy(size + strlen(size), ".", sizeof(size) - strlen(size));
                number(fraction, size_tenths % 10u);
                copy(size + strlen(size), fraction, sizeof(size) - strlen(size));
                copy(size + strlen(size), " MiB", sizeof(size) - strlen(size));
                text(cx + 138, cy + 275, size, ink);
                update_notes(cx, cy + 296, cw, remote_release.summary);
                text(cx, cy + 334, pointer_label("安装预计数分钟，另计重启时间",
                                                  "Installation estimate: a few minutes, plus restarts"), muted);
#ifdef MAYOS_LINUX
                if (media_state == 1 || media_state == 3) {
                    text(cx, cy + 348, media_state == 3 ? pointer_label("正在写入备用槽", "Installing to spare slot") :
                                                         pointer_label("正在下载并校验", "Downloading and verifying"), muted);
                    int span = cw - 68;
                    soft_roundrect(cx, cy + 376, span, 8, 4, line);
                    int fill = span * media_percent / 100;
                    if (fill) soft_roundrect(cx, cy + 376, fill, 8, 4, accent);
                    numtext(cx + span + 10, cy + 368, (u32)media_percent, ink);
                    text(cx + span + 36, cy + 368, "%", ink);
                } else if (media_state == 4) {
                    text(cx, cy + 355, pointer_label("安装完成，重启后试用新版", "Installed. Restart to try the new version."), ink);
                } else if (media_state == 2) {
                    text(cx, cy + 358, pointer_label("已校验并保存 /tmp/MayOS-update.iso",
                                                     "Verified and saved /tmp/MayOS-update.iso"), muted);
                } else if (remote_release.url[0]) {
                    button(cx, cy + 355, 230, install_available ?
                           pointer_label("下载并安装 MayKernel", "Download and install MayKernel") :
                           pointer_label("下载 ISO", "Download ISO"), media_state >= 0);
                    if (install_available) text(cx + 242, cy + 362, update_target, muted);
                    if (media_state < 0) text(cx + 332, cy + 362, pointer_label("更新失败", "Update failed"), muted);
                }
#else
                text(cx, cy + 358, pointer_label("请从发布页获取并启动安装 ISO",
                                                  "Get the installer ISO from GitHub Releases"), muted);
#endif
            } else if (remote_result < 0 && remote_result != -2 && remote_response[0] &&
                       text_width(remote_response) <= cw) {
                text(cx, cy + 227, remote_response, muted);
            }
        }
    } else if (settings_tab == SETTINGS_DISPLAY) {
        MayDisplayInfo info;
        display_get_info(&info);
        heading_text(cx, cy - 8, L(DISPLAY), ink);
        ui_card(cx, cy + 40, cw, 116, 18, bg);
#ifdef MAYOS_LINUX
        symbol(cx + 15, cy + 54, 23, 34, ink);
#else
        reference_monitor_icon(cx + 18, cy + 62, ink, bg);
#endif
        text(cx + 62, cy + 57, pointer_label("当前显示器", "Current display"), ink);
        char value[48];
        number(value, info.width);
        int length = strlen(value);
        copy(value + length, " × ", sizeof(value) - length);
        number(value + strlen(value), info.height);
        text(cx + 62, cy + 84, value, muted);
        number(value, info.bpp);
        copy(value + strlen(value), "-bit", sizeof(value) - strlen(value));
        text(cx + cw - 18 - text_width(value), cy + 84, value, muted);
        text(cx + 18, cy + 123, pointer_label("刷新率", "Refresh rate"), muted);
        const char *refresh = pointer_label("由固件管理", "Firmware managed");
        if (info.refresh_known) {
            number(value, info.refresh_hz);
            copy(value + strlen(value), " Hz", sizeof(value) - strlen(value));
            refresh = value;
        }
        text(cx + cw - 18 - text_width(refresh), cy + 123, refresh, ink);
        text(cx, cy + 178, pointer_label("显示缩放", "Display scaling"), ink);
        const char *modes[] = {pointer_label("自动", "Auto"), "100%",
                              pointer_label("适合", "Fit"), pointer_label("填满", "Fill")};
        for (int i = 0; i < 4; i++)
            button(cx + i * 132, cy + 205, 122, modes[i], info.scale_mode == i);
        text(cx, cy + 257, pointer_label("实际缩放", "Effective scale"), muted);
        number(value, info.scale_percent);
        copy(value + strlen(value), "%", sizeof(value) - strlen(value));
        text(cx + cw - text_width(value), cy + 257, value, ink);
        if (!display_trial_deadline)
            text(cx, cy + 294, pointer_label("自动模式等比缩放桌面。", "Auto scales the desktop proportionally."), muted);
        if (display_trial_deadline) {
            text(cx, cy + 294, pointer_label("恢复倒计时", "Reverting in"), muted);
            number(value, display_trial_seconds);
            copy(value + strlen(value), " s", sizeof(value) - strlen(value));
            text(cx + 174, cy + 294, value, ink);
            button(cx, cy + 320, 150, pointer_label("恢复上一模式", "Revert"), 0);
            button(cx + 163, cy + 320, 150, pointer_label("保留此模式", "Keep mode"), 1);
        } else if (platform_display_has_modes()) {
            button(cx, cy + 320, 150, pointer_label("上一显示模式", "Previous mode"), 0);
            button(cx + 163, cy + 320, 150, pointer_label("下一显示模式", "Next mode"), 0);
        } else {
            text(cx, cy + 322, pointer_label("输出分辨率由启动显示模式决定。", "Output resolution follows the boot display mode."), muted);
        }
    } else if (settings_tab == SETTINGS_GENERAL) {
        heading_text(cx, cy - 8, L(GENERAL), ink);
        ui_card(cx, cy + 39, cw, 109, 16, bg);
        text(cx + 17, cy + 51, pointer_label("设备与账户", "Device and account"), muted);
        text(cx + 17, cy + 78, device, ink);
        text(cx + 17, cy + 113, profile_name, muted);
        button(cx + cw - 163, cy + 105, 146, pointer_label("重命名会话设备", "Rename for session"), 0);
        ui_card(cx, cy + 160, cw, 103, 16, bg);
        text(cx + 17, cy + 172, pointer_label("存储与会话", "Storage and session"), muted);
#ifdef MAYOS_LINUX
        const char *storage = pointer_label("已启用 ext4 持久化", "Marked ext4 profile enabled");
#else
        const char *storage = pointer_label("已连接 MayFS 数据盘", "MayFS data disk connected");
#endif
        text(cx + 17, cy + 199, disk_ready ? storage :
             pointer_label("当前文件保存在会话内存中", "Files are stored in session RAM"), ink);
        text(cx + 17, cy + 230, PLATFORM_SHORT, muted);
        if (disk_ready) button(cx + cw - 163, cy + 194, 146, pointer_label("同步磁盘", "Sync disk"), 0);
        button(cx, cy + 284, 174, L(LANG_REGION), 0);
        button(cx + 186, cy + 284, 186, L(ABOUT), 0);
    } else if (settings_tab == SETTINGS_SOUND) {
        heading_text(cx, cy - 8, L(SOUND), ink);
        ui_card(cx, cy + 39, cw, 150, 16, bg);
        text(cx + 17, cy + 56, pointer_label("输出音量", "Output volume"), ink);
        if (sound_level >= 0) {
            char label[20];
            number(label, (u32)sound_level);
            copy(label + strlen(label), "%", sizeof(label) - strlen(label));
            reference_right_label(cx + cw - 18, cy + 57, label, muted);
            int span = cw - 112, amount = span * sound_level / 100;
            soft_roundrect(cx + 56, cy + 119, span, 8, 4, line);
            if (amount) soft_roundrect(cx + 56, cy + 119, amount, 8, 4, accent);
            circle(cx + 56 + amount, cy + 123, 8, ink);
            button(cx + 15, cy + 107, 32, "-", 0);
            button(cx + cw - 47, cy + 107, 32, "+", 0);
        } else {
            text(cx + 17, cy + 104, pointer_label("没有可调节的输出设备", "No adjustable output available"), muted);
        }
    } else if (settings_tab == SETTINGS_NETWORK) {
        heading_text(cx, cy - 8, L(NETWORK), ink);
        ui_card(cx, cy + 39, cw, 145, 16, bg);
#ifdef MAYOS_LINUX
        char report[384];
        int online = platform_network_status(report, sizeof(report));
        text(cx + 17, cy + 59, online > 0 ? pointer_label("网络接口已有 IP 地址", "An interface has an IP address") :
             pointer_label("网络未就绪", "Network is not ready"), ink);
#else
        const MayNetInfo *nic = may_net_info();
        text(cx + 17, cy + 59, nic->present ? pointer_label("检测到以太网适配器", "Ethernet adapter detected") :
             pointer_label("未检测到受支持的以太网适配器", "No supported Ethernet adapter detected"), ink);
        const MayDhcpClient *lease = may_net_dhcp_info();
        enum MayNetState state = may_net_state();
        if (state != MAY_NET_ABSENT) {
            const char *connection = state == MAY_NET_IPV4_ASSIGNED ? may_net_format_ipv4(lease->address) :
                state == MAY_NET_LINK_DOWN ? pointer_label("网线未连接", "Ethernet link down") :
                pointer_label("等待自动获取 IPv4 地址", "Waiting for an IPv4 address");
            text(cx + 17, cy + 94, connection, muted);
        }
        text(cx + 17, cy + 132, "RX", muted);
        numtext(cx + 54, cy + 132, nic->packets_rx, ink);
        text(cx + 214, cy + 132, "TX", muted);
        numtext(cx + 251, cy + 132, nic->packets_tx, ink);
#endif
        button(cx + 17, cy + 231, 192, browser_button(), 0);
    } else if (settings_tab == SETTINGS_CREDITS) {
        heading_text(cx, cy - 8, settings_label(SETTINGS_CREDITS), ink);
        ui_card(cx, cy + 39, cw, 304, 16, bg);
        const char *const names[] = {"GNU GRUB", "Linux", "BusyBox", "musl", "Fastfetch", "QEMU / OVMF", "Noto CJK / DejaVu"};
        const char *const licenses[] = {"GPL-3.0-or-later", "GPL-2.0-only", "GPL-2.0-only", "MIT", "MIT", "GPL-2.0 / BSD-2-Clause-Patent", "OFL / Bitstream Vera"};
        for (int i = 0; i < 7; i++) {
            int yy = cy + 51 + i * 40;
            text(cx + 17, yy, names[i], ink);
            text(cx + cw - 17 - text_width(licenses[i]), yy, licenses[i], muted);
            if (i < 6) rect(cx + 17, yy + 30, cw - 34, 1, line);
        }
    } else if (settings_tab == SETTINGS_PERSONAL) {
        personalization(cx, cy, cw);
    }
}
#endif
static int file_list[FS_MAX], file_count;
static void files_up(void) {
    MayVfsNode node;
    if (may_vfs_info(folder, &node)) folder = node.parent;
    file_scroll = 0;
    selected = -1;
}

static void build_file_list(void) {
    file_count = 0;
    for (int i = may_vfs_next(folder, -1); i >= 0 && file_count < FS_MAX; i = may_vfs_next(folder, i))
        file_list[file_count++] = i;
}
static void files_draw(Window *w) {
    int x = w->x, y = w->y;
    rect(x + 1, y + APP_ORIGIN, 146, w->h - APP_ORIGIN - 1, bg);
    text(x + 20, y + 65, L(LOCATIONS), muted);
    const char *nav[] = {
#ifdef MAYOS_LINUX
        "RAM / 根目录",
#else
        "disk1 / 根目录",
#endif
        L(DOCUMENTS), L(DESKTOP), L(TRASH)};
    for (int i = 0; i < 4; i++) {
        if (folder == i)
            roundrect(x + 10, y + 103 + i * 40, 128, 33, selected_fill);
        text(x + 22, y + 109 + i * 40, nav[i], folder == i ? accent : ink);
    }
    text(x + 20, y + w->h - 55,
#ifdef MAYOS_LINUX
         "RAM SESSION",
#else
         "MayFS",
#endif
         muted);
    text(x + 20, y + w->h - 32, disk_ready ? "● 磁盘已挂载" : "● 内存模式", muted);
    int cx = x + 164;
    button(cx, y + 54, 42, "↑", 0);
    roundrect(cx + 52, y + 54, w->w - 233, 30, bg);
    text(cx + 64, y + 59,
#ifdef MAYOS_LINUX
         "RAM",
#else
         "disk1",
#endif
         muted);
    text(cx + 112, y + 59, "/", muted);
    MayVfsNode node;
    if (folder && may_vfs_info(folder, &node))
        text(cx + 130, y + 59, node.name, ink);
    if (may_vfs_read_only(folder))
        text(cx + 10, y + 105, L(READ_ONLY), muted);
    else {
        button(cx, y + 99, 134, L(NEW_FILE), 0);
        button(cx + 144, y + 99, 148, L(NEW_FOLDER), 0);
    }
    button(x + w->w - 120, y + 99, 44, "‹", 0);
    button(x + w->w - 66, y + 99, 44, "›", 0);
    text(cx, y + 147, L(NAME), muted);
    text(x + w->w - 190, y + 147, L(TYPE), muted);
    text(x + w->w - 99, y + 147, L(SIZE), muted);
    rect(cx, y + 176, w->w - 185, 1, line);
    build_file_list();
    int visible = (w->h - 225) / 44;
    if (file_scroll >= file_count)
        file_scroll = 0;
    for (int k = 0; k + file_scroll < file_count && k < visible; k++) {
        int i = file_list[k + file_scroll], yy = y + 184 + k * 44;
        if (!may_vfs_info(i, &node)) continue;
        if (selected == i)
            roundrect(cx - 4, yy, w->w - 178, 40, selected_fill);
#ifdef MAYOS_LINUX
        symbol(cx + 7, yy + 7, node.directory ? 0 : LINUX_ICON_DIRECT + LINUX_ICON_DOCUMENT, 24, muted);
#else
        icon(cx + 7, yy + 8, node.directory ? 0 : 2, 24);
#endif
        text(cx + 45, yy + 10, node.name, ink);
        text(x + w->w - 190, yy + 10, node.directory ? "文件夹" :
             node.read_only ? "系统文件" : "文件", muted);
        if (!node.directory && !node.read_only)
            numtext(x + w->w - 92, yy + 10, node.size, muted);
    }
    if (!file_count) {
        text(cx + 60, y + 230, "这里还很安静", muted);
        text(cx + 28, y + 263, "点击新建，写下第一个想法。", muted);
    }
    rect(cx, y + w->h - 34, w->w - 180, 1, line);
    numtext(cx, y + w->h - 27, file_count, muted);
    text(cx + 24, y + w->h - 27, "个项目 · 双击打开 / 右键管理", muted);
    if (file_count > visible) {
        text(cx + 288, y + w->h - 27, "起始项目", muted);
        numtext(cx + 360, y + w->h - 27, file_scroll + 1, muted);
    }
}
#ifdef MAYOS_INSTALLED_X11
#include "../linux/installed/linux_shell_ui.h"
#endif
static void terminal_draw(Window *w) {
    int x = w->x + 1, y = w->y + APP_ORIGIN;
    rect(x,y,w->w-2,w->h-APP_ORIGIN-1,classic_ui()?panel:ui_surface(dark?0x09090a:0xf6f6f8,bg));
    int rows = (w->h - 108) / APP_PX(21);
#ifdef MAYOS_INSTALLED_X11
    linux_shell_tabs(w);
    /* A real terminal is a black text viewport enclosed by classic panel
     * and recessed field; it must not inherit gray dialog background. */
    ui_bevel(x+4,y+42,w->w-10,w->h-APP_ORIGIN-72,0x000000,1);
    if (linux_term_view) { linux_shell_draw(w); return; }
    y += 43;
    rows = (w->h - 151) / APP_PX(21);
#endif
    int end = out_count - scroll;
    if (end < 0)
        end = 0;
    int start = end - rows;
    if (start < 0)
        start = 0;
    for (int i = start; i < end; i++)
        text(x+18,y+12+(i-start)*APP_PX(21),output[i],classic_ui()?0xe8e8e8:ink);
    int py=w->y+w->h-48;
    u32 console_fg=classic_ui()?0xe8e8e8:ink,console_mark=classic_ui()?(high_contrast?0xffff00:0xffffff):accent;
    int xx=text(x+18,py,profile_name,console_mark);
    xx=text(xx,py,"@mayos",console_mark);
    xx=text(xx,py,":~ $ ",classic_ui()?0xc4c4c4:muted);
    text(xx,py,command,console_fg);
    if(ticks%100<55)rect(xx+cmdlen*APP_CELL,py+3,APP_PX(7),APP_PX(16),console_mark);
#ifdef MAYOS_INSTALLED_X11
    ui_bevel(x+4,w->y+w->h-30,w->w-10,26,panel,1);
#else
    rect(x + 1, w->y + w->h - 29, w->w - 4, 1, line);
#endif
    text(x + 18, w->y + w->h - 24, "MayShell / " PLATFORM_SHORT, muted);
    text(x + w->w - 220, w->y + w->h - 24, "↑ 历史   ↓ 清空   F1 终端", muted);
}
enum { EDIT_IME_WIDTH = 120, EDIT_IME_HEIGHT = 95 };

static int editor_writable(void) {
    MayVfsNode node;
    return may_vfs_info(editor_file, &node) && !node.read_only;
}

static int ime_insert(char *buffer, u32 cap, const char *value) {
    u32 end = strlen(buffer), size = strlen(value);
    if (!size) return 1;
    if (buffer == editor_buf) return editor_insert(value, size);
    if (size >= cap - end) {
        notify(cap == FILE_CAP ? "UTF-8 · 4095 B" : "UTF-8 · 47 B");
        return 0;
    }
    memcpy(buffer + end, value, size + 1);
    return 1;
}

static int ime_commit_to(MayIme *ime, char *buffer, u32 cap, unsigned selected) {
    MayImeChoices choices;
    ime_convert(ime, display_language == MAY_ZH_HANT, &choices);
    char word[IME_TEXT];
    if (!ime_word(&choices, selected, word) || !ime_insert(buffer, cap, word)) return 0;
    ime_clear(ime);
    return 1;
}

static void ime_key(MayIme *ime, char *buffer, u32 cap, int key) {
    if (key == MAYOS_KEY_IME) {
        if (!ime->size || ime_commit_to(ime, buffer, cap, ime->selected))
            ime->mode = (ime->mode + 1) % IME_MODES;
        return;
    }
    if (key == 27) {
        ime_clear(ime);
        return;
    }
    if (key == '\b') {
        if (ime->size) {
            ime->raw[--ime->size] = 0;
            ime->selected = 0;
        } else if (buffer[0]) may_utf8_backspace(buffer);
        return;
    }
    if (ime->size) {
        MayImeChoices choices;
        ime_convert(ime, display_language == MAY_ZH_HANT, &choices);
        if (key == MAYOS_KEY_LEFT || key == 0x101 || key == MAYOS_KEY_RIGHT || key == 0x102) {
            if (choices.count) {
                unsigned delta = key == MAYOS_KEY_LEFT || key == 0x101 ? choices.count - 1 : 1;
                ime->selected = (ime->selected + delta) % choices.count;
            }
            return;
        }
        if (key == '\n' || key == ' ') {
            if (key == ' ' && ime->mode == IME_HIRAGANA && choices.count > 1)
                ime->selected = (ime->selected + 1) % choices.count;
            else if (ime_commit_to(ime, buffer, cap, ime->selected) && key == ' ' && ime->mode == IME_HANGUL)
                ime_insert(buffer, cap, " ");
            return;
        }
        if (ime->mode != IME_ZHUYIN && ime->mode != IME_UNICODE &&
            key >= '1' && key <= '0' + IME_PAGE && choices.count > 1) {
            ime_commit_to(ime, buffer, cap, ime->selected / IME_PAGE * IME_PAGE + key - '1');
            return;
        }
    }
    int lower = key >= 'A' && key <= 'Z' ? key + ('a' - 'A') : key;
    int letter = lower >= 'a' && lower <= 'z';
    int compose = 0;
    switch (ime->mode) {
        case IME_PINYIN: compose = letter; key = lower; break;
        case IME_ZHUYIN: compose = key > 0 && key < 128 && ime_index(ime_zhuyin_keys, lower); key = lower; break;
        case IME_HIRAGANA:
        case IME_KATAKANA: compose = letter || key == '\'' || key == '-'; key = lower; break;
        case IME_HANGUL: compose = letter; break;
        case IME_UNICODE: compose = ime_hex_digit(key) < 16; break;
        default: break;
    }
    if (compose) {
        unsigned limit = ime->mode == IME_UNICODE ? 6 : IME_KEYS - 1;
        if (ime->size < limit) {
            ime->raw[ime->size++] = (char)key;
            ime->raw[ime->size] = 0;
            ime->selected = 0;
        }
        return;
    }
    if (key != '\n' && key != '\t' && !(key >= 32 && key < 127)) return;
    if (ime->size && !ime_commit_to(ime, buffer, cap, ime->selected)) return;
    char ascii[] = {(char)key, 0};
    ime_insert(buffer, cap, ascii);
}


#ifdef MAYOS_INSTALLED_X11
static int editor_clip_target(void) {
    return focus == 3 && windows[3].open && !windows[3].min && !editor_dragging &&
           !editor_ime.size && editor_writable() &&
           !modal && !start_open && !context_open && !top_panel && !egg_open &&
           !display_trial_deadline && !wf_view && !disc_prompt &&
           active_menu < 0 && dock_popup < 0;
}

void gui_notes_clip_result(enum MayNotesClipResult result, const char *text, int size) {
    int eligible = editor_paste.pending && editor_clip_target() &&
        editor_paste.file == editor_file && editor_paste.caret == editor_caret &&
        editor_paste.anchor == editor_anchor;
    editor_paste.pending = 0;
    if (!eligible) return;
    switch (result) {
    case MAY_NOTES_CLIP_TEXT:
        editor_insert(text, size); /* One edit / undo unit, never a partial insertion. */
        dirty = 1;
        break;
    case MAY_NOTES_CLIP_EMPTY:
        notify(pointer_label("剪贴板没有文本", "No text on the clipboard."));
        break;
    case MAY_NOTES_CLIP_TOO_LARGE:
        notify(pointer_label("剪贴板文本过长，未粘贴", "Clipboard text is too long. Nothing was pasted."));
        break;
    case MAY_NOTES_CLIP_UNSUPPORTED:
        notify(pointer_label("无法读取纯文本，未粘贴", "Clipboard data is not supported plain text."));
        break;
    case MAY_NOTES_CLIP_TIMEOUT:
        notify(pointer_label("剪贴板未及时响应", "The clipboard did not respond."));
        break;
    case MAY_NOTES_CLIP_UNAVAILABLE:
        notify(pointer_label("剪贴板已变化或不可用", "The clipboard changed or is unavailable."));
        break;
    }
}
#endif

static void editor_move(int key);
static void editor_key(int key) {
    if (key == 0x106) {
        if (editor_writable() && (!editor_ime.size ||
            ime_commit_to(&editor_ime, editor_buf, FILE_CAP, editor_ime.selected)))
            save_editor();
        return;
    }
    if (key == MAYOS_KEY_SELECT_ALL || key == MAYOS_KEY_COPY ||
        key == MAYOS_KEY_CUT || key == MAYOS_KEY_PASTE ||
        key == MAYOS_KEY_UNDO || key == MAYOS_KEY_REDO) {
        if (key == MAYOS_KEY_SELECT_ALL) {
            editor_anchor = 0;
            editor_caret = strlen(editor_buf);
            return;
        }
        if (editor_ime.size && key != MAYOS_KEY_COPY) return;
        if (key == MAYOS_KEY_COPY || key == MAYOS_KEY_CUT) {
            int begin = editor_caret < editor_anchor ? editor_caret : editor_anchor;
            int end = editor_caret > editor_anchor ? editor_caret : editor_anchor;
            if (begin == end || (key == MAYOS_KEY_CUT && !editor_writable())) return;
#ifdef MAYOS_INSTALLED_X11
            if (platform_notes_clip_available()) {
                if (!platform_notes_clip_copy(editor_buf + begin, end - begin)) {
                    notify(pointer_label("无法复制所选纯文本", "Could not copy the selected plain text."));
                    return;
                }
            } else
#endif
            {
                memcpy(editor_clipboard, editor_buf + begin, end - begin);
                editor_clipboard[end - begin] = 0;
            }
            if (key == MAYOS_KEY_CUT) editor_insert("", 0);
        } else if (editor_writable()) {
            if (key == MAYOS_KEY_PASTE) {
#ifdef MAYOS_INSTALLED_X11
                if (platform_notes_clip_available()) {
                    if (!editor_clip_target()) return;
                    editor_paste.pending = 1;
                    editor_paste.file = editor_file;
                    editor_paste.caret = editor_caret;
                    editor_paste.anchor = editor_anchor;
                    platform_notes_clip_paste();
                    return;
                }
#endif
                if (editor_clipboard[0]) editor_insert(editor_clipboard, strlen(editor_clipboard));
            }
            if (key == MAYOS_KEY_UNDO || key == MAYOS_KEY_REDO)
                editor_recover(key == MAYOS_KEY_REDO);
        }
        return;
    }
    int nav = key & ~MAYOS_KEY_EXTEND;
    if ((!editor_ime.size || (key & MAYOS_KEY_EXTEND)) &&
        (nav == MAYOS_KEY_LEFT || nav == MAYOS_KEY_RIGHT || nav == MAYOS_KEY_HOME ||
         nav == MAYOS_KEY_END || nav == 0x101 || nav == 0x102 ||
         nav == '\b' || nav == 0x103)) {
        if (editor_ime.size &&
            !ime_commit_to(&editor_ime, editor_buf, FILE_CAP, editor_ime.selected)) return;
        editor_move(key);
        return;
    }
    if (!editor_writable()) return;
    if (nav == '\n' && !editor_ime.size)
        editor_insert_line_break();
    else
        ime_key(&editor_ime, editor_buf, FILE_CAP, nav);
}

static int editor_ime_left(const Window *w) { return w->x + w->w - 254; }
static int editor_ime_top(const Window *w) { return w->y + w->h - EDIT_IME_HEIGHT - 42; }
static int editor_ime_cell(const Window *w) { return (w->w - 68) / IME_PAGE; }

static void ime_draw(const MayIme *ime, int x, int y, int width) {
    ui_card(x, y, width, EDIT_IME_HEIGHT, 15, ui_surface(dark ? 0x111114 : 0xffffff,panel));
    const char *raw = ime->raw;
    char phonetic[IME_TEXT];
    if (ime->mode == IME_ZHUYIN) {
        unsigned offset = 0;
        for (const char *p = ime->raw; *p; ++p) {
            unsigned index = ime_index(ime_zhuyin_keys, *p);
            if (index) offset = ime_write(phonetic, offset, ime_zhuyin_code[index - 1]);
        }
        phonetic[offset] = 0;
        raw = phonetic;
    }
    if (ime->mode == IME_UNICODE) text(x + 15, y + 12, "U+", muted);
    const char *visible = raw;
    while (*visible && text_width(visible) > width - 175) may_utf8_next(&visible);
    text(x + (ime->mode == IME_UNICODE ? 36 : 15), y + 12, visible, ink);
    text(x + width - 143, y + 12, "← →   Enter", muted);
    rect(x + 12, y + 40, width - 24, 1, line);
    MayImeChoices choices;
    ime_convert(ime, display_language == MAY_ZH_HANT, &choices);
    if (!choices.count) {
        text(x + 15, y + 56, ime->mode == IME_UNICODE ? "Invalid code point" : "No candidates", muted);
        return;
    }
    unsigned base = ime->selected / IME_PAGE * IME_PAGE;
    int cell = (width - 28) / IME_PAGE;
    for (unsigned i = 0; i < IME_PAGE && base + i < choices.count; ++i) {
        int left = x + 13 + cell * (int)i;
        int single = choices.count == 1;
        int span = single ? width - 26 : cell - 5;
        ui_card(left, y + 47, span, 35, 9, base + i == ime->selected ? selected_fill : surface_high);
        char label[] = {(char)('1' + i), 0};
        int numbered = !single && ime->mode != IME_ZHUYIN && ime->mode != IME_UNICODE;
        if (numbered) text(left+8,y+54,label,base+i==ime->selected?selection_ink():muted);
        char candidate[IME_TEXT];
        if (ime_word(&choices, base + i, candidate)) {
            char *end = candidate;
            const char *scan = candidate;
            int remaining = span - (numbered ? 31 : 15);
            while (*scan) {
                int used = glyph_width(may_utf8_next(&scan));
                if (remaining < used) break;
                remaining -= used;
                end = (char *)scan;
            }
            *end = 0;
            text(left + (numbered ? 23 : 8), y + 54, candidate, base+i==ime->selected?selection_ink():ink);
        }
    }
}

typedef struct { int byte, row, column; unsigned cp; } EditorCell;
static EditorCell editor_cells[FILE_CAP];
static int editor_cell_count;

static void editor_layout(const Window *w) {
    int row = 0, column = 0, columns = (w->w - 48) / APP_CELL;
    const char *p = editor_buf;
    editor_cell_count = 0;
    while (*p) {
        const char *start = p;
        unsigned cp = may_utf8_next(&p);
        if (cp == '\r' && *p == '\n') p++;
        int width = cp == '\t' ? 4 - column % 4 : glyph_width(cp) / 8;
        if (cp != '\r' && cp != '\n' && column + width > columns) {
            row++;
            column = 0;
            if (cp == '\t') width = 4;
        }
        editor_cells[editor_cell_count++] = (EditorCell){start - editor_buf, row, column, cp};
        if (cp == '\r' || cp == '\n') {
            row++;
            column = 0;
        } else if (cp != 0xfeff || start != editor_buf) column += width;
    }
    editor_cells[editor_cell_count] = (EditorCell){p - editor_buf, row, column, 0};
}

static int editor_cell_at(int byte) {
    int low = 0, high = editor_cell_count;
    while (low < high) {
        int middle = low + (high - low) / 2;
        if (editor_cells[middle].byte < byte) low = middle + 1;
        else high = middle;
    }
    return low;
}

static int editor_nearest(int row, int column) {
    int best = 0, distance = 0x7fffffff;
    for (int i = 0; i <= editor_cell_count; i++) {
        const EditorCell *cell = &editor_cells[i];
        if (cell->row < row) { best = i; continue; }
        if (cell->row > row) break;
        int delta = column - cell->column;
        if (delta < 0) delta = -delta;
        if (delta <= distance) {
            best = i;
            distance = delta;
        }
    }
    return best;
}

static void editor_move(int key) {
    Window client = client_window(3);
    editor_layout(&client);
    int extend = key & MAYOS_KEY_EXTEND;
    key &= ~MAYOS_KEY_EXTEND;
    int current = editor_cell_at(editor_caret), next = current;
    EditorCell cell = editor_cells[current];
    switch (key) {
    case MAYOS_KEY_LEFT:
        if (!extend && editor_caret != editor_anchor)
            next = editor_cell_at(editor_caret < editor_anchor ? editor_caret : editor_anchor);
        else if (current > 0) next--;
        break;
    case MAYOS_KEY_RIGHT:
        if (!extend && editor_caret != editor_anchor)
            next = editor_cell_at(editor_caret > editor_anchor ? editor_caret : editor_anchor);
        else if (current < editor_cell_count) next++;
        break;
    case MAYOS_KEY_HOME: next = editor_nearest(cell.row, 0); break;
    case MAYOS_KEY_END: next = editor_nearest(cell.row, W); break;
    case 0x101: if (cell.row > 0) next = editor_nearest(cell.row - 1, cell.column); break;
    case 0x102:
        if (cell.row < editor_cells[editor_cell_count].row)
            next = editor_nearest(cell.row + 1, cell.column);
        break;
    case '\b': case 0x103:
        if (!editor_writable()) return;
        if (editor_caret != editor_anchor) editor_insert("", 0);
        else if (key == '\b' && current > 0)
            editor_replace(editor_cells[current - 1].byte, editor_caret, "", 0);
        else if (key == 0x103 && current < editor_cell_count)
            editor_replace(editor_caret, editor_cells[current + 1].byte, "", 0);
        return;
    }
    editor_caret = editor_cells[next].byte;
    if (!extend) editor_anchor = editor_caret;
}

static void editor_select_at(const Window *w, int x, int y) {
    editor_layout(w);
    int row = editor_scroll_row + (y > w->y + 116 ? (y - w->y - 116) / APP_LINE : 0);
    if (row > editor_cells[editor_cell_count].row) row = editor_cells[editor_cell_count].row;
    editor_caret = editor_cells[editor_nearest(row, (x - w->x - 22 + APP_CELL / 2) / APP_CELL)].byte;
}

static void editor_body(Window *w, int bottom) {
    editor_layout(w);
    int x = w->x + 22, top = w->y + 116, visible = (bottom - top - APP_GLYPH_HEIGHT) / APP_LINE + 1;
    int caret = editor_cell_at(editor_caret), anchor = editor_cell_at(editor_anchor);
    int row = editor_cells[caret].row;
    if (row < editor_scroll_row) editor_scroll_row = row;
    if (row >= editor_scroll_row + visible) editor_scroll_row = row - visible + 1;
    int low = caret < anchor ? caret : anchor, high = caret > anchor ? caret : anchor;
    for (int i = 0; i <= editor_cell_count; i++) {
        EditorCell cell = editor_cells[i];
        if (cell.row < editor_scroll_row) continue;
        int py = top + (cell.row - editor_scroll_row) * APP_LINE;
        if (py + APP_GLYPH_HEIGHT > bottom) break;
        int px = x + cell.column * APP_CELL;
        if (i >= low && i < high) {
            int span = editor_cells[i + 1].row == cell.row
                       ? (editor_cells[i + 1].column - cell.column) * APP_CELL : app_advance(cell.cp);
            rect(px, py, span > 0 ? span : APP_CELL, APP_GLYPH_HEIGHT, selected_fill);
        }
        if (cell.cp && cell.cp != '\r' && cell.cp != '\n' && cell.cp != '\t' &&
            (cell.cp != 0xfeff || cell.byte)) {
            char scalar[5];
            unsigned size = may_utf8_put(scalar, cell.cp);
            scalar[size] = 0;
            text(px, py, scalar, i>=low&&i<high?selection_ink():ink);
        }
        if (i == caret && focus == 3 && ticks % 100 < 55) rect(px, py + 2, 2, APP_PX(18), accent);
    }
}

static void editor_draw(Window *w) {
    int x = w->x, y = w->y;
    MayVfsNode node;
    int open = may_vfs_info(editor_file, &node);
    if (open && node.read_only)
        text(x + 29, y + 61, L(READ_ONLY), muted);
    else
        button(x + 17, y + 55, 90, L(SAVE), 1);
    const char *name = open ? node.name : pointer_label("没有打开文件","No open file");
    const char *at = name, *end = name;
    int name_width = w->w - 392;
    while (*at) {
        name_width -= app_advance(may_utf8_next(&at));
        if (name_width < 0) break;
        end = at;
    }
    char label[64];
    u32 name_size = (u32)(end - name);
    if(name_size>=sizeof label){
        end=name;const char *p=name;
        while(*p){may_utf8_next(&p);if((size_t)(p-name)>=sizeof label)break;end=p;}
        name_size=(u32)(end-name);
    }
    memcpy(label, name, name_size);
    label[name_size] = 0;
#ifdef MAYOS_INSTALLED_X11
    symbol(x+109,y+60,LINUX_ICON_DIRECT+LINUX_ICON_DOCUMENT,16,ink);
#endif
    int right = text(x + 128, y + 61, label, ink);
    if (*end) text(right, y + 61, "…", muted);
    if (editor_changed)
        text(x + w->w - 110, y + 61, "● 未保存", accent);
    int writable = open && !node.read_only;
    if (writable) {
        int left = editor_ime_left(w);
        const char *mode = ime_names[editor_ime.mode];
#ifdef MAYOS_INSTALLED_X11
        if (editor_ime.mode == IME_LATIN && platform_ime_available())
            mode = pointer_label("系统", "System");
#endif
        button(left, y + 55, EDIT_IME_WIDTH, mode, 0);
        text(left + 91, y + 60, "F3", muted);
    }
    rect(x + 17, y + 99, w->w - 34, 1, line);
    int composing = writable && editor_ime.size;
    int bottom = composing ? editor_ime_top(w) - 10 : y + w->h - 42;
#ifdef MAYOS_INSTALLED_X11
    ui_bevel(x+8,y+102,w->w-16,bottom-(y+102)+2,bg,1);
#endif
    editor_body(w, bottom);
    if (composing) ime_draw(&editor_ime, x + 20, editor_ime_top(w), w->w - 40);
#ifdef MAYOS_INSTALLED_X11
    ui_bevel(x+6,y+w->h-34,w->w-12,28,panel,1);
#else
    rect(x + 17, y + w->h - 36, w->w - 34, 1, line);
#endif
    text(x + 20, y + w->h - 29,pointer_label("纯文本 · UTF-8","Plain text / UTF-8"), muted);
#ifdef MAYOS_INSTALLED_X11
    if (writable && w->w >= 470 && editor_ime.mode == IME_LATIN && platform_ime_available())
        text(x + 162, y + w->h - 29, pointer_label("Ctrl + 空格  中 / 英", "Ctrl + Space  IME"), muted);
#endif
    numtext(x + w->w - 140, y + w->h - 29, strlen(editor_buf), muted);
    char limit[24] = "/ ";
    number(limit + 2, fs_file_limit());
    copy(limit + strlen(limit), " B", sizeof(limit) - strlen(limit));
    text(x + w->w - 89, y + w->h - 29, limit, muted);
}
/* Explorer shares its interface across both kernels. */
static char explorer_query[72], explorer_bookmark[72];
static int explorer_scroll;
static const char explorer_home[] = "https://example.com/";
enum { EXPLORER_PAGE_Y = 143, EXPLORER_FOOTER = 38, EXPLORER_ROW = APP_PX(21) };

/* Advance by decoded characters so a wrapped line never splits UTF-8. */
static const char *explorer_line(const char *line, int width, const char **end) {
    const char *next = line;
    while (*next && *next != '\n') {
        const char *glyph = next;
        width -= app_advance(may_utf8_next(&next));
        if (width < 0) {
            next = glyph;
            break;
        }
    }
    *end = next;
    return *next == '\n' ? next + 1 : next;
}

static int explorer_visible_rows(const Window *w) {
    return (w->h - EXPLORER_PAGE_Y - EXPLORER_FOOTER - 20) / EXPLORER_ROW;
}
static ExplorerHistory explorer_history;
static char explorer_response[4096];
static void explorer_submit(void) {
    if (!explorer_query[0]) copy(explorer_query, explorer_home, sizeof(explorer_query));
    if (remote_loading) {
        notify(pointer_label("正在检查更新，请稍候", "Update check in progress. Try again shortly."));
        return;
    }
    explorer_loading = platform_web_start(explorer_query);
    explorer_scroll = 0;
    if (explorer_loading) explorer_history_push(&explorer_history, explorer_query);
    platform_web_poll(explorer_response, sizeof(explorer_response));
    dirty = 1;
}
/* The Explorer toolbar and application menu share the same history path. */
static void explorer_navigate(int direction) {
    if (remote_loading) {
        notify(pointer_label("正在检查更新，请稍候", "Update check in progress. Try again shortly."));
        return;
    }
    if (!explorer_history.count) return;
    const char *url = direction ? explorer_history_move(&explorer_history, direction)
                               : explorer_history.urls[explorer_history.position];
    if (!url) return;
    copy(explorer_query, url, sizeof(explorer_query));
    explorer_loading = platform_web_start(explorer_query);
    explorer_scroll = 0;
    platform_web_poll(explorer_response, sizeof(explorer_response));
}
static void explorer_save_bookmark(void) {
    copy(explorer_bookmark, explorer_query, sizeof(explorer_bookmark));
    notify(explorer_query[0] ? "已收藏到本次会话" : "请先输入搜索或链接");
}

static void explorer_draw(Window *w) {
    int x = w->x, y = w->y;
#ifdef MAYOS_LINUX
    const int controls[] = {LINUX_ICON_BACK, LINUX_ICON_FORWARD, LINUX_ICON_RELOAD};
    for (int i = 0; i < 3; i++) {
        int left = x + 18 + 39 * i;
        ui_card(left, y + 51, 34, 30, 10, surface_high);
        symbol(left + 6, y + 55, LINUX_ICON_DIRECT + controls[i], 22, ink);
    }
#else
    button(x + 18, y + 51, 34, "<", 0);
    button(x + 57, y + 51, 34, ">", 0);
    ui_card(x + 96, y + 51, 34, 30, 10, surface_high);
    ring(x + 112, y + 66, 7, 2, ink);
    rect(x + 113, y + 58, 9, 7, surface_high);
    stroke(x + 116, y + 59, x + 120, y + 64, 1, ink);
    stroke(x + 114, y + 64, x + 120, y + 64, 1, ink);
#endif
    ui_card(x + 140, y + 49, w->w - 240, 34, 11, bg);
    const char *address = explorer_query[0] ? explorer_query : explorer_home;
    while (*address && text_width(address) > w->w - 265) may_utf8_next(&address);
    text(x + 152, y + 56, address, explorer_query[0] ? ink : muted);
    button(x + w->w - 90, y + 51, 72,
           explorer_loading ? pointer_label("停止", "Stop") : pointer_label("转到", "Go"), !explorer_loading);
    const char *status = explorer_loading ? pointer_label("正在加载…", "Loading…") :
        pointer_label("HTTP(S) 文本阅读器", "HTTP(S) text reader");
    text(x + 21, y + 98, status, muted);
    if (explorer_bookmark[0])
        text(x + 215, y + 98, explorer_bookmark, accent);
    ui_card(x + 18, y + EXPLORER_PAGE_Y, w->w - 36,
            w->h - EXPLORER_PAGE_Y - EXPLORER_FOOTER, 15, bg);
    const char *s = explorer_response;
    if (!*s) s = pointer_label("输入网页地址，按回车打开。", "Enter a web address and press Enter.");
    const char *end;
    for (int row = 0; row < explorer_scroll && *s; row++)
        s = explorer_line(s, w->w - 74, &end);
    for (int row = 0; row < explorer_visible_rows(w) && *s; row++) {
        char part[W / 2 + 1];
        const char *next = explorer_line(s, w->w - 74, &end);
        u32 length = (u32)(end - s);
        memcpy(part, s, length);
        part[length] = 0;
        text(x + 36, y + EXPLORER_PAGE_Y + 12 + row * EXPLORER_ROW, part, ink);
        s = next;
    }
    text(x + 22, y + w->h - 28,
         pointer_label("↑ ↓ 滚动", "↑ ↓ Scroll"), muted);
}
#ifdef MAYOS_INSTALLED_X11
static Calculator calculator = {.display = "0"};
static Calculator conversion = {.display = "0"};
static int calculator_units, conversion_kind, conversion_reverse;

static const struct {
    const char *label;
    int key;
} calculator_buttons[] = {
    {"C", 'c'}, {"+/-", CALC_SIGN}, {"%", '%'}, {"/", '/'},
    {"7", '7'}, {"8", '8'}, {"9", '9'}, {"x", '*'},
    {"4", '4'}, {"5", '5'}, {"6", '6'}, {"-", '-'},
    {"1", '1'}, {"2", '2'}, {"3", '3'}, {"+", '+'},
    {"0", '0'}, {".", '.'}, {"Del", '\b'}, {"=", '='}
};

static const struct {
    const char *from, *to;
    double scale, offset;
} calculator_conversions[] = {
    {"cm", "in", 1.0 / 2.54, 0},
    {"km", "mi", 1.0 / 1.609344, 0},
    {"kg", "lb", 1.0 / 0.45359237, 0},
    {"°C", "°F", 1.8, 32}
};

static int calculator_key_available(int key) {
    return !calculator_units || (key >= '0' && key <= '9') ||
           key == '.' || key == '\b' || key == 'c' || key == 'C' || key == CALC_SIGN;
}

static void calculator_key(int key) {
    if (calculator_key_available(key))
        calc_key(calculator_units ? &conversion : &calculator, key);
}

enum {
    CALC_COL = APP_PX(77), CALC_ROW = APP_PX(47),
    CALC_KEY_W = APP_PX(69), CALC_KEY_H = APP_PX(40),
    CALC_KEYS_Y = 178, CALC_PANEL_W = 3 * CALC_COL + CALC_KEY_W,
    CALC_DETAILS = CALC_PANEL_W + APP_PX(18), CALC_DETAILS_W = APP_PX(230),
    CALC_TAB = 2 * CALC_COL, CALC_TAB_W = CALC_PANEL_W - CALC_TAB
};
static int calculator_left(const Window *w) {
    return w->x + (w->w - CALC_DETAILS - CALC_DETAILS_W) / 2;
}

static void calculator_draw(Window *w) {
    int x = calculator_left(w), y = w->y;
    const Calculator *current = calculator_units ? &conversion : &calculator;
    const char *label = current->display;
    if (current->error == 1) label = pointer_label("不能除以零", "Cannot divide by zero");
    if (current->error == 2) label = pointer_label("结果超出范围", "Result out of range");
    for (int tab = 0; tab < 2; tab++) {
        int left = x + tab * CALC_TAB;
        int active=tab==calculator_units, delta=active?0:2;
        ui_bevel(left,y+57+delta,CALC_TAB_W,APP_PX(32)-delta,panel,0);
        if(active)classic_focus_rect(left+4,y+60,CALC_TAB_W-8,APP_PX(32)-7,ink);
        center_text(left, CALC_TAB_W, y + 62+delta, tab ? pointer_label("单位换算", "Convert") :
                    pointer_label("标准", "Standard"),ink);
    }
    ui_card(x, y + 97, CALC_PANEL_W, APP_PX(76), 13, bg);
    if (!calculator_units && current->pending) {
        char expression[CALC_DISPLAY + 4];
        calc_format(current->left, expression);
        size_t length = strlen(expression);
        expression[length] = ' ';
        expression[length + 1] = (char)current->pending;
        expression[length + 2] = 0;
        text(x + 15, y + 104, expression, muted);
    } else if (calculator_units) {
        text(x + 15, y + 104, conversion_reverse ? calculator_conversions[conversion_kind].to :
             calculator_conversions[conversion_kind].from, muted);
    }
    int label_width = text_width(label);
    if (label_width * 3 / 2 <= CALC_PANEL_W - 28)
        heading_text(x + CALC_PANEL_W - 14 - label_width * 3 / 2, y + 125, label, ink);
    else
        text(x + CALC_PANEL_W - 14 - label_width, y + 132, label, ink);
    for (int i = 0; i < 20; i++) {
        int left = x + (i % 4) * CALC_COL, top = y + CALC_KEYS_Y + (i / 4) * CALC_ROW;
        int available = calculator_key_available(calculator_buttons[i].key);
        int hover = available && inside(mx, my, left, top, CALC_KEY_W, CALC_KEY_H);
        ui_card(left, top, CALC_KEY_W, CALC_KEY_H, 10, hover ? hover_fill():surface_high);
        center_text(left, CALC_KEY_W, top + 8, calculator_buttons[i].label, available ? ink : muted);
    }

    int right = x + CALC_DETAILS;
    ui_card(right, y + 57, CALC_DETAILS_W, CALC_KEYS_Y + 4 * CALC_ROW + CALC_KEY_H - 57, 14, bg);
    if (calculator_units) {
        heading_text(right + 12, y + 72, pointer_label("单位", "Units"), ink);
        for (int i = 0; i < 4; i++) {
            char pair[30];
            snprintf(pair, sizeof(pair), "%s / %s", calculator_conversions[i].from, calculator_conversions[i].to);
            int left = right + 12 + (i % 2) * 95, top = y + 106 + (i / 2) * 41;
            ui_card(left, top, 88, 32, 9, i == conversion_kind ? selected_fill : surface_high);
            center_text(left,88,top+6,pair,i==conversion_kind?selection_ink():ink);
        }
        ui_card(right + 12, y + 195, CALC_DETAILS_W - 24, 31, 9, surface_high);
        center_text(right + 12, CALC_DETAILS_W - 24, y + 201, pointer_label("交换单位", "Swap units"), ink);
        double input = strtod(conversion.display, NULL);
        double scale = calculator_conversions[conversion_kind].scale;
        double offset = calculator_conversions[conversion_kind].offset;
        char result[CALC_DISPLAY];
        calc_format(conversion_reverse ? (input - offset) / scale : input * scale + offset, result);
        text(right + 14, y + 278, conversion_reverse ? calculator_conversions[conversion_kind].from :
             calculator_conversions[conversion_kind].to, muted);
        text(right + 14, y + 305, result, ink);
        return;
    }
    heading_text(right + 12, y + 72, pointer_label("历史", "History"), ink);
    if (calculator.history_count) {
        ui_card(right + CALC_DETAILS_W - 76, y + 66, 64, 31, 8, surface_high);
        center_text(right + CALC_DETAILS_W - 76, 64, y + 71, pointer_label("清除", "Clear"), ink);
    } else {
        text(right + 12, y + 121, pointer_label("暂无记录", "No calculations yet"), muted);
    }
    for (unsigned i = 0; i < calculator.history_count; i++) {
        int top = y + 106 + (int)i * 52;
        if (inside(mx, my, right + 8, top, CALC_DETAILS_W - 16, 47))
            ui_card(right + 8, top, CALC_DETAILS_W - 16, 47, 8, surface_high);
        char expression[sizeof(calculator.history[i].expression)];
        copy(expression, calculator.history[i].expression, sizeof(expression));
        if (text_width(expression) > CALC_DETAILS_W - 32) {
            size_t length = strlen(expression);
            while (length && text_width(expression) > CALC_DETAILS_W - 56) expression[--length] = 0;
            memcpy(expression + length, "...", 4);
        }
        text(right + 15, top + 2, expression, muted);
        text(right + 15, top + 25, calculator.history[i].result, ink);
    }
}

static void calculator_click(Window *w) {
    int x = mx - calculator_left(w), y = my - w->y;
    for (int i = 0; i < 2; i++) {
        if (inside(x, y, i * CALC_TAB, 57, CALC_TAB_W, APP_PX(32))) {
            calculator_units = i;
            return;
        }
    }
    for (int i = 0; i < 20; i++) {
        if (inside(x, y, (i % 4) * CALC_COL, CALC_KEYS_Y + (i / 4) * CALC_ROW, CALC_KEY_W, CALC_KEY_H)) {
            calculator_key(calculator_buttons[i].key);
            return;
        }
    }
    if (calculator_units) {
        for (int i = 0; i < 4; i++) {
            if (inside(x, y, CALC_DETAILS + 12 + (i % 2) * 95, 106 + (i / 2) * 41, 88, 32)) {
                conversion_kind = i;
                conversion_reverse = 0;
                return;
            }
        }
        if (inside(x, y, CALC_DETAILS + 12, 195, CALC_DETAILS_W - 24, 31)) conversion_reverse = !conversion_reverse;
    } else if (inside(x, y, CALC_DETAILS + CALC_DETAILS_W - 76, 66, 64, 31)) {
        calculator.history_count = 0;
    } else {
        for (unsigned i = 0; i < calculator.history_count; i++)
            if (inside(x, y, CALC_DETAILS + 8, 106 + (int)i * 52, CALC_DETAILS_W - 16, 47)) calc_recall(&calculator, i);
    }
}
#endif

/* Only desktop-owned windows index windows[]. An external client must
 * never borrow the open/minimized flag or actions of the old Files window. */
static int dock_window(int item) {
#ifdef MAYOS_INSTALLED_X11
    if (item == DOCK_SETTINGS) return CONTROL_PANEL_WINDOW;
    if (item == DOCK_CALCULATOR) return CALCULATOR_WINDOW;
    if (item == DOCK_FILES) return -1;
#else
    if (item == DOCK_TRASH) return 0;
#endif
    return item >= DOCK_FILES && item <= DOCK_TASK ? item - DOCK_FILES : -1;
}

static int dock_layout(int items[DOCK_SLOT_COUNT]) {
    int count = 0;
    for (int i = DOCK_LAUNCHER; i <= DOCK_TERMINAL; i++) items[count++] = i;
#ifdef MAYOS_INSTALLED_X11
    items[count++] = DOCK_EDITOR;
    if (windows[4].open) items[count++] = DOCK_EXPLORER;
#ifdef MAYOS_TASK_MANAGER
    items[count++] = DOCK_TASK;
#endif
    items[count++] = DOCK_CALCULATOR;
    if (platform_photos_ready() || platform_photos_state()) items[count++] = DOCK_PHOTOS;
    if (platform_screenshot_ready()) items[count++] = DOCK_SCREENSHOT;
    if (platform_archive_ready() || platform_archive_state()) items[count++] = DOCK_ARCHIVE;
#else
    for (int id = 3; id < BASE_WINDOW_COUNT; id++)
        if (windows[id].open) items[count++] = id + 1;
#endif
#ifdef MAYOS_LINUX
    if (platform_browser_ready()) items[count++] = DOCK_FIREFOX;
#endif
#ifdef MAYOS_INSTALLED_X11
    /* Installed shortcuts keep their positions. One transient slot per app,
     * irrespective of the number of documents or how the app was started. */
    for (int app = 0; app < SYSTEM_APP_COUNT; app++)
        if (platform_system_app_state(app)) items[count++] = DOCK_PDF + app;
#endif
    items[count++] = DOCK_TRASH;
    return count;
}

static int dock_hit(int x, int y) {
#ifdef MAYOS_INSTALLED_X11
    /* The installed bar uses the exact rectangles painted by classic_taskbar(). */
    (void)x; (void)y;
    return -1;
#else
    if (immersive >= 0) return -1;
#ifdef MAYOS_INSTALLED_X11
    if (platform_menu()->fullscreen) return -1;
#endif
    if (y < DOCK_TOP || y >= DOCK_TOP + DOCK_HEIGHT) return -1;
    int items[DOCK_SLOT_COUNT], count = dock_layout(items);
    for (int slot = 0; slot < count; slot++) {
        int left = dock_slot_x(slot, count);
        if (x >= left - 3 && x < left + 54) return items[slot];
    }
    return -1;
#endif
}

static int dock_popup_left(int item) {
    int items[DOCK_SLOT_COUNT], count = dock_layout(items);
    for (int slot = 0; slot < count; slot++)
        if(items[slot]==item){
            int left=dock_slot_x(slot,count)+25-91;
            return left<0?0:left>W-182?W-182:left;
        }
    return -1;
}

static int dock_state(int item) {
    if (item == DOCK_LAUNCHER) return start_open ? MAY_WINDOW_FOCUSED : MAY_WINDOW_CLOSED;
#ifdef MAYOS_LINUX
    if (item == DOCK_FIREFOX) return platform_browser_state();
#endif
#ifdef MAYOS_INSTALLED_X11
    if (item == DOCK_FILES) return platform_files_state();
    if (item == DOCK_PHOTOS) return platform_photos_state();
    if (item == DOCK_ARCHIVE) return platform_archive_state();
    if (item >= DOCK_PDF && item < DOCK_COUNT) return platform_system_app_state(item - DOCK_PDF);
    /* Screenshot is a one-shot overlay. Trash is a location, not a second Files. */
#endif
    int id = dock_window(item);
    if (id < 0 || id >= WINDOW_COUNT || !windows[id].open) return MAY_WINDOW_CLOSED;
    if (id == 0 && (folder == 3) != (item == DOCK_TRASH)) return MAY_WINDOW_CLOSED;
    if (windows[id].min) return MAY_WINDOW_MINIMIZED;
#ifdef MAYOS_INSTALLED_X11
    if (!platform_desktop_focused()) return MAY_WINDOW_RUNNING;
#endif
    return focus == id && !start_open ? MAY_WINDOW_FOCUSED : MAY_WINDOW_RUNNING;
}

static int dock_action_enabled(int state, int row) {
    return row == 0 || (state != MAY_WINDOW_CLOSED && (row != 1 || state != MAY_WINDOW_MINIMIZED));
}

#ifdef MAYOS_INSTALLED_X11
typedef struct { uptr native; int embedded, state; char name[48]; } ClassicRow;
static ClassicRow classic_painted[CLASSIC_TASK_PAGE];
static int classic_count, classic_page, classic_total, classic_width;
static int classic_tray_id(int x,int y) {
    if(!inside(x,y,CLASSIC_TRAY_X,DOCK_TOP+4,W-CLASSIC_TRAY_X-4,35))return 0;
    static const int ids[]={2,6,3,4,5};
    if (x >= CLASSIC_CLOCK_X) return 1;
    int at=(x-CLASSIC_TRAY_X-5)/CLASSIC_STATUS_STEP;
    return x>=CLASSIC_TRAY_X+5 && at>=0 && at<5 ? ids[at] : 0;
}
static int classic_task_icon(const ClassicRow *row) {
    if(!row->native){
        switch(row->embedded){
        case 0:return 0; case 1:return 1; case 2:return 2; case 3:return 5;
        case 4:return 4;
#ifdef MAYOS_TASK_MANAGER
        case TASK_WINDOW:return 11;
#endif
        case CALCULATOR_WINDOW:return LINUX_ICON_DIRECT+LINUX_ICON_CALCULATOR;
        case CONTROL_PANEL_WINDOW:return 1;
        default:return 6;
        }
    }
    /* WM_CLASS from the cached EWMH snapshot; never open files or poll X
     * inside the paint loop. Unrecognized applications retain a neutral glyph. */
    static const struct {const char *klass;int role;} roles[]={
        {"Thunar",0},{"thunar",0},{"MayOSFiles",0},{"MayOSPhotos",LINUX_ICON_DIRECT+LINUX_ICON_PHOTOS},
        {"MayOSArchive",LINUX_ICON_DIRECT+LINUX_ICON_ARCHIVE},{"MayOSPDFReader",LINUX_ICON_DIRECT+LINUX_ICON_PDF},
        {"MayOSClock",LINUX_ICON_DIRECT+LINUX_ICON_CLOCK},{"MayOSPaint",LINUX_ICON_DIRECT+LINUX_ICON_PAINT},
        {"MayOSMediaPlayer",LINUX_ICON_DIRECT+LINUX_ICON_PLAYER},{"MayOSPortableApps",LINUX_ICON_EXTRA+CLASSIC_EXTRA_PACKAGE},
        {"MayOSDevices",LINUX_ICON_EXTRA+CLASSIC_EXTRA_DEVICE},{"MayOSPower",LINUX_ICON_DIRECT+LINUX_ICON_POWER},
        {"MayOSBackup",LINUX_ICON_EXTRA+CLASSIC_EXTRA_BACKUP},{"Firefox",LINUX_ICON_DIRECT+LINUX_ICON_FIREFOX},
        {"firefox",LINUX_ICON_DIRECT+LINUX_ICON_FIREFOX},{"firefox-esr",LINUX_ICON_DIRECT+LINUX_ICON_FIREFOX}
    };
    for(unsigned i=0;i<sizeof roles/sizeof roles[0];++i)
        if(!strcmp(row->name,roles[i].klass))return roles[i].role;
    return 6;
}
static int classic_tasks_end(void) { return CLASSIC_TASK_RIGHT-58; }
static void classic_taskbar(void) {
    ClassicRow rows[WINDOW_COUNT+MAY_CLASSIC_TASK_LIMIT];
    int count=0;
    for (int id=0;id<WINDOW_COUNT;id++) {
        if (!windows[id].open) continue;
        ClassicRow *row=&rows[count++];
        row->native=0; row->embedded=id;
        row->state=windows[id].min?MAY_WINDOW_MINIMIZED:
            focus==id && platform_desktop_focused()?MAY_WINDOW_FOCUSED:MAY_WINDOW_RUNNING;
        copy(row->name,window_menu_name(id),sizeof row->name);
    }
    int native_count=0;
    const MayClassicTask *native=platform_classic_tasks(&native_count);
    for (int i=0;i<native_count && i<MAY_CLASSIC_TASK_LIMIT;i++) {
        ClassicRow *row=&rows[count++];
        row->native=native[i].id; row->embedded=-1; row->state=native[i].state;
        copy(row->name,native[i].name,sizeof row->name);
    }
    classic_total=count; if (classic_page>=(count+CLASSIC_TASK_PAGE-1)/CLASSIC_TASK_PAGE)
        classic_page=count?(count-1)/CLASSIC_TASK_PAGE:0;
    classic_count=count-classic_page*CLASSIC_TASK_PAGE;
    if(classic_count>CLASSIC_TASK_PAGE)classic_count=CLASSIC_TASK_PAGE;
    if(classic_count<0)classic_count=0;
    int slots=count<1?1:(count<CLASSIC_TASK_PAGE?count:CLASSIC_TASK_PAGE);
    classic_width=(classic_tasks_end()-CLASSIC_TASK_X)/slots;
    if(classic_width>174)classic_width=174;
    for(int i=0;i<classic_count;i++)classic_painted[i]=rows[classic_page*CLASSIC_TASK_PAGE+i];

    ui_bevel(0,DOCK_TOP,W,DOCK_HEIGHT,panel,0);
    ui_bevel(CLASSIC_START_X,DOCK_TOP+4,CLASSIC_START_W,35,panel,start_open);
    symbol(CLASSIC_START_X+7,DOCK_TOP+9,6,20,ink);
    pref_fit(CLASSIC_START_X+32,DOCK_TOP+12,CLASSIC_START_W-35,pointer_label("开始","Start"),ink);
    ui_bevel(CLASSIC_MENU_X,DOCK_TOP+4,CLASSIC_MENU_W,35,panel,active_menu>=0);
    pref_fit(CLASSIC_MENU_X+5,DOCK_TOP+12,CLASSIC_MENU_W-17,menu_label(MENU_APP),ink);
    for(int j=0;j<4;j++)rect(CLASSIC_MENU_X+CLASSIC_MENU_W-16+j,DOCK_TOP+19+j,7-j*2,1,ink);
    classic_grip(CLASSIC_TASK_X-4,DOCK_TOP+10,24);
    for(int i=0;i<classic_count;i++){
        ClassicRow *row=&classic_painted[i]; int x=CLASSIC_TASK_X+i*classic_width;
        int hot=inside(mx,my,x,DOCK_TOP+4,classic_width-3,35);
        int active=row->state==MAY_WINDOW_FOCUSED;
        u32 face=hot?hover_fill():(active&&!high_contrast?MAY_CLASSIC_BEVEL_LIGHT:panel);
        ui_bevel(x,DOCK_TOP+4,classic_width-3,35,face,active);
        if(active)classic_focus_rect(x+4,DOCK_TOP+8,classic_width-11,27,muted);
        symbol(x+7,DOCK_TOP+12,classic_task_icon(row),17,ink);
        if(row->state==MAY_WINDOW_MINIMIZED)rect(x+8,DOCK_TOP+29,13,2,ink);
        pref_fit(x+29,DOCK_TOP+12,classic_width-37,row->name,ink);
    }
    int arrow=classic_tasks_end()+3;
    if(classic_total>CLASSIC_TASK_PAGE){
        ui_bevel(arrow,DOCK_TOP+4,25,35,panel,0);
        ui_bevel(arrow+27,DOCK_TOP+4,25,35,panel,0);
        text(arrow+7,DOCK_TOP+12,"<",classic_page?ink:muted);
        text(arrow+34,DOCK_TOP+12,">",(classic_page+1)*CLASSIC_TASK_PAGE<classic_total?ink:muted);
    }
    classic_grip(CLASSIC_TRAY_X-4,DOCK_TOP+10,24);
    ui_bevel(CLASSIC_TRAY_X,DOCK_TOP+4,W-CLASSIC_TRAY_X-4,35,panel,1);
    int battery=platform_classic_battery();
    const int symbols[]={4,-1,8,7,12};
    for(int i=0;i<5;i++){
        int x=CLASSIC_TRAY_X+5+i*CLASSIC_STATUS_STEP, y=DOCK_TOP+10;
        if(i==4 && battery>=0) {
            /* Real battery charge gauge, no invented desktop percentage. */
            rect(x+3,y+4,20,13,ink);rect(x+4,y+5,18,11,panel);rect(x+23,y+8,2,5,ink);
            rect(x+5,y+7,16*battery/100,7,ink);
        } else if(symbols[i]>=0) symbol(x+3,y,symbols[i],18,ink);
        else {
            rect(x+2,y+6,5,7,ink); rect(x+7,y+3,3,13,ink);
            rect(x+13,y+5,2,9,ink);rect(x+17,y+2,2,15,ink);
        }
        if(i==3 && missed_count)circle(x+22,y+2,3,accent);
    }
    rect(CLASSIC_CLOCK_X-2,DOCK_TOP+10,1,23,line);
    if(!high_contrast)rect(CLASSIC_CLOCK_X-1,DOCK_TOP+10,1,23,MAY_CLASSIC_HIGHLIGHT);
    pref_fit(CLASSIC_CLOCK_X+4,DOCK_TOP+12,W-CLASSIC_CLOCK_X-13,desktop_time.bar,ink);
}
#endif
static void taskbar(void) {
#ifdef MAYOS_INSTALLED_X11
    classic_taskbar();
#else
    int items[DOCK_SLOT_COUNT], count = dock_layout(items);
    int width = 16 + count * 57 + 14, left = (W - width) / 2, top = DOCK_TOP;
#ifndef MAYOS_LINUX
    ui_rect(left + 3, top + 8, width, DOCK_HEIGHT, 25, dark ? 0x010102 : 0xc0c0c6);
#endif
    if(classic_ui())ui_bevel(0,top,W,H-top,panel,0);
    else ui_card(left, top, width, DOCK_HEIGHT,24,ui_surface(dark?0x0e0e11:0xf7f7f9,panel));
    const int kinds[] = {6, 0, 1, 2, 5, 4, 11, 3,
#ifdef MAYOS_LINUX
                         LINUX_ICON_DIRECT + LINUX_ICON_FIREFOX
#else
                         4
#endif
#ifdef MAYOS_INSTALLED_X11
                         , LINUX_ICON_DIRECT + LINUX_ICON_CALCULATOR, LINUX_ICON_DIRECT + LINUX_ICON_PHOTOS,
                         LINUX_ICON_DIRECT + LINUX_ICON_SCREENSHOT, LINUX_ICON_DIRECT + LINUX_ICON_ARCHIVE,
                         LINUX_ICON_DIRECT + LINUX_ICON_PDF, LINUX_ICON_DIRECT + LINUX_ICON_CLOCK,
                         LINUX_ICON_DIRECT + LINUX_ICON_PAINT, LINUX_ICON_DIRECT + LINUX_ICON_PLAYER,
                         LINUX_ICON_EXTRA+CLASSIC_EXTRA_PACKAGE, LINUX_ICON_EXTRA+CLASSIC_EXTRA_DEVICE
#endif
    };
    const char *const labels[] = {pointer_label("应用启动台", "Launchpad"), L(FILES),
        L(SETTINGS), L(TERMINAL), L(EDITOR), "MayOS Explorer", "MayOS Task Manager", L(TRASH), "Firefox",
#ifdef MAYOS_INSTALLED_X11
        window_menu_name(CALCULATOR_WINDOW), pointer_label("照片", "Photos"),
        pointer_label("截图", "Screenshot"), pointer_label("压缩包", "Archives"),
        pointer_label("PDF 阅读器", "PDF Reader"), pointer_label("时钟", "Clock"),
        pointer_label("画图", "Paint"), pointer_label("媒体播放器", "Media Player"),
        pointer_label("软件包安装器", "Package Installer"),
        pointer_label("设备管理器", "Device Manager"),
#endif
    };
    _Static_assert(sizeof(kinds) / sizeof(kinds[0]) == DOCK_COUNT, "Missing Dock icon");
    _Static_assert(sizeof(labels) / sizeof(labels[0]) == DOCK_COUNT, "Missing Dock label");
    int popup = dock_popup >= 0 ? dock_popup_left(dock_popup) : -1;
    if (popup < 0) dock_popup = -1; /* Last client can close with its menu visible. */
    int hovered = modal || egg_open || dock_popup >= 0 ? -1 : dock_hit(mx, my);
    for (int slot = 0; slot < count; slot++) {
        int i = items[slot], x = dock_slot_x(slot, count);
        int state = dock_state(i), active = state == MAY_WINDOW_FOCUSED;
        if(classic_ui()){
            if(i==DOCK_TRASH)rect(x-9,top+5,1,32,line);
            ui_bevel(x,top+3,50,36,i==hovered?hover_fill():panel,active);
            symbol(x+13,top+7,kinds[i],24,ink);
            if(state!=MAY_WINDOW_CLOSED)rect(x+19,top+34,12,state==MAY_WINDOW_MINIMIZED?1:2,active?accent:ink);
        }else{
            if(i==DOCK_TRASH)rect(x-11,top+15,1,39,line);
            if(active||i==hovered)ui_rect(x,top+5,50,54,15,active?selected_fill:surface_high);
            int size=34+dock_level[i]*6/256;
            symbol(x+(50-size)/2,top+15-(size-34),kinds[i],size,active?ink:muted);
            if(state==MAY_WINDOW_MINIMIZED)rect(x+21,top+61,9,2,muted);
            else if(state!=MAY_WINDOW_CLOSED)circle(x+25,top+62,2,active?ink:muted);
        }
        if (i == hovered && !start_open) {
            const char *label = labels[i];
            int label_width = text_width(label) + 24;
            int lx = x+25-label_width/2;
            if(lx<2)lx=2;
            if(lx+label_width>W-2)lx=W-2-label_width;
            ui_card(lx, top - 38, label_width, 28, 9, panel);
            center_text(lx, label_width, top - 34, label, ink);
        }
    }
    if (popup >= 0) {
        int state = dock_state(dock_popup);
        ui_card(popup, top - 108, 182, 97, 12, panel);
        const char *const rows[] = {pointer_label("打开或恢复", "Open or Restore"),
            pointer_label("最小化", "Minimize"), pointer_label("关闭窗口", "Close Window")};
        for (int row = 0; row < 3; row++) {
            int y = top - 104 + row * 30;
            int enabled = dock_action_enabled(state, row);
            if (enabled && inside(mx, my, popup + 4, y, 174, 29))
                ui_rect(popup + 4, y, 174, 29, 6, selected_fill);
            text(popup+12,y+4,rows[row],enabled?(inside(mx,my,popup+4,y,174,29)?selection_ink():ink):muted);
        }
    }
#endif
}
/* Functional, keyboard-dismissable popovers are deliberately invisible
   until the user clicks the corresponding screenshot-matched status glyph. */
static void status_panel_draw(void) {
    if (!top_panel) return;
    int x = STATUS_PANEL_X, y = STATUS_PANEL_Y, w = STATUS_PANEL_WIDTH, h = STATUS_PANEL_HEIGHT;
#ifdef MAYOS_LINUX
    ui_card(x, y, w, h, WINDOW_RADIUS, panel);
#else
    roundrect(x + 4, y + 5, w, h, dark ? 0x111115 : 0xd4d2d7);
    roundrect(x, y, w, h, panel);
#endif
#ifdef MAYOS_INSTALLED_X11
    const char *titles[]={"",pointer_label("日期与时间","Date & Time"),pointer_label("网络状态","Network"),
        pointer_label("显示与外观","Display"),pointer_label("通知中心","Notifications"),
        pointer_label("电源","Power"),pointer_label("声音","Sound")};
    const int roles[]={6,LINUX_ICON_DIRECT+LINUX_ICON_CLOCK,LINUX_ICON_DIRECT+LINUX_ICON_NETWORK,
        LINUX_ICON_DIRECT+LINUX_ICON_DISPLAY,7,12,LINUX_ICON_DIRECT+LINUX_ICON_SOUND};
    classic_strip(x+3,y+3,w-6,7,1);
    text(x+21,y+16,titles[top_panel],ink);
    symbol(x+w-71,y+14,roles[top_panel],22,ink);
    ui_bevel(x+w-31,y+15,21,21,panel,0);symbol(x+w-28,y+18,14,15,ink);
    classic_rule(x+8,y+47,w-16);
#else
    rect(x + 18, y + 50, w - 36, 1, line);
    const char *names[] = {"", "会话时钟", "网络状态", "显示与外观", "通知中心", "电源", "声音"};
#ifdef MAYOS_LINUX
    if (top_panel==1) text(x+21,y+16,pointer_label("日期与时间","Date & Time"),ink);
    else
#endif
    text(x + 21, y + 16, names[top_panel], ink);
    text(x + w - 36, y + 16, "×", muted);
#endif
    if (top_panel == 1) {
#ifdef MAYOS_LINUX
        reference_text(x+20,y+62,desktop_time.watch,ink,1);
        text(x+21,y+110,desktop_time.date,ink);
        text(x+21,y+143,desktop_time.zone,muted);
#ifdef MAYOS_INSTALLED_X11
        button(x+19,y+193,145,pointer_label("日期与时间设置","Time settings"),0);
#else
        button(x+19,y+193,125,"打开设置",0);
#endif
#else
        text(x + 21, y + 76, "当前会话运行时间", muted);
        numtext(x + 21, y + 115, ticks / 100, ink);
        text(x + 105, y + 115, "秒（非真实日期时钟）", muted);
        text(x + 21, y + 169, "系统信息可在设置中查看", muted);
        button(x + 19, y + 193, 125, "打开设置", 0);
#endif
    } else if (top_panel == 2) {
        text(x + 21, y + 74, pointer_label("网络连接信息","Network connection"), ink);
#ifdef MAYOS_LINUX
        char state[180] = {0};
        int online = platform_network_status(state, sizeof(state));
        text(x + 21, y + 113, online > 0 ? pointer_label("Linux 网络后端已响应","Linux network backend is ready") :
                                      pointer_label("网络不可用或尚未就绪","Network unavailable or not ready"), muted);
#else
        text(x + 21, y + 113, "MayKernel: 网络能力有限", muted);
#endif
#ifdef MAYOS_INSTALLED_X11
        button(x+19,y+193,164,pointer_label("网络设置","Network settings"),0);
#else
        button(x + 19, y + 193, 145, browser_button(), 0);
#endif
    } else if (top_panel == 3) {
        text(x + 21, y + 74, pointer_label("系统主题","System theme"), ink);
#ifdef MAYOS_INSTALLED_X11
        button(x+19,y+108,126,pointer_label("经典蓝","Classic"),!high_contrast);
        button(x+161,y+108,126,pointer_label("高对比度","High contrast"),high_contrast);
#else
        button(x + 19, y + 108, 126, "深色", dark);
        button(x + 161, y + 108, 126, "浅色", !dark);
#endif
        text(x + 21, y + 160, pointer_label("主题变化会按现有设置规则保存","Uses the current appearance settings"), muted);
        button(x + 19, y + 193, 145, pointer_label("更多外观设置","Appearance"), 0);
    } else if (top_panel == 4) {
#ifdef MAYOS_INSTALLED_X11
        if (missed_count) {
            text(x+21,y+69,pointer_label("系统消息（未送达）","Undelivered system message"),muted);
            pref_fit(x+21,y+105,w-42,missed[missed_head].text,ink);
            button(x+19,y+193,130,missed[missed_head].driver ?
                   pointer_label("驱动设置","Driver settings") : pointer_label("标为已读","Mark read"),0);
            button(x+158,y+193,138,pointer_label("打开通知中心","Open center"),0);
            return;
        }
#endif
        text(x + 21, y + 79, notice_until > ticks ? notice : pointer_label("暂无新通知","No new notifications"), ink);
        text(x + 21, y + 132, pointer_label("应用和系统提示会显示在此处","Application and system messages"), muted);
        button(x + 19, y + 193, 125, pointer_label("清除提示","Clear message"), 0);
#ifdef MAYOS_INSTALLED_X11
    } else if(top_panel==6) {
        int volume=platform_audio_volume();
        if(volume<0) text(x+21,y+76,pointer_label("音频后端不可用","Audio unavailable"),muted);
        else {
            char label[48];snprintf(label,sizeof label,"%s %d%%",pointer_label("音量","Volume"),volume);
            text(x+21,y+78,label,ink);
            text(x+21,y+120,platform_audio_mute_state()==1?pointer_label("已静音","Muted"):
                 pointer_label("在声音设置中调整","Adjust in Sound settings"),muted);
        }
        button(x+19,y+193,164,pointer_label("声音设置","Sound settings"),0);
#endif
    } else {
#ifdef MAYOS_INSTALLED_X11
        int charge=platform_classic_battery();
        if(charge>=0){
            char label[48];snprintf(label,sizeof label,"%s %d%%",pointer_label("电池电量","Battery"),charge);
            text(x+21,y+76,label,ink);
        } else text(x+21,y+76,pointer_label("结束当前会话","End session"),muted);
#else
        text(x + 21, y + 76, "结束当前 MayOS 会话", muted);
#endif
        button(x + 19, y + 117, 126, pointer_label("重新启动","Restart"), 0);
        button(x + 161, y + 117, 126, pointer_label("关闭系统","Shut down"), 0);
        text(x + 21, y + 181, pointer_label("操作前会同步可写入的 MayFS 数据","Writable MayFS data is synced first"), muted);
    }
}
/* The Classic status popover is painted outside compact app contents.
 * Match each actual 30px footer/power button for both activation and routing;
 * the legacy desktop retains its old 34px hit allowance. */
static int status_button_hit(int dx,int dy,int width) {
#ifdef MAYOS_INSTALLED_X11
    const int height=30;
#else
    const int height=34;
#endif
    return inside(mx,my,STATUS_PANEL_X+dx,STATUS_PANEL_Y+dy,width,height);
}
#ifdef MAYOS_INSTALLED_X11
void gui_notice_open_disc(void) {
    /* Explicit user action only: open driver settings; NEVER install anything. */
    open_settings(SETTINGS_HARDWARE);
    disc_enter();
    dirty=1;
}
#endif
static unsigned char lower_ascii(unsigned char c) {
    return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c;
}
static int contains(const char *a, const char *b) {
    if (!*b) return 1;
    for (; *a; a++) {
        int i = 0;
        while (b[i] && a[i] && lower_ascii(a[i]) == lower_ascii(b[i])) i++;
        if (!b[i]) return 1;
    }
    return 0;
}

enum AppId { APP_FILES, APP_SETTINGS, APP_TERMINAL, APP_EDITOR, APP_EXPLORER, APP_TRASH, APP_TASK, APP_GAME, APP_FIREFOX, APP_CALCULATOR, APP_PHOTOS, APP_SCREENSHOT, APP_ARCHIVE, APP_PDF, APP_CLOCK, APP_PAINT, APP_PLAYER, APP_PORTABLE, APP_DEVICES, APP_COUNT };
typedef struct {
    enum AppId id;
    int icon;
    const char *name, *keywords;
} AppEntry;

static int apps_list(AppEntry *result) {
    const AppEntry apps[] = {
        {APP_FILES, 0, L(FILES), "files documents 文件"},
        {APP_SETTINGS, 1, L(SETTINGS), "settings 设置"},
        {APP_TERMINAL, 2, L(TERMINAL), "terminal shell 终端"},
        {APP_EDITOR, 5, L(EDITOR), "editor notes text 编辑器"},
        {APP_EXPLORER, 4, "MayOS Explorer", "browser explorer 浏览器"},
#ifdef MAYOS_LINUX
        {APP_FIREFOX, LINUX_ICON_DIRECT + LINUX_ICON_FIREFOX, "Firefox", "firefox browser 浏览器"},
#endif
#ifdef MAYOS_TASK_MANAGER
        {APP_TASK, 11, "MayOS Task Manager", "taskmgr task manager 任务管理器"},
#endif
#ifndef MAYOS_LINUX
        {APP_GAME, 20, "夏日未寄", "game summer 游戏"},
#endif
#ifdef MAYOS_INSTALLED_X11
        {APP_CALCULATOR, (LINUX_ICON_DIRECT + LINUX_ICON_CALCULATOR), window_menu_name(CALCULATOR_WINDOW), "calc 计算器"},
        {APP_PHOTOS, LINUX_ICON_DIRECT + LINUX_ICON_PHOTOS, pointer_label("照片", "Photos"), "photo photos image picture 照片 图片"},
        {APP_ARCHIVE, LINUX_ICON_DIRECT + LINUX_ICON_ARCHIVE, pointer_label("压缩包", "Archives"), "archive archives zip 7z tar 压缩包"},
        {APP_PDF, LINUX_ICON_DIRECT + LINUX_ICON_PDF, pointer_label("PDF 阅读器", "PDF Reader"), "pdf document 文档"},
        {APP_PAINT, LINUX_ICON_DIRECT + LINUX_ICON_PAINT, pointer_label("画图", "Paint"), "paint draw annotate crop 画图 标注"},
        {APP_CLOCK, LINUX_ICON_DIRECT + LINUX_ICON_CLOCK, pointer_label("时钟", "Clock"), "clock timer stopwatch alarm 时钟 闹钟 倒计时"},
        {APP_PLAYER, LINUX_ICON_DIRECT + LINUX_ICON_PLAYER, pointer_label("媒体播放器", "Media Player"), "media player music audio video mp3 flac mp4 播放器 音乐 视频"},
        {APP_SCREENSHOT, LINUX_ICON_DIRECT + LINUX_ICON_SCREENSHOT, pointer_label("截图", "Screenshot"), "screenshot capture print 截图 截屏"},
#endif
        {APP_TRASH, 3, L(TRASH), "trash recycle 回收站"},
#ifdef MAYOS_INSTALLED_X11
        {APP_DEVICES, LINUX_ICON_EXTRA+CLASSIC_EXTRA_DEVICE, pointer_label("设备管理器", "Device Manager"),
         "devices hardware device manager drivers usb pci sdio pnp shebei qudong 设备 管理器 硬件 驱动"},
        {APP_PORTABLE, LINUX_ICON_EXTRA+CLASSIC_EXTRA_PACKAGE, pointer_label("软件包安装器", "Package Installer"),
         "portable apps install installer package linux deb mayapp 便携 应用 软件 安装 安装器"},
#endif
    };
    int count = 0;
    for (unsigned i = 0; i < sizeof(apps) / sizeof(apps[0]); i++) {
        AppEntry entry = apps[i];
#ifdef MAYOS_LINUX
        if (entry.id == APP_FIREFOX && !platform_browser_ready()) continue;
        if (entry.id == APP_EXPLORER && platform_browser_ready()) continue;
#endif
#ifdef MAYOS_INSTALLED_X11
        if (entry.id == APP_PHOTOS && !platform_photos_ready()) continue;
        if (entry.id == APP_ARCHIVE && !platform_archive_ready()) continue;
        if (entry.id >= APP_PDF && entry.id <= APP_DEVICES &&
            !platform_system_app_ready((enum PlatformSystemApp)(entry.id - APP_PDF))) continue;
        if (entry.id == APP_SCREENSHOT && !platform_screenshot_ready()) continue;
#endif
        if (contains(entry.keywords, search) || contains(entry.name, search)) result[count++] = entry;
    }
    return count;
}

static int launcher_row;
static void toggle_launcher(void) {
#ifdef MAYOS_INSTALLED_X11
    gui_exit_fullscreen();
#endif
    start_open = !start_open;
    active_menu = -1;
    context_open = top_panel = 0;
    search[0] = 0;
    launcher_row = 0;
    if (start_open) serial("MayOS: application launcher opened\n");
}
static void launch_app(enum AppId id) {
    start_open = 0;
    switch (id) {
    case APP_COUNT: return;
    case APP_FILES:
#ifdef MAYOS_INSTALLED_X11
        show_files(FILES_RESUME);
#else
        if (folder == 3) {
            folder = 1;
            file_scroll = 0;
            selected = -1;
        }
        raise_window(0);
#endif
        break;
    case APP_SETTINGS: open_settings(SETTINGS_GENERAL); break;
    case APP_TERMINAL: raise_window(2); break;
    case APP_EDITOR: {
        MayVfsNode file;
        if (may_vfs_info(editor_file, &file) && !file.directory) raise_window(3);
        else {
            int notes = fs_find(2, "Notes.txt");
            if (notes >= 0) open_file(notes);
            else {
                folder = 1;
                file_scroll = 0;
                selected = -1;
#ifndef MAYOS_INSTALLED_X11
                raise_window(0);
#endif
                begin_modal(1, -1);
            }
        }
        break;
    }
    case APP_EXPLORER:
#ifdef MAYOS_LINUX
        if (platform_browser_ready()) {
            launch_app(APP_FIREFOX);
            break;
        }
#endif
        raise_window(4);
        break;
    case APP_FIREFOX:
#ifdef MAYOS_LINUX
        if (!platform_browser_open()) notify(pointer_label("Firefox 启动失败", "Could not launch Firefox"));
#endif
        break;
    case APP_CALCULATOR:
#ifdef MAYOS_INSTALLED_X11
        raise_window(CALCULATOR_WINDOW);
#endif
        break;
    case APP_PHOTOS:
#ifdef MAYOS_INSTALLED_X11
        if (!platform_photos_open()) notify(pointer_label("照片启动失败", "Could not launch Photos"));
#endif
        break;
    case APP_ARCHIVE:
#ifdef MAYOS_INSTALLED_X11
        if (!platform_archive_open()) notify(pointer_label("压缩包工具启动失败", "Could not launch Archive Manager"));
#endif
        break;
    case APP_PDF:
    case APP_CLOCK:
    case APP_PAINT:
    case APP_PLAYER:
    case APP_PORTABLE:
    case APP_DEVICES:
#ifdef MAYOS_INSTALLED_X11
        if (!platform_system_app_open((enum PlatformSystemApp)(id - APP_PDF)))
            notify(pointer_label("应用启动失败", "Could not launch application"));
#endif
        break;
    case APP_SCREENSHOT:
#ifdef MAYOS_INSTALLED_X11
        if (!platform_screenshot_open()) notify(pointer_label("截图启动失败", "Could not launch Screenshot"));
#endif
        break;
    case APP_TRASH:
#ifdef MAYOS_INSTALLED_X11
        show_files(FILES_TRASH);
#else
        folder = 3;
        file_scroll = 0;
        selected = -1;
        raise_window(0);
        serial("MayOS: trash opened\n");
#endif
        break;
    case APP_TASK:
#ifdef MAYOS_TASK_MANAGER
        task_manager_open();
#endif
        break;
    case APP_GAME:
#ifndef MAYOS_LINUX
        maygame_open();
#endif
        break;
    }
    serial("MayOS: launcher application opened\n");
}

#ifdef MAYOS_INSTALLED_X11
#define LAUNCHER_WIDTH 546
#define LAUNCHER_HEIGHT 446
#define LAUNCHER_X 6
#define LAUNCHER_Y (DOCK_TOP-LAUNCHER_HEIGHT-3)
#define LAUNCHER_COLUMNS 2
#define LAUNCHER_TILE_WIDTH 239
#define CLASSIC_LAUNCH_ROWS 9
#define CLASSIC_LAUNCH_LEFT 48
#define CLASSIC_LAUNCH_PITCH 245
#define CLASSIC_SEARCH_X 79
#define CLASSIC_SEARCH_Y 67
#else
#define LAUNCHER_WIDTH 856
#define LAUNCHER_X ((W - LAUNCHER_WIDTH) / 2)
#define LAUNCHER_Y 112
#define LAUNCHER_HEIGHT 390
#define LAUNCHER_COLUMNS 4
#define LAUNCHER_TILE_WIDTH 194
#endif
/* The fourth row stays inside the small-display launcher without hiding apps.
 * Draw and hit-test share the same pitch and column count. */
static int launcher_dense;
#ifdef MAYOS_INSTALLED_X11
#define LAUNCHER_TILE_HEIGHT (launcher_dense ? 29 : 32)
#else
#define LAUNCHER_TILE_HEIGHT (launcher_dense ? 74 : 94)
#endif
static int launcher_tile_x(int index) {
#ifdef MAYOS_INSTALLED_X11
    return LAUNCHER_X+CLASSIC_LAUNCH_LEFT+index/CLASSIC_LAUNCH_ROWS*CLASSIC_LAUNCH_PITCH;
#else
    return LAUNCHER_X + 25 + index % LAUNCHER_COLUMNS * ((LAUNCHER_WIDTH - 50) / LAUNCHER_COLUMNS);
#endif
}
static int launcher_tile_y(int index) {
#ifdef MAYOS_INSTALLED_X11
    return LAUNCHER_Y+99+(index%CLASSIC_LAUNCH_ROWS)*34;
#else
    return LAUNCHER_Y+128+index/LAUNCHER_COLUMNS*(launcher_dense?79:106);
#endif
}
static int launcher_pick(int count,int px,int py){
    launcher_dense=count>3*LAUNCHER_COLUMNS;
    for(int i=0;i<count;i++)
        if(inside(px,py,launcher_tile_x(i),launcher_tile_y(i),LAUNCHER_TILE_WIDTH,LAUNCHER_TILE_HEIGHT))return i;
    return -1;
}
#ifdef MAYOS_INSTALLED_X11
static int classic_launcher_next(int row,int count,int key){
    int shift=key==0x101?-1:key==0x102?1:key==MAYOS_KEY_LEFT?-CLASSIC_LAUNCH_ROWS:CLASSIC_LAUNCH_ROWS;
    int next=row+shift;
    if(next<0||next>=count)return row;
    if((key==0x101||key==0x102) && next/CLASSIC_LAUNCH_ROWS!=row/CLASSIC_LAUNCH_ROWS)return row;
    return next;
}
#endif
static void start_draw(void) {
    int x = LAUNCHER_X, y = LAUNCHER_Y;
#ifndef MAYOS_LINUX
    ui_rect(x + 5, y + 8, LAUNCHER_WIDTH, LAUNCHER_HEIGHT, 24, dark ? 0x020203 : 0xc8c8cb);
#endif
    ui_card(x, y, LAUNCHER_WIDTH, LAUNCHER_HEIGHT, 24, panel);
#ifdef MAYOS_INSTALLED_X11
    /* A real classic start menu rather than another floating title bar.
     * Nine rows per column. Sizes here are also used by pointer/IME/keys. */
    for(int r=0;r<LAUNCHER_HEIGHT-6;r++){
        u32 rail=high_contrast?panel:blend(0x0b295d,0x325e8e,(u32)r*255/(LAUNCHER_HEIGHT-7));
        rect(x+3,y+3+r,36,1,rail);
    }
    classic_grip(x+41,y+10,LAUNCHER_HEIGHT-18);
    /* Paint the existing MayOS glyph coverage up the brand strip. */
    int logo_h=26,logo_w=89;
    for(int iy=0;iy<logo_h;iy++)for(int ix=0;ix<logo_w;ix++){
        unsigned alpha=icon_mask_opacity(boot_logo,BOOT_LOGO_W,BOOT_LOGO_H,logo_w,logo_h,ix,iy);
        if(alpha){int xx=x+8+iy, yy=y+LAUNCHER_HEIGHT-12-ix;
            rect(xx,yy,1,1,blend(pixels[yy*W+xx],high_contrast?ink:0xffffff,alpha));}
    }
    symbol(x+CLASSIC_LAUNCH_LEFT+5,y+12,6,25,ink);
    text(x+CLASSIC_LAUNCH_LEFT+41,y+16,pointer_label("应用启动台","Application launcher"),ink);
    classic_rule(x+CLASSIC_LAUNCH_LEFT,y+46,LAUNCHER_WIDTH-CLASSIC_LAUNCH_LEFT-9);
#else
    heading_text(x+25,y+18,pointer_label("应用启动台","Application launcher"),ink);
#endif
    if(classic_ui()){ui_bevel(x+LAUNCHER_WIDTH-42,y+19,23,23,panel,0);symbol(x+LAUNCHER_WIDTH-40,y+20,14,19,ink);}else symbol(x+LAUNCHER_WIDTH-42,y+20,14,21,muted);
#ifdef MAYOS_INSTALLED_X11
    ui_bevel(x+CLASSIC_LAUNCH_LEFT,y+57,LAUNCHER_WIDTH-CLASSIC_LAUNCH_LEFT-10,33,bg,1);
    symbol(x+CLASSIC_LAUNCH_LEFT+7,y+64,19,18,muted);
    pref_fit(x+CLASSIC_SEARCH_X,y+CLASSIC_SEARCH_Y,LAUNCHER_WIDTH-CLASSIC_SEARCH_X-16,
             search[0]?search:pointer_label("搜索应用","Search applications"),search[0]?ink:muted);
#else
    ui_card(x + 25, y + 63, LAUNCHER_WIDTH - 50, 40, 14, bg);
    symbol(x + 39, y + 72, 19, 20, muted);
    text(x + 68, y + 73, search[0] ? search : pointer_label("搜索应用", "Search applications"),
         search[0] ? ink : muted);
#endif
    AppEntry apps[APP_COUNT];
    int count = apps_list(apps);
    launcher_dense = count > 3 * LAUNCHER_COLUMNS;
    for (int i = 0; i < count; i++) {
        int xx = launcher_tile_x(i), yy = launcher_tile_y(i);
        int selected = i == launcher_row || inside(mx, my, xx, yy, LAUNCHER_TILE_WIDTH, LAUNCHER_TILE_HEIGHT);
#ifdef MAYOS_INSTALLED_X11
        rect(xx,yy,LAUNCHER_TILE_WIDTH,LAUNCHER_TILE_HEIGHT,selected?selected_fill:panel);
        if(i==launcher_row)classic_focus_rect(xx+2,yy+2,LAUNCHER_TILE_WIDTH-4,LAUNCHER_TILE_HEIGHT-4,selection_ink());
        symbol(xx+5,yy+3,apps[i].icon,22,selected?selection_ink():ink);
        pref_fit(xx+35,yy+5,LAUNCHER_TILE_WIDTH-40,apps[i].name,selected?selection_ink():ink);
#else
        ui_card(xx,yy,LAUNCHER_TILE_WIDTH,LAUNCHER_TILE_HEIGHT,14,selected?selected_fill:surface_high);
        symbol(xx+(LAUNCHER_TILE_WIDTH-36)/2,yy+(launcher_dense?7:11),apps[i].icon,36,selected?selection_ink():ink);
        center_text(xx,LAUNCHER_TILE_WIDTH,yy+(launcher_dense?48:56),apps[i].name,selected?selection_ink():ink);
#endif
    }
#ifdef MAYOS_INSTALLED_X11
    if(count>CLASSIC_LAUNCH_ROWS){
        int sep=x+CLASSIC_LAUNCH_LEFT+CLASSIC_LAUNCH_PITCH-3;
        rect(sep,y+100,1,300,line);
        if(!high_contrast)rect(sep+1,y+100,1,300,MAY_CLASSIC_HIGHLIGHT);
    }
    classic_rule(x+CLASSIC_LAUNCH_LEFT,y+410,LAUNCHER_WIDTH-CLASSIC_LAUNCH_LEFT-9);
    char total[64];
    snprintf(total,sizeof total,"%d %s",count,pointer_label("个应用",count==1?"application":"applications"));
    text(x+CLASSIC_LAUNCH_LEFT+5,y+419,total,muted);
#endif
    if (!count)
        center_text(x, LAUNCHER_WIDTH, y + 205, pointer_label("没有匹配的应用", "No matching applications"), muted);
}

enum MenuAction {
    ACTION_APP, ACTION_SETTINGS, ACTION_NEW_FILE, ACTION_SAVE, ACTION_FILE_EDIT, ACTION_PASTE, ACTION_IMPORT,
    ACTION_FOLDER, ACTION_FILE_UP, ACTION_EDITOR_KEY, ACTION_SHELL, ACTION_EXPLORER,
    ACTION_THEME, ACTION_SCALE, ACTION_WINDOW, ACTION_MINIMIZE, ACTION_MAXIMIZE, ACTION_CLOSE,
#ifdef MAYOS_INSTALLED_X11
    ACTION_FULLSCREEN, ACTION_MENU_CATEGORY, ACTION_CP_PROPERTY,
#endif
    ACTION_HELP, ACTION_LAUNCHER, ACTION_NATIVE, ACTION_DOCK, ACTION_CALC_MODE, ACTION_TASK_PAGE
};
typedef struct { const char *label; int action, value, enabled; const char *hint; } MenuItem;
enum { MENU_MAX_ITEMS = SETTINGS_TAB_COUNT + WINDOW_COUNT + 4 };
#define MENU_ROW_HEIGHT 32
#ifdef MAYOS_INSTALLED_X11
#define MENU_POPUP_Y (DOCK_TOP-(12+count*MENU_ROW_HEIGHT)-3)
#else
#define MENU_POPUP_Y 34
#endif

static int menu_items(MenuItem *items) {
    int count = 0;
    int file_selected = focus == 0 && selected >= 4 &&
                        selected < FS_MAX && files[selected].used && !may_vfs_read_only(selected);
    int writable_folder = !may_vfs_read_only(folder);
#define ENTRY(label, action, value, enabled) items[count++] = (MenuItem){label, action, value, enabled, 0}
#define ITEM(zh, en, action, value, enabled) ENTRY(pointer_label(zh, en), action, value, enabled)
#ifdef MAYOS_INSTALLED_X11
    const NativeMenu *native = platform_menu();
    int external = native->app != NATIVE_NONE;
    if (active_menu == MENU_CATEGORIES) {
        for (int i=0;i<MENU_CATEGORIES;i++) {
            const char *label=menu_label(i);
            if(label) ENTRY(label,ACTION_MENU_CATEGORY,i,1);
        }
        return count;
    }
#define COMMAND(id, zh, en, hint) items[count++] = (MenuItem){pointer_label(zh, en), ACTION_NATIVE, \
        MAY_CMD_##id, !!(native->actions & MAY_BIT(MAY_CMD_##id)) && !native->dialog, hint}
    /* Keep row positions fixed as the foreground app changes state. For
     * instance, playback and seek become available only after file-loaded. */
    if (external && (active_menu == MENU_APP || active_menu == MENU_WINDOW)) {
        if (native->dialog) {
            ITEM("请先完成对话框操作", "Finish the dialog first", ACTION_NATIVE, 0, 0);
            return count;
        }
        if (active_menu == MENU_APP) switch (native->app) {
        case NATIVE_FILES:
            COMMAND(NEW_FOLDER, "新建文件夹…", "New folder…", "Ctrl+N");
            COMMAND(SEARCH, "搜索文件夹", "Search folder", "Ctrl+F");
            COMMAND(LOCATION, "编辑地址", "Edit location", "Ctrl+L");
            COMMAND(HIDDEN, "切换隐藏文件", "Toggle hidden files", "Ctrl+H");
            COMMAND(REFRESH, "刷新", "Refresh", "Ctrl+R");
            break;
        case NATIVE_PHOTOS:
            COMMAND(OPEN, "打开图片…", "Open image…", "Ctrl+O");
            COMMAND(PREVIOUS, "上一张", "Previous image", "Left");
            COMMAND(NEXT, "下一张", "Next image", "Right");
            COMMAND(ZOOM_IN, "放大", "Zoom in", "+");
            COMMAND(ZOOM_OUT, "缩小", "Zoom out", "-");
            COMMAND(FIT, "适应窗口", "Fit to window", "0");
            COMMAND(ROTATE, "顺时针旋转", "Rotate right", "R");
            break;
        case NATIVE_ARCHIVE:
            COMMAND(SOURCE, "编辑源路径", "Edit source path", 0);
            COMMAND(DESTINATION, "编辑目标路径", "Edit destination path", 0);
            COMMAND(PREVIOUS, "上一页", "Previous page", "PgUp");
            COMMAND(NEXT, "下一页", "Next page", "PgDn");
            break;
        case NATIVE_PDF:
            COMMAND(OPEN, "打开 PDF…", "Open PDF…", "Ctrl+O");
            COMMAND(PREVIOUS, "上一页", "Previous page", 0);
            COMMAND(NEXT, "下一页", "Next page", 0);
            COMMAND(ZOOM_IN, "放大", "Zoom in", 0);
            COMMAND(ZOOM_OUT, "缩小", "Zoom out", 0);
            break;
        case NATIVE_CLOCK:
            COMMAND(TIMER, "计时器", "Timer", 0);
            COMMAND(STOPWATCH, "秒表", "Stopwatch", 0);
            COMMAND(ALARM, "闹钟", "Alarm", 0);
            break;
        case NATIVE_PAINT:
            COMMAND(OPEN, "打开图片…", "Open image…", "Ctrl+O");
            COMMAND(SAVE_AS, "另存为…", "Save as…", "Ctrl+S");
            COMMAND(UNDO, "撤销", "Undo", "Ctrl+Z");
            COMMAND(RESIZE, "调整大小…", "Resize…", 0);
            COMMAND(COLOR, "选取颜色…", "Choose color…", 0);
            break;
        case NATIVE_DEVICES:
            COMMAND(REFRESH, "重新检测设备", "Scan for devices", "F5");
            break;
        case NATIVE_PORTABLE:
            COMMAND(OPEN, "打开软件包…", "Open package…", "Ctrl+O");
            COMMAND(LOCATION, "选择安装位置…", "Choose location…", "Ctrl+L");
            COMMAND(REFRESH, "刷新应用列表", "Refresh apps", "Ctrl+R");
            break;
        case NATIVE_PLAYER:
            COMMAND(OPEN, "打开媒体…", "Open file…", "Ctrl+O");
            COMMAND(PLAY_PAUSE, "播放 / 暂停", "Play / Pause", "Space");
            COMMAND(BACK_10, "后退 10 秒", "Back 10 s", "Left");
            COMMAND(FORWARD_10, "前进 10 秒", "Forward 10 s", "Right");
            COMMAND(SUBTITLES, "添加字幕…", "Add subtitles…", 0);
            break;
        default: break;
        }
        COMMAND(MINIMIZE, "最小化", "Minimize", 0);
        COMMAND(MAXIMIZE, native->maximized ? "还原窗口" : "最大化",
                native->maximized ? "Restore window" : "Maximize", 0);
        COMMAND(CLOSE, "关闭窗口", "Close window", "Alt+F4");
        if (active_menu == MENU_APP) return count;
        if (native->actions & MAY_BIT(MAY_CMD_FULLSCREEN))
            COMMAND(FULLSCREEN, native->fullscreen ? "退出全屏" : "进入全屏",
                    native->fullscreen ? "Exit fullscreen" : "Enter fullscreen", "F11");
    }
#undef COMMAND
#endif
    switch (active_menu) {
    case MENU_MAYOS:
        ITEM("应用启动台", "Application launcher", ACTION_LAUNCHER, 0, 1);
        ENTRY(L(ABOUT), ACTION_SETTINGS, SETTINGS_ABOUT, 1);
        ENTRY(L(SETTINGS), ACTION_SETTINGS, SETTINGS_GENERAL, 1);
#ifdef MAYOS_INSTALLED_X11
        if (platform_system_app_ready(SYSTEM_APP_DEVICES))
            ITEM("设备管理器", "Device Manager", ACTION_APP, APP_DEVICES, 1);
        if (platform_system_app_ready(SYSTEM_APP_PORTABLE))
            ITEM("软件包安装器", "Package Installer", ACTION_APP, APP_PORTABLE, 1);
#endif
#ifdef MAYOS_TASK_MANAGER
        ENTRY("MayOS Task Manager", ACTION_APP, APP_TASK, 1);
#endif
        break;
    case MENU_APP:
        if (focus < 0) {
            ITEM("应用启动台", "Application launcher", ACTION_LAUNCHER, 0, 1);
            ENTRY(L(FILES), ACTION_APP, APP_FILES, 1);
            ENTRY(L(TERMINAL), ACTION_APP, APP_TERMINAL, 1);
        } else {
#ifdef MAYOS_INSTALLED_X11
            if (focus == 1 || focus == CONTROL_PANEL_WINDOW) {
                ENTRY(settings_label(SETTINGS_DISPLAY), ACTION_SETTINGS, SETTINGS_DISPLAY, 1);
                ENTRY(settings_label(SETTINGS_PERSONAL), ACTION_SETTINGS, SETTINGS_PERSONAL, 1);
                ENTRY(settings_label(SETTINGS_UPDATES), ACTION_SETTINGS, SETTINGS_UPDATES, 1);
            } else if (focus == 2) {
                ITEM("清空屏幕", "Clear screen", ACTION_SHELL, 0, out_count > 0);
                ITEM("调用上一条命令", "Recall last command", ACTION_SHELL, 1, history[0]);
            } else if (focus == 3) {
                ITEM("保存文稿", "Save document", ACTION_SAVE, 0, editor_writable() && !editor_ime.size);
                ITEM("撤销", "Undo", ACTION_EDITOR_KEY, MAYOS_KEY_UNDO,
                     editor_writable() && !editor_ime.size && editor_undo_count);
                ITEM("重做", "Redo", ACTION_EDITOR_KEY, MAYOS_KEY_REDO,
                     editor_writable() && !editor_ime.size && editor_redo_count);
            } else if (focus == 4) {
                ITEM("后退", "Back", ACTION_EXPLORER, -1, explorer_history.position > 0);
                ITEM("重新载入", "Reload", ACTION_EXPLORER, 0, explorer_history.count > 0);
            } else if (focus == CALCULATOR_WINDOW) {
                ITEM("标准", "Standard", ACTION_CALC_MODE, 0, calculator_units);
                ITEM("单位换算", "Convert", ACTION_CALC_MODE, 1, !calculator_units);
            }
#ifdef MAYOS_TASK_MANAGER
            else if (focus == TASK_WINDOW) {
                ITEM("切换性能 / 进程", "Switch performance / processes", ACTION_TASK_PAGE, 0, 1);
            }
#endif
#endif
            ITEM("最小化", "Minimize", ACTION_MINIMIZE, 0, 1);
#ifdef MAYOS_INSTALLED_X11
            ENTRY(windows[focus].max ? pointer_label("还原窗口", "Restore window") :
                  pointer_label("最大化", "Maximize"), ACTION_MAXIMIZE, 0, 1);
#endif
            ITEM("关闭窗口", "Close window", ACTION_CLOSE, 0, 1);
        }
        break;
    case MENU_FILE:
        if (focus == 0) {
            ITEM("新建文本文件", "New text file", ACTION_NEW_FILE, 1, writable_folder);
            ITEM("新建文件夹", "New folder", ACTION_NEW_FILE, 2, writable_folder);
            ITEM("打开所选项目", "Open selected item", ACTION_FILE_EDIT, 0, selected >= 0);
            ITEM("属性", "Properties", ACTION_FILE_EDIT, 8, file_selected);
            ITEM("导入文件包", "Import file pack", ACTION_IMPORT, 0, writable_folder && folder != 3);
        } else {
            ITEM("保存文稿", "Save document", ACTION_SAVE, 0, editor_writable());
            ITEM("新建文本文件", "New text file", ACTION_NEW_FILE, 1, !editor_changed);
        }
        break;
    case MENU_EDIT:
        if (focus == 3) {
            int selection = editor_caret != editor_anchor;
            int write = editor_writable() && !editor_ime.size;
            ITEM("撤销", "Undo", ACTION_EDITOR_KEY, MAYOS_KEY_UNDO, write && editor_undo_count);
            ITEM("重做", "Redo", ACTION_EDITOR_KEY, MAYOS_KEY_REDO, write && editor_redo_count);
            ITEM("剪切", "Cut", ACTION_EDITOR_KEY, MAYOS_KEY_CUT, write && selection);
            ITEM("复制", "Copy", ACTION_EDITOR_KEY, MAYOS_KEY_COPY, selection);
            int can_paste = editor_clipboard[0] != 0;
#ifdef MAYOS_INSTALLED_X11
            /* Do not query the selection owner/content to build a menu. */
            can_paste |= platform_notes_clip_available();
#endif
            ITEM("粘贴", "Paste", ACTION_EDITOR_KEY, MAYOS_KEY_PASTE, write && can_paste);
            ITEM("全选", "Select all", ACTION_EDITOR_KEY, MAYOS_KEY_SELECT_ALL, editor_buf[0]);
            break;
        }
        ITEM("复制所选文件", "Copy selected file", ACTION_FILE_EDIT, 4,
             file_selected);
        ITEM("剪切所选项目", "Cut selected item", ACTION_FILE_EDIT, 6, file_selected && writable_folder);
        ITEM("粘贴到当前文件夹", "Paste into folder", ACTION_PASTE, 0,
             clip >= 4 && clip < FS_MAX && files[clip].used && writable_folder);
        ITEM("重命名所选项目", "Rename selected item", ACTION_FILE_EDIT, 3,
             file_selected && writable_folder);
        break;
    case MENU_GO:
#ifdef MAYOS_INSTALLED_X11
        if (external) {
            int enabled = !native->dialog && (native->actions & MAY_BIT(MAY_CMD_LOCATION));
            int fixed = enabled || (!native->dialog && native->app == NATIVE_FILES &&
                                    platform_files_thunar_places());
            ITEM("上一级", "Enclosing folder", ACTION_FOLDER, FILES_PARENT, enabled);
            ENTRY(L(DOCUMENTS), ACTION_FOLDER, FILES_DOCUMENTS, fixed);
            ENTRY(L(DESKTOP), ACTION_FOLDER, FILES_DESKTOP, fixed);
            ENTRY(L(TRASH), ACTION_FOLDER, FILES_TRASH, fixed);
            ITEM("主目录", "Home", ACTION_FOLDER, FILES_HOME, fixed);
            break;
        }
        ITEM("上一级", "Enclosing folder", ACTION_FILE_UP, 0, platform_files_parent_ready());
#else
        ITEM("上一级", "Enclosing folder", ACTION_FILE_UP, 0, folder != 0);
#endif
        ENTRY(L(DOCUMENTS), ACTION_FOLDER, 1, 1);
        ENTRY(L(DESKTOP), ACTION_FOLDER, 2, 1);
        ENTRY(L(TRASH), ACTION_FOLDER, 3, 1);
        break;
    case MENU_SECTIONS:
        for (int i = 0; i < SETTINGS_TAB_COUNT; i++) {
#ifdef MAYOS_INSTALLED_X11
            int page = pref_order[i];
            ENTRY(settings_label(page), ACTION_CP_PROPERTY, page, 1);
#else
            ENTRY(settings_label(i), ACTION_SETTINGS, i, 1);
#endif
        }
        break;
    case MENU_INPUT:
        ITEM("切换输入法", "Switch input method", ACTION_EDITOR_KEY, MAYOS_KEY_IME, editor_writable());
        ITEM("确认当前输入", "Commit composition", ACTION_EDITOR_KEY, '\n', editor_writable() && editor_ime.size);
        break;
    case MENU_SHELL:
        ITEM("清空屏幕", "Clear screen", ACTION_SHELL, 0, out_count > 0);
        ITEM("调用上一条命令", "Recall last command", ACTION_SHELL, 1, history[0]);
        ITEM("清空当前输入", "Clear input", ACTION_SHELL, 2, cmdlen > 0);
        break;
    case MENU_NAVIGATE:
        ITEM("后退", "Back", ACTION_EXPLORER, -1, explorer_history.position > 0);
        ITEM("前进", "Forward", ACTION_EXPLORER, 1,
             explorer_history.position + 1 < explorer_history.count);
        ITEM("重新载入", "Reload", ACTION_EXPLORER, 0, explorer_history.count > 0);
        ITEM("收藏地址", "Bookmark address", ACTION_EXPLORER, 2, explorer_query[0]);
        ITEM("使用收藏地址", "Use bookmarked address", ACTION_EXPLORER, 3, explorer_bookmark[0]);
        ITEM("清空地址", "Clear address", ACTION_EXPLORER, 4, explorer_query[0]);
        break;
    case MENU_VIEW:
        ENTRY(L(DISPLAY), ACTION_SETTINGS, SETTINGS_DISPLAY, 1);
#ifdef MAYOS_INSTALLED_X11
        ENTRY(high_contrast ? pointer_label("关闭高对比度", "Disable high contrast") :
                     pointer_label("启用高对比度", "Enable high contrast"), ACTION_THEME, 0, 1);
#else
        ENTRY(dark ? pointer_label("切换浅色主题", "Use light appearance") :
                     pointer_label("切换深色主题", "Use dark appearance"), ACTION_THEME, 0, 1);
#endif
        ITEM("恢复自动缩放", "Use automatic scaling", ACTION_SCALE, 0, 1);
        break;
    case MENU_WINDOW:
#ifdef MAYOS_INSTALLED_X11
        if (!external)
#endif
        if (focus >= 0) {
            ITEM("最小化当前窗口", "Minimize current window", ACTION_MINIMIZE, 0, 1);
            ENTRY(windows[focus].max ? pointer_label("还原当前窗口", "Restore current window") :
                  pointer_label("最大化当前窗口", "Maximize current window"), ACTION_MAXIMIZE, 0, immersive < 0);
            ITEM("关闭当前窗口", "Close current window", ACTION_CLOSE, 0, 1);
#ifdef MAYOS_INSTALLED_X11
            items[count++] = (MenuItem){immersive >= 0 ? pointer_label("退出全屏", "Exit fullscreen") :
                                       pointer_label("进入全屏", "Enter fullscreen"),
                                       ACTION_FULLSCREEN, 0, 1, "F11"};
#endif
        }
        for (int i = WINDOW_COUNT - 1; i >= 0; i--) {
            int id = order[i];
            if (windows[id].open && (id != focus
#ifdef MAYOS_INSTALLED_X11
                                     || external
#endif
                                    ))
                ENTRY(window_menu_name(id), ACTION_WINDOW, id, 1);
        }
#ifdef MAYOS_INSTALLED_X11
        for (enum NativeApp app = NATIVE_FILES; app <= NATIVE_FIREFOX; app++)
            if (app != native->app && dock_state(native_dock[app]))
                ENTRY(native_menu_name(app), ACTION_DOCK, native_dock[app], 1);
#endif
        break;
    case MENU_HELP:
        ITEM("快捷键与命令", "Shortcuts and commands", ACTION_HELP, 0, 1);
        ENTRY(settings_label(SETTINGS_CREDITS), ACTION_SETTINGS, SETTINGS_CREDITS, 1);
        break;
    default: break;
    }
#undef ENTRY
#undef ITEM
    return count;
}

static int menu_popup_width(const MenuItem *items, int count) {
    int width = 218;
    for (int i = 0; i < count; i++) {
        int needed = text_width(items[i].label) + 30;
        if (items[i].hint) needed += text_width(items[i].hint) + 36;
        if (needed > width) width = needed;
    }
    return width;
}

static int menu_popup_x(int width) {
#ifdef MAYOS_INSTALLED_X11
    int x = CLASSIC_MENU_X;
#else
    int x = menu_left[active_menu];
#endif
    return x + width < W ? x : W - width - 5;
}

static int menu_draw(void) {
    MenuItem items[MENU_MAX_ITEMS];
    int count = active_menu >= 0 ? menu_items(items) : 0;
    int width = count ? menu_popup_width(items, count) : 0;
    int x = count ? menu_popup_x(width) : 0;
    int height = 12 + count * MENU_ROW_HEIGHT;
    int overlay = 0;
#ifdef MAYOS_INSTALLED_X11
    /* The status popover shares the menu's no-focus overlay. Preserve
     * its active XID, and dismiss it before forwarding another command. */
    int hide=immersive>=0 || platform_menu()->fullscreen;
    if (top_panel && !hide && !modal && !egg_open)
        overlay = platform_menu_overlay(W, STATUS_PANEL_X, STATUS_PANEL_Y,
                                        STATUS_PANEL_WIDTH, STATUS_PANEL_HEIGHT);
    else
        overlay = platform_menu_overlay(hide ? 0 : W,x,MENU_POPUP_Y,
                                        modal||egg_open?0:width,height);
    if (overlay < 0) {
        platform_menu_end(0);
        gui_cancel_menu(1);
        return 0;
    }
#endif
    if (!count) return overlay;
#ifndef MAYOS_LINUX
    ui_rect(x + 3, MENU_POPUP_Y + 5, width, height, 13, dark ? 0x030304 : 0xd0d1d4);
#endif
    ui_card(x, MENU_POPUP_Y, width, height, 13, panel);
    for (int i = 0; i < count; i++) {
        int y = MENU_POPUP_Y + 6 + i * MENU_ROW_HEIGHT;
        int selected = menu_row == i || (menu_row < 0 && inside(mx, my, x + 5, y, width - 10, MENU_ROW_HEIGHT));
#ifdef MAYOS_INSTALLED_X11
        if (i && (items[i].action == ACTION_MINIMIZE ||
            (items[i].action == ACTION_NATIVE && items[i].value == MAY_CMD_MINIMIZE) ||
            ((items[i].action == ACTION_WINDOW || items[i].action == ACTION_DOCK) &&
             items[i-1].action != ACTION_WINDOW && items[i-1].action != ACTION_DOCK)))
            rect(x + 13, y - 1, width - 26, 1, line);
#endif
        if (items[i].enabled && selected) ui_rect(x + 5, y, width - 10, MENU_ROW_HEIGHT, 8, selected_fill);
        u32 fg=items[i].enabled?(selected?selection_ink():ink):muted;
        text(x + 15, y + 5, items[i].label, fg);
#ifdef MAYOS_INSTALLED_X11
        if(items[i].action==ACTION_MENU_CATEGORY && !items[i].hint)
            for(int j=0;j<4;j++)rect(x+width-19+j,y+12+j,1,7-2*j,fg);
#endif
        if (items[i].hint)
            text(x + width - 15 - text_width(items[i].hint), y + 5, items[i].hint, items[i].enabled&&selected?fg:muted);
    }
    return overlay;
}
static void context_draw(void) {
#ifdef MAYOS_LINUX
    ui_card(ctxx, ctxy, 184, 320, WINDOW_RADIUS, panel);
#else
    roundrect(ctxx + 3, ctxy + 3, 184, 320, ui_surface(dark ? 0x141218 : 0xd8d1df,0x848b92));
    roundrect(ctxx, ctxy, 184, 320, panel);
#endif
    const char *items[] = {"打开", "新建文件", "新建文件夹",        "重命名", "复制",
                           "粘贴", "剪切",     "移到回收站 / 删除", "属性"};
    for(int i=0;i<9;i++){
        int y=ctxy+6+i*34, hot=inside(mx,my,ctxx+2,y,180,33);
        if(hot)ui_rect(ctxx+3,y,178,32,0,selected_fill);
        text(ctxx+15,ctxy+9+i*34,items[i],hot?selection_ink():i==7&&!high_contrast?0x9f2424:ink);
    }
}
static void modal_draw(void) {
    if (modal == MODAL_POWER) {
        int x = 358, y = 256;
        ui_card(x, y, 564, 208, 19, panel);
        heading_text(x + 24, y + 18,
                     modal_target == POWER_RESTART ? pointer_label("确认重新启动", "Restart MayOS?") :
                                                     pointer_label("确认关机", "Shut down MayOS?"), ink);
        const char *message = power_risk == POWER_EDITOR_CHANGES ?
            pointer_label("编辑器中有未保存的内容。", "The editor has unsaved changes.") :
            power_risk == POWER_WRITE_FAILED ?
            pointer_label("写入磁盘失败，修改仍在内存中。", "Disk write failed. Changes are still in memory.") :
            pointer_label("文件修改仅保存在当前会话中。", "File changes are saved for this session only.");
        text(x + 24, y + 66, message, ink);
        text(x + 24, y + 99,
             pointer_label("继续操作会丢失这些修改。", "Continuing will discard these changes."), muted);
        button(552, 408, 124, L(CANCEL), 1);
        button(692, 408, 206,
               modal_target == POWER_RESTART ? pointer_label("放弃修改并重启", "Discard and Restart") :
                                               pointer_label("放弃修改并关机", "Discard and Shut Down"), 0);
        return;
    }
    int x = 308, y = 262;
#ifdef MAYOS_LINUX
    ui_card(x, y, 408, 202, WINDOW_RADIUS, panel);
#else
    roundrect(x + 5, y + 6, 408, 202, ui_surface(dark ? 0x141218 : 0xd8d1df,0x848b92));
    roundrect(x, y, 408, 202, panel);
#endif
    const char *title = modal == 1   ? "新建文本文件"
                        : modal == 2 ? "新建文件夹"
                        : modal == 3 ? "重命名"
                        : modal == 4 ? "重命名设备"
                        : modal == 6 ? "Ask ChatGPT / 帮助"
                                     : "文件属性";
    text(x + 23, y + 19, title, ink);
    if (modal == 6) {
        text(x + 23, y + 60, "MayOS " MAYOS_RELEASE " / 实验版本", ink);
        text(x + 23, y + 90, "此桌面尚未集成在线 ChatGPT 服务。", muted);
        text(x + 23, y + 119, "可在终端输入 help 查看本地帮助。", muted);
    } else if (modal == 5) {
        if (modal_target >= 0) {
            File *f = &files[modal_target];
            text(x + 23, y + 58, f->name, ink);
            text(x + 23, y + 87, f->dir ? "类型：文件夹" : "类型：文本文件 / UTF-8", muted);
            numtext(x + 23, y + 114, f->size, muted);
            text(x + 83, y + 114, "字节 · MayFS", muted);
        }
    } else {
        text(x + 23, y + 52, "名称（UTF-8，最多 47 字节）", muted);
        button(x + 266, y + 46, 120, ime_names[modal_ime.mode], 0);
        text(x + 356, y + 50, "F3", muted);
        roundrect(x + 22, y + 83, 364, 36, bg);
        const char *visible = modal_text;
        while (*visible && text_width(visible) > 335) may_utf8_next(&visible);
        int end = text(x + 33, y + 91, visible, ink);
        rect(end + 1, y + 91, 1, 20, accent);
        if (modal_ime.size) ime_draw(&modal_ime, x, y + 212, 408);
    }
    button(x + 204, y + 151, 80, "取消", 0);
    button(x + 296, y + 151, 90, "确定", 1);
}
#ifndef MAYOS_PUBLIC_QA_NO_EASTER_ART
static void easter_pixels(const u16 *image, int width, int height, int x, int y) {
    for (int row = 0; row < height; row++)
        for (int col = 0; col < width; col++) {
            u16 color = image[row * width + col];
            u32 red = color >> 11, green = (color >> 5) & 63, blue = color & 31;
            pixels[(y + row) * W + x + col] =
                ((red << 3 | red >> 2) << 16) |
                ((green << 2 | green >> 4) << 8) | (blue << 3 | blue >> 2);
        }
}
#endif

enum { ART_X = 164, ART_Y = 53, ART_WIDTH = 952, ART_HEIGHT = 614,
       ART_IMAGE_TOP = 96, ART_IMAGE_HEIGHT = 520 };
/* Kept outside the normal window list: hidden until explicitly discovered. */
static void easter_draw(void) {
#ifndef MAYOS_PUBLIC_QA_NO_EASTER_ART
    if (egg_open == EGG_TENSHI) {
        roundrect(ART_X, ART_Y, ART_WIDTH, ART_HEIGHT, surface_high);
        roundrect(ART_X + 1, ART_Y + 1, ART_WIDTH - 2, ART_HEIGHT - 2, panel);
        text_face(ART_X + 24, ART_Y + 15, "超絶最かわてんしちゃん", ink, MAY_JA);
        text(ART_X + ART_WIDTH - 34, ART_Y + 13, "×", muted);
        roundrect(ART_X + 20, ART_IMAGE_TOP, ART_WIDTH - 40, ART_IMAGE_HEIGHT, 0x000000);
        easter_pixels(tenshi_rgb565, TENSHI_W, TENSHI_H, (W - TENSHI_W) / 2,
                      ART_IMAGE_TOP + (ART_IMAGE_HEIGHT - TENSHI_H) / 2);
        text(ART_X + 24, ART_Y + ART_HEIGHT - 32, pointer_label("按 Esc 返回", "Esc to return"), muted);
        button(ART_X + ART_WIDTH - 128, ART_Y + ART_HEIGHT - 42, 108,
               pointer_label("返回桌面", "Return"), 1);
        return;
    }
#ifdef MAYOS_LINUX
    ui_card(282, 66, 460, 626, WINDOW_RADIUS, panel);
#else
    roundrect(288, 72, 460, 626, dark ? 0x101a29 : 0xb9c8d7);
    roundrect(282, 66, 460, 626, panel);
#endif
    text(306, 85, "喵！你发现了一位小住客", ink);
    text(710, 83, "×", muted);
    easter_pixels(cat_rgb565, CAT_W, CAT_H, (W - CAT_W) / 2, 124);
    text(306, 623, "喵，原来你在这里。", ink);
    text(306, 653, "按 Esc 返回", muted);
    button(610, 646, 108, "返回桌面", 1);
#endif
}
static void draw_pointer_frame(const MayCursorFrame *frame, int x, int y, int side) {
    if (!frame->width || !frame->height) return;
    int edge = frame->width > frame->height ? frame->width : frame->height;
    int width = (frame->width * side + edge - 1) / edge;
    int height = (frame->height * side + edge - 1) / edge;
    int left = x - frame->hotspot_x * width / frame->width;
    int top = y - frame->hotspot_y * height / frame->height;
    for (int row = 0; row < height; row++)
        for (int col = 0; col < width; col++) {
            int px = left + col, py = top + row;
            if (px < 0 || px >= W || py < 0 || py >= H) continue;
            u32 color = frame->pixels[(row * frame->height / height) * frame->width +
                                      col * frame->width / width];
            u32 alpha = color >> 24, rgb = color & 0xffffffu;
            if (alpha == 255) rect(px, py, 1, 1, rgb);
            else if (alpha) rect(px, py, 1, 1, blend(pixels[py * W + px], rgb, alpha));
            else if (rgb) rect(px, py, 1, 1, pixels[py * W + px] ^ rgb);
        }
}

static void cursor(void) {
    int side = 12 + pointer_size * 6;
    if (cursor_style == POINTER_CUSTOM && custom_cursor.count) {
        u32 frame = may_cursor_frame(&custom_cursor, ticks - cursor_started);
        draw_pointer_frame(&custom_cursor.frames[frame], mx, my,
                           cursor_active_source == POINTER_PPM ? side : 24 + pointer_size * 8);
        return;
    }
    may_draw_system_pointer(pixels, mx, my, 21 + pointer_size * 6,
                            cursor_style == POINTER_DARK);
}

static void render(void) {
    palette();
    int native_full = 0;
#ifdef MAYOS_INSTALLED_X11
    platform_native_appearance(high_contrast, high_contrast);
    platform_classic_hint(classic_windows);
    platform_fullscreen_motion(!high_contrast);
    native_full = platform_menu()->fullscreen;
#endif
    int hide_dock = immersive >= 0 || native_full;
    if (hide_dock) rect(0, 0, W, H, panel);
    desktop(!hide_dock);
    for (int k = 0; !native_full && k < WINDOW_COUNT; k++) {
        int i = order[k];
        if (immersive >= 0 && i != immersive) continue;
        Window bounds = window_bounds(i);
        Window *w = &bounds;
        if (!w->open || w->min)
            continue;
        u32 elapsed = ticks - animation_started[i];
        if (high_contrast || elapsed >= 18) animation_running[i] = 0;
        int fading = animation_running[i];
#ifdef MAYOS_LINUX
        if (low_memory_mode()) fading = animation_running[i] = 0;
#endif
        if (fading) memcpy(animation_underlay, pixels, sizeof(pixels));
        if (i != immersive) frame(i);
        Window body = client_window(i);
#ifdef MAYOS_LINUX
        u32 corners[2][WINDOW_INNER_RADIUS][WINDOW_INNER_RADIUS];
        if (i != immersive && !classic_windows) window_bottom_corners(w, corners, 0);
#endif
#ifndef MAYOS_LINUX
        if (i == 1) {
#endif
            draw_clip_active = 1;
            draw_clip_left = w->x + 1;
            draw_clip_top = body.y + (i == 1 ? SETTINGS_ORIGIN : APP_ORIGIN);
            draw_clip_right = w->x + w->w - 1;
            draw_clip_bottom = w->y + w->h - 1;
#ifndef MAYOS_LINUX
        }
#endif
        if (i == 0)
            files_draw(&body);
        else if (i == 1)
            settings(&body);
        else if (i == 2)
            terminal_draw(&body);
        else if (i == 3)
            editor_draw(&body);
#ifdef MAYOS_TASK_MANAGER
        else if (i == TASK_WINDOW)
            may_task_draw(body.x + 1, body.y + APP_ORIGIN, body.w - 2, body.h - APP_ORIGIN - 1, classic_ui()?(high_contrast?3:2):dark);
#endif
#ifdef MAYOS_INSTALLED_X11
        else if (i == CALCULATOR_WINDOW)
            calculator_draw(&body);
        else if (i == CONTROL_PANEL_WINDOW)
            cp_paint(&body);
#endif
        else
            explorer_draw(&body);
        draw_clip_active = 0;
#ifdef MAYOS_LINUX
        if (i != immersive && !classic_windows) window_bottom_corners(w, corners, 1);
#endif
        if (fading) {
            u32 remaining = 18 - elapsed;
            u32 alpha = 255 - remaining * remaining * 255 / (18 * 18);
            int offset = (int)(remaining * 7 / 18);
            int left = w->x - 3, right = w->x + w->w + 14;
            int top = w->y - 3, bottom = w->y + w->h + 18 + offset;
            if (left < 0) left = 0;
            if (right > W) right = W;
            if (top < 0) top = 0;
            if (bottom > H) bottom = H;
            /* Ease upward by seven pixels while fading in.  Iterate bottom
               to top so the shifted source is never overwritten early. */
            for (int y = bottom - 1; y >= top; y--)
                for (int x = left; x < right; x++) {
                    int destination = y * W + x;
                    int source_y = y - offset;
                    u32 color = animation_underlay[destination];
                    if (source_y >= top) {
                        int source = source_y * W + x;
                        if (pixels[source] != animation_underlay[source])
                            color = blend(color, pixels[source], alpha);
                    }
                    pixels[destination] = color;
                }
        }
    }
#ifdef MAYOS_INSTALLED_X11
    /* Handle the driver's existing click action after disc_tick sets its flag. */
    notice_dispatch();
#endif
    if (!hide_dock) taskbar();
    status_panel_draw();
    if (start_open) start_draw();
    int menu_overlay = menu_draw();
    if (context_open)
        context_draw();
    if (notice_until > ticks) {
        roundrect(300, H - 104, 520, 40, surface_high);
        text(316, H - 95, notice, ink);
    }
    if (modal)
        modal_draw();
    if (egg_open)
        easter_draw();
#ifdef MAYOS_INSTALLED_X11
    if (display_trial_deadline) display_preview_draw();
#endif
#ifndef MAYOS_LINUX
    if (maygame_active())
        maygame_draw(rect, text, maygame_blit);
#endif
#ifdef MAYOS_INSTALLED_X11
    if (!native_full)
        platform_desktop_layer(focus >= 0 || start_open || (active_menu >= 0 && !menu_overlay) || context_open ||
                               dock_popup >= 0 || top_panel || modal || egg_open || display_trial_deadline);
#endif
#ifdef MAYOS_INSTALLED_X11
    if (!native_full && (hide_dock || my<DOCK_TOP) && (!menu_overlay || active_menu<0)) cursor();
#else
    if (!native_full && (!menu_overlay || (active_menu < 0 && (my >= 32 || mx >= menu_right[MENU_HELP]))))
        cursor();
#endif
    present(pixels);
    dirty = 0;
}
static void toggle_max(int id) {
    Window *w = &windows[id];
    if (!w->max) {
        w->ox = w->x;
        w->oy = w->y;
        w->ow = w->w;
        w->oh = w->h;
#ifdef MAYOS_INSTALLED_X11
        w->x = 0; w->y = 0; w->w = W; w->h = DOCK_TOP;
#else
        w->x = 112;
        w->y = 56;
        w->w = W - 128;
        w->h = DOCK_TOP - w->y - 8;
#endif
        w->max = 1;
    } else {
        w->x = w->ox;
        w->y = w->oy;
        w->w = w->ow;
        w->h = w->oh;
        w->max = 0;
    }
}
static void paste_file(void) {
    if (may_vfs_read_only(folder)) {
        notify("只读系统目录");
        return;
    }
    if (clip < 4 || !files[clip].used) {
        notify("请先选择文件并复制");
        return;
    }
    if (cut) {
        if (!fs_move(clip, folder)) {
            notify("无法移动到此目录");
            return;
        }
        cut = 0;
        clip = -1;
    } else {
        int i = fs_copy_tree(clip, folder);
        if (i < 0) {
            notify(pointer_label("复制失败：名称冲突、空间不足或目标在源目录内",
                                 "Copy failed: conflict, capacity, or destination inside source"));
            return;
        }
        selected = i;
    }
    sync_notice();
    notify("操作完成");
}
static void trash_selected(void) {
    if (may_vfs_read_only(selected) || may_vfs_read_only(folder)) {
        notify("只读系统文件");
        return;
    }
    if (selected < 4) {
        notify("请先选择普通文件或文件夹");
        return;
    }
    if (editor_file == selected && editor_changed) {
        notify("请先保存正在编辑的文件");
        return;
    }
    if (folder == 3) {
        if (editor_file >= 0 && editor_file < FS_MAX) {
            int p = editor_file;
            while (p && p != selected)
                p = files[p].parent;
            if (p == selected) {
                if (editor_changed) {
                    notify("请先保存子目录中正在编辑的文件");
                    return;
                }
                editor_file = -1;
                editor_buf[0] = 0;
                ime_clear(&editor_ime);
                windows[3].open = 0;
            }
        }
        if (!fs_remove(selected)) {
            notify("删除失败");
            return;
        }
    } else if (!fs_move(selected, 3)) {
        notify("移入失败：回收站已有同名文件");
        return;
    }
    selected = -1;
    sync_notice();
}
#ifdef MAYOS_INSTALLED_X11
static void settings_browser_open(void) { launch_app(APP_EXPLORER); }
#endif
static void context_action(int i) {
    context_open = 0;
    if (i != 0 && (may_vfs_read_only(selected) || may_vfs_read_only(folder))) {
        notify("只读系统文件");
        return;
    }
    if (i == 0)
        open_file(selected);
    else if (i == 1)
        begin_modal(1, -1);
    else if (i == 2)
        begin_modal(2, -1);
    else if (i == 3) {
        if (selected >= 0)
            begin_modal(3, selected);
        else
            notify("请先选择文件");
    } else if (i == 4 || i == 6) {
        if (selected >= 4) {
            clip = selected;
            cut = i == 6;
            notify(cut ? "已剪切；在目标目录粘贴" : "已复制；在目标目录粘贴");
        } else
            notify("请先选择普通文件");
    } else if (i == 5)
        paste_file();
    else if (i == 7)
        trash_selected();
    else if (i == 8 && selected >= 0)
        begin_modal(5, selected);
}

static void close_window(int id) {
    if (id == 3 && (editor_changed || editor_ime.size)) {
        notify(pointer_label("请先保存修改，再关闭编辑器", "Save your changes before closing the editor."));
        return;
    }
#ifdef MAYOS_INSTALLED_X11
    if (id == 2) linux_shell_close();
#endif
    windows[id].open = 0;
    if (id == focus) focus_visible_window();
}
#ifdef MAYOS_INSTALLED_X11
/* Notes is drawn inside the desktop X11 surface. Its window-manager close
 * should use the same unsaved-document check as its title bar close. */
int gui_notes_close_from_wm(void) {
    if (focus != 3 || !windows[3].open || windows[3].min) return 0;
    if (!start_open && !context_open && !top_panel && !egg_open && !modal &&
        !display_trial_deadline && active_menu < 0 && dock_popup < 0)
        close_window(3);
    dirty = 1;
    return 1;
}

/* The terminal lives in the desktop's X11 surface. A transient overlay
 * may defer closing it, but must not redirect its close to the desktop. */
int gui_terminal_close_from_wm(void) {
    if (focus != 2 || !windows[2].open || windows[2].min) return 0;
    if (gui_native_terminal_front() && dock_popup < 0) close_window(2);
    dirty = 1;
    return 1;
}
/* The X11 desktop is a session surface, not an ordinary app. A
 * window-manager Close targets the visible embedded app, never exits the
 * shell. Keep specialized editor confirmation and PTY teardown intact. */
void gui_close_from_wm(void) {
    if (gui_notes_close_from_wm() || gui_terminal_close_from_wm()) return;
    if (focus < 0 || focus >= WINDOW_COUNT || !windows[focus].open || windows[focus].min) return;
    if (!start_open && !context_open && !top_panel && !egg_open && !modal &&
        !display_trial_deadline && active_menu < 0 && dock_popup < 0)
        close_window(focus);
    dirty = 1;
}
#endif
static void run_menu_item(MenuItem item) {
    if (!item.enabled) return;
#ifdef MAYOS_INSTALLED_X11
    if(item.action==ACTION_MENU_CATEGORY){active_menu=item.value;menu_row=-1;return;}
#endif
    active_menu = menu_row = -1;
#ifdef MAYOS_INSTALLED_X11
    if (platform_menu()->app != NATIVE_NONE) {
        if (item.action == ACTION_NATIVE || item.action == ACTION_FOLDER) {
            platform_menu_invoke(item.value, item.action == ACTION_FOLDER ? item.value : FILES_RESUME);
            return;
        }
        platform_menu_end(item.action != ACTION_DOCK);
    }
#endif
    switch (item.action) {
#ifdef MAYOS_INSTALLED_X11
    case ACTION_CP_PROPERTY:
        settings_search[0]=0;settings_search_active=0;cp_enter(item.value);break;
    case ACTION_FULLSCREEN:
        if (focus >= 0) fullscreen_set(immersive >= 0 ? -1 : focus, 1);
        break;
    case ACTION_DOCK:
        if (dock_state(item.value)) dock_action(item.value, 0);
        break;
    case ACTION_CALC_MODE: calculator_units = item.value; break;
#ifdef MAYOS_TASK_MANAGER
    case ACTION_TASK_PAGE: may_task_key('\t', client_window(TASK_WINDOW).h - APP_ORIGIN - 1); break;
#endif
#endif
    case ACTION_APP: launch_app((enum AppId)item.value); break;
    case ACTION_SETTINGS: open_settings(item.value); break;
    case ACTION_NEW_FILE:
        if (focus == 3 && (folder == 3 || may_vfs_read_only(folder))) {
            folder = 1;
            file_scroll = 0;
            selected = -1;
        }
#ifndef MAYOS_INSTALLED_X11
        raise_window(0);
#endif
        begin_modal(item.value, -1);
        break;
    case ACTION_SAVE: editor_key(0x106); break;
    case ACTION_FILE_EDIT: context_action(item.value); break;
    case ACTION_PASTE: paste_file(); break;
    case ACTION_IMPORT: {
        u32 size;
        const u8 *pack = platform_import_pack(&size);
        if (!pack) {
            notify(pointer_label("未加载 MayOS 文件包", "No MayOS file pack is loaded"));
            break;
        }
        if (fs_import_pack(folder, pack, size) < 0)
            notify(pointer_label("导入失败：文件包无效、名称重复或剩余空间不足",
                                 "Import failed: invalid pack, conflicting name or insufficient space"));
        else if (sync_notice()) {
            notify(pointer_label("已导入并保存文件", "Imported files saved"));
            serial("MayOS: file pack imported and saved\n");
        }
        break;
    }
#ifdef MAYOS_INSTALLED_X11
    case ACTION_FOLDER: show_files((enum FilesPlace)item.value); break;
    case ACTION_FILE_UP: show_files(FILES_PARENT); break;
#else
    case ACTION_FOLDER: open_file(item.value); break;
    case ACTION_FILE_UP: files_up(); break;
#endif
    case ACTION_EDITOR_KEY: editor_key(item.value); break;
    case ACTION_SHELL:
        if (item.value == 0) out_count = scroll = 0;
        else {
            copy(command, item.value == 1 ? history : "", sizeof(command));
            cmdlen = strlen(command);
        }
        break;
    case ACTION_EXPLORER:
        if (item.value == 2) explorer_save_bookmark();
        else if (item.value == 3) {
            copy(explorer_query, explorer_bookmark, sizeof(explorer_query));
            explorer_submit();
        } else if (item.value == 4) explorer_query[0] = 0;
        else explorer_navigate(item.value);
        break;
    case ACTION_THEME:
#ifdef MAYOS_INSTALLED_X11
        high_contrast=!high_contrast;
#else
        dark = !dark;
#endif
        preferences_save(); break;
    case ACTION_SCALE:
#ifdef MAYOS_INSTALLED_X11
        display_preview_scale(0);
#else
        display_set_scale_mode(0);
        preferences_save();
#endif
        break;
    case ACTION_WINDOW: raise_window(item.value); break;
    case ACTION_MINIMIZE: minimize_window(focus); break;
    case ACTION_MAXIMIZE: toggle_max(focus); break;
    case ACTION_CLOSE: close_window(focus); break;
    case ACTION_HELP:
        raise_window(2);
        emit("Super: Applications  |  F1: Terminal  |  F2: Task Manager");
        emit("F3: Switch input method in editor  |  Esc: Dismiss");
#ifdef MAYOS_INSTALLED_X11
        emit("F11: enter or leave fullscreen");
#endif
        emit("MayShell: type help to list commands.");
        break;
    case ACTION_LAUNCHER: toggle_launcher(); break;
    }
}
static int menu_click(void) {
#ifndef MAYOS_INSTALLED_X11
    if (my < 32) {
        for (int i = 0; i < MENU_COUNT; i++) {
            if (mx < menu_left[i] || mx >= menu_right[i]) continue;
            active_menu = active_menu == i ? -1 : i;
            menu_row = -1;
            start_open = top_panel = context_open = settings_search_active = 0;
            return 1;
        }
        active_menu = -1;
        return 0;
    }
#endif
    if (active_menu < 0) return 0;
    MenuItem items[MENU_MAX_ITEMS];
    int count = menu_items(items), width = menu_popup_width(items, count);
    int x = menu_popup_x(width), top = MENU_POPUP_Y + 6;
    if (inside(mx, my, x, top, width, count * MENU_ROW_HEIGHT))
        run_menu_item(items[(my - top) / MENU_ROW_HEIGHT]);
    else {
        active_menu = menu_row = -1;
#ifdef MAYOS_INSTALLED_X11
        platform_menu_end(0);
        if(my>=DOCK_TOP)return 0;
#endif
    }
    return 1;
}

/* Primary click and "Open or Restore" deliberately share the same launcher. */
static void dock_action(int item, int row) {
    if (row == 0) {
        switch (item) {
        case DOCK_LAUNCHER: toggle_launcher(); break;
        case DOCK_FILES: launch_app(APP_FILES); break;
        case DOCK_SETTINGS:
#ifdef MAYOS_INSTALLED_X11
            raise_window(CONTROL_PANEL_WINDOW);
#else
            raise_window(1);
#endif
            break;
        case DOCK_TERMINAL: launch_app(APP_TERMINAL); break;
        case DOCK_EDITOR: launch_app(APP_EDITOR); break;
        case DOCK_EXPLORER: launch_app(APP_EXPLORER); break;
        case DOCK_TASK: launch_app(APP_TASK); break;
        case DOCK_TRASH: launch_app(APP_TRASH); break;
        case DOCK_FIREFOX: launch_app(APP_FIREFOX); break;
#ifdef MAYOS_INSTALLED_X11
        case DOCK_CALCULATOR: launch_app(APP_CALCULATOR); break;
        case DOCK_PHOTOS: launch_app(APP_PHOTOS); break;
        case DOCK_SCREENSHOT: launch_app(APP_SCREENSHOT); break;
        case DOCK_ARCHIVE: launch_app(APP_ARCHIVE); break;
        case DOCK_PDF: launch_app(APP_PDF); break;
        case DOCK_CLOCK: launch_app(APP_CLOCK); break;
        case DOCK_PAINT: launch_app(APP_PAINT); break;
        case DOCK_PLAYER: launch_app(APP_PLAYER); break;
        case DOCK_DEVICES: launch_app(APP_DEVICES); break;
        case DOCK_PORTABLE: launch_app(APP_PORTABLE); break;
#endif
        case DOCK_COUNT: break;
        }
        return;
    }
    if (!dock_action_enabled(dock_state(item), row)) return;
#ifdef MAYOS_LINUX
    if (item == DOCK_FIREFOX) {
        platform_browser_window_action(row == 2);
        return;
    }
#endif
#ifdef MAYOS_INSTALLED_X11
    switch (item) {
    case DOCK_FILES: platform_files_window_action(row == 2); return;
    case DOCK_PHOTOS: platform_photos_window_action(row == 2); return;
    case DOCK_ARCHIVE: platform_archive_window_action(row == 2); return;
    case DOCK_PDF: case DOCK_CLOCK: case DOCK_PAINT: case DOCK_PLAYER: case DOCK_PORTABLE: case DOCK_DEVICES:
        platform_system_app_window_action(item - DOCK_PDF, row == 2);
        return;
    default: break;
    }
#endif
    int id = dock_window(item);
    if (id < 0 || id >= WINDOW_COUNT) return;
    if (row == 1) minimize_window(id);
    if (row == 2) close_window(id);
}

#ifdef MAYOS_INSTALLED_X11
void gui_cancel_title_press(void) { pressed_title_window = -1; }
/* Explicit allowlist: never pass authentication, network secrets, the
 * terminal, modal confirmations or arbitrary global keys to the XIM server. */
int gui_ime_target(int *x, int *y) {
    if (display_trial_deadline || egg_open || active_menu >= 0 || top_panel ||
        context_open || dock_popup >= 0 || wf_view || disc_prompt) return 0;
    if (modal) {
        if (modal < 1 || modal > 4 || modal_ime.mode != IME_LATIN || modal_ime.size) return 0;
        const char *visible = modal_text;
        while (*visible && text_width(visible) > 335) may_utf8_next(&visible);
        *x = 341 + text_width(visible);
        *y = 380;
        return 20 + modal;
    }
    if (start_open) {
        *x = LAUNCHER_X + CLASSIC_SEARCH_X + text_width(search);
        if(*x>LAUNCHER_X+LAUNCHER_WIDTH-17)*x=LAUNCHER_X+LAUNCHER_WIDTH-17;
        *y = LAUNCHER_Y + CLASSIC_SEARCH_Y + 20;
        return 2;
    }
    if (focus == CONTROL_PANEL_WINDOW && windows[focus].open && !windows[focus].min &&
        settings_search_active) {
        cp_ime_anchor(x,y);
        return 3;
    }
    if (focus == 3 && windows[3].open && !windows[3].min && editor_file >= 0 &&
        editor_ime.mode == IME_LATIN && !editor_ime.size && editor_writable()) {
        Window w = client_window(3);
        editor_layout(&w);
        EditorCell cell = editor_cells[editor_cell_at(editor_caret)];
        *x = w.x + 22 + cell.column * APP_CELL;
        *y = w.y + 116 + (cell.row - editor_scroll_row + 1) * APP_LINE;
        return 100 + editor_file;
    }
    return 0;
}

/* The whole committed word is one edit and one undo unit. Never split a
 * multibyte sequence when a field is almost full or focus has moved. */
void gui_ime_commit(int field, const char *utf8, int bytes) {
    int x, y;
    if (!field || !utf8 || bytes <= 0 || bytes >= FILE_CAP ||
        gui_ime_target(&x, &y) != field || strlen(utf8) != (u32)bytes) return;
    for (const char *p = utf8; *p;) {
        unsigned cp = may_utf8_next(&p);
        if (cp == 0xfffd || cp < 32 || (cp >= 127 && cp <= 159)) return;
    }
    if (field == 2) {
        if (ime_insert(search, sizeof(search), utf8)) launcher_row = 0;
    } else if (field == 3) {
        if (strlen(settings_search) + bytes <= 16 && ime_insert(settings_search, sizeof(settings_search), utf8))
            pref_result = 0;
    } else if (field >= 21 && field <= 24) {
        ime_insert(modal_text, 48, utf8);
    } else if (field >= 100) editor_insert(utf8, bytes);
    dirty = 1;
}

void gui_desktop_lost_focus(void) {
    gui_notes_clip_cancel();
    wf_cancel();
    disc_cancel();
    /* External X11 clients do not go through the internal set_focus(). */
    if (display_trial_deadline) display_trial_finish(0);
    settings_reveal = pref_reset_armed = 0;
    settings_focus = -1;
    dirty = 1;
}

static void release_title_control(void) {
    int id = pressed_title_window;
    gui_cancel_title_press();
    if (id < 0 || id != focus || start_open || modal || active_menu >= 0) return;
    const Window *w = &windows[id];
    if (!w->open || w->min || !window_control_hit(w, window_bar(id), pressed_title_control, mx, my))
        return;
    if (pressed_title_control == 0) minimize_window(id);
    else if (pressed_title_control == 1) toggle_max(id);
    else close_window(id);
}
#endif
static void left_click(void) {
    dirty = 1;
#ifdef MAYOS_INSTALLED_X11
    if (display_trial_deadline) { display_preview_click(); return; }
    if (active_menu >= 0 && platform_menu()->app != NATIVE_NONE && my<DOCK_TOP && menu_click()) return;
#endif
#ifndef MAYOS_LINUX
    if (maygame_active()) { maygame_click(mx,my); return; }
#endif
    if (egg_open) {
        if (egg_open == EGG_TENSHI) {
            if (inside(mx, my, ART_X + ART_WIDTH - 46, ART_Y + 5, 40, 36) ||
                inside(mx, my, ART_X + ART_WIDTH - 128, ART_Y + ART_HEIGHT - 42, 108, 30))
                egg_open = EGG_CLOSED;
            return;
        }
        if (inside(mx, my, 696, 76, 38, 34) || inside(mx, my, 610, 646, 108, 30))
            egg_open = EGG_CLOSED;
        return;
    }
    Window about = client_window(1);
#ifdef MAYOS_INSTALLED_X11
    int about_logo = inside(mx, my, pref_logo_x, pref_logo_y, 122, 36);
#else
    int about_logo = inside(mx, my, about.x + 282, about.y + 265, 30, 30);
#endif
    if (!(about.open && !about.min && focus == 1 && settings_tab == SETTINGS_ABOUT && about_logo))
        egg_clicks = 0;
    if (modal == MODAL_POWER) {
        if (inside(mx, my, 552, 408, 124, 30)) {
            modal = 0;
        } else if (inside(mx, my, 692, 408, 206, 30)) {
            modal = 0;
            run_power_action((enum PowerAction)modal_target);
        }
        return;
    }
    if (modal) {
        if (modal < 5 && inside(mx, my, 574, 308, 120, 30))
            ime_key(&modal_ime, modal_text, 48, MAYOS_KEY_IME);
        else if (modal < 5 && modal_ime.size && inside(mx, my, 321, 521, 381, 35)) {
            unsigned slot = (unsigned)(mx - 321) / 95;
            MayImeChoices choices;
            ime_convert(&modal_ime, display_language == MAY_ZH_HANT, &choices);
            if (choices.count == 1) slot = 0;
            if (slot < IME_PAGE) ime_commit_to(&modal_ime, modal_text, 48, modal_ime.selected / IME_PAGE * IME_PAGE + slot);
        } else if (inside(mx, my, 604, 413, 90, 30)) {
            if (!modal_ime.size) accept_modal();
            else ime_commit_to(&modal_ime, modal_text, 48, modal_ime.selected);
        }
        else if (inside(mx, my, 512, 413, 80, 30)) {
            ime_clear(&modal_ime);
            modal = 0;
        }
        return;
    }
#ifdef MAYOS_INSTALLED_X11
    if (disc_notice && notice_until>ticks && inside(mx,my,300,H-104,520,40)) {
        disc_notice=0;
        notice_until=0;
        open_settings(SETTINGS_HARDWARE);
        disc_enter();
        return;
    }
#endif
    if (dock_popup >= 0) {
        int item = dock_popup, x = dock_popup_left(item);
        dock_popup = -1;
        if (x >= 0 && inside(mx, my, x + 4, DOCK_TOP - 104, 174, 90)) {
            dock_action(item, (my - (DOCK_TOP - 104)) / 30);
            return;
        }
    }
#ifdef MAYOS_INSTALLED_X11
    if(immersive<0 && !platform_menu()->fullscreen && my>=DOCK_TOP) {
        int was_panel=top_panel, was_menu=active_menu;
        top_panel=0; active_menu=menu_row=-1; context_open=0; dock_popup=-1;
        if(inside(mx,my,CLASSIC_START_X,DOCK_TOP+4,CLASSIC_START_W,35)){
            platform_menu_end(1);toggle_launcher();return;
        }
        if(inside(mx,my,CLASSIC_MENU_X,DOCK_TOP+4,CLASSIC_MENU_W,35)){
            start_open=0;
            if(was_menu>=0)platform_menu_end(0);
            else active_menu=MENU_CATEGORIES;
            return;
        }
        start_open=0;
        if(classic_width>0 && inside(mx,my,CLASSIC_TASK_X,DOCK_TOP+4,classic_width*classic_count,35)){
            int at=(mx-CLASSIC_TASK_X)/classic_width;
            if((mx-CLASSIC_TASK_X)%classic_width>=classic_width-3)return;
            ClassicRow row=classic_painted[at];
            if(row.native){platform_menu_end(0);platform_classic_task_activate(row.native);}
            else {platform_menu_end(1);raise_window(row.embedded);}
            return;
        }
        int arrow=classic_tasks_end()+3;
        if(inside(mx,my,arrow,DOCK_TOP+4,25,35)&&classic_page>0)classic_page--;
        else if(inside(mx,my,arrow+27,DOCK_TOP+4,25,35)&&
                (classic_page+1)*CLASSIC_TASK_PAGE<classic_total)classic_page++;
        int id=classic_tray_id(mx,my);
        if(id==4&&!missed_count&&platform_notice_center()){platform_menu_end(0);return;}
        if(id)top_panel=was_panel==id?0:id;
        if(!top_panel)platform_menu_end(0);
        return;
    }
#endif
    int dock_item = dock_hit(mx, my);
    if (dock_item >= 0) {
        active_menu = menu_row = -1;
        context_open = top_panel = 0;
        dock_action(dock_item, 0);
        return;
    }
    if (menu_click()) return;
    if (context_open) {
        if (inside(mx, my, ctxx, ctxy, 184, 320)) {
            context_action((my - ctxy - 4) / 34);
            return;
        }
        context_open = 0;
    }
    /* A click in an open panel is handled before interacting with windows. */
    if (top_panel
#ifndef MAYOS_INSTALLED_X11
        && my >= 32
#endif
    ) {
        int id = top_panel;
        top_panel = 0;
        int in_panel = inside(mx, my, STATUS_PANEL_X, STATUS_PANEL_Y, STATUS_PANEL_WIDTH, STATUS_PANEL_HEIGHT);
#ifdef MAYOS_INSTALLED_X11
        if (platform_menu()->app!=NATIVE_NONE) {
            int to_shell=in_panel && (
                ((id==1 || id==3) && status_button_hit(19,193,145)) ||
                ((id==2 || id==6) && status_button_hit(19,193,164)) ||
                (id==5 && (status_button_hit(19,117,126) || status_button_hit(161,117,126))) ||
                (id==4 && missed_count && missed[missed_head].driver && status_button_hit(19,193,130)));
            platform_menu_end(to_shell);
        }
#endif
        if (in_panel) {
            if (id == 1 && status_button_hit(19,193,145)) {
#ifdef MAYOS_INSTALLED_X11
                open_settings(SETTINGS_DATETIME);
#else
                raise_window(1);
#endif
            } else if (id == 2 && status_button_hit(19,193,164)) {
#ifdef MAYOS_INSTALLED_X11
                open_settings(SETTINGS_NETWORK);
#else
                launch_app(APP_EXPLORER);
#endif
            } else if (id == 3) {
                if (inside(mx, my, STATUS_PANEL_X + 19, STATUS_PANEL_Y+108, 126, 34)) {
#ifdef MAYOS_INSTALLED_X11
                    high_contrast=0;
#else
                    dark=1;
#endif
                    preferences_save();
                } else if (inside(mx, my, STATUS_PANEL_X + 161, STATUS_PANEL_Y+108, 126, 34)) {
#ifdef MAYOS_INSTALLED_X11
                    high_contrast=1;
#else
                    dark=0;
#endif
                    preferences_save();
                } else if (
#ifdef MAYOS_INSTALLED_X11
                    status_button_hit(19,193,145)
#else
                    status_button_hit(19,193,164)
#endif
                ) {
#ifdef MAYOS_INSTALLED_X11
                    open_settings(SETTINGS_PERSONAL);
#else
                    raise_window(1);
#endif
                }
#ifdef MAYOS_INSTALLED_X11
            } else if (id==4 && missed_count) {
                if (status_button_hit(19,193,130)) {
                    int driver=missed[missed_head].driver;
                    missed_head=(missed_head+1)%8; missed_count--;
                    if (driver) gui_notice_open_disc();
                    else if (missed_count) top_panel=4;
                    dirty=1;
                } else if (status_button_hit(158,193,138)) {
                    if (!platform_notice_center()) top_panel=4;
                }
#endif
            } else if (id == 4 &&
#ifdef MAYOS_INSTALLED_X11
                       status_button_hit(19,193,125)
#else
                       status_button_hit(19,193,145)
#endif
            ) {
                notice_until = 0;
                notice[0] = 0;
#ifdef MAYOS_INSTALLED_X11
            } else if (id==6 && status_button_hit(19,193,164)) {
                open_settings(SETTINGS_SOUND);
#endif
            } else if (id == 5) {
                if (status_button_hit(19,117,126)) {
                    request_power_action(POWER_RESTART);
                } else if (status_button_hit(161,117,126)) {
                    request_power_action(POWER_SHUTDOWN);
                }
            }
        }
        return;
    }
#ifndef MAYOS_INSTALLED_X11
    if (my < 32) {
        if (mx >= TOP_STATUS_LEFT - 7 && mx < TOP_STATUS_LEFT - 7 + 4 * TOP_STATUS_STEP) {
            int id = (mx - (TOP_STATUS_LEFT - 7)) / TOP_STATUS_STEP + 2;
#ifdef MAYOS_INSTALLED_X11
            if (id==4 && !missed_count && platform_notice_center()) {
                top_panel=start_open=0;
                if (platform_menu()->fullscreen) platform_menu_end(0);
                return;
            }
#endif
            top_panel = top_panel == id ? 0 : id;
            start_open = 0;
        } else if (mx >= W - 158) {
            top_panel = top_panel == 1 ? 0 : 1;
            start_open = 0;
        } else top_panel = 0;
        return;
    }
#endif
    if (start_open) {
        if (inside(mx, my, LAUNCHER_X, LAUNCHER_Y, LAUNCHER_WIDTH, LAUNCHER_HEIGHT)) {
            if (inside(mx, my, LAUNCHER_X + LAUNCHER_WIDTH - 51, LAUNCHER_Y + 12, 40, 37)) {
                start_open = 0;
                return;
            }
            AppEntry apps[APP_COUNT];
            int count = apps_list(apps);
            int hit=launcher_pick(count,mx,my);
            if(hit>=0)launch_app(apps[hit].id);
        } else start_open = 0;
        return;
    }
    for (int k = WINDOW_COUNT - 1; k >= 0; k--) {
        int id = order[k];
        if (immersive >= 0 && id != immersive) continue;
        Window bounds = window_bounds(id);
        Window *w = &bounds;
        if (!w->open || w->min || !inside(mx, my, w->x, w->y, w->w, w->h))
            continue;
        raise_window(id);
        int rx = mx - w->x, ry = my - w->y;
        if (id == 1) settings_search_active = 0;
        WindowBar bar = window_bar(id);
        for (int i = 0; i < 3; i++) {
            if (!window_control_hit(w, bar, i, mx, my))
                continue;
#ifdef MAYOS_INSTALLED_X11
            pressed_title_window = id;
            pressed_title_control = i;
#else
            if (i == 0) minimize_window(id);
            else if (i == 1) toggle_max(id);
            else close_window(id);
#endif
            return;
        }
        if (ry < bar.height) {
#ifdef MAYOS_INSTALLED_X11
            static int title_id = -1, title_x, title_y;
            static u32 title_tick;
            if (title_id == id && ticks - title_tick <= 40 &&
                mx >= title_x - 4 && mx <= title_x + 4 && my >= title_y - 4 && my <= title_y + 4) {
                title_id = drag = -1;
                toggle_max(id);
                return;
            }
            title_id = id;
            title_tick = ticks;
            title_x = mx;
            title_y = my;
#endif
            if (!w->max) {
                drag = id;
                dragx = rx;
                dragy = ry;
            }
            return;
        }
        Window body = client_window(id);
        w = &body;
        ry = my - w->y;
#ifdef MAYOS_TASK_MANAGER
        if (id == TASK_WINDOW) {
            may_task_click(rx - 1, ry - APP_ORIGIN, w->w - 2, w->h - APP_ORIGIN - 1);
            return;
        }
#endif
#ifdef MAYOS_INSTALLED_X11
        if (id == CONTROL_PANEL_WINDOW) { cp_click(w,mx,my);return; }
        if (id == CALCULATOR_WINDOW) {
            calculator_click(w);
            return;
        }
        if (id == 2 && linux_shell_click(w)) return;
#endif
        if (id == 4) {
            if (inside(rx, ry, 18, 51, 112, 30)) {
                explorer_navigate(rx < 55 ? -1 : rx < 94 ? 1 : 0);
            } else if (inside(rx, ry, 211, 94, w->w - 235, 28) && explorer_bookmark[0]) {
                copy(explorer_query, explorer_bookmark, sizeof(explorer_query));
                explorer_submit();
            } else if (inside(rx, ry, w->w - 90, 51, 72, 30)) {
                if (explorer_loading) {
                    platform_web_cancel();
                    explorer_loading = 0;
                    platform_web_poll(explorer_response, sizeof(explorer_response));
                } else explorer_submit();
            }
            return;
        }
        if (id == 1) {
            if (settings_tab == SETTINGS_ABOUT && about_logo) {
                if (ticks - egg_last_click > 150)
                    egg_clicks = 0;
                egg_last_click = ticks;
                if (++egg_clicks >= 5)
                    open_easter(EGG_CAT);
                return;
            }
#ifdef MAYOS_INSTALLED_X11
            settings_click(mx, my);
#else
            if (rx < 241) {
                if (inside(rx, ry, 18, SETTINGS_SEARCH_Y, 207, APP_PX(34))) {
                    if (rx >= 201 && settings_search[0]) settings_search[0] = 0;
                    settings_search_active = 1;
                    return;
                }
                settings_search_active = 0;
                int row = 0;
                for (int tab = 0; tab < SETTINGS_TAB_COUNT; tab++) {
                    if (!settings_match(tab)) continue;
                    if (inside(rx, ry, 18, SETTINGS_ROW_Y + row * SETTINGS_ROW_HEIGHT, 207, SETTINGS_ITEM_HEIGHT)) {
                        select_settings(tab);
                        break;
                    }
                    row++;
                }
            } else if (settings_tab == SETTINGS_LANGUAGE) {
                int picked = language_hit(rx, ry, 264, 110, w->w - 286);
                if (picked >= 0) {
                    language_choice = (enum MayLocale)picked;
                    language_save_failed = 0;
                } else if (inside(rx, ry, 264, 326, 118, 30)) {
                    language_choice = display_language;
                    language_save_failed = 0;
                } else if (inside(rx, ry, w->w - 158, 326, 136, 30)) {
                    locale_apply();
                }
            } else if (settings_tab == SETTINGS_UPDATES) {
#ifdef MAYOS_LINUX
                ry += 12;
#endif
                if (!remote_loading && inside(rx, ry, 264, 202, 200, 34)) {
#ifdef MAYOS_LINUX
                    if (media_state != 1 && media_state != 3) {
                        if (media_state != 4) media_state = 0;
                        remote_update_start();
                    }
#else
                    remote_update_start();
#endif
                }
#ifdef MAYOS_LINUX
                if (remote_result == 1 && media_state <= 0 && inside(rx, ry, 264, 408, 230, 30)) {
                    int started = install_available ?
                        platform_install_start(remote_release.url, remote_release.sha256, remote_release.bytes, remote_release.tag) :
                        platform_media_start(remote_release.url, remote_release.sha256, remote_release.bytes);
                    media_state = started ? 1 : -1;
                    media_percent = 0;
                }
#endif
            } else if (settings_tab == SETTINGS_SOUND && sound_level >= 0) {
                int left = 264 + 56, span = w->w - 286 - 112;
                int value = sound_level;
                if (inside(rx, ry, left, 158, span + 1, 34)) value = (rx - left) * 100 / span;
                else if (inside(rx, ry, 279, 160, 32, 30)) value -= 10;
                else if (inside(rx, ry, w->w - 69, 160, 32, 30)) value += 10;
                if (value < 0) value = 0;
                if (value > 100) value = 100;
                if (value != sound_level) {
                    if (platform_audio_set_volume(value)) sound_level = platform_audio_volume();
                    else notify(pointer_label("无法设置该设备的音量", "Could not set output volume"));
                }
            } else if (settings_tab == SETTINGS_DISPLAY) {
                int previous = inside(rx, ry, 264, 373, 150, 30);
                int next = inside(rx, ry, 427, 373, 150, 30);
                if (previous || next) {
                    if (display_trial_deadline) display_trial_finish(next);
                    else if (platform_display_has_modes()) {
                        if (platform_display_cycle(next ? 1 : -1)) {
                            display_trial_deadline = (ticks + 1500u) | 1u;
                            display_trial_seconds = 15;
                        } else notify(pointer_label("设备未接受此显示模式", "The display rejected this mode"));
                    }
                }
                for (int mode = 0; mode < 4; mode++) {
                    if (!inside(rx, ry, 264 + mode * 132, 258, 122, 30)) continue;
                    display_set_scale_mode(mode);
                    serial("MayOS: display scaling changed\n");
                    preferences_save();
                    break;
                }
            } else if (settings_tab == SETTINGS_PERSONAL) {
                int cw = w->w - 286;
                if (inside(rx, ry, 264, 86, 142, 30)) desktop_options = 0;
                else if (inside(rx, ry, 418, 86, 142, 30)) desktop_options = 1;
                else if (desktop_options) {
                    for (int i = 0; i < DESKTOP_MIKU; i++)
                        if (inside(rx, ry, 264 + i * 132, 161, 122, 30)) {
                            desktop_style = i;
                            preferences_save();
                        }
#ifdef MAYOS_INSTALLED_X11
                    if (inside(rx, ry, 264, 203, 122, 30)) {
                        desktop_style = DESKTOP_MIKU;
                        accent_choice = 6;
                        miku_wallpaper_ready = 0;
                        miku_wallpaper_retry = ticks;
                        wallpaper_date[0] = 0;
                        preferences_save();
                    }
#endif
                    if (inside(rx, ry, 264, 269, 142, 30) ||
                        inside(rx, ry, 418, 269, 142, 30)) {
                        show_brand = rx < 418;
                        preferences_save();
                    } else if (inside(rx, ry, 454, 343, 174, 30)) {
                        accent_choice = accent_choice == 6 ? 0 : 6;
                        preferences_save();
                        serial("MayOS: Miku accent toggled\n");
                    } else if (inside(rx, ry, 264, 343, 174, 30)) {
                        preferences_reset();
                        notify(pointer_label("个性化设置已恢复默认", "Personalization restored"));
                    }
                } else {
                    if (inside(rx, ry, 360, 128, 128, 30) ||
                        inside(rx, ry, 494, 128, 128, 30) ||
                        inside(rx, ry, 628, 128, 148, 30)) {
                        cursor_style = rx < 494 ? POINTER_DARK : POINTER_LIGHT;
                        if (rx >= 628) pointer_size = 0;
                        preferences_save();
                    }
                    for (int i = 0; i < 3; i++)
                        if (inside(rx, ry, 360 + i * 101, 166, 94, 30)) {
                            pointer_size = i;
                            preferences_save();
                        }
                    for (int i = 0; i < POINTER_SOURCES; i++)
                        if (inside(rx, ry, 278 + i % 2 * 142, 249 + i / 2 * 36, 133, 30))
                            cursor_select(i, i == POINTER_PPM);
                    if (preview_cursor.count && inside(rx, ry, 264 + cw - 138, 379, 138, 30)) {
                        int remember = cursor_source_save(cursor_choice);
                        memcpy(&custom_cursor, &preview_cursor, sizeof(custom_cursor));
                        cursor_style = POINTER_CUSTOM;
                        cursor_active_source = cursor_choice;
                        cursor_started = ticks;
                        if (remember) preferences_save();
                        notify(pointer_label("自定义指针已应用", "Custom pointer applied"));
                        serial("MayOS: custom pointer applied: ");
                        serial(cursor_source_names[cursor_active_source]);
                        serial("\n");
                    }
                }
            } else if (settings_tab == SETTINGS_GENERAL) {
                if (inside(rx, ry, w->w - 185, 158, 146, 30)) begin_modal(4, -1);
                else if (disk_ready && inside(rx, ry, w->w - 185, 247, 146, 30))
                    notify(sync_workspace() ? "已同步到磁盘" : "磁盘不可写");
                else if (inside(rx, ry, 264, 337, 174, 30)) select_settings(SETTINGS_LANGUAGE);
                else if (inside(rx, ry, 450, 337, 186, 30)) select_settings(SETTINGS_ABOUT);
            } else if (settings_tab == SETTINGS_NETWORK && inside(rx, ry, 281, 284, 192, 30)) {
                launch_app(APP_EXPLORER);
            }
#endif
        } else if (id == 0) {
            if (rx < 146) {
                int nav = (ry - 103) / 40;
                if (ry >= 103 && nav < 4) {
                    folder = nav;
                    file_scroll = 0;
                    selected = -1;
                }
            } else if (ry >= 54 && ry < 84 && rx < 206) {
                files_up();
            } else if (ry >= 99 && ry < 129) {
                if (rx >= w->w - 120 && rx < w->w - 76) {
                    file_scroll -= 5;
                    if (file_scroll < 0)
                        file_scroll = 0;
                } else if (rx >= w->w - 66) {
                    build_file_list();
                    if (file_scroll + 5 < file_count)
                        file_scroll += 5;
                } else if (may_vfs_read_only(folder)) {
                    notify("只读系统目录");
                } else if (rx >= 164 && rx < 298)
                    begin_modal(1, -1);
                else if (rx >= 308 && rx < 456)
                    begin_modal(2, -1);
            } else if (ry >= 184 && ry < w->h - 40) {
                int n = (ry - 184) / 44 + file_scroll;
                build_file_list();
                if (n < file_count) {
                    int i = file_list[n];
                    selected = i;
                    if (last_clicked == i && ticks - last_click_tick < 45) {
                        open_file(i);
                        last_clicked = -1;
                    } else {
                        last_clicked = i;
                        last_click_tick = ticks;
                    }
                } else
                    selected = -1;
            }
        } else if (id == 3) {
            if (editor_writable() && inside(rx, ry, 17, 55, 90, 30)) editor_key(0x106);
            else if (editor_writable() && inside(mx, my, editor_ime_left(w), w->y + 55, EDIT_IME_WIDTH, 30)) editor_key(MAYOS_KEY_IME);
            else if (editor_ime.size && inside(mx, my, w->x + 33, editor_ime_top(w) + 47,
                                               w->w - 66, 35)) {
                MayImeChoices choices;
                ime_convert(&editor_ime, display_language == MAY_ZH_HANT, &choices);
                int slot = choices.count == 1 ? 0 : (mx - w->x - 33) / editor_ime_cell(w);
                if (slot < IME_PAGE && ime_commit_to(&editor_ime, editor_buf, FILE_CAP,
                                                       editor_ime.selected / IME_PAGE * IME_PAGE + slot))
                    editor_check_dirty();
            } else if (inside(rx, ry, 17, 116, w->w - 34, w->h - 158)) {
                if (editor_ime.size &&
                    !ime_commit_to(&editor_ime, editor_buf, FILE_CAP, editor_ime.selected)) return;
                editor_select_at(w, mx, my);
                editor_anchor = editor_caret;
                editor_dragging = 1;
            }
        }
        return;
    }
    set_focus(-1);
#ifdef MAYOS_INSTALLED_X11
    if (desktop_link_click()) return;
#endif
    /* A real Notes.txt desktop icon with normal select/double-click behavior. */
    if (inside(mx, my, 120, 90, 100, 90)) {
        int note = fs_find(2, "Notes.txt");
        if (note >= 0) {
            if (desktop_note_selected && last_clicked == note &&
                ticks - last_click_tick < 45) {
                open_file(note);
                desktop_note_selected = 0;
                last_clicked = -1;
            } else {
                desktop_note_selected = 1;
                last_clicked = note;
                last_click_tick = ticks;
            }
        }
        return;
    }
    desktop_note_selected = 0;
}
static void right_click(void) {
#ifdef MAYOS_INSTALLED_X11
    if (display_trial_deadline) return;
    if (active_menu >= 0 || top_panel) { gui_cancel_menu(1); platform_menu_end(0); return; }
    if(my>=DOCK_TOP && immersive<0 && !platform_menu()->fullscreen)return;
#endif
#ifndef MAYOS_LINUX
    if (maygame_active()) return;
#endif
    if (egg_open)
        return;
    if (modal)
        return;
    int item = dock_hit(mx, my);
    dock_popup = -1;
    if (item > DOCK_LAUNCHER && item != DOCK_TRASH) {
        dock_popup = item;
        active_menu = menu_row = -1;
        context_open = start_open = top_panel = 0;
        dirty = 1;
        return;
    }
    Window files_client = client_window(0);
    Window *w = &files_client;
    if (w->open && !w->min && focus == 0 &&
        inside(mx, my, w->x + 146, w->y + 135, w->w - 146, w->h - 135)) {
        int n = (my - w->y - 184) / 44 + file_scroll;
        build_file_list();
        if (my >= w->y + 184 && n >= 0 && n < file_count)
            selected = file_list[n];
        ctxx = mx;
        ctxy = my;
        if (ctxx > W - 190)
            ctxx = W - 190;
        if (ctxy > H - 380)
            ctxy = H - 380;
        context_open = 1;
        dirty = 1;
    }
}
static void key_event(int k) {
    dirty = 1;
#ifdef MAYOS_INSTALLED_X11
    /* If the focus context changed since decoding, retain the old Tab. */
    if (k == MAYOS_KEY_SETTINGS_BACKTAB && !gui_settings_backtab_ready()) k = '\t';
    if (display_trial_deadline) { display_preview_key(k); return; }
    if (top_panel && (platform_menu()->app!=NATIVE_NONE || k==27)) {
        if (k == 27) {top_panel=0; platform_menu_end(0);}
        return;
    }
    if (active_menu >= 0 && platform_menu()->app != NATIVE_NONE &&
        k != 27 && k != '\n' && k != MAYOS_KEY_LEFT && k != MAYOS_KEY_RIGHT &&
        k != 0x101 && k != 0x102) return;
#endif
#ifndef MAYOS_LINUX
    if (maygame_active()) { maygame_key(k); return; }
#endif
    if (egg_open) {
        if (k == 27 || k == '\n')
            egg_open = EGG_CLOSED;
        return;
    }
    egg_clicks = 0;
    if (modal == MODAL_POWER) {
        if (k == 27 || k == '\n') modal = 0;
        return;
    }
    if (k == 0x105) {
        raise_window(2);
        return;
    }
#ifdef MAYOS_TASK_MANAGER
    if (k == MAYOS_KEY_TASK_MANAGER) {
        task_manager_open();
        return;
    }
#endif
    if (modal) {
        if (k == 27 && !modal_ime.size) modal = 0;
        else if (k == '\n' && !modal_ime.size) accept_modal();
        else if (modal < 5 && k != '\t') ime_key(&modal_ime, modal_text, 48, k);
        return;
    }
#ifdef MAYOS_INSTALLED_X11
    if (k == MAYOS_KEY_FULLSCREEN) {
        if (focus >= 0 && !start_open && !display_trial_deadline)
            fullscreen_set(immersive >= 0 ? -1 : focus, 1);
        return;
    }
    if (k == MAYOS_KEY_SCREENSHOT) {
        active_menu = menu_row = -1;
        context_open = top_panel = 0;
        launch_app(APP_SCREENSHOT);
        return;
    }
#endif
    if (k == MAYOS_KEY_LAUNCHER) {
        toggle_launcher();
        return;
    }
    if (active_menu >= 0) {
        if (k == 27) {
            active_menu = menu_row = -1;
#ifdef MAYOS_INSTALLED_X11
            platform_menu_end(0);
#endif
        }
        else if (k == MAYOS_KEY_LEFT || k == MAYOS_KEY_RIGHT) {
            int direction = k == MAYOS_KEY_LEFT ? MENU_COUNT - 1 : 1;
            do {
                active_menu = (active_menu + direction) % MENU_COUNT;
            } while (!menu_label(active_menu)
#ifdef MAYOS_INSTALLED_X11
                     && active_menu!=MENU_CATEGORIES
#endif
            );
            menu_row = -1;
        } else {
            MenuItem items[MENU_MAX_ITEMS];
            int count = menu_items(items);
            if (k == '\n' && menu_row >= 0 && menu_row < count)
                run_menu_item(items[menu_row]);
            else if (count && (k == 0x101 || k == 0x102)) {
                int direction = k == 0x101 ? count - 1 : 1;
                int row = menu_row < 0 || menu_row >= count ? (k == 0x101 ? 0 : count - 1) : menu_row;
                menu_row = -1;
                for (int i = 0; i < count; i++) {
                    row = (row + direction) % count;
                    if (!items[row].enabled) continue;
                    menu_row = row;
                    break;
                }
            }
        }
        return;
    }
#ifdef MAYOS_INSTALLED_X11
    if (!start_open&&!top_panel&&focus==CONTROL_PANEL_WINDOW&&windows[focus].open&&!windows[focus].min&&cp_key(k)) return;
    if (settings_keyboard_front() && settings_key(k)) return;
#else
    if (settings_search_active && !start_open && focus == 1 && windows[1].open && !windows[1].min) {
        u32 n = strlen(settings_search);
        if (k == 27) {
            settings_search_active = 0;
            settings_search[0] = 0;
        } else if (k == '\b' && n) settings_search[n - 1] = 0;
        else if (k == '\n') {
            for (int tab = 0; tab < SETTINGS_TAB_COUNT; tab++)
                if (settings_match(tab)) {
                    select_settings(tab);
                    settings_search_active = 0;
                    break;
                }
        } else if (k >= 32 && k < 127 && n + 1 < sizeof(settings_search) && text_width(settings_search) < 135) {
            settings_search[n] = k;
            settings_search[n + 1] = 0;
        }
        return;
    }
    if (!start_open && !top_panel && focus == 1 && windows[1].open &&
        !windows[1].min && settings_tab == SETTINGS_LANGUAGE) {
        if (k == '\n') {
            locale_apply();
            return;
        }
        if (k == 27 || k == 0x101 || k == 0x102 ||
            k == MAYOS_KEY_LEFT || k == MAYOS_KEY_RIGHT) {
            language_choice = k == 27 ? display_language : language_move(language_choice, k);
            language_save_failed = 0;
            return;
        }
    }
#endif
    if (k == 27 && focus == 3 && editor_ime.size && editor_writable()) {
        ime_clear(&editor_ime);
        return;
    }
    if (k == 27) {
#ifdef MAYOS_TASK_MANAGER
        if (focus == TASK_WINDOW && windows[TASK_WINDOW].open && !windows[TASK_WINDOW].min)
            may_task_key(k, client_window(TASK_WINDOW).h - APP_ORIGIN - 1);
#endif
        start_open = context_open = top_panel = 0;
        dock_popup = -1;
        return;
    }
    if (start_open) {
        u32 n = strlen(search);
        AppEntry apps[APP_COUNT];
        int count = apps_list(apps);
        if (k == '\n') {
            if (launcher_row < count) launch_app(apps[launcher_row].id);
        } else if (count && (k == 0x101 || k == 0x102 || k == MAYOS_KEY_LEFT || k == MAYOS_KEY_RIGHT)) {
#ifdef MAYOS_INSTALLED_X11
            launcher_row=classic_launcher_next(launcher_row,count,k);
#else
            int shift = k == 0x101 ? -LAUNCHER_COLUMNS : k == 0x102 ? LAUNCHER_COLUMNS :
                        k == MAYOS_KEY_LEFT ? -1 : 1;
            int next = launcher_row + shift;
            if (next >= 0 && next < count) launcher_row = next;
#endif
        } else if (k == '\b' && n) {
            may_utf8_backspace(search);
            launcher_row = 0;
        } else if (k >= 32 && k < 127 && n < sizeof(search) - 1) {
            search[n] = k;
            search[n + 1] = 0;
            launcher_row = 0;
        }
        return;
    }
#ifdef MAYOS_TASK_MANAGER
    if (focus == TASK_WINDOW && windows[TASK_WINDOW].open && !windows[TASK_WINDOW].min) {
        may_task_key(k, client_window(TASK_WINDOW).h - APP_ORIGIN - 1);
        return;
    }
#endif
#ifdef MAYOS_INSTALLED_X11
    if (focus == CALCULATOR_WINDOW && windows[focus].open && !windows[focus].min) {
        calculator_key(k);
        return;
    }
#endif
    if (focus == 4 && windows[4].open && !windows[4].min) {
        if (k == 0x101 || k == 0x102) {
            if (k == 0x101 && explorer_scroll > 0) explorer_scroll--;
            if (k == 0x102) {
                Window browser = client_window(4);
                const Window *window = &browser;
                const char *s = explorer_response, *end;
                int rows = 0;
                while (*s) {
                    s = explorer_line(s, window->w - 74, &end);
                    rows++;
                }
                if (explorer_scroll < rows - explorer_visible_rows(window)) explorer_scroll++;
            }
            return;
        }
        int n = strlen(explorer_query);
        if (k == '\n') explorer_submit();
        else if (k == '\b' && n) explorer_query[n - 1] = 0;
        else if (k >= 32 && k < 127 && n < (int)sizeof(explorer_query) - 1) {
            explorer_query[n] = k;
            explorer_query[n + 1] = 0;
        }
        return;
    }
    if (focus == 2 && windows[2].open && !windows[2].min) {
#ifdef MAYOS_INSTALLED_X11
        if (linux_shell_key(k)) return;
#endif
        if (k == '\n') {
            shell();
            cmdlen = 0;
            command[0] = 0;
        } else if (k == '\b' && cmdlen)
            command[--cmdlen] = 0;
        else if (k == 0x101) {
            copy(command, history, 160);
            cmdlen = strlen(command);
        } else if (k == 0x102) {
            command[0] = 0;
            cmdlen = 0;
        } else if (k >= 32 && k < 127 && cmdlen < 72) {
            command[cmdlen++] = k;
            command[cmdlen] = 0;
        }
    } else if (focus == 3 && windows[3].open && !windows[3].min) {
        editor_key(k);
    } else if (focus == 0 && windows[0].open && !windows[0].min) {
        if (k == '\n')
            open_file(selected);
        else if (k == 0x103)
            trash_selected();
        else if (k == '\b') {
            files_up();
        } else if (k == 0x101 || k == 0x102) {
            build_file_list();
            int at = -1;
            for (int i = 0; i < file_count; i++)
                if (file_list[i] == selected)
                    at = i;
            if (k == 0x102 && at < file_count - 1)
                at++;
            if (k == 0x101 && at > 0)
                at--;
            if (at >= 0) {
                selected = file_list[at];
                int rows = (client_window(0).h - 225) / 44;
                if (at < file_scroll)
                    file_scroll = at;
                if (at >= file_scroll + rows)
                    file_scroll = at - rows + 1;
            }
        }
    }
}
#ifndef MAYOS_LINUX
static void setup_card(int x, int y, u32 base, u32 edge, int chosen,
                       const char *title, const char *subtitle) {
    soft_roundrect(x, y, 244, 128, 16, chosen ? 0xceced2 : 0x303034);
    soft_roundrect(x + 1, y + 1, 242, 126, 15, 0x151518);
    soft_roundrect(x + 14, y + 14, 62, 42, 8, edge);
    soft_roundrect(x + 15, y + 15, 60, 40, 7, base);
    rect(x + 23, y + 24, 43, 2, edge);
    rect(x + 23, y + 44, 25, 2, edge);
    text(x + 15, y + 69, title, 0xf5f5f6);
    text(x + 15, y + 95, subtitle, 0xa5a5ab);
    if (chosen) {
        soft_roundrect(x + 201, y + 16, 22, 22, 11, 0xf2f2f4);
        stroke(x + 207, y + 27, x + 211, y + 31, 2, 0x202024);
        stroke(x + 211, y + 31, x + 218, y + 22, 2, 0x202024);
    }
}

enum SetupStep { SETUP_WELCOME, SETUP_LANGUAGE, SETUP_LICENSE, SETUP_PROFILE,
                 SETUP_UPDATES, SETUP_APPEARANCE, SETUP_REVIEW, SETUP_COUNT };
static const char *const setup_prompts[SETUP_COUNT] = {
    "MayOS: first boot setup ready\n", "MayOS: first boot language ready\n",
    "MayOS: first boot license ready\n", "MayOS: first boot profile ready\n",
    "MayOS: first boot updates ready\n", "MayOS: first boot appearance ready\n",
    "MayOS: first boot review ready\n"
};

static void setup_license(void) {
    static const char *const lines[] = {
        "MIT License",
        "Copyright (c) 2024 MayOS Project",
        "Permission is hereby granted, free of charge, to any person",
        "obtaining a copy of this software and associated documentation",
        "files (the \"Software\"), to deal in the Software without",
        "restriction, including without limitation the rights to use, copy,",
        "modify, merge, publish, distribute, sublicense, and/or sell copies",
        "of the Software, and to permit persons to whom the Software is",
        "furnished to do so, subject to the following conditions:",
        "The above copyright notice and this permission notice shall be",
        "included in all copies or substantial portions of the Software.",
        "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND,",
        "EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF",
        "MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND",
        "NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT",
        "HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,",
        "WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,",
        "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER",
        "DEALINGS IN THE SOFTWARE."
    };
    soft_roundrect(482, 212, 573, 288, 15, 0x17171b);
    int y = 220;
    for (u32 i = 0; i < sizeof(lines) / sizeof(lines[0]); i++, y += 14) {
        if (i == 2 || i == 9 || i == 11) y += 2;
        text(500, y, lines[i], i < 2 ? MAY_DARK_INK : 0xc3c3cc);
    }
}

static void setup_title(const char *title, u32 color) {
    if (text_width(title) * 2 <= 573) large_text(482, 150, title, color);
    else heading_text(482, 153, title, color);
}

static void setup_screen(enum SetupStep step, const char *name, int theme, int error) {
    desktop_wallpaper();
    soft_roundrect(175, 91, 930, 538, 31, MAY_DARK_BACKGROUND);
    soft_roundrect(181, 87, 918, 530, 27, MAY_DARK_LINE);
    soft_roundrect(182, 88, 916, 528, 26, MAY_DARK_PANEL);
    rect(438, 108, 1, 483, MAY_DARK_LINE);
    reference_monitor_icon(214, 124, MAY_DARK_INK, MAY_DARK_PANEL);
    reference_text(252, 112, "MayOS", MAY_DARK_INK, 1);
    text(214, 172, L(FIRST_BOOT), MAY_DARK_MUTED);
    const char *steps[SETUP_COUNT] = {L(WELCOME), L(LANGUAGE), L(LICENSE), L(PROFILE),
                                    L(UPDATES), L(APPEARANCE), L(READY)};
    for (enum SetupStep i = SETUP_WELCOME; i < SETUP_COUNT; i++) {
        int y = 215 + i * 52;
        if (step == i) soft_roundrect(207, y, 204, 42, 12, MAY_DARK_SELECTION);
        soft_roundrect(217, y + 12, 18, 18, 9, i <= step ? 0xd5d5db : 0x45454d);
        if (i > step) soft_roundrect(218, y + 13, 16, 16, 8, MAY_DARK_PANEL);
        text(250, y + 9, steps[i], i <= step ? MAY_DARK_INK : 0xa5a5ab);
    }
    rect(482, 507, 573, 1, MAY_DARK_LINE);
    if (step == SETUP_WELCOME) {
        setup_title(L(WELCOME_TITLE), MAY_DARK_INK);
        text(482, 224, L(WELCOME_HINT), MAY_DARK_MUTED);
        soft_roundrect(482, 285, 506, 110, 18, MAY_DARK_SURFACE);
        reference_monitor_icon(505, 321, 0xe7e7eb, MAY_DARK_SURFACE);
        text(552, 310, L(KERNEL_DESKTOP), MAY_DARK_INK);
        text(552, 345, L(FILES_HINT), MAY_DARK_MUTED);
    } else if (step == SETUP_LANGUAGE) {
        setup_title(L(CHOOSE), MAY_DARK_INK);
        text(482, 224, L(CHOOSE_HINT), MAY_DARK_MUTED);
        language_grid(482, 266, 573, language_choice, MAY_DARK_INK, MAY_DARK_MUTED);
    } else if (step == SETUP_LICENSE) {
        setup_title(L(LICENSE_TITLE), MAY_DARK_INK);
        setup_license();
    } else if (step == SETUP_PROFILE) {
        setup_title(L(PROFILE_TITLE), MAY_DARK_INK);
        text(482, 224, L(PROFILE_HINT), MAY_DARK_MUTED);
        text(482, 273, L(USERNAME), MAY_DARK_INK);
        soft_roundrect(482, 303, 506, 53, 12, 0x85858c);
        soft_roundrect(483, 304, 504, 51, 11, MAY_DARK_SURFACE);
        int end = text(500, 319, name[0] ? name : "may", name[0] ? MAY_DARK_INK : 0xa5a5ab);
        rect(name[0] ? end + 2 : 499, 319, 1, 18, MAY_DARK_INK);
        text(482, 373, L(USER_RULE), MAY_DARK_MUTED);
        text(482, 403, L(USER_DEFAULT), MAY_DARK_MUTED);
    } else if (step == SETUP_UPDATES) {
        setup_title(L(UPDATES), MAY_DARK_INK);
        int end = text(482, 224, L(CURRENT_VERSION), MAY_DARK_MUTED);
        text(end + 24, 224, MAYOS_RELEASE, MAY_DARK_MUTED);
        soft_roundrect(482, 279, 506, 135, 16, MAY_DARK_SURFACE);
        text(505, 302, L(MANUAL_UPDATE), MAY_DARK_INK);
        text(505, 337, L(UPDATE_IMAGE), MAY_DARK_MUTED);
        text(505, 368, L(UPDATE_CONFIRM), MAY_DARK_MUTED);
    } else if (step == SETUP_APPEARANCE) {
        setup_title(L(APPEARANCE_TITLE), MAY_DARK_INK);
        text(482, 224, L(APPEARANCE_HINT), MAY_DARK_MUTED);
        setup_card(482, 279, 0x111113, 0x787881, theme == 0, L(DARK), L(DARK_HINT));
        setup_card(744, 279, 0xeaeaec, 0xa3a3aa, theme == 1, L(LIGHT), L(LIGHT_HINT));
    } else {
        setup_title(L(READY_TITLE), MAY_DARK_INK);
        text(482, 224, L(READY_HINT), MAY_DARK_MUTED);
        soft_roundrect(482, 271, 506, 158, 16, MAY_DARK_SURFACE);
        text(505, 292, L(DISPLAY_LANGUAGE), MAY_DARK_MUTED);
        text(690, 292, languages[display_language].name, MAY_DARK_INK);
        rect(505, 329, 460, 1, 0x34343a);
        text(505, 341, L(USERNAME), MAY_DARK_MUTED);
        text(690, 341, name[0] ? name : "may", MAY_DARK_INK);
        rect(505, 378, 460, 1, 0x34343a);
        text(505, 390, L(APPEARANCE), MAY_DARK_MUTED);
        text(690, 390, theme == 0 ? L(DARK) : L(LIGHT), MAY_DARK_INK);
    }
    if (error) text(482, 475, L(SAVE_ERROR), 0xffaf9f);
    if (step != SETUP_WELCOME) {
        soft_roundrect(483, 529, 108, 46, 12, MAY_DARK_SURFACE);
        center_text(483, 108, 541, L(BACK), 0xe7e7eb);
    }
    soft_roundrect(889, 529, 166, 46, 12, MAY_DARK_ACTION);
    const char *next = step == SETUP_REVIEW ? L(FINISH) :
                       step == SETUP_LICENSE ? L(AGREE) :
                       step == SETUP_WELCOME ? L(START) : L(CONTINUE);
    center_text(889, 166, 541, next, 0x151519);
    if (step == SETUP_LICENSE) {
        soft_roundrect(647, 529, 152, 46, 12, MAY_DARK_SURFACE);
        center_text(647, 152, 541, L(DECLINE), 0xe7e7eb);
    } else {
        center_text(647, 152, 545, "Enter", 0xa5a5ab);
    }
    cursor();
    present(pixels);
}

static int setup_save(const char *name, int theme) {
    int index = fs_find(0, profile_file);
    int existing = index >= 0 && profile_valid(&files[index]);
    if (name[0] && strcmp(name, "may")) {
        if (!existing && index == -1) index = fs_create(0, profile_file, 0);
        else if (!existing) return 0;
        if (index < 0) return 0;
        u32 start = sizeof(profile_header) - 1;
        memcpy(files[index].data, profile_header, start);
        memcpy(files[index].data + start, name, strlen(name));
        files[index].size = start + strlen(name);
    } else if (existing) {
        fs_remove(index);
    }
    int previous_theme = dark;
    dark = theme == 0;
    if (preferences_save()) {
        copy(profile_name, name[0] ? name : "may", sizeof(profile_name));
        return 1;
    }
    dark = previous_theme;
    return 0;
}

static void installed_first_boot(void) {
    enum SetupStep step = SETUP_WELCOME;
    enum MayLocale initial_language = display_language;
    char name[sizeof(profile_name)] = "";
    if (strcmp(profile_name, "may")) copy(name, profile_name, sizeof(name));
    int theme = 0, error = 0, previous = 0;
    setup_screen(step, name, theme, error);
    serial(setup_prompts[step]);
    for (;;) {
        int key = 0;
        if (input_poll(&mx, &my, &buttons, &key)) {
            enum SetupStep old_step = step;
            int click = (buttons & 1) && !(previous & 1);
            previous = buttons;
            if (step == SETUP_LANGUAGE) {
                int picked = click ? language_hit(mx, my, 482, 266, 573) : -1;
                if (picked >= 0) language_choice = (enum MayLocale)picked;
                else language_choice = language_move(language_choice, key);
            }
            if (step == SETUP_PROFILE) {
                u32 length = strlen(name);
                if (key == '\b' && length) name[length - 1] = 0;
                if (profile_character(key) && length + 1 < sizeof(name)) {
                    name[length] = (char)key;
                    name[length + 1] = 0;
                }
            }
            if (step == SETUP_APPEARANCE) {
                if (key == 0x101 || key == '1' || (click && inside(mx, my, 482, 279, 244, 128)))
                    theme = 0;
                if (key == 0x102 || key == '2' || (click && inside(mx, my, 744, 279, 244, 128)))
                    theme = 1;
            }
            if (step == SETUP_LICENSE &&
                (key == 'n' || key == 'N' || (click && inside(mx, my, 647, 529, 152, 46)))) {
                serial("MayOS: first boot license declined\n");
                poweroff();
                step = SETUP_WELCOME;
            } else if (step != SETUP_WELCOME &&
                       (key == 27 || (key == '\b' && step != SETUP_PROFILE) ||
                        (click && inside(mx, my, 483, 529, 108, 46)))) {
                step--;
                language_choice = display_language;
            } else if (key == '\n' || (step == SETUP_LICENSE && (key == 'y' || key == 'Y')) ||
                       (click && inside(mx, my, 889, 529, 166, 46))) {
                if (step != SETUP_REVIEW) {
                    if (step == SETUP_LANGUAGE) {
                        display_language = language_choice;
                        serial("MayOS: first boot display language selected: ");
                        serial(languages[display_language].tag);
                        serial("\n");
                    }
                    step++;
                } else {
                    LocaleEdit edit = {0};
                    int changed = display_language != initial_language;
                    if (!changed || locale_stage(display_language, &edit)) {
                        if (setup_save(name, theme)) {
                            oldbuttons = buttons;
                            serial("MayOS: first boot setup completed\n");
                            return;
                        }
                        if (changed) locale_unstage(&edit);
                    }
                    error = 1;
                }
            }
            if (step != old_step) error = 0;
            setup_screen(step, name, theme, error);
            if (step != old_step) serial(setup_prompts[step]);
        }
        platform_idle();
    }
}
#endif

#if defined(MAYOS_INSTALLED_X11) && !defined(MAYOS_INSTALLER_PAINTER)
#include "../linux/installed/oobe.h"
#endif

void kernel_main(u32 magic, u32 info) {
    hardware_init(magic, info);
    fs_init();
    may_vfs_init();
    preferences_load();
    locale_load();
#ifdef MAYOS_INSTALLED_X11
    clock_load();
#endif
    language_choice = display_language;
    boot_splash_step("Applying desktop settings");
#ifndef MAYOS_LINUX
    profile_load();
    if (fs_installed_setup_pending()) {
        boot_splash_finish("Opening first-boot setup");
        installed_first_boot();
    } else
#endif
    boot_splash_finish("Opening MayOS desktop");
#if defined(MAYOS_INSTALLED_X11) && !defined(MAYOS_INSTALLER_PAINTER)
    int show_updates = linux_first_boot();
#endif
    terminal_init();
#if defined(MAYOS_INSTALLED_X11) && !defined(MAYOS_INSTALLER_PAINTER)
    if (show_updates) open_settings(SETTINGS_UPDATES);
#endif
    serial("MayOS: desktop ready\n");
    u32 last = 0;
    for (;;) {
        int key = 0;
#if defined(MAYOS_INSTALLED_X11) && !defined(MAYOS_INSTALLER_PAINTER)
        extern int mayos_power_poll(void);
        int power_result = mayos_power_poll();
        if (power_result < 0) {
            serial("MayOS Linux desktop: logind power request failed\n");
            notify(pointer_label("电源操作失败，请检查会话权限", "Power action failed. Check session permissions."));
        } else if (power_result > 0) {
            serial("MayOS Linux desktop: logind accepted power request\n");
        }
#endif
#ifdef MAYOS_INSTALLED_X11
        int old_mx = mx, old_my = my;
#endif
        if (input_poll(&mx, &my, &buttons, &key)) {
            dirty = 1;
#ifdef MAYOS_INSTALLED_X11
            if (active_menu >= 0 && (mx != old_mx || my != old_my) && !buttons)
                menu_row = -1;
#endif
            if ((buttons & 1) && !(oldbuttons & 1))
                left_click();
            if ((buttons & 2) && !(oldbuttons & 2))
                right_click();
            if (!(buttons & 1)) {
#ifdef MAYOS_INSTALLED_X11
                if (oldbuttons & 1) release_title_control();
#endif
                drag = -1;
                editor_dragging = 0;
            } else if (editor_dragging && focus == 3) {
                Window editor = client_window(3);
                editor_select_at(&editor, mx, my);
            }
            if (drag >= 0) {
                Window *w = &windows[drag];
                w->x = mx - dragx;
                w->y = my - dragy;
                if (w->x < 0)
                    w->x = 0;
                if (w->x > W - w->w)
                    w->x = W - w->w;
#ifdef MAYOS_INSTALLED_X11
                if(w->y<0)w->y=0;
#else
                if (w->y < 50)
                    w->y = 50;
#endif
                if (w->y > DOCK_TOP - w->h - 8)
                    w->y = DOCK_TOP - w->h - 8;
            }
            oldbuttons = buttons;
            if (key)
                key_event(key);
        }
        if (display_trial_deadline) {
            i32 remaining = (i32)(display_trial_deadline - ticks);
            if (remaining <= 0) display_trial_finish(0);
            else if (display_trial_seconds != (unsigned)(remaining + 99) / 100) {
                display_trial_seconds = (unsigned)(remaining + 99) / 100;
                dirty = 1;
            }
        }
#ifdef MAYOS_INSTALLED_X11
        wf_tick();
        disc_tick();
        linux_shell_tick();
#endif
        remote_update_poll();
#ifdef MAYOS_LINUX
        if (media_state == 1 || media_state == 3) {
            int before = media_percent, previous_state = media_state;
            media_state = platform_media_poll(&media_percent);
            if (before != media_percent || media_state != previous_state) dirty = 1;
            if (media_state == 4) serial("MayOS: online update staged for trial boot\n");
        }
#endif
        if (explorer_loading) {
            explorer_loading = platform_web_poll(explorer_response, sizeof(explorer_response));
            dirty = 1;
        }
        if (ticks / 50 != last) {
            last = ticks / 50;
#ifdef MAYOS_LINUX
            platform_wallpaper_poll(daily_wallpaper, wallpaper_date,
                                    desktop_style == DESKTOP_BING && !high_contrast && !low_memory_mode());
#ifdef MAYOS_INSTALLED_X11
            int slot=appearance_slot(desktop_style);
            if (slot!=local_slot) {
                local_slot=slot;
                local_picture_ready=0;
                local_attempt=ticks;
            }
            if (!high_contrast && slot>=0 && !local_picture_ready && (i32)(ticks-local_attempt)>=0) {
                local_picture_ready=platform_appearance_picture_load(slot,local_wallpaper);
                local_attempt=ticks+500U;
            }
            if (desktop_style == DESKTOP_MIKU) {
                wallpaper_date[0] = 0;
                if (!high_contrast && !miku_wallpaper_ready && (i32)(ticks - miku_wallpaper_retry) >= 0) {
                    miku_wallpaper_ready = platform_miku_wallpaper_load(daily_wallpaper);
                    miku_wallpaper_retry = ticks + 500U;
                }
            } else {
                miku_wallpaper_ready = 0;
                miku_wallpaper_retry = ticks;
            }
#endif
#endif
            dirty = 1;
        }
#ifdef MAYOS_TASK_MANAGER
        if (windows[TASK_WINDOW].open && !windows[TASK_WINDOW].min) {
            u32 visible = 0;
            for (int i = 0; i < WINDOW_COUNT; i++)
                visible += windows[i].open && !windows[i].min;
            if (may_task_poll(ticks, visible)) dirty = 1;
        }
#endif
#ifndef MAYOS_LINUX
        may_net_poll(); /* bounded polling, no IRQ or user-space dependency */
        may_time_poll();
#ifdef MAYOS_ROUGHTIME
        may_roughtime_poll();
#endif
        if (platform_wallpaper_poll(daily_wallpaper, wallpaper_date,
                                    desktop_style == DESKTOP_BING && !high_contrast))
            dirty = 1;
#ifdef MAYOS_TLS_WIRE_DIAGNOSTIC
        may_tls_wire_poll();
#endif
#endif
        static u32 last_pointer_frame, last_preview_frame;
        u32 pointer_frame = cursor_style == POINTER_CUSTOM ? may_cursor_frame(&custom_cursor, ticks - cursor_started) : 0;
#ifdef MAYOS_INSTALLED_X11
        int preview_shown = settings_tab == SETTINGS_POINTER;
        if (platform_appearance_preview_tick(windows[1].open && !windows[1].min &&
                settings_tab==SETTINGS_PERSONAL && pref_personal_page==0 && !high_contrast))
            dirty=1;
#else
        int preview_shown = settings_tab == SETTINGS_PERSONAL && !desktop_options;
#endif
        u32 preview_frame = windows[1].open && !windows[1].min && preview_shown ?
            may_cursor_frame(&preview_cursor, ticks - cursor_preview_start) : 0;
        if (pointer_frame != last_pointer_frame || preview_frame != last_preview_frame) dirty = 1;
        last_pointer_frame = pointer_frame;
        last_preview_frame = preview_frame;
        if (animation_step(mx, my)) dirty = 1;
        if (dirty)
            render();
        platform_idle();
    }
}
