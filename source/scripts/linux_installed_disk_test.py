#!/usr/bin/env python3
"""Exercise the installed Linux64 GPT and graphical writer on local sparse files only.

Run unprivileged. Needs fdisk, dosfstools, mtools, openssl, e2fsprogs and
grub-common. No device, loop, mount, boot image or elevated access is needed.
"""
from contextlib import ExitStack
import copy
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/installed"))
import disk  # noqa: E402

MIB = disk.MIB
CAPACITY = 8192 * MIB


def image(path, size):
    with path.open("xb") as stream:
        stream.truncate(size)
    return path


def read_table(path):
    return json.loads(disk.output("sfdisk", "--json", path))["partitiontable"]


def read_range(path, start, size):
    with path.open("rb") as stream:
        stream.seek(start)
        return stream.read(size)


def hash_range(path, start, size):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        stream.seek(start)
        while size:
            block = stream.read(min(size, MIB))
            if not block:
                raise OSError("short test image")
            result.update(block)
            size -= len(block)
    return result.hexdigest()


class LayoutTest(unittest.TestCase):
    def test_plan(self):
        auto = disk.plan({"capacity": CAPACITY})
        self.assertEqual([p["start_mib"] for p in auto["partitions"]], [1, 65, 1601, 3137])
        self.assertEqual([p["size_mib"] for p in auto["partitions"]], [64, 1536, 1536, 1024])
        self.assertEqual(auto["unallocated_mib"], 4029)
        self.assertEqual(auto["overhead_mib"], 3)
        full = disk.plan({"capacity": CAPACITY + 512}, 5053)
        self.assertEqual((full["tail_bytes"], full["unallocated_mib"]), (512, 0))
        self.assertEqual(disk.plan({"capacity": disk.TOTAL})["max_home_mib"], 1024)
        for bad in (-1, 0, 1023, 5054, True, "1024", 1024.5):
            with self.assertRaises(ValueError):
                disk.plan({"capacity": CAPACITY, "max_home_mib": 999999}, bad)
        for capacity in (disk.TOTAL - 512, disk.TOTAL + 1):
            with self.assertRaises(ValueError):
                disk.plan({"capacity": capacity})
        with self.assertRaises(ValueError):
            disk.plan({"capacity": CAPACITY, "reason": "installer media"})

    def test_exact_gpt_and_invalid_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            ids = [uuid.uuid4() for _ in range(5)]
            for size, home in ((disk.TOTAL, 1024), (CAPACITY + 512, 5053), (CAPACITY, 2048)):
                path = image(Path(tmp) / f"{home}.img", size)
                disk.partition_image(path, size, ids, home)
                table = read_table(path)
                self.assertEqual(disk.validate_layout(table, size), disk.plan({"capacity": size}, home))
            for index, key, value in ((0, "size", 1), (1, "start", 0), (2, "size", 31),
                                      (3, "size", 1023 * 2048), (3, "size", 5054 * 2048),
                                      (3, "size", 1024 * 2048 + 1), (3, "start", 1601 * 2048),
                                      (1, "type", disk.ESP_TYPE), (0, "name", "NOT-EFI"),
                                      (3, "uuid", str(ids[3]))):
                broken = copy.deepcopy(table)
                broken["partitions"][index][key] = value
                with self.assertRaises(ValueError):
                    disk.validate_layout(broken, CAPACITY)
            for key, value in (("sectorsize", 4096), ("lastlba", 3), ("label", "dos")):
                with self.assertRaises(ValueError):
                    disk.validate_layout(dict(table, **{key: value}), CAPACITY)
            with self.assertRaises(ValueError):
                disk.validate_layout(dict(table, partitions=table["partitions"][:-1]), CAPACITY)

    def test_legacy_table_and_metadata(self):
        """Use the original fixed layout with identical UUIDs as a byte baseline."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            new = image(root / "new.raw", disk.TOTAL)
            old = image(root / "old.raw", disk.TOTAL)
            ids = [uuid.uuid4() for _ in range(5)]
            disk.partition_image(new, disk.TOTAL, ids)
            spec = ["label: gpt", f"label-id: {ids[0]}", "unit: sectors", ""]
            for i, (start, size) in enumerate(((1, 64), (65, 1536), (1601, 1536), (3137, 1024))):
                spec.append(f"start={start * 2048},size={size * 2048},type={disk.TYPES[i]},"
                            f"uuid={ids[i+1]},name={disk.NAMES[i]}")
            disk.run("sfdisk", old, input="\n".join(spec) + "\n", text=True, stdout=subprocess.DEVNULL)
            self.assertEqual(disk.boot_headers(new, root), disk.boot_headers(old, root))
            home = disk.data_image(root, None)
            self.assertEqual(home.stat().st_size, 1024 * MIB)
            self.assertNotIn("oobe-requested", disk.output("debugfs", "-R", "ls /.mayos-system", home))

    def test_credentials(self):
        for password, confirmation in (("short", "short"), ("x" * 12, "x" * 11),
                                       ("a" * 10 + "\n", "a" * 10 + "\n"), ("雪" * 86, "雪" * 86)):
            with self.assertRaises(ValueError):
                disk.validate_password(password, confirmation)


class ImageTest(unittest.TestCase):
    """Only the block-device boundary and mounting are stubbed. I/O is real."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.target = image(self.root / "test.raw", CAPACITY)
        self.bundle = image(self.root / "root.img", disk.SLOT_SIZE)
        self.sequence = 1
        self.candidate = {"path": str(self.target), "fingerprint": "test-only", "diskseq": 1,
                          "reason": "", "capacity": CAPACITY, "rdev": 0}
        with self.bundle.open("r+b") as stream:
            stream.write(b"test Linux64 system A")
            stream.seek(-8, 2)
            stream.write(b"end mark")
        self.digest = hash_range(self.bundle, 0, disk.SLOT_SIZE)
        (self.root / "root.sha256").write_text(self.digest + "\n")
        self.events = []
        self.password = "test-only-password"
        # No production path or device can be resolved by the simulated installer.
        stack.enter_context(patch.multiple(disk, MEDIA=self.root, BUNDLE=self.bundle,
                                           empty_target=self.select, candidate_info=self.identify,
                                           media_esp=self.make_esp, fcntl=SimpleNamespace(ioctl=self.ioctl),
                                           stat=SimpleNamespace(S_ISREG=stat.S_ISREG, S_ISBLK=stat.S_ISREG)))

    def select(self, name, confirmed):
        self.assertEqual((name, confirmed), (str(self.target), str(self.target)))
        self.assertTrue(self.target.is_file() and not self.target.is_symlink())
        return self.target, self.target.stat().st_size

    def identify(self, path):
        self.assertEqual(path, self.target)
        return dict(self.candidate)

    def ioctl(self, fd, command, data):
        wanted = {0x80081272: CAPACITY, 0x1268: 512, 0x125e: 0, 0x80081280: self.sequence}
        return wanted[command].to_bytes(len(data), sys.byteorder)

    def make_esp(self, work, ids, media):
        esp = image(work / "esp.img", disk.ESP_SIZE)
        disk.run("mkfs.fat", "-F", "32", "-n", "MAYOSEFI", esp, stdout=subprocess.DEVNULL)
        boot = self.root / disk.ENV_PATH
        boot.mkdir()
        disk.create_env(boot / "active.env", active_slot="A")
        disk.create_env(boot / "trial.env")
        (boot / "grub.cfg").write_text(disk.boot_config(ids))
        disk.run("mcopy", "-i", esp, "-s", boot, "::/")
        return esp

    def progress(self, stage, percent):
        self.events.append((stage, percent))

    def install(self, home=2051, confirmation="INSTALL test.raw"):
        disk.install(self.candidate, home, confirmation, self.progress,
                     password=self.password, confirm_password=self.password)

    def assert_no_gpt(self):
        self.assertEqual(read_range(self.target, 0, MIB), bytes(MIB))
        self.assertEqual(read_range(self.target, CAPACITY - MIB, MIB), bytes(MIB))

    def test_bad_confirmation_mismatch_hotplug_and_edited_tail(self):
        for bad in ("", "INSTALL", "INSTALL test", "INSTALL test.raw ", "INSTALL other.raw"):
            with self.assertRaisesRegex(ValueError, "confirmation"):
                self.install(confirmation=bad)
        with self.assertRaisesRegex(ValueError, "changed"):
            disk.check(dict(self.candidate, fingerprint="stale"))
        self.sequence = 2
        with self.assertRaisesRegex(ValueError, "changed"):
            disk.check(self.candidate)
        self.sequence = 1
        disk.check(self.candidate, self.progress)
        self.assertEqual(self.events[-1], ("scan", 100))
        with self.target.open("r+b") as stream:
            stream.seek(-1, 2)
            stream.write(b"!")
        original_blocks = self.target.stat().st_blocks
        with self.assertRaisesRegex(ValueError, "existing data"):
            self.install()
        self.assertEqual(read_range(self.target, CAPACITY - 1, 1), b"!")
        self.assertEqual(read_range(self.target, 0, MIB), bytes(MIB))
        self.assertEqual(self.target.stat().st_blocks, original_blocks)
        (self.root / "root.sha256").write_text("0" * 64)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.install()

    def test_readback_failure_never_publishes_gpt(self):
        original = disk.verify_partition

        def corrupt(source, stream, offset, *args):
            stream.seek(offset)
            stream.write(b"corrupt!")
            return original(source, stream, offset, *args)
        with patch.object(disk, "verify_partition", corrupt):
            with self.assertRaisesRegex(OSError, "readback"):
                self.install()
        self.assert_no_gpt()
        self.assertNotIn("gpt", [stage for stage, _ in self.events])

    def test_graphical_install_then_slot_write(self):
        self.install()
        self.assertEqual(list(dict.fromkeys(key for key, _ in self.events)),
                         ["verify", "scan", "prepare", "system", "efi", "home", "readback", "gpt", "done"])
        values = [value for _, value in self.events]
        self.assertEqual(values, sorted(values))
        self.assertEqual((values[0], values[-1]), (0, 100))
        table = read_table(self.target)
        layout = disk.validate_layout(table, CAPACITY)
        self.assertEqual((layout["home_mib"], layout["unallocated_mib"]), (2051, 3002))
        _, a, b, home = [r["start"] * disk.SECTOR for r in table["partitions"]]
        self.assertEqual(hash_range(self.target, a, disk.SLOT_SIZE), self.digest)
        self.assertEqual(read_range(self.target, b, MIB), bytes(MIB))
        home_image = self.root / "actual-home.img"
        disk.run("dd", f"if={self.target}", f"of={home_image}", "bs=1M", f"skip={home // MIB}",
                 "count=2051", "conv=sparse", "status=none")
        disk.run("e2fsck", "-fn", home_image, stdout=subprocess.DEVNULL)
        for name in ("admin.hash", "oobe-requested"):
            info = disk.output("debugfs", "-R", f"stat /.mayos-system/{name}", home_image)
            self.assertRegex(info, r"Mode:\s+0600")
            self.assertRegex(info, r"User:\s+0\s+Group:\s+0")
        self.assertEqual(disk.output("debugfs", "-R", "cat /.mayos-system/oobe-requested", home_image),
                         "MayOS-OOBE-v1")
        original = hash_range(home_image, 0, 2051 * MIB)
        # Exercise the same verified slot writer and GRUB state primitives used
        # by the updater, not a simulated boot or a claim of physical testing.
        with self.bundle.open("r+b") as stream:
            stream.write(b"test Linux64 system B")
        digest = hash_range(self.bundle, 0, disk.SLOT_SIZE)
        with self.target.open("r+b") as stream, self.bundle.open("rb") as source:
            disk.copy_slot(source.fileno(), stream, digest, b, sparse=True, compressed=False)
        state = self.root / disk.ENV_PATH
        disk.replace_env(state, "trial", trial_slot="B")
        self.assertEqual(disk.grub_env(state, "trial"), {"trial_slot": "B"})
        disk.replace_env(state, "trial", attempted_slot="B")
        disk.replace_env(state, "trial")
        self.assertEqual(disk.grub_env(state, "active"), {"active_slot": "A"})
        self.assertFalse(disk.grub_env(state, "trial"))
        self.assertEqual(hash_range(self.target, a, disk.SLOT_SIZE), self.digest)
        self.assertEqual(hash_range(self.target, home, 2051 * MIB), original)
        self.assertEqual(read_table(self.target), table)


if __name__ == "__main__":
    unittest.main(verbosity=2)
