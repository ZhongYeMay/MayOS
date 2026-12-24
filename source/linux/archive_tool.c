#define _GNU_SOURCE
#include "archive_tool.h"

#include <archive.h>
#include <archive_entry.h>
#include <errno.h>
#include <fcntl.h>
#include <ftw.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define ENTRY_LIMIT 4096
#define BYTE_LIMIT (UINT64_C(1024) * 1024 * 1024)

static int errorf(char *error, const char *format, ...) {
    va_list args;
    va_start(args, format);
    vsnprintf(error, MAY_ARCHIVE_ERROR, format, args);
    va_end(args);
    return 0;
}

static const char *archive_reason(struct archive *archive) {
    const char *reason = archive_error_string(archive);
    return reason ? reason : "Unsupported or damaged archive";
}

static int entry_path(const char *name, char path[MAY_ARCHIVE_PATH]) {
    if (!name || !*name || *name == '/' || strlen(name) >= MAY_ARCHIVE_PATH ||
        strchr(name, '\\')) return 0;
    size_t used = 0;
    while (*name) {
        const char *slash = strchr(name, '/');
        size_t len = slash ? (size_t)(slash - name) : strlen(name);
        if (!len || len > 255) return 0;
        if (len == 2 && !memcmp(name, "..", 2)) return 0;
        if (!(len == 1 && name[0] == '.')) {
            if (used) path[used++] = '/';
            memcpy(path + used, name, len);
            used += len;
        }
        if (!slash) break;
        name = slash + 1;
    }
    path[used] = 0;
    return 1;
}

static int open_output(int root, char *name, int directory) {
    int current = dup(root);
    if (current < 0) return -1;
    for (;;) {
        char *slash = strchr(name, '/');
        if (slash) *slash = 0;
        int next;
        if (slash || directory) {
            if (mkdirat(current, name, 0700) && errno != EEXIST) next = -1;
            else next = openat(current, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        } else {
            next = openat(current, name, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
        }
        close(current);
        if (!slash || next < 0) return next;
        current = next;
        name = slash + 1;
    }
}

static int write_all(int fd, const char *data, size_t length) {
    while (length) {
        ssize_t written = write(fd, data, length);
        if (written < 0 && errno == EINTR) continue;
        if (written <= 0) return 0;
        data += written;
        length -= (size_t)written;
    }
    return 1;
}

static int copy_entry(struct archive *archive, int fd, uint64_t *total, char *error) {
    char buffer[32768];
    la_ssize_t n;
    while ((n = archive_read_data(archive, buffer, sizeof(buffer))) > 0) {
        if ((uint64_t)n > BYTE_LIMIT - *total) return errorf(error, "Unpacked size limit exceeded");
        *total += (uint64_t)n;
        if (!write_all(fd, buffer, (size_t)n)) return errorf(error, "Write failed");
    }
    return n == 0 || errorf(error, "%s", archive_reason(archive));
}

static int process(const char *path, int root, MayArchiveRow row, void *context, char *error) {
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode)) {
        if (fd >= 0) close(fd);
        return errorf(error, "Choose a regular archive file");
    }
    struct archive *archive = archive_read_new();
    if (!archive) {
        close(fd);
        return errorf(error, "Not enough memory");
    }
    archive_read_support_filter_gzip(archive);
    archive_read_support_format_zip(archive);
    archive_read_support_format_7zip(archive);
    archive_read_support_format_tar(archive);
    int code = archive_read_open_fd(archive, fd, 32768);
    int ok = code == ARCHIVE_OK;
    if (!ok) errorf(error, "%s", archive_reason(archive));
    unsigned count = 0;
    uint64_t total = 0;
    struct archive_entry *entry;
    while (ok && (code = archive_read_next_header(archive, &entry)) == ARCHIVE_OK) {
        if (++count > ENTRY_LIMIT) {
            ok = errorf(error, "Archive has more than %d entries", ENTRY_LIMIT);
            break;
        }
        const char *name = archive_entry_pathname(entry);
        if (root < 0) {
            row(name ? name : "?", archive_entry_size(entry), context);
            continue;
        }
        char safe[MAY_ARCHIVE_PATH];
        int directory = archive_entry_filetype(entry) == AE_IFDIR;
        if (!entry_path(name, safe) || archive_entry_hardlink(entry) ||
            archive_entry_symlink(entry) || (!directory && archive_entry_filetype(entry) != AE_IFREG)) {
            ok = errorf(error, "Archive contains an unsafe path, link or special file");
            break;
        }
        if (!*safe && directory) continue;
        if (!*safe || (!directory && archive_entry_size(entry) > (int64_t)(BYTE_LIMIT - total))) {
            ok = errorf(error, "Invalid entry or unpacked size limit exceeded");
            break;
        }
        int output = open_output(root, safe, directory);
        if (output < 0) {
            ok = errorf(error, "Conflicting entry or output write failed");
            break;
        }
        if (!directory) ok = copy_entry(archive, output, &total, error);
        if (close(output) && ok) ok = errorf(error, "Could not close output file");
    }
    if (ok && code != ARCHIVE_EOF) ok = errorf(error, "%s", archive_reason(archive));
    archive_read_free(archive);
    close(fd);
    return ok;
}

int may_archive_list(const char *path, MayArchiveRow row, void *context, char *error) {
    return process(path, -1, row, context, error);
}

static int cleanup(const char *path, const struct stat *st, int flag, struct FTW *walk) {
    (void)st;
    (void)flag;
    (void)walk;
    return remove(path);
}

static int temporary_path(const char *destination, char temporary[MAY_ARCHIVE_PATH]) {
    size_t length = strlen(destination);
    if (!length || destination[length - 1] == '/') return 0;
    const char *slash = strrchr(destination, '/');
    int prefix = slash ? (int)(slash - destination + 1) : 0;
    if (prefix >= MAY_ARCHIVE_PATH - 32) return 0;
    snprintf(temporary, MAY_ARCHIVE_PATH, "%.*s.mayos-archive-XXXXXX", prefix, destination);
    return 1;
}

int may_archive_extract(const char *path, const char *destination, char *error) {
    char temporary[MAY_ARCHIVE_PATH];
    if (!temporary_path(destination, temporary) || !mkdtemp(temporary))
        return errorf(error, "Choose a new output folder in a writable directory");
    int fd = open(temporary, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    int ok = fd < 0 ? errorf(error, "Cannot open output folder") : process(path, fd, NULL, NULL, error);
    if (fd >= 0) close(fd);
    if (ok && !renameat2(AT_FDCWD, temporary, AT_FDCWD, destination, RENAME_NOREPLACE)) return 1;
    if (ok) errorf(error, "Output folder exists or could not be published");
    nftw(temporary, cleanup, 16, FTW_DEPTH | FTW_PHYS);
    return 0;
}

static int add_file(struct archive *archive, const char *path, const char *name,
                    uint64_t *total, char *error) {
    struct stat st;
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size < 0 ||
        (uint64_t)st.st_size > BYTE_LIMIT - *total) {
        if (fd >= 0) close(fd);
        return errorf(error, "Choose regular files within the 1 GiB limit");
    }
    *total += (uint64_t)st.st_size;
    struct archive_entry *entry = archive_entry_new();
    if (!entry) {
        close(fd);
        return errorf(error, "Not enough memory");
    }
    archive_entry_set_pathname(entry, name);
    archive_entry_set_size(entry, st.st_size);
    archive_entry_set_filetype(entry, AE_IFREG);
    archive_entry_set_perm(entry, 0644);
    int ok = archive_write_header(archive, entry) == ARCHIVE_OK;
    archive_entry_free(entry);
    char buffer[32768];
    for (off_t remaining = st.st_size; ok && remaining > 0;) {
        size_t limit = remaining < (off_t)sizeof(buffer) ? (size_t)remaining : sizeof(buffer);
        ssize_t n = read(fd, buffer, limit);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0 || archive_write_data(archive, buffer, (size_t)n) != n) ok = 0;
        else remaining -= n;
    }
    close(fd);
    return ok || errorf(error, "Could not read input or write ZIP");
}

int may_archive_zip(const char *destination, int count, const char *const *paths, char *error) {
    if (count < 1 || count > ENTRY_LIMIT) return errorf(error, "Choose 1 to %d files", ENTRY_LIMIT);
    char temporary[MAY_ARCHIVE_PATH];
    if (!temporary_path(destination, temporary)) return errorf(error, "Choose a ZIP output file");
    int fd = mkstemp(temporary);
    if (fd < 0) return errorf(error, "Cannot create ZIP in the output directory");
    struct archive *archive = archive_write_new();
    int ok = archive && archive_write_set_format_zip(archive) == ARCHIVE_OK &&
             archive_write_open_fd(archive, fd) == ARCHIVE_OK;
    if (!ok) errorf(error, "Unable to initialize ZIP writer");
    uint64_t total = 0;
    for (int i = 0; ok && i < count; i++) {
        const char *name = strrchr(paths[i], '/');
        name = name ? name + 1 : paths[i];
        char safe[MAY_ARCHIVE_PATH];
        if (!entry_path(name, safe) || !*safe) {
            ok = errorf(error, "Invalid input file name");
            break;
        }
        for (int j = 0; j < i; j++) {
            const char *other = strrchr(paths[j], '/');
            if (!strcmp(name, other ? other + 1 : paths[j]))
                ok = errorf(error, "Input files have duplicate names");
        }
        if (ok) ok = add_file(archive, paths[i], name, &total, error);
    }
    if (archive && archive_write_free(archive) != ARCHIVE_OK && ok)
        ok = errorf(error, "Could not finalize ZIP");
    if (close(fd) && ok) ok = errorf(error, "Could not close ZIP");
    if (ok && !renameat2(AT_FDCWD, temporary, AT_FDCWD, destination, RENAME_NOREPLACE)) return 1;
    if (ok) errorf(error, "Output file already exists or could not be published");
    unlink(temporary);
    return 0;
}
