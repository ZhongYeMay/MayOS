#!/usr/bin/env python3
"""Check exact QA13 diagnostic-only instrumented source, NEVER release. No image construction."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys

COUNT = 669
SIZE = 5252624
LOCK = "qa/w2k-native/source-lock.tsv"
ROW_RE = re.compile(r"(0644|0755)\t([0-9a-f]{64})\t([0-9]+)\t(source/[^\t\r\n]+)\n")
OMIT = {
    "assets/easter-cat.jpg", "assets/easter-tenshi.png",
    "docs/context-menu.png", "docs/dark-settings.png", "docs/desktop.png",
    "docs/dual-boot-desktop.png", "docs/dual-boot-linux-selected.png",
    "docs/dual-boot-linux.png", "docs/dual-boot-menu.png", "docs/easter-egg.png",
    "docs/editor.png", "docs/files.png", "docs/terminal.png",
}
INSTALLER_ICONS = {"account", "appearance", "disk", "display", "keyboard",
                   "network", "privacy", "region", "warning"}

def fail(reason):
    raise ValueError(reason)

def verified_relative(relative):
    p = PurePosixPath(relative)
    if (p.is_absolute() or p.as_posix() != relative or any(x in (".", "..", ".git") for x in p.parts)
            or not relative.startswith("source/") or not relative[7:] or "\\" in relative
            or any(ord(c) < 32 for c in relative)):
        fail("invalid relative source path")
    if relative[7:] in OMIT:
        fail("excluded artwork or documentation image in manifest")
    return relative

def parse_lock(raw, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or hashlib.sha256(raw).hexdigest() != digest:
        fail("source manifest digest mismatch")
    records = {}
    previous = ""
    for row in raw.decode("utf-8", errors="strict").splitlines(keepends=True):
        match = ROW_RE.fullmatch(row)
        if match is None:
            fail("malformed manifest row")
        mode, sha, size, relative = match.groups()
        relative = verified_relative(relative)
        if previous >= relative:
            fail("unordered or duplicate manifest row")
        previous = relative
        records[relative] = (int(mode, 8), sha, int(size))
    if len(records) != COUNT or sum(r[2] for r in records.values()) != SIZE:
        fail("wrong exact source count or size")
    for name in INSTALLER_ICONS:
        if f"source/assets/installer/{name}.png" not in records:
            fail("missing authorized native installer icon")
    factory = records.get("source/assets/themes/mayos-factory-4k.png")
    if factory != (0o644, "149f9189cedb3ab8464f9121e5d9db65b2f21885b73f4d9e947ddd5e77ea119d", 49326):
        fail("wrong native factory asset")
    return records

def match(records, observed):
    if records.keys() != observed.keys():
        fail("missing or extra object in production source tree")
    for name, wanted in records.items():
        if observed[name] != wanted:
            fail("checkout mode, size or digest mismatch for " + name)

def examine(workspace, expected):
    top = workspace / "source"
    if not stat.S_ISDIR(top.lstat().st_mode):
        fail("source checkout is not a real directory")
    observed = {}
    for dirpath, dirnames, filenames in os.walk(top, followlinks=False, onerror=lambda e: fail(str(e))):
        root = Path(dirpath)
        for n in dirnames:
            if not stat.S_ISDIR((root / n).lstat().st_mode):
                fail("non-directory child in checked source tree")
            verified_relative((root / n).relative_to(workspace).as_posix())
        for n in filenames:
            f = root / n
            key = verified_relative(f.relative_to(workspace).as_posix())
            if key not in expected:
                fail("extra object in checked source tree")
            fd = os.open(f, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            with os.fdopen(fd, "rb") as inp:
                st = os.fstat(inp.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_size != expected[key][2]:
                    fail("wrong object type or byte count for " + key)
                mode = 0o755 if st.st_mode & 0o111 else 0o644
                digest = hashlib.file_digest(inp, "sha256").hexdigest()
            observed[key] = (mode, digest, st.st_size)
    match(expected, observed)

def main(args):
    if len(args) != 2:
        fail("usage: verify-source.py CHECKOUT EXPECTED_LOCK_SHA256")
    workspace = Path(args[0]).resolve(strict=True)
    lock = workspace / LOCK
    if lock.resolve(strict=True) != lock or not stat.S_ISREG(lock.lstat().st_mode):
        fail("source lock is not an owned regular path in the checkout")
    if lock.stat().st_size > 256_000:
        fail("invalid source lock size")
    records = parse_lock(lock.read_bytes(), args[1])
    examine(workspace, records)
    print(f"Verified {COUNT} scoped MayOS QA source paths and {SIZE} exact bytes")

if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as exc:
        print("Source manifest rejected: " + str(exc), file=sys.stderr)
        sys.exit(2)
