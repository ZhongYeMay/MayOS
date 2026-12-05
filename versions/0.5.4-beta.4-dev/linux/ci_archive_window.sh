#!/usr/bin/env bash
set -euo pipefail
evidence=$(realpath build/ci-archive)
fixture=$(mktemp -d)
archive=build/linux/mayos-archive
openbox --sm-disable >"$evidence/openbox.log" 2>&1 &
trap 'jobs -pr | xargs -r kill 2>/dev/null || true; rm -r -- "$fixture"' EXIT
for _ in $(seq 1 40); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q '(WINDOW)'; then break; fi
    sleep .1
done
printf 'MayOS archive window test\n' >"$fixture/sample.txt"
"$archive" --zip "$fixture/test.zip" "$fixture/sample.txt"
"$archive" >"$evidence/archive.log" 2>&1 &
app_pid=$!
window=
for _ in $(seq 1 100); do
    if window=$(xdotool search --onlyvisible --limit 1 --name '^MayOS Archive Manager$'); then break; fi
    if ! kill -0 "$app_pid" 2>/dev/null; then cat "$evidence/archive.log"; exit 1; fi
    sleep .1
done
if [[ -z "$window" ]]; then
    xwininfo -root -tree >&2
    exit 1
fi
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
"$archive" --list "$fixture/from-ui.zip" | grep -F sample.txt
printf 'PASS archive preview, and native extract/create actions\n'
