#!/usr/bin/python3
"""Check the exact paths behind Files selections in a disposable X11 session."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

from test_window_chrome import BIN, frame, geometry, until, window, x


def verify(home):
    directory = home / "records"
    directory.mkdir()
    for i in range(1, 31):
        (directory / f"{i:02}.txt").write_text(str(i))

    # Inspect the real command selected by Files without invoking the user's Trash.
    log = home / "targets"
    gio = home / "gio"
    gio.write_text('#!/bin/sh\n[ "$1" = trash ] && [ "$2" = -- ] || exit 1\n'
                   'printf "%s\\n" "$3" >> "$HOME/targets"\n')
    gio.chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH=f"{home}:{os.environ['PATH']}")
    files = subprocess.Popen([BIN / "mayos-files", directory], env=env)
    try:
        wid = window("MayOSFiles")
        x("windowfocus", "--sync", wid, "key", "Down", "Page_Down")
        time.sleep(.2)
        picture = frame("MayOS-Files-PageDown-1080p")
        left, top, _, _ = geometry(wid)
        assert picture.getpixel((left + 500, top + 165))[:3] == (41, 41, 46)
        x("key", "Delete")
        until(lambda: log.is_file() and log.read_text())
        first = Path(log.read_text().splitlines()[0])
        assert first.parent == directory and first.name == "14.txt", first
        time.sleep(.25)
        # Scroll away from the first selection. Delete must be inert until
        # the user picks another, visible item (the fourth after one wheel notch).
        x("key", "Down", "mousemove", "--window", wid, 360, 230, "click", 5, "key", "Delete")
        time.sleep(.3)
        assert len(log.read_text().splitlines()) == 1
        x("key", "Down", "Delete")
        until(lambda: len(log.read_text().splitlines()) == 2)
        assert Path(log.read_text().splitlines()[1]) == directory / "04.txt"
        time.sleep(.25)
        x("key", "Down", "Page_Down", "Page_Up", "Delete")
        until(lambda: len(log.read_text().splitlines()) == 3)
        assert Path(log.read_text().splitlines()[2]) == directory / "01.txt"
        assert len(list(directory.iterdir())) == 30
        x("windowsize", "--sync", wid, 752, 405)
        x("mousemove", "--window", wid, 260, 160, "click", 3)
        time.sleep(.25)
        left, top, width, _ = geometry(wid)
        picture = frame("MayOS-Files-Menu-1080p")
        # The right-hand stroke must be fully inside the window at its minimum.
        assert picture.getpixel((left + width - 13, top + 97))[:3] == (53, 53, 60)
        print("PASS Open with menu stays inside narrow Files window")
        print("PASS Files paging:", first.name, "wheel-hidden Delete ignored, Down → 04, Page Up → 01")
    finally:
        files.terminate()
        files.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-paging-") as tmp:
        verify(Path(tmp))
