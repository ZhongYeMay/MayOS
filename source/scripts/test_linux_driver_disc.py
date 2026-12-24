#!/usr/bin/python3 -IB
"""Offline driver-disc tests. No mounts, sudo, devices or privileged writes.

Only the root ownership boundary and the optical device's ioctls are
simulated. The broker parses its actual ABI, reads a normal test file using
pread and builds the actual staged files, links, hashes and receipt.
"""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/installed"))
import driver_disc as disc  # noqa: E402

KERNEL = "6.12.121+deb13-amd64"
SYSTEM = Obj(machine="x86_64", release=KERNEL)
FIRMWARE = "firmware/example/driver.bin"
MODULE = f"modules/{KERNEL}/kernel/drivers/graphics/card.ko.xz"
DATA = {FIRMWARE: b"driver-data", MODULE: bytes(range(256)) * 4601}
BOOT1, BOOT2 = ("83601334-5971-4a7d-986f-79e93f71500" + i for i in ("1", "2"))


def digest(blob):
    return sha256(blob).hexdigest()


def encode(index):
    return (json.dumps(index, sort_keys=True, separators=(",", ":")) + "\n").encode()


def fake_image():
    index = dict(format=1, edition="hardware-v1", arch="x86_64", kernel=KERNEL,
                 files=[[name, len(data), digest(data)] for name, data in DATA.items()])
    payload = b"".join(DATA.values())
    raw = encode(index)
    offset = 22 * disc.SECTOR
    body = bytes(offset) + raw.ljust(disc.SECTOR, b"\0") + payload
    image = body + bytes(-len(body) % disc.SECTOR)
    return dict(index=index, index_bytes=len(raw), index_offset=offset, index_sha256=digest(raw),
                payload_offset=offset + disc.SECTOR, payload_sha256=digest(payload),
                iso_bytes=len(image), iso_sha256=digest(image)), image


class Protocol(unittest.TestCase):
    def test_fixed_policy(self):
        path = Path(disc.__file__).with_name("driver-disc.sudoers")
        lines = [line for line in path.read_text().splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines, [
            "Cmnd_Alias MAYOS_DISC_READ = /usr/sbin/mayos-driver-disc status, /usr/sbin/mayos-driver-disc verify",
            "Cmnd_Alias MAYOS_DISC_INSTALL = /usr/sbin/mayos-driver-disc install",
            "Defaults!MAYOS_DISC_READ !use_pty",
            "Defaults!MAYOS_DISC_INSTALL !use_pty, passwd_tries=1, timestamp_timeout=0",
            "mayos ALL=(root) NOPASSWD:NOSETENV:NOLOG_INPUT:NOLOG_OUTPUT: MAYOS_DISC_READ",
            "mayos ALL=(root) PASSWD:NOSETENV:NOLOG_INPUT:NOLOG_OUTPUT: MAYOS_DISC_INSTALL",
        ])
        if shutil.which("visudo"):
            subprocess.run(["visudo", "-c", "-f", str(path)], check=True)
        src = Path(disc.__file__).read_text()
        self.assertTrue(src.startswith("#!/usr/bin/python3 -I\n"))
        for bad in ("subprocess", "os.system(", "os.popen(", "tarfile", "shell=True", "exec(", "rmtree("):
            self.assertNotIn(bad, src)

    def test_abi(self):
        stream = b"b" * 64 + b"\n" + b"c" * 64 + b"\n"
        self.assertEqual(disc.request(["install"], BytesIO(stream)), ("install", "b" * 64, "c" * 64))
        for payload in (b"", b"\n", stream[:-1], stream + b"x", stream.upper(), b"passwd\n" + stream):
            with self.assertRaisesRegex(disc.DiscError, "request"):
                disc.request(["install"], BytesIO(payload))
        for args in ([], ["install", "path"], ["status", "/dev/sr0"], ["inspect"], ["mount"]):
            with self.assertRaisesRegex(disc.DiscError, "request"):
                disc.request(args, BytesIO(stream))

    def test_closed_world_index(self):
        def check(name):
            plan, _image = fake_image()
            plan["index"]["files"][0][0] = name
            raw = encode(plan["index"])
            plan.update(index_bytes=len(raw), index_sha256=digest(raw))
            disc.validate(plan, SYSTEM)
        for name in ("../../etc", "firmware//file", "firmware/./x", "firmware/../evil",
                     "firmware/link\0", "firmware/a\nb", "/usr/lib/firmware/a", "bin/install",
                     "firmware/a b", MODULE, "modules/other/kernel/x.ko", MODULE + ".sh"):
            with self.assertRaises(disc.DiscError):
                check(name)
        for item, value in (("index_offset", -2048), ("iso_bytes", True),
                            ("payload_offset", 22 * disc.SECTOR), ("index_sha256", "a" * 64),
                            ("payload_offset", disc.LIMIT), ("script", "/tmp/installer")):
            plan, _ = fake_image()
            plan[item] = value
            with self.assertRaises(disc.DiscError):
                disc.validate(plan, SYSTEM)

    def test_kernel_architecture_and_edition(self):
        for key, value in (("kernel", "invalid"), ("edition", "lean"), ("arch", "arm64"), ("format", True)):
            plan, _ = fake_image()
            plan["index"][key] = value
            with self.assertRaisesRegex(disc.DiscError, "version" if key == "kernel" else "unsupported"):
                disc.validate(plan, SYSTEM)

    def test_device_metadata_and_identity(self):
        dev = Obj(st_rdev=os.makedev(11, 0), st_mode=stat.S_IFBLK)
        def fake_ioctl(_fd, op, _arg):
            return {disc.CDROM_DRIVE_STATUS: 4, disc.BLKGETSIZE64: bytes.fromhex("0010000000000000"),
                    disc.BLKGETDISKSEQ: seq.to_bytes(8, "little")}[op]
        with patch("os.fstat", return_value=dev), patch("fcntl.ioctl", side_effect=fake_ioctl):
            seq = 2
            size, first = disc.fingerprint(77, 0)
            seq += 1
            self.assertEqual(size, 4096)
            self.assertNotEqual(first, disc.fingerprint(77, 0)[1])
            for wrong, typ in ((os.makedev(8, 0), stat.S_IFBLK), (os.makedev(11, 1), stat.S_IFBLK),
                               (os.makedev(11, 0), stat.S_IFREG)):
                dev.st_mode, dev.st_rdev = typ, wrong
                with self.assertRaises(disc.DiscError):
                    disc.fingerprint(77, 0)

    def test_original_or_lean_install_missing_the_base_pin(self):
        self.assertEqual(disc.MARKERS, {
            Path("/etc/mayos/edition"): b"hardware-v1\n",
            Path("/etc/mayos/hardware-preview"): b"5\n",
            Path("/etc/mayos/driver-base"): b"1\n",
        })
        for incorrect, value in (("edition", b"lean\n"), ("hardware-preview", b"4\n"), ("driver-base", b"0\n")):
            def read(path, _limit):
                if path.name == incorrect:
                    return value
                return disc.MARKERS[path]
            with patch.object(disc, "trusted", read), patch("os.geteuid", return_value=0):
                with self.assertRaisesRegex(disc.DiscError, "unsupported"):
                    disc.load_plan()

    def test_owner_mode_and_links(self):
        info = dict(st_uid=0, st_gid=0, st_mode=stat.S_IFREG | 0o644, st_nlink=1)
        self.assertTrue(disc.valid_file(Obj(**info)))
        for clash in (dict(st_uid=1234), dict(st_gid=1234), dict(st_nlink=2),
                      dict(st_mode=stat.S_IFREG | 0o666), dict(st_mode=stat.S_IFLNK | 0o777)):
            self.assertFalse(disc.valid_file(Obj(**dict(info, **clash))))


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.lib = self.temp / "lib"
        self.root = self.lib / "mayos-drivers"
        self.root.mkdir(parents=True)
        self.current = self.root / "current"
        self.partial = self.root / ".partial"
        self.trust = self.temp / "plan.json"
        self.marker = self.temp / "edition"
        self.marker.write_bytes(b"hardware-v1\n")
        self.boot = self.temp / "boot_id"
        self.boot.write_text(BOOT1)
        self.image = self.temp / "media.iso"
        self.seq = 1
        self.ports = {0: self.image}
        self.plan, data = fake_image()
        self.image.write_bytes(data)
        self.prepare(self.plan)
        # Translate the runner's real, unprivileged uid to root only in test
        # metadata. All file operations happen in this private fixture.
        original_stat, original_file = Path.lstat, disc.valid_file
        def owner(info):
            return Obj(st_mode=info.st_mode, st_uid=0, st_gid=0, st_nlink=info.st_nlink,
                       st_dev=info.st_dev, st_size=info.st_size, st_blocks=info.st_blocks)
        def fake_drive(n, stack):
            if n not in self.ports:
                raise FileNotFoundError
            fd = os.open(self.ports[n], disc.READ)
            stack.callback(os.close, fd)
            return fd, fingerprint(fd, n)
        def fingerprint(fd, n):
            return os.fstat(fd).st_size, digest(f"{n}:{self.seq}".encode())
        for name, content in (("LIB", self.lib), ("ROOT", self.root), ("TRUST", self.trust),
                              ("BOOT_ID", self.boot), ("MARKERS", {self.marker: b"hardware-v1\n"}),
                              ("open_drive", fake_drive), ("fingerprint", fingerprint),
                              ("valid_file", lambda info: original_file(owner(info)))):
            self.stack.enter_context(patch.object(disc, name, content))
        self.stack.enter_context(patch.object(Path, "lstat", lambda path: owner(original_stat(path))))
        self.stack.enter_context(patch("os.geteuid", return_value=0))
        self.stack.enter_context(patch("os.uname", return_value=SYSTEM))

    def prepare(self, plan):
        self.trust.write_bytes(encode(plan))
        for name, _, _ in plan["index"]["files"]:
            link = self.lib / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(self.current / name)

    def action(self, operation, choice=None, progress=None):
        stream = b"" if choice is None else (choice["sha256"] + "\n" + choice["media"] + "\n").encode()
        answer = disc.initial()
        values = []
        disc.execute(*disc.request([operation], BytesIO(stream)), answer, progress or values.append)
        self.assertEqual(list(answer), "state sha256 media kernel count bytes free required error".split())
        self.assertEqual(values, sorted(values))
        if values:
            self.assertEqual(values[-1], 100)
        return answer

    def test_normal_commit_reboot_and_idempotent_no_disc(self):
        self.assertEqual(self.action("status")["state"], "inserted")
        choice = self.action("verify")
        self.assertEqual(choice["state"], "ready")
        self.assertEqual(choice["sha256"], self.plan["iso_sha256"])
        self.assertEqual(list(self.root.iterdir()), [])
        result = self.action("install", choice)
        self.assertEqual(result["state"], "restart")
        self.assertFalse(self.partial.exists())
        for name, data in DATA.items():
            self.assertEqual((self.lib / name).read_bytes(), data)
        self.boot.write_text(BOOT2)
        self.ports.clear()
        self.assertEqual(self.action("status")["state"], "installed")
        self.assertEqual(self.action("install", choice)["state"], "installed")

    def test_absent_wrong_and_second_drive(self):
        self.ports.clear()
        self.assertEqual(self.action("status")["state"], "absent")
        with self.assertRaisesRegex(disc.DiscError, "absent"):
            self.action("verify")
        other = self.temp / "other"
        other.write_bytes(bytes(self.image.stat().st_size))
        self.ports[0] = other
        with self.assertRaisesRegex(disc.DiscError, "wrong_media"):
            self.action("status")
        self.ports[1] = self.image
        self.assertEqual(self.action("verify")["media"], digest(b"1:1"))

    def test_corrupt_payload_or_unused_sectors(self):
        for offset in (self.plan["payload_offset"], 3, self.plan["iso_bytes"] - 1):
            choice = self.action("verify")
            old = self.image.read_bytes()
            with self.image.open("r+b") as image:
                image.seek(offset)
                image.write(bytes([old[offset] ^ 1]))
            self.assertEqual(self.action("status")["state"], "inserted")
            with self.assertRaisesRegex(disc.DiscError, "integrity"):
                self.action("install", choice)
            self.assertEqual(list(self.root.iterdir()), [])
            self.image.write_bytes(old)

    def test_changed_before_or_during_install(self):
        choice = self.action("verify")
        self.seq += 1
        with self.assertRaisesRegex(disc.DiscError, "changed"):
            self.action("install", choice)
        choice = self.action("verify")
        with self.assertRaisesRegex(disc.DiscError, "changed"):
            self.action("install", dict(choice, sha256="0" * 64))
        self.assertEqual(list(self.root.iterdir()), [])
        def switch(value):
            if value >= 90:
                self.seq += 1
        with self.assertRaisesRegex(disc.DiscError, "changed"):
            self.action("install", choice, switch)
        self.assertFalse(self.current.exists())

    def test_power_interruption_can_resume(self):
        choice = self.action("verify")
        def interrupted(value):
            if value > 45:
                raise InterruptedError
        with self.assertRaises(InterruptedError):
            self.action("install", choice, interrupted)
        self.assertFalse(self.current.exists())
        self.assertFalse((self.lib / FIRMWARE).exists())
        previous = (self.partial / FIRMWARE).stat().st_ino
        self.assertEqual(self.action("install", self.action("verify"))["state"], "restart")
        self.assertEqual((self.lib / FIRMWARE).stat().st_ino, previous)
        self.assertEqual((self.lib / MODULE).read_bytes(), DATA[MODULE])

    def test_unsafe_stage_or_link(self):
        choice = self.action("verify")
        self.partial.mkdir()
        (self.partial / "firmware").symlink_to(self.temp)
        with self.assertRaisesRegex(disc.DiscError, "storage"):
            self.action("install", choice)
        (self.partial / "firmware").unlink()
        (self.lib / FIRMWARE).unlink()
        (self.lib / FIRMWARE).symlink_to(self.trust)
        with self.assertRaisesRegex(disc.DiscError, "storage"):
            self.action("install", choice)
        self.assertEqual(self.trust.read_bytes(), encode(self.plan))
        self.assertFalse(self.current.exists())

    def test_per_file_and_payload_mismatch(self):
        choice = self.action("verify")
        self.trust.write_bytes(encode(dict(self.plan, payload_sha256="0" * 64)))
        with self.assertRaisesRegex(disc.DiscError, "integrity"):
            self.action("install", choice)
        self.assertFalse(self.current.exists())
        self.trust.write_bytes(encode(self.plan))
        def corruption(value):
            if value == 80:
                (self.partial / FIRMWARE).write_bytes(b"changed")
        with self.assertRaisesRegex(disc.DiscError, "integrity"):
            self.action("install", choice, corruption)
        self.assertFalse(self.current.exists())

    def test_commit_failure_rollback(self):
        choice = self.action("verify")
        real = disc.sync_dir
        synced = []
        def interrupt(folder):
            if folder == self.root and not synced:
                synced.append(folder)
                raise OSError("injected parent sync failure")
            real(folder)
        with patch.object(disc, "sync_dir", interrupt), self.assertRaises(OSError):
            self.action("install", choice)
        self.assertFalse(self.current.exists())
        self.assertTrue(self.partial.is_dir())
        self.assertEqual(self.action("install", choice)["state"], "restart")

    def test_insufficient_space_or_untrusted_host(self):
        with patch("os.fstatvfs", return_value=Obj(f_frsize=4096, f_bavail=0, f_favail=100)):
            with self.assertRaisesRegex(disc.DiscError, "space"):
                self.action("verify")
        self.assertEqual(list(self.root.iterdir()), [])
        self.marker.write_text("lean\n")
        with self.assertRaisesRegex(disc.DiscError, "unsupported"):
            self.action("status")

    def test_busy(self):
        with self.root_lock(), self.assertRaises(BlockingIOError):
            self.action("verify")

    def root_lock(self):
        lock = ExitStack()
        fd = os.open(self.root, disc.READ | os.O_DIRECTORY)
        lock.callback(os.close, fd)
        disc.fcntl.flock(fd, disc.fcntl.LOCK_EX)
        return lock


if __name__ == "__main__":
    unittest.main(verbosity=2)
