#!/usr/bin/env python3
"""Stage a locally built Linux64 desktop on a *new* offline image, never on a device.
Regular builds use package-root directly. Requires GNU cp, debugfs and e2fsck.
"""
from pathlib import Path
import argparse
import hashlib
import re
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
FILES = {
    "/usr/lib/mayos/mount-home": HERE / "mount-home",
    "/usr/lib/mayos/start-desktop": HERE / "start-desktop",
    "/usr/bin/mayos-desktop": HERE.parents[1] / "build/linux/mayos-desktop-installed",
}


def stage(base, output, update_tool):
    files = {**FILES, "/usr/sbin/mayos-linux-update": update_tool}
    if not base.is_file() or base.is_symlink() or output.is_symlink() or output.exists():
        raise SystemExit("Use an ordinary source image and a NEW output path")
    for source in files.values():
        if not source.is_file() or source.is_symlink():
            raise SystemExit(f"Build linux-installed-desktop first: {source}")
    base = base.resolve()
    with tempfile.TemporaryDirectory(prefix="stage-oobe-", dir=output.parent) as directory:
        work = Path(directory).resolve()
        image = work / "root.img"
        sp.run(["cp", "--sparse=always", "--reflink=auto", "--", base, image], check=True)

        def read(command):
            return sp.run(["debugfs", "-R", command, image], check=True, capture_output=True).stdout

        if read("cat /etc/mayos-linux-release").strip() != (HERE.parents[1] / "VERSION").read_bytes().strip():
            raise SystemExit("Not the matching MayOS root filesystem")
        commands = []
        for number, (destination, source) in enumerate(files.items()):
            before = read("stat " + destination)
            if b"Type: regular" not in before or not re.search(rb"Links:\s+1\b", before):
                raise SystemExit("Unexpected target: " + destination)
            # Keep command input independent of filenames supplied by the caller.
            payload = f"payload{number}"
            (work / payload).write_bytes(source.read_bytes())
            commands += ["rm " + destination, f"write {payload} {destination}",
                         f"set_inode_field {destination} mode 0100755"]
        sp.run(["debugfs", "-w", "-f", "-", image], cwd=work, text=True, check=True,
               input="\n".join(commands) + "\n", stdout=sp.DEVNULL)
        for destination, source in files.items():
            after = read("stat " + destination)
            if (not re.search(rb"Type: regular\s+Mode:\s+0755", after) or
                    not re.search(rb"User:\s+0\s+Group:\s+0\b", after) or
                    read("cat " + destination) != source.read_bytes()):
                raise SystemExit("Staging verification failed: " + destination)
        sp.run(["e2fsck", "-fn", image], check=True)
        # Atomic no-clobber publication in the same filesystem.
        output.hardlink_to(image)
    with output.open("rb") as f:
        print(hashlib.file_digest(f, "sha256").hexdigest(), output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("base", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--update-tool", type=Path, default=HERE / "disk.py")
    args = cli.parse_args()
    stage(args.base, args.output, args.update_tool)
