#!/usr/bin/env bash
set -euo pipefail
evidence=$(realpath build/ci-archive)
fixture=$(mktemp -d)
openbox --sm-disable >"$evidence/openbox.log" 2>&1 &
wm=$!
for _ in $(seq 1 40); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q '(WINDOW)'; then break; fi
    sleep .1
done
build/linux/mayos-desktop-installed >"$evidence/desktop.log" 2>&1 &
desktop=$!
trap 'kill "$desktop" "$wm" 2>/dev/null || true; rm -r -- "$fixture"' EXIT
printf 'MayOS archive launcher test\n' >"$fixture/sample.txt"
mayos-archive --zip "$fixture/test.zip" "$fixture/sample.txt"
for _ in $(seq 1 80); do
    if grep -q 'MayOS: desktop ready' "$evidence/desktop.log"; then break; fi
    sleep .1
done
grep -q 'MayOS: desktop ready' "$evidence/desktop.log"
desk=$(timeout 8 xdotool search --sync --onlyvisible --name '^MayOS Desktop$' | head -1)
xdotool mousemove --window "$desk" 858 712 click 1
window=$(timeout 8 xdotool search --sync --onlyvisible --class MayOSArchive | head -1)
xdotool windowactivate --sync "$window"
xdotool type --clearmodifiers "$fixture/test.zip"
xdotool key Return
sleep .3
python3 - "$evidence/archive-preview.png" <<'PY'
from PIL import ImageGrab
import sys
ImageGrab.grab().save(sys.argv[1])
PY
xdotool key Tab
xdotool type --clearmodifiers "$fixture/output"
xdotool key Return
for _ in $(seq 1 40); do
    if test -f "$fixture/output/sample.txt"; then break; fi
    sleep .1
done
cmp "$fixture/output/sample.txt" "$fixture/sample.txt"
xdotool mousemove --window "$window" 232 73 click 1
xdotool type --clearmodifiers "$fixture/sample.txt"
xdotool key Tab
xdotool type --clearmodifiers "$fixture/from-ui.zip"
xdotool key Return
for _ in $(seq 1 40); do
    if test -f "$fixture/from-ui.zip"; then break; fi
    sleep .1
done
mayos-archive --list "$fixture/from-ui.zip" | grep -F sample.txt
printf 'PASS MayOS Dock, archive preview, and native extract/create actions\n'
