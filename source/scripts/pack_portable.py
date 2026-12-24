#!/usr/bin/python3
"""Offline publisher tool. Never install the private key with the client."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/apps"))
import portable_store as store


def sign(document, key):
    with tempfile.TemporaryFile() as body:
        body.write(document)
        body.seek(0)
        fd = body.fileno()
        signature = subprocess.check_output(
            [store.OPENSSL, "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", f"/proc/self/fd/{fd}"],
            pass_fds=(fd,))
    store.require(len(signature) == 64, "Only an Ed25519 key can sign a v1 package.")
    return signature


def pack(folder, output, key, app_id, name, version, entry, icon=None, description=None):
    store.require(not key.resolve().is_relative_to(folder.resolve()), "Keep the signing key outside the application.")
    files = {}
    sender = folder.lstat()
    store.require(stat.S_ISDIR(sender.st_mode), "Input must be a real directory.")
    for path in sorted(folder.rglob("*")):
        st = path.lstat()
        if stat.S_ISDIR(st.st_mode):
            continue
        store.require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not st.st_mode & 0o6000,
                      "Only plain files are permitted.")
        with path.open("rb") as f:
            files[str(path.relative_to(folder))] = {
                "bytes": st.st_size, "sha256": hashlib.file_digest(f, "sha256").hexdigest()}
    m = dict(id=app_id, name=name, version=version, entry=entry, files=files)
    if icon is not None:
        m["icon"] = icon
    if description is not None:
        m["description"] = description
    document = store.unsigned(m)
    with (folder/entry).open("rb") as f:
        store.check_bytes(f, files[entry], True)
    signature = sign(document, key)
    with output.open("xb") as out:
        out.write(document)
        out.write(signature)
        for child in sorted(files):
            with (folder/child).open("rb") as src:
                shutil.copyfileobj(src, out, length=256 * 1024)
    return m


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--key", type=Path, required=True)
    for arg in ("app-id", "name", "version", "entry"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--icon", help="16x16 one-bit icon, 64 lowercase hex digits, row major")
    parser.add_argument("--description", help="single-line, up to 200 characters")
    options = parser.parse_args()
    pack(**vars(options))

