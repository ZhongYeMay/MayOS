#!/usr/bin/python3 -I
"""Offline Wi-Fi broker QA; no system bus, root, or network interfaces.

Run with /usr/bin/python3 -IB scripts/test_linux_wifi.py on a Linux host
with python3-gi and gir1.2-glib-2.0. A private in-memory service
checks the real GVariant wire format. No real credential is required.
"""
from contextlib import ExitStack
import io
from pathlib import Path
import socket
import secrets
import shutil
import stat
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/installed"))
import wifi as w  # noqa: E402

v = GLib.Variant
WLAN = w.ROOT + "/Devices/2"
ETH = w.ROOT + "/Devices/1"
ACCESS = w.ROOT + "/AccessPoint/1"
BACKUP = w.ROOT + "/AccessPoint/2"
PATH = w.SETTINGS + "/1"
AC = w.ROOT + "/ActiveConnection/2"


def ap(ssid=b"Lab", signal=75, *, privacy=1, rsn=0x188, wpa=0):
    return dict(Ssid=ssid, Mode=2, Flags=privacy, RsnFlags=rsn, WpaFlags=wpa, Strength=signal)


class Inputs(unittest.TestCase):
    def test_fixed_sudo_verbs_and_isolated_python(self):
        broker = Path(w.__file__)
        source = broker.read_text()
        self.assertTrue(source.startswith("#!/usr/bin/python3 -I\n"))
        for word in ("subprocess", "GetSecrets", "os.system(", "os.popen(", "shell=True", "eval("):
            self.assertNotIn(word, source)
        policy = broker.with_name("wifi.sudoers")
        rules = [r for r in policy.read_text().splitlines() if r and not r.startswith("#")]
        self.assertEqual(rules, [
            "Cmnd_Alias MAYOS_WIFI = " + ", ".join("/usr/sbin/mayos-wifi " + op for op in w.ACTIONS),
            "Defaults!MAYOS_WIFI !use_pty",
            "mayos ALL=(root) NOPASSWD:NOSETENV:NOLOG_INPUT:NOLOG_OUTPUT: MAYOS_WIFI",
        ])
        if shutil.which("visudo"):
            subprocess.run(["visudo", "-c", "-f", policy], check=True)

    def test_only_hardware_marker(self):
        marker = Mock()
        marker.lstat.return_value = Mock(st_uid=0, st_mode=stat.S_IFREG | 0o644, st_size=12)
        marker.read_bytes.return_value = b"hardware-v1\n"
        with patch.object(w, "EDITION", marker):
            self.assertTrue(w.hardware())
            marker.read_bytes.return_value = b"hardware-v2\n"
            self.assertFalse(w.hardware())
            marker.read_bytes.return_value = b"hardware-v1\n"
            marker.lstat.return_value.st_mode = stat.S_IFLNK | 0o777
            self.assertFalse(w.hardware())
            marker.lstat.return_value.st_mode = stat.S_IFREG | 0o666
            self.assertFalse(w.hardware())

    def test_input_framing(self):
        token = "a" * 64
        def read(verb, extra=b""):
            return w.request([verb], io.BytesIO(token.encode() + b"\n" + extra))
        self.assertEqual(read("connect", b"\n"), ("connect", token, ""))
        self.assertEqual(read("forget"), ("forget", token, ""))
        for field in (b"connect", b"XX\n", b"0\n", b"ff\n", b"00\n", b"41\nx", b"11" * 65 + b"\n"):
            with self.assertRaises(w.WiFiError):
                read("connect", field)
        for verb in ("delete", "forget /", "status --show-secrets", "wlan0", "cmd"):
            with self.assertRaises(w.WiFiError):
                read(verb)
        for value in (b"\n", b"x" * 64 + b"\n", b"f" * 65 + b"\n", b"0" * 64 + b"\n1"):
            with self.assertRaises(w.WiFiError):
                w.request(["disconnect"], io.BytesIO(value))

    def test_secrets_and_modes(self):
        for kind in ("wpa2", "wpa3"):
            w.validate_password(kind, False, "a" * 8)
            w.validate_password(kind, False, " " * 63)
            w.validate_password(kind, True, "")
            with self.assertRaises(w.WiFiError):
                w.validate_password(kind, False, "a" * 7)
            with self.assertRaises(w.WiFiError):
                w.validate_password(kind, True, "a" * 8)
        w.validate_password("wpa2", False, "f" * 64)
        with self.assertRaises(w.WiFiError):
            w.validate_password("wpa3", False, "f" * 64)
        with self.assertRaises(w.WiFiError):
            w.validate_password("open", False, "abc")
        with self.assertRaises(w.WiFiError):
            w.validate_password("other", False, "")

    def test_no_implicit_security_downgrade(self):
        self.assertEqual(w.auth(ap()), "wpa2")
        self.assertEqual(w.auth(ap(rsn=0x488)), "wpa3")
        self.assertEqual(w.auth(ap(rsn=0x588)), "wpa3")
        self.assertEqual(w.auth(ap(privacy=0, rsn=0)), "open")
        for record in (ap(rsn=0), ap(wpa=0x144, rsn=0), ap(privacy=0), ap(rsn=0x800),
                       ap(rsn=0x1000), ap(rsn=0x200), ap(rsn=0x2000), ap(rsn=0x10000),
                       ap(rsn=0x300), ap(privacy=128, rsn=0), dict(ap(), Mode=3), {}):
            self.assertEqual(w.auth(record), "other")
        self.assertNotEqual(w.identity(b"Lab", "open"), w.identity(b"Lab", "wpa2"))

    def test_ssid_wire_encoding_no_injected_fields(self):
        for raw in (b"foo,\nerror=failed\x00%b", b"\xff" * 32, "测试\u202eWiFi\u2069".encode(),
                    b"    ", b"Lab:=\\;"):
            row = w.network(raw, "open", 100)
            out = w.serialize({"state": "idle", "rows": {"id": row}})
            self.assertEqual(len(out.splitlines()), 3)
            fields = out.splitlines()[1].split(",")
            self.assertEqual(len(fields), 7)
            self.assertRegex(fields[-1], r"^[a-f0-9]{2,192}$")
            decoded = bytes.fromhex(fields[-1]).decode()
            self.assertTrue(decoded.isprintable() and decoded.strip())
            self.assertEqual(row["ssid"], raw)

    def test_keyfile_ownership(self):
        candidate = w.KEYFILES / "MayOS-WiFi-example.nmconnection"
        valid = dict(st_mode=stat.S_IFREG | 0o600, st_uid=0, st_gid=0, st_nlink=1)
        with patch.object(Path, "lstat", return_value=Mock(**valid)):
            self.assertTrue(w.owned_file(candidate))
            for name in ("/tmp/MayOS-WiFi-example.nmconnection", "../other.nmconnection", "unrelated"):
                self.assertFalse(w.owned_file(str(w.KEYFILES / name)))
        for change in (dict(st_mode=stat.S_IFLNK | 0o600), dict(st_mode=stat.S_IFREG | 0o644),
                       dict(st_uid=1000), dict(st_gid=1000), dict(st_nlink=2)):
            with patch.object(Path, "lstat", return_value=Mock(**{**valid, **change})):
                self.assertFalse(w.owned_file(candidate))

    def test_only_matching_managed_wifi(self):
        root = w.network(b"Lab", "wpa2")
        settings = {"connection": {"type": w.WIRELESS, "uuid": w.profile_uuid(root["token"]),
                                   "id": w.label(root["token"])},
                    w.WIRELESS: {"ssid": b"Lab", "mode": "infrastructure"},
                    w.SECURITY: {"key-mgmt": "wpa-psk", "proto": ["rsn"]}}
        self.assertEqual(w.owned_connection(settings)["token"], root["token"])
        for section, key, value in (("connection", "type", "vpn"), ("connection", "id", "external"),
                                    ("connection", "uuid", "wrong"), (w.WIRELESS, "ssid", b"other"),
                                    (w.WIRELESS, "mode", "ap"), (w.SECURITY, "proto", ["wpa"]),
                                    (w.SECURITY, "key-mgmt", "wpa-eap"), (w.SECURITY, "psk-flags", 1)):
            with patch.dict(settings[section], {key: value}):
                self.assertIsNone(w.owned_connection(settings))
        self.assertIsNone(w.owned_connection({**settings, "802-1x": {}}))


class PrivateService:
    """Private D-Bus peer pair. No system NetworkManager or listening sockets."""
    def __init__(self, stack):
        self.aps = {ACCESS: ap(), BACKUP: ap(signal=8)}
        self.devices = [ETH, WLAN]
        self.enabled = True
        self.hardware = True
        self.managed = True
        self.connected = False
        self.active_profile = PATH
        self.accept = True
        self.transient_failure = None
        self.settings = None
        self.stored = False
        self.last_scan = 1
        self.actions = []
        self.failures = []
        def connect(sock):
            stream = Gio.Socket.new_from_fd(sock.detach()).connection_factory_create_connection()
            conn = Gio.DBusConnection.new_sync(stream, None, Gio.DBusConnectionFlags.NONE, None, None)
            conn.set_exit_on_close(False)
            def close():
                try:
                    conn.close_sync(None)
                except GLib.Error as exc:
                    if not exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CLOSED):
                        raise
            stack.callback(close)
            return conn
        server, client = socket.socketpair()
        self.server = connect(server)
        self.client = w.NetworkManager.__new__(w.NetworkManager)
        self.client.Gio, self.client.GLib = Gio, GLib
        self.client.bus, self.client.owner = connect(client), None
        handle = self.server.add_filter(self.receive, None)
        stack.callback(self.server.remove_filter, handle)

    def receive(self, conn, message, incoming, _data):
        if not incoming or message.get_message_type() != Gio.DBusMessageType.METHOD_CALL:
            return message
        try:
            if (self.transient_failure and message.get_path() == AC and
                    message.get_member() in ("Get", "GetAll")):
                sender, reason = self.transient_failure
                conn.emit_signal(None, sender, w.DEVICE, "StateChanged", v("(uuu)", (120, 60, reason)))
                conn.emit_signal(None, sender, w.DEVICE, "StateChanged", v("(uuu)", (30, 120, 0)))
                conn.send_message(message.new_method_error_literal(
                    "org.freedesktop.DBus.Error.UnknownMethod", "test active gone"), Gio.DBusSendMessageFlags.NONE)
                return None
            body = self.reply(message)
            answer = message.new_method_reply()
            answer.set_body(body)
        except Exception as exc:
            self.failures.append((message.get_member(), type(exc).__name__))
            answer = message.new_method_error_literal("org.example.Error", "private bus test failed")
        conn.send_message(answer, Gio.DBusSendMessageFlags.NONE)
        return None

    def props(self, path, kind):
        if path == w.ROOT:
            return {"WirelessHardwareEnabled": v("b", self.hardware), "WirelessEnabled": v("b", self.enabled),
                    "NetworkingEnabled": v("b", True)}
        if path == ETH:
            return {"DeviceType": v("u", 1)}
        if path == WLAN and kind == w.DEVICE:
            return {"DeviceType": v("u", 2), "Managed": v("b", self.managed),
                    "State": v("u", 100 if self.connected else 30),
                    "ActiveConnection": v("o", AC if self.connected else "/"),
                    "StateReason": v("(uu)", (30, 0 if self.accept else 7))}
        if path == WLAN and kind == w.WIFI:
            return {"AccessPoints": v("ao", list(self.aps)), "LastScan": v("x", self.last_scan),
                    "ActiveAccessPoint": v("o", ACCESS if self.connected else "/")}
        if path in self.aps:
            types = {"Ssid": "ay", "Strength": "y"}
            return {k: v(types.get(k, "u"), val) for k, val in self.aps[path].items()}
        if path == PATH:
            return {"Unsaved": v("b", not self.stored), "VersionId": v("t", 7), "Filename": v("s", "owned")}
        if path == AC:
            return {"Connection": v("o", self.active_profile), "State": v("u", 2 if self.connected else 4)}
        raise ValueError("unexpected path")

    def reply(self, msg):
        path, method, interface = msg.get_path(), msg.get_member(), msg.get_interface()
        data = msg.get_body()
        values = data.unpack() if data else ()
        if method == "GetDevices":
            return v("(ao)", (self.devices,))
        if method == "ListConnections":
            return v("(ao)", ([PATH] if self.settings else [],))
        if method == "GetAll":
            return v("(a{sv})", (self.props(path, values[0]),))
        if method == "Get":
            return v("(v)", (self.props(path, values[0])[values[1]],))
        if path == PATH and method == "GetSettings":
            return GLib.Variant.new_tuple(self.settings)
        self.actions.append(method)
        if path == w.ROOT and method == "Set" and values == (w.NM, "WirelessEnabled", True):
            self.enabled = True
        elif path == WLAN and method == "RequestScan" and values == ({},):
            self.last_scan += 1
        elif path == w.ROOT and method == "AddAndActivateConnection2":
            assert msg.get_signature() == "a{sa{sv}}ooa{sv}"
            assert values[1:] == (WLAN, ACCESS, {"persist": "memory"})
            assert values[0]["connection"]["autoconnect"] is False
            assert self.settings is None
            # As in NM.GetSettings, never return the private PSK.
            restricted = {w.WIRELESS: {"ssid": "ay", "mode": "s"},
                          w.SECURITY: {"key-mgmt": "s", "proto": "as", "pmf": "i", "psk-flags": "u"},
                          "connection": {"id": "s", "type": "s", "uuid": "s", "autoconnect": "b"},
                          "ipv4": {"method": "s"}, "ipv6": {"method": "s"}}
            if w.SECURITY in values[0]:
                assert values[0][w.SECURITY].pop("psk")
            self.settings = v("a{sa{sv}}", {
                section: {key: v(restricted[section][key], content) for key, content in group.items()}
                for section, group in values[0].items()})
            self.connected = self.accept
            return v("(ooa{sv})", (PATH, AC, {}))
        elif path == w.ROOT and method == "ActivateConnection":
            assert values == (PATH, WLAN, ACCESS)
            self.connected = self.accept
            return v("(o)", (AC,))
        elif path == PATH and method == "Update2":
            assert msg.get_signature() == "a{sa{sv}}ua{sv}"
            assert values[1:] == (1, {"version-id": 7})
            assert "psk" not in values[0].get(w.SECURITY, {})
            self.settings = data.get_child_value(0)
            self.stored = True
            return v("(a{sv})", ({},))
        elif path == PATH and method == "Delete":
            self.settings = None
            self.stored = False
        elif path == WLAN and interface == w.DEVICE and method == "Disconnect":
            self.connected = False
        elif path == w.ROOT and method == "DeactivateConnection":
            assert values == (AC,)
            self.connected = False
        else:
            raise ValueError("unexpected action")
        return v("()", ())


class Lifecycle(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.mock = PrivateService(stack)
        self.nm = self.mock.client
        stack.enter_context(patch.object(w, "owned_file", lambda name: name == "owned"))
        self.key = secrets.token_hex(12)
        self.token = w.identity(b"Lab", "wpa2")

    def tearDown(self):
        self.assertFalse(self.mock.failures, self.mock.failures)

    def invoke(self, op, token=None, secret=""):
        input_bytes = b""
        if token:
            input_bytes = token.encode() + b"\n"
        if op == "connect":
            input_bytes += secret.encode().hex().encode() + b"\n"
        result = w.execute(self.nm, *w.request([op], io.BytesIO(input_bytes)))
        output = w.serialize(result)
        self.assertFalse(self.key in output or self.key.encode().hex() in output)
        self.assertRegex(output, r"^state=\w+\n(?:network=[a-f0-9]{64},\w+,-?\d+,[01],[01],[01],"
                                 r"[a-f0-9]{2,192}\n){0,64}error=none\n$")
        return result

    def test_no_adapter_hardware_software_and_scan(self):
        self.mock.devices = [ETH]
        self.assertEqual(self.invoke("status")["state"], "no_adapter")
        with self.assertRaisesRegex(w.WiFiError, "no_adapter"):
            self.invoke("scan")
        self.mock.devices.append(WLAN)
        self.mock.managed = False
        self.assertEqual(self.invoke("status")["state"], "unmanaged")
        self.mock.managed = True
        self.mock.hardware = False
        with self.assertRaisesRegex(w.WiFiError, "blocked"):
            self.invoke("enable")
        self.mock.hardware, self.mock.enabled = True, False
        self.assertEqual(self.invoke("status")["state"], "disabled")
        self.assertEqual(self.mock.actions, [])
        self.assertEqual(self.invoke("enable")["state"], "idle")
        scan = self.invoke("scan")
        self.assertEqual(len(scan["rows"]), 1)
        self.assertEqual(scan["rows"][self.token]["strength"], 75)
        self.assertEqual(self.mock.actions, ["Set", "RequestScan"])

    def test_connect_saved_reconnect_toggle_and_offline_forget(self):
        joined = self.invoke("connect", self.token, self.key)
        self.assertEqual(joined["state"], "connected")
        self.assertTrue(joined["rows"][self.token]["auto"])
        self.assertEqual(self.mock.actions, ["AddAndActivateConnection2", "Update2"])
        self.invoke("auto-off", self.token)
        self.assertFalse(self.invoke("status")["rows"][self.token]["auto"])
        self.invoke("auto-on", self.token)
        self.assertEqual(self.invoke("disconnect", self.token)["state"], "idle")
        self.invoke("connect", self.token)
        self.assertEqual(self.mock.actions[-1], "ActivateConnection")
        self.invoke("disconnect", self.token)
        self.mock.devices = [ETH]
        saved = self.invoke("status")
        self.assertEqual(saved["rows"][self.token]["strength"], -1)
        self.assertFalse(self.invoke("forget", self.token)["rows"])
        self.assertIsNone(self.mock.settings)

    def test_wrong_secret_removes_only_unsaved_attempt(self):
        self.mock.accept = False
        with self.assertRaisesRegex(w.WiFiError, "auth"):
            self.invoke("connect", self.token, self.key)
        self.assertFalse(self.mock.stored)
        self.assertIsNone(self.mock.settings)
        self.assertNotIn("Update2", self.mock.actions)
        self.mock.accept = True
        self.invoke("connect", self.token, self.key)
        self.invoke("disconnect", self.token)
        previous = self.mock.settings
        self.mock.accept = False
        with self.assertRaisesRegex(w.WiFiError, "password"):
            self.invoke("connect", self.token, self.key)
        with self.assertRaisesRegex(w.WiFiError, "auth"):
            self.invoke("connect", self.token)
        self.assertIs(self.mock.settings, previous)
        self.assertTrue(self.mock.stored)

    def test_transient_auth_error_preserved_only_for_selected_radio(self):
        self.mock.accept = False
        for sender, reason, result in ((WLAN, 7, "auth"), (ETH, 7, "service"), (WLAN, 17, "service")):
            self.mock.transient_failure = (sender, reason)
            with self.assertRaisesRegex(w.WiFiError, result):
                self.invoke("connect", self.token, self.key)
            self.assertIsNone(self.mock.settings)
            self.assertNotIn("Update2", self.mock.actions)

    def test_open_requires_explicit_autoconnect_and_active_forget(self):
        self.mock.aps = {ACCESS: ap(privacy=0, rsn=0)}
        token = w.identity(b"Lab", "open")
        joined = self.invoke("connect", token)
        self.assertFalse(joined["rows"][token]["auto"])
        self.assertTrue(self.invoke("auto-on", token)["rows"][token]["auto"])
        self.invoke("forget", token)
        self.assertEqual(self.mock.actions[-2:], ["Disconnect", "Delete"])

    def test_forgetting_our_saved_profile_leaves_foreign_active_connection(self):
        self.invoke("connect", self.token, self.key)
        self.mock.active_profile = w.SETTINGS + "/100"
        self.mock.actions.clear()
        state = self.invoke("forget", self.token)
        self.assertTrue(state["rows"][self.token]["active"])
        self.assertFalse(state["rows"][self.token]["profile"])
        self.assertEqual(self.mock.actions, ["Delete"])

    def test_scan_deduplication_bounded_display_and_opaque_selection(self):
        self.mock.aps = {f"{w.ROOT}/AccessPoint/{i}": ap(f"Lab-{i}".encode(), signal=i % 100)
                         for i in range(1, 90)}
        state = self.invoke("status")
        lines = w.serialize(state).splitlines()
        self.assertEqual(sum(line.startswith("network=") for line in lines), w.MAX_ROWS)
        self.assertFalse(self.mock.actions)

    def test_wpa3_transition_network_uses_sae(self):
        self.mock.aps = {ACCESS: ap(rsn=0x588)}
        token = w.identity(b"Lab", "wpa3")
        self.invoke("connect", token, self.key)
        security = self.mock.settings.unpack()[w.SECURITY]
        self.assertEqual((security["key-mgmt"], security["pmf"], security["proto"]), ("sae", 3, ["rsn"]))

    def test_stale_ids_never_act_and_unsupported_ap_does_not_downgrade(self):
        self.mock.aps = {ACCESS: ap(rsn=0x288)}
        for op in ("disconnect", "connect", "forget", "auto-on", "auto-off"):
            with self.assertRaisesRegex(w.WiFiError, "stale"):
                self.invoke(op, self.token)
        with self.assertRaisesRegex(w.WiFiError, "security"):
            self.invoke("connect", w.identity(b"Lab", "other"))
        self.assertFalse(self.mock.actions)


if __name__ == "__main__":
    unittest.main(verbosity=2)
