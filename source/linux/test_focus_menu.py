#!/usr/bin/python3
"""Exercise the focused application menu on an isolated installed 1080p desktop."""
import os
from functools import lru_cache
from pathlib import Path
import subprocess
import time

from PIL import Image, ImageGrab
from ci_dock import active, click, clients, main, opened, run, wait_for, xdo


def frame(out=None, name=None):
    shot = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
    assert shot.size == (1920, 1080)
    if name:
        shot.save(out / (name + "-1080p.png"))
    return shot


@lru_cache(maxsize=2)
def overlay(title):
    # Both overlays live for the whole desktop session. Avoid walking and
    # querying unrelated, possibly closing, windows during each assertion.
    return run("xwininfo", "-name", title).split("Window id: ")[1].split()[0]


def info(title="MayOS Menu Bar"):
    return run("xwininfo", "-id", overlay(title))


def visible(title="MayOS Application Menu"):
    return "Map State: IsViewable" in info(title)


def mouse(x, y):
    xdo("mousemove", x, y, "click", 1)


def app_menu(owner):
    # The WM commits geometry before the desktop receives ConfigureNotify.
    # Wait for the bar itself, not just the new client rectangle.
    wait_for(lambda: active(owner) and visible("MayOS Menu Bar") and
             "Height: 48" in info(), "Inactive menu bar")
    xdo("mousemove", 172, 23)
    # While Openbox reparents or restacks a window, the old popup geometry
    # can momentarily match. The pointer must actually be over the new bar.
    expected = "WINDOW=" + str(int(overlay("MayOS Menu Bar"), 16))
    wait_for(lambda: expected in xdo("getmouselocation", "--shell").splitlines(), "Bar not on top")
    xdo("click", 1)
    wait_for(visible, "No application menu")
    assert active(owner), "Menu stole focus"


def row(index, left=138):
    mouse(left + 99, 84 + index * 48)
    wait_for(lambda: not visible(), "Command did not dismiss the menu")


def key(*keys):
    xdo("key", "--delay", 90, *keys)


def geometry(window):
    data = dict(pair.split("=", 1) for pair in xdo("getwindowgeometry", "--shell", window).splitlines())
    return tuple(int(data[key]) for key in ("X", "Y", "WIDTH", "HEIGHT"))


def exercise(out, desk, firefox):
    shell, count = hex(int(desk)), 11 + int(firefox)
    home = Path.home()
    (home / "Desktop").mkdir(exist_ok=True)
    (home / "Documents" / "MayOS notes.txt").write_text("local fixture")
    (home / "Documents" / "作品").mkdir()
    xdo("mousemove", 1632, 795)
    time.sleep(.25)
    title = (138, 0, 505, 47)
    desktop_title = frame().crop(title).tobytes()
    click(1, count)
    files = opened("MayOSFiles", 503)
    wait_for(lambda: "NEW_FOLDER" in run("xprop", "-id", files, "WM_PROTOCOLS"), "Missing file actions")
    time.sleep(.3)
    files_title = frame().crop(title).tobytes()
    assert files_title != desktop_title
    app_menu(files)
    key("Escape")
    wait_for(lambda: not visible() and active(files), "Escape lost Files")
    app_menu(files)
    mouse(850, 395)
    wait_for(lambda: not visible() and active(files), "Outside click lost Files")
    app_menu(files)
    key("Right", "Down", "Down", "Return")  # Go → Documents
    wait_for(lambda: not visible() and active(files), "Folder menu lost target")
    app_menu(files)
    xdo("mousemove", 230, 84)
    time.sleep(.25)
    frame(out, "Files-menu")
    row(0)
    xdo("type", "--clearmodifiers", "New project")
    key("Return")
    wait_for(lambda: (home / "Documents" / "New project").is_dir(), "Could not create folder")
    print("PASS native Files, keyboard Go, new folder, Escape and outside click", flush=True)

    original = geometry(files)
    app_menu(files)
    row(6)
    wait_for(lambda: geometry(files) == (0, 0, 1920, 1080), "Maximize failed")
    wait_for(lambda: "Height: 1\n" in info(), "Title bar obscured")
    xdo("mousemove", 170, 0)
    wait_for(lambda: "Height: 48" in info(), "No top-edge menu")
    app_menu(files)
    row(6)
    wait_for(lambda: geometry(files) == original, "Restore did not preserve geometry")
    app_menu(files)
    row(5)
    wait_for(lambda: "Iconic" in run("xprop", "-id", files, "WM_STATE") and active(shell), "Not minimized")
    xdo("mousemove", 1632, 795)
    wait_for(lambda: not visible("MayOS Menu Bar"), "Stale bar after minimize")
    click(1, count)
    wait_for(lambda: active(files), "Dock did not restore Files")
    assert clients("MayOSFiles") == [files]
    print("PASS full-size maximize, reveal, restore, minimize and existing Dock XID", flush=True)

    # A second Files window must not inherit a stale action, even if both
    # windows share their class and a single Dock icon.
    binary = Path(os.getenv("MAYOS_CI_BIN", "build/linux"))
    sibling = subprocess.Popen([binary / "mayos-files", home / "Desktop"])
    try:
        wait_for(lambda: len(clients("MayOSFiles")) == 2, "Missing second Files")
        other, = set(clients("MayOSFiles")) - {files}
        app_menu(other)
        xdo("windowactivate", "--sync", files)
        wait_for(lambda: not visible() and active(files), "Old window menu stayed open")
        app_menu(files)
        row(7)
        wait_for(lambda: clients("MayOSFiles") == [other], "Wrong Files client closed")
        xdo("windowactivate", "--sync", other)
        app_menu(other)
        row(7)
        assert sibling.wait(timeout=5) == 0
    finally:
        if sibling.poll() is None:
            sibling.terminate()
            sibling.wait(timeout=5)
    print("PASS same-class focus changes cancel stale menus and close only the selected XID", flush=True)

    image = home / "Pictures" / "MayOS.png"
    Image.new("RGB", (360, 230), "#789ca2").save(image)
    photos = subprocess.Popen([binary / "mayos-photos", image])
    try:
        viewer = opened("MayOSPhotos", 532)
        app_menu(viewer)
        row(3)
        wait_for(lambda: "125%" in xdo("getwindowname", viewer), "Zoom not applied")
        app_menu(viewer)
        row(6)
        wait_for(lambda: "90 deg" in xdo("getwindowname", viewer), "Rotate not applied")
        app_menu(viewer)
        row(9)
        assert photos.wait(timeout=5) == 0
    finally:
        if photos.poll() is None:
            photos.terminate()
            photos.wait(timeout=5)
    print("PASS Photos zoom and rotation dispatched to native handlers", flush=True)

    apps = Path(os.getenv("MAYOS_CI_APPS", "/usr/lib/mayos/apps"))
    clock = subprocess.Popen([apps / "mayos_clock.py"])
    try:
        window = opened("MayOSClock", 690)
        wait_for(lambda: "STOPWATCH" in run("xprop", "-id", window, "WM_PROTOCOLS"), "No Clock protocols")
        time.sleep(.35)
        before = frame().crop((710, 362, 1110, 510)).tobytes()
        app_menu(window)
        key("Down", "Down", "Return")
        wait_for(lambda: not visible() and frame().crop((710, 362, 1110, 510)).tobytes() != before,
                 "Clock did not switch to Stopwatch")
        app_menu(window)
        xdo("mousemove", 230, 132)
        time.sleep(.25)
        frame(out, "Clock-menu")
        key("Escape")
        wait_for(lambda: not visible(), "Clock menu stuck")
        xdo("mousemove", 1111, 700, "windowmove", "--sync", window, 761, 12)
        wait_for(lambda: geometry(window)[:2] == (761, 12), "Clock did not move")
        time.sleep(.25)
        app_menu(window)  # Clock is to the right of the actual, shorter bar.
        row(5)
        assert clock.wait(timeout=5) == 0
    finally:
        if clock.poll() is None:
            clock.terminate()
            clock.wait(timeout=5)
    xdo("mousemove", 1632, 795)
    wait_for(lambda: active(shell) and not visible("MayOS Menu Bar") and
             frame().crop(title).tobytes() == desktop_title, "Desktop title did not return")
    print("PASS Tk Clock menu, keyboard command, desktop fallback and 1080p", flush=True)


if __name__ == "__main__":
    main(exercise)
