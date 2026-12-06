#!/usr/bin/env bash
set -euo pipefail
evidence=$(realpath "$1")
profile=$(mktemp -d)
export HOME="$profile"
export XDG_CONFIG_HOME="$profile/config"
export XDG_CURRENT_DESKTOP=MayOS
trap 'jobs -pr | xargs -r kill 2>/dev/null || true; rm -r -- "$profile"' EXIT
openbox --sm-disable >"$evidence/editor-openbox.log" 2>&1 &
for _ in $(seq 1 50); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q '(WINDOW)'; then break; fi
    sleep .1
done
sleep .3
build/linux/mayos-desktop-installed >"$evidence/editor-desktop.log" 2>&1 &
for _ in $(seq 1 100); do
    if grep -q 'MayOS: desktop ready' "$evidence/editor-desktop.log"; then break; fi
    sleep .1
done
grep -q 'MayOS: desktop ready' "$evidence/editor-desktop.log"
desk=$(xdotool search --onlyvisible --limit 1 --name '^MayOS Desktop$')
editor_x=573
xdotool mousemove --window "$desk" "$editor_x" 712 click 1
editor=$(timeout 10 xdotool search --sync --onlyvisible --limit 1 --name '^MayOS Text Editor$')
xdotool windowactivate --sync "$editor" windowmove "$editor" 60 90 windowsize "$editor" 690 430
sleep .3
xdotool getwindowgeometry "$editor" | grep '690x430'
# Test the window manager's move gesture and maximize/restore.
wmctrl -i -r "$(printf '0x%x' "$editor")" -b add,maximized_vert,maximized_horz
sleep .3
xprop -id "$editor" _NET_WM_STATE | grep 'MAXIMIZED_VERT.*MAXIMIZED_HORZ\|MAXIMIZED_HORZ.*MAXIMIZED_VERT'
wmctrl -i -r "$(printf '0x%x' "$editor")" -b remove,maximized_vert,maximized_horz
sleep .3
xdotool getwindowgeometry "$editor" | grep '690x430'
geometry=$(xwininfo -id "$editor")
before=$(awk '/Absolute upper-left X:/ {print $4}' <<<"$geometry")
top=$(awk '/Absolute upper-left Y:/ {print $4}' <<<"$geometry")
xdotool mousemove "$((before + 140))" "$((top + 125))"
xdotool keydown Alt_L mousedown 1
sleep .25
xdotool mousemove_relative --sync 90 20
sleep .25
xdotool mouseup 1 keyup Alt_L
sleep .2
after=$(xwininfo -id "$editor" | awk '/Absolute upper-left X:/ {print $4}')
printf 'Window moved from x=%s to x=%s\n' "$before" "$after"
test "$after" -gt "$before"
xdotool windowminimize --sync "$editor"
xprop -id "$editor" WM_STATE | grep 'Iconic'
xdotool windowactivate --sync "$desk" mousemove --window "$desk" "$editor_x" 712 click 1
for _ in $(seq 1 40); do
    if xprop -id "$editor" WM_STATE | grep -q 'Normal'; then break; fi
    sleep .1
done
xprop -id "$editor" WM_STATE | grep 'Normal'
xdotool windowactivate --sync "$editor" key alt+F4
for _ in $(seq 1 40); do
    if ! xdotool search --onlyvisible --limit 1 --name '^MayOS Text Editor$' >/dev/null; then break; fi
    sleep .1
done
! xdotool search --onlyvisible --limit 1 --name '^MayOS Text Editor$' >/dev/null
# At minimum width, select the right-aligned Open with popup on its first row.
xdotool windowactivate --sync "$desk" mousemove --window "$desk" 402 712 click 1
files=$(timeout 10 xdotool search --sync --onlyvisible --limit 1 --name '^MayOS Files$')
xdotool windowactivate --sync "$files" windowsize "$files" 820 540
scratch="$profile/Documents"
mkdir -p "$scratch"
printf 'MayOS file association\n' >"$scratch/hello.txt"
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}"
printf '[Default Applications]\ntext/plain=org.mayos.Editor.desktop;\n' >"${XDG_CONFIG_HOME:-$HOME/.config}/mimeapps.list"
xdotool key ctrl+l ctrl+a
xdotool type --clearmodifiers "$scratch"
xdotool key Return
sleep .3
xdotool mousemove --window "$files" 335 183 click 3
sleep .3
xdotool mousemove --window "$files" 650 108 click 1
timeout 10 xdotool search --sync --onlyvisible --limit 1 --name '^MayOS Text Editor$'
printf 'PASS editor move, resize, maximize, restore, minimize, Dock reopen, close and Files popup\n'
