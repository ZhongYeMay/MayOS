/* Private test target only. Supply an entirely synthetic hardware tree, plus
 * read-only helper replies. Never access a real radio, log, optical drive or
 * credential service. Any verb other than 'status' fails the test. */
#define _POSIX_C_SOURCE 200809L
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <unistd.h>

static const char *fixture(void) {
    const char *path=getenv("MAYOS_ASSIST_FIXTURE");
    if (!path || !*path || !getuid()) _exit(125);
    return path;
}
static const char *redirect(const char *path) {
    static char target[1024];
    if (strncmp(path,"/sys/",5) && strncmp(path,"/etc/mayos/",11) && strcmp(path,"/dev/kmsg")) return path;
    if (snprintf(target,sizeof(target),"%s%s",fixture(),path)>=(int)sizeof(target)) _exit(125);
    return target;
}
DIR *__real_opendir(const char *);
DIR *__wrap_opendir(const char *path) { return __real_opendir(redirect(path)); }
int __real_stat(const char *,struct stat *);
int __wrap_stat(const char *path,struct stat *s) { return __real_stat(redirect(path),s); }
int __real_lstat(const char *,struct stat *);
int __wrap_lstat(const char *path,struct stat *s) { return __real_lstat(redirect(path),s); }
ssize_t __real_readlink(const char *,char *,size_t);
ssize_t __wrap_readlink(const char *path,char *p,size_t n) { return __real_readlink(redirect(path),p,n); }
int __wrap_uname(struct utsname *info) {
    memset(info,0,sizeof(*info));
    strcpy(info->sysname,"Linux");
    strcpy(info->machine,"x86_64");
    FILE *fp=fopen(redirect("/etc/mayos/test-abi"),"r");
    if (!fp || !fgets(info->release,sizeof(info->release),fp)) _exit(125);
    fclose(fp);
    return 0;
}
int __real_open(const char *,int,...);
static int kmsg=-1;
int __wrap_open(const char *name,int flags,...) {
    mode_t mode=0;
    if (flags&O_CREAT) {
        va_list args;
        va_start(args,flags);
        mode=va_arg(args,mode_t);
        va_end(args);
    }
    const char *path=redirect(name);
    if (path!=name && (flags&(O_CREAT|O_WRONLY|O_RDWR|O_TRUNC))) _exit(125);
    int fd=__real_open(path,flags,mode);
    if (!strcmp(name,"/dev/kmsg")) kmsg=fd;
    else if (fd==kmsg) kmsg=-1;
    return fd;
}
ssize_t __real_read(int,void *,size_t);
ssize_t __wrap_read(int fd,void *ptr,size_t n) {
    if (fd!=kmsg || fd<0) return __real_read(fd,ptr,n);
    char *p=ptr;
    size_t i=0;
    while (i<n) {
        ssize_t got=__real_read(fd,p+i,1);
        if (got<=0) { kmsg=-1; break; }
        if (p[i++]=='\n') break;
    }
    return (ssize_t)i;
}
int __real_access(const char *,int);
int __wrap_access(const char *name,int mode) {
    if (mode==X_OK && (!strcmp(name,"/usr/sbin/mayos-driver-disc") ||
        !strcmp(name,"/usr/sbin/mayos-wifi") || !strcmp(name,"/usr/bin/sudo"))) return 0;
    return __real_access(redirect(name),mode);
}
int __wrap_execv(const char *path,char *const a[]) {
    if (chdir(fixture())) _exit(125);
    int valid=!strcmp(path,"/usr/bin/sudo") && a[0] && !strcmp(a[0],"sudo") &&
        a[1] && !strcmp(a[1],"-n") && a[2] && !strcmp(a[2],"--") &&
        a[3] && a[4] && !strcmp(a[4],"status") && !a[5] && getchar()==EOF;
    const char *name=valid && !strcmp(a[3],"/usr/sbin/mayos-driver-disc")?"disc":
                     valid && !strcmp(a[3],"/usr/sbin/mayos-wifi")?"wifi":"forbidden";
    FILE *actions=fopen("actions","a");
    if (!actions) _exit(125);
    fprintf(actions,"%s\n",name);
    fclose(actions);
    FILE *file=fopen(name,"r");
    if (!file) _exit(125);
    char line[384];
    int error=0;
    while (fgets(line,sizeof(line),file)) {
        if (!strcmp(line,"state=unavailable\n")) error=1;
        fputs(line,stdout);
    }
    fflush(stdout);
    _exit(error);
}
