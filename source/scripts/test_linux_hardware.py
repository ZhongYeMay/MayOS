#!/usr/bin/env python3
"""Hardware preview guards, independent of a host block device or network."""
import gzip
import hashlib
import io
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

from linux_installed_iso import ROOT, installer_menu, verify_hardware_desktop, verify_hardware_wifi
from linux_hardware_root import build

sys.path.insert(0, str(ROOT / "linux/installed"))
import disk
import installer


NATIVE = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00/usr/sbin/mayos-wifi\0"


class Editions(unittest.TestCase):
    def test_desktop_fixture_and_older_binary_rejected(self):
        verify_hardware_desktop(NATIVE)
        for invalid in (b"", NATIVE[:20], NATIVE + b"MAYOS_WIFI_FIXTURE", NATIVE[:18] + b"\x03" + NATIVE[19:]):
            with self.assertRaises(ValueError):
                verify_hardware_desktop(invalid)

    def test_marker_is_exact(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / "edition"
            self.assertFalse(disk.hardware_root(marker))
            marker.write_bytes(b"hardware-v1\n")
            self.assertTrue(disk.hardware_root(marker))
            alias = marker.parent / "other"
            alias.symlink_to(marker)
            with self.assertRaises(ValueError):
                disk.hardware_root(alias)
            for data in (b"", b"hardware-v1", b"hardware-v2\n"):
                marker.write_bytes(data)
                with self.assertRaises(ValueError):
                    disk.hardware_root(marker)

    def test_legacy_and_preview_layouts_have_same_bounds_not_identity(self):
        mib = disk.MIB
        with patch.object(disk, "NAMES", disk.HARDWARE_NAMES):
            intended = disk.plan({"capacity": disk.TOTAL})
            self.assertEqual([x["size_mib"] for x in intended["partitions"]], [64, 1536, 1536, 1024])
            self.assertEqual([x["start_mib"] for x in intended["partitions"]], [1, 65, 1601, 3137])
            table = dict(label="gpt", unit="sectors", sectorsize=512, firstlba=34,
                         lastlba=disk.TOTAL // 512 - 34, id=str(uuid.uuid4()),
                         partitions=[dict(name=spec["name"], start=spec["start_mib"] * mib // 512,
                                          size=spec["size_mib"] * mib // 512,
                                          type=kind, uuid=str(uuid.uuid4()))
                                     for spec, kind in zip(intended["partitions"], disk.TYPES)])
            self.assertEqual(disk.validate_layout(table, disk.TOTAL), intended)
            with self.assertRaises(ValueError):
                disk.validate_layout(table, disk.TOTAL - 512)
        with patch.object(disk, "NAMES", disk.LEAN_NAMES):
            with self.assertRaises(ValueError):
                disk.validate_layout(table, disk.TOTAL)

    def test_preview_has_no_upgrade_path(self):
        with patch.object(disk, "HARDWARE", True):
            for action in ("stage", "confirm", "discard"):
                with self.assertRaisesRegex(ValueError, "only status"):
                    disk.upgrade(SimpleNamespace(action=action))
            with self.assertRaisesRegex(ValueError, "fresh installations"):
                disk.upgrade_media(SimpleNamespace())
            ui = installer.Installer("0.5.4", "1920 × 1080")
            ui.hot = {"upgrade": None}
            ui.click("upgrade")
            self.assertNotEqual(ui.result, installer.UPGRADE)

    def test_cross_edition_refused_before_first_byte(self):
        for hardware, wrong_label in ((False, b"MayOSHardware"), (True, b"MayOSLinux")):
            for compressed in (True, False):
                block = bytearray(2048)
                block[1144:1144 + len(wrong_label)] = wrong_label
                data = gzip.compress(block) if compressed else block
                target = io.BytesIO(b"keep me")
                with tempfile.TemporaryFile() as source, patch.object(disk, "HARDWARE", hardware):
                    source.write(data)
                    source.seek(0)
                    with self.assertRaisesRegex(ValueError, "edition"):
                        disk.copy_slot(source.fileno(), target, hashlib.sha256(data).hexdigest(),
                                       compressed=compressed)
                self.assertEqual(target.getvalue(), b"keep me")

    def test_grub_menus(self):
        lean = installer_menu()
        hw = installer_menu(hardware=True)
        self.assertEqual(lean.count("mayos.iso=upgrade"), 2)
        self.assertNotIn("Hardware Preview", lean)
        self.assertNotIn("upgrade", hw.lower())
        self.assertIn("Install MayOS Linux64 Hardware Preview 4 (graphical)", hw)
        self.assertIn("mayos.iso=gui", hw)
        for cfg in (hw, lean):
            self.assertIn("Boot installed MayOS Linux64", cfg)

    def test_hardware_image_rejects_credentials_and_stale_or_writable_helper(self):
        tools = ROOT / "linux/installed"
        def stat(mode, *, directory=False):
            kind = "directory" if directory else "regular"
            return f"Type: {kind}   Mode:  {mode} Flags: 0\nUser: 0 Group: 0 Size: 1\nLinks: 1 Blockcount: 1".encode()

        files = {
            "cat /usr/bin/mayos-desktop": NATIVE,
            "cat /etc/machine-id": b"",
            "cat /etc/mayos/hardware-preview": b"4\n",
            "stat /etc/mayos/hardware-preview": stat("0644"),
            "stat /usr/sbin/mayos-wifi": stat("0755"),
            "cat /usr/sbin/mayos-wifi": (tools / "wifi.py").read_bytes(),
            "stat /etc/sudoers.d/mayos-wifi": stat("0440"),
            "cat /etc/sudoers.d/mayos-wifi": (tools / "wifi.sudoers").read_bytes(),
        }
        for prefix, mode in (("/etc", "0700"), ("/usr/lib", "0755")):
            folder = prefix + "/NetworkManager/system-connections"
            files["stat " + folder] = stat(mode, directory=True)
            files["ls -p " + folder] = f"/10/04{mode}/0/0/.//\n/1/040755/0/0/..//\n".encode()
        with patch("linux_installed_iso.subprocess.check_output",
                   side_effect=lambda argv, **kw: files[argv[2]]):
            verify_hardware_wifi("image", tools)
            for probe, tampered in [
                    ("cat /etc/mayos/hardware-preview", b"3\n"),
                    ("cat /etc/machine-id", b"booted\n"),
                    ("stat /usr/sbin/mayos-wifi", stat("0775")),
                    ("cat /usr/sbin/mayos-wifi", b"old"),
                    ("stat /etc/sudoers.d/mayos-wifi", stat("0440").replace(b"User: 0", b"User: 1")),
                    ("cat /etc/sudoers.d/mayos-wifi", b"unexpected"),
                    ("stat /etc/NetworkManager/system-connections", stat("0755", directory=True)),
                    ("ls -p /etc/NetworkManager/system-connections", b"/1/100600/0/0/private/14/"),
                    ("ls -p /usr/lib/NetworkManager/system-connections", b"/1/100600/0/0/private/14/")]:
                with self.subTest(probe), patch.dict(files, {probe: tampered}):
                    with self.assertRaises(ValueError) as rejected:
                        verify_hardware_wifi("image", tools)
                    self.assertNotIn("private", str(rejected.exception))

    def test_builder_never_overwrites_and_refuses_untrusted_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "protected.img"
            path.write_bytes(b"unchanged")
            with self.assertRaisesRegex(ValueError, "new output"):
                build(path, "0" * 64, path, path)
            self.assertEqual(path.read_bytes(), b"unchanged")
            alias = path.parent / "alias"
            alias.symlink_to(path)
            with self.assertRaisesRegex(ValueError, "ordinary file"):
                build(alias, "0" * 64, path, path.with_suffix(".new"))
            with self.assertRaisesRegex(ValueError, "1536"):
                build(path, "0" * 64, path, path.with_suffix(".new"))


if __name__ == "__main__":
    unittest.main()
