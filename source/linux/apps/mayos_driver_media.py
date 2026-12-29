"""On-demand, offline *inspection* of an explicitly selected regular .iso file.

Distribution profiles may provision a dedicated Ed25519 verification key AND
base id. Verification alone never mounts the image or authorizes writes.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
from contextlib import ExitStack

from mayos_native_drivers import _F, _id, _regular, paired_r1, _R1_IMAGE

_MAX = 2 << 30
_HP5_SHA = "8c816c28dfc98a3de7392e653907493a9168cc334be438d35398e8aea026ebe4"
_HP5_SIZE = 322895872
_KEY = "/usr/share/mayos/native-driver-ed25519.der"
_BASE_ID = "/usr/share/mayos/native-driver-base.id"
_DER_PREFIX = bytes.fromhex("302a300506032b6570032100")
_TEST_KEY = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
_MANIFEST = "MayOS/driver-media/1"
_GUARD = "本次仅核对文件，不安装、不加载模块，也不判定设备能工作。"


class Refused(ValueError):
    pass


def _hp5():
    try:
        u = os.uname()
        if (u.machine, u.release) != ("x86_64", "6.12.121+deb13-amd64"):
            return False
        for path, expected in (("edition", b"hardware-v1\n"), ("hardware-preview", b"5\n"), ("driver-base", b"1\n")):
            if _regular("/etc/mayos/" + path, limit=len(expected), content=True) != expected:
                return False
        # If even one R1 marker exists, never classify a mixed profile as HP5.
        from mayos_native_drivers import _parent
        for path in (Path("/etc/mayos/r1-firmware-base"), Path("/etc/mayos/r1-origin-root-sha256"),
                     Path("/usr/share/mayos/r1-firmware-disc.json")):
            parent = _parent(path)
            try:
                try:
                    os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    return False
            finally:
                os.close(parent)
        plan = json.loads(_regular("/usr/share/mayos/driver-disc.json", limit=8 << 20, content=True))
        index = plan["index"]
        return (plan["iso_bytes"] == _HP5_SIZE and plan["iso_sha256"] == _HP5_SHA and
                (index["format"], index["arch"], index["kernel"], index["edition"]) ==
                (1, u.machine, u.release, "hardware-v1"))
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return False


def _sidecar(path, limit):
    with os.fdopen(os.open(path, _F), "rb") as inp:
        first = os.fstat(inp.fileno())
        if not stat.S_ISREG(first.st_mode) or not 0 < first.st_size <= limit:
            raise Refused
        raw = inp.read(limit + 1)
        if len(raw) != first.st_size or _id(first) != _id(os.fstat(inp.fileno())):
            raise Refused
        return raw


def _verify_signature(raw, signature, key):
    if (len(signature) != 64 or len(key) != 44 or key[:12] != _DER_PREFIX or
            key[12:] in (bytes(32), _TEST_KEY)):
        raise Refused
    # Pass only already-bounded public verification material. No shell, private
    # keys, writable media handle, environment loader variables or media hooks.
    with ExitStack() as stack:
        def memory(name, data):
            fd = os.memfd_create(name, os.MFD_CLOEXEC)
            stack.callback(os.close, fd)
            if os.write(fd, data) != len(data):
                raise Refused
            os.lseek(fd, 0, os.SEEK_SET)
            return fd
        a, b, c = memory("manifest", raw), memory("signature", signature), memory("public", key)
        names = [f"/proc/self/fd/{fd}" for fd in (a, b, c)]
        cmd = ["/usr/bin/openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-keyform",
               "DER", "-in", names[0], "-sigfile", names[1], "-inkey", names[2]]
        result = subprocess.run(cmd, pass_fds=(a, b, c), env={"LC_ALL": "C", "OPENSSL_CONF": "/dev/null"},
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=5, check=False)
        if result.returncode != 0:
            raise Refused


def _manifest(path, length):
    base = _regular(_BASE_ID, limit=65, content=True)
    if not re.fullmatch(b"[0-9a-f]{64}\n", base):
        raise Refused
    key = _regular(_KEY, limit=44, content=True)
    raw = _sidecar(str(path) + ".manifest.json", 4096)
    sig = _sidecar(str(path) + ".manifest.sig", 64)
    _verify_signature(raw, sig, key)
    obj = json.loads(raw)
    wanted = {"format", "base_id", "machine", "kernel", "bytes", "sha256", "content"}
    # A single canonical representation rules out duplicate fields and trailing data.
    canonical = (json.dumps(obj, ensure_ascii=True, separators=(",", ":"), sort_keys=True) + "\n").encode("ascii")
    u = os.uname()
    if (not isinstance(obj, dict) or set(obj) != wanted or canonical != raw or
            obj["format"] != _MANIFEST or obj["base_id"] != base[:-1].decode() or
            obj["machine"] != u.machine or obj["machine"] != "x86_64" or obj["kernel"] != u.release or
            obj["content"] not in ("firmware", "modules", "mixed") or type(obj["bytes"]) is not int or
            obj["bytes"] != length or not re.fullmatch(r"[0-9a-f]{64}", obj["sha256"])):
        raise Refused
    return obj["sha256"]


def inspect_iso(value, cancelled):
    try:
        path = Path(value)
        if path.suffix.lower() != ".iso":
            raise Refused
        with os.fdopen(os.open(path, _F), "rb") as inp:
            start = os.fstat(inp.fileno())
            length = start.st_size
            if not stat.S_ISREG(start.st_mode) or not 0 < length <= _MAX or length % 2048:
                raise Refused
            # If EITHER companion is present, verification is mandatory; never
            # downgrade a malformed signed set to legacy hash-only verification.
            companions = any(os.path.lexists(str(path) + ext) for ext in (".manifest.json", ".manifest.sig"))
            if companions:
                sha = _manifest(path, length)
                msg = "发行者签名、目标基盘/架构/运行内核与整盘摘要均已核对。"
            elif length == 1908736 and paired_r1():
                sha, msg = _R1_IMAGE, "与本机 R1 基盘固定的 Intel 固件光盘一致（整盘摘要核验）。"
            elif length == _HP5_SIZE and _hp5():
                sha, msg = _HP5_SHA, "与本机 HP5 基盘固定的驱动光盘一致（整盘摘要核验）。"
            else:
                return "未配对：本机不认可该镜像，或缺少发行者签名及受信配置。\n" + _GUARD
            digest, left = hashlib.sha256(), length
            deadline = time.monotonic() + 180
            while left:
                if cancelled.is_set() or time.monotonic() >= deadline:
                    return "已取消或读取超时；未完成核验。"
                block = inp.read(min(1 << 20, left))
                if not block:
                    raise Refused
                digest.update(block)
                left -= len(block)
            if (inp.read(1) or _id(start) != _id(os.fstat(inp.fileno())) or
                    _id(start) != _id(path.stat(follow_symlinks=False)) or digest.hexdigest() != sha):
                raise Refused
        return msg + "\n" + _GUARD
    except (OSError, ValueError, RecursionError, TypeError, AttributeError, KeyError, subprocess.TimeoutExpired):
        return "核验未通过：文件不完整、签名或目标不匹配，或本机没有可用的核验配置。\n" + _GUARD
