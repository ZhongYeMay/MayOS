/* Installed desktop: control only the verified playback switch paired with the
 * existing gain. Do not write a volume, capture switch or fallback mixer. */
#ifndef MAYOS_PLAYBACK_MUTE_H
#define MAYOS_PLAYBACK_MUTE_H

#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sound/asound.h>

enum { MAY_MUTE_UNKNOWN = -1, MAY_MUTE_OFF = 0, MAY_MUTE_ON = 1 };
typedef int (*MayPlaybackControl)(int fd, unsigned long command, void *arg);

static inline int may_playback_node_card(const char *name) {
    if (strncmp(name, "pcmC", 4)) return -1;
    const char *p = name + 4;
    if (*p < '0' || *p > '9') return -1;
    int card = 0;
    do {
        if (card > 999) return -1;
        card = card * 10 + (*p++ - '0');
    } while (*p >= '0' && *p <= '9');
    if (*p++ != 'D' || *p < '0' || *p > '9') return -1;
    do ++p; while (*p >= '0' && *p <= '9');
    return p[0] == 'p' && p[1] == 0 ? card : -1;
}
static inline int may_playback_same_node(const struct stat *saved, const struct stat *live) {
    return S_ISCHR(saved->st_mode) && S_ISCHR(live->st_mode) &&
           saved->st_dev == live->st_dev && saved->st_ino == live->st_ino &&
           saved->st_rdev == live->st_rdev;
}
static inline int may_playback_name(const unsigned char *name, const char *wanted) {
    return !strncmp((const char *)name, wanted, sizeof(((struct snd_ctl_elem_id *)0)->name));
}
static inline int may_playback_same_scope(const struct snd_ctl_elem_id *a,
                                          const struct snd_ctl_elem_id *b) {
    return a->iface == SNDRV_CTL_ELEM_IFACE_MIXER && b->iface == a->iface &&
           b->device == a->device && b->subdevice == a->subdevice && b->index == a->index;
}
static inline int may_playback_same_id(const struct snd_ctl_elem_id *a,
                                       const struct snd_ctl_elem_id *b) {
    return may_playback_same_scope(a, b) && a->numid && a->numid == b->numid &&
           !strncmp((const char *)a->name, (const char *)b->name, sizeof(a->name));
}
static inline const char *may_playback_switch_for(const struct snd_ctl_elem_id *gain) {
    if (may_playback_name(gain->name, "Master Playback Volume")) return "Master Playback Switch";
    if (may_playback_name(gain->name, "Speaker Playback Volume")) return "Speaker Playback Switch";
    if (may_playback_name(gain->name, "PCM Playback Volume")) return "PCM Playback Switch";
    return NULL;
}
static inline int may_playback_rw_active(const struct snd_ctl_elem_info *e) {
    return !(e->access & SNDRV_CTL_ELEM_ACCESS_INACTIVE) &&
            (e->access & SNDRV_CTL_ELEM_ACCESS_READWRITE) == SNDRV_CTL_ELEM_ACCESS_READWRITE;
}
static inline int may_playback_resolve_switch(int fd, MayPlaybackControl ctl,
                   const struct snd_ctl_elem_info *selected, struct snd_ctl_elem_info *out) {
    const char *name = may_playback_switch_for(&selected->id);
    if (!name || !selected->id.numid) return 0;
    struct snd_ctl_elem_info gain = {.id = selected->id};
    if (ctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, &gain) < 0 ||
        !may_playback_same_id(&selected->id, &gain.id) || !may_playback_rw_active(&gain) ||
        gain.type != SNDRV_CTL_ELEM_TYPE_INTEGER || gain.count != selected->count ||
        !gain.count || gain.count > 8) return 0;
    *out = (struct snd_ctl_elem_info){.id = gain.id};
    out->id.numid = 0; /* Query by exact mixer name and the selected gain's scope. */
    snprintf((char *)out->id.name, sizeof(out->id.name), "%s", name);
    if (ctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, out) < 0) return 0;
    return may_playback_same_scope(&gain.id, &out->id) && out->id.numid &&
           out->id.numid != gain.id.numid && may_playback_name(out->id.name, name) &&
           out->type == SNDRV_CTL_ELEM_TYPE_BOOLEAN && may_playback_rw_active(out) &&
           (out->count == 1 || out->count == gain.count);
}
static inline int may_playback_read(int fd, MayPlaybackControl ctl,
                                     const struct snd_ctl_elem_info *s) {
    struct snd_ctl_elem_value v = {.id = s->id};
    if (ctl(fd, SNDRV_CTL_IOCTL_ELEM_READ, &v) < 0 ||
        !may_playback_same_id(&s->id, &v.id)) return MAY_MUTE_UNKNOWN;
    long enabled = v.value.integer.value[0];
    if (enabled != 0 && enabled != 1) return MAY_MUTE_UNKNOWN;
    for (unsigned i = 1; i < s->count; ++i)
        if (v.value.integer.value[i] != enabled) return MAY_MUTE_UNKNOWN;
    return enabled ? MAY_MUTE_OFF : MAY_MUTE_ON;
}
/* The caller handles a pinned control fd and a single active output scope.
 * Compare the user's displayed state before writing, and return only what
 * the driver reads back. No global state is guessed on a failed read. */
static inline int may_playback_mute_step(int fd, MayPlaybackControl ctl,
                  const struct snd_ctl_elem_info *gain, int expected, int desired) {
    if (desired != MAY_MUTE_UNKNOWN &&
        ((expected != MAY_MUTE_OFF && expected != MAY_MUTE_ON) ||
         (desired != MAY_MUTE_OFF && desired != MAY_MUTE_ON) || expected == desired))
        return MAY_MUTE_UNKNOWN;
    struct snd_ctl_elem_info s;
    if (!may_playback_resolve_switch(fd, ctl, gain, &s)) return MAY_MUTE_UNKNOWN;
    int before = may_playback_read(fd, ctl, &s);
    if (desired == MAY_MUTE_UNKNOWN || before == MAY_MUTE_UNKNOWN || before != expected)
        return before;
    struct snd_ctl_elem_value v = {.id = s.id};
    for (unsigned i = 0; i < s.count; ++i)
        v.value.integer.value[i] = desired == MAY_MUTE_ON ? 0 : 1;
    (void)ctl(fd, SNDRV_CTL_IOCTL_ELEM_WRITE, &v);
    struct snd_ctl_elem_info live;
    if (!may_playback_resolve_switch(fd, ctl, gain, &live) ||
        !may_playback_same_id(&s.id, &live.id) || live.count != s.count)
        return MAY_MUTE_UNKNOWN;
    return may_playback_read(fd, ctl, &live);
}
#endif
