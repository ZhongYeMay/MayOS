#!/usr/bin/python3
"""Native 1080p Settings navigation on synthetic devices; never a radio test.

Build 'make linux-wifi-assistant-fixture' and run under private Xvfb:
MAYOS_CI_BIN=build/assistant-fixture python3 linux/test_wifi_assistant.py build/wa-1080
Use any private 1920x1080 or 800x600 screen. Compact frames are never saved.
"""
from contextlib import contextmanager
import signal
import subprocess
import ctypes as c
import os
from pathlib import Path
import tempfile
import time
from PIL import ImageGrab
from test_settings import keys, process, search, settings, ui
from test_wifi_settings import net, snapshot as network

ABI = "6.12.121+deb13-amd64"
DIGEST = "8c816c28dfc98a3de7392e653907493a9168cc334be438d35398e8aea026ebe4"
PAGE = b"https://zhongyemay.github.io/MayOS/download.html#driver-disc"


def disc(state, digest="-"):
    # Synthetic read-only replies use the same payload dimensions as the
    # pinned Preview 5 driver, not the legacy generic tray test's sizes.
    media = "-" if state=="absent" else "b"*64
    return (f"state={state}\nsha256={digest}\nmedia={media}\nkernel={ABI}\n"
            "count=1873\nbytes=320618936\nfree=610713600\nrequired=345899448\nerror=none\n")


def decode(image):
    """Verify the QR rendered by the desktop, not only its source matrix."""
    z = c.CDLL("libzbar.so.0")
    ptr = c.c_void_p
    for name in ("zbar_image_create", "zbar_image_scanner_create", "zbar_image_first_symbol"):
        getattr(z, name).restype = ptr
    z.zbar_symbol_get_data.restype = c.c_char_p
    scanner = ptr(z.zbar_image_scanner_create())
    frame = ptr(z.zbar_image_create())
    pixels = image.convert("L").tobytes()
    try:
        z.zbar_image_set_format(frame, int.from_bytes(b"Y800", "little"))
        z.zbar_image_set_size(frame, *image.size)
        z.zbar_image_set_data(frame, pixels, len(pixels), None)
        assert z.zbar_scan_image(scanner, frame) == 1, "QR not readable"
        assert z.zbar_symbol_get_data(ptr(z.zbar_image_first_symbol(frame))) == PAGE
    finally:
        z.zbar_image_destroy(frame)
        z.zbar_image_scanner_destroy(scanner)



@contextmanager
def recording(size):
    """Optional continuous screen capture; mark all frames as simulated."""
    if not os.getenv("MAYOS_ASSIST_RECORD"):
        yield
        return
    assert size==(1920,1080) and os.getenv("MAYOS_ASSIST_FIXTURE")
    output=ui.OUT/"MayOS-WiFi-Build4-Simulated-1080p.mp4"
    label=("drawtext=fontfile=/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc:"
           "text='MayOS   /   Wi-Fi 兼容助手   ·   模拟设备演示':fontsize=24:"
           "fontcolor=white:x=44:y=H-66:box=1:boxcolor=0x15263a@0.94:boxborderw=12")
    with (ui.OUT/"screen.log").open("w") as log:
        proc=subprocess.Popen(["ffmpeg","-nostdin","-loglevel","warning","-n","-f","x11grab",
            "-video_size","1920x1080","-framerate","15","-i",os.environ["DISPLAY"],
            "-an","-vf",label,"-c:v","libx264","-threads","2","-pix_fmt","yuv420p",
            "-crf","15","-preset","veryfast","-movflags","+faststart",output],
            stdout=log,stderr=log)
        try:
            time.sleep(.8)
            assert proc.poll() is None
            yield
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
            assert proc.wait(timeout=15) in (0,255)
        assert output.stat().st_size>10000


def run(root):
    binary = ui.BIN / "mayos-desktop-installed"
    size = tuple(map(int, ui.x("getdisplaygeometry").split()))
    assert size in ((1920, 1080), (800, 600))
    if (os.getuid() == 0 or b"MAYOS_ASSIST_FIXTURE" not in binary.read_bytes() or
            "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK")):
        raise SystemExit("Private display, ordinary user and isolated test target required")
    for path in ("etc/mayos", "sys/bus/pci/devices", "sys/bus/usb/devices", "sys/class/block",
                 "sys/class/net", "sys/class/drm", "sys/class/sound", "dev"):
        (root/path).mkdir(parents=True)
    for key, value in (("edition", "hardware-v1\n"), ("driver-base", "1\n"),
                       ("hardware-preview", "5\n"), ("test-abi", ABI)):
        (root/"etc/mayos"/key).write_text(value)
    os.environ.update(HOME=str(root), MAYOS_ASSIST_FIXTURE=str(root), XDG_CURRENT_DESKTOP="MayOS",
                      XDG_CONFIG_HOME=str(root/".config"), XDG_DATA_HOME=str(root/".local/share"))
    os.environ.pop("MAYOS_FIRST_RUN", None)
    log = root/"actions"
    log.touch()
    radio, media = root/"wifi", root/"disc"
    radio.write_text(network("no_adapter"))
    media.write_text(disc("absent"))
    scale=size[0]/1280
    offset=(size[1]-720*scale)/2
    expected=[]

    def sync(*actions):
        expected.extend(actions)
        ui.until(lambda: sorted(log.read_text().splitlines())==sorted(expected), timeout=5)
        time.sleep(.35)
        assert sorted(log.read_text().splitlines())==sorted(expected)

    def capture(name):
        ui.x("mousemove",size[0]-38,size[1]-54)
        time.sleep(.22)
        pic=ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        assert pic.size==size
        if size==(1920,1080):
            pic.save(ui.OUT / ("fixture-"+name+"-1080p.png"))
        if os.getenv("MAYOS_ASSIST_RECORD"):
            time.sleep(1.2)
        print("PASS",name,flush=True)
        return pic

    def crop(pic):
        return pic.crop((round(454*scale), round(204*scale+offset),
                         round(1027*scale), round(545*scale+offset))).tobytes()

    def choose(n):
        keys(*(["Tab"]*n),"Return")

    def refresh(name):
        choose(2)
        sync("wifi","disc")
        return crop(capture(name))

    with process("openbox",ui.OUT/"openbox.log","--sm-disable"):
        ui.until(lambda:"(WINDOW)" in ui.command("xprop","-root","_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.7)
        with settings("assistant") as desktop_log, recording(size):
            search("wifi")
            sync("wifi")
            capture("01-network")
            if size==(1920,1080):
                ui.click(ui.desktop,1438,461)
            else:
                choose(3)
            sync("wifi","disc")
            empty=crop(capture("02-no-adapter"))
            choose(3)
            guide=capture("03-official-download")
            decode(guide)
            keys("Escape")
            assert crop(capture("04-back"))==empty
            sync()
            pci=root/"sys/bus/pci/devices/0000:03:00.0"
            pci.mkdir()
            for key, value in (("vendor","0x8086"),("device","0x24fd"),("class","0x028000")):
                (pci/key).write_text(value+"\n")
            desc="pci:v00008086d000024FDsv00008086sd00009074bc02sc80i00\n"
            (pci/"modalias").write_text(desc.replace("9074","FFF0"))
            unknown=refresh("05-unknown")
            (pci/"modalias").write_text(desc)
            match=refresh("06-available")
            (pci/"driver").symlink_to("../../drivers/iwlwifi")
            (root/"dev/kmsg").write_text(
                "6,0,1,-;iwlwifi 0000:03:00.0: Direct firmware load for example.ucode failed with error -2\n"
                "3,0,2,-;iwlwifi 0000:03:00.0: no suitable firmware found!\n")
            missing=refresh("07-missing-firmware")
            (root/"dev/kmsg").write_text("")
            interface=root/"sys/class/net/wireless"
            (interface/"wireless").mkdir(parents=True)
            (interface/"device").symlink_to(pci)
            (interface/"carrier").write_text("1\n")
            radio.write_text(network("idle"))
            idle=refresh("08-link-only")
            radio.write_text(network("connected",net(active=1)))
            connected=refresh("09-connected")
            media.write_text(disc("restart",digest=DIGEST))
            restart=refresh("10-restart")
            assert len({empty,unknown,match,missing,idle,connected,restart})==7
            radio.write_text(network("connected"))
            assert refresh("11-unconfirmed")!=restart
            (root/"etc/mayos/test-abi").write_text("wrong-kernel")
            choose(2)
            sync("wifi")
            mismatch=crop(capture("12-wrong-abi"))
            assert mismatch!=connected
            (root/"etc/mayos/test-abi").write_text(ABI)
            usb=root/"sys/bus/usb/devices/1-2:1.0"
            usb.mkdir()
            (usb/"modalias").write_text("usb:v0BDApC811d0200dc00dsc00dp00icFFiscFFipFFin00\n")
            media.write_text(disc("inserted"))
            radio.write_text(network("connected",net(active=1)))
            search("wififix")
            sync("wifi","disc")
            first=crop(capture("13-pci-and-usb"))
            choose(5)
            assert crop(capture("14-next-usb"))!=first
            choose(4)
            sync("disc")
            capture("15-handoff")
            keys("Escape")
            capture("16-hardware")
            keys("Tab","Left","Return")
            sync("wifi","disc")
            assert crop(capture("17-from-hardware"))==first
            keys("Escape")
            time.sleep(.5)
            sync()
            assert "MayOS X11 error" not in desktop_log.read_text()
            print("PASS",size,"Network and Hardware routes, states, QR, handoff; status-only calls:",
                  sorted(set(expected)),len(expected),flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-wa-test-") as tmp:
        run(Path(tmp))
