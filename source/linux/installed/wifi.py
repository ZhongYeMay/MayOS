#!/usr/bin/python3 -I
"""Hardware Preview Wi-Fi broker. No shell, user-selected paths, or secret reads.

Only an explicit request scans or activates a network. The managed profile
namespace is separate from all other NetworkManager profiles. No radio or
connection is changed by the read-only status operation.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import re
import resource
import signal
import stat
import sys
import time
import unicodedata
import uuid

NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
SETTINGS = ROOT + "/Settings"
PROFILE = NM + ".Settings.Connection"
DEVICE = NM + ".Device"
WIFI = DEVICE + ".Wireless"
AP = NM + ".AccessPoint"
ACTIVE = NM + ".Connection.Active"
PROPS = "org.freedesktop.DBus.Properties"
BUS = "org.freedesktop.DBus"
BUS_PATH = "/org/freedesktop/DBus"
KEYFILES = Path("/etc/NetworkManager/system-connections")
EDITION = Path("/etc/mayos/edition")
WIRELESS = "802-11-wireless"
SECURITY = WIRELESS + "-security"
ACTIONS = ("status", "scan", "enable", "connect", "disconnect", "forget", "auto-on", "auto-off")
MAX_ROWS = 64
# NMDeviceState and NM80211ApSecurityFlags.
ACTIVATED = 100
PSK = 0x100
SAE = 0x400
AUTH_REASONS = (7, 8, 9, 10, 11)  # NO_SECRETS and SUPPLICANT_*


class WiFiError(Exception):
    """Only constant error codes cross the privilege boundary."""


def require(condition, code="failed"):
    if not condition:
        raise WiFiError(code)


def request(args, stream):
    require(len(args) == 1 and args[0] in ACTIONS, "request")
    operation = args[0]
    if operation in ("status", "scan", "enable"):
        return operation, None, ""
    token = stream.readline(66)
    require(re.fullmatch(rb"[0-9a-f]{64}\n", token), "request")
    secret = ""
    if operation == "connect":
        data = stream.readline(130)
        require(re.fullmatch(rb"(?:[0-9a-f]{2}){0,64}\n", data), "password")
        raw = bytes.fromhex(data[:-1].decode("ascii"))
        require(all(32 <= ch <= 126 for ch in raw), "password")
        secret = raw.decode("ascii")
    require(not stream.read(1), "request")
    return operation, token[:-1].decode("ascii"), secret


def identity(ssid, security):
    return hashlib.sha256(b"MayOS-WiFi-v1\0" + security.encode("ascii") + b"\0" + ssid).hexdigest()


def label(token):
    return "MayOS-WiFi-" + token[:24]


def profile_uuid(token):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:mayos:wifi:v1:" + token))


def display(ssid):
    # Keep the original bytes only for matching and NM. The desktop receives
    # printable, single-line UTF-8 in hex, never an SSID as a protocol field.
    text = ssid.decode("utf-8", "replace")
    safe = "".join(c if c.isprintable() and not unicodedata.category(c).startswith("C")
                   else "\uFFFD" for c in text)
    if not safe.strip():
        safe = "?"
    return safe.encode("utf-8").hex()


def auth(ap):
    # Infrastructure only. Do not turn a missing capability, WEP, WPA1-only,
    # enterprise, OWE or an unknown AKM into an open network.
    flags, wpa, rsn = (ap.get(k, -1) for k in ("Flags", "WpaFlags", "RsnFlags"))
    if ap.get("Mode") != 2 or flags & ~0xF or wpa & ~(0xFF | PSK) or rsn & ~(0xFF | PSK | SAE):
        return "other"
    if not (flags & 1):
        return "open" if wpa == rsn == 0 else "other"
    if rsn & SAE:
        return "wpa3"
    if rsn & PSK:
        return "wpa2"
    return "other"


def validate_password(security, saved, secret):
    require(security in ("open", "wpa2", "wpa3"), "security")
    if saved or security == "open":
        require(not secret, "password")
    else:
        require(re.fullmatch(r"[ -~]{8,63}", secret) or
                (security == "wpa2" and re.fullmatch(r"[0-9A-Fa-f]{64}", secret)), "password")


def network(ssid, security, strength=-1, ap="/", active=False):
    require(1 <= len(ssid) <= 32 and -1 <= strength <= 100, "service")
    return dict(token=identity(ssid, security), ssid=ssid, security=security, strength=strength,
                ap=ap, active=active, profile=None, auto=False)


def serialize(snapshot):
    rows = sorted(snapshot["rows"].values(),
                  key=lambda r: (not r["active"], not r["profile"], -r["strength"], r["token"]))
    result = ["state=" + snapshot["state"]]
    for row in rows[:MAX_ROWS]:
        result.append("network=" + ",".join((row["token"], row["security"], str(row["strength"]),
                      str(int(bool(row["profile"]))), str(int(row["active"])), str(int(row["auto"])),
                      display(row["ssid"]))))
    return "\n".join(result) + "\nerror=none\n"


def owned_file(name):
    path = Path(name)
    if path.parent != KEYFILES or not path.name.startswith("MayOS-WiFi-") or path.suffix != ".nmconnection":
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == info.st_gid == 0
            and stat.S_IMODE(info.st_mode) == 0o600)


def owned_connection(settings):
    meta = settings.get("connection", {})
    radio = settings.get(WIRELESS, {})
    ssid = bytes(radio.get("ssid", ()))
    if (meta.get("type") != WIRELESS or radio.get("mode") != "infrastructure"
            or not 1 <= len(ssid) <= 32 or "802-1x" in settings or meta.get("permissions")
            or meta.get("controller") or meta.get("master")):
        return None
    if SECURITY in settings:
        sec = settings[SECURITY]
        security = {"wpa-psk": "wpa2", "sae": "wpa3"}.get(sec.get("key-mgmt"))
        if not security or sec.get("proto") != ["rsn"] or sec.get("psk-flags", 0):
            return None
    else:
        if radio.get("security"):
            return None
        security = "open"
    row = network(ssid, security)
    token = row["token"]
    if meta.get("id") != label(token) or meta.get("uuid") != profile_uuid(token):
        return None
    row["auto"] = bool(meta.get("autoconnect", True))
    return row


class NetworkManager:
    def __init__(self):
        # Import only after cleaning the environment, disabling core dumps
        # and checking the immutable-by-desktop Hardware Preview marker.
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        flags = Gio.DBusConnectionFlags
        self.bus = Gio.DBusConnection.new_for_address_sync(
            "unix:path=/run/dbus/system_bus_socket",
            flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None)
        self.bus.set_exit_on_close(False)
        self.owner = BUS
        self.owner = self.call(BUS_PATH, BUS, "GetNameOwner", "(s)", (NM,))[0]
        require(self.owner.startswith(":") and
                self.call(BUS_PATH, BUS, "GetConnectionUnixUser", "(s)", (self.owner,), dest=BUS)[0] == 0,
                "service")

    def call(self, path, interface, method, signature="()", values=(), *, raw=False, dest=None):
        try:
            result = self.bus.call_sync(
                dest or self.owner, path, interface, method, self.GLib.Variant(signature, values),
                None, self.Gio.DBusCallFlags.NO_AUTO_START, 4000, None)
        except self.GLib.Error as exc:
            name = self.Gio.DBusError.get_remote_error(exc) or ""
            code = "service"
            if name.endswith((".UnknownObject", ".UnknownConnection", ".UnknownInterface",
                              ".UnknownDevice", ".ConnectionNotActive")):
                code = "stale"
            elif name.endswith((".ScanNotAllowed", ".NotAllowed", ".AlreadyActivating")):
                code = "busy"
            elif name.endswith((".NoSecrets", ".InvalidSecrets")):
                code = "auth"
            elif name.endswith((".Timeout", ".NoReply")):
                code = "timeout"
            elif name.endswith((".InvalidSetting", ".InvalidProperty", ".InvalidConnection")):
                code = "failed"
            raise WiFiError(code) from None
        return result if raw else result.unpack()

    def props(self, path, interface):
        return self.call(path, PROPS, "GetAll", "(s)", (interface,))[0]

    def prop(self, path, interface, name):
        return self.call(path, PROPS, "Get", "(ss)", (interface, name))[0]

    def settings(self, path):
        return self.call(path, PROFILE, "GetSettings", raw=True).get_child_value(0)

    @contextmanager
    def watch_activation(self, path, protected):
        # A rejected PSK can take the device through FAILED and back to
        # DISCONNECTED, removing ActiveConnection, between two GetAll calls.
        # Retain the failure signal from this NM owner and this adapter only.
        # No log scraping, retries or password queries.
        rejected = False

        def changed(_bus, _sender, _path, _iface, _member, args, _data):
            nonlocal rejected
            if args.get_type_string() == "(uuu)":
                state, _old, reason = args.unpack()
                if state == 120 and reason in AUTH_REASONS:
                    rejected = True

        context = self.GLib.MainContext.new()
        context.push_thread_default()
        subscription = None
        try:
            subscription = self.bus.signal_subscribe(
                self.owner, DEVICE, "StateChanged", path, None,
                self.Gio.DBusSignalFlags.NONE, changed, None)
            try:
                yield
            except (WiFiError, KeyError):
                # Dispatch queued signals, including those received while
                # waiting for the failed synchronous property read.
                for _ in range(64):
                    if not context.iteration(False):
                        break
                if protected and rejected:
                    raise WiFiError("auth") from None
                raise
        finally:
            if subscription is not None:
                self.bus.signal_unsubscribe(subscription)
            context.pop_thread_default()

    def new_profile(self, row, secret):
        v = self.GLib.Variant
        token, security = row["token"], row["security"]
        params = {
            "connection": {"type": v("s", WIRELESS), "id": v("s", label(token)),
                           "uuid": v("s", profile_uuid(token)), "autoconnect": v("b", False)},
            WIRELESS: {"mode": v("s", "infrastructure"), "ssid": v("ay", row["ssid"])},
            "ipv4": {"method": v("s", "auto")},
            "ipv6": {"method": v("s", "auto")},
        }
        if security != "open":
            params[SECURITY] = {"key-mgmt": v("s", "sae" if security == "wpa3" else "wpa-psk"),
                                "proto": v("as", ["rsn"]), "psk": v("s", secret),
                                "psk-flags": v("u", 0)}
            if security == "wpa3":
                params[SECURITY]["pmf"] = v("i", 3)
        return params

    def inspect_profile(self, path, token, *, temporary=False):
        meta = self.props(path, PROFILE)
        require(meta["Unsaved"] == temporary, "stale")
        if not temporary:
            require(owned_file(meta.get("Filename", "")), "storage")
        settings = self.settings(path)
        row = owned_connection(settings.unpack())
        require(row and row["token"] == token, "stale")
        return settings, meta

    def save(self, path, token, auto, *, temporary=False):
        # Preserve every variant type. NetworkManager merges its existing
        # secrets when no secret is supplied. Never request or print a PSK.
        settings, meta = self.inspect_profile(path, token, temporary=temporary)
        version = meta.get("VersionId", 0)
        require(version > 0, "storage")
        updated = {}
        for i in range(settings.n_children()):
            entry = settings.get_child_value(i)
            name, values = entry.get_child_value(0).unpack(), entry.get_child_value(1)
            group = updated[name] = {}
            for j in range(values.n_children()):
                item = values.get_child_value(j)
                group[item.get_child_value(0).unpack()] = item.get_child_value(1).get_variant()
        updated["connection"]["autoconnect"] = self.GLib.Variant("b", auto)
        options = {"version-id": self.GLib.Variant("t", version)}
        self.call(path, PROFILE, "Update2", "(a{sa{sv}}ua{sv})", (updated, 1, options))
        saved, _meta = self.inspect_profile(path, token)
        require(owned_connection(saved.unpack())["auto"] == auto, "storage")


def device(nm):
    """Prefer the currently active managed Wi-Fi device, never Ethernet."""
    candidates = []
    for path in nm.call(ROOT, NM, "GetDevices")[0]:
        info = nm.props(path, DEVICE)
        if info["DeviceType"] == 2:
            candidates.append((path, info))
    if not candidates:
        return None, "no_adapter"
    path, info = min(candidates, key=lambda x: (not x[1]["Managed"], x[1]["State"] != ACTIVATED,
                                                x[1]["State"] < 30, x[0]))
    if not info["Managed"] or not nm.prop(ROOT, NM, "NetworkingEnabled"):
        return path, "unmanaged"
    if not nm.prop(ROOT, NM, "WirelessHardwareEnabled"):
        return path, "blocked"
    if not nm.prop(ROOT, NM, "WirelessEnabled"):
        return path, "disabled"
    if info["State"] < 30:
        return path, "unmanaged"
    if info["State"] == ACTIVATED:
        return path, "connected"
    if 40 <= info["State"] < 100 or info["State"] == 110:
        return path, "connecting"
    return path, "idle"


def access_points(nm, path, state):
    radio = nm.props(path, WIFI)
    active_ap = radio.get("ActiveAccessPoint", "/") if state == "connected" else "/"
    rows = {}
    for ap in radio["AccessPoints"]:
        try:
            info = nm.props(ap, AP)
        except WiFiError as error:
            if str(error) == "stale":
                continue
            raise
        ssid = bytes(info.get("Ssid", ()))
        if not 1 <= len(ssid) <= 32 or not any(ssid):
            continue  # no hidden-network probing
        row = network(ssid, auth(info), int(info["Strength"]), ap, ap == active_ap)
        existing = rows.get(row["token"])
        if not existing or (row["active"], row["strength"]) > (existing["active"], existing["strength"]):
            rows[row["token"]] = row
    return rows


def snapshot(nm):
    path, state = device(nm)
    rows = {}
    if state in ("idle", "connecting", "connected"):
        rows = access_points(nm, path, state)
        if state == "connected" and not any(row["active"] for row in rows.values()):
            state = "connecting"  # transient scan or hidden active SSID
    for profile in nm.call(SETTINGS, NM + ".Settings", "ListConnections")[0]:
        try:
            props = nm.props(profile, PROFILE)
            if props["Unsaved"] or not owned_file(props.get("Filename", "")):
                continue
            saved = owned_connection(nm.settings(profile).unpack())
            if saved:
                row = rows.setdefault(saved["token"], saved)
                row.update(profile=profile, auto=saved["auto"])
        except WiFiError as error:
            if str(error) != "stale":
                raise
    return dict(state=state, device=path, rows=rows)


def poll(check, seconds):
    end = time.monotonic() + seconds
    while not check():
        require(time.monotonic() < end, "timeout")
        time.sleep(0.25)


def require_radio(state):
    require(state in ("idle", "connected"), "busy" if state == "connecting" else state)


def current_row(nm, path, row):
    radio = nm.props(path, WIFI)
    require(row["ap"] in radio["AccessPoints"], "stale")
    ap = nm.props(row["ap"], AP)
    require(bytes(ap["Ssid"]) == row["ssid"] and auth(ap) == row["security"], "stale")
    return radio


def disconnect(nm, path, row, only_profile=None):
    radio = current_row(nm, path, row)
    require(radio["ActiveAccessPoint"] == row["ap"], "stale")
    if only_profile is not None:
        active = nm.prop(path, DEVICE, "ActiveConnection")
        if active == "/" or nm.prop(active, ACTIVE, "Connection") != only_profile:
            return  # another profile for this same SSID is not ours
    require(nm.prop(path, DEVICE, "DeviceType") == 2, "stale")
    nm.call(path, DEVICE, "Disconnect")
    poll(lambda: nm.prop(path, DEVICE, "State") in (20, 30, 120), 10)


def await_activation(nm, path, active, profile, row):
    def check():
        info = nm.props(path, DEVICE)
        try:
            connected = nm.props(active, ACTIVE)
        except WiFiError as error:
            if str(error) != "stale":
                raise
            connected = {"State": 4}
        if connected["State"] in (3, 4) or info["State"] == 120:
            reason = info["StateReason"][1]
            raise WiFiError("auth" if row["security"] != "open" and reason in AUTH_REASONS else "failed")
        if connected["State"] != 2 or info["State"] != ACTIVATED:
            return False
        require(connected["Connection"] == profile and info["ActiveConnection"] == active, "stale")
        # Allow roaming to an equivalent AP, not a different security class.
        ap = nm.prop(path, WIFI, "ActiveAccessPoint")
        require(ap != "/", "stale")
        found = nm.props(ap, AP)
        require(bytes(found["Ssid"]) == row["ssid"] and auth(found) == row["security"], "stale")
        return True
    poll(check, 45)


def connect(nm, path, row, secret):
    profile, token = row["profile"], row["token"]
    require(row["strength"] >= 0 and not row["active"], "stale")
    validate_password(row["security"], bool(profile), secret)
    current_row(nm, path, row)
    active = None
    try:
        with nm.watch_activation(path, row["security"] != "open"):
            if profile:
                nm.inspect_profile(profile, token)
                active = nm.call(ROOT, NM, "ActivateConnection", "(ooo)", (profile, path, row["ap"]))[0]
            else:
                options = {"persist": nm.GLib.Variant("s", "memory")}
                profile, active, _ = nm.call(
                    ROOT, NM, "AddAndActivateConnection2", "(a{sa{sv}}ooa{sv})",
                    (nm.new_profile(row, secret), path, row["ap"], options))
            await_activation(nm, path, active, profile, row)
        if not row["profile"]:
            nm.save(profile, token, row["security"] != "open", temporary=True)
    except BaseException:
        if active is None:
            raise
        # Never change existing profiles on failure. Only unwind the exact
        # activation we initiated, and delete only our own unsaved profile.
        try:
            if nm.prop(active, ACTIVE, "Connection") == profile:
                nm.call(ROOT, NM, "DeactivateConnection", "(o)", (active,))
        except WiFiError:
            pass
        if not row["profile"]:
            try:
                nm.inspect_profile(profile, token, temporary=True)
                nm.call(profile, PROFILE, "Delete")
            except WiFiError:
                pass
        raise


def execute(nm, operation, token, secret):
    snap = snapshot(nm)
    path, state = snap["device"], snap["state"]
    if operation == "status":
        return snap
    if operation == "enable":
        require(state == "disabled", state if state in ("blocked", "no_adapter", "unmanaged") else "stale")
        nm.call(ROOT, PROPS, "Set", "(ssv)", (NM, "WirelessEnabled", nm.GLib.Variant("b", True)))
        poll(lambda: device(nm)[1] not in ("disabled", "unmanaged"), 10)
    elif operation == "scan":
        require_radio(state)
        previous = nm.prop(path, WIFI, "LastScan")
        nm.call(path, WIFI, "RequestScan", "(a{sv})", ({},))
        poll(lambda: nm.prop(path, WIFI, "LastScan") > previous, 14)
    else:
        row = snap["rows"].get(token)
        require(row, "stale")
        if operation in ("connect", "disconnect"):
            require_radio(state)
            if operation == "connect":
                connect(nm, path, row, secret)
            else:
                require(row["active"], "stale")
                disconnect(nm, path, row)
        elif operation in ("auto-on", "auto-off"):
            require(row["profile"], "stale")
            nm.save(row["profile"], token, operation == "auto-on")
        elif operation == "forget":
            profile = row["profile"]
            require(profile, "stale")
            nm.inspect_profile(profile, token)
            if row["active"]:
                disconnect(nm, path, row, only_profile=profile)
            nm.inspect_profile(profile, token)
            nm.call(profile, PROFILE, "Delete")
        else:
            raise WiFiError("request")
    result = snapshot(nm)
    after = result["rows"].get(token)
    if operation == "connect":
        require(after and after["active"] and after["profile"], "failed")
    elif operation == "forget":
        require(not after or not after["profile"], "storage")
    elif operation in ("auto-on", "auto-off"):
        require(after and after["profile"] and after["auto"] == (operation == "auto-on"), "storage")
    return result


def hardware():
    marker = EDITION.lstat()
    return (stat.S_ISREG(marker.st_mode) and marker.st_uid == 0 and not marker.st_mode & 0o022
            and marker.st_size == 12 and EDITION.read_bytes() == b"hardware-v1\n")


def timeout(_signum, _frame):
    raise WiFiError("timeout")


def main():
    # Never forward an exception, D-Bus diagnostic or user-controlled bytes.
    os.chdir("/")
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LANG="C.UTF-8", HOME="/root")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with open(os.devnull, "wb") as null:
        os.dup2(null.fileno(), 2)
    try:
        try:
            require(os.geteuid() == 0 and hardware(), "unsupported")
        except OSError:
            raise WiFiError("unsupported") from None
        signal.signal(signal.SIGALRM, timeout)
        signal.alarm(5)
        operation, token, secret = request(sys.argv[1:], sys.stdin.buffer)
        signal.alarm({"connect": 60, "scan": 20, "status": 8}.get(operation, 16))
        with open("/run/mayos-wifi.lock", "a") as lock:
            if operation != "status":
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = serialize(execute(NetworkManager(), operation, token, secret))
        signal.alarm(0)
        sys.stdout.write(result)
        return 0
    except WiFiError as error:
        code = str(error)
    except BlockingIOError:
        code = "busy"
    except Exception:
        code = "service"
    finally:
        signal.alarm(0)
    sys.stdout.write("state=unavailable\nerror=" + code + "\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
