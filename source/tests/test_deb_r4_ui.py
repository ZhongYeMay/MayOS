#!/usr/bin/python3
"""Inspect the real MayOS installer widget tree under a private 1920×1080 X11 display."""
import os, sys, tempfile, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from portable_fixtures import ROOT, keys, fixture, store
from test_deb_r4 import make
from mayos_portable import Portable
from mayos_ui import setup
sys.path.insert(0, str(ROOT/'linux'))
from test_settings import process, ui

def until(root, condition, seconds=8):
    deadline = time.monotonic() + seconds
    while not condition():
        root.update()
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for installer state")
        time.sleep(.04)
    root.update()

def descendants(w):
    for child in w.winfo_children():
        yield child
        yield from descendants(child)

def check(home):
    secret, public=keys(home)
    demo, _=fixture(home,secret)
    secret.unlink()
    store.KEY=public
    package=make(home,home/"Downloads/Ink-Zstd.deb")
    original=package.read_bytes()
    target=home/"Signed"
    target.mkdir()
    os.environ.update(HOME=str(home),XDG_CONFIG_HOME=str(home/".config"),XDG_DATA_HOME=str(home/".local/share"))
    root=setup("MayOS Portable Apps","866x502",(558,432),icon_name="Portable")
    app=Portable(root)
    try:
        until(root,lambda:root.winfo_ismapped())
        assert root.winfo_screenwidth()==1920 and root.winfo_screenheight()==1080
        app.source.set(str(demo))
        until(root,lambda:app.info is not None)
        app.location.set(str(target))
        app.shortcut.set(True)
        app.preview()
        until(root,lambda:app.plan is not None)
        assert not app.apply.instate(["disabled"])
        app.source.set(str(package))
        app.install()
        until(root,lambda:app.info is not None)
        assert app.info["compression"]=="zstd" and app.plan is None and app.deb
        assert not app.location.get() and not app.shortcut.get() and not list(target.iterdir())
        print('PASS signed package → Debian invalidates the previously checked location and shortcut')
        assert app.read_only.winfo_ismapped() and not app.destinations.winfo_ismapped()
        assert not app.apply.winfo_ismapped() and app.apply.instate(['disabled'])
        assert app.deb_details.winfo_ismapped() and not app.deb_details.instate(['disabled'])
        assert '前置依赖 1 组' in app.volume_line.cget('text') and '运行依赖 3 组' in app.volume_line.cget('text')
        print('PASS Debian mode hides installer actions; compressed-control metadata appears')
        app.shortcut_choice(); app.pick_location(); app.install()
        assert not app.location.get() and not app.shortcut.get() and not list(target.iterdir())
        assert not (home/store.REGISTRY).exists() and package.read_bytes()==original
        print('PASS Ctrl+K, Ctrl+L and Ctrl+Enter handlers cannot install or opt in')
        for dependencies in (False,True):
            (app.deb_details if dependencies else app.more).invoke()
            until(root,lambda:root.grab_current() is not None)
            win=root.grab_current()
            text=next(w for w in descendants(win) if isinstance(w,tk.Text))
            content=text.get("1.0","end")
            assert text.cget("state")=="disabled"
            assert 'libgtk-3-0 | libgtk-4-1' in content and 'fonts-noto-cjk' in content
            assert '未检查本机是否满足依赖' in content
            assert ('postinst' in content)==(not dependencies)
            assert ('741,376 字节' in content)==(not dependencies)
            close = next(w for w in descendants(win) if isinstance(w, ttk.Button) and w.cget('text') == '关闭')
            for geometry in ('610x476','435x305'):
                win.geometry(geometry)
                until(root,lambda:win.winfo_width()==int(geometry.split('x')[0]) and close.winfo_ismapped())
                assert close.winfo_height()>=28 and text.winfo_rooty()+text.winfo_height()<=close.winfo_rooty()
                assert close.winfo_rooty()+close.winfo_height()<=win.winfo_rooty()+win.winfo_height()
            print('PASS visible close button at regular and minimum size:', 'dependencies' if dependencies else 'details')
            if dependencies:
                close.invoke()
            else:
                win.event_generate('<Escape>')
            until(root,lambda:root.grab_current() is None)
            print("PASS", "dependency sheet" if dependencies else "details sheet", "copyable, read-only, grouped and dismissible")
        package.write_bytes(b'not a Debian file')
        app.preview()
        until(root,lambda:app.name.full=="无法读取软件包")
        assert app.info is None and app.plan is None and app.more.instate(['disabled']) and app.deb_details.instate(['disabled'])
        assert not app.volume_line.cget('text')
        print("PASS refresh after bad replacement clears earlier metadata and both detail actions")
        package.write_bytes(original)
        app.preview()
        until(root,lambda:app.info is not None)
        root.geometry("558x476")
        until(root,lambda:app.compact)
        assert app.deb_details.winfo_ismapped() and app.deb_details.winfo_rooty()+app.deb_details.winfo_height()<=root.winfo_rooty()+root.winfo_height()
        assert app.volume_line.winfo_ismapped()
        print("PASS refresh after recovery, dependencies and status visible at minimum width")
        app.source.set(str(demo))
        until(root,lambda:app.info is not None)
        assert not app.deb and app.destinations.winfo_ismapped() and not app.read_only.winfo_ismapped()
        assert not app.location.get() and not app.shortcut.get() and app.apply.instate(['disabled'])
        print('PASS switching back to a signed portable package still needs a fresh explicit target')
    finally:
        app.close()

if __name__=='__main__':
    store.unprivileged()
    if "(WINDOW)" in ui.command("xprop","-root","_NET_SUPPORTING_WM_CHECK"):
        raise SystemExit("use a dedicated private X11 display")
    with tempfile.TemporaryDirectory(dir=ROOT,prefix='r4-review-') as folder:
        os.environ.update(HOME=folder)
        with process("openbox",ui.OUT/"openbox.log","--sm-disable"):
            ui.until(lambda:"(WINDOW)" in ui.command("xprop","-root","_NET_SUPPORTING_WM_CHECK"))
            check(Path(folder))
