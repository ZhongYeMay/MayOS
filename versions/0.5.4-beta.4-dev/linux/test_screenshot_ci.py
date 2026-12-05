"""Run inside a disposable Xvfb session, with an already compiled binary."""
import ctypes as C
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from PIL import Image, ImageChops, ImageGrab

x = C.CDLL('libX11.so.6')
t = C.CDLL('libXtst.so.6')
x.XOpenDisplay.restype = C.c_void_p
x.XOpenDisplay.argtypes = [C.c_char_p]
x.XCloseDisplay.argtypes = [C.c_void_p]
x.XSync.argtypes = [C.c_void_p, C.c_int]
x.XStringToKeysym.argtypes = [C.c_char_p]
x.XStringToKeysym.restype = C.c_ulong
x.XKeysymToKeycode.argtypes = [C.c_void_p, C.c_ulong]
x.XKeysymToKeycode.restype = C.c_ubyte
t.XTestFakeMotionEvent.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_ulong]
t.XTestFakeButtonEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]
t.XTestFakeKeyEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]
assert os.environ.get('DISPLAY'), 'Use a disposable Xvfb display'
d = x.XOpenDisplay(None)
assert d
binary = str(Path(sys.argv[1]).resolve())
active = None

def sync():
    x.XSync(d, 0)
    time.sleep(.15)

def key(name):
    code = x.XKeysymToKeycode(d, x.XStringToKeysym(name.encode()))
    assert code
    t.XTestFakeKeyEvent(d, code, 1, 0)
    t.XTestFakeKeyEvent(d, code, 0, 0)
    sync()

def move(a, b):
    t.XTestFakeMotionEvent(d, 0, a, b, 0)
    sync()

def drag(a, b, c, e):
    move(a, b)
    t.XTestFakeButtonEvent(d, 1, 1, 0)
    sync()
    move(c, e)
    t.XTestFakeButtonEvent(d, 1, 0, 0)
    sync()

def start(path=None, home=None):
    global active
    args = [binary] if path is None else [binary, str(path)]
    env = dict(os.environ, HOME=str(home)) if home is not None else None
    active = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(60):
        assert active.poll() is None, active.communicate()
        if 'MayOS Screenshot' in subprocess.check_output(['xwininfo', '-root', '-tree'], text=True):
            time.sleep(.3)
            return
        time.sleep(.1)
    raise RuntimeError('Screenshot window did not open')

def finish():
    global active
    assert active.wait(timeout=5) == 0, active.communicate()
    active.communicate()
    active = None
    time.sleep(.1)

try:
    x.XDefaultRootWindow.argtypes = [C.c_void_p]
    x.XDefaultRootWindow.restype = C.c_ulong
    x.XSetWindowBackground.argtypes = [C.c_void_p, C.c_ulong, C.c_ulong]
    x.XClearWindow.argtypes = [C.c_void_p, C.c_ulong]
    window = x.XDefaultRootWindow(d)
    x.XSetWindowBackground(d, window, 0x88ced1)
    x.XClearWindow(d, window)
    sync()
    expected = ImageGrab.grab().convert('RGB')
    assert expected.width >= 1280 and expected.height >= 800
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        region = root / 'region.png'
        start(region)
        drag(1100, 760, 420, 230)
        key('Return')
        finish()
        with Image.open(region) as im:
            assert im.size == (680, 530)
            assert not ImageChops.difference(im.convert('RGB'), expected.crop((420,230,1100,760))).getbbox()
        print('PASS region pixels and reversed drag')
        full = root / 'full.png'
        start(full)
        key('f')
        key('Return')
        finish()
        with Image.open(full) as im:
            assert im.size == expected.size
            assert not ImageChops.difference(im.convert('RGB'), expected).getbbox()
        print('PASS full screen pixels; overlay excluded')
        start(root / 'clipboard-only.png')
        drag(100, 200, 320, 360)
        button_x = (expected.width - 640) // 2 + 9 + 2 * ((640 - 18) // 5) + 15
        move(button_x, 45)
        t.XTestFakeButtonEvent(d, 1, 1, 0)
        t.XTestFakeButtonEvent(d, 1, 0, 0)
        sync()
        finish()
        data = subprocess.check_output(
            ['xclip', '-selection', 'clipboard', '-t', 'image/png', '-o'], timeout=5)
        with Image.open(io.BytesIO(data)) as image:
            assert image.size == (220, 160)
            assert not ImageChops.difference(image.convert('RGB'), expected.crop((100, 200, 320, 360))).getbbox()
        assert not (root / 'clipboard-only.png').exists()
        subprocess.run(['xclip', '-selection', 'clipboard', '-loops', '1'],
                       input=b'', stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        print('PASS toolbar clipboard PNG and exact region pixels')

        cancelled = root / 'cancel.png'
        start(cancelled)
        drag(20,20,100,100)
        key('Escape')
        finish()
        assert not cancelled.exists()
        print('PASS cancel')
        old = region.read_bytes()
        start(region)
        key('f')
        key('Return')
        assert active.poll() is None
        key('Escape')
        finish()
        assert region.read_bytes() == old
        print('PASS existing output preserved')
        link = root / 'link.png'
        link.symlink_to(region)
        start(link)
        key('f')
        key('Return')
        assert active.poll() is None
        key('Escape')
        finish()
        assert link.is_symlink() and region.read_bytes() == old
        print('PASS symlink output refused')
        start(cancelled)
        key('Return')
        assert active.poll() is None
        key('Escape')
        finish()
        assert not cancelled.exists()
        print('PASS empty selection refused')
        start(home=root)
        key('f')
        key('Return')
        finish()
        captures = list(root.glob('MayOS-Screenshot-*.png'))
        assert len(captures) == 1
        with Image.open(captures[0]) as im:
            assert im.size == expected.size
            assert not ImageChops.difference(im.convert('RGB'), expected).getbbox()
        assert captures[0].stat().st_mode & 0o777 == 0o600
        print('PASS default home filename and private permissions')
finally:
    if active and active.poll() is None:
        active.terminate()
        active.wait(timeout=5)
    x.XCloseDisplay(d)
