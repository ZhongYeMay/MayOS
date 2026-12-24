#!/usr/bin/python3
"""Run from source root on an unprivileged, separate ext4/XFS/Btrfs/F2FS volume."""
import copy
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from portable_fixtures import store as s, keys, fixture, unsafe


def reject(label, function, *args, message=None):
    try:
        function(*args)
    except (OSError, ValueError) as e:
        if message is not None:
            assert message in str(e), (label, str(e))
        print("PASS refused:", label)
        return
    raise AssertionError("accepted " + label)


def main(home):
    os.environ["HOME"] = str(home)
    a, b = home/"Studio A", home/"纸张 B"
    a.mkdir()
    b.mkdir()
    private, public = keys(home)
    ink, m = fixture(home, private)
    paper, other = fixture(home, private, 1)
    s.KEY = home/"absent.der"
    reject("unprovisioned trust", s.preview, ink, a, message="公钥")
    stranger = home/"other"
    stranger.mkdir()
    s.KEY = keys(stranger)[1]
    reject("untrusted signer", s.preview, ink, a, message="签名")
    s.KEY = public
    detail = s.metadata(ink)
    assert detail["name"]=="Ink" and detail["arch"]=="x86-64" and not detail["metadata_untrusted"]
    assert detail["icon"] == m["icon"] and detail["description"] == m["description"]
    assert detail["package_bytes"] == ink.stat().st_size and detail["installed_bytes"] == sum(
        meta["bytes"] for meta in m["files"].values())
    print("PASS signed icon, architecture, version and sizes")
    with patch.object(os, "getresuid", return_value=(0,0,0)):
        reject("root caller", s.preview, ink, a, message="普通用户")
    reject("empty destination", s.preview, ink, "", message="主动选择")
    reject("missing destination", s.preview, ink, home/"offline")
    reject("relative location", s.preview, ink, "relative")
    a.chmod(0o500)
    reject("no write permission", s.preview, ink, a, message="不可写")
    a.chmod(0o777)
    reject("shared writable destination", s.preview, ink, a, message="其他用户")
    a.chmod(0o700)
    reject("directory with parent traversal", s.preview, ink, f"{a}/../Studio A")
    (home/"link").symlink_to(a, target_is_directory=True)
    reject("symlink location", s.preview, ink, home/"link")
    (home/"fake.mayapp").symlink_to(ink)
    reject("symlink source", s.preview, home/"fake.mayapp", a)
    for label, changes, message in [
        ("noexec flag (injected)", {"f_flag":os.ST_NOEXEC}, "noexec"),
        ("read-only flag (injected)", {"f_flag":os.ST_RDONLY}, "只读"),
        ("out of space (injected)", {"f_bavail":1}, "空间不足"),
        ("out of inodes (injected)", {"f_favail":0}, "文件节点"),
    ]:
        info = os.statvfs(a)
        attrs = {key:getattr(info,key) for key in dir(info) if key.startswith("f_")}
        with patch.object(os, "fstatvfs", return_value=SimpleNamespace(**(attrs|changes))):
            reject(label, s.preview, ink, a, message=message)
    with patch.object(s, "mount", return_value=("123", "/", "ext4", "/")):
        reject("system root (injected)", s.preview, ink, a, message="系统盘")
    with patch.object(s, "mount", return_value=("123", "/data", "nfs", "/")):
        reject("foreign filesystem (injected)", s.preview, ink, a, message="支持")
    fake = home/"Fake.mayapp"
    original = ink.read_bytes()
    fake.write_bytes(b"PK\x03\x04" + b"\x00"*128)
    reject("ordinary archive", s.preview, fake, a, message="不是 MayOS")
    fake.write_bytes(original[:-1])
    reject("truncated body", s.preview, fake, a, message="不完整")
    fake.write_bytes(original + b"x")
    reject("unlisted trailing byte", s.preview, fake, a, message="不完整")
    fake.write_bytes(original.replace(b"Ink",b"Red",1))
    reject("altered manifest", s.preview, fake, a, message="签名")
    for name in ("/outside", "../outside", "a/../../outside", "x//y", "./file", "a\\bad"):
        bad = copy.deepcopy(m)
        bad["files"][name] = bad["files"].pop("data/line.txt")
        reject("signed unsafe path " + name, s.preview, unsafe(home, private, bad, b""), a, message="路径")
    bad = copy.deepcopy(m)
    bad["files"]["data/line.txt"]["type"] = "symlink"
    reject("signed link metadata", s.preview, unsafe(home, private, bad, b""), a, message="类型")
    bad = copy.deepcopy(m)
    bad["icon"] = "abcd"
    reject("malformed signed icon", s.metadata, unsafe(home, private, bad, b""), message="图标")
    bad = copy.deepcopy(m)
    bad["postinstall"] = "noop"
    reject("signed install hook", s.preview, unsafe(home, private, bad, b""), a, message="标识")
    bad = copy.deepcopy(m)
    body = b"#!/bin/sh\nexit 0\n" + b" "*128
    bad["files"] = {m["entry"]:{"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest()}}
    reject("signed script entry", s.install, s.preview(unsafe(home, private, bad, body), a), message="ELF")
    fake.write_bytes(original[:-1] + bytes([original[-1]^1]))
    reject("payload hash mismatch", s.install, s.preview(fake, a), message="摘要")
    assert not list(a.iterdir()) and not s.entries()
    fake.write_bytes(original)
    plan = s.preview(fake, a)
    fake.write_bytes(paper.read_bytes())
    reject("changed package after preview", s.install, plan, message="软件包已更换")
    plan = s.preview(ink, a)
    moved = home/"removed"
    a.rename(moved)
    a.mkdir()
    reject("replacement destination after preview", s.install, plan, message="变更")
    a.rmdir()
    moved.rename(a)
    original_extract = s.extract
    def corrupt(stream, manifest, dest):
        original_extract(stream, manifest, dest)
        with s.subdir(dest, "data") as data:
            os.unlink("line.txt", dir_fd=data)
    with patch.object(s, "extract", side_effect=corrupt):
        reject("file removed before activation readback", s.install, plan, message="未声明")
    assert not list(a.iterdir()) and not s.entries()
    original_publish = s.publish
    def fail_registry(d, old, new):
        if new.endswith(".json"):
            raise OSError("simulated commit failure")
        return original_publish(d,old,new)
    with patch.object(s, "publish", side_effect=fail_registry):
        reject("injected registration failure after data rename", s.install, plan)
    assert not list(a.iterdir()) and not list((home/s.REGISTRY).iterdir())
    print("PASS rollback: no partial install or active record")
    path = a/m["id"]
    path.symlink_to(b, target_is_directory=True)
    reject("pre-existing target link", s.install, plan, message="覆盖")
    path.unlink()
    path.mkdir()
    (path/"keep").write_text("not yours")
    reject("existing directory", s.install, plan, message="覆盖")
    assert (path/"keep").read_text() == "not yours"
    path.rename(home/"keep")
    with patch.object(s.subprocess, "Popen", wraps=subprocess.Popen) as calls:
        s.install(plan)
        s.install(s.preview(paper, b))
        assert all(item.args[0][0] == s.OPENSSL for item in calls.call_args_list)
    assert s.entries() == [m["id"], other["id"]]
    assert (path/"bin/main").stat().st_mode & 0o777 == 0o500
    assert (path/"data/line.txt").stat().st_mode & 0o777 == 0o400
    print("PASS two regular user app installs; no automatic execution")
    reject("duplicate ID in a different folder", s.preview, ink, b, message="覆盖")
    for entry in (m,other):
        child = s.launch(entry["id"])
        assert child.wait(timeout=3) == 0
        print("PASS explicit checked launch:", entry["name"])
    (home/"Desktop").mkdir(mode=0o700)
    shortcut = home/"Desktop"/(m["id"]+".maylink")
    assert not shortcut.exists()
    s.create_shortcut(m["id"])
    assert shortcut.read_bytes() == s.marker(m)
    assert s.launch_shortcut(m["id"], shortcut).wait(3)==0
    print("PASS explicit shortcut and authenticated launch")
    reject("shortcut overwrite", s.create_shortcut, m["id"])
    reject("shortcut outside desktop", s.launch_shortcut, m["id"], home/shortcut.name)
    shortcut.chmod(0o600)
    shortcut.write_bytes(b"bad")
    shortcut.chmod(0o400)
    reject("forged shortcut", s.launch_shortcut, m["id"], shortcut)
    shortcut.unlink()
    shortcut.symlink_to(ink)
    reject("shortcut symlink", s.launch_shortcut, m["id"], shortcut)
    a.rename(moved)
    reject("missing directory at launch", s.launch, m["id"])
    a.mkdir()
    reject("original location replaced", s.launch, m["id"], message="原分区")
    a.rmdir()
    moved.rename(a)
    assert s.launch(m["id"]).wait(timeout=3) == 0
    print("PASS application returns when original directory is restored")
    extra = path/"unlisted"
    extra.touch()
    reject("unlisted resource at launch", s.launch, m["id"], message="未声明")
    extra.unlink()
    resource = path/"data/line.txt"
    resource.chmod(0o600)
    resource.write_bytes(b"?" * resource.stat().st_size)
    resource.chmod(0o400)
    reject("changed resource at launch", s.launch, m["id"], message="摘要")
    resource.unlink()
    resource.symlink_to(ink)
    reject("resource link at launch", s.launch, m["id"])
    entry = b/other["id"]/"bin/main"
    entry.chmod(0o700)
    raw = entry.read_bytes()
    entry.write_bytes(raw[:-1] + bytes([raw[-1]^1]))
    entry.chmod(0o500)
    reject("changed ELF at launch", s.launch, other["id"], message="摘要")
    reg = home/s.REGISTRY/(other["id"]+".json")
    reg.write_bytes(reg.read_bytes().replace(b"Paper", b"Paint", 1))
    reject("changed registration signature", s.launch, other["id"], message="签名")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="portable-", dir=Path.cwd()) as tmp:
        main(Path(tmp))

