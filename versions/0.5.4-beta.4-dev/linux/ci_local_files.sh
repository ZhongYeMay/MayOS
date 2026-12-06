#!/usr/bin/env bash
set -euo pipefail
evidence=$(realpath "$1")
await_path() {
    for _ in $(seq 1 50); do
        if test -e "$1"; then return; fi
        sleep .1
    done
    printf 'Expected path was not created: %s\n' "$1" >&2
    return 1
}
visible_window() {
    local window
    for _ in $(seq 1 100); do
        if window=$(xdotool search --onlyvisible --limit 1 "$@"); then
            printf '%s\n' "$window"
            return 0
        fi
        sleep .1
    done
    printf 'No visible X11 window matches %s\n' "$*" >&2
    xwininfo -root -tree >&2
    return 1
}
work=$(mktemp -d)
trap 'jobs -pr | xargs -r kill 2>/dev/null || true; rm -r -- "$work"' EXIT
export HOME="$work"
export XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data" XDG_CURRENT_DESKTOP=MayOS
mkdir -p "$XDG_CONFIG_HOME" "$XDG_DATA_HOME/applications" "$work/Downloads" "$work/Documents"
cp linux/installed/org.mayos.{Photos,Archive}.desktop "$XDG_DATA_HOME/applications/"
cp linux/installed/mayos-mimeapps.list "$XDG_CONFIG_HOME/mimeapps.list"
(
    cd "$work/Downloads"
    printf 'first file\n' > Alpha.txt
    printf 'second file\n' > Bravo.txt
    python3 - <<'PY'
from PIL import Image, ImageDraw
from zipfile import ZipFile
image = Image.new("RGB", (320, 200), "#365a82")
ImageDraw.Draw(image).rectangle((100, 60, 220, 140), fill="#88ced1")
image.save("Local photo.png")
with ZipFile("Sample archive.zip", "w") as archive:
    archive.writestr("README.txt", "MayOS")
PY
)
openbox --sm-disable > "$evidence/openbox.log" 2>&1 &
for _ in $(seq 1 40); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q '(WINDOW)'; then break; fi
    sleep .1
done
sleep .3
build/linux/mayos-desktop-installed > "$evidence/desktop.log" 2>&1 &
for _ in $(seq 1 80); do
    if grep -q 'MayOS: desktop ready' "$evidence/desktop.log"; then break; fi
    sleep .1
done
grep -q 'MayOS: desktop ready' "$evidence/desktop.log"
desk=$(visible_window --name '^MayOS Desktop$')
# All four standalone utilities are installed in this test image. Before any
# of them is started, the Dock must offer launchable shortcuts.
capture_dock() {
    python3 - "$evidence/pinned-dock.png" <<'PY2'
from PIL import ImageGrab
import sys
ImageGrab.grab().save(sys.argv[1])
PY2
}
capture_dock
xdotool mousemove --window "$desk" 687 712 click 1
for _ in $(seq 1 40); do
    if grep -q 'active application menu: calculator' "$evidence/desktop.log"; then break; fi
    sleep .1
done
grep -q 'active application menu: calculator' "$evidence/desktop.log"
xdotool mousemove --window "$desk" 744 712 click 1
photo=$(visible_window --class '^MayOSPhotos$')
xdotool windowactivate --sync "$photo" key Escape
xdotool windowactivate --sync "$desk"
xdotool mousemove --window "$desk" 801 712 click 1
visible_window --class '^MayOSScreenshot$' > /dev/null
xdotool key Escape
sleep .2
xdotool mousemove --window "$desk" 858 712 click 1
archive=$(visible_window --class '^MayOSArchive$')
xdotool windowactivate --sync "$desk"
xdotool mousemove --window "$desk" 858 712 click 3
xdotool mousemove --window "$desk" 858 621 click 1
for _ in $(seq 1 40); do
    if xprop -id "$archive" WM_STATE | grep -q 'Iconic'; then break; fi
    sleep .1
done
xprop -id "$archive" WM_STATE | grep 'Iconic'
xdotool mousemove --window "$desk" 858 712 click 1
for _ in $(seq 1 40); do
    if xprop -id "$archive" WM_STATE | grep -q 'Normal'; then break; fi
    sleep .1
done
xprop -id "$archive" WM_STATE | grep 'Normal'
xdotool windowactivate --sync "$archive" key Escape
xdotool windowactivate --sync "$desk"
printf 'PASS pinned Calculator, Photos, Screenshot and Archive launch, minimize and restore\n'

xdotool mousemove --window "$desk" 402 712 click 1
if ! visible_window --class '^MayOSFiles$' > /dev/null; then
    cat "$evidence/desktop.log" "$evidence/openbox.log"
    exit 1
fi
files=$(visible_window --class '^MayOSFiles$')
xdotool windowactivate --sync "$files"
sleep .2

# Go to a real directory from the sidebar, search it, and open the result.
xdotool mousemove --window "$files" 80 221 click 1 key ctrl+f
xdotool type --clearmodifiers 'Local photo'
xdotool key Return Down Return
photo=$(visible_window --class '^MayOSPhotos$')
xdotool getwindowname "$photo" | grep '320 x 200'
xdotool windowactivate --sync "$photo" key Escape
xdotool windowactivate --sync "$files" key Escape
sleep .2

# Capture evidence before file mutations and open by actual double-click.
python3 - "$evidence/native-files.png" <<'PY'
from PIL import ImageGrab
import sys
ImageGrab.grab().save(sys.argv[1])
PY
xdotool mousemove --window "$files" 290 289 click --repeat 2 1
archive=$(visible_window --class '^MayOSArchive$')
xdotool windowactivate --sync "$archive" key Escape
xdotool windowactivate --sync "$files"

# Create a directory, copy a file, rename it, then move another file.
xdotool key ctrl+n
xdotool type --clearmodifiers 'Work'
xdotool key Return
await_path "$work/Downloads/Work"
test -d "$work/Downloads/Work"
xdotool key ctrl+f
xdotool type --clearmodifiers 'Alpha.txt'
xdotool key Return Down ctrl+c Escape ctrl+l ctrl+a
xdotool type --clearmodifiers "$work/Downloads/Work"
xdotool key Return ctrl+v
for _ in $(seq 1 40); do
    if test -f "$work/Downloads/Work/Alpha.txt"; then break; fi
    sleep .1
done
cmp "$work/Downloads/Alpha.txt" "$work/Downloads/Work/Alpha.txt"
xdotool key Down F2 ctrl+a
xdotool type --clearmodifiers 'Renamed.txt'
xdotool key Return
await_path "$work/Downloads/Work/Renamed.txt"
xdotool key BackSpace ctrl+f
xdotool type --clearmodifiers 'Bravo'
xdotool key Return Down ctrl+x Escape ctrl+l ctrl+a
xdotool type --clearmodifiers "$work/Downloads/Work"
xdotool key Return ctrl+v
await_path "$work/Downloads/Work/Bravo.txt"
test ! -e "$work/Downloads/Bravo.txt"
printf 'PASS MayOS Files real folders, search, image and archive handlers, mkdir, copy, rename and move\n'
