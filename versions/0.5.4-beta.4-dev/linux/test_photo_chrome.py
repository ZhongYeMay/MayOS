"""Verify MayOS client-side window controls with a real Openbox session."""
import ctypes as C
import os
from pathlib import Path
import re
import subprocess as S
import sys
import tempfile
import time
from PIL import Image, ImageChops, ImageDraw, ImageGrab

X = C.CDLL("libX11.so.6")
T = C.CDLL("libXtst.so.6")
X.XOpenDisplay.restype = C.c_void_p
X.XOpenDisplay.argtypes = [C.c_char_p]
X.XCloseDisplay.argtypes = [C.c_void_p]
X.XSync.argtypes = [C.c_void_p, C.c_int]
X.XMoveResizeWindow.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_int, C.c_uint, C.c_uint]
X.XMapRaised.argtypes = [C.c_void_p, C.c_ulong]
X.XSetInputFocus.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_ulong]
X.XStringToKeysym.argtypes = [C.c_char_p]
X.XStringToKeysym.restype = C.c_ulong
X.XKeysymToKeycode.argtypes = [C.c_void_p, C.c_ulong]
X.XKeysymToKeycode.restype = C.c_ubyte
T.XTestFakeMotionEvent.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_ulong]
T.XTestFakeButtonEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]
T.XTestFakeKeyEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]

def until(fn):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if fn():
            return
        time.sleep(.1)
    raise AssertionError("Window operation timed out")

def sync(delay=.3):
    X.XSync(display, 0)
    time.sleep(delay)

def click(x, y):
    T.XTestFakeMotionEvent(display, 0, x, y, 0)
    T.XTestFakeButtonEvent(display, 1, 1, 0)
    T.XTestFakeButtonEvent(display, 1, 0, 0)
    sync()

def key(name):
    code = X.XKeysymToKeycode(display, X.XStringToKeysym(name.encode()))
    assert code
    T.XTestFakeKeyEvent(display, code, 1, 0)
    T.XTestFakeKeyEvent(display, code, 0, 0)
    sync()

def geometry(w):
    info = S.check_output(["xwininfo", "-id", w], text=True)
    return tuple(int(re.search(k + r":\s*(-?\d+)", info).group(1)) for k in
                 ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height"))

def state(w):
    return S.check_output(["xprop", "-id", w, "_NET_WM_STATE", "WM_STATE"], text=True)

def title(w):
    return S.check_output(["xprop", "-id", w, "WM_NAME"], text=True)

def stop(p):
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=3)
        except S.TimeoutExpired:
            p.kill()
            p.wait(timeout=3)

binary = str(Path(sys.argv[1]).resolve())
evidence = Path(sys.argv[2]).resolve()
evidence.mkdir(parents=True, exist_ok=True)
assert os.environ.get("DISPLAY"), "Run in a disposable Xvfb session"
display = X.XOpenDisplay(None)
assert display
with tempfile.TemporaryDirectory(prefix="mayos-chrome-") as tmp:
    root = Path(tmp)
    image = root / "photo.png"
    fixture = Image.new("RGB", (960, 540), (136, 206, 209))
    ImageDraw.Draw(fixture).rectangle((430, 0, 510, 539), fill="navy")
    fixture.save(image)
    wm = S.Popen(["openbox", "--sm-disable"], env=dict(os.environ, XDG_CONFIG_HOME=str(root)),
                 stdout=S.DEVNULL, stderr=S.DEVNULL)
    photo = None
    try:
        until(lambda: "_NET_SUPPORTING_WM_CHECK(WINDOW)" in S.check_output(
            ["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"], text=True))
        photo = S.Popen([binary, str(image)])
        matches = []
        def find_window():
            tree = S.check_output(["xwininfo", "-root", "-tree"], text=True)
            found = re.search(r'(0x[0-9a-f]+).*MayOS Photos', tree)
            if found:
                matches.append(found.group(1))
                return True
            return False
        until(find_window)
        w = matches[0]
        time.sleep(.4)
        if "_NET_WM_STATE_MAXIMIZED_HORZ" in state(w):
            x, y, a, b = geometry(w)
            click(x + a - 67, y + 20)
            until(lambda: "_NET_WM_STATE_MAXIMIZED_HORZ" not in state(w))
        X.XMoveResizeWindow(display, int(w, 16), 460, 190, 1000, 640)
        sync(.6)
        X.XSetInputFocus(display, int(w, 16), 1, 0)
        sync()
        x, y, a, b = geometry(w)
        assert (a, b) == (1000, 640)
        assert "0, 0, 0, 0" in S.check_output(["xprop", "-id", w, "_NET_FRAME_EXTENTS"], text=True)
        icon = S.check_output(["xprop", "-id", w, "_NET_WM_ICON"], text=True)
        assert re.search(r"Icon \(48 x 48\)", icon), icon
        print("PASS client chrome, no duplicate window decoration")
        im = ImageGrab.grab()
        assert im.size == (1920,1080)
        im.save(evidence / "photos-unified.png")
        click(x + 24 + 4 * 65 + 30, y + 70)
        until(lambda: "125% | 0 deg" in title(w))
        key("r")
        until(lambda: "125% | 90 deg" in title(w))
        key("0")
        until(lambda: "100% | 90 deg" in title(w))
        print("PASS zoom and rotate")
        pasted = root / "第二张 image.png"
        Image.new("RGB", (137, 83), "navy").save(pasted)
        S.run(["xclip", "-selection", "clipboard", "-t", "UTF8_STRING"],
              input=os.fsencode(pasted), stdout=S.DEVNULL, stderr=S.DEVNULL, check=True)
        control = X.XKeysymToKeycode(display, X.XStringToKeysym(b"Control_L"))
        for shortcut in ("o", "v"):
            T.XTestFakeKeyEvent(display, control, 1, 0)
            key(shortcut)
            T.XTestFakeKeyEvent(display, control, 0, 0)
            sync()
        key("Return")
        until(lambda: "137 x 83 | 100% | 0 deg" in title(w))
        key("Left")
        until(lambda: "960 x 540 | 100% | 0 deg" in title(w))
        print("PASS Unicode path paste and folder navigation")
        key("equal")
        key("equal")
        before = ImageGrab.grab().crop((x + 200, y + 155, x + 800, y + 540))
        T.XTestFakeMotionEvent(display, 0, x + 490, y + 300, 0)
        T.XTestFakeButtonEvent(display, 1, 1, 0)
        sync()
        T.XTestFakeMotionEvent(display, 0, x + 630, y + 300, 0)
        sync()
        T.XTestFakeButtonEvent(display, 1, 0, 0)
        sync()
        after = ImageGrab.grab().crop((x + 200, y + 155, x + 800, y + 540))
        assert ImageChops.difference(before, after).getbbox()
        print("PASS panning changes the zoomed image viewport")


        click(x + a - 67, y + 20)
        until(lambda: "_NET_WM_STATE_MAXIMIZED_HORZ" in state(w) and "_NET_WM_STATE_MAXIMIZED_VERT" in state(w))
        x2, y2, a2, b2 = geometry(w)
        assert a2 >= a and b2 >= b
        print("PASS maximize")
        click(x2 + a2 - 67, y2 + 20)
        until(lambda: "_NET_WM_STATE_MAXIMIZED_HORZ" not in state(w))
        until(lambda: geometry(w)[2:] == (a,b))
        print("PASS restore")
        x,y,a,b = geometry(w)
        click(x + a - 103, y + 20)
        until(lambda: "Iconic" in state(w))
        print("PASS minimize")
        X.XMapRaised(display, int(w,16))
        sync(.5)
        until(lambda: "Normal" in state(w))
        X.XSetInputFocus(display, int(w,16), 1, 0)
        sync()
        print("PASS reopen")
        x,y,a,b = geometry(w)
        T.XTestFakeMotionEvent(display,0,x+150,y+22,0)
        T.XTestFakeButtonEvent(display,1,1,0)
        sync(.25)
        T.XTestFakeMotionEvent(display,0,x+230,y+72,0)
        sync(.25)
        T.XTestFakeButtonEvent(display,1,0,0)
        sync(.5)
        assert geometry(w)[:2] != (x,y)
        print("PASS drag")
        x,y,a,b = geometry(w)
        click(x+a-31,y+20)
        assert photo.wait(timeout=5) == 0
        print("PASS close")
    finally:
        stop(photo)
        stop(wm)
        X.XCloseDisplay(display)
