#!/usr/bin/python3
"""Installed display safety on a dedicated 1080p Xvfb, never a live desktop.
Pass --test-xvfb-randr only on a two-mode, disposable test display as in README.
All GUI changes below are made through the real MayOS shell. No host config writes.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import sys
import tempfile
import time

from test_settings import click, keys, prefs, process, ui


@contextmanager
def desktop(name):
    log = ui.OUT / (name + ".log")
    with process(ui.BIN / "mayos-desktop-installed", log) as app:
        ui.until(lambda: "desktop ready" in log.read_text())
        ui.desktop = ui.x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^MayOS Desktop$")
        ui.launch("settings")
        ui.until(lambda: "active application menu: settings" in log.read_text())
        keys("Down")
        yield app, log
        assert "verification failed" not in log.read_text()
        assert "MayOS X11 error" not in log.read_text()


def count(log, message, expected):
    ui.until(lambda: log.read_text().count(message) == expected)


def size(width, height):
    return (ui.x("getdisplaygeometry") == f"{width} {height}" and
            ui.geometry(ui.desktop) == (0, 0, width, height))


def at_1080p():
    ui.until(lambda: size(1920, 1080))
    time.sleep(.25)


def at_720p():
    ui.until(lambda: size(1280, 720))
    time.sleep(.25)


def picture(name):
    ui.x("mousemove", 1760, 894)
    time.sleep(.22)
    return ui.frame(name + "-1080p")


def scale_checks(profile):
    with desktop("scale") as (app, log):
        picture("01-Display")
        click(810, 385)  # Fit
        count(log, "scale preview started", 1)
        picture("02-Confirm")
        keys("F11", "Down", "Return")  # modal; Revert is the safe default
        count(log, "display preview reverted", 1)
        assert "fullscreen entered" not in log.read_text()
        click(670, 385)  # 100%, real canvas now centered at (+320, +180)
        count(log, "scale preview started", 2)
        picture("03-One-to-one")
        ui.click(ui.desktop, 320 + 555, 180 + 403)
        count(log, "display preview reverted", 2)
        click(670, 385)
        keys("Escape")
        count(log, "display preview reverted", 3)
        click(810, 385)
        keys("Tab", "Return")
        count(log, "display preview accepted", 1)
        committed = prefs(profile)
        assert committed[-1] >> 16 == 2
        click(670, 385)
        count(log, "scale preview started", 5)
        with process(ui.BIN / "mayos-files", ui.OUT / "files.log") as files:
            ui.active(ui.window("MayOSFiles"))
            count(log, "display preview reverted", 4)
            keys("alt+F4")
            assert files.wait(timeout=6) == 0
        ui.active(ui.desktop)
        started = time.monotonic()
        click(670, 385)
        count(log, "scale preview started", 6)
        assert prefs(profile) == committed, "temporary scale reached disk"
        ui.until(lambda: log.read_text().count("display preview reverted") == 5, timeout=18)
        elapsed = time.monotonic() - started
        assert 14.7 <= elapsed < 18, elapsed
        picture("04-After-timeout")
        click(670, 385)
        count(log, "scale preview started", 7)
        app.kill()
        app.wait(timeout=5)
        assert prefs(profile) == committed
    with desktop("restart") as (_, log):
        assert "desktop preferences applied" in log.read_text()
        click(810, 385)  # current choice is a no-op
        assert "scale preview started" not in log.read_text()
        click(1172, 590)  # desktop, not Settings
        click(225, 16)  # View
        click(265, 119)  # Use automatic scaling
        count(log, "scale preview started", 1)
        keys("Escape")
        count(log, "display preview reverted", 1)
        assert prefs(profile) == committed
    print(f"PASS scale: modal, default, Esc, buttons, Tab, focus, {elapsed:.2f}s timeout, "
          "profile CRC after SIGKILL, restart, View menu", flush=True)


def resolution_checks():
    with desktop("resolution") as (app, log):
        click(690, 497)
        at_720p()
        keys("Escape")
        at_1080p()
        count(log, "display preview reverted", 1)
        click(527, 497)
        at_720p()
        ui.click(ui.desktop, 725, 403)
        count(log, "display preview accepted", 1)
        assert size(1280, 720)
        ui.click(ui.desktop, 690, 497)
        at_1080p()
        picture("05-Output-preview")
        click(725, 403)
        count(log, "display preview accepted", 2)
        started = time.monotonic()
        click(690, 497)
        at_720p()
        app.send_signal(signal.SIGSTOP)  # the shell's own timers cannot run
        try:
            ui.until(lambda: ui.x("getdisplaygeometry") == "1920 1080", timeout=18)
        finally:
            app.send_signal(signal.SIGCONT)
        elapsed = time.monotonic() - started
        assert 14.7 <= elapsed < 18, elapsed
        at_1080p()
        count(log, "display preview reverted", 2)
        click(690, 497)
        at_720p()
        app.kill()
        app.wait(timeout=5)
        ui.until(lambda: ui.x("getdisplaygeometry") == "1920 1080", timeout=5)
    print(f"PASS RandR: 1080p / 720p, Esc, Keep both ways, {elapsed:.2f}s with shell "
          "suspended, rollback after SIGKILL", flush=True)


def run(home):
    if "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("Use a fresh, private Xvfb display")
    assert ui.x("getdisplaygeometry") == "1920 1080"
    modes = "--test-xvfb-randr" in sys.argv[2:]
    if modes:
        query = ui.command("xrandr", "--query")
        if "screen connected 1920x1080+0+0" not in query or "1280x720" not in query:
            raise SystemExit("Prepare the isolated two-mode Xvfb fixture as described in README")
    profile = home / "profile"
    profile.mkdir(mode=0o700)
    (profile / ".mayos-profile-enabled").write_text("MayOS-Profile-v1\n")
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                      XDG_DATA_HOME=str(home / ".local/share"), XDG_CURRENT_DESKTOP="MayOS",
                      MAYOS_PROFILE_DIR=str(profile))
    with process("openbox", ui.OUT / "openbox.log", "--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.6)
        scale_checks(profile)
        if modes:
            resolution_checks()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-display-") as tmp:
        run(Path(tmp))
