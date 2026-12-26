#!/usr/bin/python3 -I
"""MayOS Linux64 feature patch verifier. Read-only; never authorizes activation."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tempfile
import unicodedata

MAGIC = b"MayOS.FeaturePatch/Linux64/v1\n"
FORMAT = "MayOS.FeaturePatch/Linux64/v1"
MAX_MANIFEST = 16384
MAX_FILE = 2 * 1024 * 1024
MAX_PAYLOAD = 16 * 1024 * 1024
MAX_BUNDLE = len(MAGIC) + 4 + MAX_MANIFEST + 64 + MAX_PAYLOAD
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,6})\.(?:0|[1-9][0-9]{0,6})\.(?:0|[1-9][0-9]{0,6})(?:(?:-pre|-beta\.)(?:0|[1-9][0-9]{0,6}))?")
HEX = re.compile(r"[0-9a-f]{64}")
DER = bytes.fromhex("302a300506032b6570032100")
KNOWN_TEST = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
APP = "usr/lib/mayos/apps/"
# Exact production files installed by package-root, run as ordinary desktop users.
# In particular no package-store policy, privileged tool, binary, shell hook,
# trust key, native desktop, device-probe.so, system service or boot file.
ALLOWED = {
    APP + name + ".py": mode for mode, names in (
        (0o755, ("mayos_pdf", "mayos_clock", "mayos_paint", "mayos_player",
                 "mayos_portable", "mayos_devices")),
        (0o644, ("mayos_ui", "mayos_theme_import", "mayos_media",
                 "deb_preview", "mayos_widgets")),
    ) for name in names
}
KEY_PATH = "usr/lib/mayos/feature-patch-ed25519.der"
SYSTEM_ROOT = Path("/")
SYSTEM_UID = 0
OPENSSL = "/usr/bin/openssl"
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class Rejected(ValueError):
    """Expected verification refusal."""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def trusted_info(info, uid, *, directory=False, mode=None):
    good_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not good_type or info.st_uid != uid or info.st_mode & 0o022:
        raise Rejected("untrusted installed file or parent directory")
    if mode is not None and stat.S_IMODE(info.st_mode) != mode:
        raise Rejected("unexpected installed file mode")


def read_fd(fd, maximum, *, uid=None, mode=None):
    before = os.fstat(fd)
    if uid is not None:
        trusted_info(before, uid, mode=mode)
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= maximum:
        raise Rejected("input is not a bounded, nonempty regular file")
    data = bytearray()
    # Bound even if another process grows a mutable input during reading.
    while len(data) <= maximum:
        block = os.read(fd, min(65536, maximum + 1 - len(data)))
        if not block:
            break
        data.extend(block)
    after = os.fstat(fd)
    identity = lambda f: (f.st_dev, f.st_ino, f.st_size, f.st_mtime_ns, f.st_ctime_ns)
    if identity(before) != identity(after) or len(data) != before.st_size or len(data) > maximum:
        raise Rejected("input changed during read")
    return bytes(data)


def read_input(path, maximum, *, uid=None, mode=None):
    fd = os.open(path, READ)
    try:
        return read_fd(fd, maximum, uid=uid, mode=mode)
    finally:
        os.close(fd)


@contextmanager
def trusted_root(root, uid):
    fd = os.open(root, DIRECTORY)
    try:
        trusted_info(os.fstat(fd), uid, directory=True)
        yield fd
    finally:
        os.close(fd)


def read_installed(root_fd, path, maximum, uid, mode=None):
    """Traverse fixed, trusted directories without following links."""
    parts = path.split("/")
    if any(not part or part in (".", "..") for part in parts):
        raise Rejected("invalid installed path")
    directory = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            child = os.open(part, DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
            trusted_info(os.fstat(directory), uid, directory=True)
        fd = os.open(parts[-1], READ, dir_fd=directory)
        try:
            return read_fd(fd, maximum, uid=uid, mode=mode)
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def base_release(root_fd, uid):
    # The existing hardware preview has no signed upgrade channel. Do not
    # create another write/acceptance path for it.
    try:
        read_installed(root_fd, "etc/mayos/edition", 64, uid)
    except FileNotFoundError:
        pass
    else:
        raise Rejected("this edition does not support feature patch verification")
    raw = read_installed(root_fd, "etc/mayos-linux-release", 64, uid)
    try:
        version = raw.decode("ascii")
    except UnicodeDecodeError as error:
        raise Rejected("invalid installed MayOS release") from error
    if not version.endswith("\n") or not VERSION.fullmatch(version[:-1]):
        raise Rejected("invalid installed MayOS release")
    return version[:-1]


def validate_key(key):
    if (len(key) != 44 or not key.startswith(DER) or
            key[len(DER):] in {bytes(32), b"\xff" * 32, KNOWN_TEST}):
        raise Rejected("missing or invalid independent feature-patch Ed25519 key")
    return key


def check_signature(raw, signature, key):
    validate_key(key)
    if len(signature) != 64:
        raise Rejected("invalid Ed25519 signature length")
    # The external verifier receives only snapshots of bounded input bytes.
    # This private scratch never contains installed/root files or a private key.
    with tempfile.TemporaryDirectory(prefix="mayos-patch-verify-", dir="/tmp") as tmp:
        directory = Path(tmp)
        for name, value in (("manifest", raw), ("signature", signature), ("public.der", key)):
            (directory / name).write_bytes(value)
        result = subprocess.run(
            [OPENSSL, "pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER",
             "-inkey", str(directory / "public.der"), "-in", str(directory / "manifest"),
             "-sigfile", str(directory / "signature")],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, timeout=10,
        )
    if result.returncode:
        raise Rejected("feature patch signature not accepted by trusted key")


def is_hex(value):
    return isinstance(value, str) and bool(HEX.fullmatch(value))


def manifest(raw):
    if not 0 < len(raw) <= MAX_MANIFEST:
        raise Rejected("manifest size")
    try:
        value = json.loads(raw.decode("ascii"))
        if canonical(value) != raw:
            raise ValueError("not canonical")
    except (ValueError, UnicodeError, RecursionError) as error:
        raise Rejected("manifest is not canonical ASCII JSON") from error
    if not isinstance(value, dict) or set(value) != {
        "format", "architecture", "edition", "base_version", "from_revision",
        "to_revision", "changelog", "files",
    }:
        raise Rejected("invalid manifest fields")
    # Preserve the exact v1 acceptance conditions. Report the first mismatch
    # without including any manifest value in stderr.
    if value["format"] != FORMAT:
        raise Rejected("unsupported feature-patch format")
    if value["architecture"] != "x86_64":
        raise Rejected("unsupported feature-patch architecture")
    if value["edition"] != "standard":
        raise Rejected("unsupported feature-patch edition")
    version = value["base_version"]
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise Rejected("invalid base version")
    before, after = value["from_revision"], value["to_revision"]
    if (type(before) is not int or type(after) is not int or
            not 0 <= before < after <= 1_000_000):
        raise Rejected("invalid increasing feature revisions")
    note = value["changelog"]
    if (not isinstance(note, str) or not 1 <= len(note) <= 256 or
            any(unicodedata.category(c).startswith("C") for c in note)):
        raise Rejected("invalid changelog")
    files = value["files"]
    if not isinstance(files, list) or not 1 <= len(files) <= len(ALLOWED):
        raise Rejected("invalid file list")
    paths, total = [], 0
    for entry in files:
        if not isinstance(entry, dict) or set(entry) != {"path", "old_sha256", "new_sha256", "size"}:
            raise Rejected("invalid file entry")
        path = entry["path"]
        if not isinstance(path, str) or path not in ALLOWED:
            raise Rejected("path outside feature-patch application allowlist")
        if (not is_hex(entry["old_sha256"]) or not is_hex(entry["new_sha256"]) or
                entry["old_sha256"] == entry["new_sha256"]):
            raise Rejected("invalid before/after file digest")
        size = entry["size"]
        if type(size) is not int or not 0 < size <= MAX_FILE:
            raise Rejected("invalid file size")
        paths.append(path)
        total += size
    if paths != sorted(set(paths)) or total > MAX_PAYLOAD:
        raise Rejected("duplicate, unsorted or oversized file list")
    return value


def split_bundle(bundle):
    if not bundle.startswith(MAGIC) or not len(MAGIC) + 4 + 64 < len(bundle) <= MAX_BUNDLE:
        raise Rejected("invalid feature-patch container")
    header = len(MAGIC) + 4
    length = struct.unpack(">I", bundle[len(MAGIC):header])[0]
    if not 0 < length <= MAX_MANIFEST or header + length + 64 >= len(bundle):
        raise Rejected("invalid manifest length")
    end = header + length
    return bundle[header:end], bundle[end:end+64], bundle[end+64:]


def verified_payload(value, payload):
    if sum(entry["size"] for entry in value["files"]) != len(payload):
        raise Rejected("payload length or trailing bytes mismatch")
    offset = 0
    for entry in value["files"]:
        end = offset + entry["size"]
        if sha(payload[offset:end]) != entry["new_sha256"]:
            raise Rejected("candidate payload digest mismatch")
        offset = end


def _authenticated_content(bundle, root_fd, uid, machine):
    """Common signed-container checks; not an install decision."""
    if machine != "x86_64":
        raise Rejected("unsupported host architecture")
    current = base_release(root_fd, uid)
    try:
        key = read_installed(root_fd, KEY_PATH, 44, uid, 0o644)
    except FileNotFoundError as error:
        raise Rejected("feature-patch trust key is not provisioned") from error
    raw, signature, payload = split_bundle(bundle)
    check_signature(raw, signature, key)
    value = manifest(raw)
    if value["base_version"] != current:
        raise Rejected("feature patch targets a different system release")
    verified_payload(value, payload)
    return raw, value, len(payload)


def verify(bundle, root_fd, uid, machine):
    raw, value, payload_size = _authenticated_content(bundle, root_fd, uid, machine)
    current = value["base_version"]
    for entry in value["files"]:
        path = entry["path"]
        old = read_installed(root_fd, path, MAX_FILE, uid, ALLOWED[path])
        if sha(old) != entry["old_sha256"]:
            raise Rejected("installed application digest does not match patch base")
    # Revisions are signed claims, not a trusted high-water mark. No live
    # generation ledger exists yet. Never turn this report into install permission.
    return {"schema_version": 1, "status": "verified-only", "activation_allowed": False,
            "revision_checked_against_ledger": False, "manifest_sha256": sha(raw),
            "base_version": current, "from_revision": value["from_revision"],
            "to_revision": value["to_revision"], "changelog": value["changelog"],
            "files": [row["path"] for row in value["files"]],
            "payload_bytes": payload_size}


def compare(bundle, root_fd, uid, machine):
    """Observe fixed installed paths only, never generations, running processes, or writes."""
    raw, value, _ = _authenticated_content(bundle, root_fd, uid, machine)
    rows = []
    for entry in value["files"]:
        path = entry["path"]  # Already validated against the fixed system allowlist.
        try:
            digest = sha(read_installed(root_fd, path, MAX_FILE, uid, ALLOWED[path]))
        except FileNotFoundError:
            state = "missing"
        except (Rejected, OSError):
            # Do not follow a link, read an unsafe object, or claim its bytes match.
            state = "unavailable"
        else:
            state = ("target" if digest == entry["new_sha256"] else
                     "base" if digest == entry["old_sha256"] else "different")
        rows.append({"path": path, "state": state})
    return {"schema_version": 1, "status": "compared-only", "activation_allowed": False,
            "revision_checked_against_ledger": False, "running_state_checked": False,
            "manifest_sha256": sha(raw), "base_version": value["base_version"], "files": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    command = commands.add_parser("verify", help="verify a locally supplied signed patch; never install")
    command.add_argument("patch", type=Path)
    comparison = commands.add_parser("compare", help="compare signed target and base bytes with local files; no activation")
    comparison.add_argument("patch", type=Path)
    args = parser.parse_args()
    try:
        try:
            bundle = read_input(args.patch, MAX_BUNDLE)
        except FileNotFoundError as error:
            raise Rejected("selected feature patch file not found") from error
        with trusted_root(SYSTEM_ROOT, SYSTEM_UID) as root_fd:
            operation = verify if args.action == "verify" else compare
            result = operation(bundle, root_fd, SYSTEM_UID, os.uname().machine)
    except (OSError, Rejected, subprocess.SubprocessError) as error:
        parser.exit(1, f"MayOS feature patch rejected: {error}\n")
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()
