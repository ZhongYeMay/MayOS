#!/usr/bin/env bash
# Exercise the actual installed launcher, desktop mapping and local Files window.
set -euo pipefail
mkdir -p "$1"
out=$(realpath "$1")
apps=${MAYOS_CI_APPS:-/usr/lib/mayos/apps}
bin=${MAYOS_CI_BIN:-build/linux}
work=$(mktemp -d)
trap 'jobs -pr | xargs -r kill 2>/dev/null || true; rm -r -- "$work"' EXIT
export HOME="$work" XDG_CURRENT_DESKTOP=MayOS XDG_DATA_HOME="$work/.local/share"
export XDG_CONFIG_DIRS="$work/config:${XDG_CONFIG_DIRS:-/etc/xdg}" XDG_CONFIG_HOME="$work/.config"
mkdir -p "$work/Downloads" "$work/config" "$XDG_DATA_HOME/applications"
cp linux/installed/mayos-mimeapps.list "$work/config/"
sed "s|/usr/lib/mayos/apps|$apps|g" linux/installed/org.mayos.Player.desktop > "$XDG_DATA_HOME/applications/org.mayos.Player.desktop"
desktop-file-validate "$XDG_DATA_HOME/applications/org.mayos.Player.desktop"
for type in audio/mpeg audio/flac video/mp4; do
    test "$(xdg-mime query default "$type")" = org.mayos.Player.desktop
done
echo 'PASS MayOS defaults for audio/mpeg audio/flac video/mp4'
# No hardware device or audio server required for CI.
printf 'pcm.!default { type null }\n' > "$work/.asoundrc"
python3 -B - "$work/Downloads" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, "linux/apps")
from test_player import fixtures
fixtures(Path(sys.argv[1]))
PY
visible() {
    timeout 10 xdotool search --sync --onlyvisible --limit 1 --name "^$1$"
}
capture() {
    python3 -B - "$out/$1.png" <<'PY'
from PIL import ImageGrab
import os
import sys
shot = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
assert shot.size == (1920, 1080), shot.size
shot.save(sys.argv[1])
if sys.argv[1].endswith("MayOS-Player-1080p.png"):
    # White pixels of the crescent and of the user-selected external subtitle.
    assert shot.getpixel((1090, 460))[0] > 160
    assert sum(shot.crop((820, 702, 1100, 773)).convert("L").histogram()[180:]) > 100
print("X11 capture", shot.size, sys.argv[1])
PY
}
openbox --sm-disable > "$out/openbox.log" 2>&1 &
for _ in $(seq 1 50); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q '(WINDOW)'; then break; fi
    sleep .1
done
"$bin/mayos-desktop-installed" > "$out/desktop.log" 2>&1 &
desk=$(visible 'MayOS Desktop')
for _ in $(seq 1 80); do
    if grep -q 'MayOS: desktop ready' "$out/desktop.log"; then break; fi
    sleep .1
done
grep 'MayOS: desktop ready' "$out/desktop.log"
launch() {
    xdotool windowactivate --sync "$desk" key Super_L
    sleep .3
    xdotool type --clearmodifiers player
    sleep .25
    if test "$1" = search; then capture MayOS-Launcher-1080p; fi
    xdotool key Return
}
launch search
player=$(visible 'MayOS Media Player')
xprop -id "$player" WM_CLASS
xdotool windowminimize --sync "$player"
launch restore
test "$player" = "$(visible 'MayOS Media Player')"
echo 'PASS Launchpad search, minimize and restore'
xdotool windowactivate --sync "$player" key alt+F4
sleep .4
"$bin/mayos-files" "$work/Downloads" > "$out/files.log" 2>&1 &
files=$(timeout 10 xdotool search --sync --onlyvisible --limit 1 --class '^MayOSFiles$')
xdotool windowactivate --sync "$files"
sleep .3
xdotool mousemove --window "$files" 295 232 click --repeat 2 1
player=$(visible 'MayOS Media Player')
xdotool windowminimize "$files"
xdotool windowactivate --sync "$player" windowmove --sync "$player" 495 187
sleep 1.5
xdotool key space
sleep .2
height=$(xdotool getwindowgeometry --shell "$player" | sed -n 's/^HEIGHT=//p')
xdotool mousemove --window "$player" 410 "$((height - 83))" click 1
sleep .4
xdotool mousemove --window "$player" 297 "$((height - 53))" click 1
sleep .45
xdotool key ctrl+a
xdotool type --clearmodifiers "$work/Downloads/04 A caption.srt"
xdotool key Return
sleep .45
xdotool windowsize --sync "$player" 1248 768 windowmove --sync "$player" 336 105
sleep .5
capture MayOS-Player-1080p
xdotool windowactivate --sync "$player" key alt+F4
sleep .45
xdotool windowactivate --sync "$files"
sleep .25
xdotool mousemove --window "$files" 295 199 click 3
sleep .25
capture MayOS-Files-1080p
xdotool mousemove --window "$files" 733 232 click 1
player=$(visible 'MayOS Media Player')
xdotool windowminimize "$files"
xdotool windowmove --sync "$player" 495 187
sleep .8
capture MayOS-Audio-1080p
xdotool windowactivate --sync "$player" key alt+F4
if grep -E 'Traceback|Exception in Tkinter callback' "$out/desktop.log" "$out/files.log"; then
    exit 1
fi
echo 'PASS XDG double-click and explicit Open with Media Player'
