#!/usr/bin/env python3
"""Build a separate hardware-v1 root using signed Debian archives in an offline VM.

The input is a trusted *fresh* MayOS Linux64 built-in-kernel image. Run as a
normal user. No host package installation, chroot, loop device or mount.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

from linux_installed_iso import ROOT, dump, initramfs, run, sha256, verify_hardware_desktop, verify_hardware_wifi

OVERLAY = ROOT / "linux/installed"
HARDWARE = OVERLAY / "hardware"
MIB = 1024 ** 2
SLOT = 1536 * MIB
MIN_SPARE = 192 * MIB
KEYRING = Path("/usr/share/keyrings/debian-archive-keyring.gpg")


def check_input(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"not an ordinary file: {path}")


def read_image(image, path):
    return subprocess.check_output(["debugfs", "-R", f"cat {path}", image], stderr=subprocess.DEVNULL)


def free_in_root(image):
    header = subprocess.check_output(["dumpe2fs", "-h", image], text=True,
                                     stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})

    def field(name):
        return int(re.search(rf"^{name}:\s+(\d+)$", header, re.MULTILINE)[1])

    return (field("Free blocks") - field("Reserved block count")) * field("Block size")


def fetch(image, work, payload):
    apt = work / "apt"
    archives = apt / "cache/archives"
    for folder in ("lists/partial", "configs", "sources", "cache/archives/partial"):
        (apt / folder).mkdir(parents=True)
    dump(image, "/var/lib/dpkg/status", apt / "status")
    (apt / "sources.list").write_text(
        f"deb [signed-by={KEYRING}] https://deb.debian.org/debian trixie main non-free-firmware\n"
        f"deb [signed-by={KEYRING}] https://deb.debian.org/debian-security trixie-security main non-free-firmware\n")
    config = apt / "apt.conf"
    config.write_text(f'''Dir::State "{apt}";
Dir::State::status "{apt}/status";
Dir::Cache "{apt}/cache";
Dir::Etc::SourceList "{apt}/sources.list";
Dir::Etc::SourceParts "{apt}/sources";
Dir::Etc::Parts "{apt}/configs";
Dir::Etc::main "/dev/null";
Dir::Log "{apt}";
APT::Install-Recommends "false";
Acquire::Languages "none";
Acquire::Retries "2";
''')
    env = {**os.environ, "APT_CONFIG": str(config), "LC_ALL": "C"}
    run("apt-get", "-o", "APT::Update::Error-Mode=any", "update", env=env)
    requested = (HARDWARE / "packages").read_text().split()
    run("apt-get", "--no-remove", "--no-install-recommends", "--download-only", "-y",
        "install", *requested, env=env)
    total = 0
    for archive in sorted(archives.glob("*.deb")):
        check_input(archive)
        total += int(subprocess.check_output(["dpkg-deb", "-f", archive, "Installed-Size"])) * 1024
        (payload / archive.name).hardlink_to(archive)
    if not total or free_in_root(image) < total + 48 * MIB + MIN_SPARE:
        raise ValueError("packages, initramfs and reserved headroom do not fit the original 1536 MiB slot")
    print(f"Additional installed sizes: {total // MIB} MiB (before initramfs and metadata)", flush=True)


def configure(image, work, desktop):
    payload = work / "payload"
    payload.mkdir()
    fetch(image, work, payload)
    files = {
        "configure": HARDWARE / "configure",
        "packages": HARDWARE / "packages",
        "boot-modules": HARDWARE / "boot-modules",
        "mayos-desktop": desktop,
        "start-desktop": OVERLAY / "start-desktop",
        "mount-home": OVERLAY / "mount-home",
        "disk.py": OVERLAY / "disk.py",
        "wifi.py": OVERLAY / "wifi.py",
        "wifi.sudoers": OVERLAY / "wifi.sudoers",
    }
    for name, src in files.items():
        shutil.copyfile(src, payload / name)
    medium = work / "offline.img"
    content = sum(item.stat().st_size for item in payload.iterdir())
    with medium.open("xb") as f:
        f.truncate(((content * 5 // 4) // MIB + 32) * MIB)
    run("mke2fs", "-q", "-F", "-t", "ext4", "-d", payload, "-L", "HW_Packages", medium)
    dump(image, "/boot/mayos-linux", work / "kernel")
    dump(image, "/usr/bin/busybox", work / "busybox")
    initramfs(None, None, work / "busybox", HARDWARE / "init", work / "initrd.gz", work)
    # Use fixed relative paths for -drive. The only writable disk is the
    # private copy. Do not expose a host filesystem or network to the guest.
    cmd = ["qemu-system-x86_64", "-machine", "accel=tcg", "-cpu", "max", "-smp", "2", "-m", "1600",
           "-display", "none", "-monitor", "none", "-serial", "stdio", "-no-reboot", "-nic", "none",
           "-kernel", "kernel", "-initrd", "initrd.gz",
           "-append", "console=ttyS0,115200 quiet loglevel=3 panic=1 mayos.imagebuild=hardware-v1",
           "-drive", "file=root.img,if=virtio,format=raw",
           "-drive", "file=offline.img,if=virtio,format=raw,readonly=on"]
    result = subprocess.run(cmd, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            timeout=1800, check=True)
    if b"MAYOS_HW_BUILD=success" not in result.stdout.splitlines():
        raise RuntimeError(result.stdout[-5000:].decode(errors="replace"))
    print("Offline VM: package configuration, audit and firmware notices verified.", flush=True)
    for source, name in (("mayos-desktop", "/usr/bin/mayos-desktop"),
                         ("disk.py", "/usr/sbin/mayos-linux-update"),
                         ("start-desktop", "/usr/lib/mayos/start-desktop"),
                         ("mount-home", "/usr/lib/mayos/mount-home")):
        if read_image(image, name) != (payload / source).read_bytes():
            raise ValueError(f"packaged {name} does not match the current input")


def build(base, digest, desktop, output):
    check_input(base)
    check_input(desktop)
    if output.exists() or output.is_symlink():
        raise ValueError("choose a new output file")
    if not re.fullmatch("[0-9a-f]{64}", digest) or base.stat().st_size != SLOT:
        raise ValueError("expected a SHA-256 and a 1536 MiB MayOS Linux64 root image")
    verify_hardware_desktop(desktop.read_bytes())
    if os.geteuid() == 0:
        raise ValueError("build as an unprivileged user")
    if shutil.disk_usage(output.parent).free < SLOT + 640 * MIB:
        raise ValueError("allow at least 2176 MiB of build space")
    with tempfile.TemporaryDirectory(prefix=".mayos-hw-", dir=output.parent) as folder:
        work = Path(folder).resolve()
        if not re.fullmatch(r"[-./_a-zA-Z0-9]+", str(work)):
            raise ValueError("use a simple output directory name for APT and debugfs")
        image = work / "root.img"
        run("cp", "--sparse=always", "--reflink=auto", "--", base, image)
        image.chmod(0o600)
        if sha256(image) != digest:
            raise ValueError("base image SHA-256 mismatch")
        run("e2fsck", "-fn", image)
        if (read_image(image, "/etc/mayos-linux-release").strip() != (ROOT / "VERSION").read_bytes().strip()
                or read_image(image, "/boot/mayos-kernel-mode") != b"builtin\n"
                or read_image(image, "/etc/mayos/edition")):
            raise ValueError("expected a matching lean built-in-kernel MayOS root")
        configure(image, work, desktop)
        run("e2label", image, "MayOSHardware")
        run("e2fsck", "-fn", image)
        free = free_in_root(image)
        if (free < MIN_SPARE or image.stat().st_size != SLOT
                or read_image(image, "/etc/mayos/edition") != b"hardware-v1\n"
                or read_image(image, "/boot/mayos-kernel-mode") != b"debian\n"):
            raise ValueError("hardware edition or free space verification failed")
        verify_hardware_wifi(image, OVERLAY)
        output.hardlink_to(image)
        print(f"Hardware root: {free // MIB} MiB available before first boot")
    print(sha256(output), output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--sha256", required=True, help="trusted digest of a fresh lean root.img")
    parser.add_argument("--desktop", type=Path, default=ROOT / "build/linux/mayos-desktop-installed")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.base, args.sha256, args.desktop, args.output)


if __name__ == "__main__":
    main()
