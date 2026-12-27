#!/usr/bin/env python3
"""Private fixture regression for the installed MayOS backup CLI (ordinary Linux user)."""
import json
import os
from pathlib import Path
import runpy
import signal
import stat
import subprocess
import sys
import tempfile
import unittest

DEFAULT = Path(__file__).resolve().parents[1]/"linux/installed/user_backup.py"
TOOL = Path(os.environ.get("MAYOS_TEST_BACKUP_TOOL", str(DEFAULT))).resolve()
A = "a.db"
B = "b.db"


def injected_cli():
    mode, root, tool, *args = sys.argv[2:]
    root = Path(root).resolve()
    src, repo = root/"src", root/"repo"
    realstat, real_sync = os.stat, os.fsync
    touched = False
    def trace(*args):
        print("TEST ONLY: " + " ".join(args),file=sys.stderr,flush=True)
    def chosen_fd(fd):
        try:
            return os.readlink("/proc/self/fd/" + str(fd))
        except OSError:
            return ""
    def stat_before(path, *args, **kwargs):
        nonlocal touched
        if (not touched and mode=="pair" and path==B
                and chosen_fd(kwargs.get("dir_fd"))==str(src)):
            touched=True
            # Real, ordered file writes; original stat is returned without alteration.
            # At no point is A-old / B-new a state of this pair.
            (src/A).write_bytes(b"A-new-generation")
            (src/B).write_bytes(b"B-new-generation")
            trace("advanced both live test records just before B is examined")
        return realstat(path,*args,**kwargs)
    def sync_after(fd):
        nonlocal touched
        real_sync(fd)
        path=Path(chosen_fd(fd))
        if (not touched and path.parent==repo and path.name.startswith(".mayos-partial-")
                and mode in {"nested","chmod","late-add","interrupt","stop"}):
            touched=True
            # This sync is the final fsync of the completed staging directory.
            if mode=="nested":
                (src/"nested"/"note").write_bytes(b"editor saved during staging")
            if mode=="chmod":
                os.chmod(src/A,0o400)
            if mode=="late-add":
                (src/"nested"/"extra").write_bytes(b"late")
            trace("interleaved",mode,"after staging fsync")
            if mode=="interrupt":
                os.kill(os.getpid(),signal.SIGTERM)
            if mode=="stop":
                os._exit(73)  # no signals/handlers/finally: simulate abrupt process loss
    os.stat, os.fsync = stat_before, sync_after
    sys.argv = [tool,*args]
    runpy.run_path(tool,run_name="__main__")


class Fixture:
    def __init__(self, root):
        self.root, self.src, self.repo = root,root/"src",root/"repo"
        self.dst = root/"restores"
        for p in (self.src, self.repo, self.dst):
            p.mkdir(mode=0o700)
        (self.src/A).write_bytes(b"A-old")
        (self.src/B).write_bytes(b"B-old")
        (self.src/"nested").mkdir(mode=0o700)
        (self.src/"nested"/"note").write_bytes(b"fixture")
    def call(self, *args, mode=None):
        cmd=[sys.executable,'-I',str(TOOL)]
        if mode is not None:
            cmd=[sys.executable,"-I",str(Path(__file__).resolve()),"--inject",mode,str(self.root),str(TOOL)]
        return subprocess.run([*cmd,*map(str,args)],capture_output=True,text=True,timeout=15)
    def create(self, mode=None):
        return self.call("create","--repo",self.repo,"--source",self.src,mode=mode)
    def targets(self):
        return set(p.name for p in self.repo.iterdir() if p.name.startswith("b-"))
    def verify(self,snap):
        return self.call("verify","--repo",self.repo,"--id",snap)
    def restore(self,snap,to):
        return self.call("restore","--repo",self.repo,"--id",snap,"--to-new",to)


class BackupConsistency(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(prefix="r1-backup-test-")
        self.addCleanup(self.t.cleanup)
        self.f=Fixture(Path(self.t.name))
    def ok(self,r):
        self.assertEqual(r.returncode,0,r.stderr)
        return json.loads(r.stdout)
    def test_quiet_roundtrip(self):
        snap=self.ok(self.f.create())["snapshot"]
        result=self.ok(self.f.verify(snap))
        self.assertEqual(result["entries"],5)
        dest=self.f.dst/"restored"
        self.ok(self.f.restore(snap,dest))
        self.assertEqual((dest/A).read_bytes(),b"A-old")
        self.assertEqual((dest/B).read_bytes(),b"B-old")
        self.assertEqual((dest/"nested"/"note").read_bytes(),b"fixture")
        self.assertEqual(stat.S_IMODE(dest.stat().st_mode),0o700)
    def rejected(self,mode):
        r=self.f.create(mode)
        self.assertIn("TEST ONLY:",r.stderr,r)
        self.assertEqual(r.returncode,1,r)
        self.assertIn("source changed",r.stderr,r)
        self.assertEqual(self.f.targets(),set())
        self.assertEqual(list(self.f.repo.iterdir()),[])
    def test_no_impossible_pair(self):
        self.rejected("pair")
        self.assertEqual(((self.f.src/A).read_bytes(),(self.f.src/B).read_bytes()),
                         (b"A-new-generation",b"B-new-generation"))
    def test_precommit_nested_edit(self):
        self.rejected("nested")
    def test_precommit_mode_change(self):
        self.rejected("chmod")
    def test_precommit_directory_change(self):
        self.rejected("late-add")
    def test_old_backup_preserved_and_retry_works(self):
        old=self.ok(self.f.create())["snapshot"]
        r=self.f.create("pair")
        self.assertEqual(r.returncode,1,r)
        self.assertEqual(self.f.targets(),{old})
        self.ok(self.f.verify(old))
        old_dest=self.f.dst/"old"
        self.ok(self.f.restore(old,old_dest))
        self.assertEqual((old_dest/A).read_bytes(),b"A-old")
        self.assertEqual((old_dest/B).read_bytes(),b"B-old")
        new=self.ok(self.f.create())["snapshot"]
        new_dest=self.f.dst/"new"
        self.ok(self.f.restore(new,new_dest))
        self.assertEqual((new_dest/A).read_bytes(),b"A-new-generation")
        self.assertEqual((new_dest/B).read_bytes(),b"B-new-generation")
    def test_ordinary_cancellation(self):
        r=self.f.create("interrupt")
        self.assertEqual(r.returncode,130,r)
        self.assertEqual(list(self.f.repo.iterdir()),[])
    def test_abrupt_interruption_preserves_committed_snapshot(self):
        old=self.ok(self.f.create())["snapshot"]
        r=self.f.create("stop")
        self.assertEqual(r.returncode,73,r)
        inventory=self.ok(self.f.call("list","--repo",self.f.repo))
        self.assertEqual([x["snapshot"] for x in inventory["snapshots"]],[old])
        self.ok(self.f.verify(old))
        self.assertEqual(self.f.targets(),{old})
        self.assertTrue(any(p.name.startswith(".mayos-partial-") for p in self.f.repo.iterdir()))
    def test_notification_preference_scope_unchanged(self):
        src=self.f.root/"mayos-notifications"; src.mkdir(mode=0o700)
        prefs=src/"controls.json"
        prefs.write_bytes(b'{"dnd":false,"sound":true}')
        prefs.chmod(0o600)
        # An unrelated existing link must neither be archived nor followed in this mode.
        (src/"unrelated-history").symlink_to(src/"missing-log")
        r=self.f.call("create","--source",src,"--repo",self.f.repo,"--notification-settings-only")
        snap=self.ok(r)["snapshot"]
        dest=self.f.dst/"preferences"
        self.ok(self.f.restore(snap,dest))
        self.assertEqual([p.name for p in dest.iterdir()],["controls.json"])
        self.assertEqual((dest/"controls.json").read_bytes(),prefs.read_bytes())
    def test_unreadable_metadata_still_refused(self):
        # No elevated permissions, special devices, or traversal are involved.
        f=self.f.src/A
        f.chmod(0o200)
        r=self.f.create()
        self.assertNotEqual(r.returncode,0,r)
        self.assertEqual(self.f.targets(),set())
    def test_no_overwrite_restore(self):
        snap=self.ok(self.f.create())["snapshot"]
        dest=self.f.dst/"already-there"
        dest.mkdir(mode=0o700)
        (dest/"sentinel").write_bytes(b"keep")
        r=self.f.restore(snap,dest)
        self.assertEqual(r.returncode,1,r)
        self.assertEqual((dest/"sentinel").read_bytes(),b"keep")
        self.assertEqual([p.name for p in dest.iterdir()],["sentinel"])


def probe():
    with tempfile.TemporaryDirectory(prefix="r1-backup-probe-") as t:
        f=Fixture(Path(t))
        r=f.create("pair")
        out={"create_exit":r.returncode,"diagnostic":r.stderr.strip(),"published":len(f.targets())}
        if r.returncode==0:
            snap=json.loads(r.stdout)["snapshot"]
            v=f.verify(snap)
            d=f.dst/"restored"; rr=f.restore(snap,d)
            out.update(verify_exit=v.returncode,restore_exit=rr.returncode)
            if rr.returncode==0:
                out["restored_pair"]=[(d/x).read_text() for x in (A,B)]
        out["final_live_pair"]=[(f.src/x).read_text() for x in (A,B)]
        print(json.dumps(out,sort_keys=True))

if __name__=="__main__":
    if sys.argv[1:2]==["--inject"]:
        injected_cli()
    elif sys.argv[1:]==["--probe"]:
        probe()
    else:
        unittest.main(verbosity=2)
