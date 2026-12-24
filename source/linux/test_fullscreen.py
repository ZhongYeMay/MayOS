#!/usr/bin/python3
"""Full-screen regression on an isolated, installed 1920x1080 X11 desktop."""
from pathlib import Path
import re
import subprocess
import time

from ci_dock import active, click, clients, main, opened, run, wait_for, xdo
from test_focus_menu import app_menu, frame, info, mouse, visible

SCREEN = (0, 0, 1920, 1080)
BAR = "MayOS Menu Bar"
VIEWPORT = (0, 48, 1920, 1032)


def geometry(window):
    # xdotool may add the in-frame offset twice on reparenting WMs.
    data = run("xwininfo", "-id", window)
    return tuple(int(re.search(field + r":\s*(-?\d+)", data)[1]) for field in
                 ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height"))


def receiver(x, y):
    xdo("mousemove", x, y)
    return next(line for line in xdo("getmouselocation", "--shell").splitlines()
                if line.startswith("WINDOW="))


def state(window):
    return run("xprop", "-id", window, "_NET_WM_STATE")


def transition_finished():
    # The animated layer may disappear while xwininfo walks the tree.
    # Only trust a complete listing; otherwise retry on the next poll.
    tree = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True, timeout=5)
    return tree.returncode == 0 and "MayOS Fullscreen Transition" not in tree.stdout


def expect(window, full, bounds):
    wait_for(lambda: active(window) and geometry(window) == bounds and
             ("_NET_WM_STATE_FULLSCREEN" in state(window)) == full, "Incorrect WM state")
    # Wait for the end, but accept both reduced motion and non-Shape builds.
    wait_for(transition_finished, "Stuck transition")
    assert not visible() and active(window)
    if full and bounds == VIEWPORT:
        wait_for(lambda: visible(BAR) and "Height: 48" in info() and "Width: 1920" in info(),
                 "Full-screen bar is missing or collapsed")
        panel = receiver(176, 0)
        assert receiver(1561, 23) == panel
        app = receiver(960, 48)
        assert app != panel and receiver(960, 1011) == receiver(960, 1079) == app, "Clipped app edge"


def exercise(out, desk, firefox):
    count = 11 + int(firefox)
    click(1, count)
    files = opened("MayOSFiles", 405)
    wait_for(lambda: visible(BAR) and "Height: 48" in info(), "Missing Files bar")
    original = geometry(files)
    mouse(415, 21)
    wait_for(visible, "Missing Window menu")
    mouse(478, 228)
    expect(files, True, VIEWPORT)
    frame(out, "Files-full")
    mouse(1561, 22)
    wait_for(visible, "No notification panel")
    assert active(files)
    frame(out, "Files-notifications")
    xdo("key", "Escape")
    wait_for(lambda: not visible() and active(files), "Dismissal lost focus")
    app_menu(files)
    xdo("key", "Escape")
    wait_for(lambda: not visible() and active(files), "Menu lost focus")
    # The first toolbar row starts below the pinned bar. Perform a real
    # action rather than inferring that the button works from its pixels.
    mouse(316, 48 + 22)
    xdo("type", "--clearmodifiers", "Immersive")
    xdo("key", "Return")
    wait_for(lambda: (Path.home() / "Immersive").is_dir(), "Top row did not reach Files")
    mouse(415, 21)
    wait_for(visible, "Window menu unavailable in fullscreen")
    mouse(478, 228)
    expect(files, False, original)
    wait_for(lambda: visible(BAR) and "Height: 48" in info(), "Menu did not return")
    print("PASS native menu, toolbar click-through, focus and original bounds")

    mouse(415, 21)
    wait_for(visible, "Window menu did not reopen")
    xdo("key", "F11")
    expect(files, True, VIEWPORT)
    xdo("key", "F11")
    expect(files, False, original)
    xdo("mousemove", "--window", files, original[2] - 66, 18, "click", 1)
    wait_for(lambda: geometry(files) == SCREEN and "MAXIMIZED_VERT" in state(files), "No maximize")
    xdo("mousemove", 177, 0)
    wait_for(lambda: visible(BAR) and "Height: 48" in info(), "Maximize removed menu")
    xdo("mousemove", 800, 580, "key", "F11")
    expect(files, True, VIEWPORT)
    xdo("key", "F11")
    expect(files, False, SCREEN)
    assert "MAXIMIZED_VERT" in state(files)
    mouse(1920 - 66, 18)
    wait_for(lambda: geometry(files) == original, "Lost pre-maximize bounds")
    xdo("key", "alt+F4")
    wait_for(lambda: not clients("MayOSFiles"), "Could not close Files")
    print("PASS menu keyboard shortcut and maximize → full → maximize → normal")

    if firefox:
        click(10, count)
        browser = opened("firefox-esr", 405)
        time.sleep(1.5)
        normal = geometry(browser)
        xdo("key", "F11")
        expect(browser, True, VIEWPORT)
        app_menu(browser)
        xdo("key", "Escape")
        wait_for(lambda: not visible() and active(browser), "Browser lost focus")
        xdo("key", "F11")
        expect(browser, False, normal)
        xdo("key", "alt+F4")
        wait_for(lambda: not clients("firefox-esr"), "Could not close Firefox")
        print("PASS Firefox ESR native F11, menu and bottom-row input")

    shell = hex(int(desk))
    click(3, count)
    time.sleep(.3)
    xdo("key", "F11")
    expect(shell, True, SCREEN)
    xdo("mousemove", 1561, 22)
    time.sleep(.12)
    before = frame(out, "Terminal-full")
    mouse(1561, 22)
    # Exclude the synthetic pointer and any caret from the sample.
    area = (1430, 175, 1850, 400)
    wait_for(lambda: frame().crop(area).tobytes() != before.crop(area).tobytes(),
             "No status panel on the embedded desktop")
    xdo("key", "Escape")
    wait_for(lambda: frame().crop(area).tobytes() == before.crop(area).tobytes(),
             "Status panel stayed open")
    xdo("key", "F11")
    expect(shell, False, SCREEN)
    frame(out, "Terminal-restored")
    print("PASS embedded Terminal and desktop restoration")


if __name__ == "__main__":
    main(exercise)
