#!/usr/bin/env bash
set -euo pipefail
XDO=$(command -v xdotool)
./build/linux/mayos-photos "$PWD/build/ci/fixtures/01 中文.png" >build/ci/photos.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
win=$(timeout 20s "$XDO" search --sync --onlyvisible --class MayOSPhotos | head -n 1)
"$XDO" windowfocus --sync "$win"
"$XDO" windowsize "$win" 1440 900
"$XDO" windowmove "$win" 240 90
check_title() {
  for i in {1..30}; do
    if "$XDO" getwindowname "$win" | grep -Fq -- "$1"; then return 0; fi
    sleep 0.2
  done
  "$XDO" getwindowname "$win" >&2
  return 1
}
check_title '640 x 420 | 100% | 0 deg'
ffmpeg -hide_banner -loglevel error -y -f x11grab -video_size 1920x1080 -i "$DISPLAY" -frames:v 1 build/ci/photos-open.png
"$XDO" key --window "$win" equal
check_title '125% | 0 deg'
"$XDO" key --window "$win" r
check_title '125% | 90 deg'
ffmpeg -hide_banner -loglevel error -y -f x11grab -video_size 1920x1080 -i "$DISPLAY" -frames:v 1 build/ci/photos-rotate.png
"$XDO" key --window "$win" Right
check_title '100% | 0 deg'
kill -0 "$pid"
"$XDO" key --window "$win" Escape
for i in {1..30}; do
  if ! kill -0 "$pid" 2>/dev/null; then wait "$pid"; exit 0; fi
  sleep 0.2
done
exit 1
