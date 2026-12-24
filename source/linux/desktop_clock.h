/* Presentation time for the Linux desktop. Never write the host clock, change
 * TZ for child processes, or reuse wall time for timers or security decisions. */
#ifndef MAYOS_DESKTOP_CLOCK_H
#define MAYOS_DESKTOP_CLOCK_H
#include <stdio.h>
#include <time.h>
#include <sys/stat.h>

enum { CLOCK_SYSTEM = 1000, CLOCK_MIN = -12*60, CLOCK_MAX = 14*60 };
typedef struct { int offset, twelve; } ClockPrefs;
typedef struct {
    char bar[42], date[48], watch[20], zone[20];
    int offset, offset_known;
} ClockFace;
static ClockPrefs clock_prefs = {CLOCK_SYSTEM, 0};
static ClockFace desktop_time;

static void clock_face(ClockFace *f, ClockPrefs pref, time_t now, const char *const days[7]) {
    *f = (ClockFace){.bar="--:--", .date="--", .watch="--:--:--", .zone="--"};
    if (now == (time_t)-1) return;
    int local = pref.offset == CLOCK_SYSTEM;
    if (!local && __builtin_add_overflow(now, (time_t)pref.offset * 60, &now)) return;
    /* This is the UI thread; copy the shared libc buffer before doing any
       other time conversion. Local follows libc's DST rules, UTC offsets do not. */
    struct tm *result = local ? localtime(&now) : gmtime(&now);
    if (!result) return;
    struct tm wall = *result;
    if (wall.tm_year < -1900 || wall.tm_year > 8099) return;
    int hour = wall.tm_hour;
    const char *suffix = "";
    if (pref.twelve) {
        suffix = hour < 12 ? " AM" : " PM";
        hour %= 12;
        if (!hour) hour = 12;
    }
    char day[12];
    if (!strftime(day,sizeof(day),"%m/%d",&wall)) return;
    if (pref.twelve)
        snprintf(f->bar,sizeof(f->bar),"%s  %d:%02d%s",day,hour,wall.tm_min,suffix);
    else
        snprintf(f->bar,sizeof(f->bar),"%s %s %02d:%02d",day,days[wall.tm_wday],hour,wall.tm_min);
    snprintf(f->date,sizeof(f->date),"%04d-%02d-%02d  %s",wall.tm_year+1900,
             wall.tm_mon+1,wall.tm_mday,days[wall.tm_wday]);
    snprintf(f->watch,sizeof(f->watch),"%02d:%02d:%02d%s",hour,wall.tm_min,wall.tm_sec,suffix);
    int offset = pref.offset;
    if (local) {
        char z[8];
        if (strftime(z,sizeof(z),"%z",&wall)!=5 || (z[0]!='+' && z[0]!='-')) return;
        for (int i=1;i<5;i++) if (z[i]<'0' || z[i]>'9') return;
        offset = ((z[1]-'0')*10+z[2]-'0')*60 + (z[3]-'0')*10+z[4]-'0';
        if (z[0]=='-') offset=-offset;
    }
    f->offset=offset;
    f->offset_known=1;
    int m=offset<0?-offset:offset;
    snprintf(f->zone,sizeof(f->zone),"UTC%c%02d:%02d",offset<0?'-':'+',m/60,m%60);
}

#ifdef MAYOS_INSTALLED_X11
/* A timesyncd success marker records a sync THIS BOOT. Missing information
 * is never evidence that sync is disabled; other time daemons can be in use. */
static int clock_synced_this_boot(void) {
    struct stat st;
    return stat("/run/systemd/timesync/synchronized",&st)==0 &&
           S_ISREG(st.st_mode) && !(st.st_mode&S_IWOTH);
}

/* Store separate versioned data so earlier desktops can still read every
 * original preference in their fixed 32-byte block. Don't clobber a user
 * file with the same name. MayFS snapshots already carry a CRC and A/B copy. */
static const char clock_file[] = "MayOS-Clock.txt";
static int clock_decode(const File *f, ClockPrefs *out) {
    if (f->dir || f->size!=13 || memcmp(f->data,"MAYTIME1\n",9)!=0) return 0;
    for (int n=9;n<=12;n++) if (f->data[n]<'0' || f->data[n]>'9') return 0;
    int zone=(f->data[9]-'0')*100+(f->data[10]-'0')*10+f->data[11]-'0';
    if (zone>1+(CLOCK_MAX-CLOCK_MIN)/15 || f->data[12]>'1') return 0;
    *out=(ClockPrefs){zone ? CLOCK_MIN+(zone-1)*15 : CLOCK_SYSTEM,f->data[12]-'0'};
    return 1;
}
static void clock_load(void) {
    int i=fs_find(0,clock_file);
    if (i>=0 && clock_decode(&files[i],&clock_prefs))
        serial("MayOS: clock preferences restored\n");
}
/* First boot stages language + appearance in the same atomic snapshot.
 * Ordinary Settings changes continue to sync the clock alone. */
static int clock_commit(ClockPrefs pref, int (*commit)(void)) {
    if (pref.twelve!=0 && pref.twelve!=1) return 0;
    if (pref.offset!=CLOCK_SYSTEM &&
        (pref.offset<CLOCK_MIN || pref.offset>CLOCK_MAX || pref.offset%15)) return 0;
    if (disk_ready) {
        ClockPrefs old;
        int i=fs_find(0,clock_file);
        int fresh=i<0;
        if (fresh) i=fs_create(0,clock_file,0);
        else if (!clock_decode(&files[i],&old)) return 0;
        if (i<0) return 0;
        File *f=&files[i];
        u8 backup[13];
        memcpy(backup,f->data,sizeof(backup));
        char value[16];
        int zone=pref.offset==CLOCK_SYSTEM?0:1+(pref.offset-CLOCK_MIN)/15;
        snprintf(value,sizeof(value),"MAYTIME1\n%03d%c",zone,pref.twelve?'1':'0');
        memcpy(f->data,value,13);
        f->size=13;
        if (!commit()) {
            if (fresh) fs_remove(i);
            else memcpy(f->data,backup,sizeof(backup));
            return 0;
        }
    }
    clock_prefs=pref;
    return 1;
}
static int clock_apply(ClockPrefs pref) {
    if (pref.offset==clock_prefs.offset && pref.twelve==clock_prefs.twelve) return 1;
    return clock_commit(pref,fs_sync);
}
#endif
#endif
