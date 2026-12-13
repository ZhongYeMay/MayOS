#!/usr/bin/env bash
set -euo pipefail
XDO=$(command -v xdotool)
./build/linux/mayos-desktop-installed >build/ci-desktop/desktop.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
win=$(timeout 30s "$XDO" search --sync --onlyvisible --name '^MayOS Desktop$' | head -n 1)
"$XDO" windowmove "$win" 0 0
"$XDO" windowsize "$win" 1280 720
"$XDO" windowfocus --sync "$win"
for i in {1..60}; do
  if grep -Fq 'MayOS: desktop ready' build/ci-desktop/desktop.log; then break; fi
  kill -0 "$pid"
  sleep 0.5
done
grep -F 'MayOS: desktop ready' build/ci-desktop/desktop.log
click() {
  "$XDO" mousemove --window "$win" "$1" "$2" mousedown 1
  sleep 0.15
  "$XDO" mouseup 1
  sleep 0.5
}
# The installed desktop pins Editor, Task Manager and Calculator.
click 545 665
click 300 368  # Appearance
click 958 415  # Miku wallpaper tile
for i in {1..20}; do
  if grep -Fq 'MayOS: Miku local wallpaper ready' build/ci-desktop/desktop.log; then break; fi
  kill -0 "$pid"
  sleep 0.5
done
grep -F 'MayOS: Miku local wallpaper ready' build/ci-desktop/desktop.log
"$XDO" windowsize "$win" 1920 1080
sleep 1
ffmpeg -hide_banner -loglevel error -y -f x11grab -video_size 1920x1080 -i "$DISPLAY" -frames:v 1 build/ci-desktop/miku-settings.png
"$XDO" windowsize "$win" 1280 720
sleep 0.5
click 1020 146
"$XDO" windowsize "$win" 1920 1080
sleep 1
ffmpeg -hide_banner -loglevel error -y -f x11grab -video_size 1920x1080 -i "$DISPLAY" -frames:v 1 build/ci-desktop/miku-desktop.png
python3 - <<'PY'
from PIL import Image
for name in ("miku-settings.png", "miku-desktop.png"):
    im = Image.open("build/ci-desktop/" + name).convert("RGB")
    assert im.size == (1920, 1080)
    assert sum(1 for p in im.getdata() if p == (136,206,209)) > 1000, name
print("PASS: actual X11 desktop capture with Miku swatch")
PY
