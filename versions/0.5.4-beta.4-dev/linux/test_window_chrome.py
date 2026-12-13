#!/usr/bin/python3
"""Exercise MayOS's installed launcher and window chrome inside an isolated 1080p X11 session."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from PIL import ImageGrab

BIN = Path(os.getenv("MAYOS_CI_BIN", "build/linux")).resolve()
OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)


def command(*args):
    return subprocess.check_output([str(arg) for arg in args], text=True, timeout=20).strip()


def x(*args):
    return command("xdotool", *args)


def until(predicate, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.07)
    raise AssertionError("X11 state not reached")


def window(name):
    return x("search", "--sync", "--onlyvisible", "--limit", 1, "--class", "^" + name + "$")


def frame(name=None):
    picture = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
    assert picture.size == (1920, 1080)
    if name:
        picture.save(OUT / (name + ".png"))
    return picture


def geometry(wid):
    attrs = dict(row.split("=", 1) for row in x("getwindowgeometry", "--shell", wid).splitlines())
    return tuple(int(attrs[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))


def click(wid, px, py, times=1):
    x("mousemove", "--window", wid, px, py, "click", "--repeat", times, 1)
    time.sleep(.2)


def cancel_close(wid, px, py):
    x("mousemove", "--window", wid, px, py, "mousedown", 1, "sleep", ".08",
      "mousemove", "--window", wid, px - 130, py + 65, "mouseup", 1)
    time.sleep(.2)


def launch(name):
    x("windowactivate", "--sync", desktop, "key", "Super_L")
    time.sleep(.23)
    x("type", "--clearmodifiers", name)
    time.sleep(.15)
    x("key", "Return")
    time.sleep(.25)


def active(wid):
    until(lambda: hex(int(wid)) in command("xprop", "-root", "_NET_ACTIVE_WINDOW"))


def compact_strip(picture, left, top, width):
    # Both native X11 clients and logical desktop windows occupy the same
    # 36 physical pixels at 1080p. No caption or button should hit the rule.
    for px in (left + width // 2, left + width - 30):
        assert picture.getpixel((px, top + 34))[:3] == (16, 16, 19)
        assert picture.getpixel((px, top + 35))[:3] == (53, 53, 60)
    for offset in (102, 66, 30):
        cx, cy = left + width - offset, top + 18
        icon = picture.crop((cx - 9, cy - 9, cx + 9, cy + 9))
        assert icon.getextrema()[0][1] > 100, (left, top, width, offset)


def chrome(wid, klass, query=None):
    active(wid)
    properties = command("xprop", "-id", wid, "WM_CLASS", "_NET_FRAME_EXTENTS")
    assert '"' + klass + '"' in properties and "= 0, 0, 0, 0" in properties, properties
    original = geometry(wid)
    assert original[1] >= 48 and original[1] + original[3] <= 960, original
    time.sleep(.2)  # MapNotify can precede the client's first paint.
    compact_strip(frame(), *original[:3])
    click(wid, original[2] - 66, 18)
    until(lambda: geometry(wid)[2:] == (1920, 1080))
    click(wid, 1920 - 66, 18)
    until(lambda: geometry(wid) == original)
    click(wid, 150, 18, times=2)
    until(lambda: geometry(wid)[2:] == (1920, 1080))
    click(wid, 1920 - 66, 18)
    until(lambda: geometry(wid) == original)
    click(wid, original[2] - 102, 18)
    until(lambda: "Iconic" in command("xprop", "-id", wid, "WM_STATE"))
    if query:
        launch(query)
    else:
        x("windowactivate", "--sync", wid)
    active(wid)
    assert geometry(wid) == original
    cancel_close(wid, original[2] - 30, 18)
    active(wid)
    assert geometry(wid) == original
    click(wid, original[2] - 30, 18)
    until(lambda: hex(int(wid)) not in command("xprop", "-root", "_NET_CLIENT_LIST"))
    print("PASS", klass, "identity, maximize, double-click, restore, minimize, focus, cancel-close, close", flush=True)


def mkdir_in_files(parent):
    x("key", "ctrl+n")
    x("type", "--clearmodifiers", "Created")
    x("key", "Return")
    until(lambda: (parent / "Created").is_dir())


def test_files(home):
    launch("files")
    files = window("MayOSFiles")
    active(files)
    mkdir_in_files(home)
    x("windowactivate", "--sync", desktop)
    click(desktop, 263, 22)
    frame("MayOS-Go-1080p")
    x("key", "Down", "Down", "Return")
    active(files)
    mkdir_in_files(home / "Documents")
    launch("trash")
    active(files)
    frame("MayOS-Trash-1080p")
    x("key", "Down", "ctrl+c")
    click(files, 85, 101)
    x("key", "ctrl+v")
    until(lambda: (home / "Recovered.txt").is_file())
    assert (home / "Recovered.txt").read_text() == "local fixture"
    print("PASS Files: Launchpad, Go → Documents, same-client Trash, copy out", flush=True)
    chrome(files, "MayOSFiles", "files")
    assert command("xdg-mime", "query", "default", "inode/directory") == "org.mayos.Files.desktop"
    process = subprocess.Popen(["xdg-open", str(home / "Desktop")])
    files = window("MayOSFiles")
    active(files)
    mkdir_in_files(home / "Desktop")
    click(files, geometry(files)[2] - 30, 18)
    assert process.wait(8) == 0
    print("PASS XDG directory → native Files", flush=True)


def test_internal(name, x0, y0, width):
    # Internal windows use the 1280×720 desktop's logical coordinates.
    def at(x1, y1, count=1):
        click(desktop, x1 * 3 // 2, y1 * 3 // 2, count)
        time.sleep(.3)

    def focus(value):
        messages = (OUT / "windows.log").read_text().split("active application menu: ")
        return messages[-1].startswith(value + "\n")

    def maximized():
        # Sample the center divider, away from the desktop-rendered cursor.
        return frame().getpixel((1032, 119))[:3] == (53, 53, 60)

    x("windowactivate", "--sync", desktop, "mousemove", 1600, 920)
    launch(name)
    until(lambda: focus(name), 18)
    time.sleep(.45)
    picture = frame("MayOS-" + name + "-1080p")
    compact_strip(picture, x0 * 3 // 2, y0 * 3 // 2, width * 3 // 2)
    assert not maximized()
    at(x0 + width - 44, y0 + 12)
    until(maximized)
    at(112 + 1152 - 44, 68)
    until(lambda: not maximized())
    at(x0 + 160, y0 + 12, 2)
    until(maximized)
    at(112 + 160, 68, 2)
    until(lambda: not maximized())
    at(x0 + width - 68, y0 + 12)
    until(lambda: focus("desktop"))
    launch(name)
    until(lambda: focus(name))
    cancel_close(desktop, (x0 + width - 20) * 3 // 2, (y0 + 12) * 3 // 2)
    assert focus(name)
    at(x0 + width - 20, y0 + 12)
    until(lambda: focus("desktop"))
    print("PASS", name, "internal minimize, raise, maximize/restore, double-click, cancel-close and close", flush=True)


def test_focus(spawn):
    # Multiple documents of one app must restore the user's last active window.
    app_dir = Path(os.getenv("MAYOS_CI_APPS", "/usr/lib/mayos/apps"))
    first = spawn(app_dir / "mayos_clock.py")
    w1 = window("MayOSClock")
    active(w1)
    second = spawn(app_dir / "mayos_clock.py")
    ids = lambda: set(x("search", "--class", "^MayOSClock$").splitlines())
    until(lambda: len(ids()) == 2)
    w2, = ids() - {w1}
    active(w2)
    for target in (w1, w2):
        x("windowactivate", "--sync", target)
        time.sleep(.35)
        launch("clock")
        active(target)
    for wid, process in ((w2, second), (w1, first)):
        x("windowactivate", "--sync", wid, "key", "alt+F4")
        assert process.wait(5) == 0
    print("PASS two same-class clients retain last active identity", flush=True)

    # A class-only fixture, not a live browser. No Firefox profile or web access.
    dummy = spawn(sys.executable, "-B", "-c", "import tkinter as tk; "
                  "r=tk.Tk(className='Firefox-esr'); r.title('Browser class fixture'); r.mainloop()")
    other = x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^Browser class fixture$")
    active(other)
    original = command("xprop", "-id", other, "WM_CLASS", "_NET_FRAME_EXTENTS")
    assert "firefox-esr" in original.lower() and "= 0, 0, 0, 0" not in original
    launch("clock")
    clock = window("MayOSClock")
    active(clock)
    assert command("xprop", "-id", other, "WM_CLASS", "_NET_FRAME_EXTENTS") == original
    x("key", "alt+F4")
    x("windowactivate", "--sync", other, "key", "alt+F4")
    assert dummy.wait(5) == 0
    print("PASS Firefox-esr class fixture retains normal WM decorations", flush=True)


def run(home):
    global desktop
    for directory in ("Documents", "Desktop", ".local/share/applications", ".config",
                      ".local/share/Trash/files", "Pictures", "Downloads"):
        (home / directory).mkdir(parents=True, exist_ok=True)
    (home / ".local/share/Trash/files/Recovered.txt").write_text("local fixture")
    shutil.copy("linux/installed/mayos-mimeapps.list", home / ".config/")
    shutil.copy("linux/installed/org.mayos.Files.desktop", home / ".local/share/applications/")
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                      XDG_DATA_HOME=str(home / ".local/share"), XDG_CURRENT_DESKTOP="MayOS",
                      PATH=f"{BIN}:{os.environ['PATH']}")
    with (OUT / "windows.log").open("w") as log:
        def spawn(*args):
            process = subprocess.Popen(args, stdout=log, stderr=log)
            processes.append(process)
            return process

        processes = []
        try:
            spawn("openbox", "--sm-disable")
            until(lambda: "(WINDOW)" in command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
            time.sleep(.65)  # Openbox publishes its check window before it starts managing clients.
            spawn(BIN / "mayos-desktop-installed")
            desktop = x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^MayOS Desktop$")
            until(lambda: "desktop ready" in (OUT / "windows.log").read_text())
            test_files(home)
            for query, klass in [("player", "MayOSMediaPlayer"), ("clock", "MayOSClock"),
                                 ("paint", "MayOSPaint"), ("pdf", "MayOSPDFReader")]:
                launch(query)
                chrome(window(klass), klass, query)
            for program, klass in [("mayos-photos", "MayOSPhotos"), ("mayos-archive", "MayOSArchive")]:
                process = spawn("build/linux/" + program)
                chrome(window(klass), klass)
                assert process.wait(6) == 0
            test_focus(spawn)
            test_internal("terminal", 290, 136, 700)
            test_internal("settings", 228, 128, 824)
            assert "Traceback" not in (OUT / "windows.log").read_text()
        except BaseException:
            frame("failure")
            raise
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-windows-") as tmp:
        run(Path(tmp))
