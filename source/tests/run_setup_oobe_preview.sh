#!/bin/sh
# Run in source with generated font, icons, task-installed.a and Linux headers.
set -eu
out=$(realpath -m "${1:?output directory}")
mkdir -p "$out"
cc -std=c11 -O2 -Wall -Wextra -Werror -fno-pie -no-pie -iquote kernel -Ibuild \
 -DMAYOS_MENU_SHAPE -DMAYOS_XRANDR -DMAYOS_PUBLIC_QA_NO_EASTER_ART \
 -DMAYOS_LINUX -DMAYOS_LINUX_TASK_MANAGER -DMAYOS_INSTALLED_X11 \
 tests/classic_framebuffer_backend.c linux/installed/linux_pty.c linux/calculator.c \
 kernel/fs.c linux/profile_persist.c kernel/cursor.c tests/setup_oobe_preview.c \
 build/linux/task-installed.a -l:libX11.so.6 -l:libXext.so.6 -l:libXrandr.so.2 \
 -o "$out/oobe-native-review"
profile=$(mktemp -d "$out/profile.XXXXXXXX")
umask 077
printf 'MayOS-Profile-v1\n' > "$profile/.mayos-profile-enabled"
export MAYOS_PROFILE_DIR="$profile" HOME="$profile"
cd "$out"
./oobe-native-review
