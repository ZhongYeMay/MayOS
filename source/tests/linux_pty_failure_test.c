#define _POSIX_C_SOURCE 200809L
#include "../linux/installed/linux_pty.h"
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <unistd.h>

/* Test-only denial of the master PTY, no changes to /dev/pts or the machine. */
static unsigned attempts;
int __wrap_posix_openpt(int flags) {
    (void)flags;
    ++attempts;
    errno = EACCES;
    return -1;
}

int main(void) {
    MayLinuxPty p = MAY_LINUX_PTY_INIT;
    assert(getuid() && getgid());
    assert(may_linux_pty_start(&p, 0, 80) < 0 && errno == EINVAL && attempts == 0);
    assert(may_linux_pty_start(&p, 24, 80) < 0 && errno == EACCES && attempts == 1);
    assert(p.fd == -1 && p.pid == 0 && !p.exited);
    assert(may_linux_pty_send(&p, "ignored", 7) == 0);
    may_linux_pty_pump(&p, NULL, NULL);
    may_linux_pty_close(&p);
    assert(p.fd == -1 && p.pid == 0);
    assert(may_linux_pty_start(&p, 17, 94) < 0 && errno == EACCES && attempts == 2);
    puts("PASS: invalid size and mocked permission-denied startup leave no FD or process");
}
