#!/usr/bin/env python3
"""Drive the release builder's own image writer and fail-closed pin checks offline."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import linux_driver_disc as disc
import linux_driver_pair as pair


class DriverISO(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.iso = self.tmp / "disc.iso"
        self.files = {
            disc.MODULES + "kernel/drivers/net/wireless/virtual/mac80211_hwsim.ko.xz": b"test" * 611,
            "firmware/sample.bin": bytes(range(256)) * 21,
        }
        self.plan = disc.write_image(self.iso, self.files, {"LICENSE.TXT": b"sample"}, b"test")

    def test_no_el_torito_or_system_area(self):
        data = self.iso.read_bytes()
        self.assertEqual(data[:32768], bytes(32768))
        self.assertEqual(data[32768:32775], b"\x01CD001\x01")
        self.assertEqual(data[34816:34823], b"\xffCD001\x01")
        self.assertEqual(data[32808:32840].rstrip(), b"MAYOS_DRIVERS")
        self.assertEqual(len(data), self.plan["iso_bytes"])
        self.assertEqual(int.from_bytes(data[32848:32852], "little") * 2048, len(data))
        self.assertEqual(int.from_bytes(data[32852:32856], "big") * 2048, len(data))

    def test_repeatable_under_different_names_and_order(self):
        second = self.tmp / "different.iso"
        reverse = dict(reversed(list(self.files.items())))
        other = disc.write_image(second, reverse, {"LICENSE.TXT": b"sample"}, b"test")
        self.assertEqual(other, self.plan)
        self.assertEqual(second.read_bytes(), self.iso.read_bytes())

    @unittest.skipUnless(shutil.which("xorriso"), "optional independent ISO9660 reader")
    def test_independent_reader(self):
        target = self.tmp / "disc"
        subprocess.run(["xorriso", "-osirrox", "on", "-indev", self.iso,
                        "-extract", "/", target, "-end"], check=True, capture_output=True)
        self.assertEqual((target / "DRIVER.BIN").read_bytes(),
                         b"".join(self.files[name] for name in sorted(self.files)))
        self.assertEqual((target / "INDEX.JSON").read_bytes(), disc.canonical(self.plan["index"]))
        self.assertEqual((target / "LICENSES/LICENSE.TXT").read_bytes(), b"sample")

    def test_integrity_fail_closed(self):
        with patch.object(pair, "DRIVERS", self.plan["iso_sha256"]):
            pair.check_plan(self.plan, self.iso)
            for invalid in ({"index_offset": 0}, {"payload_offset": 0},
                            {"payload_sha256": "0" * 64}, {"index_sha256": "0" * 64},
                            {"iso_bytes": 1}):
                with self.assertRaises(ValueError):
                    pair.check_plan({**self.plan, **invalid}, self.iso)
            with self.iso.open("r+b") as f:
                f.seek(-1, os.SEEK_END)
                f.write(b"x")
            with self.assertRaises(ValueError):
                pair.check_plan(self.plan, self.iso)

    def test_no_overwrite_or_links(self):
        old = self.iso.read_bytes()
        with self.assertRaises(ValueError):
            disc.build(self.tmp, self.iso)
        self.assertEqual(self.iso.read_bytes(), old)
        link = self.tmp / "link.iso"
        link.symlink_to(self.iso)
        with self.assertRaises(ValueError):
            pair.pristine(link, self.plan["iso_sha256"])

    def test_optional_policy(self):
        for path in ("firmware/rtl_nic/rtl8105e-1.fw", "modules/bad/kernel/drivers/net/wireless/fake.ko.xz",
                     disc.MODULES + "kernel/drivers/net/virtio_net.ko.xz",
                     disc.MODULES + "kernel/drivers/gpu/drm/virtio/virtio-gpu.ko.xz",
                     disc.MODULES + "kernel/drivers/scsi/sr_mod.ko.xz",
                     disc.MODULES + "kernel/sound/soc/snd-soc-core.ko.xz"):
            self.assertFalse(disc.selected(path))
        self.assertTrue(all(disc.selected(name) for name in self.files))

    def test_input_lock_and_common_licenses(self):
        pins = json.loads((disc.DIR / "driver-inputs.json").read_bytes())
        self.assertEqual([x["package"] for x in pins], sorted(disc.NAMES))
        for item in pins:
            self.assertTrue(item["url"].startswith("https://deb.debian.org/"))
            self.assertRegex(item["sha256"], "^[a-f0-9]{64}$")
        for name, sha in disc.COMMON.items():
            self.assertEqual(disc.hash_file(disc.DIR / "driver-licenses" / name), sha)


if __name__ == "__main__":
    unittest.main()
