"""Host-only private test: exact official source supplied separately, no execution."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/apps"))
import deb_portable as d
import deb_preview
import mayos_portable as ui
import portable_store as s


def refused(fn, text=None):
    try:
        fn()
    except (s.Problem, OSError) as e:
        if text:
            assert text in str(e), e
    else:
        raise AssertionError("unexpected allowed state")


@contextmanager
def case(parent):
    with TemporaryDirectory(dir=parent, prefix="owned-home-") as tmp:
        home = Path(tmp)
        studio, desktop, downloads = (home/n for n in ("Studio 穿", "Desktop", "Downloads"))
        for folder in (studio, desktop, downloads):
            folder.mkdir(mode=0o700)
        with patch.dict(os.environ, {"HOME": str(home)}):
            yield home, studio, desktop, downloads


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def branch_states():
    ui_cls = ui.Portable
    source = SimpleNamespace(get=lambda: "p.deb")
    for info, can in ((None, False), ({}, False), ({"deb_verified": True}, False),
                      ({"deb_installable": True}, True)):
        obj = SimpleNamespace(deb=True, source=source, info=info)
        obj.deb_installable = lambda: ui_cls.deb_installable(obj)
        assert ui_cls.accepts_location(obj) == can
    obj = SimpleNamespace(deb=False, source=SimpleNamespace(get=lambda: "m.mayapp"))
    obj.deb_installable = lambda: ui_cls.deb_installable(obj)
    assert ui_cls.accepts_location(obj)
    print("PASS GUI state method keeps unknown/read-only paths gated; known compatible media permits explicit location")


def run(qa_root, sample):
    raw = sample.read_bytes()
    assert d.accepted(raw)
    baseline_system_db = Path("/var/lib/dpkg/status")
    before = digest(baseline_system_db) if baseline_system_db.is_file() else None
    with s.directory(qa_root) as fd:
        assert s.probe(fd, str(qa_root)).fs == "ext4"
    branch_states()

    with case(qa_root) as (home, studio, desktop, downloads):
        package = downloads / "name alone is not trusted.deb"
        package.write_bytes(raw)
        corrupt = downloads / "one checksum difference.deb"
        corrupt.write_bytes(raw[:-1] + bytes((raw[-1] ^ 1,)))
        assert s.deb_install_metadata(corrupt) is None
        refused(lambda: s.preview(corrupt, studio), "只能预览")
        assert not (home / s.REGISTRY).exists()
        assert not list(studio.iterdir())
        link = downloads / "not a regular archive.deb"
        link.symlink_to(package)
        refused(lambda: s.deb_install_metadata(link), "普通文件")
        refused(lambda: s.preview(package, ""), "主动选择")
        with patch.object(d, "runtime_ok", return_value=False):
            assert not s.deb_install_metadata(package)["runtime_ok"]
            refused(lambda: s.preview(package, studio), "glibc")
        plan = s.preview(package, studio)
        saved_dir = studio.with_name("moved-owned-studio")
        studio.rename(saved_dir)
        studio.mkdir(mode=0o700)
        refused(lambda: s.install(plan), "已变更")
        assert not (home / s.REGISTRY).exists() and not list(studio.iterdir())
        plan = s.preview(package, studio)
        package.write_bytes(corrupt.read_bytes())
        refused(lambda: s.install(plan), "只能预览")
        assert not (home / s.REGISTRY).exists() and not list(studio.iterdir())
        print("PASS denied no destination, hash difference, symlink, unsupported runtime, stale directory and reselected-source change; no owned-state writes")

    for clicked_shortcut in (False, True):
        with case(qa_root) as (home, studio, desktop, downloads):
            package = downloads / "hello (verified).deb"
            package.write_bytes(raw)
            info = deb_preview.inspect(package)
            assert info["metadata_untrusted"] and not info["scripts"]
            assert s.deb_install_metadata(package)["runtime_ok"]
            (studio / "retain.txt").write_text("unrelated owned files survive\n")
            with patch.object(s.subprocess, "Popen", side_effect=AssertionError("no process execution")):
                plan = s.preview(package, studio)
                assert plan.destination.path == str(studio)
                assert not (home / s.REGISTRY).exists() and not list(desktop.iterdir())
                s.install(plan)
                location = studio / d.APP_ID
                reg = s.load(d.APP_ID)
                assert reg.kind == "deb" and reg.manifest["version"] == "2.10-5"
                assert reg.location == str(studio) and s.entries() == [d.APP_ID]
                path = s.deb_command_path(reg)
                assert Path(path) == location / "bin/hello" and ui.shlex.quote(path).startswith("'")
                assert set(p.relative_to(location).as_posix() for p in location.rglob("*")) == {
                    "bin", "bin/hello", "copyright"}
                for _, rel, size, sha in d.MEMBERS:
                    p = location / rel
                    assert p.stat().st_size == size and digest(p) == sha
                    assert stat.S_IMODE(p.stat().st_mode) == (0o500 if rel == "bin/hello" else 0o400)
                parsed = s.decode((home / s.REGISTRY / f"{d.APP_ID}.json").read_bytes())
                assert parsed["debian"] == d.PROVENANCE and "signature" not in parsed
                assert sorted(x.name for x in (home/s.REGISTRY).iterdir()) == [f"{d.APP_ID}.json"]
                assert not (home/d.APP_ID).exists()
                assert not list(desktop.iterdir())
                if clicked_shortcut:
                    s.create_shortcut(d.APP_ID)
                    shortcut = desktop / f"{d.APP_ID}.maylink"
                    assert shortcut.read_bytes() == s.marker(reg.manifest)
                    assert stat.S_IMODE(shortcut.stat().st_mode) == 0o400
                    assert s.deb_command_path(s.shortcut_registration(d.APP_ID, shortcut)) == path
                    refused(lambda: s.create_shortcut(d.APP_ID), "不会覆盖")
                else:
                    assert not list(desktop.iterdir())
                refused(lambda: s.launch(d.APP_ID), "MayOS 终端")
                refused(lambda: s.preview(package, studio), "不会覆盖")
                assert (studio / "retain.txt").read_text().startswith("unrelated")
            print(f"PASS genuine exact sample installed on real owned ext4, shortcut {'opted in' if clicked_shortcut else 'off'}, no program run")

    with case(qa_root) as (home, studio, desktop, downloads):
        package = downloads / "hello verified.deb"
        package.write_bytes(raw)
        (studio / "retain.txt").write_text("original")
        plan = s.preview(package, studio)
        orig_publish = s.publish
        def reject_registration(fd, old, new):
            if new.endswith(".json"):
                raise OSError(28, "test-only simulated registration failure")
            return orig_publish(fd, old, new)
        with patch.object(s, "publish", side_effect=reject_registration):
            refused(lambda: s.install(plan), "registration failure")
        assert set(x.name for x in studio.iterdir()) == {"retain.txt"}
        assert (studio / "retain.txt").read_text()=="original" and not list(desktop.iterdir())
        assert not list((home / s.REGISTRY).iterdir())
        print("PASS injected post-copy registry error removes tentative payload and marker with prior unrelated file intact")
    if before is not None:
        assert before == digest(baseline_system_db)
    print("PASS verified package-manager database unchanged; no generated runtime/image, external process, package execution or VM")


if __name__ == "__main__":
    assert len(sys.argv) == 3, "usage: test_deb_portable.py <owned-ext4-test-folder> <exact-debian-hello.deb>"
    root, archive = (Path(x).absolute() for x in sys.argv[1:])
    assert root.is_dir() and not root.is_symlink() and archive.is_file() and not archive.is_symlink()
    run(root, archive)
