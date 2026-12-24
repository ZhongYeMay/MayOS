#define _GNU_SOURCE
#include "linux_pty.h"
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pwd.h>
#include <stdio.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

static uint64_t now_ms(void) {
    struct timespec stamp;
    if (clock_gettime(CLOCK_MONOTONIC, &stamp) < 0) return 1;
    return (uint64_t)stamp.tv_sec * 1000 + (uint64_t)stamp.tv_nsec / 1000000 + 1;
}

static int geometry(unsigned rows, unsigned cols, struct winsize *ws) {
    if (!rows || !cols || rows > USHRT_MAX || cols > USHRT_MAX) {
        errno = EINVAL;
        return -1;
    }
    *ws = (struct winsize){.ws_row = (unsigned short)rows, .ws_col = (unsigned short)cols};
    return 0;
}

static int preserve_env(const char *s) {
    static const char *const omitted[] = {
        "TERM=", "TERMCAP=", "TERMINFO=", "TERMINFO_DIRS=", "PS1=", "PS2=",
        "PROMPT_COMMAND=", "BASH_ENV=", "ENV=", "BASH_FUNC_", "SHELLOPTS=",
        "BASHOPTS=", "PATH=", "HOME=", "HISTFILE="
    };
    for (size_t i = 0; i < sizeof omitted / sizeof *omitted; ++i)
        if (!strncmp(s, omitted[i], strlen(omitted[i]))) return 0;
    return 1;
}

static char **shell_env(char *home) {
    size_t count = 0, n = 0;
    while (environ[count]) ++count;
    if (count >= (SIZE_MAX / sizeof(char *)) - 8) { errno = ENOMEM; return NULL; }
    char **env = calloc(count + 8, sizeof *env);
    if (!env) return NULL;
    for (size_t i = 0; i < count; ++i)
        if (preserve_env(environ[i])) env[n++] = environ[i];
    env[n++] = "TERM=dumb";
    env[n++] = "PS1=mayos$ ";
    env[n++] = "PS2=> ";
    env[n++] = "PATH=/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin";
    env[n++] = "HISTFILE=/dev/null";
    env[n++] = home;
    return env;
}

/* Best-effort, async-signal-safe diagnostic after a failed execve. Bound
 * interrupted retries as well as partial writes so the child still exits. */
static void child_exec_error(void) {
    static const char msg[] = "MayOS: cannot execute /bin/bash\r\n";
    size_t sent = 0;
    unsigned interrupted = 0;
    while (sent < sizeof(msg) - 1) {
        ssize_t n = write(STDERR_FILENO, msg + sent, sizeof(msg) - 1 - sent);
        if (n > 0) sent += (size_t)n;
        else if (n < 0 && errno == EINTR && interrupted++ < 4) continue;
        else break;
    }
}

static void child_enter(int slave, const struct winsize *ws, long fd_limit, char **env, const char *home) {
    /* After fork, only syscall-style operations: the GUI can have GIO threads. */
    struct sigaction action = {.sa_handler = SIG_DFL};
    sigset_t empty;
    sigemptyset(&empty);
    sigemptyset(&action.sa_mask);
    const int signals[] = {SIGHUP, SIGINT, SIGQUIT, SIGPIPE, SIGTERM, SIGCHLD,
                           SIGTSTP, SIGTTIN, SIGTTOU, SIGWINCH};
    for (size_t i = 0; i < sizeof signals / sizeof *signals; ++i)
        if (sigaction(signals[i], &action, NULL) < 0) _exit(126);
    if (sigprocmask(SIG_SETMASK, &empty, NULL) < 0 ||
        prctl(PR_SET_NO_NEW_PRIVS, 1L, 0L, 0L, 0L) < 0 ||
        (chdir(home) < 0 && chdir("/") < 0) ||
        setsid() < 0 || ioctl(slave, TIOCSCTTY, 0) < 0 ||
        tcsetpgrp(slave, getpgrp()) < 0 || ioctl(slave, TIOCSWINSZ, ws) < 0 ||
        dup2(slave, STDIN_FILENO) < 0 || dup2(slave, STDOUT_FILENO) < 0 ||
        dup2(slave, STDERR_FILENO) < 0)
        _exit(126);
    /* No privileged descriptors, X11/DBus sockets or other host handles. */
#ifdef SYS_close_range
    if (syscall(SYS_close_range, 3u, UINT_MAX, 0u) < 0)
#endif
        for (long fd = 3; fd < fd_limit; ++fd) close((int)fd);
    char *const argv[] = {"/bin/bash", "--noprofile", "--norc", "--noediting", "-i", NULL};
    execve(argv[0], argv, env);
    child_exec_error();
    _exit(127);
}

int may_linux_pty_start(MayLinuxPty *p, unsigned rows, unsigned cols) {
    struct winsize ws;
    if (!p) { errno = EINVAL; return -1; }
    if (getuid() == 0 || geteuid() == 0 || getuid() != geteuid() ||
        getgid() == 0 || getegid() == 0 || getgid() != getegid()) {
        errno = EPERM;
        return -1;
    }
    if (p->pid > 0 || p->fd >= 0) { errno = EBUSY; return -1; }
    if (geometry(rows, cols, &ws) < 0) return -1;
    if (access("/bin/bash", X_OK) < 0) return -1;
    struct passwd *pw = getpwuid(getuid());
    const char *home = pw && pw->pw_dir && pw->pw_dir[0] == '/' ? pw->pw_dir : "/";
    char *home_env = NULL;
    if (asprintf(&home_env, "HOME=%s", home) < 0) return -1;
    char **env = shell_env(home_env);
    if (!env) { free(home_env); return -1; }
    long fd_limit = sysconf(_SC_OPEN_MAX);
    if (fd_limit < 0 || fd_limit > INT_MAX) fd_limit = 1048576;
    int slave = -1;
    int master = posix_openpt(O_RDWR | O_NOCTTY | O_CLOEXEC | O_NONBLOCK);
    if (master < 0 || grantpt(master) < 0 || unlockpt(master) < 0) goto error;
    char name[128];
    int err = ptsname_r(master, name, sizeof name);
    if (err) { errno = err; goto error; }
    slave = open(name, O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (slave < 0) goto error;
    if (slave < 3) {
        int old = slave;
        slave = fcntl(old, F_DUPFD_CLOEXEC, 3);
        int saved = errno;
        close(old);
        errno = saved;
        if (slave < 0) goto error;
    }
    /* Use cooked PTY semantics: line editing, echo, signal chars and EOF. */
    struct termios cfg;
    if (tcgetattr(slave, &cfg) < 0) goto error;
    cfg.c_lflag |= ICANON | ISIG | ECHO | ECHOE | ECHOK;
    cfg.c_iflag |= ICRNL;
#ifdef IUTF8
    cfg.c_iflag |= IUTF8;
#endif
    cfg.c_oflag |= OPOST | ONLCR;
    cfg.c_cc[VINTR] = 3;
    cfg.c_cc[VERASE] = 127;
    cfg.c_cc[VEOF] = 4;
    if (tcsetattr(slave, TCSANOW, &cfg) < 0 || ioctl(slave, TIOCSWINSZ, &ws) < 0)
        goto error;
    pid_t child = fork();
    if (child < 0) goto error;
    if (child == 0) child_enter(slave, &ws, fd_limit, env, home_env + 5);
    close(slave);
    free(env);
    free(home_env);
    *p = (MayLinuxPty)MAY_LINUX_PTY_INIT;
    p->fd = master;
    p->pid = child;
    return 0;
error:
    err = errno;
    if (slave >= 0) close(slave);
    if (master >= 0) close(master);
    free(env);
    free(home_env);
    errno = err;
    return -1;
}

size_t may_linux_pty_send(MayLinuxPty *p, const void *data, size_t n) {
    if (!p || !data || p->fd < 0 || p->exited || p->close_started_ms) return 0;
    size_t room = sizeof p->queue - p->queue_len;
    if (n > room) n = room;
    if (p->queue_pos + p->queue_len + n > sizeof p->queue) {
        memmove(p->queue, p->queue + p->queue_pos, p->queue_len);
        p->queue_pos = 0;
    }
    memcpy(p->queue + p->queue_pos + p->queue_len, data, n);
    p->queue_len += n;
    return n;
}

static void close_master(MayLinuxPty *p) {
    if (p->fd >= 0) close(p->fd);
    p->fd = -1;
    p->queue_pos = p->queue_len = 0;
}

void may_linux_pty_pump(MayLinuxPty *p, MayLinuxPtyOutput output, void *ctx) {
    if (!p) return;
    unsigned char buf[2048];
    if (p->fd >= 0) {
        /* Each tick is bounded, including streams that never stop writing. */
        for (unsigned i = 0; i < 16; ++i) {
            ssize_t n = read(p->fd, buf, sizeof buf);
            if (n > 0) {
                if (output) output(ctx, buf, (size_t)n);
            } else if (n == 0 || (errno != EINTR && errno != EAGAIN && errno != EWOULDBLOCK)) {
                /* Linux PTYs generally report slave closure as EIO. */
                close_master(p);
                break;
            } else if (errno != EINTR) break;
        }
    }
    if (p->fd >= 0 && p->queue_len && !p->exited) {
        ssize_t n = write(p->fd, p->queue + p->queue_pos, p->queue_len);
        if (n > 0) {
            p->queue_pos += (size_t)n;
            p->queue_len -= (size_t)n;
            if (!p->queue_len) p->queue_pos = 0;
        } else if (n < 0 && errno != EINTR && errno != EAGAIN && errno != EWOULDBLOCK)
            close_master(p);
    }
    uint64_t now = now_ms();
    if (p->pid > 0) {
        int status;
        pid_t got = waitpid(p->pid, &status, WNOHANG);
        if (got == p->pid || (got < 0 && errno == ECHILD)) {
            p->pid = 0;
            p->status = got > 0 ? status : -1;
            p->exited = 1;
            p->drain_deadline_ms = now + 250;
        } else if (p->close_started_ms && now >= p->close_started_ms) {
            uint64_t elapsed = now - p->close_started_ms;
            if (elapsed >= 1500 && p->close_signal < 2) {
                (void)kill(p->pid, SIGKILL);
                p->close_signal = 2;
            } else if (elapsed >= 500 && !p->close_signal) {
                (void)kill(p->pid, SIGTERM);
                p->close_signal = 1;
            }
        }
    }
    if (p->exited && now >= p->drain_deadline_ms) close_master(p);
}

int may_linux_pty_resize(MayLinuxPty *p, unsigned rows, unsigned cols) {
    struct winsize ws;
    if (!p || p->fd < 0) { errno = EBADF; return -1; }
    if (geometry(rows, cols, &ws) < 0) return -1;
    /* The driver sends SIGWINCH to the actual foreground process group. */
    return ioctl(p->fd, TIOCSWINSZ, &ws);
}

void may_linux_pty_close(MayLinuxPty *p) {
    if (!p) return;
    close_master(p); /* Kernel sends hangup to the PTY's foreground group. */
    if (p->pid > 0 && !p->close_started_ms) {
        p->close_started_ms = now_ms();
        (void)kill(p->pid, SIGHUP);
    }
}
