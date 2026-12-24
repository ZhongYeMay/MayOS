#!/usr/bin/python3
"""HW Settings integration in a private Xvfb. No sudo, radios or real passwords.
Run as a normal user, from the source directory:
  make linux-wifi-fixture
  MAYOS_CI_BIN=build/wifi-fixture xvfb-run -a -s '-screen 0 1920x1080x24' \
    python3 linux/test_wifi_settings.py build/wifi-1080
Use 800x600x24 for the compact test. These frames remain in memory. Only
1080p files are saved, explicitly named as fixtures; real Wi-Fi support
requires a separate in-guest test.
"""
import hashlib
import os
from pathlib import Path
import tempfile
import time

from PIL import ImageGrab
from test_settings import keys, process, search, settings, ui


def net(name="MayOS Lab", security="wpa2", strength=91, saved=0, active=0, auto=0):
    ssid = name.encode()
    key = hashlib.sha256(b"MayOS-WiFi-v1\0" + security.encode() + b"\0" + ssid).hexdigest()
    return f"network={key},{security},{strength},{saved},{active},{auto},{ssid.hex()}\n"


def snapshot(state="idle", rows="", error="none"):
    return f"state={state}\n{rows}error={error}\n"


def run(home):
    binary = ui.BIN / "mayos-desktop-installed"
    if (os.getuid() == 0 or b"MAYOS_WIFI_FIXTURE" not in binary.read_bytes()
            or "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK")):
        raise SystemExit("Use a private Xvfb display and the unprivileged test linker fixture")
    os.environ.update(HOME=str(home), MAYOS_WIFI_FIXTURE=str(home), XDG_CURRENT_DESKTOP="MayOS",
                      XDG_CONFIG_HOME=str(home/".config"), XDG_DATA_HOME=str(home/".local/share"))
    os.environ.pop("MAYOS_FIRST_RUN", None)
    reply, actions = home/"reply", home/"actions"
    actions.touch()
    expected = []

    def prepare(data, mode="ok"):
        reply.write_text(mode + "\n" + data)

    def check(verb):
        expected.append(verb)
        ui.until(lambda: actions.read_text().splitlines() == expected, timeout=5)
        time.sleep(.32)
        print("PASS", verb, flush=True)

    def capture(name):
        time.sleep(.18)
        image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        assert image.size in ((1920, 1080), (800, 600))
        if image.width == 1920:
            image.save(ui.OUT / ("fixture-" + name + "-1080p.png"))
        return image

    def choose(number):
        keys(*(["Tab"]*number), "Return")

    def check_no_write():
        assert actions.read_text().splitlines() == expected

    def select(data, count=3):
        prepare(data)
        search("wifi")
        check("status")
        choose(count)

    def sample(key):
        keys(*([key]*8), "slash")  # a slash in a password never opens search

    available = snapshot(rows=net() + net("来宾, Network", "open", 83) +
                         net("Office", "wpa3", 72) + net("Campus", "other", 54) +
                         net("Saved lab", "wpa2", -1, 1, 0, 1))
    connected = snapshot("connected", net(saved=1, active=1, auto=1))
    connected_manual = snapshot("connected", net(saved=1, active=1))
    saved = snapshot(rows=net(saved=1))
    with process("openbox", ui.OUT/"openbox.log", "--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop","-root","_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.7)
        with settings("wifi") as log:
            prepare(snapshot("no_adapter"))
            search("wifi")
            check("status")
            capture("01-no-adapter")
            choose(2)  # wired/IP route must not touch the helper
            capture("02-ip-details")
            check_no_write()
            prepare(snapshot("disabled"))
            choose(1)
            check("status")
            capture("03-radio-off")
            prepare(snapshot())
            choose(1)
            check("enable")
            prepare(available)
            choose(1)
            check("scan")
            capture("04-list")
            choose(3)
            keys("x", "Return")
            check_no_write()
            keys("Escape")
            choose(3)
            sample("y")
            masked = capture("05-credential")
            keys("Escape")
            choose(3)
            sample("x")
            # Different equal-length inputs must produce identical body pixels.
            second = capture("06-credential")
            box = (0, 60, masked.width, masked.height - 60)
            assert masked.crop(box).tobytes() == second.crop(box).tobytes()
            prepare(snapshot("unavailable", error="auth"), "auth")
            keys("Return")
            check("connect")
            capture("07-auth-failed")
            prepare(available)
            choose(1)
            check("status")
            choose(3)
            sample("x")
            prepare(connected, "new")
            keys("Return")
            check("connect")
            capture("08-connected")
            choose(3)
            capture("09-autojoin")
            prepare(connected_manual)
            choose(1)
            check("auto-off")
            choose(3)
            prepare(connected)
            choose(1)
            check("auto-on")
            choose(3)
            prepare(saved)
            choose(2)
            check("disconnect")
            choose(3)
            prepare(connected_manual)
            choose(2)  # saved profile: strictly empty passphrase line
            check("connect")
            choose(3)
            choose(3)
            capture("10-forget")
            keys("Return")  # cancellation is the safe default
            check_no_write()
            choose(3)
            prepare(snapshot(rows=net()))
            choose(1)  # Tab advances from Cancel to the confirmation
            check("forget")
            select(snapshot(rows=net("Public", "open")))
            capture("11-open-warning")
            prepare(snapshot("connected", net("Public", "open", saved=1, active=1)))
            choose(1)
            check("connect")
            select(snapshot(rows=net("Corporate", "other")))
            capture("12-unsupported")
            choose(1)  # Back only
            check_no_write()
            select(snapshot("no_adapter", net("Away", "wpa3", -1, 1, 0, 1)), 4)
            prepare(snapshot("no_adapter", net("Away", "wpa3", -1, 1)))
            choose(1)
            check("auto-off")
            prepare(available)
            search("wifi")
            check("status")
            choose(7)  # 4 visible rows, Next
            capture("13-more")
            choose(3)
            prepare(snapshot(rows=net("Saved lab", "wpa2", -1, 1)))
            choose(1)
            check("auto-off")
            # WPA3 Personal: treat the selected AP as a new network, not a saved one.
            select(snapshot(rows=net("Office", "wpa3")))
            sample("x")
            prepare(snapshot("connected", net("Office", "wpa3", saved=1, active=1, auto=1)), "new")
            keys("Return")
            check("connect")
            # An active externally managed network may be disconnected, not forgotten.
            select(snapshot("connected", net("Corporate", "other", active=1)))
            prepare(snapshot())
            choose(1)
            check("disconnect")
            # A blocked radio must not expose an enable action.
            prepare(snapshot("blocked"))
            search("wifi")
            check("status")
            choose(1)
            check("status")
            # Bad records must not expose stale actions or leak content.
            for invalid in (net() + net(), net().replace(",91,", ",105,"),
                            net().replace("4d61794f53204c6162", "00"), net()*65):
                prepare(snapshot(rows=invalid))
                search("wifi")
                check("status")
                invalid_frame = capture("14-invalid")
                # A malformed response must offer Refresh, never an active scan.
                choose(1)
                check("status")
                assert invalid_frame.size == masked.size
            check_no_write()
            assert "xxxxxxxx/" not in log.read_text() and "78787878787878782f" not in log.read_text()
            assert "MayOS X11 error" not in log.read_text()
            print("PASS masked input, no secret in logs, no duplicate retry, safe confirmation", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-private-wifi-fixture-") as tmp:
        run(Path(tmp))
