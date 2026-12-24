#!/usr/bin/python3
"""Real launcher and typing test, private 1920x1080 Xvfb only.

Build using the existing private app-prefix define (see docs). The test
publishes no keys or apps and refuses to overwrite an existing build/apps.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from portable_fixtures import ROOT, keys, fixture, store
sys.path.insert(0, str(ROOT/"linux"))
from test_settings import process, keys as send, ui


def picture(name):
    ui.x("mousemove", 1650, 850)
    time.sleep(.34)
    pic = ui.frame("portable-" + name + "-1080p")
    assert pic.size == (1920, 1080)


def test(home, apps):
    if os.getuid() == 0 or "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("Use a dedicated private Xvfb without a window manager")
    for name in ("mayos_ui.py", "mayos_portable.py", "portable_store.py", "deb_preview.py", "deb_portable.py", "mayos_widgets.py"):
        shutil.copy2(ROOT/"linux/apps"/name, apps/name)
    (apps/"mayos_portable.py").chmod(0o755)
    secret, public = keys(home)
    shutil.copy2(public, apps/"portable-ed25519.der")
    for i in (0, 1):
        fixture(home, secret, i, window=True)
    secret.unlink()
    from test_deb_preview import fixture as deb
    (home/"Downloads"/"view only; $data.deb").write_bytes(deb(
        b"Package: mayos-qa\nVersion: 1.2-3\nArchitecture: amd64\nInstalled-Size: 902\nDescription: Local metadata preview\n", ".xz"))
    os.environ.update(HOME=str(home), XDG_CURRENT_DESKTOP="MayOS", XDG_CONFIG_HOME=str(home/".config"),
                      XDG_DATA_HOME=str(home/".local/share"), PYTHONDONTWRITEBYTECODE="1")
    for place in ("Studio", "Travel", "Locked", "Desktop"):
        (home/place).mkdir()
    (home/"Locked").chmod(0o500)
    os.environ.pop("MAYOS_FIRST_RUN", None)
    os.environ.pop("MAYOS_PROFILE_DIR", None)
    log = ui.OUT/"desktop.log"
    with process("openbox", ui.OUT/"openbox.log", "--sm-disable"):
        ui.until(lambda: "(WINDOW)" in ui.command("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"))
        time.sleep(.6)
        with process(ui.BIN/"mayos-desktop-installed", log) as desktop:
            try:
                ui.until(lambda:"desktop ready" in log.read_text(), 15)
                ui.desktop = ui.x("search", "--sync", "--onlyvisible", "--limit", 1, "--name", "^MayOS Desktop$")
                ui.active(ui.desktop)
                send("Super_L")
                ui.x("type", "--clearmodifiers", "portable")
                picture("01-launcher")
                send("Return")
                app = ui.window("MayOSPortableApps")
                ui.active(app)
                assert '"MayOSPortableApps"' in ui.command("xprop", "-id", app, "WM_CLASS")
                print("PASS native desktop → Launchpad search → Package Installer")
                picture("02-empty")
                def enter(binding, text):
                    send(binding)
                    ui.x("type", "--clearmodifiers", "--delay", "15", text)
                    time.sleep(.08)
                def install(title, destination, steps):
                    key = "org.example." + title.lower()
                    record = home/store.REGISTRY/(key + ".json")
                    final = home/destination/key
                    if not steps:
                        send("ctrl+o")
                        picture("02a-file-picker")
                        send("i", "Return")
                        ui.active(app)
                        print("PASS file chooser opened from native installer")
                    else:
                        enter("alt+p", "~/Downloads/" + title + ".mayapp")
                    send("F5", "ctrl+Return")
                    if not steps:
                        picture("02b-no-target")
                        assert not record.exists() and not (home/store.REGISTRY).exists()
                        print("PASS fresh package with no destination cannot install")
                        enter("alt+d", "~/Locked")
                        send("F5")
                        picture("03-denied")
                        send("ctrl+Return")
                        assert not record.exists() and not list((home/"Locked").iterdir())
                        print("PASS GUI refuses non-writable path")
                        send("ctrl+l")
                        picture("03a-no-preset")
                        send("ctrl+Return", "Escape")
                        send("F5", "ctrl+Return")
                        assert not record.exists()
                        print("PASS cancel picker without selecting; no install")
                        send("ctrl+l")
                        send("Home", "Return", "s")
                        picture("03b-explicit-picker")
                        send("ctrl+Return")
                    else:
                        picture("06b-no-reuse")
                        assert not record.exists() and not (home/"Studio"/key).exists()
                        print("PASS no remembered directory on second package")
                        enter("alt+d", "~/Studio")
                        send("F5")
                        enter("alt+p", "~/Downloads/Ink.mayapp")
                        enter("alt+p", "~/Downloads/Paper.mayapp")
                        send("F5", "ctrl+Return")
                        assert not record.exists() and not (home/"Studio"/key).exists()
                        print("PASS changing package invalidates even a checked location")
                        enter("alt+d", "~/" + destination)
                    send("F5")
                    picture("07-second" if steps else "04-check")
                    assert not record.exists() and not final.exists()
                    if steps:
                        send("ctrl+k")
                        picture("07a-shortcut")
                    send("ctrl+Return")
                    ui.until(lambda:record.is_file() and (final/"bin/main").is_file())
                    assert "Portable: MayOS " + title not in log.read_text()
                    marker = home/"Desktop"/(key+".maylink")
                    if steps:
                        ui.until(marker.is_file)
                        print("PASS desktop shortcut created only after explicit checkbox")
                    else:
                        assert not marker.exists()
                        print("PASS no default desktop shortcut")
                    picture("08-second-done" if steps else "05-installed")
                    print("PASS GUI install " + title + " to ~/" + destination + "; no auto-run")
                    send("alt+r")
                    ui.until(lambda: "Portable: MayOS " + title in log.read_text())
                    client = ui.window("MayOSPostcard")
                    ui.active(client)
                    picture("09-second-run" if steps else "06-run")
                    send("Escape")
                    ui.active(app)
                    print("PASS GUI launch " + title + " verified, X11 client visible")
                install("Ink", "Studio", False)
                install("Paper", "Travel", True)
                (home/"Studio").rename(home/"Detached")
                send("ctrl+r")
                x, y, w, h = ui.geometry(app)
                ui.click(app, w-170, 161)
                picture("10-offline")
                send("alt+r")
                time.sleep(.2)
                assert log.read_text().count("Portable: MayOS Ink") == 1
                (home/"Detached").rename(home/"Studio")
                send("ctrl+r")
                send("alt+r")
                ui.until(lambda:log.read_text().count("Portable: MayOS Ink") == 2)
                ui.active(ui.window("MayOSPostcard"))
                send("Escape")
                ui.active(app)
                print("PASS missing folder disables launch; restored location works again")
                assert "Traceback" not in log.read_text()
                send("alt+F4")
                ui.active(ui.desktop)
                ui.launch("portable")
                app = ui.window("MayOSPortableApps")
                ui.active(app)
                picture("11-reopen")
                send("alt+r")
                ui.until(lambda:log.read_text().count("Portable: MayOS Ink") == 3)
                ui.active(ui.window("MayOSPostcard"))
                send("Escape")
                ui.active(app)
                send("alt+F4")
                ui.active(ui.desktop)
                picture("12-desktop")
                ui.click(ui.desktop, 1797, 184, times=2)
                ui.until(lambda:log.read_text().count("Portable: MayOS Paper") == 2)
                ui.active(ui.window("MayOSPostcard"))
                picture("13-shortcut-run")
                send("Escape")
                ui.active(ui.desktop)
                print("PASS native desktop double-click → signed shortcut → Paper")
                ui.launch("files")
                files = ui.window("MayOSFiles")
                ui.active(files)
                ui.click(files, 78, 193)
                picture("14-files")
                ui.click(files, 265, 158, times=2)
                app = ui.window("MayOSPortableApps")
                ui.active(app)
                picture("15-package-preloaded")
                send("ctrl+i")
                picture("15a-package-details")
                send("Escape", "alt+F4")
                ui.active(files)
                print("PASS Files double-click → signed package preview with empty destination")
                ui.click(files, 265, 158+2*32, times=2)
                app = ui.window("MayOSPortableApps")
                ui.active(app)
                send("F5", "ctrl+Return")
                picture("16-debian-preview")
                assert not (home/store.REGISTRY/"mayos-qa.json").exists()
                send("alt+F4")
                ui.active(files)
                send("alt+F4")
                ui.active(ui.desktop)
                print("PASS Files double-click → Debian read-only preview")
                send("alt+F4")
                assert desktop.wait(timeout=6) == 0
                print("PASS manager restart, persistent registry, launch and desktop close")
            except BaseException:
                picture("failure")
                if desktop.poll() is None:
                    desktop.kill()
                raise


if __name__ == "__main__":
    apps = ROOT/"build/apps"
    binary = ui.BIN/"mayos-desktop-installed"
    assert str(apps).encode() in binary.read_bytes(), "build with the test-only app prefix"
    apps.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(dir=ROOT, prefix="portable-ui-") as tmp:
            test(Path(tmp), apps)
    finally:
        shutil.rmtree(apps)
