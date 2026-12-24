#!/usr/bin/env python3
"""Build a PRIVATE Preview 5 Wi-Fi candidate from the pinned, unbooted Build3.

No host mounts, sudo, release uploads, real disks, user installations or
external payloads. The sole guest change is the locally built installed shell.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from linux_driver_pair import (ABI, APP, DRIVERS, LOCK, ROOT, batch, debugfs, digest,
                               extract, free_in_root, hash_file, pristine, read, require,
                               run, verify_hardware_desktop)
from linux_wifi_catalog import ALIAS_SHA, LOCK_SHA, MODULES, PAGE, catalog

BASE = "f59ff96c4fa742a382d69b326ecbee09a7316cc81e9dd1c4088fb32cb829c61f"
BASE_ROOT = "5dfbc754d9ead1a0755a260b340cb7cdf0122a83f95cec884395a3ef1457bdec"
BASE_DESKTOP = "6276da3977d52138a8b25e51095cfa493bcd81521f37181f445389f79e7ea02f"
DESKTOP = "/usr/bin/mayos-desktop"
ALIAS = "/usr/lib/" + MODULES + "modules.alias"
NAME = "MayOS-Linux64-Hardware-Preview-5-WiFi-Build4-Private.iso"


def audit(image, shell):
    for name, local in [("/usr/sbin/mayos-driver-disc", "driver_disc.py"),
                        ("/usr/sbin/mayos-wifi", "wifi.py"),
                        ("/etc/sudoers.d/mayos-driver-disc", "driver-disc.sudoers"),
                        ("/etc/sudoers.d/mayos-wifi", "wifi.sudoers")]:
        require(read(image, name) == (APP / local).read_bytes(), "unexpected change: " + name)
    for key, value in [("edition", b"hardware-v1\n"), ("driver-base", b"1\n"),
                       ("hardware-preview", b"5\n")]:
        require(read(image, "/etc/mayos/" + key) == value, "wrong base marker")
    require(digest(read(image, LOCK)) == LOCK_SHA and digest(read(image, ALIAS)) == ALIAS_SHA,
            "incompatible module metadata")
    require(not read(image, "/etc/machine-id"), "must use an unbooted base")
    for folder in ("/usr/lib/mayos-drivers", "/etc/NetworkManager/system-connections",
                   "/usr/lib/NetworkManager/system-connections"):
        rows = debugfs(image, "ls -p " + folder).strip().splitlines()
        require(len(rows) == 2 and all(re.fullmatch(rb"/[0-9]+/04[0-7]{4}/0/0/\.{1,2}//", line)
                                       for line in rows), "expected bare driver and profile directories")
    info = debugfs(image, "stat " + DESKTOP)
    require(re.search(rb"Type:\s+regular\s+Mode:\s+0755\s", info) and
            re.search(rb"User:\s+0\s+Group:\s+0\s", info) and
            re.search(rb"Links:\s+1\s", info) and digest(read(image, DESKTOP)) == shell,
            "bad desktop payload or permissions")
    spare = free_in_root(image)
    require(spare > 540 * 1024**2, "driver install headroom missing")
    return spare


def build(base, disc, dest, cache=None):
    require(os.geteuid() != 0 and not os.path.lexists(dest), "use a normal user and a fresh destination")
    pristine(base, BASE)
    pristine(disc, DRIVERS)
    app = ROOT / "build/linux/mayos-desktop-installed"
    data = app.read_bytes()
    verify_hardware_desktop(data)
    require(all(s in data for s in (b"/usr/sbin/mayos-driver-disc\0", PAGE.encode(),
            b"wififix", ABI.encode(), DRIVERS.encode())) and
            not any(s in data for s in (b"MAYOS_DISC_FIXTURE", b"MAYOS_ASSIST_FIXTURE",
                                         b"__wrap_execv")), "not the production Wi-Fi shell")
    with tempfile.TemporaryDirectory(prefix=".wifi-image-", dir=dest.parent) as td:
        work = Path(td)
        out = work / "verified"
        out.mkdir()
        image = work / "root.img"
        squash = work / "system.squashfs"
        if cache:
            pristine(cache, BASE_ROOT)
            run("cp", "--sparse=always", "--reflink=auto", "--", cache, image)
        else:
            extract(base, "/system.squashfs", squash)
            run("unsquashfs", "-processors", "2", "-no-progress", "-d", work, squash, "root.img")
            squash.unlink()
        pristine(image, BASE_ROOT)
        image.chmod(0o600)
        audit(image, BASE_DESKTOP)
        (work / "aliases").write_bytes(read(image, ALIAS))
        (work / "lock").write_bytes(read(image, LOCK))
        require((APP / "hardware/wifi_catalog.h").read_text() ==
                catalog(work / "aliases", work / "lock", disc), "bundled catalog is stale")
        (work / "desktop").write_bytes(data)
        batch(image, ["rm " + DESKTOP, "write desktop " + DESKTOP,
                      "sif " + DESKTOP + " mode 0100755", "sif " + DESKTOP + " uid 0",
                      "sif " + DESKTOP + " gid 0"], write=True, cwd=work)
        run("e2fsck", "-fn", image)
        spare = audit(image, digest(data))
        root_hash = hash_file(image)
        (work / "root.sha256").write_text(root_hash + "\n")
        run("mksquashfs", image, squash, "-noappend", "-one-file-system", "-all-root",
            "-comp", "zstd", "-processors", "3", "-b", "256K", "-no-progress")
        iso = out / NAME
        run("xorriso", "-indev", base, "-outdev", "stdio:" + str(iso),
            "-map", squash, "/system.squashfs", "-map", work / "root.sha256", "/root.sha256",
            "-boot_image", "any", "replay", "-commit", "-end")
        boot = run("xorriso", "-indev", iso, "-report_el_torito", "plain", "-end",
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
        require(b"UEFI" in boot and b"BIOS" in boot, "missing boot record")
        squash.unlink()
        extract(iso, "/system.squashfs", squash)
        with subprocess.Popen(["unsquashfs", "-processors", "2", "-cat", squash, "root.img"],
                              stdout=subprocess.PIPE) as stream:
            actual = hashlib.file_digest(stream.stdout, "sha256").hexdigest()
            require(stream.wait() == 0 and actual == root_hash, "root readback failed")
        extract(iso, "/root.sha256", work / "readback")
        require((work / "readback").read_bytes() == (work / "root.sha256").read_bytes(),
                "root digest mismatch")
        extract(iso, "/drivers.sha256", work / "drivers")
        require((work / "drivers").read_text().split()[0] == DRIVERS, "disc metadata changed")
        report = dict(private=True, baseline_sha256=BASE, root_sha256=root_hash,
                      driver_sha256=DRIVERS, kernel=ABI, trust_sha256=LOCK_SHA,
                      free_unprivileged_bytes=spare, desktop_sha256=digest(data),
                      file=NAME, bytes=iso.stat().st_size, sha256=hash_file(iso))
        iso.with_suffix(".iso.sha256").write_text(report["sha256"] + "  " + NAME + "\n")
        (out / "build4.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2), flush=True)
        require(not os.path.lexists(dest), "destination appeared")
        out.rename(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--disc", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--clean-root-cache", type=Path, help="optional exact unbooted Build3 root")
    args = parser.parse_args()
    os.umask(0o077)
    build(args.base.absolute(), args.disc.absolute(), args.output.absolute(), args.clean_root_cache)
