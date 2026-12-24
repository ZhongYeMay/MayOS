/* Shared native Hardware Preview helpers. No runtime test switches. */
#ifndef MAYOS_HARDWARE_HELPER_H
#define MAYOS_HARDWARE_HELPER_H
#include <fcntl.h>
#include <string.h>
#include <unistd.h>

static int hw_build(void) {
    static int cached=-1;
    if (cached>=0) return cached;
    char b[16];
    const char tag[]="hardware-v1\n";
    int fd=open("/etc/mayos/edition",O_RDONLY|O_CLOEXEC|O_NONBLOCK|O_NOFOLLOW);
    cached=fd>=0 && read(fd,b,sizeof(b))==(ssize_t)(sizeof(tag)-1) && !memcmp(b,tag,sizeof(tag)-1);
    if (fd>=0) close(fd);
    return cached;
}
static int hw_token(const char *s) {
    return strlen(s)==64 && strspn(s,"0123456789abcdef")==64;
}
static void hw_wipe(char *s, size_t size) {
    volatile char *p=s;
    while (size--) *p++=0;
}
static int hw_pipe(int pair[2]) {
    if (pipe(pair)<0) return 0;
    if (pair[0]>=3 && !fcntl(pair[0],F_SETFD,FD_CLOEXEC) &&
        !fcntl(pair[1],F_SETFD,FD_CLOEXEC)) return 1;
    close(pair[0]); close(pair[1]);
    pair[0]=pair[1]=-1;
    return 0;
}
#endif
