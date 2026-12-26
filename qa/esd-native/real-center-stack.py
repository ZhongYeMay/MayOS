#!/usr/bin/python3 -I
"""Real MayOS/Openbox stacking preflight, only inside disposable xvfb-run/dbus-run-session.

Takes an absolute authentic installed-desktop ELF and absolute notifications.py.
The actual helper RPC substitutes for the bell only here (host has no installed
/usr/lib/mayos notification helper). The QEMU physical bell/UI gate is separate.
No raw logs, screenshots, window labels, coordinates or process IDs are emitted.
"""
import os
import pwd
import re
import signal
import stat
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path
from gi.repository import Gio, GLib

PY = "/usr/bin/python3"
BUS = "org.freedesktop.Notifications"
DB = "org.freedesktop.DBus"
DBPATH = "/org/freedesktop/DBus"
CLASS = ("mayos-notifications", "MayOSNotificationCenter")
CONTROL = ("mayos-stack-control", "MayOSStackControl")
FRAME = (1920, 1080)
children = set()
stage = "isolation"
deadline = 0.0


class Failure(Exception):
    pass


def need(condition, label):
    if not condition:
        raise Failure(label)


def private_session():
    uid = os.getuid()
    need(uid and uid == os.geteuid(), "ordinary UID required")
    home, runtime = (Path(os.environ[k]) for k in ("HOME", "XDG_RUNTIME_DIR"))
    for path in (home, runtime):
        st = path.lstat()
        need(path.is_absolute() and stat.S_ISDIR(st.st_mode) and st.st_uid == uid
             and stat.S_IMODE(st.st_mode) == 0o700, "private directories required")
    need(home.resolve() != Path(pwd.getpwuid(uid).pw_dir).resolve()
         and runtime.resolve() != Path(f"/run/user/{uid}").resolve()
         and home.resolve() != runtime.resolve() and not any(home.iterdir()),
         "fresh disposable home/runtime required")
    need(not any(os.environ.get(k) for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "WAYLAND_DISPLAY",
                                            "MAYOS_PROFILE_DIR", "MAYOS_FIRST_RUN")),
         "clean test environment required")
    parent = Path("/proc") / str(os.getppid())
    need((parent / "exe").resolve() == Path("/usr/bin/dbus-run-session"), "private bus wrapper required")
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    need(re.fullmatch(r"unix:(?:path|abstract)=[^;]+", address), "private local bus required")
    display = re.fullmatch(r":([0-9]+)(?:\.0)?", os.environ.get("DISPLAY", ""))
    need(display, "private local display required")
    xpid = int(Path(f"/tmp/.X{display[1]}-lock").read_text(encoding="ascii").strip())
    server = Path("/proc") / str(xpid)
    def parent_pid(proc):
        return re.search(r"^PPid:\s*(\d+)$", (proc / "status").read_text(), re.M)[1]
    need(server.stat().st_uid == uid and (server / "exe").resolve() == Path("/usr/bin/Xvfb")
         and parent_pid(server) == parent_pid(parent), "refusing a non-test X server")
    # The actual C shell attempts a best-effort serial log. Never use a host tty.
    need(not os.access("/dev/ttyS0", os.W_OK), "host serial device must not be writable")
    return home, runtime, address


def launch(args, *, env=None, capture=False, log=None):
    p = sp.Popen(args, env=env, stdin=sp.DEVNULL, stdout=sp.PIPE if capture else sp.DEVNULL,
                 stderr=log if log is not None else sp.DEVNULL, start_new_session=True)
    children.add(p)
    return p


def run(*args, timeout=4, env=None):
    p = launch(list(map(str, args)), env=env, capture=True)
    data, _ = p.communicate(timeout=timeout)
    children.remove(p)
    need(p.returncode == 0 and len(data) <= 128*1024, "local X11 or product command failed")
    return data.decode("utf-8", "replace")


def cleanup():
    # Only groups created by this script; no X IDs or bus-inferred PID signalled.
    # Give every group a shared grace period; poll after reaping the leader as
    # a forked helper can briefly outlive it. F1 uses built-in MayShell only.
    for sig in (signal.SIGTERM, signal.SIGKILL):
        end = time.monotonic() + 2
        for p in tuple(children):
            try:
                os.killpg(p.pid, sig)
            except ProcessLookupError:
                pass
        while children and time.monotonic() < end:
            for p in tuple(children):
                if p.poll() is None:
                    continue
                try:
                    os.killpg(p.pid, 0)
                except ProcessLookupError:
                    children.remove(p)
            if children:
                time.sleep(.04)
    need(not children, "test process group cleanup incomplete")


def wait(test, label, seconds=9):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        result = test()
        if result:
            return result
        time.sleep(.08)
    raise Failure(label)


def xprop(*args):
    return run("/usr/bin/xprop", *args)


def xdo(*args):
    return run("/usr/bin/xdotool", *args, timeout=5)


def ids(text):
    return [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", text) if int(x, 16)]


def root_ids(name):
    return ids(xprop("-root", name))


def prop(wid, *names):
    return xprop("-id", hex(wid), *names)


def active(wid):
    return root_ids("_NET_ACTIVE_WINDOW") == [wid]


def state(wid):
    return prop(wid, "_NET_WM_STATE")


def rect(wid):
    info = run("/usr/bin/xwininfo", "-id", hex(wid), "-stats")
    def number(label):
        m = re.search(r"^\s*"+re.escape(label)+r":\s*(-?\d+)\s*$", info, re.M)
        need(m, "missing X11 geometry field")
        return int(m[1])
    x, y, w, h = (number(v) for v in ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height"))
    return x, y, w, h, bool(re.search(r"^\s*Map State: IsViewable\s*$", info, re.M))


def workarea():
    value = xprop("-root", "_NET_CURRENT_DESKTOP")
    m = re.search(r"\s=\s(\d+)$", value.strip())
    need(m, "Openbox desktop index unavailable")
    index = int(m[1])
    value = xprop("-root", "_NET_WORKAREA").partition("=")[2]
    numbers = [int(v) for v in re.findall(r"-?\d+", value)]
    need(4*(index+1) <= len(numbers), "Openbox workarea unavailable")
    x, y, w, h = numbers[4*index:4*index+4]
    need(x >= 0 and y >= 0 and w > 0 and h > 0 and x+w <= FRAME[0] and y+h <= FRAME[1],
         "invalid private workarea")
    return x, y, w, h


def frame_rect(wid):
    x, y, w, h, visible = rect(wid)
    ext = prop(wid, "_NET_FRAME_EXTENTS").partition("=")[2]
    margins = [int(v) for v in re.findall(r"\d+", ext)]
    need(len(margins) == 4 and all(v <= 100 for v in margins), "Openbox frame extents unavailable")
    left, right, top, bottom = margins
    return x-left, y-top, w+left+right, h+top+bottom, visible


def in_area(box, area):
    x, y, w, h, visible = box
    ax, ay, aw, ah = area
    return visible and w > 0 and h > 0 and ax <= x and ay <= y and x+w <= ax+aw and y+h <= ay+ah


def named(name, *, managed=True):
    if not managed:
        tree = run("/usr/bin/xwininfo", "-root", "-tree")
        return [int(v, 16) for v in re.findall(r'^\s*(0x[0-9a-fA-F]+)\s+"'+re.escape(name)+r'":', tree, re.M)]
    return [wid for wid in root_ids("_NET_CLIENT_LIST")
            if re.search(r'^(_NET_WM_NAME\(UTF8_STRING\)|WM_NAME\(STRING\)) = "'+re.escape(name)+r'"$',
                         prop(wid, "WM_NAME", "_NET_WM_NAME"), re.M)]


def classes(pair, pid):
    name, cls = pair
    found = []
    for wid in root_ids("_NET_CLIENT_LIST"):
        data = prop(wid, "WM_CLASS", "_NET_WM_PID")
        if f'WM_CLASS(STRING) = "{name}", "{cls}"' in data.splitlines():
            need(f"_NET_WM_PID(CARDINAL) = {pid}" in data.splitlines(), "unexpected window class owner")
            found.append(wid)
    need(len(found) <= 1, "duplicate genuine window class")
    return found


def stack_bits(shell, window):
    order = root_ids("_NET_CLIENT_LIST_STACKING")
    return (active(window), shell in order and window in order and order.index(window)>order.index(shell),
            "_NET_WM_STATE_BELOW" in state(shell), "_NET_WM_STATE_ABOVE" not in state(window))


def external_stack(shell, window):
    return all(stack_bits(shell,window))


def shell_stack(shell, window):
    order = root_ids("_NET_CLIENT_LIST_STACKING")
    return (active(shell) and shell in order and window in order and order.index(shell) > order.index(window)
            and "_NET_WM_STATE_BELOW" not in state(shell))


def stable(test, label):
    # Openbox may settle asynchronously; require a continuous one-second run
    # of real positive samples, not merely a transient active-window event.
    end, since = time.monotonic()+9, None
    while time.monotonic() < end:
        if test():
            now = time.monotonic()
            if since is None:
                since = now
            if now-since >= 1.0:
                return
        else:
            since = None
        time.sleep(.12)
    raise Failure(label)


def log_size(file):
    length = os.fstat(file.fileno()).st_size
    need(length <= 256*1024, "private shell log exceeded bound")
    return length


def log_seen(file, marker, start=0):
    return marker in os.pread(file.fileno(), log_size(file)-start, start).splitlines()


def click(x, y):
    xdo("mousemove", x, y, "click", 1)


GTK_CONTROL = """import gi,signal
gi.require_version('Gtk','3.0')
from gi.repository import Gtk,GLib
w=Gtk.Window(title='Private stack control')
w.set_wmclass('mayos-stack-control','MayOSStackControl')
w.set_default_size(320,220)
w.set_position(Gtk.WindowPosition.CENTER)
w.add(Gtk.Label(label='Private stack control'))
w.connect('destroy',Gtk.main_quit)
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT,signal.SIGTERM,lambda:(Gtk.main_quit(),False)[1])
w.show_all()
w.present()
Gtk.main()
"""


VISUAL_WORKER = r"""import io, os, re, runpy, subprocess, sys, time
from PIL import Image
budget=float(sys.argv[2]); end=time.monotonic()+budget
calls=0; budget_hit=False
raw=sys.stdin.buffer.read(1920*1080*3+1)
if len(raw)!=1920*1080*3: sys.exit(1)
frame=Image.frombytes("RGB",(1920,1080),raw)
del raw
whole_zh=whole_en="unknown"
allowed_opts={("chi_sim+eng","11",False),("chi_sim+eng","11",True),
              ("chi_sim","7",False),("eng","7",False),("chi_sim","8",False),("eng","8",False)}
def words(im,box=None,lang="chi_sim+eng",psm="6",tsv=False):
    global calls,budget_hit
    if (lang,str(psm),bool(tsv)) not in allowed_opts: raise ValueError("unsupported OCR options")
    left=end-time.monotonic()
    if calls>=24 or left<=0:
        budget_hit=True
        raise subprocess.TimeoutExpired("tesseract",0)
    calls+=1
    img=im.crop(box) if box else im
    buf=io.BytesIO(); img.save(buf,format="PNG")
    args=["/usr/bin/tesseract","stdin","stdout","-l",lang,"--psm",str(psm)]
    if tsv: args.append("tsv")
    return subprocess.run(args,input=buf.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          timeout=min(4.0,max(.05,end-time.monotonic())),check=True,
                          env=dict(os.environ,OMP_THREAD_LIMIT="2")).stdout.decode("utf-8")
def bits(text,caps):
    text=re.sub(r"\s+","",text).lower()
    return "".join("1" if t in text else "0" for t in caps)
try:
    # The legacy whole-frame comparison and new structural detector share
    # exactly these pixels, and their OCR calls share the 24-call limit.
    whole=words(frame,lang="chi_sim+eng",psm="11")
    whole_zh=bits(whole,("通知中心","勿扰","提示音","按应用"))
    whole_en=bits(whole,("notificationcenter","donotdisturb","sound","appsettings"))
    del whole
    judge=runpy.run_path(sys.argv[1])["center_visual"]
    good,evidence=judge(frame,words)
    allowed={"no-native-frame","no-exact-title","exact-title","pane","no-pane","chrome","no-chrome",
             "slots","no-slots","same-language-four","scale-1","scale-2","scale-3","psm-7","psm-8","no-four",
             "budget","ocr-unavailable"}
    if type(good) is not bool or not evidence or any(v not in allowed for v in evidence): raise ValueError("unknown evidence")
    status=("match" if good else "budget" if budget_hit or "budget" in evidence
            else "unavailable" if "ocr-unavailable" in evidence or "no-native-frame" in evidence else "miss")
    detail="budget" if budget_hit else ",".join(evidence)
except subprocess.TimeoutExpired:
    status,detail="budget","budget"
except Exception:
    status,detail="unavailable","ocr-unavailable"
print("whole-zh="+whole_zh+" whole-en="+whole_en+" result="+status+" evidence="+detail,flush=True)"""


def observe_center_visual():
    """One genuine private root frame, non-acceptance only; no disk or raw OCR output."""
    remaining=deadline-time.monotonic()
    budget=min(18.0,remaining-30.0)
    if budget<4:
        print("center-visual non-acceptance: source=none result=skipped evidence=budget",flush=True)
        return
    detector=Path(__file__).resolve().with_name("center-visual.py")
    if not detector.is_file():
        print("center-visual non-acceptance: source=none result=unavailable evidence=detector",flush=True)
        return
    try:
        import gi
        gi.require_version("Gdk","3.0")
        from gi.repository import Gdk
        from PIL import Image
        ready,_=Gdk.init_check([])
        if not ready:
            raise RuntimeError
        root=Gdk.get_default_root_window()
        if root is None or tuple(root.get_geometry()[2:])!=FRAME:
            raise RuntimeError
        pix=Gdk.pixbuf_get_from_window(root,0,0,*FRAME)
        if pix is None or (pix.get_width(),pix.get_height())!=FRAME or pix.get_bits_per_sample()!=8:
            raise RuntimeError
        channels=pix.get_n_channels()
        if channels not in (3,4):
            raise RuntimeError
        mode="RGB" if channels==3 else "RGBA"
        frame=Image.frombytes(mode,FRAME,bytes(pix.get_pixels()),"raw",mode,pix.get_rowstride(),1).convert("RGB")
        raw=frame.tobytes()
    except (ImportError,GLib.Error,OSError,TypeError,ValueError,RuntimeError,AttributeError):
        print("center-visual non-acceptance: source=none result=unavailable evidence=capture",flush=True)
        return
    budget=min(budget,18.0,deadline-time.monotonic()-30.0)
    if budget<3:
        print("center-visual non-acceptance: source=gdk-xvfb-root result=skipped evidence=budget",flush=True)
        return
    try:
        proc=sp.Popen([PY,"-I","-B","-c",VISUAL_WORKER,str(detector),str(max(1.0,budget-.5))],
                      stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,start_new_session=True)
    except OSError:
        print("center-visual non-acceptance: source=gdk-xvfb-root result=unavailable evidence=ocr-unavailable",flush=True)
        return
    children.add(proc)
    try:
        result,_=proc.communicate(input=raw,timeout=budget)
    except sp.TimeoutExpired:
        # All Tesseract descendants inherit this private worker group.
        try: os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError: pass
        proc.wait(timeout=2)
        end=time.monotonic()+1
        while True:
            try: os.killpg(proc.pid,0)
            except ProcessLookupError: break
            need(time.monotonic()<end,"private visual worker cleanup incomplete")
            time.sleep(.04)
        children.remove(proc)
        print("center-visual non-acceptance: source=gdk-xvfb-root result=budget evidence=budget",flush=True)
        return
    children.remove(proc)
    allowed={b"no-native-frame",b"no-exact-title",b"exact-title",b"pane",b"no-pane",b"chrome",b"no-chrome",
             b"slots",b"no-slots",b"same-language-four",b"scale-1",b"scale-2",b"scale-3",b"psm-7",b"psm-8",b"no-four",
             b"budget",b"ocr-unavailable"}
    m=re.fullmatch(rb"whole-zh=(?:[01]{4}|unknown) whole-en=(?:[01]{4}|unknown) result=(?:match|miss|unavailable|budget) evidence=([a-z0-9,-]{1,128})\n",result)
    if proc.returncode or not m or any(v not in allowed for v in m[1].split(b",")):
        print("center-visual non-acceptance: source=gdk-xvfb-root result=unavailable evidence=ocr-unavailable",flush=True)
    else:
        print("center-visual non-acceptance: source=gdk-xvfb-root "+result.decode("ascii").strip(),flush=True)

def main(shell_path, source, baseline=False):
    global stage
    home, runtime, address = private_session()
    need(shell_path.is_absolute() and source.is_absolute() and shell_path.is_file() and source.is_file()
         and os.access(shell_path, os.X_OK), "explicit authentic installed desktop ELF and notification source required")
    with shell_path.open("rb") as executable:
        need(executable.read(4) == b"\x7fELF", "installed desktop input is not an ELF")
    os.umask(0o077)
    os.environ.update(GDK_BACKEND="x11", GSETTINGS_BACKEND="memory", NO_AT_BRIDGE="1", LC_ALL="C.UTF-8",
                      XDG_CURRENT_DESKTOP="MayOS", MAYOS_FILE_MANAGER="unconfigured")
    for folder in ("Documents", "Downloads", "Pictures", "Videos"):
        (home/folder).mkdir()
    need(not root_ids("_NET_SUPPORTING_WM_CHECK") and not named("MayOS Desktop"),
         "pre-existing window manager or shell")
    screen = run("/usr/bin/xwininfo", "-root", "-stats")
    need(re.search(r"^\s*Width:\s*1920\s*$", screen, re.M)
         and re.search(r"^\s*Height:\s*1080\s*$", screen, re.M), "private 1080p X11 display required")
    conn = Gio.DBusConnection.new_for_address_sync(address,
             Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    conn.set_exit_on_close(False)
    def driver(method, value, reply):
        return conn.call_sync(DB, DBPATH, DB, method, GLib.Variant("(s)", (value,)),
                              GLib.VariantType.new(reply), Gio.DBusCallFlags.NO_AUTO_START, 1500, None).unpack()[0]
    def identity(daemon, expected=None):
        name = driver("GetNameOwner", BUS, "(s)")
        need(daemon.poll() is None and Gio.dbus_is_unique_name(name)
             and driver("GetConnectionUnixProcessID", name, "(u)") == daemon.pid
             and driver("GetConnectionUnixUser", name, "(u)") == os.getuid()
             and (expected is None or name == expected), "unexpected notification bus owner")
        return name

    stage = "authentic Openbox daemon and shell"
    need(not driver("NameHasOwner", BUS, "(b)"), "notification bus name preoccupied")
    wm = launch(["/usr/bin/openbox", "--sm-disable"])
    def wm_ready():
        need(wm.poll() is None, "Openbox exited")
        found = root_ids("_NET_SUPPORTING_WM_CHECK")
        return found and '_NET_WM_NAME(UTF8_STRING) = "Openbox"' in prop(found[0], "_NET_WM_NAME").splitlines()
    wait(wm_ready, "Openbox did not start")
    product = [PY, "-I", "-B", str(source)]
    daemon = launch(product)
    run(*product, "--wait-ready", daemon.pid, timeout=22)
    unique = identity(daemon)
    env = dict(os.environ, MAYOS_NOTIFICATIONS_PID=str(daemon.pid))
    with tempfile.TemporaryFile(dir=runtime) as log:
        shell_proc = launch([str(shell_path)], env=env, log=log)
        wait(lambda: shell_proc.poll() is None and log_seen(log,b"MayOS: desktop ready"), "real desktop never became ready",16)
        shell = wait(lambda: named("MayOS Desktop"), "real X11 shell missing")[0]
        need(named("MayOS Desktop") == [shell], "duplicate installed shell")
        xdo("windowactivate", "--sync", hex(shell))
        wait(lambda: active(shell), "desktop initially not active")
        before = log_size(log)
        xdo("key", "--clearmodifiers", "F1")
        wait(lambda: active(shell) and log_seen(log,b"MayOS: active application menu: terminal",before),
             "authentic F1 did not enter native embedded terminal")
        print("installed-shell=real-elf embedded-terminal=F1+active", flush=True)

        stage = "first genuine center on top of stale embedded focus"
        need(not classes(CLASS,daemon.pid), "center already existed")
        # Actual product helper; the host intentionally does not install the
        # hard-coded /usr/lib path of the C bell launcher.
        run(*product, "--center", env=env, timeout=17)
        center = wait(lambda: classes(CLASS,daemon.pid), "genuine center did not map")[0]
        area = workarea()
        last_bits = None
        def center_ok():
            nonlocal last_bits
            owned = classes(CLASS,daemon.pid)==[center]
            last_bits = (owned,*stack_bits(shell,center),in_area(frame_rect(center),area))
            return all(last_bits)
        if baseline:
            # A separate reviewed old-ELF observation. Authentic identity and
            # real mapped window are still required; do not require the very
            # candidate BELOW policy this mode is intended to compare.
            wait(lambda: classes(CLASS,daemon.pid)==[center] and rect(center)[4],
                 "baseline genuine center was not mapped")
            samples = []
            end = time.monotonic()+1.0
            while True:
                need(classes(CLASS,daemon.pid)==[center] and rect(center)[4],
                     "baseline genuine window unmapped or changed")
                samples.append((*stack_bits(shell,center),in_area(frame_rect(center),area)))
                if time.monotonic() >= end: break
                time.sleep(.12)
            need(identity(daemon,unique)==unique, "baseline notification owner changed")
            fields = ("active","above-shell","shell-below","not-permanent-above","viewable-in-workarea")
            print("baseline-only old-ELF real-F1=ok real-center-owner=ok mapped=yes stack-stable="+
                  ("yes" if all(sample==samples[-1] for sample in samples) else "no")+" "+
                  " ".join(f"{key}="+("yes" if value else "no") for key,value in zip(fields,samples[-1])),
                  flush=True)
            cleanup()
            conn.close_sync(None)
            return

        try:
            stable(center_ok,"genuine center not persistently active/viewable/above shell BELOW/in workarea")
        except Failure:
            if last_bits is not None:
                fields = ("owned-class","active","above-shell","shell-below","not-permanent-above","viewable-in-workarea")
                print("center-stack diagnostic (non-acceptance): "+
                      " ".join(f"{key}="+("yes" if value else "no") for key,value in zip(fields,last_bits)),flush=True)
            raise
        x,y,w,h,_ = frame_rect(center)
        ax,ay,aw,ah = area
        need(abs((2*x+w)-(2*ax+aw)) <= 160 and abs((2*y+h)-(2*ay+ah)) <= 160,
             "first center not within centered workarea tolerance")
        need(identity(daemon,unique)==unique, "center owner changed")
        print("first-center=PID+class+active+viewable+centered+shell-below+above-shell+stable+not-keep-above",flush=True)

        # New visual evidence is optional: the host lifecycle/stack checks
        # remain hard requirements before and after this single observation.
        observe_center_visual()

        stage = "user movement and genuine center reopen"
        original = frame_rect(center)
        xdo("windowmove", "--sync", hex(center), ax+88, ay+128)
        def moved_position():
            b = frame_rect(center)
            if in_area(b,area) and abs(b[0]-original[0])+abs(b[1]-original[1])>=100:
                return b
        moved = wait(moved_position, "real user move did not settle")
        need(active(center), "center lost focus during user move")
        xdo("key", "--clearmodifiers", "Escape")
        wait(lambda: not rect(center)[4], "Escape did not hide actual center")
        run(*product, "--center", env=env, timeout=17)
        stable(center_ok, "reopened center lost its original XID, PID or stack")
        reopened = frame_rect(center)
        need(abs(reopened[0]-moved[0])<=32 and abs(reopened[1]-moved[1])<=32,
             "reopened center discarded user placement")
        xdo("key", "--clearmodifiers", "Escape")
        wait(lambda: not rect(center)[4], "reopened center did not hide")
        print("center-reopen=real-move+same-XID+position-preserved+Escape",flush=True)

        stage = "second independent non-Dock GTK application"
        control = launch([PY,"-I","-B","-c",GTK_CONTROL])
        ordinary = wait(lambda: classes(CONTROL,control.pid), "independent control window missing")[0]
        nx,ny,nw,nh,_ = rect(ordinary)
        click(nx+nw//2, ny+nh//2)
        stable(lambda: classes(CONTROL,control.pid)==[ordinary] and external_stack(shell,ordinary)
               and in_area(frame_rect(ordinary),area), "generic external active window not above lowered shell")

        stage = "real top menu returns to embedded About/Settings"
        before = log_size(log)
        click(32,18)
        def popup():
            matches = named("MayOS Application Menu",managed=False)
            return next((wid for wid in matches if rect(wid)[4]),None)
        menu = wait(popup,"real top-menu overlay did not map above external window")
        need(active(ordinary),"top-menu overlay stole external focus before selection")
        mx,my,mw,mh,_ = rect(menu)
        need(mw>=120 and mh>=144,"top-menu size cannot contain About row")
        # Original fixed second row, source MENU_POPUP_Y=34 and MENU_ROW_HEIGHT=32,
        # physical scale 1.5. First row launcher, second About, third Settings.
        click(mx+min(64,mw//2),my+81)
        wait(lambda: active(shell) and log_seen(log,b"MayOS: active application menu: settings",before)
             and not popup(),"real top-menu selection did not activate embedded Settings")
        wait(lambda: shell_stack(shell,ordinary),"explicit embedded menu activation did not restore shell layer")
        print("unknown-GTK-window=active+shell-below top-menu=real-overlay+embedded-Settings+shell-restored",flush=True)

        stage = "real Dock reselect after external focus"
        nx,ny,nw,nh,_ = rect(ordinary)
        # A raised shell covers the probe now: actual WM activation is an
        # intentional user action here, followed by its real Dock click.
        xdo("windowactivate","--sync",hex(ordinary))
        stable(lambda:external_stack(shell,ordinary),"second normal GTK activation did not lower shell")
        # Same dock_layout/dock_slot_x formula as production and source/linux/ci_dock.py:
        # 8 base slots (including task manager and Trash), plus optional host executables.
        count = 8+sum(os.access(p,os.X_OK) for p in ("/usr/bin/mayos-photos","/usr/bin/mayos-screenshot",
                                                     "/usr/bin/mayos-archive","/usr/bin/firefox-esr"))
        slot = 3  # terminal; no explorer or managed optional application was opened
        logical_x = (1280-(30+57*count))//2+34+57*slot
        before = log_size(log)
        click((3*logical_x+1)//2,1011)
        wait(lambda:active(shell) and log_seen(log,b"MayOS: active application menu: terminal",before),
             "actual Dock click did not restore embedded Terminal")
        wait(lambda:shell_stack(shell,ordinary),"Dock activation did not restore shell layer")
        need(identity(daemon,unique)==unique and shell_proc.poll() is None and control.poll() is None and wm.poll() is None,
             "a genuine test owner unexpectedly exited")
        print("Dock=real-terminal-reselect shell=active+above-ordinary owner=unchanged",flush=True)
        # Stop the product processes before closing the private native log.
        cleanup()
    conn.close_sync(None)


def interrupted(signum, frame):
    raise Failure("global deadline or interruption")


if __name__ == "__main__":
    args = sys.argv[1:]
    baseline = len(args)==3 and args[0]=="--baseline"
    if baseline:
        args=args[1:]
    if len(args)!=2:
        sys.exit("usage: real-center-stack.py [--baseline] /absolute/mayos-desktop-installed /absolute/notifications.py")
    signal.signal(signal.SIGALRM,interrupted)
    signal.signal(signal.SIGTERM,interrupted)
    deadline = time.monotonic()+75
    signal.alarm(75)
    try:
        try:
            main(Path(args[0]),Path(args[1]),baseline)
        finally:
            signal.alarm(0)
            cleanup()
    except Failure as exc:
        sys.exit(f"MayOS real stacking preflight FAIL ({stage}): {exc}")
    except (OSError,ValueError,KeyError,GLib.Error,sp.SubprocessError) as exc:
        sys.exit(f"MayOS real stacking preflight FAIL ({stage}): {type(exc).__name__}")
    print("MAYOS_REAL_CENTER_STACK_BASELINE=OBSERVED" if baseline else "MAYOS_REAL_CENTER_STACK_PREFLIGHT=PASS",flush=True)
