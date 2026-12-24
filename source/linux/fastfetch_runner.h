#ifndef MAYOS_FASTFETCH_RUNNER_H
#define MAYOS_FASTFETCH_RUNNER_H
/* Optional, distro-provided Fastfetch. No shell, PATH search, user config,
 * hardware identifiers, or unbounded terminal reads. Linux userspace only. */
#include <elf.h>

#define MAYFF_MAX_OUTPUT 1536
#define MAYFF_BUDGET_MS 1600
static pid_t mayff_reap_pid;

static void mayff_reap(void) {
    if (mayff_reap_pid <= 0) return;
    pid_t p = waitpid(mayff_reap_pid, NULL, WNOHANG);
    if (p == mayff_reap_pid || (p < 0 && errno != EINTR))
        mayff_reap_pid = 0;
}

static int mayff_output_valid(const char *text, size_t size) {
    static const char *const tags[] = {"OS: ", "Kernel: ", "CPU: ", "Memory: ", "Uptime: "};
    unsigned seen = 0;
    size_t i = 0;
    if (!text || !size || size >= MAYFF_MAX_OUTPUT) return 0;
    while (i < size) {
        size_t start = i;
        while (i < size && text[i] != '\n') {
            const unsigned char c = (unsigned char)text[i++];
            if (c < 32 || c > 126) return 0;
        }
        if (i == start || i - start > 256) return 0;
        int match = 0;
        for (unsigned j = 0; j < sizeof(tags) / sizeof(tags[0]); j++) {
            size_t n = strlen(tags[j]);
            if (i - start > n && !memcmp(text + start, tags[j], n)) {
                if (seen & (1u << j) || text[start + n] == ' ') return 0;
                seen |= 1u << j;
                match = 1;
                break;
            }
        }
        if (!match) return 0;
        if (i < size) i++;
    }
    return seen == (1u << (sizeof(tags) / sizeof(tags[0]))) - 1u;
}

static int mayff_program_ok(int fd) {
    struct stat s;
    unsigned char h[20];
    return fd > STDERR_FILENO && !fstat(fd, &s) && S_ISREG(s.st_mode) &&
           s.st_uid == 0 && !(s.st_mode & (S_ISUID | S_ISGID | 0022)) &&
           (s.st_mode & 0111) && pread(fd, h, sizeof(h), 0) == (ssize_t)sizeof(h) &&
           !memcmp(h, ELFMAG, SELFMAG) && h[EI_CLASS] == ELFCLASS64 &&
           h[EI_DATA] == ELFDATA2LSB && h[EI_VERSION] == EV_CURRENT &&
           (h[16] == ET_EXEC || h[16] == ET_DYN) && !h[17] &&
           h[18] == EM_X86_64 && !h[19];
}

static int64_t mayff_now_ms(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now)) return -1;
    return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static int mayff_collect(int fd, pid_t child, char *out, size_t cap, int budget_ms) {
    int64_t start = mayff_now_ms();
    size_t used = 0;
    int eof = 0, reaped = 0, status = 0;
    /* Caller owns fd and supplies a real child. Closing input/output in the
     * child ensures stdin cannot suspend the desktop while asking a question. */
    while (start >= 0) {
        int64_t now = mayff_now_ms();
        if (now < start || now - start >= budget_ms) break;
        if (eof && reaped) {
            if (WIFEXITED(status) && WEXITSTATUS(status) == 0 &&
                mayff_output_valid(out, used)) {
                out[used] = 0;
                return 1;
            }
            break;
        }
        if (!reaped) {
            pid_t got = waitpid(child, &status, WNOHANG);
            if (got == child) reaped = 1;
            else if (got < 0 && errno != EINTR) {
                reaped = 1;
                break;
            }
        }
        if (eof) {
            if (!reaped) poll(NULL, 0, 8);
            continue;
        }
        struct pollfd watched = {.fd = fd, .events = POLLIN};
        int rc = poll(&watched, 1, (int)(budget_ms - (now - start)));
        if (rc < 0 && errno == EINTR) continue;
        if (rc <= 0 || !(watched.revents & (POLLIN | POLLHUP))) break;
        unsigned char part[256];
        ssize_t n = read(fd, part, sizeof(part));
        if (n < 0 && (errno == EINTR || errno == EAGAIN)) continue;
        if (n < 0 || (size_t)n >= cap - used) break;
        if (!n) { eof = 1; continue; }
        memcpy(out + used, part, (size_t)n);
        used += (size_t)n;
    }
    if (!reaped) {
        /* Wait only without blocking here; the desktop idle path reaps a
         * child which has not finished cleanup by the time we return. */
        if (child > 0) kill(child, SIGKILL);
        mayff_reap_pid = child;
        mayff_reap();
    }
    out[0] = 0;
    return 0;
}

static int mayff_capture(char *out, size_t capacity) {
    if (!out || !capacity) return 0;
    out[0] = 0;
    mayff_reap();
    if (mayff_reap_pid > 0 || capacity < 2) return 0;
    int exe = open("/usr/bin/fastfetch", O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (!mayff_program_ok(exe)) {
        if (exe >= 0) close(exe);
        return 0;
    }
    int nullfd = open("/dev/null", O_RDWR | O_CLOEXEC | O_NOCTTY);
    int channel[2] = {-1, -1};
    int found = 0;
    if (nullfd > STDERR_FILENO && !pipe2(channel, O_CLOEXEC | O_NONBLOCK) && channel[0] > STDERR_FILENO) {
        pid_t child = fork();
        if (child == 0) {
            char *const argv[] = {"fastfetch", "--config", "none", "--pipe", "--logo", "none",
                                  "--structure", "os:kernel:cpu:memory:uptime", NULL};
            char *const env[] = {"PATH=/usr/bin:/bin", "HOME=/nonexistent", "LC_ALL=C",
                                 "TERM=dumb", NULL};
#ifdef SYS_close_range
            /* CLOSE_RANGE_CLOEXEC, sparse high-fd-safe. Do not leak the native
             * desktop's X11, input devices, storage handles or private state. */
            if (dup2(nullfd, STDIN_FILENO) >= 0 &&
                dup2(channel[1], STDOUT_FILENO) >= 0 &&
                dup2(nullfd, STDERR_FILENO) >= 0 &&
                !syscall(SYS_close_range, 3u, ~0u, 1u << 2))
                fexecve(exe, argv, env);
#else
            (void)argv;
            (void)env;
#endif
            _exit(127);
        }
        close(channel[1]);
        channel[1] = -1;
        if (child > 0)
            found = mayff_collect(channel[0], child, out, capacity, MAYFF_BUDGET_MS);
    }
    if (channel[0] >= 0) close(channel[0]);
    if (channel[1] >= 0) close(channel[1]);
    if (nullfd >= 0) close(nullfd);
    close(exe);
    return found;
}
#endif
