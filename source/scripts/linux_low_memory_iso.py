#!/usr/bin/env python3
"""Package a compact BIOS Live desktop or console using the MayOS Linux kernel."""
import argparse
import gzip
import io
from pathlib import Path
import stat
import subprocess
import tempfile

from linux import ROOT, cpio_member, sha256, validate_busybox, validate_static_elf

GRUB = """set timeout=3
set default=0
set gfxmode=800x600,640x480,auto
set gfxpayload=keep
menuentry 'MayOS Linux64 low-memory Live' {
    linux /boot/mayos-linux console=ttyS0,115200 console=tty0 quiet
    initrd /boot/mayos-low-memory.cpio.gz
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--busybox", type=Path, required=True)
    parser.add_argument("--desktop", type=Path, required=True)
    parser.add_argument("--grub-modules", type=Path, default=Path("/usr/lib/grub/i386-pc"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    validate_busybox(args.busybox)
    validate_static_elf(args.desktop)
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as directory:
        stage = Path(directory)
        boot = stage / "boot"
        (boot / "grub").mkdir(parents=True)
        (boot / "grub/grub.cfg").write_text(GRUB)
        (boot / "mayos-linux").write_bytes(args.kernel.read_bytes())
        archive = io.BytesIO()
        entries = [(name, stat.S_IFDIR | 0o755, b"") for name in ("bin", "dev", "proc", "sys")]
        entries.extend([
            ("bin/busybox", stat.S_IFREG | 0o755, args.busybox.read_bytes()),
            ("bin/mayos-desktop", stat.S_IFREG | 0o755, args.desktop.read_bytes()),
            ("init", stat.S_IFREG | 0o755, (ROOT / "linux/low-memory-init").read_bytes()),
        ])
        for inode, (name, mode, data) in enumerate(entries, 1):
            cpio_member(archive, inode, name, mode, data)
        cpio_member(archive, len(entries) + 1, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
        cpio_member(archive, len(entries) + 2, "TRAILER!!!", 0)
        (boot / "mayos-low-memory.cpio.gz").write_bytes(gzip.compress(archive.getvalue(), mtime=0))
        notices = stage / "licenses"
        notices.mkdir()
        for license in (ROOT / "docs/third-party/dual-boot-licenses").glob("*.txt"):
            (notices / license.name).write_bytes(license.read_bytes())
        subprocess.run(["grub-script-check", boot / "grub/grub.cfg"], check=True)
        subprocess.run(["grub-mkrescue", "-d", args.grub_modules, "-o", args.output.resolve(), stage],
                       check=True)
    catalog = subprocess.run(
        ["xorriso", "-indev", f"stdio:{args.output.resolve()}", "-report_el_torito", "plain"],
        check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    ).stdout
    if not any("BIOS" in line for line in catalog.splitlines() if "El Torito boot img" in line):
        raise ValueError("generated image has no BIOS El Torito boot entry")
    args.output.with_suffix(".iso.sha256").write_text(f"{sha256(args.output)}  {args.output.name}\n")


if __name__ == "__main__":
    main()
