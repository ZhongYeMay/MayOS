#!/bin/sh
# Build against wimlib 1.14.4 configured --disable-shared --enable-static
# --without-ntfs-3g --without-fuse, libfuse3-dev and libmd-dev.
set -eu
: "${WIMLIB_TREE:?path to unpacked and compiled wimlib required}"
SYSROOT=${DEV_PREFIX:-/usr}
test -f "$1/esd-map.h"
test ! -e "$1/mayos-esd"
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
gcc -static -Os -ffunction-sections -fdata-sections -fstack-protector-strong \
  -D_FORTIFY_SOURCE=2 -Wall -Wextra -Werror -Wl,--gc-sections,-z,noexecstack -s \
  -I"$1" -I"$WIMLIB_TREE/include" -I"$SYSROOT/include" "$here/esd-root.c" \
  "$WIMLIB_TREE/.libs/libwim.a" -L"$SYSROOT/lib/x86_64-linux-gnu" \
  -lfuse3 -lmd -lpthread -ldl -o "$1/mayos-esd"
