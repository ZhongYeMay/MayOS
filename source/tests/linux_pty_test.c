#define _GNU_SOURCE
#include "linux_pty.h"
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <pwd.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static char transcript[32768];
static size_t length;
static void collect(void *opaque, const unsigned char *bytes, size_t n) {
    (void)opaque;
    assert(n < sizeof transcript - length);
    memcpy(transcript + length, bytes, n);
    length += n;
    transcript[length] = '\0';
}
static void advance(MayLinuxPty *pty, unsigned ticks) {
    const struct timespec delay = { .tv_nsec = 10000000 };
    for (unsigned i = 0; i < ticks; ++i) {
        may_linux_pty_pump(pty, collect, NULL);
        (void)nanosleep(&delay, NULL);
    }
}
static void need(MayLinuxPty *pty, const char *word) {
    for (unsigned i = 0; i < 400; ++i) {
        if (strstr(transcript, word)) return;
        advance(pty, 1);
    }
    fprintf(stderr, "Did not see %s, fd=%d pid=%d status=%d, transcript:\n%s\n", word,
            pty->fd, (int)pty->pid, pty->status, transcript);
    assert(0);
}
static void input(MayLinuxPty *pty, const char *line) {
    size_t n = strlen(line);
    assert(may_linux_pty_send(pty, line, n) == n);
}
static void await_exit(MayLinuxPty *pty) {
    for (unsigned i = 0; i < 400 && (pty->pid > 0 || pty->fd >= 0); ++i) advance(pty, 1);
    assert(!pty->pid && pty->fd < 0 && pty->exited);
}

int main(void) {
    MayLinuxPty pty = MAY_LINUX_PTY_INIT;
    if (!getuid() || !getgid()) {
        assert(may_linux_pty_start(&pty, 24, 80) < 0 && errno == EPERM);
        puts("PASS: cannot create root PTY");
        return 0;
    }
    assert(may_linux_pty_start(&pty, 0, 80) < 0 && errno == EINVAL);
    int null = open("/dev/null", O_RDONLY);
    assert(null >= 0);
    int high = fcntl(null, F_DUPFD, 173);
    assert(high >= 173);
    assert(may_linux_pty_start(&pty, 19, 67) == 0);
    assert((fcntl(pty.fd,F_GETFD) & FD_CLOEXEC) != 0);
    assert(may_linux_pty_start(&pty, 20, 68) < 0 && errno == EBUSY);
    need(&pty, "mayos$ ");
    char cmd[700], expected[700];
    snprintf(cmd, sizeof cmd,
        "printf 'PTY_UID=%%s\\n' \"$(id -u)\"; "
        "printf 'PTY_NNP=%%s\\n' \"$(awk '/^NoNewPrivs:/{print $2}' /proc/$$/status)\"; "
        "printf 'PTY_CWD=%%s\\n' \"$PWD\"; "
        "if ! test -e /proc/$$/fd/%d; then printf 'PTY_FD=%%s\\n' closed; fi; "
        "printf 'PTY_TERM=%%s\\n' \"$TERM\"; printf 'INITIAL=%%s\\n' \"$(stty size)\"\n", high);
    input(&pty, cmd);
    snprintf(expected, sizeof expected, "PTY_UID=%u\r\n", (unsigned)getuid());
    need(&pty, expected);
    need(&pty, "PTY_NNP=1\r\n");
    struct passwd *pw = getpwuid(getuid());
    assert(pw && pw->pw_dir[0] == '/');
    snprintf(expected, sizeof expected, "PTY_CWD=%s\r\n", pw->pw_dir);
    need(&pty, expected);
    need(&pty, "PTY_FD=closed\r\n");
    need(&pty, "PTY_TERM=dumb\r\n");
    need(&pty, "INITIAL=19 67\r\n");
    assert(may_linux_pty_resize(&pty, 31, 113) == 0);
    input(&pty, "printf 'RESIZED=%s\\n' \"$(stty size)\"\n");
    need(&pty, "RESIZED=31 113\r\n");
    input(&pty, "python3 -c 'import signal,sys; signal.signal(signal.SIGWINCH,lambda s,f:(print(\"WINCH=%s\"%\"yes\",flush=True),sys.exit(0))); print(\"WAIT=%s\"%\"yes\",flush=True); signal.pause()'\n");
    need(&pty, "WAIT=yes\r\n");
    assert(may_linux_pty_resize(&pty, 33, 116) == 0);
    need(&pty, "WINCH=yes\r\n");
    input(&pty, "/bin/sh -c 'printf \"ACTIVE=%s\\n\" yes; exec sleep 20'\n");
    need(&pty, "ACTIVE=yes\r\n");
    advance(&pty, 15);
    input(&pty, "\003");
    advance(&pty, 20);
    input(&pty, "printf 'INTERRUPTED=%s\\n' \"$?\"\n");
    need(&pty, "INTERRUPTED=130\r\n");
    input(&pty, "exit 17\n");
    await_exit(&pty);
    assert(WIFEXITED(pty.status) && WEXITSTATUS(pty.status) == 17);

    length = 0;
    transcript[0] = '\0';
    assert(may_linux_pty_start(&pty, 24, 80) == 0);
    need(&pty, "mayos$ ");
    input(&pty, "trap '' HUP TERM; printf 'HANGUP_TEST=%s\\n' ready; while :; do sleep .1; done\n");
    need(&pty, "HANGUP_TEST=ready\r\n");
    advance(&pty, 10);
    may_linux_pty_close(&pty);
    await_exit(&pty);
    assert(WIFSIGNALED(pty.status) && WTERMSIG(pty.status) == SIGKILL);
    close(high);
    close(null);
    puts("PASS: real interactive Bash on PTY, unprivileged UID and NoNewPrivs, no leaked FD, passwd home, dumb TERM, resize, terminal Ctrl-C, exit code and bounded asynchronous shutdown");
    return 0;
}
