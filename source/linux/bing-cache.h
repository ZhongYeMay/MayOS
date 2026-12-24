/* Linux64 installed user's optional Bing cache. Integrity check, not a signature.
 * Parent uses a verified directory fd; no paths come from Bing metadata. */
#ifndef MAYOS_BING_CACHE_H
#define MAYOS_BING_CACHE_H
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include "../kernel/wallpaper.h"

#define MAY_BING_CACHE "bing-daily-v2.mwb"
#define MAY_BING_OPTIN "bing-daily.opt-in"
#define MAY_BING_LOCK "bing-daily.lock"
#define MAY_BING_CONSENT "MayOS Bing Daily enabled v1\n"
#define MAY_BING_MAGIC "MAYBING2"
enum { MAY_BING_HEAD=20 };

static inline int bing_user_dir(int fd) {
    struct stat st;
    return fd>=0 && geteuid()!=0 && getuid()==geteuid() && !fstat(fd,&st) &&
        S_ISDIR(st.st_mode) && st.st_uid==geteuid() && !(st.st_mode&0022);
}
static inline int bing_open_dir(const char *path) {
    if (!path || path[0]!='/' || strlen(path)>250) return -1;
    int fd=open(path,O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);
    if (bing_user_dir(fd)) return fd;
    if (fd>=0) close(fd);
    return -1;
}
static inline int bing_file(int fd,off_t size) {
    struct stat st;
    return fd>=0 && !fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_uid==geteuid() &&
        !(st.st_mode&0077) && st.st_nlink==1 && st.st_size==size;
}
static inline int bing_read(int fd,void *dst,size_t n) {
    unsigned char *p=dst;
    while (n) {
        ssize_t r=read(fd,p,n);
        if (r<0 && errno==EINTR) continue;
        if (r<=0) return 0;
        p+=r;n-=(size_t)r;
    }
    return 1;
}
static inline int bing_write(int fd,const void *src,size_t n) {
    const unsigned char *p=src;
    while (n) {
        ssize_t r=write(fd,p,n);
        if (r<0 && errno==EINTR) continue;
        if (r<=0) return 0;
        p+=r;n-=(size_t)r;
    }
    return 1;
}
static inline int bing_consent_read(int fd) {
    if (!bing_user_dir(fd)) return 0;
    int item=openat(fd,MAY_BING_OPTIN,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if (item<0) return 0;
    const char value[]=MAY_BING_CONSENT;
    char data[sizeof(value)-1];
    int ok=bing_file(item,sizeof(data)) && bing_read(item,data,sizeof(data)) &&
        !memcmp(data,value,sizeof(data));
    close(item);
    return ok;
}
static inline int bing_consent_allow(int fd) {
    if (!bing_user_dir(fd)) return 0;
    if (bing_consent_read(fd)) return 1;
    int item=openat(fd,MAY_BING_OPTIN,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW,0600);
    if (item<0) return 0;
    const char value[]=MAY_BING_CONSENT;
    int ok=bing_write(item,value,sizeof(value)-1) && fsync(item)==0;
    if (close(item)) ok=0;
    if (ok && fsync(fd)==0) return 1;
    unlinkat(fd,MAY_BING_OPTIN,0);
    return 0;
}
static inline int bing_consent_disable(int fd) {
    return bing_consent_read(fd) && !unlinkat(fd,MAY_BING_OPTIN,0) && !fsync(fd);
}
static inline int bing_valid_date(const char *date) {
    if (!wallpaper_date_valid(date)) return 0;
    unsigned y=(date[0]-'0')*1000u+(date[1]-'0')*100u+(date[2]-'0')*10u+date[3]-'0';
    unsigned m=(date[4]-'0')*10u+date[5]-'0',d=(date[6]-'0')*10u+date[7]-'0';
    static const unsigned char month[]={31,28,31,30,31,30,31,31,30,31,30,31};
    return y>=2000 && y<=2199 && m>=1 && m<=12 && d>=1 &&
        d<=month[m-1]+(unsigned)(m==2 && y%4==0 && (y%100!=0 || y%400==0));
}
static inline uint32_t bing_crc(const void *blob,size_t n) {
    const unsigned char *p=blob;
    uint32_t table[256];
    for (unsigned i=0;i<256;i++) {
        uint32_t c=i;
        for (unsigned b=0;b<8;b++) c=(c>>1)^((c&1u)?0xedb88320u:0u);
        table[i]=c;
    }
    uint32_t c=0xffffffffu;
    while (n--) c=table[(c^*p++)&255u]^(c>>8);
    return c^0xffffffffu;
}
static inline uint32_t bing_get_u32(const unsigned char *h) {
    return (uint32_t)h[0]|((uint32_t)h[1]<<8)|((uint32_t)h[2]<<16)|((uint32_t)h[3]<<24);
}
static inline int bing_cache_load(int dir,char date[9],void *work) {
    if (!bing_user_dir(dir) || !work) return 0;
    int fd=openat(dir,MAY_BING_CACHE,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if (fd<0) return 0;
    unsigned char h[MAY_BING_HEAD];
    int ok=bing_file(fd,MAY_BING_HEAD+MAY_WALLPAPER_IMAGE_BYTES) && bing_read(fd,h,sizeof(h)) &&
           !memcmp(h,MAY_BING_MAGIC,8) && bing_valid_date((const char *)h+8) &&
           bing_read(fd,work,MAY_WALLPAPER_IMAGE_BYTES) &&
           bing_crc(work,MAY_WALLPAPER_IMAGE_BYTES)==bing_get_u32(h+16);
    close(fd);
    if (ok) { memcpy(date,h+8,8);date[8]=0; }
    return ok;
}
/* 1: new complete image, 2: existing complete same/newer date, 0: no commit. */
static inline int bing_cache_publish(int dir,const char *date,const void *pixels,void *work) {
    if (!pixels || !work || pixels==work || !bing_user_dir(dir) || !bing_valid_date(date)) return 0;
    int lock=openat(dir,MAY_BING_LOCK,O_WRONLY|O_CREAT|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK,0600);
    if (!bing_file(lock,0) || flock(lock,LOCK_EX|LOCK_NB)) {
        if (lock>=0) close(lock);
        return 0;
    }
    char old[9];
    if (bing_cache_load(dir,old,work) && memcmp(old,date,8)>=0) { close(lock);return 2; }
    char proc[80];
    int length=snprintf(proc,sizeof(proc),"/proc/self/fd/%d/.bing-tmp.XXXXXX",dir);
    /* Controlled basename, anchored by the already-vetted local directory file descriptor. */
    if (length<0 || (size_t)length>=sizeof(proc)) { close(lock);return 0; }
    int fd=mkstemp(proc);
    if (fd<0) { close(lock);return 0; }
    const char *tmp=strrchr(proc,'/');
    unsigned char h[MAY_BING_HEAD];
    memcpy(h,MAY_BING_MAGIC,8);memcpy(h+8,date,8);
    uint32_t crc=bing_crc(pixels,MAY_WALLPAPER_IMAGE_BYTES);
    for (unsigned j=0;j<4;j++) h[16+j]=(unsigned char)(crc>>(8*j));
    int ok=tmp && bing_write(fd,h,sizeof(h)) && bing_write(fd,pixels,MAY_WALLPAPER_IMAGE_BYTES) && fsync(fd)==0;
    if (close(fd)) ok=0;
    if (ok) ok=!renameat(dir,tmp+1,dir,MAY_BING_CACHE);
    if (!ok && tmp) unlinkat(dir,tmp+1,0);
    if (ok) (void)fsync(dir);
    close(lock);
    return ok;
}
#endif
