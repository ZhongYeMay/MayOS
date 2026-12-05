#ifndef MAYOS_ARCHIVE_TOOL_H
#define MAYOS_ARCHIVE_TOOL_H

#include <stddef.h>
#include <stdint.h>

enum { MAY_ARCHIVE_PATH = 4096, MAY_ARCHIVE_ERROR = 256 };
typedef void (*MayArchiveRow)(const char *name, int64_t size, void *context);
int may_archive_list(const char *path, MayArchiveRow row, void *context, char *error);
int may_archive_extract(const char *path, const char *destination, char *error);
int may_archive_zip(const char *destination, int count, const char *const *paths, char *error);

#endif
