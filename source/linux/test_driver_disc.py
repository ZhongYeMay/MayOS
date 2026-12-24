#!/usr/bin/python3
"""Private native Settings UI test. Never accesses optical drives or sudo.
make linux-driver-disc-fixture
MAYOS_CI_BIN=build/disc-fixture xvfb-run -a -s '-screen 0 1920x1080x24' \
    python3 linux/test_driver_disc.py build/driver-disc-1080
Repeat with 800x600x24. Screenshots are saved only at 1080p and clearly
marked as fixture-based; a real in-guest optical test remains independent.
"""
import os
from pathlib import Path
import tempfile
import time
from PIL import ImageGrab
from test_settings import keys, process, search, settings, ui


def snapshot(state="inserted", error="none", media=None, digest=None):
    medium = "-" if state == "absent" else "b" * 64
    known_digest = "a" * 64 if state in ("ready", "restart", "installed") else "-"
    return (f"state={state}\nsha256={digest or known_digest}\nmedia={media or medium}\n"
            f"kernel=6.12.41-amd64\ncount=253\nbytes=223346688\n"
            f"free={1024 if error=='space' else 1375207424}\nrequired=242221056\nerror={error}\n")


def run(home):
    binary = ui.BIN / "mayos-desktop-installed"
    size = tuple(map(int, ui.x("getdisplaygeometry").split()))
    assert size in ((1920, 1080), (800, 600))
    if (os.getuid() == 0 or b"MAYOS_DISC_FIXTURE" not in binary.read_bytes()
            or "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK")):
        raise SystemExit("Use an unprivileged private Xvfb with the test linker fixture")
    os.environ.update(HOME=str(home), MAYOS_DISC_FIXTURE=str(home), XDG_CURRENT_DESKTOP="MayOS",
                      XDG_CONFIG_HOME=str(home/".config"), XDG_DATA_HOME=str(home/".local/share"))
    os.environ.pop("MAYOS_FIRST_RUN", None)
    (home/"edition").write_text("hardware-v1\n")
    tray = home/"drives/sr1"
    tray.mkdir(parents=True)
    # Deliberately stale across every eject and insert. Only the actual
    # drive query answers whether there is still a disc in the tray.
    (tray/"size").write_text("630656\n")
    (home/"tray").write_text("2\n")
    (tray/"diskseq").write_text("1\n")
    reply, actions = home/"reply", home/"actions"
    actions.touch()
    calls = []
    scale = size[0] / 1280
    offset = (size[1] - 720 * scale)/2

    def capture(name=None):
        time.sleep(.14)
        image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        assert image.size == size
        if size[0] == 1920 and name:
            image.save(ui.OUT / ("fixture-" + name + "-1080p.png"))
        return image.crop((round(450*scale), round(155*scale + offset),
                           round(1028*scale), round(555*scale + offset))).tobytes()

    def prepare(data, mode="ok"):
        (home/"next").write_text(mode + "\n" + data)
        (home/"next").replace(reply)

    def choose(count=1):
        keys(*(["Tab"]*count),"Return")

    def check(verb, progress=None):
        calls.append(verb)
        ui.until(lambda: actions.read_text().splitlines() == calls, timeout=7)
        time.sleep(.34)
        if verb in ("verify","install") and progress is not False:
            during = capture(progress)
            time.sleep(1.2)
            assert during != capture(), "operation did not advance"
        print("PASS",verb,flush=True)

    def no_write():
        assert actions.read_text().splitlines() == calls

    def tray_change(present, data):
        prepare(data)
        (home/"nexttray").write_text("4\n" if present else "2\n")
        (home/"nexttray").replace(home/"tray")
        check("status")

    def refresh(data):
        prepare(data)
        search("disc")
        check("status")

    def verify():
        prepare(snapshot("ready"))
        choose()
        check("verify","05-verifying")

    prepare(snapshot("absent"))
    with process("openbox",ui.OUT/"openbox.log","--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop","-root","_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.7)
        with settings("driver-disc") as log:
            check("status")
            search("hardware")
            capture("01-hardware")
            choose()
            check("status")
            empty = capture("02-no-disc")
            keys("Escape")
            # Even when the pane is closed, insertion should post a clickable
            # desktop notification. No verify, install or repeated status.
            tray_change(True,snapshot())
            capture("03-inserted")
            ui.click(ui.desktop, round(512*scale), round(636*scale + offset))
            check("status")
            inserted = capture("04-before-verify")
            assert inserted != empty
            time.sleep(3.4)
            no_write()
            verify()
            verified = capture("06-verified")
            assert verified != inserted
            choose()
            keys(*(["y"]*10))
            masked = capture("07-masked")
            choose()  # safe Cancel button by default after a single Tab
            no_write()
            choose()
            keys(*(["x"]*10))
            assert masked == capture(), "equal-length inputs revealed different pixels"
            # Eject while the masked confirmation is open: the stale choice
            # must be invalidated; typed credentials must never be submitted.
            tray_change(False,snapshot("absent"))
            assert capture("08-removed") == empty
            keys("Return")
            no_write()
            tray_change(True,snapshot())
            verify()
            choose()
            keys(*(["x"]*10))
            prepare("", "auth")
            choose(2)
            check("install",False)
            capture("09-admin-failed")
            # A stale card, truncated protocol, changed medium, unsupported
            # release or insufficient space must never enable installation.
            errors = set()
            for code in ("wrong_media","version","integrity","space","changed","storage","timeout"):
                prepare(snapshot("unavailable",code),"fail")
                search("disc")
                check("status")
                errors.add(capture("10-" + code))
            assert len(errors)==7
            for bad in (snapshot("ready"), snapshot("inserted",digest="abc"),
                        snapshot() + "state=ready\n", "progress=101\n" + snapshot()):
                refresh(bad)
                prepare(snapshot())
                choose()  # Refresh only
                check("status")
            prepare(snapshot("ready",media="c"*64))
            choose()
            check("verify")
            prepare(snapshot())
            choose()
            check("status")
            verify()
            choose()
            keys(*(["x"]*10))
            prepare(snapshot("restart"))
            choose(2)
            check("install","11-installing")
            restart = capture("12-restart")
            assert restart != verified
            tray_change(False,snapshot("restart",media="-"))
            assert capture("12-removed-after-install") != restart
            tray_change(True,snapshot("restart"))
            assert capture("12-reinserted") == restart
            tray_change(False,snapshot("installed",media="-"))
            assert capture("13-installed") != restart
            no_write()
            text=log.read_text()
            assert "xxxxxxxxxx" not in text and "yyyyyyyyyy" not in text
            assert "MayOS X11 error" not in text
            print("PASS tray, manual verification, masked confirmation, cancellation, stale data, errors and restart", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-private-disc-fixture-") as tmp:
        run(Path(tmp))
