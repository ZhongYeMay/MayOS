/* Included by the installed X11 desktop backend only. No command strings,
 * no elevated operations. Children are ours, bounded and always reaped. */
#ifndef MAYOS_X11_NOTIFICATIONS_CLIENT
#define MAYOS_X11_NOTIFICATIONS_CLIENT
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <spawn.h>
#include <string.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#include <errno.h>
#include <limits.h>

extern char **environ;
void gui_notice_failed(const char *, int);
void gui_notice_center_failed(void);
void gui_notice_open_disc(void);
typedef struct {
    pid_t child;
    int fd, kind; /* 0: system notice, 1: Driver Disc, 2: open center */
    char text[192];
} MayNoticeChild;
static MayNoticeChild may_notice_children[8];

static int may_notice_provider(void) {
    const char *v = getenv("MAYOS_NOTIFICATIONS_PID");
    if (getuid()==0 || geteuid()==0 || !v || !*v || !getenv("DBUS_SESSION_BUS_ADDRESS"))
        return 0;
    char *end = NULL;
    errno = 0;
    long pid = strtol(v, &end, 10);
    return !errno && end && !*end && pid>1 && pid<INT_MAX && !kill((pid_t)pid,0);
}
static int may_notice_start(const char *s, int kind) {
    if (!may_notice_provider()) return 0;
    MayNoticeChild *q=NULL;
    for (size_t i=0;i<sizeof may_notice_children/sizeof *q;i++) {
        MayNoticeChild *a=&may_notice_children[i];
        if (kind==2 && a->child && a->kind==2) return 1;
        if (!a->child && !q) q=a;
    }
    if (!q) return 0; /* caller retains the status in its quiet fallback inbox */
    char *normal[]={"notify-send","-a","MayOS","--","MayOS",(char *)s,NULL};
    char *driver[]={"notify-send","-a","MayOS","--action=open-driver=驱动设置 / Driver settings",
                    "--","MayOS",(char *)s,NULL};
    char *center[]={"mayos-notifications","--center",NULL};
    const char *path=kind==2 ? "/usr/lib/mayos/mayos-notifications" : "/usr/bin/notify-send";
    char **argv=kind==2 ? center : kind==1 ? driver : normal;
    posix_spawn_file_actions_t acts;
    int p[2]={-1,-1};
    if (posix_spawn_file_actions_init(&acts)) return 0;
    int bad = 0;
    if (kind==1) {
        if (pipe2(p,O_CLOEXEC|O_NONBLOCK)<0 || p[0]<3 || p[1]<3) bad=1;
        if (!bad && posix_spawn_file_actions_adddup2(&acts,p[1],STDOUT_FILENO)) bad=1;
    }
    if (!bad && posix_spawn(&q->child,path,&acts,NULL,argv,environ)) bad=1;
    posix_spawn_file_actions_destroy(&acts);
    if (p[1]>=0) close(p[1]);
    if (bad) {
        if (p[0]>=0) close(p[0]);
        q->child=0;
        return 0;
    }
    q->fd=p[0]; q->kind=kind;
    snprintf(q->text,sizeof q->text,"%s",s?s:"");
    return 1;
}
int platform_notice_configured(void) {
    const char *p=getenv("MAYOS_NOTIFICATIONS_PID");
    return getuid()!=0 && geteuid()!=0 && p && *p;
}
int platform_notice_post(const char *s, int driver) {
    return may_notice_start(s,driver?1:0);
}
int platform_notice_center(void) { return may_notice_start("",2); }
static void may_notice_reap(void) {
    for (size_t i=0;i<sizeof may_notice_children/sizeof may_notice_children[0];i++) {
        MayNoticeChild *q=&may_notice_children[i];
        if (!q->child) continue;
        int status=0;
        pid_t done=waitpid(q->child,&status,WNOHANG);
        if (!done || (done<0 && errno!=ECHILD)) continue;
        int ok=done>0 && WIFEXITED(status) && WEXITSTATUS(status)==0;
        int open_driver=0;
        if (q->fd>=0) {
            char data[32];
            ssize_t count;
            do { count=read(q->fd,data,sizeof data); } while (count<0 && errno==EINTR);
            open_driver=ok && count==12 && !memcmp(data,"open-driver\n",12);
            close(q->fd);
        }
        q->child=0; q->fd=-1;
        if (open_driver) gui_notice_open_disc();
        else if (!ok && q->kind==2) gui_notice_center_failed();
        else if (!ok) gui_notice_failed(q->text,q->kind==1);
    }
}
#endif
