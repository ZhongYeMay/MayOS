#ifndef MAYOS_LINUX_PTY_H
#define MAYOS_LINUX_PTY_H

#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

/* Linux64 installed GUI only. Owned by one event-loop thread; do not copy.
 * Keep pumping while pid > 0, even when a window has been hidden/closed. */
#define MAY_LINUX_PTY_QUEUE 4096u
typedef struct {
    int fd, status, exited;
    pid_t pid;
    uint64_t drain_deadline_ms, close_started_ms;
    unsigned close_signal;
    size_t queue_pos, queue_len;
    unsigned char queue[MAY_LINUX_PTY_QUEUE];
} MayLinuxPty;
#define MAY_LINUX_PTY_INIT { .fd = -1 }
typedef void (*MayLinuxPtyOutput)(void *, const unsigned char *, size_t);

int may_linux_pty_start(MayLinuxPty *, unsigned rows, unsigned cols);
size_t may_linux_pty_send(MayLinuxPty *, const void *, size_t);
void may_linux_pty_pump(MayLinuxPty *, MayLinuxPtyOutput, void *);
int may_linux_pty_resize(MayLinuxPty *, unsigned rows, unsigned cols);
void may_linux_pty_close(MayLinuxPty *);
#endif
