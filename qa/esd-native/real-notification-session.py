#!/usr/bin/python3 -I
"""Real MayOS notification CLI/GTK regression test, only in a disposable Xvfb user bus.

Invoke: xvfb-run -a ... dbus-run-session -- /usr/bin/python3 -I -B THIS /absolute/notifications.py
Supply isolated mode-0700 HOME/XDG_RUNTIME_DIR; bound the whole wrapper with timeout.
Never prints window contents, raw D-Bus messages or daemon logs. Not a guest/ISO test.
"""
import contextlib
import os
import pwd
import re
import signal
import stat
import subprocess as sp
import sys
import time
from pathlib import Path

from gi.repository import Gio, GLib

PY = "/usr/bin/python3"
BUS, CENTER = "org.freedesktop.Notifications", "org.mayos.NotificationCenter"
DB, DB_PATH, OBJ = "org.freedesktop.DBus", "/org/freedesktop/DBus", "/org/freedesktop/Notifications"
children = set()
stage = "isolation"


class Failure(Exception):
    pass


def need(ok, label):
    if not ok:
        raise Failure(label)


def private_session():
    uid = os.getuid()
    need(uid and uid == os.geteuid(), "ordinary UID required")
    home, runtime = (Path(os.environ[k]) for k in ("HOME", "XDG_RUNTIME_DIR"))
    for d in (home, runtime):
        st = d.lstat()
        need(d.is_absolute() and stat.S_ISDIR(st.st_mode) and st.st_uid == uid
             and stat.S_IMODE(st.st_mode) == 0o700, "private directories required")
    need(home.resolve() != Path(pwd.getpwuid(uid).pw_dir).resolve()
         and runtime.resolve() != Path(f"/run/user/{uid}").resolve()
         and home.resolve() != runtime.resolve(), "refusing account home or runtime")
    need(not any(os.environ.get(k) for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "WAYLAND_DISPLAY")),
         "use a clean test environment")
    parent = Path("/proc") / str(os.getppid())
    need((parent / "exe").resolve() == Path("/usr/bin/dbus-run-session"), "private bus wrapper required")
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    need(re.fullmatch(r"unix:(?:path|abstract)=[^;]+", address), "private local bus required")
    display = re.fullmatch(r":([0-9]+)(?:\.0)?", os.environ.get("DISPLAY", ""))
    need(display, "private local display required")
    lock = Path(f"/tmp/.X{display[1]}-lock")
    xpid = int(lock.read_text(encoding="ascii").strip())
    server = Path("/proc") / str(xpid)
    # xvfb-run started both this particular Xvfb and our dbus-run-session.
    def parent_pid(proc):
        return re.search(r"^PPid:\s*(\d+)$", (proc / "status").read_text(), re.M)[1]
    need(server.stat().st_uid == uid and (server / "exe").resolve() == Path("/usr/bin/Xvfb")
         and parent_pid(server) == parent_pid(parent), "refusing a non-test X server")
    return runtime, address


def launch(args, *, env=None, capture=False):
    proc = sp.Popen(args, stdin=sp.DEVNULL, stdout=sp.PIPE if capture else sp.DEVNULL,
                    stderr=sp.DEVNULL, env=env, start_new_session=True)
    children.add(proc)
    return proc


def finish(proc, limit, expected=0):
    data, _ = proc.communicate(timeout=limit)
    children.remove(proc)
    codes = expected if isinstance(expected, tuple) else (expected,)
    need(proc.returncode in codes, f"expected {codes}, got {proc.returncode}")
    return data or b""


def run(args, *, limit=4, expected=0, env=None, capture=False):
    return finish(launch(args, env=env, capture=capture), limit, expected)


def cleanup():
    # Only our direct, still-live process groups. Never signal a D-Bus owner by inferred PID.
    for sig in (signal.SIGTERM, signal.SIGKILL):
        end = time.monotonic() + 2
        for p in tuple(children):
            if p.poll() is None:
                try:
                    os.killpg(p.pid, sig)
                except ProcessLookupError:
                    pass
        for p in tuple(children):
            try:
                p.wait(timeout=max(0, end-time.monotonic()))
                children.remove(p)
            except sp.TimeoutExpired:
                pass
    need(not children, "child cleanup timed out")


def center_viewable(pid):
    # No window manager needed. Find exact class, verify both WM_CLASS components,
    # originating process and X's actual map state; never print the private tree.
    tree = run(["/usr/bin/xwininfo", "-root", "-tree"], capture=True)
    pattern = rb'^\s*(0x[0-9a-fA-F]+)\b[^\n]*\("mayos-notifications"\s+"MayOSNotificationCenter"\)'
    for wid in re.findall(pattern, tree, re.M):
        args = ["-id", wid.decode("ascii")]
        props = run(["/usr/bin/xprop", *args, "WM_CLASS", "_NET_WM_PID"], capture=True)
        if (b'WM_CLASS(STRING) = "mayos-notifications", "MayOSNotificationCenter"' not in props.splitlines()
                or f"_NET_WM_PID(CARDINAL) = {pid}".encode() not in props.splitlines()):
            continue
        attrs = run(["/usr/bin/xwininfo", *args, "-stats"], capture=True)
        if re.search(rb"^\s*Map State: IsViewable\s*$", attrs, re.M):
            return True
    return False


def main(source, finalizers):
    global stage
    runtime, address = private_session()
    os.umask(0o077)
    need(source.is_absolute() and source.is_file() and "\n" not in str(source), "absolute source file required")
    product = [PY, "-I", "-B", str(source)]
    os.environ.update(GDK_BACKEND="x11", GSETTINGS_BACKEND="memory", NO_AT_BRIDGE="1", LC_ALL="C.UTF-8")
    # All helper calls use the private address, never the system bus or autolaunch.
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    conn = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
    conn.set_exit_on_close(False)

    def call(dest, path, iface, method, params, typ):
        return conn.call_sync(dest, path, iface, method, params, GLib.VariantType.new(typ),
                              Gio.DBusCallFlags.NO_AUTO_START, 1500, None).unpack()

    def driver(method, arg=None, typ="()"):
        return call(DB, DB_PATH, DB, method, GLib.Variant("(s)", (arg,)) if arg is not None else None, typ)

    def owned():
        return driver("NameHasOwner", BUS, "(b)")[0]

    def identity(pid):
        unique = driver("GetNameOwner", BUS, "(s)")[0]
        need(Gio.dbus_is_unique_name(unique)
             and driver("GetConnectionUnixProcessID", unique, "(u)")[0] == pid
             and driver("GetConnectionUnixUser", unique, "(u)")[0] == os.getuid(), "wrong bus owner")
        return unique

    def later(seconds, *, env=None):
        # No mock service: exec the same real GTK daemon without changing the launched PID.
        code = "import os,sys,time;time.sleep(float(sys.argv[1]));os.execv(sys.argv[2],sys.argv[2:])"
        return launch([PY, "-I", "-c", code, str(seconds), *product], env=env)

    def waiter(pid):
        return launch([*product, "--wait-ready", str(pid)])

    # A genuinely activatable real daemon makes the no-autostart check non-vacuous,
    # even if the hosted runner lacks a preinstalled desktop notification provider.
    stage = "private activation control"
    services = runtime / "dbus-1/services"
    services.mkdir(parents=True, exist_ok=True, mode=0o700)
    manifest = services / (BUS + ".service")
    with manifest.open("x", encoding="utf-8") as f:
        finalizers.callback(manifest.unlink, missing_ok=True)
        f.write("[D-BUS Service]\nName=" + BUS + "\nExec=" + PY + " -I -B " + GLib.shell_quote(str(source)) + "\n")
    driver("ReloadConfig")
    need(BUS in driver("ListActivatableNames", typ="(as)")[0] and not owned(), "activation control unavailable")
    changes = []
    def changed(conn, sender, path, iface, signal_name, params, *unused):
        name, old, new = params.unpack()
        if name == BUS:
            changes.append((old, new))
    conn.signal_subscribe(DB, DB, "NameOwnerChanged", DB_PATH, BUS, Gio.DBusSignalFlags.NONE, changed)
    need(not owned(), "notification name already owned")

    stage = "argument and missing bus contract"
    for invalid in ([], ["0"], ["not-a-pid"], ["2", "extra"]):
        run([*product, "--wait-ready", *invalid], expected=2)
    no_bus = os.environ.copy()
    del no_bus["DBUS_SESSION_BUS_ADDRESS"]
    run([*product, "--wait-ready", str(os.getpid())], env=no_bus, expected=7)

    stage = "daemon exits before readiness"
    # Real GTK startup fails on this intentionally absent display; reap before checking its dead PID.
    early = later(1, env=dict(os.environ, DISPLAY=""))
    first_wait = waiter(early.pid)
    finish(early, 6, 1)
    finish(first_wait, 4, 4)
    need(not owned(), "unexpected early owner")

    stage = "seven-second cold start"
    start = time.monotonic()
    daemon = later(7)
    ready = waiter(daemon.pid)
    for _ in range(8):
        need(daemon.poll() is None, "cold child exited")
        # Exact prior desktop-session retry policy, using the actual product --ping.
        run(["/usr/bin/timeout", "0.5", *product, "--ping"], limit=2, expected=(1, 124))
        time.sleep(0.1)
    need(not owned() and ready.poll() is None, "legacy miss not reproduced")
    finish(ready, max(0.1, start+25-time.monotonic()))
    need(time.monotonic()-start >= 7 and daemon.poll() is None, "false early readiness")
    unique = identity(daemon.pid)
    call(unique, OBJ, CENTER, "Ping", None, "()")
    run([*product, "--ping"])
    print("old-probes=8-misses delayed-exec=7s new-wait=ready identity=pid+uid+unique-ping", flush=True)

    stage = "matching PID with unresponsive Ping"
    # Hold only our verified child. A PID/name check alone must not report readiness.
    try:
        daemon.send_signal(signal.SIGSTOP)
        end = time.monotonic() + 2
        while True:
            pid, status = os.waitpid(daemon.pid, os.WUNTRACED | os.WNOHANG)
            if pid:
                need(os.WIFSTOPPED(status), "owned child did not stop")
                break
            need(time.monotonic() < end, "pause not observed")
            time.sleep(0.02)
        need(identity(daemon.pid) == unique, "paused owner changed")
        suspended_wait = waiter(daemon.pid)
        try:
            suspended_wait.wait(timeout=2)
        except sp.TimeoutExpired:
            pass
        else:
            raise Failure("waiter returned while the matching owner could not answer Ping")
    finally:
        if daemon.poll() is None:
            daemon.send_signal(signal.SIGCONT)
    finish(suspended_wait, 6)
    need(identity(daemon.pid) == unique, "resumed owner changed")
    print("matching-pid-unresponsive=still-waiting resumed-unique-owner=ready", flush=True)

    stage = "foreign PID and second real provider"
    finish(waiter(os.getpid()), 4, 5)  # Live, same UID, but not the real provider.
    run(product, limit=6, expected=1)  # Authentic second server must exit, not queue/steal.
    need(identity(daemon.pid) == unique, "original owner changed")

    stage = "real notification and mapped GTK center"
    name, vendor, version, spec = call(unique, OBJ, BUS, "GetServerInformation", None, "(ssss)")
    need((name, vendor) == ("MayOS Notifications", "MayOS") and version and spec, "wrong server information")
    note_id = run(["/usr/bin/notify-send", "--print-id", "--app-name=MayOS QA",
                   "--hint=boolean:suppress-sound:true", "--expire-time=10000",
                   "MayOS QA", "Private notification preflight"], capture=True).strip()
    need(re.fullmatch(rb"[1-9][0-9]{0,9}", note_id) and int(note_id) <= 0xffffffff, "invalid notification ID")
    need(not center_viewable(daemon.pid), "center was visible before request")
    run([*product, "--center"])
    end = time.monotonic() + 5
    while not center_viewable(daemon.pid):
        need(time.monotonic() < end, "center not mapped")
        time.sleep(0.08)
    need(identity(daemon.pid) == unique, "window and bus owner changed")
    print("notify-send=accepted standard-info=ok center=wm-class+pid+IsViewable", flush=True)

    stage = "exit, release and bounded no-owner timeout"
    daemon.terminate()
    finish(daemon, 5)  # Product's GLib SIGTERM path, not a forced kill.
    finish(waiter(daemon.pid), 4, 4)
    run([*product, "--ping"], expected=1)
    run([*product, "--center"], expected=1)
    need(not owned(), "owner remained or autoactivated after stop")
    start = time.monotonic()
    finish(waiter(os.getpid()), 25, 6)
    need(15 <= time.monotonic()-start <= 25 and not owned(), "timeout or activation regression")
    # A bus round trip orders the end of this session observation. Collect only
    # ownership transitions for this single public name, not raw bus traffic.
    ctx = GLib.MainContext.default()
    end = time.monotonic() + 2
    while len(changes) < 2 and time.monotonic() < end:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.02)
    while ctx.pending():
        ctx.iteration(False)
    need(changes == [("", unique), (unique, "")], "unexpected ownership transitions")
    conn.close_sync(None)
    print("negative-contract=2,4,5,6,7 duplicate=refused original-owner=released no-autostart=ok", flush=True)


def interrupted(signum, frame):
    raise Failure("global deadline or interruption")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_absolute():
        sys.exit("usage: real-notification-session.py /absolute/notifications.py")
    signal.signal(signal.SIGALRM, interrupted)
    signal.signal(signal.SIGTERM, interrupted)
    signal.alarm(70)
    try:
        with contextlib.ExitStack() as finalizers:
            try:
                main(Path(sys.argv[1]), finalizers)
            finally:
                signal.alarm(0)
                cleanup()
    except Failure as exc:
        sys.exit(f"MayOS real notification preflight FAIL ({stage}): {exc}")
    except (OSError, ValueError, KeyError, GLib.Error, sp.SubprocessError) as exc:
        sys.exit(f"MayOS real notification preflight FAIL ({stage}): {type(exc).__name__}")
    print("MAYOS_REAL_NOTIFICATION_PREFLIGHT=PASS", flush=True)
