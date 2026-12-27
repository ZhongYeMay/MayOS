#!/bin/sh
# Run in source after building the real installed desktop and its generated
# headers/task-installed.a. Scope is a private host component test, not an ISO.
set -eu
builddir=build/linux
out=$(realpath -m "${1:?proof output directory}")
mkdir -p "$out"
cc -std=c11 -O2 -Wall -Wextra -Werror -fno-pie -no-pie -iquote kernel -Ibuild \
   -DMAYOS_MENU_SHAPE -DMAYOS_XRANDR -DMAYOS_PUBLIC_QA_NO_EASTER_ART \
   -DMAYOS_LINUX -DMAYOS_LINUX_TASK_MANAGER -DMAYOS_INSTALLED_X11 \
   tests/classic_framebuffer_backend.c linux/installed/linux_pty.c linux/calculator.c \
   kernel/fs.c linux/profile_persist.c kernel/cursor.c tests/classic_framebuffer_test.c \
   "$builddir/task-installed.a" -l:libX11.so.6 -l:libXext.so.6 -l:libXrandr.so.2 \
   -o "$builddir/classic-framebuffer-test"
exe=$(realpath "$builddir/classic-framebuffer-test")
# Must never open an existing user profile for write.
profile=$(mktemp -d "$out/profile.XXXXXXXX")
umask 077
printf 'MayOS-Profile-v1\n' > "$profile/.mayos-profile-enabled"
export MAYOS_PROFILE_DIR="$profile" HOME="$profile"
cd "$out"
if [ -n "${MAYOS_CLASSIC_TEST_MIKU:-}" ]; then
    # Personal-use image is supplied separately (no artwork added to public sources).
    install -m 0600 "$MAYOS_CLASSIC_TEST_MIKU" "$profile/appearance-photo-7.mwb"
fi
"$exe" select selected.ppm
# Preserve an old malformed marker rather than rewriting/deleting it.
printf 'legacy marker; must stay untouched
' > "$profile/classic-windows.v1"
before=$(sha256sum "$profile/classic-windows.v1")
"$exe" anime unused.ppm
"$exe" restore unused.ppm
"$exe" default unused.ppm
test "$before" = "$(sha256sum "$profile/classic-windows.v1")"
