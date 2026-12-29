#!/usr/bin/env python3
"""Actual MayOS notification preference Apply callback; real fixture I/O, fake EIO only."""
import errno
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

tool = Path(os.environ.get("MAYOS_TEST_NOTIFICATIONS", str(Path(__file__).resolve().parents[1]/"linux/installed/notifications.py")))
spec=importlib.util.spec_from_file_location("mayos_notice_r1",tool)
n=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=n
spec.loader.exec_module(n)
APP="name:Test App"
OTHER="name:Other App"
INITIAL={OTHER:"silent"}


class Fixture:
    def __init__(self, path):
        self.prefs=n.Preferences(str(path))
        self.hub=n.Hub(clock=lambda:100.0,wall=lambda:100.0)
        self.prefs.save(False,True)
        self.prefs.save_rules(INITIAL)
        self.hub.use_rules(self.prefs.read_rules())
        self.note=self.hub.post(":test.1","Test App",0,"Test title","",[],{},-1)
        assert self.hub.active[self.note].visible
    def change(self, mode):
        return n.change_app_mode(self.hub,self.prefs,APP,mode)
    def state(self):
        return dict(disk=self.prefs.read_rules(),runtime=self.hub.app_rules.copy(),
                    visible=self.hub.active[self.note].visible)
    def failure(self, directory=True, callback=None):
        real=os.fsync
        def injected(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode)==directory:
                if callback is not None:
                    callback()
                raise OSError(errno.EIO,"TEST ONLY: transient fsync failure")
            real(fd)
        return patch.object(n.os,"fsync",side_effect=injected)
    def temp_files(self):
        return [p.name for p in Path(self.prefs.path).iterdir() if p.name.startswith(".controls-")]

class RulesSync(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(prefix="mayos-r1-pref-test-")
        self.addCleanup(t.cleanup)
        self.f=Fixture(Path(t.name))
    def equal(self, expected):
        self.assertEqual(self.f.prefs.read_rules(),expected)
        self.assertEqual(self.f.hub.app_rules,expected)
        self.assertFalse(self.f.temp_files())
    def test_normal_persistence(self):
        self.f.change("center")
        self.equal(INITIAL|{APP:"center"})
        self.assertFalse(self.f.hub.active[self.f.note].visible)
        self.assertEqual(self.f.prefs.load(),(False,True))
        self.f.change("normal")
        self.equal(INITIAL)
    def test_new_rule_post_publish_eio_remains_unconfirmed_but_live(self):
        with self.f.failure():
            with self.assertRaises(OSError):
                self.f.change("center")
        self.equal(INITIAL|{APP:"center"})
        self.assertFalse(self.f.hub.active[self.f.note].visible)
        new=self.f.hub.post(":test.1","Test App",0,"Followup","",[],{},-1)
        self.assertFalse(self.f.hub.active[new].visible)
        # Subsequent edit must not require logging out.
        self.f.change("silent")
        self.equal(INITIAL|{APP:"silent"})
    def test_same_mode_retry_checks_directory_without_rewrite(self):
        with self.f.failure(),self.assertRaises(OSError):
            self.f.change("silent")
        path=Path(self.f.prefs.path)/"apps-v1.json"
        before=path.stat().st_ino
        with self.f.failure(),self.assertRaises(OSError):
            self.f.change("silent")
        self.assertEqual(path.stat().st_ino,before)
        self.f.change("silent")
        self.equal(INITIAL|{APP:"silent"})
        self.assertEqual(path.stat().st_ino,before)
        # Once durable, unchanged Apply should not write or fsync.
        with patch.object(n.os,"fsync",side_effect=AssertionError("unexpected sync")):
            self.f.change("silent")
    def test_data_fsync_failure_keeps_original_disk_and_runtime(self):
        with self.f.failure(directory=False),self.assertRaises(OSError):
            self.f.change("center")
        self.equal(INITIAL)
        self.assertTrue(self.f.hub.active[self.f.note].visible)
        self.f.change("center")
        self.equal(INITIAL|{APP:"center"})
    def test_removed_rule_post_publish_eio(self):
        self.f.change("center")
        with self.f.failure(),self.assertRaises(OSError):
            self.f.change("normal")
        self.equal(INITIAL)
        self.f.change("normal")
        self.equal(INITIAL)
    def test_external_edit_after_failure_refused_without_overwrite(self):
        with self.f.failure(),self.assertRaises(OSError):
            self.f.change("silent")
        self.f.prefs.save_rules({OTHER:"center"})
        with self.assertRaisesRegex(ValueError,"changed"):
            self.f.change("normal")
        self.assertEqual(self.f.prefs.read_rules(),{OTHER:"center"})
    def test_invalid_postcommit_readback_not_adopted(self):
        path=Path(self.f.prefs.path)/"apps-v1.json"
        def malformed():
            path.write_text('{"name:Test App":"invalid-mode"}')
        with self.f.failure(callback=malformed),self.assertRaises(OSError):
            self.f.change("center")
        self.assertEqual(self.f.hub.app_rules,INITIAL)
        self.assertTrue(self.f.hub.active[self.f.note].visible)
        self.assertFalse(self.f.temp_files())
        with self.assertRaises(ValueError):
            self.f.change("normal")
        self.assertEqual(path.read_text(),'{"name:Test App":"invalid-mode"}')
    def test_external_edit_during_retry_not_overwritten_or_confirmed(self):
        with self.f.failure(),self.assertRaises(OSError):
            self.f.change("silent")
        real=os.fsync
        path=Path(self.f.prefs.path)/"apps-v1.json"
        def mutate(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                path.write_text('{"name:Other App":"center"}')
            real(fd)
        with patch.object(n.os,"fsync",side_effect=mutate),self.assertRaisesRegex(ValueError,"changed"):
            self.f.change("silent")
        self.assertEqual(self.f.prefs.read_rules(),{OTHER:"center"})
        self.assertEqual(self.f.hub.app_rules,INITIAL|{APP:"silent"})
    def test_valid_but_different_postcommit_readback_not_adopted(self):
        path=Path(self.f.prefs.path)/"apps-v1.json"
        def replace_rules():
            path.write_text('{"name:Other App":"center"}')
        with self.f.failure(callback=replace_rules),self.assertRaises(OSError):
            self.f.change("center")
        self.assertEqual(self.f.hub.app_rules,INITIAL)
        self.assertTrue(self.f.hub.active[self.f.note].visible)
        self.assertEqual(self.f.prefs.read_rules(),{OTHER:"center"})
        with self.assertRaisesRegex(ValueError,"changed"):
            self.f.change("normal")
        self.assertEqual(self.f.prefs.read_rules(),{OTHER:"center"})
    def test_global_controls_precommit_and_postcommit_errors_still_visible(self):
        with self.f.failure(directory=False),self.assertRaises(OSError):
            self.f.prefs.save(True,False)
        self.assertEqual(self.f.prefs.load(),(False,True))
        with self.f.failure(),self.assertRaises(OSError):
            self.f.prefs.save(True,False)
        self.assertEqual(self.f.prefs.load(),(True,False))
        self.assertFalse(self.f.temp_files())
        self.equal(INITIAL)
    def test_invalid_mode_refused(self):
        with self.assertRaises(ValueError):
            self.f.change("other")
        self.equal(INITIAL)


def probe():
    with tempfile.TemporaryDirectory(prefix="mayos-r1-prefs-probe-") as t:
        f=Fixture(Path(t))
        try:
            with f.failure():
                f.change("center")
        except Exception as err:
            first=type(err).__name__+": "+str(err)
        else:
            first="returned success unexpectedly"
        after=f.state()
        try:
            f.change("silent")
        except Exception as err:
            retry=type(err).__name__+": "+str(err)
        else:
            retry="returned success"
        print(json.dumps(dict(first=first,after_failure=after,retry=retry,after_retry=f.state()),sort_keys=True))

if __name__=="__main__":
    if sys.argv[1:]==["--probe"]:
        probe()
    else:
        unittest.main(verbosity=2)
