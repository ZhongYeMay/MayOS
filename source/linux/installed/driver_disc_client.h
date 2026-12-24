/* Read-only optical media hints and bounded protocol with the local broker.
 * Nothing from a disc is ever executed or used to construct a command. */
#ifndef MAYOS_DRIVER_DISC_CLIENT_H
#define MAYOS_DRIVER_DISC_CLIENT_H
#include "hardware_probe.h"
#include "hardware_helper.h"
#include <sys/wait.h>
#include <limits.h>
#include <sys/ioctl.h>
#include <sys/sysmacros.h>
#include <linux/cdrom.h>
#define DRIVER_HELPER "/usr/sbin/mayos-driver-disc"
enum DiscState { DISC_UNAVAILABLE, DISC_ABSENT, DISC_INSERTED, DISC_READY, DISC_INSTALLED, DISC_RESTART };
enum DiscVerb { DISC_STATUS=1, DISC_VERIFY, DISC_INSTALL };
typedef struct {
    int state;
    char media[65],sha256[65],kernel[80],error[32];
    unsigned long long count,bytes,free,required;
} DiscSnapshot;
typedef struct {
    pid_t pid;
    int fd,action,bad,progress,fields;
    unsigned used,total;
    char line[160];
    DiscSnapshot next;
} DiscClient;

/* sysfs can keep both the old capacity and diskseq after a forced eject.
 * Revalidate the actual tray without reading the disc or executing sudo.
 * This is a hint only: the broker still checks every identity and hash. */
/* A topology hint for display only. The broker still owns media identity.
 * An inaccessible or incomplete sysfs listing cannot prove no drive. */
enum DiscOptical { DISC_OPTICAL_UNKNOWN, DISC_OPTICAL_NONE, DISC_OPTICAL_AVAILABLE };
typedef struct { pid_t pid; int fd; enum DiscOptical optical; } DiscObserver;
static unsigned disc_devices(enum DiscOptical *optical) {
    *optical=DISC_OPTICAL_UNKNOWN;
    DIR *bus=opendir("/sys/class/block");
    if (!bus) return 0;
    unsigned mask=0;
    int complete=0;
    for (;;) {
        errno=0;
        struct dirent *entry=readdir(bus);
        if (!entry) { complete=!errno; break; }
        const char *drive=entry->d_name;
        if (strncmp(drive,"sr",2) || !drive[2] || strlen(drive)>4 ||
            drive[strspn(drive+2,"0123456789")+2]) continue;
        unsigned index=(unsigned)atoi(drive+2);
        if (index<16) mask|=1U<<index;
    }
    if (closedir(bus)<0) complete=0;
    if (mask) *optical=DISC_OPTICAL_AVAILABLE;
    else if (complete) *optical=DISC_OPTICAL_NONE;
    return mask;
}
static const char *disc_tray(unsigned index) {
    char name[32];
    struct stat st;
    snprintf(name,sizeof(name),"/dev/sr%u",index);
    if (lstat(name,&st) || !S_ISBLK(st.st_mode) || st.st_rdev!=makedev(11,index)) return "?";
    int fd=open(name,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if (fd<0) return "?";
    int status=CDS_NO_INFO;
    if (!fstat(fd,&st) && S_ISBLK(st.st_mode) && st.st_rdev==makedev(11,index))
        status=ioctl(fd,CDROM_DRIVE_STATUS,CDSL_CURRENT);
    close(fd);
    if (status==CDS_DISC_OK) return "present";
    if (status==CDS_TRAY_OPEN || status==CDS_NO_DISC) return "empty";
    return "?";
}
static unsigned long long disc_hint(unsigned devices) {
    unsigned long long result=0;
    for (unsigned i=0;i<16;i++) {
        if (!(devices & (1U<<i))) continue;
        const char *tray=disc_tray(i);
        char path[64],size[36]={0},seq[36]={0};
        snprintf(path,sizeof(path),"/sys/class/block/sr%u",i);
        if (!hw_read(path,"size",size,sizeof(size))) size[0]=0;
        if (!hw_read(path,"diskseq",seq,sizeof(seq))) seq[0]=0;
        unsigned long long hash=14695981039346656037ULL;
        const char *values[]={path,size,seq,tray};
        for (int j=0;j<4;j++) {
            const unsigned char *s=(const unsigned char *)values[j];
            do { hash=(hash^*s)*1099511628211ULL; } while (*s++);
        }
        result+=hash;
    }
    return result;
}
/* Hardware can stall even with O_NONBLOCK. Only one short-lived, unprivileged
 * reader at a time. The X11 process never waits for a drive or a pipe. */
static int disc_observe(DiscObserver *o,int due,unsigned long long *hint,
                        enum DiscOptical *optical,char password[256]) {
    if (o->pid) {
        int status=0;
        pid_t done=waitpid(o->pid,&status,WNOHANG);
        if (!done || (done<0 && errno==EINTR)) return 0;
        int valid=done>0 && WIFEXITED(status) && !WEXITSTATUS(status) &&
                  read(o->fd,hint,sizeof(*hint))==(ssize_t)sizeof(*hint);
        close(o->fd);
        o->pid=0;
        if (valid) *optical=o->optical;
        return valid;
    }
    if (!due) return 0;
    enum DiscOptical topology;
    unsigned devices=disc_devices(&topology);
    if (!devices) { *hint=0; *optical=topology; return 1; }
    int p[2];
    if (!hw_pipe(p)) return 0;
    pid_t pid=fork();
    if (!pid) {
        hw_wipe(password,256);
        close(p[0]);
        alarm(3);
        unsigned long long value=disc_hint(devices);
        _exit(write(p[1],&value,sizeof(value))==(ssize_t)sizeof(value)?0:1);
    }
    close(p[1]);
    if (pid<0) close(p[0]);
    else *o=(DiscObserver){.pid=pid,.fd=p[0],.optical=topology};
    return 0;
}
static int disc_installable(const DiscSnapshot *s) {
    return s->state==DISC_READY && !strcmp(s->error,"none") && hw_token(s->sha256) &&
           hw_token(s->media) && s->count && s->bytes && s->required && s->free>=s->required &&
           s->kernel[0] && strcmp(s->kernel,"-");
}
static int disc_start(DiscClient *c,const DiscSnapshot *s,int verb,char password[256]) {
    int in[2]={-1,-1},out[2]={-1,-1};
    char input[386]={0};
    if (c->pid || !hw_build() || access(DRIVER_HELPER,X_OK) || access("/usr/bin/sudo",X_OK) ||
        !hw_pipe(in) || !hw_pipe(out) || fcntl(out[0],F_SETFL,O_NONBLOCK)<0) goto fail;
    if (verb==DISC_INSTALL) {
        size_t n=strlen(password);
        if (!n || n>255 || strpbrk(password,"\r\n") || !disc_installable(s)) goto fail;
        /* Anonymous pipe only. A single credential attempt, no shell or cache.
         * Bind the user's choice to both the full ISO and this insertion. */
        memcpy(input,password,n);
        input[n++]='\n';
        memcpy(input+n,s->sha256,64); n+=64;
        input[n++]='\n';
        memcpy(input+n,s->media,64); n+=64;
        input[n++]='\n';
        if (write(in[1],input,n)!=(ssize_t)n) goto fail;
    } else if (verb==DISC_VERIFY) {
        if (s->state!=DISC_INSERTED || !hw_token(s->media)) goto fail;
    } else if (verb!=DISC_STATUS) goto fail;
    hw_wipe(password,256);
    hw_wipe(input,sizeof(input));
    close(in[1]); in[1]=-1;
    pid_t child=fork();
    if (child<0) goto fail;
    if (!child) {
        int sink=open("/dev/null",O_WRONLY);
        if (sink<0 || dup2(sink,STDERR_FILENO)<0 || dup2(in[0],STDIN_FILENO)<0 ||
            dup2(out[1],STDOUT_FILENO)<0) _exit(126);
        close(sink);
        char *status[]={"sudo","-n","--",DRIVER_HELPER,"status",NULL};
        char *verify[]={"sudo","-n","--",DRIVER_HELPER,"verify",NULL};
        char *install[]={"sudo","-k","-S","-p","","--",DRIVER_HELPER,"install",NULL};
        execv("/usr/bin/sudo",verb==DISC_INSTALL?install:verb==DISC_VERIFY?verify:status);
        _exit(127);
    }
    close(in[0]); close(out[1]);
    *c=(DiscClient){.pid=child,.fd=out[0],.action=verb,.progress=-1};
    return 1;
fail:
    hw_wipe(password,256);
    hw_wipe(input,sizeof(input));
    if (in[0]>=0) close(in[0]);
    if (in[1]>=0) close(in[1]);
    if (out[0]>=0) { close(out[0]); close(out[1]); }
    return 0;
}
static int disc_number(const char *s,unsigned long long *value) {
    if (!s[0] || strspn(s,"0123456789")!=strlen(s)) return 0;
    errno=0;
    *value=strtoull(s,NULL,10);
    return !errno;
}
static int disc_field(DiscClient *c,char *line) {
    char *v=strchr(line,'=');
    if (!v || !v[1]) return 0;
    *v++=0;
    if (!strcmp(line,"progress")) {
        unsigned long long percent;
        if (c->action==DISC_STATUS || c->fields || !disc_number(v,&percent) || percent>100) return 0;
        c->progress=(int)percent;
        return 1;
    }
    const char *keys[]={"state","sha256","media","kernel","count","bytes","free","required","error"};
    if (c->fields>=9 || strcmp(line,keys[c->fields])) return 0;
    DiscSnapshot *s=&c->next;
    switch (c->fields++) {
    case 0: {
        const char *names[]={"unavailable","absent","inserted","ready","installed","restart"};
        for (int i=0;i<=DISC_RESTART;i++) if (!strcmp(v,names[i])) { s->state=i; return 1; }
        return 0;
    }
    case 1: case 2:
        if (strcmp(v,"-") && !hw_token(v)) return 0;
        strcpy(c->fields==2?s->sha256:s->media,v);
        return 1;
    case 3:
        if (strlen(v)>=sizeof(s->kernel) ||
            strspn(v,"0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ._+-")!=strlen(v)) return 0;
        strcpy(s->kernel,v);
        return 1;
    case 4: return disc_number(v,&s->count);
    case 5: return disc_number(v,&s->bytes);
    case 6: return disc_number(v,&s->free);
    case 7: return disc_number(v,&s->required);
    default:
        if (strlen(v)>=sizeof(s->error) || strspn(v,"abcdefghijklmnopqrstuvwxyz_")!=strlen(v)) return 0;
        strcpy(s->error,v);
        return 1;
    }
}
static int disc_valid(const DiscClient *c,const DiscSnapshot *prior,int rc) {
    const DiscSnapshot *s=&c->next;
    if (c->bad || c->fields!=9 || c->used) return 0;
    if (rc) return s->state==DISC_UNAVAILABLE && strcmp(s->error,"none");
    if (strcmp(s->error,"none")) return 0;
    if (s->state==DISC_READY)
        return c->action==DISC_VERIFY && !strcmp(s->media,prior->media) && disc_installable(s);
    if (s->state==DISC_INSTALLED || s->state==DISC_RESTART)
        return hw_token(s->sha256) && (c->action!=DISC_INSTALL || !strcmp(s->sha256,prior->sha256));
    if (c->action!=DISC_STATUS || strcmp(s->sha256,"-")) return 0;
    return (s->state==DISC_ABSENT && !strcmp(s->media,"-")) ||
           (s->state==DISC_INSERTED && hw_token(s->media));
}
/* Poll only our own child; no blocking waits on the desktop thread. */
static int disc_poll(DiscClient *c,DiscSnapshot *current) {
    if (!c->pid) return 0;
    if (c->fd>=0) {
        char bytes[2048];
        ssize_t n=read(c->fd,bytes,sizeof(bytes));
        if (n<0 && (errno==EAGAIN || errno==EINTR)) return 0;
        if (n>0) {
            for (ssize_t i=0;i<n;i++) {
                if (++c->total>65536) { c->bad=1; break; }
                if (bytes[i]=='\n') {
                    c->line[c->used]=0;
                    if (!disc_field(c,c->line)) c->bad=1;
                    c->used=0;
                } else if (bytes[i]<' ' || bytes[i]>'~' || c->used>=sizeof(c->line)-1) c->bad=1;
                else c->line[c->used++]=bytes[i];
            }
            return 0;
        }
        if (n<0) c->bad=1;
        close(c->fd); c->fd=-1;
    }
    int status=0;
    pid_t done=waitpid(c->pid,&status,WNOHANG);
    if (!done || (done<0 && errno==EINTR)) return 0;
    c->pid=0;
    if (done>0 && WIFEXITED(status) && disc_valid(c,current,WEXITSTATUS(status))) {
        *current=c->next;
    } else {
        int auth=c->action==DISC_INSTALL && !c->total && done>0 && WIFEXITED(status) && WEXITSTATUS(status)==1;
        *current=(DiscSnapshot){0};
        strcpy(current->error,auth?"auth":!c->total?"service":"protocol");
    }
    return 1;
}
#endif
