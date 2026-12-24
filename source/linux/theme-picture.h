/* MayOS reader for canonical local pictures. The manual import and the
 * owner's pre-provisioned read-only theme library are separate namespaces.
 * Previews are bounded in-memory caches; this code never writes files. */
#ifndef MAYOS_THEME_PICTURE_H
#define MAYOS_THEME_PICTURE_H
#include "bing-cache.h"
#include "../kernel/appearance_thumb.h"

enum { MAY_THEME_PICTURE_HEAD=12 };
typedef struct {
    struct stat original;
    int have_identity,valid;
    uint32_t small[MAY_THEME_THUMB_W*MAY_THEME_THUMB_H];
} MayThemePreview;

static inline int theme_picture_open(int profile,int slot) {
    if (!bing_user_dir(profile) || slot<0 || slot>=MAY_THEME_PICTURE_SLOTS) return -1;
    char name[32];
    snprintf(name,sizeof(name),"appearance-photo-%d.mwb",slot);
    int fd=openat(profile,name,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if (bing_file(fd,MAY_THEME_PICTURE_HEAD+MAY_WALLPAPER_IMAGE_BYTES)) return fd;
    if (fd>=0) close(fd);
    return -1;
}
/* An owner's personal-use pack is never taken from an environment-defined
 * second root, from symlinks, or from a writable library file. Slot zero is
 * reserved for the manual free-form wallpaper and has no prepared default. */
static inline int theme_picture_file(int fd,int readonly) {
    struct stat st;
    return bing_file(fd,MAY_THEME_PICTURE_HEAD+MAY_WALLPAPER_IMAGE_BYTES) &&
        (!readonly || (!fstat(fd,&st) && !(st.st_mode&0222)));
}
static inline int theme_library_open(int profile,int slot) {
    if (!bing_user_dir(profile) || slot<=0 || slot>=MAY_THEME_PICTURE_SLOTS) return -1;
    int dir=openat(profile,"theme-library",O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if (dir<0) return -1;
    struct stat st;
    if (!bing_user_dir(dir) || fstat(dir,&st) || (st.st_mode&0077)) {
        close(dir);
        return -1;
    }
    char name[32];
    snprintf(name,sizeof(name),"theme-%d.mwb",slot);
    int fd=openat(dir,name,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    close(dir);
    if (theme_picture_file(fd,1)) return fd;
    if (fd>=0) close(fd);
    return -1;
}
static inline int theme_picture_same_file(const struct stat *a,const struct stat *b) {
    return a->st_dev==b->st_dev && a->st_ino==b->st_ino && a->st_mode==b->st_mode &&
        a->st_size==b->st_size && a->st_uid==b->st_uid && a->st_nlink==b->st_nlink &&
        a->st_mtim.tv_sec==b->st_mtim.tv_sec && a->st_mtim.tv_nsec==b->st_mtim.tv_nsec &&
        a->st_ctim.tv_sec==b->st_ctim.tv_sec && a->st_ctim.tv_nsec==b->st_ctim.tv_nsec;
}
static inline int theme_picture_payload(int fd,uint32_t *work,int readonly) {
    struct stat before,after;
    unsigned char head[MAY_THEME_PICTURE_HEAD];
    return theme_picture_file(fd,readonly) && !fstat(fd,&before) &&
        bing_read(fd,head,sizeof(head)) && !memcmp(head,"MAYLOCAL",8) &&
        bing_read(fd,work,MAY_WALLPAPER_IMAGE_BYTES) &&
        bing_get_u32(head+8)==bing_crc(work,MAY_WALLPAPER_IMAGE_BYTES) &&
        !fstat(fd,&after) && theme_picture_same_file(&before,&after);
}
/* One slot at a time, at most one full validated read when that file changes. */
static inline int theme_preview_refresh(MayThemePreview *slot,int fd,uint32_t *work,int readonly) {
    int visible=slot->valid;
    struct stat before,after;
    if (fd<0 || fstat(fd,&before) ||
        !theme_picture_file(fd,readonly)) {
        slot->have_identity=slot->valid=0;
        return visible;
    }
    if (slot->have_identity && theme_picture_same_file(&slot->original,&before)) return 0;
    int ok=theme_picture_payload(fd,work,readonly);
    if (fstat(fd,&after) || !theme_picture_same_file(&before,&after)) {
        slot->have_identity=slot->valid=0;
        return visible;
    }
    slot->original=after;
    slot->have_identity=1;
    slot->valid=ok;
    if (ok) {
        enum { WIDTH=MAY_WALLPAPER_WIDTH, HEIGHT=MAY_WALLPAPER_HEIGHT };
        _Static_assert(WIDTH%MAY_THEME_THUMB_W==0 && HEIGHT%MAY_THEME_THUMB_H==0,
                       "theme thumbnail must sample the canonical aspect ratio");
        const unsigned sx=WIDTH/MAY_THEME_THUMB_W, sy=HEIGHT/MAY_THEME_THUMB_H;
        for (unsigned y=0;y<MAY_THEME_THUMB_H;y++) for (unsigned x=0;x<MAY_THEME_THUMB_W;x++) {
            /* At 10:1, average four quarter-grid samples to retain fine detail. */
            unsigned r=0,g=0,b=0;
            for (unsigned dy=1;dy<=3;dy+=2) for (unsigned dx=1;dx<=3;dx+=2) {
                uint32_t pixel=work[(y*sy+dy*sy/4)*WIDTH+x*sx+dx*sx/4];
                r+=(pixel>>16)&255U;g+=(pixel>>8)&255U;b+=pixel&255U;
            }
            slot->small[y*MAY_THEME_THUMB_W+x]=((r/4)<<16)|((g/4)<<8)|(b/4);
        }
    }
    return visible||ok;
}
#endif
