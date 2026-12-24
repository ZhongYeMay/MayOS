#!/usr/bin/python3
"""Real Linux64 Settings via a private, initially empty 1920x1080 X11 server.
Run from the version directory with the launchers set up like test_settings.py.
No host clock changes, privileges, networking, or writing live profile files.
"""
import os
from pathlib import Path
import struct
import tempfile
import time
import zlib

from test_settings import click, keys, process, search, settings, ui


def record(profile):
    """Extract the clock settings from the latest MayFS profile and verify its CRC."""
    images = [bytearray(p.read_bytes()) for p in profile.glob("desktop-state-*.bin")]
    data = max(images, key=lambda b: struct.unpack_from("<Q", b, 16)[0])
    assert data[:8] == b"MAYDTA01"
    checksum = struct.unpack_from("<I", data, 24)[0]
    struct.pack_into("<I", data, 24, 0)
    assert zlib.crc32(data) == checksum
    records = []
    for start in range(40, len(data) - 32, 64 + 32768):
        used, folder, parent, size, name = struct.unpack_from("<4I48s", data, start)
        if used and not folder and not parent and name.rstrip(b"\0") == b"MayOS-Clock.txt":
            records.append(bytes(data[start + 64:start + 64 + size]))
    assert len(records) == 1
    return records[0]


def capture(name=None):
    ui.x("mousemove", 1750, 920)
    time.sleep(.25)
    return ui.frame(name + "-1080p" if name else None)


def run(home):
    if "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("Use a private Xvfb display, not a live desktop")
    profile = home / "profile"
    profile.mkdir(mode=0o700)
    (profile / ".mayos-profile-enabled").write_text("MayOS-Profile-v1\n")
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                      XDG_DATA_HOME=str(home / ".local/share"), XDG_CURRENT_DESKTOP="MayOS",
                      MAYOS_PROFILE_DIR=str(profile), TZ="UTC0")
    with process("openbox", ui.OUT / "openbox.log", "--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.6)
        with settings("fresh"):
            click(1187, 16)
            capture("01-Status")
            click(1010, 256)
            initial = capture("02-Date-Time")
            seconds = (796, 320, 1120, 379)
            start = initial.crop(seconds).tobytes()
            ui.until(lambda: ui.frame().crop(seconds).tobytes() != start, timeout=3)
            click(808, 356)  # UTC+8
            assert record(profile) == b"MAYTIME1\n0810"
            beijing = capture("03-Beijing")
            bar = (1692, 4, 1895, 44)
            assert initial.crop(bar).tobytes() != beijing.crop(bar).tobytes()
            click(944, 356)  # UTC+9
            assert record(profile) == b"MAYTIME1\n0850"
            click(825, 400)  # UTC+8:45
            assert record(profile) == b"MAYTIME1\n0840"
            click(755, 400)  # UTC+7:45
            assert record(profile) == b"MAYTIME1\n0800"
            click(900, 400)
            assert record(profile) == b"MAYTIME1\n0810"
            keys("Tab", "Tab", "space")  # 12-hour from keyboard
            assert record(profile) == b"MAYTIME1\n0811"
            saved = capture("04-Twelve-Hour")
            assert beijing.crop(bar).tobytes() != saved.crop(bar).tobytes()
            keys("F11")
            time.sleep(.4)
            capture("05-Fullscreen")
            keys("F11")
            time.sleep(.4)
        # Different system-local zone on restart must not override a saved offset.
        os.environ["TZ"] = "EST5EDT,M3.2.0/2,M11.1.0/2"
        with settings("restart") as log:
            assert "clock preferences restored" in log.read_text()
            search("shijian")
            restored = capture("06-Restored")
            # Compare selections, not the transient keyboard focus underline.
            for area in ((1230, 343, 1525, 393), (695, 509, 1526, 566)):
                assert saved.crop(area).tobytes() == restored.crop(area).tobytes()
            click(535, 356)  # Follow the system
            assert record(profile) == b"MAYTIME1\n0001"
            click(875, 245)
            assert record(profile) == b"MAYTIME1\n0000"
            search("clock")
            capture("07-System")
        print("PASS real clock, tick, popover, Settings, fixed offsets, keyboard, CRC and restart")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-clock-") as tmp:
        run(Path(tmp))
