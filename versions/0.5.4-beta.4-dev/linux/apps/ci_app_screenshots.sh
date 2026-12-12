#!/usr/bin/env bash
set -Eeuo pipefail

output=$(realpath "$1")
mode=${2:-all}
trap 'jobs -pr | xargs -r kill 2>/dev/null || true' EXIT
trap 'wmctrl -l; tail -20 "$output/"*.log || true' ERR
export XDG_CURRENT_DESKTOP=MayOS
openbox --sm-disable --config-file /usr/lib/mayos/openbox.xml >"$output/openbox-$mode.log" 2>&1 &
for _ in $(seq 1 60); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q '(WINDOW)'; then break; fi
    sleep .1
done
xprop -root _NET_SUPPORTING_WM_CHECK | grep '(WINDOW)'
picom --config linux/installed/picom.conf >"$output/picom-$mode.log" 2>&1 &
compositor=$!
sleep .5
kill -0 "$compositor"

start_desktop() {
    local name=$1
    MAYOS_PROFILE_DIR="$output/profile-$name" build/linux/mayos-desktop-installed >"$output/$name.log" 2>&1 &
    desktop_pid=$!
    desktop=$(timeout 20 xdotool search --sync --onlyvisible --limit 1 --name '^MayOS Desktop$')
    for _ in $(seq 1 100); do
        if grep -q 'MayOS: desktop ready' "$output/$name.log"; then break; fi
        sleep .1
    done
    grep 'MayOS: desktop ready' "$output/$name.log"
}

stop_desktop() {
    kill "$desktop_pid"
    wait "$desktop_pid" 2>/dev/null || true
}

launchpad() {
    xdotool mousemove --window "$desktop" 50 16 click 1
    sleep .2
    xdotool mousemove --window "$desktop" 70 54 click 1
    sleep .3
}

capture() {
    xdotool mousemove 1248 648
    sleep .45
    scrot --overwrite "$output/$1.png"
    printf 'Captured %s\n' "$1"
}

builtin() {
    local name=$1 query=$2
    start_desktop "$name"
    launchpad
    xdotool type --clearmodifiers "$query"
    xdotool key Return
    sleep .4
    grep 'MayOS: launcher application opened' "$output/$name.log"
    capture "$name"
    stop_desktop
}

if [[ $mode == explorer ]]; then
    builtin explorer explorer
    exit 0
fi

start_desktop desktop
capture desktop
launchpad
capture launchpad
xdotool key Escape

mkdir -p "$output/sample"
printf 'MayOS Linux64\nApplication window test\n' >"$output/sample/Notes.txt"
cp "$output/desktop.png" "$output/sample/Desktop.png"
python3 - "$output/sample" <<'PY'
from pathlib import Path
import sys
from zipfile import ZipFile
from PIL import Image, ImageDraw, ImageFont

sample = Path(sys.argv[1])
page = Image.new("RGB", (680, 880), "#f4f5f7")
draw = ImageDraw.Draw(page)
font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
draw.rectangle((56, 60, 624, 68), fill="#485d82")
draw.text((56, 100), "MayOS Linux64", font=ImageFont.truetype(font, 46), fill="#181c26")
draw.text((58, 173), "PDF Reader | Local sample document", font=ImageFont.truetype(font, 23), fill="#46546a")
page.save(sample / "MayOS.pdf", "PDF")
with ZipFile(sample / "Example.zip", "w") as archive:
    for name in ("Notes.txt", "MayOS.pdf"):
        archive.write(sample / name, name)
PY

external() {
    local name=$1 title=$2 window id
    shift 2
    "$@" >"$output/$name.log" 2>&1 &
    local pid=$!
    window=$(timeout 25 xdotool search --sync --onlyvisible --limit 1 --name "$title")
    id=$(printf '0x%x' "$window")
    wmctrl -i -r "$id" -e '0,130,42,-1,-1'
    capture "$name"
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
}

external files '^MayOS Files$' mayos-files "$output/sample"
external photos '^MayOS Photos' mayos-photos "$output/sample/Desktop.png"
external archive '^MayOS Archive Manager$' mayos-archive "$output/sample/Example.zip"
external text-editor '^MayOS Text Editor' /usr/lib/mayos/apps/mayos_editor.py "$output/sample/Notes.txt"
external pdf-reader '^MayOS PDF Reader' /usr/lib/mayos/apps/mayos_pdf.py "$output/sample/MayOS.pdf"
external clock '^MayOS Clock$' /usr/lib/mayos/apps/mayos_clock.py
external paint '^MayOS Paint' /usr/lib/mayos/apps/mayos_paint.py
external application-manager '^MayOS Application Manager$' /usr/lib/mayos/apps/mayos_app_manager.py

mkdir -p "$output/firefox-profile"
cat >"$output/firefox-profile/user.js" <<'PREFERENCES'
user_pref("browser.tabs.inTitlebar", 0);
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.firstrunSkipsHomepage", true);
user_pref("datareporting.policy.firstRunURL", "");
PREFERENCES
printf '<!doctype html><meta charset="utf-8"><title>MayOS Firefox Test</title><h1>MayOS Linux64</h1><p>Firefox ESR · Local test page</p>\n' >"$output/sample/browser.html"
external firefox 'Mozilla Firefox' env MOZ_ENABLE_WAYLAND=0 firefox-esr --no-remote \
    --profile "$output/firefox-profile" "file://$output/sample/browser.html"

mayos-screenshot "$output/sample/capture.png" >"$output/screenshot-tool.log" 2>&1 &
screenshot_pid=$!
timeout 15 xdotool search --sync --onlyvisible --limit 1 --name '^MayOS Screenshot$'
capture screenshot-tool
xdotool key Escape
wait "$screenshot_pid"
stop_desktop

builtin settings settings
builtin terminal terminal
builtin calculator calc
builtin task-manager taskmgr
builtin trash recycle
