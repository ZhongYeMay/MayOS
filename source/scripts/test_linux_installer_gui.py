#!/usr/bin/env python3
"""Exercise authorization and navigation with in-memory fake devices, not /dev."""
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/installed"))
import installer as ui
import disk


def candidate(path, reason=""):
    return dict(path="/dev/" + path, capacity=5 * (1 << 30), model="Disk",
                fingerprint="test:" + path, max_home_mib=1981, reason=reason)


class TestFlow(unittest.TestCase):
    def setUp(self):
        self.targets = [candidate("vda"), candidate("vdb"), candidate("vdc", "read-only disk")]
        self.calls = []

        def verify(progress):
            progress("verify", 100)

        def check(drive, progress):
            progress("scan", 100)

        def install(drive, size, phrase, progress, **credentials):
            disk.validate_password(credentials["password"], credentials["confirm_password"])
            self.calls.append((drive["path"], size, phrase))
            progress("done", 100)

        for method, hook in (("scan", lambda: self.targets), ("verify_media", verify),
                             ("check", check), ("install", install)):
            context = patch.object(disk, method, hook)
            context.start()
            self.addCleanup(context.stop)
        self.a = ui.Installer("0.5.4", "1920 × 1080")
        self.render()

    def render(self):
        self.a.hot = dict.fromkeys(ui.ORDER)
        self.assertEqual(len(self.a.state()), 41)
        self.assertNotIn("test passphrase", str(self.a.state()))

    def finish(self):
        until = time.monotonic() + 2
        while self.a.work:
            self.a.poll()
            self.assertLess(time.monotonic(), until)
        self.render()

    def press(self, code, char="", ctrl=False):
        self.a.key(code, char, ctrl, False)
        self.finish()

    def enter(self):
        self.press(28)

    def tab(self):
        self.press(15)

    def type(self, text):
        for char in text:
            self.press(57 if char == " " else 30, char)

    def disks(self):
        self.enter()
        self.enter()
        self.assertTrue(self.a.verified)
        self.enter()
        self.assertEqual(self.a.page, "disks")
        self.assertIsNone(self.a.drive)

    def partition(self):
        self.disks()
        self.press(57, " ")
        self.enter()
        self.assertEqual(self.a.page, "check")
        self.enter()
        self.assertEqual(self.a.page, "partition")

    def permission(self):
        self.partition()
        self.press(30, "a", True)
        self.type("1536")
        self.assertEqual(self.a.layout["unallocated_mib"], 445)
        self.enter()
        self.assertEqual(self.a.page, "account")
        self.type("test passphrase")
        self.tab()
        self.type("test passphrase")
        self.enter()
        self.assertEqual(self.a.page, "summary")
        self.enter()
        self.assertEqual(self.a.page, "permission")

    def test_full_install(self):
        self.permission()
        self.press(57, " ")
        self.tab()
        self.type("INSTALL vda")
        self.assertTrue(self.a.valid())
        self.assertFalse(self.calls)
        self.tab()
        self.enter()
        self.assertEqual(self.calls, [("/dev/vda", 1536, "INSTALL vda")])
        self.assertEqual(self.a.page, "done")
        self.assertFalse(self.a.fields["password"])
        self.enter()
        self.assertEqual(self.a.result, ui.RESTART)

    def test_reject_blocked_target_and_invalid_sizes(self):
        self.disks()
        self.a.click("drive2")
        self.assertIsNone(self.a.drive)
        self.assertFalse(self.a.valid())
        self.a.click("drive1")
        self.enter()
        self.enter()
        for bad in ("0", "1023", "1982", "9999999999"):
            self.press(30, "a", True)
            self.type(bad)
            self.enter()
            self.assertEqual(self.a.page, "partition")
            self.assertIsNone(self.a.layout)
        self.a.click("maxhome")
        self.assertEqual(self.a.layout["unallocated_mib"], 0)
        self.a.click("reset")
        self.assertEqual(self.a.layout["home_mib"], 1024)
        self.assertFalse(self.calls)

    def test_no_switching_drives_or_reusing_consent(self):
        self.permission()
        self.press(57, " ")
        self.tab()
        self.type("INSTALL vdb")
        self.enter()
        self.assertFalse(self.calls)
        self.a.click("choose")
        self.finish()
        self.assertFalse(self.a.fields["password"])
        self.assertFalse(self.a.fields["phrase"])
        self.assertFalse(self.a.consent)
        self.assertIsNone(self.a.checked)
        self.assertIsNone(self.a.layout)
        self.a.click("drive1")
        self.enter()
        self.enter()
        self.assertEqual(self.a.drive["path"], "/dev/vdb")
        self.assertEqual(self.a.layout["home_mib"], 1024)

    def test_authorization_requires_consent_and_identity(self):
        self.permission()
        self.tab()
        self.type("INSTALL vda")
        self.assertFalse(self.a.valid())
        self.a.click("consent")
        self.assertTrue(self.a.valid())
        self.a.drive["fingerprint"] = "other"
        self.assertFalse(self.a.valid())
        self.assertFalse(self.calls)

    def test_check_error_is_not_authorization(self):
        self.disks()
        self.press(57, " ")
        with patch.object(disk, "check", side_effect=ValueError("test passphrase")):
            self.enter()
        self.assertEqual(self.a.page, "error")
        self.assertFalse(self.calls)
        self.assertIsNone(self.a.checked)
        self.assertFalse(self.a.valid())


    def test_failed_media_explains_problem_when_returning_from_quit(self):
        self.enter()
        with patch.object(disk, "verify_media", side_effect=ValueError("mismatch")):
            self.enter()
        self.assertEqual(self.a.page, "error")
        self.assertEqual(self.a.focus, "quit")
        cause = self.a.error
        self.assertTrue(cause)
        self.enter()
        self.assertEqual(self.a.page, "quit")
        self.enter()
        self.assertEqual(self.a.page, "error")
        self.assertEqual(self.a.error, cause)
        self.assertEqual(self.a.focus, "quit")
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
