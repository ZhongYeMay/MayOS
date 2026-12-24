/* Installed desktop only. Keep logind's local-session, polkit and inhibitor checks.
 * No user-provided command, no authentication dialog, no authority escalation.
 * This is private to linux/desktop.c, which already defines _GNU_SOURCE. */
#ifndef MAYOS_INSTALLED_POWER_CLIENT_H
#define MAYOS_INSTALLED_POWER_CLIENT_H
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

static pid_t power_client_pid;
static int power_client_failed;

static void power_client_request(int restart) {
    if (power_client_pid > 0 || power_client_failed) return;
    if (!getuid() || getuid() != geteuid() || getgid() != getegid()) {
        power_client_failed = 1;
        return;
    }

    pid_t pid = fork();
    if (pid < 0) {
        power_client_failed = 1;
        return;
    }
    if (pid > 0) {
        power_client_pid = pid;
        return;
    }

    /* Only the chosen operation crosses the privilege boundary. Keep diagnostic
     * stderr, close even non-CLOEXEC descriptors (including X and update FDs). */
    char *const args[] = {
        "/usr/bin/busctl", "--system", "--timeout=5", "--allow-interactive-authorization=no",
        "call", "org.freedesktop.login1", "/org/freedesktop/login1",
        "org.freedesktop.login1.Manager", restart ? "Reboot" : "PowerOff", "b", "false", NULL
    };
    char *const env[] = {"PATH=/usr/bin:/bin", "LC_ALL=C", NULL};
    signal(SIGALRM, SIG_DFL);
    alarm(10);
    int fd = open("/dev/null", O_RDWR);
    if (fd < 0 || dup2(fd, STDIN_FILENO) < 0 || dup2(fd, STDOUT_FILENO) < 0 ||
        close_range(3, UINT_MAX, 0) < 0) _exit(126);
    execve(args[0], args, env);
    _exit(127);
}

/* Do not block the GUI event loop, and never reap unrelated processes.
 * 0 = idle/pending, 1 = accepted by logind (not proof of power-off), -1 = failure. */
int mayos_power_poll(void) {
    if (power_client_failed) {
        power_client_failed = 0;
        return -1;
    }
    if (power_client_pid <= 0) return 0;
    int status = 0;
    pid_t pid = waitpid(power_client_pid, &status, WNOHANG);
    if (pid == 0 || (pid < 0 && errno == EINTR)) return 0;
    power_client_pid = 0;
    return pid > 0 && WIFEXITED(status) && !WEXITSTATUS(status) ? 1 : -1;
}
#endif
