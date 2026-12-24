#!/usr/bin/env python3
"""Build the fresh-install-only Linux64 Hardware Preview 5 base + driver pair.

Operate exclusively on private regular image files. No host mounts, loop
devices or package management. Trust derives from independently pinned
unbooted Preview 4 bytes, not from a user-supplied operating-system copy.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

from linux_driver_disc import (ABI, MODULES, ROOT, build, canonical, digest,
                               hash_file, require, selected)
from linux_hardware_root import free_in_root
from linux_installed_iso import verify_hardware_desktop, verify_hardware_wifi

PREFIX = "MayOS-Linux64-Hardware-Preview-5-"
ORIGINAL = "517468602a84ccb95d6d68e9a6cf504f62ea15b90ee8b066eb8722021478d97e"
ORIGINAL_ROOT = "48ccf0199f834ecbb10bc83cf103738c4abebb85098af50d6c0faba43a6f6896"
DRIVERS = "8c816c28dfc98a3de7392e653907493a9168cc334be438d35398e8aea026ebe4"
MIB = 1024**2
APP = ROOT / "linux/installed"
LIB = "/usr/lib/"
INST = LIB + "mayos-drivers"
LOCK = "/usr/share/mayos/driver-disc.json"
ENV = {**os.environ, "LC_ALL": "C", "TZ": "UTC"}


def run(*args, **kw):
    return subprocess.run(args, env=ENV, check=True, **kw)


def debugfs(image, command):
    return run("debugfs", "-R", command, image, stdout=subprocess.PIPE,
               stderr=subprocess.DEVNULL).stdout


def read(image, name):
    return debugfs(image, "cat " + name)


def pristine(path, expected):
    require(stat.S_ISREG(path.lstat().st_mode) and hash_file(path) == expected,
            "input not a regular file with the approved SHA-256")


def check_plan(plan, iso):
    pristine(iso, DRIVERS)
    index = plan["index"]
    require(plan["iso_sha256"] == DRIVERS and plan["iso_bytes"] == iso.stat().st_size
            and index["kernel"] == ABI and index["arch"] == "x86_64"
            and index["edition"] == "hardware-v1" and index["format"] == 1,
            "mismatched companion")
    with iso.open("rb") as f:
        f.seek(plan["index_offset"])
        idx = f.read(plan["index_bytes"])
        require(canonical(index) == idx and digest(idx) == plan["index_sha256"],
                "mismatched driver index")
        f.seek(plan["payload_offset"])
        payload = hashlib.sha256()
        previous = ""
        for name, size, sha in index["files"]:
            require(0 < size < 16 * MIB, "oversized member")
            value = f.read(size)
            payload.update(value)
            require(previous < name and re.fullmatch(r"[A-Za-z0-9_.+@:,=()/-]+", name)
                    and not {"", ".", ".."}.intersection(name.split("/"))
                    and selected(name) and len(value) == size
                    and digest(value) == sha, "malformed or corrupt driver record")
            previous = name
        require(payload.hexdigest() == plan["payload_sha256"], "bad driver extent digest")
    return index["files"]


def dependency_gate(contents, files, builtin):
    deps = {line.split(":")[0]: set(line.split(":")[1].split())
            for line in contents.decode().splitlines()}
    moved = {name[len(MODULES):] for name, _, _ in files if name.startswith(MODULES)}
    kept = set(deps) - moved
    require(len(deps) == 4230 and len(moved) == 441 and moved <= set(deps),
            "unexpected module index")
    require(all(deps[name] <= kept for name in kept), "retained module needs the optional disc")
    names = {Path(name).name.split(".ko")[0].replace("-", "_") for name in kept.union(builtin.decode().splitlines())}
    required = {"virtio_net", "virtio_blk", "virtio_scsi", "virtio_pci", "virtio_gpu",
                "sr_mod", "ata_piix", "ahci", "usb_storage", "nvme", "sd_mod",
                "e1000", "e1000e", "r8169", "isofs", "ext4", "vfat", "squashfs"}
    require(required <= names, "missing base driver: " + str(sorted(required - names)))
    return len(kept)


def batch(image, commands, write=False, cwd=None):
    args = ["debugfs"] + (["-w"] if write else [])
    result = run(*args, "-f", "-", image, input=("\n".join(commands) + "\n").encode(),
                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd)
    # debugfs can exit 0 despite failed commands. The entire transaction
    # is a throwaway copy and its resulting files are independently read.
    require(not result.stderr.splitlines()[1:], "debugfs: " + result.stderr[-500:].decode(errors="replace"))
    return result.stdout


def audit_links(image, files):
    operations = ["stat " + LIB + name for name, _, _ in files]
    stats = batch(image, operations).split(b"debugfs: stat ")[1:]
    require(len(stats) == len(files), "missing link record")
    for record, (name, _, _) in zip(stats, files):
        target = (INST + "/current/" + name).encode()
        require(record.startswith((LIB + name + "\n").encode())
                and re.search(rb"Type:\s+symlink\s+Mode:\s+0777\s", record)
                and re.search(rb"User:\s+0\s+Group:\s+0\s", record),
                "wrong link metadata: " + name)
        fast = re.search(rb'Fast link dest: "([^"]+)"', record)
        actual = fast[1] if fast else read(image, LIB + name)
        require(actual == target, "wrong link: " + name)


def prepare_root(source, work, iso, plan, desktop):
    image = work / "root.img"
    require(not os.path.lexists(image) and os.geteuid() != 0, "need a private non-root output")
    files = check_plan(plan, iso)
    # The source hash is checked on the copy actually modified.
    require(stat.S_ISREG(source.lstat().st_mode), "regular files only")
    run("cp", "--sparse=always", "--reflink=auto", "--", source, image)
    image.chmod(0o600)
    pristine(image, ORIGINAL_ROOT)
    run("e2fsck", "-fn", image)
    verify_hardware_wifi(image, APP)
    verify_hardware_desktop(desktop.read_bytes())
    require(b"/usr/sbin/mayos-driver-disc\0" in desktop.read_bytes()
            and b"MAYOS_DISC_FIXTURE" not in desktop.read_bytes(),
            "build the production desktop with driver settings first")
    dep_path = LIB + MODULES + "modules.dep"
    deps = read(image, dep_path)
    kept = dependency_gate(deps, files, read(image, LIB + MODULES + 'modules.builtin'))
    data = {
        "/etc/mayos/hardware-preview": (b"5\n", "0644"),
        "/etc/mayos/driver-base": (b"1\n", "0644"),
        LOCK: (canonical(plan), "0644"),
        "/usr/sbin/mayos-driver-disc": ((APP / "driver_disc.py").read_bytes(), "0755"),
        "/etc/sudoers.d/mayos-driver-disc": ((APP / "driver-disc.sudoers").read_bytes(), "0440"),
        "/usr/bin/mayos-desktop": (desktop.read_bytes(), "0755"),
    }
    commands = ["mkdir " + INST, f"sif {INST} mode 040755"]
    # The full signed kernel, module aliases, depmod metadata and all
    # distribution symlinks remain intact. Only identical regular payloads
    # from the pinned packages are relocated, never recompressed.
    for name, length, sha in files:
        path = LIB + name
        value = read(image, path)
        require(len(value) == length and digest(value) == sha, "package mismatch: " + name)
        commands.extend(["rm " + path, f"symlink {path} {INST}/current/{name}"])
    for i, (path, (contents, mode)) in enumerate(data.items()):
        local = "overlay-" + str(i)
        (work / local).write_bytes(contents)
        if path in ("/etc/mayos/hardware-preview", "/usr/bin/mayos-desktop"):
            commands.append("rm " + path)
        commands.extend([f"write {local} {path}", f"sif {path} mode 010{mode}",
                         f"sif {path} uid 0", f"sif {path} gid 0"])
    batch(image, commands, write=True, cwd=work)
    run("e2fsck", "-fn", image)
    # Unlinking is not enough: discarded ext4 data would remain in both
    # the raw root and its compressed SquashFS representation.
    run("zerofree", image)
    run("e2fsck", "-fn", image)
    audit_links(image, files)
    for path, (contents, mode) in data.items():
        info = debugfs(image, "stat " + path)
        require(read(image, path) == contents
                and re.search(rb"Type:\s+regular\s+Mode:\s+" + mode.encode() + rb"\s", info)
                and re.search(rb"User:\s+0\s+Group:\s+0\s", info)
                and re.search(rb"Links:\s+1\s", info), "unsafe packaged file: " + path)
    require(read(image, dep_path) == deps
            and b"/0/0/.//" in debugfs(image, "ls -p " + INST)
            and len(debugfs(image, "ls -p " + INST).strip().splitlines()) == 2,
            "module index changed or payload already present")
    spare = free_in_root(image)
    require(spare >= sum(row[1] for row in files) + (192 + 20) * MIB,
            "insufficient installation headroom")
    return {"root_sha256": hash_file(image), "free_unprivileged_bytes": spare,
            "retained_modules": kept, "desktop_sha256": hash_file(desktop),
            "broker_sha256": digest(data["/usr/sbin/mayos-driver-disc"][0]),
            "trust_sha256": digest(data[LOCK][0])}


def extract(source, internal, target):
    run("xorriso", "-osirrox", "on", "-indev", source, "-extract", internal, target, "-end",
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def master(source, work, plan, report, output):
    """Replay the verified full installer; never synthesize alternate boot loaders."""
    cfg = work / "grub.cfg"
    extract(source, "/boot/grub/grub.cfg", cfg)
    cfg.chmod(0o644)
    grub = cfg.read_text()
    require("mayos.iso=upgrade" not in grub and grub.count("Hardware Preview 4") == 3,
            "unexpected installer menu")
    cfg.write_text(grub.replace("Hardware Preview 4", "Hardware Preview 5 Base"))
    (work / "root.sha256").write_text(report["root_sha256"] + "\n")
    (work / "drivers.sha256").write_text(plan["iso_sha256"] + "  " + PREFIX + "Drivers.iso\n")
    (work / "DRIVERS.TXT").write_text(
        "MayOS Linux64 Hardware Preview 5 Base, x86_64\n"
        "Fresh install on an EMPTY virtual disk only. The entire target disk is repartitioned.\n"
        "After installation, boot the installed disk and insert the matching driver disc.\n"
        "Choose Settings > Hardware Compatibility, verify, confirm installation and reboot.\n"
        "Debian packages are preserved in the inventory. Optional driver files are on\n"
        "the other disc. Do not run apt, depmod or a kernel upgrade before installation.\n")
    squash = work / "system.squashfs"
    run("mksquashfs", work / "root.img", squash, "-noappend", "-one-file-system",
        "-all-root", "-comp", "zstd", "-processors", "3", "-b", "256K", "-no-progress")
    # Separate input/output media; no append session that might leak old
    # payloads. Replay both BIOS and UEFI boot records from the approved ISO.
    candidate = work / "base.iso"
    run("xorriso", "-indev", source, "-outdev", "stdio:" + str(candidate),
        "-map", squash, "/system.squashfs",
        "-map", cfg, "/boot/grub/grub.cfg",
        "-map", work / "root.sha256", "/root.sha256",
        "-map", work / "drivers.sha256", "/drivers.sha256",
        "-map", work / "DRIVERS.TXT", "/DRIVERS.TXT",
        "-boot_image", "any", "replay", "-commit", "-end")
    require(candidate.stat().st_size < source.stat().st_size, "base was not reduced")
    # Re-read the actual ISO, not the packaging input. An exact root digest
    # verifies the pin, markers, permissions and all of the drop-in links.
    squash.unlink()
    extract(candidate, "/system.squashfs", squash)
    with subprocess.Popen(["unsquashfs", "-processors", "2", "-cat", squash, "root.img"],
                          stdout=subprocess.PIPE) as reader:
        checked = hashlib.file_digest(reader.stdout, "sha256").hexdigest()
        require(reader.wait() == 0 and checked == report["root_sha256"],
                "root readback mismatch")
    for name, internal in [("root.sha256", "/root.sha256"), ("grub.cfg", "/boot/grub/grub.cfg"),
                           ("drivers.sha256", "/drivers.sha256")]:
        actual = work / ("readback-" + name)
        extract(candidate, internal, actual)
        require(actual.read_bytes() == (work / name).read_bytes(), "ISO metadata mismatch")
    boot = run("xorriso", "-indev", candidate, "-report_el_torito", "plain", "-end",
               stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
    require(b"UEFI" in boot and b"BIOS" in boot, "missing installer boot record")
    report.update(file=output.name, bytes=candidate.stat().st_size, sha256=hash_file(candidate))
    output.hardlink_to(candidate)
    output.with_suffix(".iso.sha256").write_text(report["sha256"] + "  " + output.name + "\n")
    print(report["sha256"], output.name, flush=True)


def pair(source, inputs, destination, root_image=None, keep_root=False):
    require(os.geteuid() != 0, "run as a normal user")
    source = source.absolute()
    pristine(source, ORIGINAL)
    destination = destination.absolute()
    desktop = ROOT / "build/linux/mayos-desktop-installed"
    require(stat.S_ISREG(desktop.lstat().st_mode), "build the installed desktop first")
    require(not os.path.lexists(destination), "choose a new output directory")
    with tempfile.TemporaryDirectory(prefix=".mayos-pair-", dir=destination.parent) as temp:
        work = Path(temp)
        out = work / "artifacts"
        out.mkdir()
        disc = out / (PREFIX + "Drivers.iso")
        plan = build(inputs, disc)
        require(plan["iso_sha256"] == DRIVERS, "driver disc not reproducible")
        if root_image is None:
            original = work / "original"
            source_squash = work / "source.squashfs"
            extract(source, "/system.squashfs", source_squash)
            run("unsquashfs", "-processors", "2", "-no-progress", "-d", original,
                source_squash, "root.img")
            source_squash.unlink()
            root_image = original / "root.img"
        report = prepare_root(root_image, work, disc, plan, desktop)
        print("Split base verified:", report, flush=True)
        master(source, work, plan, report, out / (PREFIX + "Base.iso"))
        if keep_root:
            (out / "root.img").hardlink_to(work / "root.img")
        (out / "root.sha256").write_text(report["root_sha256"] + "\n")
        details = {
            "format": 1, "edition": "hardware-v1", "preview": 5, "kernel": ABI,
            "arch": "x86_64", "source_iso_sha256": ORIGINAL,
            "source_iso_bytes": source.stat().st_size, "source_root_sha256": ORIGINAL_ROOT,
            "base": report,
            "drivers": {"file": disc.name, "bytes": plan["iso_bytes"], "sha256": DRIVERS,
                        "index_sha256": plan["index_sha256"], "payload_sha256": plan["payload_sha256"],
                        "payload_bytes": sum(x[1] for x in plan["index"]["files"]),
                        "modules": 441, "firmware": 1432}}
        (out / "pair.json").write_text(json.dumps(details, indent=2) + "\n")
        require(not os.path.lexists(destination), "output path appeared during the build")
        out.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-iso", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--root-image", type=Path, help="optional cache; exact Preview 4 root digest required")
    parser.add_argument("--keep-root", action="store_true", help="keep verified QA root.img (not distributable)")
    args = parser.parse_args()
    pair(args.source_iso, args.inputs, args.output_dir, args.root_image, args.keep_root)
