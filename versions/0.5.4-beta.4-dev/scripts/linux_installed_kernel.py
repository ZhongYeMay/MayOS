#!/usr/bin/env python3
"""Build the MayOS Linux64 disk kernel from verified Linux 7.3.1 source."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

import linux

VERSION = "7.3.1"
SOURCE_SHA256 = "fa595aad93734f829c963c2a90ef7c3673224fd7fdae7b49406e397cde2de231"
REQUIRED = (
    "CGROUPS", "USER_NS", "PID_NS", "NET_NS", "SECCOMP_FILTER", "MEMFD_CREATE",
    "EFI_STUB", "EFI_PARTITION", "DEVTMPFS", "EXT4_FS", "ISO9660_FS", "VFAT_FS",
    "BLK_DEV_LOOP", "SQUASHFS_ZSTD", "VIRTIO_BLK", "VIRTIO_NET", "USB_XHCI_PCI",
    "SATA_AHCI", "BLK_DEV_NVME", "INET", "IPV6", "PACKET", "UNIX", "USB_HID",
    "E1000E", "R8169", "USB_RTL8152", "AUTOFS_FS", "EXT4_FS_POSIX_ACL",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=linux.ROOT / "build/linux-installed")
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    linux.OUT = args.output.resolve()
    linux.OUT.mkdir(parents=True, exist_ok=True)
    source = linux.OUT / "source" / f"linux-{VERSION}"
    stamp = source / ".mayos-source-sha256"
    if not stamp.is_file() or stamp.read_text().strip() != SOURCE_SHA256:
        archive, provenance = linux.source_archive(VERSION, offline=args.offline)
        if provenance["sha256"] != SOURCE_SHA256:
            raise SystemExit("Linux source does not match the pinned 7.3.1 checksum")
        source = linux.extract_source(archive, VERSION, SOURCE_SHA256)
    objects = linux.OUT / "objects"
    objects.mkdir(exist_ok=True)
    config = linux.OUT / "kernel.config"
    with config.open("wb") as target:
        for fragment in ("linux/kernel.config", "linux/installed/kernel.config"):
            target.write((linux.ROOT / fragment).read_bytes())
            target.write(b"\n")
    make = ["make", "-C", str(source), f"O={objects}", "ARCH=x86_64"]
    subprocess.run([*make, f"KCONFIG_ALLCONFIG={config}", "allnoconfig"], check=True)
    enabled = set((objects / ".config").read_text().splitlines())
    missing = [name for name in REQUIRED if f"CONFIG_{name}=y" not in enabled]
    if missing:
        raise SystemExit("Kconfig dropped required options: " + ", ".join(missing))
    subprocess.run([*make, f"-j{args.jobs}", "bzImage"], check=True)
    output = linux.OUT / "bzImage"
    shutil.copyfile(objects / "arch/x86/boot/bzImage", output)
    print(output)


if __name__ == "__main__":
    main()
