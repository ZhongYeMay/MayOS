/* Native Hardware Preview Wi-Fi transport. No shell, paths or secrets in
 * argv. This client only accepts completed bounded snapshots from the helper. */
#ifndef MAYOS_WIFI_CLIENT_H
#define MAYOS_WIFI_CLIENT_H
#include "hardware_helper.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

enum WifiState { WF_UNAVAILABLE, WF_ABSENT, WF_BLOCKED, WF_DISABLED, WF_UNMANAGED,
                 WF_IDLE, WF_CONNECTING, WF_CONNECTED };
enum WifiSecurity { WF_OPEN, WF_WPA2, WF_WPA3, WF_OTHER };
enum WifiAction { WF_NONE, WF_STATUS, WF_SCAN, WF_ENABLE, WF_CONNECT, WF_DISCONNECT,
                  WF_FORGET, WF_AUTO_ON, WF_AUTO_OFF, WF_ACTIONS };
enum { WF_LIMIT=64, WF_NAME_BYTES=96 };

typedef struct {
    char id[65], name[WF_NAME_BYTES+1];
    int security, signal, saved, active, automatic;
} WifiNetwork;
typedef struct {
    int state, count;
    WifiNetwork items[WF_LIMIT];
} WifiSnapshot;
typedef struct {
    pid_t pid;
    int fd, action, bad, state_seen;
    unsigned used, total;
    char line[320], error[32];
    WifiSnapshot next;
} WifiClient;

static int wifi_hex(int c) {
    if (c>='0' && c<='9') return c-'0';
    if (c>='a' && c<='f') return c-'a'+10;
    return -1;
}
static int wifi_name(char *out, const char *s) {
    size_t n=strlen(s);
    if (!n || n%2 || n>WF_NAME_BYTES*2) return 0;
    for (size_t i=0;i<n;i+=2) {
        int a=wifi_hex(s[i]), b=wifi_hex(s[i+1]);
        if (a<0 || b<0) return 0;
        out[i/2]=(char)(a*16+b);
    }
    out[n/2]=0;
    /* Do not let control characters or malformed UTF-8 alter the dialog. */
    const unsigned char *p=(const unsigned char *)out;
    for (size_t i=0;i<n/2;) {
        unsigned c=p[i++], min=0;
        int more=0;
        if (c>=0xc2 && c<=0xdf) { more=1; min=0x80; c&=31; }
        else if (c>=0xe0 && c<=0xef) { more=2; min=0x800; c&=15; }
        else if (c>=0xf0 && c<=0xf4) { more=3; min=0x10000; c&=7; }
        else if (c>=0x80) return 0;
        while (more--) {
            if (i>=n/2 || (p[i]&0xc0)!=0x80) return 0;
            c=(c<<6)|(p[i++]&63);
        }
        if (c<min || c<32 || (c>=127 && c<160) || c>0x10ffff ||
            (c>=0xd800 && c<=0xdfff) || (c>=0x2028 && c<=0x202e) ||
            (c>=0x2066 && c<=0x2069)) return 0;
    }
    return 1;
}
static int wifi_entry(WifiSnapshot *s, char *value) {
    if (s->count>=WF_LIMIT) return 0;
    char *part[7]={value};
    for (int i=1;i<7;i++) {
        char *sep=strchr(part[i-1],',');
        if (!sep) return 0;
        *sep=0;
        part[i]=sep+1;
    }
    WifiNetwork *net=&s->items[s->count];
    if (!hw_token(part[0]) || !wifi_name(net->name,part[6])) return 0;
    for (int i=0;i<s->count;i++) if (!strcmp(s->items[i].id,part[0])) return 0;
    strcpy(net->id,part[0]);
    const char *security[]={"open","wpa2","wpa3","other"};
    int kind=0;
    while (kind<4 && strcmp(part[1],security[kind])) kind++;
    if (kind>=4) return 0;
    net->security=kind;
    if (!strcmp(part[2],"-1")) net->signal=-1;
    else {
        size_t n=strlen(part[2]);
        if (!n || n>3 || strspn(part[2],"0123456789")!=n) return 0;
        net->signal=atoi(part[2]);
        if (net->signal>100) return 0;
    }
    int *flags[]={&net->saved,&net->active,&net->automatic};
    for (int i=0;i<3;i++) {
        char *v=part[i+3];
        if ((*v!='0' && *v!='1') || v[1]) return 0;
        *flags[i]=*v-'0';
    }
    if (!net->saved && net->automatic) return 0;
    s->count++;
    return 1;
}
static int wifi_parse(WifiClient *c, char *line) {
    if (c->error[0]) return 0;
    char *v=strchr(line,'=');
    if (!v || !v[1]) return 0;
    *v++=0;
    if (!strcmp(line,"state")) {
        if (c->state_seen) return 0;
        const char *states[]={"unavailable","no_adapter","blocked","disabled","unmanaged",
                              "idle","connecting","connected"};
        for (int i=0;i<=WF_CONNECTED;i++) if (!strcmp(v,states[i])) {
            c->next.state=i;
            c->state_seen=1;
            return 1;
        }
        return 0;
    }
    if (!c->state_seen) return 0;
    if (!strcmp(line,"network")) return wifi_entry(&c->next,v);
    if (!strcmp(line,"error") && strlen(v)<sizeof(c->error) &&
        strspn(v,"abcdefghijklmnopqrstuvwxyz_")==strlen(v)) {
        strcpy(c->error,v);
        return 1;
    }
    return 0;
}
static int wifi_allowed(const WifiSnapshot *s,int action,const WifiNetwork *n) {
    if (action==WF_STATUS || action==WF_SCAN) return 1;
    if (action==WF_ENABLE) return s->state==WF_DISABLED;
    if (!s->state || s->state==WF_CONNECTING || !n || !hw_token(n->id) ||
        (n->security==WF_OTHER && action!=WF_DISCONNECT)) return 0;
    switch (action) {
    case WF_DISCONNECT: return n->active;
    case WF_FORGET: return n->saved;
    case WF_AUTO_ON: return n->saved && !n->automatic;
    case WF_AUTO_OFF: return n->saved && n->automatic;
    case WF_CONNECT: return !n->active && n->security!=WF_OTHER && n->signal>=0 &&
                            (s->state==WF_IDLE || s->state==WF_CONNECTED);
    default: return 0;
    }
}
static int wifi_password(const WifiNetwork *n,const char *secret) {
    if (!n) return 0;
    size_t len=strlen(secret);
    if (n->saved || n->security==WF_OPEN) return !len;
    if (len==64) return n->security==WF_WPA2 &&
                        strspn(secret,"0123456789abcdefABCDEF")==64;
    if (len<8 || len>63 || (n->security!=WF_WPA2 && n->security!=WF_WPA3)) return 0;
    for (size_t i=0;i<len;i++) if (secret[i]<' ' || secret[i]>'~') return 0;
    return 1;
}
static int wifi_begin(WifiClient *c,const WifiSnapshot *s,int action,
                      const WifiNetwork *n,char secret[65]) {
    static const char *const verbs[]={"","status","scan","enable","connect","disconnect",
                                      "forget","auto-on","auto-off"};
    int in[2]={-1,-1},out[2]={-1,-1};
    char input[196];
    size_t length=0;
    if (c->pid || !hw_build() || !wifi_allowed(s,action,n) ||
        access("/usr/sbin/mayos-wifi",X_OK) || access("/usr/bin/sudo",X_OK) ||
        !hw_pipe(in) || !hw_pipe(out) || fcntl(out[0],F_SETFL,O_NONBLOCK)<0) goto fail;
    if (action>=WF_CONNECT) {
        memcpy(input,n->id,64);
        input[64]='\n'; length=65;
        if (action==WF_CONNECT) {
            if (!wifi_password(n,secret)) goto fail;
            const char digits[]="0123456789abcdef";
            for (int i=0;secret[i];i++) {
                unsigned char b=(unsigned char)secret[i];
                input[length++]=digits[b>>4]; input[length++]=digits[b&15];
            }
            input[length++]='\n';
        }
    }
    /* Prefill less than PIPE_BUF and wipe both buffers before fork. */
    if (length && write(in[1],input,length)!=(ssize_t)length) goto fail;
    hw_wipe(secret,65);
    hw_wipe(input,sizeof(input));
    close(in[1]); in[1]=-1;
    pid_t pid=fork();
    if (pid<0) goto fail;
    if (!pid) {
        int sink=open("/dev/null",O_WRONLY);
        if (sink<0 || dup2(sink,STDERR_FILENO)<0 || dup2(in[0],STDIN_FILENO)<0 ||
            dup2(out[1],STDOUT_FILENO)<0) _exit(126);
        close(sink);
        char *args[]={"sudo","-n","--","/usr/sbin/mayos-wifi",(char *)verbs[action],NULL};
        execv("/usr/bin/sudo",args);
        _exit(127);
    }
    close(in[0]); close(out[1]);
    *c=(WifiClient){.pid=pid,.fd=out[0],.action=action};
    return 1;
fail:
    hw_wipe(secret,65);
    hw_wipe(input,sizeof(input));
    if (in[0]>=0) close(in[0]);
    if (in[1]>=0) close(in[1]);
    if (out[0]>=0) { close(out[0]); close(out[1]); }
    return 0;
}
/* Return 0 pending, 1 valid terminal record, -1 explicit or transport error. */
static int wifi_poll(WifiClient *c) {
    if (!c->pid) return 0;
    char bytes[4096];
    if (c->fd>=0) {
        ssize_t n=read(c->fd,bytes,sizeof(bytes));
        if (n<0 && (errno==EAGAIN || errno==EINTR)) return 0;
        if (n>0) {
            for (ssize_t i=0;i<n;i++) {
                if (++c->total>24000) { c->bad=1; break; }
                if (bytes[i]=='\n') {
                    c->line[c->used]=0;
                    if (!wifi_parse(c,c->line)) c->bad=1;
                    c->used=0;
                } else if (bytes[i]<' ' || bytes[i]>'~' || c->used>=sizeof(c->line)-1) c->bad=1;
                else c->line[c->used++]=bytes[i];
            }
            return 0;
        }
        if (n<0 || c->used) c->bad=1;
        close(c->fd); c->fd=-1;
    }
    int status=0;
    pid_t done=waitpid(c->pid,&status,WNOHANG);
    if (!done || (done<0 && errno==EINTR)) return 0;
    c->pid=0;
    if (done<0 || !WIFEXITED(status) || c->bad) strcpy(c->error,"protocol");
    else if (!c->state_seen && !c->error[0]) strcpy(c->error,"service");
    else if (!WEXITSTATUS(status) && c->next.state && !strcmp(c->error,"none")) return 1;
    else if (!WEXITSTATUS(status) || c->next.state || !c->error[0] || !strcmp(c->error,"none"))
        strcpy(c->error,"protocol");
    return -1;
}
#endif
