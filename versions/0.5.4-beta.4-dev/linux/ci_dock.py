#!/usr/bin/env python3
"""Exercise the installed Dock in a fresh, private 1920x1080 X11 session."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageGrab


def run(*args):
    return subprocess.check_output(list(map(str, args)), text=True, timeout=12).strip()


def xdo(*args):
    return run("xdotool", *args)


def wait_for(test, reason, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = test()
        if result:
            return result
        time.sleep(.08)
    raise AssertionError(reason)


def clients(name):
    ids = re.findall("0x[0-9a-f]+", run("xprop", "-root", "_NET_CLIENT_LIST"))
    matches = []
    for window in ids:
        # A client may disappear between the root query and WM_CLASS.
        prop = subprocess.run(["xprop", "-id", window, "WM_CLASS"], capture_output=True,
                              timeout=3, text=True)
        if prop.stdout.strip().lower().endswith(f'"{name.lower()}"'):
            matches.append(window)
    return matches


def active(window):
    return run("xprop", "-root", "_NET_ACTIVE_WINDOW").endswith(" " + window)


def opened(name, left=495):
    window = wait_for(lambda: clients(name), f"Not launched: {name}")[0]
    wait_for(lambda: active(window), f"Not focused: {name}")
    # Keep even large windows clear of the Dock and its context menu.
    if name == "firefox-esr":
        xdo("windowsize", window, 1050, 635)
    xdo("windowmove", window, left, 125)
    print(name, window, run("xprop", "-id", window, "WM_CLASS"), flush=True)
    return window


def physical(coord):
    # First screen pixel mapping to this MayOS logical coordinate.
    return (coord * 3 + 1) // 2


def center(slot, count):
    return (1280 - (30 + count * 57)) // 2 + 34 + slot * 57 + (14 if slot == count - 1 else 0)


def click(slot, count, row=None):
    x = physical(center(slot, count))
    xdo("mousemove", x, physical(674), "click", 1 if row is None else 3)
    if row is not None:
        time.sleep(.15)
        xdo("mousemove", x, physical(551 + row * 30), "click", 1)
    xdo("mousemove", 1730, 78)


def markers(out, count, expected, filename=None):
    # Check the rendered strip, not just WM_STATE. Idle pins have no mark,
    # minimized clients have a dash, focused dots have the active tile.
    def check():
        frame = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        assert frame.size == (1920, 1080), frame.size
        actual = {}
        for slot in range(count):
            x = center(slot, count)

            def color(offset, y=702):
                return frame.getpixel((physical(x + offset), physical(y)))

            if color(0) == color(10):
                continue
            if color(4) == color(0):
                actual[slot] = "minimized"
            else:
                actual[slot] = "active" if color(0, 650) != color(10) else "running"
        if actual != expected:
            return False
        if filename:
            frame.save(out / f"{filename}-1080p.png")
        return True

    if filename:
        time.sleep(.35)
    wait_for(check, f"Dock markers did not settle: {expected}", 5)


def check_paint_close(out, desk, count):
    """The desktop must never bury Paint's save prompt after a Dock click."""
    xdo("windowactivate", "--sync", desk, "key", "Super_L")
    time.sleep(.3)
    xdo("type", "--clearmodifiers", "paint")
    time.sleep(.25)
    xdo("key", "Return")
    paint = opened("MayOSPaint")
    slot = count - 1
    markers(out, count + 1, {slot: "active"})
    xdo("mousemove", "--window", paint, 267, 246, "mousedown", 1,
        "mousemove", "--window", paint, 455, 344, "mouseup", 1)

    for minimized in (False, True):
        if minimized:
            click(slot, count + 1, 1)
            markers(out, count + 1, {slot: "minimized"})
        click(slot, count + 1, 2)
        prompt = wait_for(lambda: clients("Dialog"), "Paint skipped confirmation")[0]
        wait_for(lambda: active(prompt), "Save confirmation hidden behind desktop")
        assert run("xprop", "-id", prompt, "WM_TRANSIENT_FOR").endswith(" " + paint)
        if not minimized:
            click(slot, count + 1, 2)
            wait_for(lambda: active(prompt), "Dock did not raise existing confirmation")
            assert clients("Dialog") == [prompt]
        xdo("key", "Escape")
        wait_for(lambda: active(paint) and not clients("Dialog"), "Cancel lost Paint")
        assert clients("MayOSPaint") == [paint]

    target = Path.home() / "Pictures" / "Marked.png"
    xdo("key", "ctrl+s")
    chooser = wait_for(lambda: clients("TkFDialog"), "Missing save chooser")[0]
    wait_for(lambda: active(chooser), "Save chooser not focused")
    time.sleep(.3)
    xdo("key", "Home", "shift+End", "BackSpace")
    xdo("type", "--clearmodifiers", target)
    xdo("key", "Return")
    wait_for(lambda: target.is_file() and active(paint), "Paint did not save")
    with Image.open(target) as saved:
        assert saved.size == (960, 540) and saved.getextrema()[0][0] < 150, "Stroke lost"
    click(slot, count + 1, 2)
    wait_for(lambda: not clients("MayOSPaint"), "Saved Paint did not close")
    assert not clients("Dialog")
    markers(out, count, {})
    print("PASS Paint Dock close, repeated close, minimize, cancel, save and clean close", flush=True)


def check_layering(out, desk, files, count):
    """Bare desktop clicks should not cover normal adjacent app windows."""
    shell = hex(int(desk))
    xdo("windowsize", files, 836, 500, "windowmove", files, 65, 125)
    click(7, count)
    photos = opened("MayOSPhotos", 976)

    def stacked(above):
        order = re.findall("0x[0-9a-f]+", run("xprop", "-root", "_NET_CLIENT_LIST_STACKING"))
        return all(w in order for w in (shell, files, photos)) and all(
            (order.index(shell) > order.index(w)) == above for w in (files, photos))

    markers(out, count, {1: "running", 7: "active"})
    wait_for(lambda: stacked(False), "Desktop covered Files after Photos launch")
    xdo("mousemove", 117, 898, "click", 1)
    wait_for(lambda: active(shell) and stacked(False), "Wallpaper covered visible apps")
    xdo("key", "Super_L")
    wait_for(lambda: stacked(True), "Launcher hidden behind apps")
    xdo("key", "Escape")
    wait_for(lambda: stacked(False), "Closing launcher covered apps")
    click(1, count)
    wait_for(lambda: active(files) and stacked(False), "Files activation covered Photos")
    click(7, count, 2)
    wait_for(lambda: not clients("MayOSPhotos"), "Photos not closed via Dock")
    xdo("windowsize", files, 1020, 610, "windowmove", files, 165, 125)
    print("PASS adjacent Files/Photos, wallpaper, launcher layering and return", flush=True)


def exercise(out, desk, firefox):
    # Standard installed image: Photos, Screenshot and Archives are pinned.
    count = 11 + int(firefox)
    markers(out, count, {})
    click(1, count)
    files = opened("MayOSFiles", 165)
    markers(out, count, {1: "active"})
    click(1, count, 1)
    wait_for(lambda: "Iconic" in run("xprop", "-id", files, "WM_STATE"), "Files not minimized")
    markers(out, count, {1: "minimized"})
    click(1, count, 0)
    wait_for(lambda: active(files), "Files not restored")
    assert clients("MayOSFiles") == [files]
    print("PASS native Files pin, minimize and restore", flush=True)
    check_layering(out, desk, files, count)

    xdo("windowactivate", desk)
    wait_for(lambda: active(hex(int(desk))), "Desktop not focused")
    xdo("key", "Super_L")
    time.sleep(.25)
    xdo("type", "--clearmodifiers", "player")
    time.sleep(.2)
    xdo("key", "Return")
    player = opened("MayOSMediaPlayer", 740)
    count += 1
    slot = count - 2
    markers(out, count, {1: "running", slot: "active"})
    xdo("windowminimize", files)  # Background WM_STATE changes without a focus change.
    markers(out, count, {1: "minimized", slot: "active"}, "Dock-Player")
    click(1, count)
    wait_for(lambda: active(files), "Files not activated")
    markers(out, count, {1: "active", slot: "running"})
    click(slot, count, 1)
    wait_for(lambda: "Iconic" in run("xprop", "-id", player, "WM_STATE"), "Player not minimized")
    click(1, count)
    markers(out, count, {1: "active", slot: "minimized"}, "Dock-Files")
    click(slot, count)
    wait_for(lambda: active(player), "Player not restored")
    assert clients("MayOSMediaPlayer") == [player]
    markers(out, count, {1: "running", slot: "active"})
    click(slot, count, 2)
    wait_for(lambda: not clients("MayOSMediaPlayer"), "Player not closed")
    count -= 1
    click(1, count)
    markers(out, count, {1: "active"})
    click(1, count, 2)
    wait_for(lambda: not clients("MayOSFiles"), "Files not closed")
    markers(out, count, {})
    print("PASS Super search, per-app marker, background minimize, focus, restore and close", flush=True)

    # An externally started second document must not insert a second icon.
    apps = Path(os.environ.get("MAYOS_CI_APPS", "/usr/lib/mayos/apps"))
    clock = apps / "mayos_clock.py"
    processes = []
    try:
        for i in range(2):
            processes.append(subprocess.Popen([clock]))
            wait_for(lambda: len(clients("MayOSClock")) == i + 1, "Missing clock")
        windows = clients("MayOSClock")
        xdo("windowmove", windows[0], 240, 170, "windowmove", windows[1], 900, 170)
        xdo("windowactivate", windows[0])
        wait_for(lambda: active(windows[0]), "First clock not focused")
        markers(out, count + 1, {count - 1: "active"})
        click(count - 1, count + 1, 2)
        wait_for(lambda: clients("MayOSClock") == [windows[1]], "Wrong document closed")
        click(count - 1, count + 1)
        wait_for(lambda: active(windows[1]), "Remaining document not activated")
        markers(out, count + 1, {count - 1: "active"})
        click(count - 1, count + 1, 2)
        wait_for(lambda: not clients("MayOSClock"), "Clock not closed")
        markers(out, count, {})
        print("PASS two windows, one transient slot until the last window closes", flush=True)
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=5)

    check_paint_close(out, desk, count)

    if firefox:
        click(10, count)
        browser = opened("firefox-esr", 405)
        markers(out, count, {10: "active"})
        click(10, count, 1)
        wait_for(lambda: "Iconic" in run("xprop", "-id", browser, "WM_STATE"), "Firefox not minimized")
        click(10, count)
        wait_for(lambda: active(browser), "Firefox not restored")
        assert clients("firefox-esr") == [browser]
        click(10, count, 2)
        wait_for(lambda: not clients("firefox-esr"), "Firefox not closed")
        print("PASS Firefox ESR identity, minimize, activate and close", flush=True)


def main(session=None):
    if "(WINDOW)" in run("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"):
        sys.exit("Start a private Xvfb session, not an existing desktop.")
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    binary = os.environ.get("MAYOS_CI_DESKTOP", "build/linux/mayos-desktop-installed")
    firefox = os.access(os.environ.get("MAYOS_CI_FIREFOX", "/usr/bin/firefox-esr"), os.X_OK)
    with tempfile.TemporaryDirectory() as home, (out / "desktop.log").open("w") as log:
        os.environ.update(HOME=home, XDG_DATA_HOME=home + "/.local/share", XDG_CONFIG_HOME=home + "/.config",
                          XDG_CURRENT_DESKTOP="MayOS")
        for folder in ("Documents", "Downloads", "Pictures", "Videos"):
            (Path(home) / folder).mkdir()
        wm = subprocess.Popen(["openbox", "--sm-disable"], stdout=log, stderr=log)
        try:
            wait_for(lambda: "(WINDOW)" in run("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"), "No WM")
            desktop = subprocess.Popen([binary], stdout=log, stderr=log)
            try:
                wait_for(lambda: "desktop ready" in (out / "desktop.log").read_text(), "No desktop")
                desk = xdo("search", "--sync", "--onlyvisible", "--name", "^MayOS Desktop$")
                time.sleep(.5)
                (session or exercise)(out, desk, firefox)
                xdo("windowactivate", "--sync", desk, "key", "alt+F4")
                assert desktop.wait(timeout=8) == 0
            finally:
                if desktop.poll() is None:
                    desktop.kill()
                    desktop.wait(timeout=5)
        finally:
            wm.terminate()
            wm.wait(timeout=5)


if __name__ == "__main__":
    main()
