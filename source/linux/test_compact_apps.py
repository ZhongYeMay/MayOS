#!/usr/bin/python3
"""Exercise the installed compact client areas, without changing system scaling."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

import test_window_chrome as desktop


def verify(log):
    x, frame, until = desktop.x, desktop.frame, desktop.until

    def at(px, py):
        desktop.click(desktop.desktop, px * 3 // 2, py * 3 // 2)

    def launch(query, name):
        desktop.launch(query)
        until(lambda: log.read_text().split("active application menu: ")[-1].startswith(name + "\n"))
        time.sleep(.45)

    launch("calc", "calculator")
    # 2 + 3 = by clicking the compact keypad. Compare only the result field with
    # the same result entered from the keyboard, excluding pointer/history.
    result = (900, 325, 975, 376)
    before = frame().crop(result).tobytes()
    for col, row in ((1, 3), (3, 3), (2, 3), (3, 4)):
        at(394 + 31 + col * 69, 112 - 19 + 178 + 18 + row * 42)
    time.sleep(.25)
    total = frame("MayOS-Calculator-1080p").crop(result).tobytes()
    assert total != before
    x("key", "c", "5")
    time.sleep(.3)
    assert frame().crop(result).tobytes() == total
    print("PASS Calculator: click 2 + 3 = matches keyboard 5", flush=True)
    launch("task", "task-manager")
    for row, name in ((1, "Memory"), (3, "Network"), (0, "CPU")):
        at(145, 56 + 24 + 49 + row * 69 + 29)
        until(lambda: "MayOS Task Manager: showing " + name in log.read_text())
    frame("MayOS-TaskManager-1080p")
    print("PASS Task Manager: Memory, Network, CPU on compact grid", flush=True)
    launch("editor", "editor")
    frame("MayOS-Editor-1080p")
    # Use only a temporary MayFS RAM session. No disk or profile is opened.
    assert "RAM filesystem" in log.read_text()
    at(315 + 22 + 6 * 7, 112 - 19 + 116 + 10)
    x("key", "Home", "Right", "End", "Left")
    launch("terminal", "terminal")
    x("type", "--clearmodifiers", "help")
    x("key", "Return")
    time.sleep(.45)
    frame("MayOS-Terminal-1080p")
    launch("settings", "settings")
    at(300, 368)  # Appearance
    time.sleep(.4)
    first = frame("MayOS-Personalization-1080p")
    at(300, 502)  # About
    time.sleep(.4)
    second = frame("MayOS-About-1080p")
    box = (800, 300, 1450, 700)
    assert first.crop(box).tobytes() != second.crop(box).tobytes()
    assert first.crop((360, 194, 1560, 228)).tobytes() == second.crop((360, 194, 1560, 228)).tobytes()
    print("PASS Editor and Terminal launch; Settings tabs change body but not title", flush=True)


def main(home):
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                      XDG_DATA_HOME=str(home / ".local/share"), XDG_CURRENT_DESKTOP="MayOS")
    log = desktop.OUT / "content.log"
    with log.open("w") as output:
        wm = app = None
        try:
            wm = subprocess.Popen(["openbox", "--sm-disable"], stdout=output, stderr=output)
            desktop.until(lambda: "(WINDOW)" in desktop.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
            time.sleep(.65)
            app = subprocess.Popen([desktop.BIN / "mayos-desktop-installed"], stdout=output, stderr=output)
            desktop.until(lambda: "desktop ready" in log.read_text())
            desktop.desktop = desktop.x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^MayOS Desktop$")
            verify(log)
        except BaseException:
            desktop.frame("failure")
            raise
        finally:
            for process in (app, wm):
                if process and process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-density-") as temp:
        main(Path(temp))
