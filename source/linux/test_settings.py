#!/usr/bin/python3
"""Settings integration test. Run under private 1920×1080 Xvfb with Openbox."""
from contextlib import contextmanager
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time
import zlib

import test_window_chrome as ui


def click(x, y):
    ui.click(ui.desktop, x * 3 // 2, y * 3 // 2)


def keys(*names):
    ui.x("key", "--delay", 90, *names)
    time.sleep(.18)


def search(term):
    keys("slash")
    ui.x("type", "--clearmodifiers", "--delay", 55, term)
    keys("Return")


def prefs(profile):
    """Check the newest committed snapshot, not the on-screen representation."""
    slots = [bytearray(p.read_bytes()) for p in profile.glob("desktop-state-*.bin")]
    blob = max(slots, key=lambda b: struct.unpack_from("<Q", b, 16)[0])
    checksum, valid = struct.unpack_from("<II", blob, 24)
    struct.pack_into("<I", blob, 24, 0)
    assert zlib.crc32(blob) == checksum and valid
    magic, dark, accent, bg, size, logo, flags, version = struct.unpack_from("<8I", blob, -32)
    assert magic == 0x4D505246 and version == 1
    return dark, accent, bg, size, logo, flags


@contextmanager
def process(program, log, *args):
    with log.open("w") as output:
        proc = subprocess.Popen([program, *args], stdout=output, stderr=output)
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=6)


@contextmanager
def settings(name):
    log = ui.OUT / (name + ".log")
    with process(ui.BIN / "mayos-desktop-installed", log):
        ui.until(lambda: "desktop ready" in log.read_text())
        ui.desktop = ui.x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^MayOS Desktop$")
        ui.launch("settings")
        ui.until(lambda: "active application menu: settings" in log.read_text())
        ui.x("mousemove", 1660, 836)
        time.sleep(.3)
        yield log


def check_addresses():
    # Compare only the reveal button. Never write revealed network details to disk.
    def state():
        ui.x("mousemove", 1660, 836)
        time.sleep(.2)
        return ui.frame().crop((692, 762, 933, 791)).tobytes()

    search("network")
    hidden = state()
    click(520, 517)
    assert hidden != state()
    with process(ui.BIN / "mayos-files", ui.OUT / "files.log") as files:
        ui.active(ui.window("MayOSFiles"))
        keys("alt+F4")
        assert files.wait(timeout=6) == 0
    ui.active(ui.desktop)
    assert hidden == state(), "address visibility survived switching apps"
    print("PASS Settings: address privacy on native app focus change", flush=True)


def run(home):
    if "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("Use a private Xvfb display, not a live desktop")
    profile = home / "profile"
    profile.mkdir(mode=0o700)
    (profile / ".mayos-profile-enabled").write_text("MayOS-Profile-v1\n")
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                      XDG_DATA_HOME=str(home / ".local/share"), XDG_CURRENT_DESKTOP="MayOS",
                      MAYOS_PROFILE_DIR=str(profile))
    with process("openbox", ui.OUT / "openbox.log", "--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.6)
        with settings("fresh") as log:
            pages = set()
            for name in ("General", "Display", "Sound", "Network", "Appearance", "Pointer",
                         "Language", "Updates", "About", "Open-Source", "Date-Time", "Hardware"):
                if pages:
                    keys("Down")
                image = ui.frame(name + "-1080p")
                pages.add(image.crop((677, 240, 1060, 300)).tobytes())
            assert len(pages) == 12, "navigation skipped a page or trapped in language grid"
            print("PASS Settings: twelve distinct pages via keyboard", flush=True)
            check_addresses()
            search("bizhi")
            keys("Tab", "Tab", "space")  # first theme, not the reset button
            assert prefs(profile)[0] == 0
            click(814, 317)  # teal
            click(628, 405)  # solid
            search("pointer")
            click(950, 292)  # large
            search("display")
            click(810, 385)  # fit, same physical size on 16:9
            click(725, 403)  # explicitly accept the preview
            selected = (0, 1, 1, 2, 1, 0x20100)
            assert prefs(profile) == selected, prefs(profile)
            search("appearance")
            click(953, 178)
            assert prefs(profile) == selected, "reset executed without confirmation"
            keys("Escape")
            search("language")
            keys("Right", "Return")
            ui.until(lambda: "display language applied: en-US" in log.read_text())
        with settings("restored") as log:
            assert "desktop preferences applied" in log.read_text()
            assert "display language loaded: en-US" in log.read_text()
            assert prefs(profile) == selected
            search("appearance")
            ui.frame("Light-restored-1080p")
            click(953, 178)
            click(953, 178)
            assert prefs(profile) == (1, 0, 3, 2, 1, 0x20100), "reset changed pointer or scaling"
            print("PASS Settings: profile CRC, relaunch, locale and appearance-only restore", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-settings-") as tmp:
        run(Path(tmp))
