#!/usr/bin/python3
"""Exercise the real MayOS hardware page on an empty private X11 display.
Run: python3 linux/test_hardware_ui.py build/hardware-ui
Only native 1920×1080 frames are saved. 800×600 is an in-memory layout check.
"""
import os
from pathlib import Path
import tempfile
import time

from PIL import ImageGrab
from test_settings import keys, process, search, settings, ui


def run(home):
    size = tuple(map(int, ui.x("getdisplaygeometry").split()))
    assert size in ((1920, 1080), (800, 600))
    if "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("Use a private Xvfb display, not a live desktop")
    profile = home / "profile"
    profile.mkdir(mode=0o700)
    (profile / ".mayos-profile-enabled").write_text("MayOS-Profile-v1\n")
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
                      XDG_DATA_HOME=str(home / ".local/share"), XDG_CURRENT_DESKTOP="MayOS",
                      MAYOS_PROFILE_DIR=str(profile))

    def capture(name=None):
        ui.x("mousemove", size[0]-55, size[1]-55)
        time.sleep(.23)
        image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        assert image.size == size
        if name and size == (1920, 1080):
            image.save(ui.OUT / (name + "-1080p.png"))
        # Compare the window body, not the clock, cursor or transient feedback.
        scale = size[0]/1280
        y = (size[1]-720*scale)/2
        return image.crop((round(450*scale), round(155*scale+y),
                           round(1028*scale), round(550*scale+y)))

    def heading(frame):
        return frame.crop((0, 0, frame.width//2, frame.height//8)).tobytes()

    def detail(frame):
        return frame.crop((0, frame.height*7//10, frame.width//2, frame.height*4//5)).tobytes()

    with process("openbox", ui.OUT / "openbox.log", "--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.6)
        with settings("hardware") as log:
            start = capture()
            search("hardware")
            network = capture("01-Hardware")
            assert heading(network) != heading(start)
            keys("Tab", "Return")  # refresh
            assert heading(network) == heading(capture())
            keys("Tab", "Tab", "Return")
            wifi = capture("02-Wireless")
            keys("Down", "space")
            gpu = capture("03-Graphics")
            keys("Tab", "Return")
            audio = capture("04-Audio")
            assert len({detail(i) for i in (network, wifi, gpu, audio)}) == 4
            # The final action on every hardware page is the matching Settings link.
            keys("Escape")
            search("driver")
            keys("Tab", "Left", "Return")
            target = capture()
            assert heading(target) != heading(network), "related settings action did not open"
            search("yingjian")
            assert heading(capture()) == heading(network)
            search("wifi")
            assert detail(capture()) == detail(wifi), "wireless search did not select Wi-Fi"
            search("gpu")
            assert detail(capture()) == detail(gpu), "graphics search did not select GPU"
            keys("Home")
            assert heading(capture()) == heading(start)
            keys("End")
            assert heading(capture()) == heading(network)
            keys("F11")
            time.sleep(.5)
            capture("05-Hardware-Fullscreen")
            keys("F11")
            time.sleep(.5)
            assert heading(capture()) == heading(network)
            keys("Home")
            assert heading(capture()) == heading(start)
            assert "MayOS X11 error" not in log.read_text()
            print(f"PASS {size} Settings hardware: search, refresh, four details, linked "
                  "page, sidebar, fullscreen and return", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-hardware-") as tmp:
        run(Path(tmp))
