#!/usr/bin/env python3
"""Offline feature-patch producer. Never install or download; use owner-held key offline."""
import argparse
import os
from pathlib import Path
import stat
import struct
import secrets
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux" / "installed"))
import feature_patch as fp


def build(old_root, new_root, paths, revision, changelog, to_revision=None):
    if len(paths) != len(set(paths)) or not paths or any(path not in fp.ALLOWED for path in paths):
        raise fp.Rejected("select distinct allowlisted application files")
    # Build trees may be owned by a dedicated unprivileged builder or root.
    # All traversed directories and files must share the tree-owner trust boundary.
    owner = lambda p: p.lstat().st_uid
    old_uid, new_uid = owner(old_root), owner(new_root)
    with fp.trusted_root(old_root, old_uid) as old_fd, fp.trusted_root(new_root, new_uid) as new_fd:
        base = fp.base_release(old_fd, old_uid)
        if fp.base_release(new_fd, new_uid) != base:
            raise fp.Rejected("feature patches cannot switch system releases")
        entries, payloads = [], []
        total = 0
        for path in sorted(paths):
            old = fp.read_installed(old_fd, path, fp.MAX_FILE, old_uid, fp.ALLOWED[path])
            new = fp.read_installed(new_fd, path, fp.MAX_FILE, new_uid, fp.ALLOWED[path])
            total += len(new)
            if total > fp.MAX_PAYLOAD:
                raise fp.Rejected("payload exceeds limit")
            entries.append({"path": path, "old_sha256": fp.sha(old), "new_sha256": fp.sha(new),
                            "size": len(new)})
            payloads.append(new)
        raw = fp.canonical({"format": fp.FORMAT, "architecture": "x86_64",
                            "edition": "standard", "base_version": base, "from_revision": revision,
                            "to_revision": revision + 1 if to_revision is None else to_revision,
                            "changelog": changelog, "files": entries})
        value = fp.manifest(raw)
        payload = b"".join(payloads)
        fp.verified_payload(value, payload)
        return raw, payload


def sign(raw, key_path, public):
    fp.validate_key(public)
    # Pin the opened owner-only key. OpenSSL reads that descriptor, never a copy
    # of the private key, and the signed patch contains only detached signature.
    fd = os.open(key_path, fp.READ)
    try:
        before = os.fstat(fd)
        fp.trusted_info(before, os.getuid())
        if not 0 < before.st_size <= 8192 or stat.S_IMODE(before.st_mode) not in (0o400, 0o600):
            raise fp.Rejected("private key must be bounded and mode 0400 or 0600")
        inherited = "/proc/self/fd/" + str(fd)
        with tempfile.TemporaryDirectory(prefix="mayos-feature-sign-", dir="/tmp") as tmp:
            data = Path(tmp) / "manifest"
            data.write_bytes(raw)
            def tool(*args):
                return subprocess.run([fp.OPENSSL, *args], stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
                                      env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, check=True,
                                      pass_fds=(fd,)).stdout
            derived = tool("pkey", "-in", inherited, "-pubout", "-outform", "DER")
            if derived != public:
                raise fp.Rejected("private signing key does not match the independent feature-patch key")
            signature = tool("pkeyutl", "-sign", "-rawin", "-inkey", inherited, "-in", str(data))
        after = os.fstat(fd)
        identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        if identity(before) != identity(after):
            raise fp.Rejected("signing key changed during operation")
    finally:
        os.close(fd)
    fp.check_signature(raw, signature, public)
    return signature


def produce(args):
    # Deliberately require explicit independent key paths. No key generation here.
    raw, payload = build(args.old_root, args.new_root, args.files, args.from_revision, args.changelog, args.to_revision)
    public = fp.read_input(args.trusted_public_key, 44)
    signature = sign(raw, args.private_key, public)
    bundle = fp.MAGIC + struct.pack(">I", len(raw)) + raw + signature + payload
    check_raw, check_sig, check_payload = fp.split_bundle(bundle)
    fp.check_signature(check_raw, check_sig, public)
    fp.verified_payload(fp.manifest(check_raw), check_payload)
    if args.output.suffix != ".maypatch":
        raise fp.Rejected("output must end in .maypatch")
    # Publish a completed standalone bundle once. Work relative to the pinned
    # owner-controlled output directory; no overwritten or partial destination.
    parent = os.open(args.output.parent, fp.DIRECTORY)
    try:
        fp.trusted_info(os.fstat(parent), os.getuid(), directory=True)
        staged = ".mayos-feature-" + secrets.token_hex(16)
        fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC,
                     0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(bundle)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(staged, args.output.name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
            os.fsync(parent)
        finally:
            os.unlink(staged, dir_fd=parent)
            os.fsync(parent)
    finally:
        os.close(parent)
    return len(bundle), fp.sha(bundle)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old-root", "new-root", "private-key", "trusted-public-key", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--file", dest="files", action="append", required=True,
                        help="exact allowlisted application file path, relative to system root")
    parser.add_argument("--from-revision", type=int, required=True)
    parser.add_argument("--to-revision", type=int, help="higher revision; default from + 1 (skip used numbers after rollback)")
    parser.add_argument("--changelog", required=True)
    args = parser.parse_args()
    try:
        size, digest = produce(args)
    except (OSError, fp.Rejected, subprocess.SubprocessError) as error:
        parser.exit(1, f"MayOS offline feature packaging failed: {error}\n")
    print(f"Signed feature patch: {size} bytes, SHA256 {digest}")
    print("Verification only; no installer or activation authorization.")


if __name__ == "__main__":
    main()
