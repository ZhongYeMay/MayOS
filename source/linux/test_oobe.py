#!/usr/bin/python3
"""Installed first-run tests on private 1920x1080 Xvfb; no disk or root access."""
from contextlib import contextmanager
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time

from test_settings import click, keys, prefs, process, ui
from test_desktop_clock import record

REQUEST = "MayOS-OOBE-v1"


def profile(root, name, enabled=True):
    directory = root / name
    directory.mkdir(mode=0o700)
    if enabled:
        (directory / ".mayos-profile-enabled").write_text("MayOS-Profile-v1\n")
    os.environ["MAYOS_PROFILE_DIR"] = str(directory)
    return directory


@contextmanager
def start(name, request=REQUEST, expected="welcome"):
    os.environ["MAYOS_FIRST_RUN"] = request
    log = ui.OUT / (name + ".log")
    with process(ui.BIN / "mayos-desktop-installed", log):
        def check(page, screenshot=None):
            marker = "MayOS OOBE: " + page if page else "MayOS: desktop ready"
            ui.until(lambda: marker in log.read_text())
            if screenshot:
                ui.x("mousemove", 1730, 908)
                time.sleep(.25)
                ui.frame(screenshot + "-1080p")
        check(expected)
        if not expected:
            assert "MayOS OOBE:" not in log.read_text(), name
        ui.desktop = ui.x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^MayOS Desktop$")
        ui.active(ui.desktop)
        yield check, log
        time.sleep(.3)  # Avoid terminating the client inside its first XPutImage.


def not_saved(directory):
    snapshots = list(directory.glob("desktop-state-*.bin"))
    assert len(snapshots) == 1
    assert struct.unpack_from("<I", snapshots[0].read_bytes(), 28)[0] == 0


def exercise(root):
    profile(root, "unmarked", False)
    with start("ram", expected=None):
        pass
    for number, token in enumerate(("", "MayOS-OOBE-v10")):
        profile(root, "existing" + str(number))
        with start("legacy" + str(number), token, None):
            pass
    print("PASS ordinary startup, unmarked profile, nonmatching opt-in", flush=True)

    p = profile(root, "first")
    with start("interrupted") as (check, log):
        keys("Return", "Return", "Right", "Return")
        check("time")
        not_saved(p)
    with start("detailed") as (check, log):
        check("welcome", "01-Welcome")
        click(962, 525)
        check("account", "02-Account")
        keys("Return")
        check("language", "03-Language")
        keys("Right", "Return")
        check("time", "04-Time")
        keys("Right", "Down", "Right", "Return")
        check("network", "05-Network")
        keys("r", "Return")
        check("appearance", "06-Appearance")
        keys("Left")  # Brand only; every wallpaper shares the classic theme.
        check("appearance", "06b-Brand-Off")
        keys("Return")
        check("pointer", "07-Pointer")
        click(927, 264)
        keys("Down", "Right", "Return")
        check("updates", "08-Updates")
        keys("Right", "Return")
        check("review", "09-Review")
        not_saved(p)
        # Block the temp path. No success message or partial committed record.
        blocker = p / "desktop-state.tmp"
        blocker.mkdir()
        keys("Return")
        check("save failed", "09b-Retry")
        assert "MayOS OOBE: saved" not in log.read_text()
        not_saved(p)
        blocker.rmdir()
        keys("Return")
        check("saved", "10-Saved")
        assert prefs(p) == (1, 0, 5, 2, 0, 0x101), prefs(p)
        assert record(p) == b"MAYTIME1\n0851"
        assert len(list(p.glob("desktop-state-*.bin"))) == 2
        keys("Return")
        check(None)
        ui.until(lambda: "active application menu: settings" in log.read_text())
        check(None, "11-Updates")
    with start("second", expected=None) as (check, log):
        assert "desktop preferences applied" in log.read_text()
        assert "display language loaded: en-US" in log.read_text()
        assert "clock preferences restored" in log.read_text()
        assert "active application menu: settings" not in log.read_text()
        check(None, "12-Second-boot")
    print("PASS interrupted first run, all screens, write failure + retry, CRC, relaunch, one-time updates", flush=True)

    p = profile(root, "quick")
    with start("quick") as (check, log):
        keys("Down", "Return", "Return")
        check("review")
        keys("Escape", "Return", "Return")
        check("saved")
        assert "MayOS OOBE: language" not in log.read_text()
        assert prefs(p) == (1, 0, 5, 0, 1, 0x100), prefs(p)
        assert record(p) == b"MAYTIME1\n0810"
        keys("Return")
        check(None, "13-Recommended")
    print("PASS recommended defaults, back and offline desktop", flush=True)


def marker_checks(root):
    # Exercise just the unprivileged initialization, never the mount or
    # provisioning code. Substitute our test uid/gid, not the real HOME.
    text = (Path(__file__).parent / "installed/mount-home").read_text()
    script = text.split("runuser -u mayos -- sh -eu -c '", 1)[1].split("\n'\nstate=", 1)[0]
    script = script.replace("1000:1000:", f"{os.getuid()}:{os.getgid()}:")

    def prepare():
        subprocess.run(["sh", "-eu", "-c", script], env=dict(os.environ, HOME=str(root)), check=True)

    directory = root / ".mayos-desktop"
    marker = directory / ".mayos-profile-enabled"
    prepare()
    assert marker.read_bytes() == b"MayOS-Profile-v1\n"
    before = marker.stat().st_ino
    prepare()
    assert marker.stat().st_ino == before
    marker.write_bytes(b"")
    prepare()
    assert marker.read_bytes() == b"MayOS-Profile-v1\n"
    marker.write_bytes(b"unrecognized")
    prepare()
    assert marker.read_bytes() == b"unrecognized"
    marker.write_bytes(b"")
    marker.chmod(0o644)
    prepare()
    assert not marker.read_bytes()
    marker.chmod(0o600)
    other = root / "link"
    other.hardlink_to(marker)
    prepare()
    assert not marker.read_bytes()
    marker.unlink()
    marker.symlink_to(other)
    prepare()
    assert marker.is_symlink() and not other.read_bytes()
    print("PASS profile initialization, zero-length repair, foreign data and link guards", flush=True)


def delayed_wm(home):
    profile(home, "early")
    os.environ["MAYOS_FIRST_RUN"] = REQUEST
    log = ui.OUT / "delayed-wm.log"
    with process(ui.BIN / "mayos-desktop-installed", log):
        time.sleep(.5)
        assert "MayOS OOBE: welcome" not in log.read_text()
        with process("openbox", ui.OUT / "delayed-openbox.log", "--sm-disable"):
            ui.until(lambda: "MayOS OOBE: welcome" in log.read_text())
            assert "MayOS X11: keyboard ready at 1920x1080" in log.read_text()
            keys("Return")  # No windowactivate, synthetic click or focus workaround.
            ui.until(lambda: "MayOS OOBE: account" in log.read_text())
            ui.frame("00-Late-WM-1080p")
    print("PASS desktop started before Openbox, first Return reaches account at 1080p", flush=True)


def run(home):
    if "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("Use a private Xvfb display, not a live desktop")
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                      XDG_DATA_HOME=str(home / ".local/share"), XDG_CURRENT_DESKTOP="MayOS", TZ="UTC0")
    with process("openbox", ui.OUT / "openbox.log", "--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.6)
        exercise(home)
    marker_checks(home)
    delayed_wm(home)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-oobe-") as tmp:
        run(Path(tmp))
