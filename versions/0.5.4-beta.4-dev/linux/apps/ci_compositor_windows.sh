#!/usr/bin/env bash
set -Eeuo pipefail
set -x

output=$(realpath "$1")
trap 'jobs -pr | xargs -r kill 2>/dev/null || true' EXIT
trap 'wmctrl -l; tail -20 "$output/"*.log || true' ERR
openbox --sm-disable --config-file /usr/lib/mayos/openbox.xml >"$output/openbox.log" 2>&1 &
for _ in $(seq 1 60); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q '(WINDOW)'; then break; fi
    sleep .1
done
xprop -root _NET_SUPPORTING_WM_CHECK | grep '(WINDOW)'
picom --config linux/installed/picom.conf --log-level WARN --log-file "$output/picom.log" &
compositor=$!

# Check that Picom acquired the real X11 compositor selection.
python3 - <<'PY'
import ctypes
import time

x11 = ctypes.CDLL("libX11.so.6")
x11.XOpenDisplay.restype = ctypes.c_void_p
x11.XInternAtom.argtypes = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int)
x11.XInternAtom.restype = ctypes.c_ulong
x11.XGetSelectionOwner.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
x11.XGetSelectionOwner.restype = ctypes.c_ulong
display = x11.XOpenDisplay(None)
assert display, "Could not connect to X11"
atom = x11.XInternAtom(display, b"_NET_WM_CM_S0", 0)
for attempt in range(60):
    if x11.XGetSelectionOwner(display, atom):
        break
    time.sleep(.1)
else:
    raise SystemExit("Picom did not acquire the compositor selection")
PY
kill -0 "$compositor"

printf '<!doctype html><meta charset="utf-8"><title>MayOS Window Test</title><h1>MayOS Window Test</h1>\n' >"$output/browser.html"
mkdir "$output/profile"
cat >"$output/profile/user.js" <<'PREFERENCES'
user_pref("browser.tabs.inTitlebar", 0);
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.firstrunSkipsHomepage", true);
PREFERENCES
MOZ_ENABLE_WAYLAND=0 firefox-esr --no-remote --profile "$output/profile" \
    --new-window "file://$output/browser.html" >"$output/firefox.log" 2>&1 &
firefox=$(timeout 35 xdotool search --sync --onlyvisible --limit 1 --class 'firefox')
xprop -id "$firefox" WM_CLASS _NET_WM_NAME
python3 linux/apps/mayos_editor.py >"$output/editor.log" 2>&1 &
editor=$(timeout 20 xdotool search --sync --onlyvisible --limit 1 --name '^MayOS Text Editor$')

window_size() {
    xdotool getwindowgeometry "$1" | awk '/Geometry:/ {print $2}'
}

verify_window() {
    local window=$1 width=$2 height=$3 x=$4 y=$5 id initial resized same_position
    id=$(printf '0x%x' "$window")
    xdotool windowactivate --sync "$window"
    wmctrl -i -r "$id" -b remove,maximized_vert,maximized_horz
    sleep .3
    initial=$(window_size "$window")
    same_position=$(xwininfo -id "$window" | awk '/Absolute upper-left X:/ {print $4}')
    wmctrl -i -r "$id" -e "0,$x,$y,$width,$height"
    sleep .5
    resized=$(window_size "$window")
    xwininfo -id "$window"
    test "$resized" != "$initial"
    test "$(xwininfo -id "$window" | awk '/Absolute upper-left X:/ {print $4}')" != "$same_position"
    wmctrl -i -r "$id" -b add,maximized_vert,maximized_horz
    sleep .4
    xprop -id "$window" _NET_WM_STATE | grep -E 'MAXIMIZED_VERT.*MAXIMIZED_HORZ|MAXIMIZED_HORZ.*MAXIMIZED_VERT'
    wmctrl -i -r "$id" -b remove,maximized_vert,maximized_horz
    sleep .4
    test "$(window_size "$window")" = "$resized"
    xdotool windowminimize --sync "$window"
    xprop -id "$window" WM_STATE | grep Iconic
    xdotool windowactivate --sync "$window"
    xprop -id "$window" WM_STATE | grep Normal
}
verify_window "$firefox" 810 540 38 58
verify_window "$editor" 567 436 685 172
sleep .5
scrot --overwrite "$output/firefox-and-editor.png"
for window in "$editor" "$firefox"; do
    wmctrl -i -c "$(printf '0x%x' "$window")"
    for _ in $(seq 1 50); do
        if ! xwininfo -id "$window" >/dev/null 2>&1; then break; fi
        sleep .1
    done
    ! xwininfo -id "$window" >/dev/null 2>&1
done
printf 'PASS MayOS Openbox and Picom with Firefox and Editor move, resize, maximize, restore, minimize and close\n'

MAYOS_PROFILE_DIR="$output/mayos-profile" build/linux/mayos-desktop-installed >"$output/desktop.log" 2>&1 &
desktop=$(timeout 20 xdotool search --sync --onlyvisible --limit 1 --name '^MayOS Desktop$')
for _ in $(seq 1 100); do
    if grep -q 'MayOS: desktop ready' "$output/desktop.log"; then break; fi
    sleep .1
done
grep 'MayOS: desktop ready' "$output/desktop.log"
# Open About from the MayOS menu, then grab the Settings window's resize handle.
xdotool mousemove --window "$desktop" 50 16 click 1
sleep .3
xdotool mousemove --window "$desktop" 70 87 click 1
sleep .5
scrot --overwrite "$output/settings-before-resize.png"
xdotool mousemove --window "$desktop" 1040 553 mousedown 1
sleep .2
xdotool mousemove --window "$desktop" 1120 595
sleep .3
xdotool mouseup 1 mousemove 1200 680
sleep .3
scrot --overwrite "$output/settings-after-resize.png"
python3 - "$output" <<'PY'
from pathlib import Path
import sys
from PIL import Image

output = Path(sys.argv[1])
before = Image.open(output / "settings-before-resize.png").convert("RGB")
after = Image.open(output / "settings-after-resize.png").convert("RGB")
edge = (0x5b, 0x5c, 0x64)
assert before.getpixel((600, 128)) == after.getpixel((600, 128)) == edge
assert before.getpixel((700, 563)) == after.getpixel((700, 605)) == edge
print("PASS Settings stays anchored and follows its lower-right resize handle")
PY
