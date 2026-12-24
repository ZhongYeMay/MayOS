/* Link into the private graphics test only. No sudo, devices or real secrets. */
#define _POSIX_C_SOURCE 200809L
#include <dirent.h>
#include <errno.h>
#include <limits.h>
#include <linux/cdrom.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static const char *fixture(void) {
    const char *root=getenv("MAYOS_DISC_FIXTURE");
    if (!root || getuid()==0) _exit(125);
    return root;
}
DIR *__real_opendir(const char *);
DIR *__wrap_opendir(const char *path) {
    if (strcmp(path,"/sys/class/block")) return __real_opendir(path);
    char name[512];
    snprintf(name,sizeof(name),"%s/drives",fixture());
    return __real_opendir(name);
}
/* The firmware can leave both size and diskseq stale after force-eject.
 * Give the ordinary-user observer a synthetic SCSI tray, never a device. */
static int tray_fd=-1;
static int report_drive(struct stat *st) {
    *st=(struct stat){.st_mode=S_IFBLK|0444,.st_rdev=makedev(11,1)};
    return 0;
}
int __real_lstat(const char *,struct stat *);
int __wrap_lstat(const char *name,struct stat *st) {
    if (!strncmp(name,"/dev/sr",7)) {
        if (!strcmp(name,"/dev/sr1")) return report_drive(st);
        errno=ENOENT;
        return -1;
    }
    return __real_lstat(name,st);
}
int __real_fstat(int,struct stat *);
int __wrap_fstat(int fd,struct stat *st) {
    if (fd>=0 && fd==tray_fd) return report_drive(st);
    return __real_fstat(fd,st);
}
int __wrap_ioctl(int fd,unsigned long request,...) {
    if (fd<0 || fd!=tray_fd) { errno=ENOTTY; return -1; }
    if (request!=CDROM_DRIVE_STATUS) _exit(125);
    va_list args;
    va_start(args,request);
    int slot=va_arg(args,int);
    va_end(args);
    if (slot!=CDSL_CURRENT) _exit(125);
    char value;
    if (read(fd,&value,1)!=1) _exit(125);
    return value=='4'?CDS_DISC_OK:CDS_TRAY_OPEN;
}
int __real_open(const char *,int,...);
int __wrap_open(const char *name,int flags,...) {
    char redirected[512];
    if (!strncmp(name,"/dev/sr",7)) {
        if (strcmp(name,"/dev/sr1") || flags!=(O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC)) _exit(125);
        snprintf(redirected,sizeof(redirected),"%s/tray",fixture());
        tray_fd=__real_open(redirected,flags);
        return tray_fd;
    }
    if (!strcmp(name,"/etc/mayos/edition")) {
        snprintf(redirected,sizeof(redirected),"%s/edition",fixture());
        return __real_open(redirected,flags);
    }
    const char *base="/sys/class/block/";
    if (!strncmp(name,base,strlen(base))) {
        snprintf(redirected,sizeof(redirected),"%s/drives/%s",fixture(),name+strlen(base));
        return __real_open(redirected,flags);
    }
    if (flags&O_CREAT) {
        va_list args;
        va_start(args,flags);
        mode_t mode=va_arg(args,mode_t);
        va_end(args);
        return __real_open(name,flags,mode);
    }
    return __real_open(name,flags);
}
int __real_access(const char *,int);
int __wrap_access(const char *name,int mode) {
    if (mode==X_OK && (!strcmp(name,"/usr/sbin/mayos-driver-disc") ||
        !strcmp(name,"/usr/sbin/mayos-wifi") || !strcmp(name,"/usr/bin/sudo"))) return 0;
    return __real_access(name,mode);
}
static void expect(char *const argv[],const char *const args[]) {
    int i=0;
    while (args[i]) {
        if (!argv[i] || strcmp(argv[i],args[i])) _exit(125);
        i++;
    }
    if (argv[i]) _exit(125);
}
static void repeated(int c,int n) {
    while (n--) if (getchar()!=c) _exit(125);
    if (getchar()!='\n') _exit(125);
}
int __wrap_execv(const char *path,char *const argv[]) {
    if (chdir(fixture()) || strcmp(path,"/usr/bin/sudo") || !argv[0] || !argv[1]) _exit(125);
    const char *read_only[]={"sudo","-n","--","/usr/sbin/mayos-driver-disc",NULL,NULL};
    const char *install[]={"sudo","-k","-S","-p","","--","/usr/sbin/mayos-driver-disc","install",NULL};
    const char *verb;
    if (!strcmp(argv[1],"-n")) {
        if (!argv[2] || !argv[3] || !argv[4] ||
            (strcmp(argv[4],"status") && strcmp(argv[4],"verify"))) _exit(125);
        verb=read_only[4]=argv[4];
        expect(argv,read_only);
    } else {
        expect(argv,install);
        verb="install";
        repeated('x',10); /* synthetic keystrokes, never a real password */
        repeated('a',64); /* full ISO hash */
        repeated('b',64); /* media binding */
    }
    if (getchar()!=EOF) _exit(125);
    FILE *answer=fopen("reply","r");
    char mode[64],line[256];
    if (!answer || !fgets(mode,sizeof(mode),answer)) _exit(125);
    FILE *actions=fopen("actions","a");
    if (!actions) _exit(125);
    fprintf(actions,"%s\n",verb); /* no arguments or stdin */
    fclose(actions);
    if (!strcmp(mode,"auth\n")) _exit(1);
    if (strcmp(verb,"status")) {
        fputs("progress=0\nprogress=42\n",stdout);
        fflush(stdout);
        nanosleep(&(struct timespec){.tv_sec=1,.tv_nsec=250000000},NULL);
        if (!strcmp(mode,"ok\n")) fputs("progress=100\n",stdout);
    }
    while (fgets(line,sizeof(line),answer)) fputs(line,stdout);
    fflush(stdout);
    _exit(!strcmp(mode,"fail\n"));
}
