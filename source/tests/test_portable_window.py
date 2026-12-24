#!/usr/bin/python3
"""Native MayOS package-window acceptance on one private 1920×1080 X11 display."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

from portable_fixtures import ROOT, keys, fixture, pack, store
sys.path.insert(0, str(ROOT/"linux"))
from test_settings import keys as send, process, search, click
import test_window_chrome as ui
from mayos_widgets import palette, ellipsize

CLS = "MayOSPortableApps"
SPECIAL = "超长应用名称" * 7 + "123456"


def contrast(a, b):
    def luminance(hex_string):
        c = [int(hex_string[i:i+2], 16)/255 for i in (1, 3, 5)]
        c = [x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in c]
        return sum(x*y for x,y in zip(c, (.2126, .7152, .0722)))
    low, high = sorted((luminance(a), luminance(b)))
    return (high+.05)/(low+.05)


def tokens():
    for dark in (False, True):
        for hc in (False, True):
            p = palette(dark, hc)
            for a,b in [(p.ink,p.bg),(p.ink,p.surface),(p.muted,p.surface),
                        (p.accent,p.surface),(p.on_accent,p.accent),(p.on_accent,p.accent_hover),
                        (p.success,p.bg),(p.error,p.bg),(p.ink,p.selection),(p.disabled_ink,p.disabled)]:
                assert contrast(a,b)>=4.5,(dark,hc,a,b,contrast(a,b))
            assert contrast(p.border,p.surface)>=3, (dark,hc,p.border)
            print("PASS palette", "dark" if dark else "light", "high contrast" if hc else "standard")
    assert ellipsize("例子中的长标题", 4, len) == "例子中…"
    assert ellipsize("Paper 1.0", 30, len) == "Paper 1.0"
    print("PASS measured label shortening retains original text input")


def image(name):
    ui.x("mousemove", 1680, 858)
    time.sleep(.42)
    ui.frame("window-" + name + "-1080p")


def window_rgb(wid, x, y):
    left, top, _, _ = ui.geometry(wid)
    return ui.frame().getpixel((left+x, top+y))[:3]


def switch_theme(wid, choice):
    """Use the actual MayOS Settings control, not a test environment override."""
    ui.launch("settings")
    ui.active(ui.desktop)
    search("appearance")
    send("Tab", "Tab", "space") if choice == 0 else send("Tab", "Tab", "Right", "space")
    if choice == 0:
        ui.until(lambda: "1, 0, 0" in ui.command("xprop", "-root", "_MAYOS_NATIVE_APPEARANCE"))
    click(1032, 140)  # normal native Settings close button
    ui.x("windowactivate", "--sync", wid)
    ui.active(wid)


def scenario(home, log):
    x, active = ui.x, ui.active
    ui.desktop = x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^MayOS Desktop$")
    ui.until(lambda:"desktop ready" in log.read_text(), 13)
    ui.launch("installer")
    app = ui.window(CLS)
    active(app)
    geom = ui.geometry(app)
    assert geom[2:] == (866,546), geom
    assert "= 0, 0, 0, 0" in ui.command("xprop", "-id", app, "_NET_FRAME_EXTENTS")
    assert "558 by 476" in ui.command("xprop", "-id", app, "WM_NORMAL_HINTS")
    ui.until(lambda:window_rgb(app, 198, 10)==(16,16,19))
    image("01-dark-wide")
    print("PASS native 36px frame, 866×546 default, constrained minimum", flush=True)

    # Test the real title buttons, rather than just setting WM state in X11.
    ui.click(app, geom[2]-66, 18)
    ui.until(lambda:ui.geometry(app)[2:]==(1920,1080))
    ui.click(app, 1920-66, 18)
    ui.until(lambda:ui.geometry(app)==geom)
    ui.click(app, 155, 18, times=2)
    ui.until(lambda:ui.geometry(app)[2:]==(1920,1080))
    ui.click(app, 1920-66, 18)
    ui.until(lambda:ui.geometry(app)==geom)
    ui.click(app, geom[2]-102, 18)
    ui.until(lambda:"Iconic" in ui.command("xprop","-id",app,"WM_STATE"))
    ui.launch("installer")
    active(app)
    assert ui.geometry(app)==geom
    ui.cancel_close(app, geom[2]-30, 18)
    active(app)
    print("PASS maximize, double-click, restore, minimize, relaunch same client, canceled close", flush=True)

    # Tab from the focused path to the first chooser. Open/close repeatedly
    # to prove the focus returns reliably rather than moving to another app.
    for i in range(2):
        if i == 0:
            send("alt+p")
        send("Tab","space")
        dialog = ui.window("MayOSChoosePackage")
        active(dialog)
        assert hex(int(app)) in ui.command("xprop","-id",dialog,"WM_TRANSIENT_FOR")
        if i == 0:
            # Raise owner through Launchpad after temporarily leaving a modal.
            ui.launch("installer")
            active(dialog)
            image("02-native-picker-focus")
        send("Escape")
        active(app)
    print("PASS Tab and Space reach chooser, parent relationship, Launchpad restores dialog, Esc returns focus", flush=True)

    # The system theme reaches the running client without restarting it.
    switch_theme(app, 0)
    ui.until(lambda:window_rgb(app, 198, 10)==(255,255,255))
    image("03-light-wide")
    print("PASS actual Settings light theme applies in place", flush=True)

    x("windowsize", "--sync", app, "460", "370")
    ui.until(lambda:ui.geometry(app)[2:]==(558,476))
    image("04-light-minimum")
    _, _, w, h = ui.geometry(app)
    x("mousemove", "--window", app, w-5, h-5, "mousedown", 1, "sleep", ".12",
      "mousemove_relative", "--", "65", "44", "sleep", ".12", "mouseup", 1)
    ui.until(lambda:ui.geometry(app)[2]>=610 and ui.geometry(app)[3]>=510)
    assert ui.geometry(app)[2]<770
    print("PASS actual minimum size enforced and corner resize remains usable", flush=True)

    send("alt+p", "Tab", "space")
    dialog = ui.window("MayOSChoosePackage")
    active(dialog)
    send("l", "Return")
    active(app)
    send("F5", "ctrl+Return")  # still no destination selected
    time.sleep(.3)
    record = home / store.REGISTRY / "org.example.long-title.json"
    assert not record.exists()
    send("ctrl+i")
    dialog = ui.window("MayOSPackageDetails")
    active(dialog)
    image("05-light-full-details")
    send("Escape")
    active(app)
    print("PASS at narrow width: open long-name signed package, empty location blocks install, full scrollable details", flush=True)

    send("ctrl+l")
    dialog = ui.window("MayOSChooseLocation")
    active(dialog)
    send("Home", "Return", "s")
    image("06-light-location-selected")
    send("ctrl+Return")
    active(app)
    send("F5")
    time.sleep(.48)
    image("07-light-ready")
    send("ctrl+Return")
    ui.until(record.exists)
    assert not (home/"Desktop"/"org.example.long-title.maylink").exists()
    send("alt+i")
    ui.until(lambda:window_rgb(app, 35, 232)==(240,240,242))
    image("08-light-installed-view")
    _, _, w, h = ui.geometry(app)
    ui.click(app, w//2, h-34)
    client = ui.window("MayOSPostcard")
    active(client)
    image("09-installed-app")
    send("Escape")
    active(app)
    print("PASS narrow panels retain explicit install, default no shortcut and actual ELF launch", flush=True)

    # Return to the default wide layout; no second client or cleared selection.
    x("windowsize", "--sync", app, "866", "546")
    active(app)
    ui.until(lambda:ui.geometry(app)[2:]==(866,546))
    image("10-wide-restored")
    ui.click(app, 866-30, 18)
    ui.until(lambda:hex(int(app)) not in ui.command("xprop","-root","_NET_CLIENT_LIST"))
    print("PASS expand from compact and close without losing the active application", flush=True)
    assert "Traceback" not in log.read_text()


def run(home, apps):
    if os.getuid()==0 or "(WINDOW)" in ui.command("xprop","-root","_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("Use a fresh dedicated Xvfb as a regular user.")
    assert str(apps).encode() in (ui.BIN/"mayos-desktop-installed").read_bytes()
    for name in ("mayos_ui.py","mayos_widgets.py","mayos_portable.py","portable_store.py","deb_preview.py", "deb_portable.py"):
        shutil.copy2(ROOT/"linux/apps"/name, apps/name)
    secret, public = keys(home)
    shutil.copy2(public, apps/"portable-ed25519.der")
    fixture(home, secret, window=True)
    pack(home/"ink", home/"Downloads"/"Long package name 1234 ; $data.mayapp", secret,
         "org.example.long-title", SPECIAL, "10.20.30", "bin/main",
         description="用完整详情对照窄窗口中的省略文字。" * 8)
    secret.unlink()
    for place in ("Desktop","Studio"):
        (home/place).mkdir()
    os.environ.update(HOME=str(home), XDG_CURRENT_DESKTOP="MayOS", XDG_CONFIG_HOME=str(home/".config"),
                      XDG_DATA_HOME=str(home/".local/share"), PYTHONDONTWRITEBYTECODE="1")
    os.environ.pop("MAYOS_FIRST_RUN",None)
    os.environ.pop("MAYOS_PROFILE_DIR",None)
    log = ui.OUT/"desktop.log"
    with process("openbox",ui.OUT/"openbox.log","--sm-disable"):
        ui.until(lambda:"(WINDOW)" in ui.command("xprop","-root","_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.6)
        with process(ui.BIN/"mayos-desktop-installed",log) as desk:
            try:
                scenario(home, log)
            except BaseException:
                image("failure")
                raise
            finally:
                ui.x("windowactivate", "--sync", ui.desktop)
                send("alt+F4")
                desk.wait(timeout=5)


if __name__ == "__main__":
    tokens()
    apps = ROOT/"build/apps"
    apps.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(dir=ROOT,prefix="native-window-") as tmp:
            run(Path(tmp),apps)
    finally:
        shutil.rmtree(apps)
