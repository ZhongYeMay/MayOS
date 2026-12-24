/* Test-only linker wrappers. Never compiled into the image. Do not connect,
 * scan, launch sudo or write credentials. Synthetic input is checked in RAM. */
#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <stdlib.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int __real_open(const char *,int,...);
int __wrap_open(const char *name,int flags,...) {
    if (!strcmp(name,"/etc/mayos/edition")) {
        int fds[2];
        if (!getenv("MAYOS_WIFI_FIXTURE") || getuid()==0 || pipe(fds)) return -1;
        if (write(fds[1],"hardware-v1\n",12)!=12) _exit(125);
        close(fds[1]);
        return fds[0];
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
    if (mode==X_OK && (!strcmp(name,"/usr/sbin/mayos-wifi") || !strcmp(name,"/usr/bin/sudo"))) return 0;
    return __real_access(name,mode);
}
int __wrap_execv(const char *path,char *const argv[]) {
    const char *root=getenv("MAYOS_WIFI_FIXTURE");
    if (!root || getuid()==0 || chdir(root) || strcmp(path,"/usr/bin/sudo")) _exit(125);
    const char *prefix[]={"sudo","-n","--","/usr/sbin/mayos-wifi"};
    for (int i=0;i<4;i++) if (!argv[i] || strcmp(argv[i],prefix[i])) _exit(125);
    const char *verb=argv[4];
    if (!verb || argv[5]) _exit(125);
    FILE *answer=fopen("reply","r");
    if (!answer) _exit(125);
    char mode[64], line[384];
    if (!fgets(mode,sizeof(mode),answer)) _exit(125);
    if (strcmp(verb,"status") && strcmp(verb,"scan") && strcmp(verb,"enable")) {
        if (!fgets(line,sizeof(line),stdin) || strlen(line)!=65 ||
            strspn(line,"0123456789abcdef")!=64 || line[64]!='\n') _exit(125);
        if (!strcmp(verb,"connect")) {
            if (!fgets(line,sizeof(line),stdin)) _exit(125);
            if (!strcmp(mode,"new\n") || !strcmp(mode,"auth\n")) {
                /* eight synthetic 'x' keys and slash, never a real passphrase */
                if (strcmp(line,"78787878787878782f\n")) _exit(125);
            } else if (strcmp(line,"\n")) _exit(125);
        }
    }
    if (getchar()!=EOF) _exit(125);
    FILE *actions=fopen("actions","a");
    if (!actions) _exit(125);
    fprintf(actions,"%s\n",verb);
    fclose(actions);
    while (fgets(line,sizeof(line),answer)) fputs(line,stdout);
    fflush(stdout);
    _exit(!strcmp(mode,"fail\n") || !strcmp(mode,"auth\n"));
}
