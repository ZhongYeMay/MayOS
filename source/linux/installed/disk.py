#!/usr/bin/env python3
"""Provision a fresh UEFI MayOS Linux disk or manage its A/B upgrade."""
import argparse
from contextlib import contextmanager, nullcontext
import errno
import fcntl
import getpass
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import subprocess
import tempfile
import uuid

MIB = 1024 * 1024
SECTOR = 512
SLOT_SIZE = 1536 * MIB
DATA_SIZE = 1024 * MIB
ESP_SIZE = 64 * MIB
ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
LINUX_TYPE = "0fc63daf-8483-4772-8e79-3d69d8477de4"
# Names, not offsets or capacities, fence old, edition-unaware updaters
# away from a hardware installation. PARTUUID remains the boot identity.
LEAN_NAMES = ("MAYOS-EFI", "MAYOS-A", "MAYOS-B", "MAYOS-HOME")
HARDWARE_NAMES = ("MAYOS-EFI", "MAYOS-HW-A", "MAYOS-HW-B", "MAYOS-HOME")


def hardware_root(path=Path("/etc/mayos/edition")):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    marker = b"hardware-v1\n"
    if not stat.S_ISREG(info.st_mode) or info.st_size != len(marker) or path.read_bytes() != marker:
        raise ValueError("unknown MayOS edition; installation or update cancelled")
    return True


HARDWARE = hardware_root()
NAMES = HARDWARE_NAMES if HARDWARE else LEAN_NAMES
# Preserve the original 1 MiB prefix and at least 2 MiB after /home.
FIXED = 3 * MIB + ESP_SIZE + 2 * SLOT_SIZE
TOTAL = FIXED + DATA_SIZE
TYPES = (ESP_TYPE, LINUX_TYPE, LINUX_TYPE, LINUX_TYPE)
MEDIA = Path("/mnt")
BUNDLE = Path("/run/root.img")
ENV_PATH = "mayos-linux"
BUILD_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-(pre|beta\.)(\d+))?")


def run(*args, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=True, **kwargs)


def output(*args):
    return run(*args, text=True, stdout=subprocess.PIPE).stdout.strip()


def version(path):
    value = path.read_text().strip()
    match = BUILD_VERSION.fullmatch(value)
    if not match:
        raise ValueError("invalid MayOS Linux release identifier")
    major, minor, patch, kind, number = match.groups()
    return tuple(map(int, (major, minor, patch))) + (("pre", "beta.", None).index(kind), int(number or 0))


def meter(callback, stage, start=0, end=100):
    """Forward changed whole percentages only, not a GUI event per disk block."""
    last = -1

    def update(done, total=100):
        nonlocal last
        value = start + (end - start) * done // total
        if callback is not None and value != last:
            callback(stage, value)
            last = value
    return update


def verified(bundle, expected, *, compressed=True, progress=None):
    if not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("expected a lowercase SHA-256 from the release")
    fd = os.open(bundle, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        valid_size = 0 < info.st_size < SLOT_SIZE if compressed else info.st_size == SLOT_SIZE
        if not stat.S_ISREG(info.st_mode) or not valid_size:
            raise ValueError("unexpected system image type or size")
        with os.fdopen(os.dup(fd), "rb") as stream:
            digest = hashlib.sha256()
            if progress:
                progress(0)
            for block in iter(lambda: stream.read(MIB), b""):
                digest.update(block)
                if progress:
                    progress(stream.tell(), info.st_size)
            if digest.hexdigest() != expected:
                raise ValueError("system image SHA-256 mismatch")
        os.lseek(fd, 0, os.SEEK_SET)
        return fd
    except BaseException:
        os.close(fd)
        raise


class VerifiedStream:
    def __init__(self, stream):
        self.stream = stream
        self.hash = hashlib.sha256()

    def read(self, count=-1):
        data = self.stream.read(count)
        self.hash.update(data)
        return data


def slot_progress(label, completed, previous):
    percent = completed * 100 // SLOT_SIZE
    if percent // 10 != previous // 10:
        print(f"{label}: {percent // 10 * 10}%", flush=True)
    return percent


def copy_slot(payload, destination, expected, offset=0, *, sparse=False, compressed=True,
              show_progress=False, notify=None):
    """Write exactly one complete slot and verify its readback."""
    hasher = hashlib.sha256()
    count = 0
    progress = 0
    if show_progress:
        print("Writing inactive system slot: 0%", flush=True)
    zero = bytes(MIB)
    with os.fdopen(os.dup(payload), "rb") as stream:
        checked = VerifiedStream(stream)
        with (gzip.GzipFile(fileobj=checked, mode="rb") if compressed else nullcontext(checked)) as image:
            destination.seek(offset)
            for block in iter(lambda: image.read(MIB), b""):
                # ext4 superblock starts at 1024; s_volume_name is at
                # offset 120. Stop before the first write even for a local
                # gzip bundle created manually from a hardware preview.
                if count == 0:
                    hardware_image = block[1144:1160].rstrip(b"\0") == b"MayOSHardware"
                    if hardware_image != HARDWARE:
                        raise ValueError("root image edition does not match the destination")
                count += len(block)
                if count > SLOT_SIZE:
                    raise ValueError("system image exceeds the root slot size")
                hasher.update(block)
                if sparse and block == zero[:len(block)]:
                    destination.seek(len(block), os.SEEK_CUR)
                else:
                    destination.write(block)
                if notify:
                    notify(count, 2 * SLOT_SIZE)
                if show_progress and count < SLOT_SIZE:
                    progress = slot_progress("Writing inactive system slot", count, progress)
        if count != SLOT_SIZE or checked.hash.hexdigest() != expected:
            raise ValueError("incorrect size or changed system image during write")
    destination.flush()
    os.fsync(destination.fileno())
    destination.seek(offset)
    actual = hashlib.sha256()
    progress = 0
    if show_progress:
        print("Writing inactive system slot: 100%", flush=True)
        print("Verifying inactive system slot: 0%", flush=True)
    for checked_size in range(MIB, SLOT_SIZE + 1, MIB):
        block = destination.read(MIB)
        if len(block) != MIB:
            raise OSError("short read while verifying root slot")
        actual.update(block)
        if notify:
            notify(SLOT_SIZE + checked_size, 2 * SLOT_SIZE)
        if show_progress and checked_size < SLOT_SIZE:
            progress = slot_progress("Verifying inactive system slot", checked_size, progress)
    if actual.digest() != hasher.digest():
        raise OSError("root slot readback failed")
    if show_progress:
        print("Verifying inactive system slot: 100%", flush=True)
    print("MayOS Linux: root image written and verified", flush=True)


def boot_config(ids, themed=False):
    disk, esp, a, b, home = (str(v) for v in ids)
    serial_number = ids[1].hex[:8].upper()
    fat_uuid = f"{serial_number[:4]}-{serial_number[4:]}"
    theme = 'source ($esp)/boot/grub/menu.cfg' if themed else ''
    return f"""insmod part_gpt
insmod fat
insmod ext2
insmod regexp
insmod loadenv
serial --unit=0 --speed=115200
terminal_input console serial
terminal_output console serial
search --fs-uuid --set=esp {fat_uuid}
set root=$esp
set timeout_style=menu
set timeout=5
{theme}
set chosen=A
regexp --set=1:drive '^(.*),gpt1$' "$esp"
load_env -f ($esp)/{ENV_PATH}/active.env active_slot
if [ "$active_slot" = B ]; then set chosen=B; fi
load_env -f ($esp)/{ENV_PATH}/trial.env trial_slot attempted_slot
if [ "$trial_slot" = A -o "$trial_slot" = B ]; then
    set attempted_slot=$trial_slot
    set trial_slot=
    if save_env -f ($esp)/{ENV_PATH}/trial.env attempted_slot trial_slot; then
        set chosen=$attempted_slot
    fi
fi
set default=$chosen
menuentry 'MayOS Linux64 - system A' --id A {{
    linux ($drive,gpt2)/boot/mayos-linux root=PARTUUID={a} rw quiet rootwait console=tty0 console=ttyS0,115200 mayos.disk={disk} mayos.esp={esp} mayos.data={home} mayos.slot=A
    initrd ($drive,gpt2)/boot/mayos-initrd
}}
menuentry 'MayOS Linux64 - system B' --id B {{
    linux ($drive,gpt3)/boot/mayos-linux root=PARTUUID={b} rw quiet rootwait console=tty0 console=ttyS0,115200 mayos.disk={disk} mayos.esp={esp} mayos.data={home} mayos.slot=B
    initrd ($drive,gpt3)/boot/mayos-initrd
}}
"""


def create_env(path, **values):
    run("grub-editenv", path, "create")
    if values:
        run("grub-editenv", path, "set", *(f"{key}={value}" for key, value in values.items()))
    if path.stat().st_size != 1024:
        raise ValueError("invalid GRUB environment block")


def stage_boot_theme(tree):
    project = Path(__file__).resolve().parent.parent.parent
    if not ((project / "boot/grub/menu.cfg").is_file() and
            (project / "scripts/dual_iso.py").is_file()):
        return False
    sys.path.insert(0, str(project / "scripts"))
    from dual_iso import stage_menu
    grub = tree / "boot" / "grub"
    grub.mkdir(parents=True)
    stage_menu(grub)
    return True


def build_esp(work, ids):
    tree = work / "esp"
    tables = tree / ENV_PATH
    boot = tree / "EFI" / "BOOT"
    tables.mkdir(parents=True)
    boot.mkdir(parents=True)
    (tables / f"disk-{ids[0]}").write_text(f"{ids[0]}\n")
    config = work / "grub.cfg"
    themed = stage_boot_theme(tree)
    config.write_text(boot_config(ids, themed))
    create_env(tables / "active.env", active_slot="A")
    create_env(tables / "trial.env")
    modules = "part_gpt fat ext2 search_fs_uuid regexp loadenv linux serial"
    if themed:
        modules += " all_video gfxterm gfxmenu png cpuid test"
    run("grub-mkstandalone", "-O", "x86_64-efi", "--locales=", "--fonts=",
        f"--modules={modules}",
        "-o", boot / "BOOTX64.EFI", f"boot/grub/grub.cfg={config}")
    image = work / "esp.img"
    with image.open("xb") as stream:
        stream.truncate(ESP_SIZE)
    run("mkfs.fat", "-F", "32", "-i", ids[1].hex[:8], "-n", "MAYOSEFI", image, stdout=subprocess.DEVNULL)
    paths = [tree / "EFI", tables]
    if themed:
        paths.extend([tree / "boot", tree / "licenses"])
    run("mcopy", "-i", image, "-s", *paths, "::/")
    return image


def validate_password(password, confirmation):
    if (not isinstance(password, str) or password != confirmation or len(password) < 10
            or len(password.encode("utf-8")) > 255 or any(c in password for c in "\0\r\n")):
        raise ValueError("use at least ten characters, at most 255 UTF-8 bytes, and enter the same password twice")


def password_hash(password, confirmation):
    validate_password(password, confirmation)
    value = run("openssl", "passwd", "-6", "-stdin", input=password.encode("utf-8") + b"\n",
                stdout=subprocess.PIPE).stdout.decode("ascii").strip()
    if not re.fullmatch(r"\$6\$[A-Za-z0-9./]{1,16}\$[A-Za-z0-9./]{86}", value):
        raise ValueError("administrator password hashing failed")
    return value


def admin_hash(*, retry=False):
    while True:
        first = getpass.getpass("Set the local MayOS administrator password: ")
        second = getpass.getpass("Confirm the administrator password: ")
        try:
            return password_hash(first, second)
        except ValueError as error:
            if not retry:
                raise
            print(f"Password rejected: {error}. Try again.", flush=True)


def data_image(work, password, home_mib=DATA_SIZE // MIB, *, oobe=False):
    tree = work / "data"
    state = tree / ".mayos-system"
    state.mkdir(parents=True, mode=0o700)
    inodes = ["/.mayos-system"]
    for name, value in (("admin.hash", password), ("oobe-requested", "MayOS-OOBE-v1" if oobe else None)):
        if value:
            (state / name).write_text(value + "\n")
            (state / name).chmod(0o600)
            inodes.append(f"/.mayos-system/{name}")
    path = work / "home.img"
    run("mke2fs", "-q", "-t", "ext4", "-d", tree, "-L", "MayOSData", path, f"{home_mib}M")
    # ext4 can drop a too-small final block group. Include its zero padding
    # in the subsequent byte-for-byte readback, never change the GPT request.
    if not DATA_SIZE <= path.stat().st_size <= home_mib * MIB:
        raise ValueError("unexpected data filesystem image size")
    with path.open("r+b") as image:
        image.truncate(home_mib * MIB)
    for inode in inodes:
        for field in ("uid", "gid"):
            run("debugfs", "-w", "-R", f"set_inode_field {inode} {field} 0", path,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return path


def copy_small(source, destination, offset, notify=None):
    source_size = source.stat().st_size
    destination.seek(offset)
    zero = bytes(MIB)
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(MIB), b""):
            if block == zero[:len(block)]:
                destination.seek(len(block), os.SEEK_CUR)
            else:
                destination.write(block)
            if notify:
                notify(stream.tell(), source_size)


def plan(candidate, home_mib=DATA_SIZE // MIB):
    """Calculate the one supported layout. Never trust a UI-provided maximum."""
    if candidate.get("reason"):
        raise ValueError(candidate["reason"])
    capacity = candidate["capacity"]
    if type(capacity) is not int or capacity % SECTOR or capacity < TOTAL:
        raise ValueError("invalid or insufficient disk capacity")
    maximum = (capacity - FIXED) // MIB
    if type(home_mib) is not int or not DATA_SIZE // MIB <= home_mib <= maximum:
        raise ValueError(f"/home must be an integer between {DATA_SIZE // MIB} and {maximum} MiB")
    parts = []
    start = 1
    for name, length in zip(NAMES, (ESP_SIZE // MIB, SLOT_SIZE // MIB, SLOT_SIZE // MIB, home_mib)):
        parts.append({"name": name, "start_mib": start, "size_mib": length})
        start += length
    return {"partitions": parts, "home_mib": home_mib, "max_home_mib": maximum,
            "unallocated_mib": maximum - home_mib, "overhead_mib": 3, "tail_bytes": capacity % MIB}


def validate_layout(table, capacity):
    """Share exact bounds and offsets between creation and both update paths."""
    rows = table.get("partitions", [])
    invalid = "destination does not have a MayOS Linux64 A/B layout"
    if (table.get("label") != "gpt" or table.get("sectorsize") != SECTOR
            or table.get("unit") != "sectors" or len(rows) != 4
            or not 34 <= table.get("firstlba", 0) <= MIB // SECTOR
            or table.get("lastlba", 0) != capacity // SECTOR - 34):
        raise ValueError(invalid)
    home = rows[3].get("size", 0) * SECTOR
    expected = plan({"capacity": capacity}, home // MIB)
    for row, spec, kind in zip(rows, expected["partitions"], TYPES):
        if (row.get("name") != spec["name"] or row.get("type", "").lower() != kind
                or row.get("start") != spec["start_mib"] * (MIB // SECTOR)
                or row.get("size") != spec["size_mib"] * (MIB // SECTOR)):
            raise ValueError(invalid)
    ids = [uuid.UUID(table.get("id", "")), *(uuid.UUID(row.get("uuid", "")) for row in rows)]
    if len(set(ids)) != 5 or not all(item.int for item in ids):
        raise ValueError(invalid)
    return expected


def partition_image(path, capacity, ids, home_mib=DATA_SIZE // MIB):
    layout = plan({"capacity": capacity}, home_mib)
    starts = []
    table = ["label: gpt", f"label-id: {ids[0]}", "unit: sectors", ""]
    for spec, guid, kind in zip(layout["partitions"], ids[1:], TYPES):
        start = spec["start_mib"] * MIB
        length = spec["size_mib"] * MIB
        name = spec["name"]
        table.append(f"start={start // SECTOR},size={length // SECTOR},type={kind},uuid={guid},name={name}")
        starts.append(start)
    with path.open("r+b") as image:
        image.truncate(capacity)
    run("sfdisk", path, input="\n".join(table) + "\n", text=True, stdout=subprocess.DEVNULL)
    run("sfdisk", "--verify", path, stdout=subprocess.DEVNULL)
    result = json.loads(output("sfdisk", "--json", path))["partitiontable"]
    actual_ids = [result["id"], *(row["uuid"] for row in result["partitions"])]
    if (validate_layout(result, capacity) != layout
            or [uuid.UUID(item) for item in actual_ids] != ids):
        raise ValueError("staged partition table differs from the selected layout")
    return starts


def media_esp(work, ids, media):
    volume = work / "esp.img"
    with volume.open("xb") as image:
        image.truncate(ESP_SIZE)
    run("mkfs.fat", "-F", "32", "-i", ids[1].hex[:8], "-n", "MAYOSEFI",
        volume, stdout=subprocess.DEVNULL)
    mount = work / "esp"
    mount.mkdir()
    run("mount", "-t", "vfat", "-o",
        "loop,nosuid,nodev,noexec,iocharset=iso8859-1,codepage=437,quiet", volume, mount)
    try:
        shutil.copytree(media / "disk-efi", mount / "EFI")
        shutil.copytree(media / "boot" / "grub" / "fonts", mount / "boot" / "grub" / "fonts")
        shutil.copytree(media / "boot" / "grub" / "themes", mount / "boot" / "grub" / "themes")
        shutil.copyfile(media / "boot" / "grub" / "menu.cfg", mount / "boot" / "grub" / "menu.cfg")
        tables = mount / ENV_PATH
        tables.mkdir()
        (tables / f"disk-{ids[0]}").write_text(f"{ids[0]}\n")
        (tables / "grub.cfg").write_text(boot_config(ids, themed=True))
        create_env(tables / "active.env", active_slot="A")
        create_env(tables / "trial.env")
    finally:
        run("umount", mount)
    return volume


def empty_target(name, confirmed):
    if os.geteuid() != 0:
        raise ValueError("writing a physical disk requires local administrator access")
    target = Path(name).resolve(strict=True)
    if str(target) != confirmed or target.parent != Path("/dev"):
        raise ValueError("confirm the exact resolved whole-disk device path")
    if output("lsblk", "-nr", "-o", "TYPE", target) != "disk":
        raise ValueError("destination must be a whole disk with no partitions")
    if output("blockdev", "--getro", target) != "0":
        raise ValueError("destination is read-only")
    if output("blockdev", "--getss", target) != str(SECTOR):
        raise ValueError("the preview requires 512-byte logical sectors")
    capacity = int(output("blockdev", "--getsize64", target))
    if capacity < TOTAL:
        raise ValueError("destination needs at least 4.1 GiB")
    return target, capacity


def scan():
    """Read metadata only. check() and install() separately require a zero scan."""
    result = []
    for line in output("lsblk", "-dnro", "NAME,TYPE").splitlines():
        fields = line.split()
        if len(fields) != 2 or fields[1] != "disk" or not re.fullmatch(r"[A-Za-z0-9_-]+", fields[0]):
            continue
        target = Path("/dev") / fields[0]
        try:
            result.append(candidate_info(target))
        except (OSError, ValueError, subprocess.CalledProcessError):
            result.append({"path": str(target), "model": "", "capacity": 0, "fingerprint": "",
                           "reason": "disk information unavailable", "max_home_mib": 0})
    return result


def candidate_info(target):
    if target.parent != Path("/dev") or target.resolve(strict=True) != target:
        raise ValueError("select the exact device path")
    device = target.stat()
    if not stat.S_ISBLK(device.st_mode):
        raise ValueError("destination is not a block device")
    sysfs = (Path("/sys/class/block") / target.name).resolve(strict=True)
    sequence = int((sysfs / "diskseq").read_text())
    capacity = int((sysfs / "size").read_text()) * SECTOR
    sector = int((sysfs / "queue/logical_block_size").read_text())
    model_path = sysfs / "device/model"
    model = model_path.read_text(errors="replace").strip() if model_path.is_file() else ""
    media = MEDIA.stat().st_dev
    origin = (Path("/sys/dev/block") / f"{os.major(media)}:{os.minor(media)}").resolve()
    reason = ""
    if device.st_rdev == media or sysfs in origin.parents:
        reason = "installer media"
    elif (sysfs / "ro").read_text().strip() != "0":
        reason = "read-only disk"
    elif sector != SECTOR:
        reason = "requires 512-byte logical sectors"
    elif capacity < TOTAL:
        reason = "insufficient capacity"
    elif output("lsblk", "-nr", "-o", "TYPE", target) != "disk":
        reason = "disk contains partitions or is in use"
    elif output("lsblk", "-dnro", "MOUNTPOINTS", target) or any((sysfs / "holders").iterdir()):
        reason = "disk is in use"
    identity = (str(target), device.st_rdev, str(sysfs), sequence, capacity, sector, model)
    return {"path": str(target), "model": model, "capacity": capacity, "reason": reason,
            "fingerprint": hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
            "max_home_mib": max(0, (capacity - FIXED) // MIB),
            "diskseq": sequence, "rdev": device.st_rdev}


def fresh(candidate):
    if candidate.get("reason") or not candidate.get("fingerprint"):
        raise ValueError("select an eligible disk")
    current = candidate_info(Path(candidate["path"]))
    if current["reason"] or any(current[key] != candidate.get(key)
                                for key in ("capacity", "fingerprint", "diskseq", "rdev")):
        raise ValueError("disk changed; rescan and confirm again")
    return current


def pin(disk, target, capacity, candidate):
    """Bind the selection to the open file, including same-name hotplug."""
    fd = disk.fileno()
    info = os.fstat(fd)
    if not stat.S_ISBLK(info.st_mode) or info.st_rdev != target.stat().st_rdev:
        raise ValueError("destination is not the selected block device")
    # Linux x86-64 BLKGETSIZE64, BLKSSZGET, BLKROGET, BLKGETDISKSEQ.
    def read_number(command, size):
        return int.from_bytes(fcntl.ioctl(fd, command, bytes(size)), sys.byteorder)
    if (read_number(0x80081272, 8) != capacity or read_number(0x1268, 4) != SECTOR
            or read_number(0x125e, 4) != 0):
        raise ValueError("disk geometry or write protection changed")
    if candidate is not None and (candidate["rdev"] != info.st_rdev
                                  or read_number(0x80081280, 8) != candidate["diskseq"]):
        raise ValueError("disk changed; rescan and confirm again")


def verify_media(progress=None):
    expected = (MEDIA / "root.sha256").read_text().strip()
    os.close(verified(BUNDLE, expected, compressed=False, progress=meter(progress, "verify")))


def check(candidate, progress=None):
    current = fresh(candidate)
    target, capacity = empty_target(current["path"], current["path"])
    fd = os.open(target, os.O_RDONLY | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as disk:
        pin(disk, target, capacity, current)
        ensure_empty(disk, target, capacity, meter(progress, "scan"))
        pin(disk, target, capacity, current)


def ensure_empty(disk, target, capacity, notify=None):
    if not stat.S_ISBLK(os.fstat(disk.fileno()).st_mode):
        raise ValueError("destination is not a block device")
    print(f"Scanning {target} for existing data before installation", flush=True)
    disk.seek(0)
    if notify:
        notify(0)
    zero = bytes(4 * MIB)
    checked = 0
    next_progress = 25
    while checked < capacity:
        count = min(len(zero), capacity - checked)
        block = disk.read(count)
        if len(block) != count:
            raise OSError("could not read the entire destination; installation stopped before writing")
        if block != zero[:count]:
            raise ValueError("destination has existing data; left untouched. For VMware or QEMU, attach a newly created blank virtual disk.")
        checked += count
        if notify:
            notify(checked, capacity)
        if checked * 100 >= capacity * next_progress:
            print(f"Disk check: {next_progress}%", flush=True)
            next_progress += 25


def verify_partition(source, disk, offset, label, notify=None):
    disk.seek(offset)
    size = source.stat().st_size
    checked = 0
    next_progress = 25
    print(f"Verifying {label}", flush=True)
    with source.open("rb") as image:
        for block in iter(lambda: image.read(MIB), b""):
            if disk.read(len(block)) != block:
                raise OSError(f"{label} readback failed")
            checked += len(block)
            if notify:
                notify(checked, size)
            if checked * 100 >= size * next_progress:
                print(f"{label} check: {next_progress}%", flush=True)
                next_progress += 25


def install(candidate, home_mib, confirmation, progress, *, password, confirm_password):
    """Only the explicit GUI confirmation can start a fresh graphical install."""
    candidate = dict(candidate)
    path = candidate["path"]
    if confirmation not in (f"INSTALL {path}", f"INSTALL {Path(path).name}"):
        raise ValueError("installation confirmation did not match")
    plan(candidate, home_mib)
    current = fresh(candidate)
    hashed = password_hash(password, confirm_password)
    args = argparse.Namespace(target=path, confirm=path, media=MEDIA, bundle=BUNDLE,
                              sha256=(MEDIA / "root.sha256").read_text().strip())
    install_media(args, home_mib=home_mib, candidate=current, hashed=hashed, progress=progress)


def install_media(args, *, home_mib=DATA_SIZE // MIB, candidate=None, hashed=None, progress=None):
    target, capacity = empty_target(args.target, args.confirm)
    if target.stat().st_rdev == args.media.stat().st_dev:
        raise ValueError("destination is the booted installer media")
    plan({"capacity": capacity}, home_mib)
    payload = verified(args.bundle, args.sha256, compressed=False, progress=meter(progress, "verify", 0, 10))
    try:
        if candidate is not None:
            fresh(candidate)
        fd = os.open(target, os.O_RDWR | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, "r+b") as disk, tempfile.TemporaryDirectory() as scratch:
            pin(disk, target, capacity, candidate)
            ensure_empty(disk, target, capacity, meter(progress, "scan", 10, 30))
            password = hashed if hashed is not None else admin_hash(retry=True)
            meter(progress, "prepare", 30, 30)(0)
            work = Path(scratch)
            ids = [uuid.uuid4() for _ in range(5)]
            table = work / "gpt.img"
            table.touch()
            starts = partition_image(table, capacity, ids, home_mib)
            esp = media_esp(work, ids, args.media)
            home = data_image(work, password, home_mib, oobe=candidate is not None)
            headers = boot_headers(table, args.media)
            pin(disk, target, capacity, candidate)
            write_contents(disk, starts, payload, args.sha256, esp, home, progress)
            pin(disk, target, capacity, candidate)
            publish_gpt(disk, capacity, headers, progress)
            pin(disk, target, capacity, candidate)
    finally:
        os.close(payload)
    run("sfdisk", "--verify", target, stdout=subprocess.DEVNULL)
    print(f"MayOS Linux installed on {target}", flush=True)
    meter(progress, "done")(100)


def boot_headers(table, media):
    with table.open("rb") as image:
        front = image.read(MIB)
        image.seek(-MIB, os.SEEK_END)
        back = image.read(MIB)
    if len(front) != MIB or len(back) != MIB:
        raise ValueError("incomplete GPT data")
    bios_mbr = media / "bios-mbr"
    bios_core = media / "bios-core"
    if bios_mbr.is_file() != bios_core.is_file():
        raise ValueError("incomplete BIOS boot data")
    if bios_mbr.is_file():
        mbr, core = bios_mbr.read_bytes(), bios_core.read_bytes()
        start = 34 * SECTOR
        if len(mbr) != 440 or not 0 < len(core) <= MIB - start or any(front[start:]):
            raise ValueError("invalid BIOS boot data or GPT reserved area")
        front = mbr + front[440:start] + core + front[start + len(core):]
    return front, back


def write_contents(disk, starts, payload, digest, esp, home, progress):
    print("Writing and verifying the MayOS Linux64 system", flush=True)
    copy_slot(payload, disk, digest, starts[1], sparse=True, compressed=False,
              notify=meter(progress, "system", 32, 64))
    print("Writing EFI boot files and the user data partition", flush=True)
    copy_small(esp, disk, starts[0], meter(progress, "efi", 64, 67))
    copy_small(home, disk, starts[3], meter(progress, "home", 67, 80))
    disk.flush()
    os.fsync(disk.fileno())
    verify_partition(esp, disk, starts[0], "EFI system partition", meter(progress, "readback", 80, 82))
    verify_partition(home, disk, starts[3], "User data partition", meter(progress, "readback", 82, 97))


def publish_gpt(disk, capacity, headers, progress):
    # The caller must have successfully verified root, EFI and /home first.
    print("Writing and verifying the GPT partition table", flush=True)
    meter(progress, "gpt")(98)
    front, back = headers
    disk.seek(capacity - MIB)
    disk.write(back)
    disk.seek(0)
    disk.write(front)
    disk.flush()
    os.fsync(disk.fileno())
    for offset, block in ((0, front), (capacity - MIB, back)):
        disk.seek(offset)
        if disk.read(len(block)) != block:
            raise OSError("GPT readback failed")


def provision(args):
    path = Path(args.output).absolute()
    if path.exists() or path.is_symlink():
        raise ValueError("output already exists; choose a new disk image")
    payload = verified(args.bundle, args.sha256)
    password = None if args.locked_admin else admin_hash()
    ids = [uuid.uuid4() for _ in range(5)]
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
    created = False
    try:
        with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
            work = Path(scratch)
            esp = build_esp(work, ids)
            home = data_image(work, password)
            descriptor = os.open(path, flags, 0o600)
            created = True
            with os.fdopen(descriptor, "r+b") as disk:
                starts = partition_image(path, TOTAL, ids)
                copy_small(esp, disk, starts[0])
                copy_slot(payload, disk, args.sha256, starts[1], sparse=True)
                copy_small(home, disk, starts[3])
                disk.flush()
                os.fsync(disk.fileno())
            run("sfdisk", "--verify", path, stdout=subprocess.DEVNULL)
    except BaseException:
        if created:
            path.unlink(missing_ok=True)
        raise
    finally:
        os.close(payload)
    print(f"Created bootable MayOS Linux disk: {path}", flush=True)


def deploy(args):
    target, capacity = empty_target(args.target, args.confirm)
    source = Path(args.image)
    with source.open("rb") as image:
        info = os.fstat(image.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != TOTAL or capacity < TOTAL:
            raise ValueError("invalid installer image or insufficient disk capacity")
        table = json.loads(output("sfdisk", "--json", source))["partitiontable"]
        validate_layout(table, info.st_size)
        if hashlib.file_digest(image, "sha256").hexdigest() != args.sha256:
            raise ValueError("installer disk SHA-256 mismatch")
        fd = os.open(target, os.O_RDWR | os.O_EXCL | os.O_CLOEXEC)
        with os.fdopen(fd, "r+b") as disk:
            ensure_empty(disk, target, capacity)
            disk.seek(0)
            image.seek(0)
            actual = hashlib.sha256()
            for block in iter(lambda: image.read(MIB), b""):
                actual.update(block)
                if not block.strip(b"\0"):
                    disk.seek(len(block), os.SEEK_CUR)
                else:
                    disk.write(block)
            disk.flush()
            os.fsync(fd)
            disk.seek(0)
            readback = hashlib.sha256()
            remaining = TOTAL
            while remaining:
                block = disk.read(min(MIB, remaining))
                if not block:
                    raise OSError("short read while verifying installed disk")
                readback.update(block)
                remaining -= len(block)
            if actual.hexdigest() != args.sha256 or readback.digest() != actual.digest():
                raise OSError("installer disk readback failed")
    if capacity != TOTAL:
        run("sfdisk", "--relocate", "gpt-bak-std", target)
    run("sfdisk", "--verify", target)
    print(f"MayOS Linux installed on {target}", flush=True)


def cmdline():
    values = {}
    for word in Path("/proc/cmdline").read_text().split():
        key, equal, value = word.partition("=")
        if equal and key in {"root", "mayos.disk", "mayos.slot", "mayos.esp", "mayos.data"}:
            if key in values:
                raise ValueError("duplicate installed boot option")
            values[key] = value
    return values


def part(uuid_text):
    key = str(uuid.UUID(uuid_text))
    symlink = Path("/dev/disk/by-partuuid") / key
    try:
        return symlink.resolve(strict=True)
    except FileNotFoundError:
        # The low-memory console starts without coldplugging every device.
        matches = output("blkid", "-c", "/dev/null", "-t", f"PARTUUID={key}", "-o", "device").splitlines()
        if len(matches) != 1:
            raise ValueError(f"partition {key} is missing or ambiguous")
        return Path(matches[0]).resolve(strict=True)


def installed(*, with_slot_ids=False):
    values = cmdline()
    required = {"root", "mayos.disk", "mayos.slot", "mayos.esp", "mayos.data"}
    if not required <= values.keys() or not values["root"].startswith("PARTUUID="):
        raise ValueError("boot from the installed MayOS Linux disk")
    slot = values["mayos.slot"]
    if slot not in ("A", "B"):
        raise ValueError("invalid installed slot")
    disk_id = str(uuid.UUID(values["mayos.disk"]))
    root = part(values["root"].split("=", 1)[1])
    esp = part(values["mayos.esp"])
    data = part(values["mayos.data"])
    if root.stat().st_rdev != Path("/").stat().st_dev or data.stat().st_rdev != Path("/home").stat().st_dev:
        raise ValueError("boot options do not identify the mounted root and user-data partitions")
    parent = output("lsblk", "-dnro", "PKNAME", root)
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", parent):
        raise ValueError("unsupported boot-disk parent")
    disk = Path("/dev") / parent
    table = json.loads(output("sfdisk", "--json", disk))["partitiontable"]
    partitions = table["partitions"]
    validate_layout(table, int(output("blockdev", "--getsize64", disk)))
    if table["id"].lower() != disk_id:
        raise ValueError("installed MayOS Linux GPT layout does not match")
    paths = [Path(row["node"]).resolve(strict=True) for row in partitions]
    root_index = 1 if slot == "A" else 2
    if (paths[0], paths[root_index], paths[3]) != (esp, root, data):
        raise ValueError("installed partition identities do not match")
    spare = paths[3 - root_index]
    if output("blockdev", "--getsize64", spare) != str(SLOT_SIZE):
        raise ValueError("unexpected inactive root slot size")
    result = (disk_id, slot, esp, spare)
    return (*result, slot_ids(table)) if with_slot_ids else result


def grub_env(directory, name):
    path = directory / f"{name}.env"
    if not path.is_file() or path.is_symlink() or path.stat().st_size != 1024:
        raise ValueError("invalid GRUB slot state")
    pairs = output("grub-editenv", path, "list")
    fields = {"active": {"active_slot"}, "trial": {"trial_slot", "attempted_slot"}}[name]
    state = {}
    for line in pairs.splitlines():
        key, sep, value = line.partition("=")
        if not sep or key not in fields or key in state or value not in {"", "A", "B"}:
            raise ValueError("invalid GRUB slot assignment")
        state[key] = value
    return state


def update_status(running, confirmed, trial):
    """Describe the observed slots, not why firmware selected the running slot."""
    pending = trial.get("trial_slot") or None
    attempted = trial.get("attempted_slot") or None
    if pending and (pending == confirmed or attempted):
        raise ValueError("conflicting GRUB trial state; no action taken")
    if running != confirmed:
        if attempted == running:
            state = "trial_running"
            guidance = "Check boot and your applications before deciding whether to confirm."
        else:
            state = "unconfirmed_boot"
            guidance = "This slot has no matching recorded trial. Select the confirmed slot to manage updates."
    elif pending:
        state = "trial_queued"
        guidance = "A trial is queued for the next boot. The confirmed slot has not changed."
    elif attempted == confirmed:
        state = "confirmed_with_trial_record"
        guidance = "The running slot is confirmed, but a trial record remains. Review it before clearing."
    elif attempted:
        state = "confirmed_after_trial"
        guidance = "The confirmed slot is running again. Review the trial before deciding whether to discard it."
    else:
        state = "confirmed"
        guidance = "No trial is pending."
    if HARDWARE:
        guidance = "This hardware preview supports status only; confirmation, staging and discard are disabled."
    return {"schema_version": 1, "edition": "hardware-preview" if HARDWARE else "standard",
            "running": running, "confirmed": confirmed, "pending": pending,
            "attempted": attempted, "state": state, "guidance": guidance}


def replace_env(directory, name, **values):
    temporary = directory / f"{name}.new"
    temporary.unlink(missing_ok=True)
    create_env(temporary, **values)
    with temporary.open("rb") as stream:
        os.fsync(stream.fileno())
    os.replace(temporary, directory / f"{name}.env")
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# R1: an A/B restore point, NOT a backup of user files or a feature-patch activator.
# In particular, never take a raw hash of the writable, running root as a seal.
SNAP_NAME = "restore-point-v1.json"
SNAP_SCHEMA = "MayOS/Linux64/RestorePoint/v1"
SNAP_CLIENT_MARKER = b'# MAYOS_AB_RESTORE_POINT_V1\n'
# MAYOS_AB_RESTORE_POINT_V1
SNAP_ANCHORS = ("etc/mayos-linux-release", "boot/mayos-linux", "boot/mayos-initrd",
                "usr/bin/mayos-desktop")
SNAP_LIMIT = 8192


def other(slot):
    if slot not in ("A", "B"):
        raise ValueError("invalid system slot")
    return "B" if slot == "A" else "A"


def slot_ids(table):
    return {label: str(uuid.UUID(table["partitions"][i]["uuid"]))
            for i, label in ((1, "A"), (2, "B"))}


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def snap_json(obj):
    return (json.dumps(obj, separators=(",", ":"), ensure_ascii=True, sort_keys=True,
                       allow_nan=False) + "\n").encode("ascii")


def load_snapshot(directory, disk, ids):
    try:
        fd = os.open(directory / SNAP_NAME, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= SNAP_LIMIT:
            raise ValueError("invalid restore-point record; refusing changes")
        raw = f.read(SNAP_LIMIT + 1)
    try:
        box = json.loads(raw.decode("ascii"))
        value = box["record"]
        valid = (type(box) is dict and set(box) == {"record", "sha256"} and
                 raw == snap_json(box) and hashlib.sha256(snap_json(value)).hexdigest() == box["sha256"] and
                 type(value) is dict and set(value) == {"schema", "id", "disk", "parts", "retained",
                    "release", "anchors", "origin", "phase", "whole_slot_sha256"} and
                 value["schema"] == SNAP_SCHEMA and value["disk"] == disk and value["parts"] == ids and
                 str(uuid.UUID(value["id"])) == value["id"] and value["retained"] in ("A", "B") and
                 isinstance(value["release"], str) and 0 < len(value["release"]) <= 63 and
                 BUILD_VERSION.fullmatch(value["release"]) and
                 value["origin"] in ("pre-update", "adopted-at-confirm") and
                 type(value["anchors"]) is dict and set(value["anchors"]) == set(SNAP_ANCHORS) and
                 all(isinstance(v, str) and re.fullmatch(r"[a-f0-9]{64}", v) for v in value["anchors"].values()))
        phase, seal = value["phase"], value["whole_slot_sha256"]
        valid = valid and ((phase == "prepared" and seal is None) or
                           (phase in ("sealed", "restore-intent") and isinstance(seal, str) and
                            re.fullmatch(r"[a-f0-9]{64}", seal)))
        if not valid:
            raise ValueError("invalid record")
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, AttributeError) as exc:
        raise ValueError("restore-point record invalid, damaged or for another disk; no change") from exc
    return value


def save_snapshot(directory, value):
    # One bounded, read-backed record on the same ESP, no pointers into /home.
    # SHA-256 detects accidental damage; this is NOT a signature against a local administrator.
    data = snap_json({"record": value, "sha256": hashlib.sha256(snap_json(value)).hexdigest()})
    if len(data) > SNAP_LIMIT:
        raise ValueError("restore-point record too large")
    fd, name = tempfile.mkstemp(prefix="rp-", suffix=".tmp", dir=directory)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w+b") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.seek(0)
            if f.read(SNAP_LIMIT + 1) != data:
                raise OSError("restore-point write/readback disagreement")
        os.replace(temp, directory / SNAP_NAME)
        sync_directory(directory)
        if load_snapshot(directory, value["disk"], value["parts"]) != value:
            raise OSError("could not verify published restore point")
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def fixed_root_file(root, relative):
    # Only constant paths under the selected system slot. No symlinks, mount escapes or special files.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    parent = os.open(root, flags | os.O_DIRECTORY)
    dev = os.fstat(parent).st_dev
    try:
        pieces = relative.split("/")
        for piece in pieces[:-1]:
            child = os.open(piece, flags | os.O_DIRECTORY, dir_fd=parent)
            os.close(parent)
            parent = child
            if os.fstat(parent).st_dev != dev:
                raise ValueError("unexpected mounted system subdirectory")
        fd = os.open(pieces[-1], flags | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_dev != dev or st.st_uid != 0 or
                    st.st_mode & 0o022 or not 0 < st.st_size <= 256 * MIB):
                raise ValueError("unexpected type, size or ownership of system anchor")
            yield f, st
    finally:
        os.close(parent)


def anchors(root):
    sums, release = {}, None
    for path in SNAP_ANCHORS:
        with fixed_root_file(root, path) as (f, before):
            if path == "etc/mayos-linux-release":
                raw = f.read(65)
                release = raw.decode("ascii").removesuffix("\n")
                if (len(raw) > 64 or raw != (release + "\n").encode("ascii") or
                        not BUILD_VERSION.fullmatch(release)):
                    raise ValueError("unrecognized system release in retained slot")
                sums[path] = hashlib.sha256(raw).hexdigest()
            else:
                h, left = hashlib.sha256(), before.st_size
                while left:
                    block = f.read(min(MIB, left))
                    if not block:
                        raise ValueError("short read of a system anchor")
                    h.update(block)
                    left -= len(block)
                sums[path] = h.hexdigest()
            now = os.fstat(f.fileno())
            if (now.st_size, now.st_mtime_ns, now.st_ctime_ns) != (
                    before.st_size, before.st_mtime_ns, before.st_ctime_ns):
                raise ValueError("retained system anchor changed while reading")
    return release, sums


def has_snapshot_client(root):
    # The *trusted, already image-verified* new system must know how to seal a prepared checkpoint.
    # This marker is a format compatibility check, not an authenticity check.
    with fixed_root_file(root, "usr/sbin/mayos-linux-update") as (f, st):
        if st.st_size > MIB:
            raise ValueError("unexpected size of the installed system updater")
        return SNAP_CLIENT_MARKER in f.read(MIB + 1).splitlines(keepends=True)


def require_snapshot_client(root):
    if not has_snapshot_client(root):
        raise ValueError("candidate lacks the restore-point v1 client; trial not scheduled")


def make_snapshot(disk, ids, retained, origin, root):
    release, stamps = anchors(root)
    return {"schema": SNAP_SCHEMA, "id": str(uuid.uuid4()), "disk": disk, "parts": ids,
            "retained": retained, "release": release, "anchors": stamps, "origin": origin,
            "phase": "prepared", "whole_slot_sha256": None}


def permit_replacement(old, requested):
    if old is None and requested is not None:
        raise ValueError("there is no matching previous restore point to replace")
    if old is not None and old["id"] != requested:
        raise ValueError("a restore point is reserved; inspect snapshot-status, then explicitly "
                         "supply --replace-snapshot ID only if the next upgrade may reuse that slot")


def inactive_identity(device, part_id):
    info = device.stat()
    if (not stat.S_ISBLK(info.st_mode) or part(part_id).stat().st_rdev != info.st_rdev or
            info.st_rdev in (Path("/").stat().st_dev, Path("/home").stat().st_dev)):
        raise ValueError("retained slot is not the expected inactive system partition")
    return info.st_rdev


@contextmanager
def writable_candidate(device, part_id):
    # Only the validated inactive root slot, never the old root or user-data partition.
    wanted = inactive_identity(device, part_id)
    fd = os.open(device, os.O_RDWR | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, "r+b") as target:
        info = os.fstat(fd)
        if (not stat.S_ISBLK(info.st_mode) or info.st_rdev != wanted or
                int.from_bytes(fcntl.ioctl(fd, 0x80081272, bytes(8)), sys.byteorder) != SLOT_SIZE):
            raise ValueError("inactive write target changed; no write")
        yield target


@contextmanager
def whole_slot_seal(device, part_id):
    """Exclusive READ-ONLY claim over the unmounted retained partition until the caller commits."""
    wanted = inactive_identity(device, part_id)
    fd = os.open(device, os.O_RDONLY | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, "rb", buffering=0) as f:
        info = os.fstat(fd)
        if (not stat.S_ISBLK(info.st_mode) or info.st_rdev != wanted or
                int.from_bytes(fcntl.ioctl(fd, 0x80081272, bytes(8)), sys.byteorder) != SLOT_SIZE):
            raise ValueError("retained slot identity or length changed")
        digest, remaining = hashlib.sha256(), SLOT_SIZE
        while remaining:
            chunk = f.read(min(MIB, remaining))
            if not chunk:
                raise OSError("short read hashing the retained system slot")
            digest.update(chunk)
            remaining -= len(chunk)
        if f.read(1) or inactive_identity(device, part_id) != wanted:
            raise ValueError("size or identity changed during snapshot seal")
        yield digest.hexdigest()


def confirm_with_snapshot(settings, rec, disk, ids, active, running, spare):
    if rec is not None and rec["phase"] == "restore-intent":
        if rec["retained"] != running or (rec["release"], rec["anchors"]) != anchors(Path("/")):
            raise ValueError("running system does not match the explicitly requested restore")
        replace_env(settings, "active", active_slot=running)
        replace_env(settings, "trial")
        return "MayOS Linux: recovered system confirmed; user partition was not restored or erased"
    if rec is not None and rec["retained"] != active:
        raise ValueError("restore point and confirmed system disagree")
    inactive_identity(spare, ids[active])
    with mounted(spare, "ext4", "ro,noload,nodev,nosuid,noexec", "/run") as prior:
        if hardware_root(prior / "etc/mayos/edition"):
            raise ValueError("restore points cannot cross editions")
        if rec is None:  # A pre-R1 updater can stage this new client. Do not claim a pre-update capture.
            if has_snapshot_client(prior):
                raise ValueError("R1 source has no expected checkpoint; confirmation refused")
            if version(prior / "etc/mayos-linux-release") >= version(Path("/etc/mayos-linux-release")):
                raise ValueError("unrecorded trial is not a forward update; no implicit rollback")
            rec = make_snapshot(disk, ids, active, "adopted-at-confirm", prior)
        elif (rec["release"], rec["anchors"]) != anchors(prior):
            raise ValueError("protected system boot anchors changed; no confirmation")
    with whole_slot_seal(spare, ids[active]) as digest:
        if rec["phase"] == "sealed" and rec["whole_slot_sha256"] != digest:
            raise ValueError("retained slot no longer matches the previous seal")
        save_snapshot(settings, dict(rec, phase="sealed", whole_slot_sha256=digest))
        # Seal is durable before changing active. If interrupted here, the previous root stays bootable.
        replace_env(settings, "active", active_slot=running)
        replace_env(settings, "trial")
    return "MayOS Linux: upgrade confirmed; retained system restore-point ID: " + rec["id"]


def request_rollback(settings, rec, requested, active, trial, inactive):
    if (rec is None or rec["id"] != requested or rec["phase"] not in ("sealed", "restore-intent")
            or rec["retained"] != other(active) or any(trial.values())):
        raise ValueError("no matching sealed restore point, or GRUB has an unresolved trial")
    with whole_slot_seal(inactive, rec["parts"][rec["retained"]]) as digest:
        if rec["whole_slot_sha256"] != digest:
            raise ValueError("full-slot SHA-256 mismatch; boot selection was not changed")
        # Persist intent BEFORE queueing a one-boot trial. Never force a permanent rollback.
        save_snapshot(settings, dict(rec, phase="restore-intent"))
        replace_env(settings, "trial", trial_slot=rec["retained"])
    return "MayOS Linux: recovery trial queued. Reboot, inspect the old system, then explicitly confirm."


def snapshot_report(rec, active, trial):
    if rec is None:
        return {"schema_version": 1, "state": "none", "verified_this_read": False}
    retained = rec["retained"]
    if rec["phase"] == "prepared":
        state = "reserved-not-sealed"
    elif rec["phase"] == "sealed":
        if active == retained:
            state = "previous-system-sealed-before-switch"
        else:
            state = "available" if not any(trial.values()) else "check-trial-state"
    elif active == retained:
        state = "recovered-confirmed" if not any(trial.values()) else "confirmation-cleanup-pending"
    elif trial.get("trial_slot") == retained:
        state = "recovery-queued"
    elif trial.get("attempted_slot") == retained:
        state = "recovery-attempt-recorded"
    else:
        state = "recovery-request-not-queued-or-discarded"
    return {"schema_version": 1, "state": state, "id": rec["id"], "origin": rec["origin"],
            "retained": retained, "confirmed": active, "release": rec["release"],
            "whole_slot_sha256": rec["whole_slot_sha256"], "verified_this_read": False}


def upgrade(args):
    if HARDWARE and args.action != "status":
        raise ValueError("hardware preview has no signed upgrade channel; only status is available")
    if os.geteuid() != 0:
        raise ValueError("system upgrades require local administrator access")
    report, notice = None, None
    with acquire_update_lock() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        disk, slot, esp, spare, ids = installed(with_slot_ids=True)
        with tempfile.TemporaryDirectory(prefix="mayos-linux-", dir="/run") as scratch:
            mount = Path(scratch)
            settings = mount / ENV_PATH
            options = "nodev,nosuid,noexec,umask=077"
            if args.action in ("status", "snapshot-status"):
                options = "ro," + options
            run("mount", "-t", "vfat", "-o", options, esp, mount)
            try:
                if (settings / f"disk-{disk}").read_text().strip() != disk:
                    raise ValueError("boot disk marker mismatch")
                active = grub_env(settings, "active").get("active_slot")
                trial = grub_env(settings, "trial")
                if active not in {"A", "B"}:
                    raise ValueError("no confirmed slot")
                rec = (load_snapshot(settings, disk, ids)
                       if args.action not in ("status", "discard") else None)
                if args.action == "status":
                    report = update_status(slot, active, trial)
                elif args.action == "snapshot-status":
                    report = snapshot_report(rec, active, trial)
                    report["boot"] = update_status(slot, active, trial)
                elif args.action == "rollback":
                    if slot != active:
                        raise ValueError("restart the confirmed system before requesting recovery")
                    notice = request_rollback(settings, rec, args.id, active, trial, spare)
                elif args.action == "confirm":
                    if slot == active or trial.get("trial_slot") or trial.get("attempted_slot") != slot:
                        raise ValueError("confirm from the started trial slot")
                    notice = confirm_with_snapshot(settings, rec, disk, ids, active, slot, spare)
                elif args.action == "discard":
                    if slot != active:
                        raise ValueError("restart into the confirmed slot before discarding")
                    replace_env(settings, "trial")
                    notice = "MayOS Linux: trial discarded; any retained system slot was left untouched"
                else:
                    if slot != active or any(trial.values()):
                        raise ValueError("boot confirmed slot and resolve pending trial first")
                    permit_replacement(rec, args.replace_snapshot)
                    payload = verified(args.bundle, args.sha256)
                    try:
                        checkpoint = make_snapshot(disk, ids, active, "pre-update", Path("/"))
                        with writable_candidate(spare, ids[other(active)]) as target:
                            save_snapshot(settings, checkpoint)
                            copy_slot(payload, target, args.sha256)
                    finally:
                        os.close(payload)
                    with tempfile.TemporaryDirectory(prefix="mayos-candidate-", dir="/run") as directory:
                        candidate = Path(directory)
                        run("mount", "-t", "ext4", "-o", "ro,noload,nodev,nosuid,noexec", spare, candidate)
                        try:
                            if hardware_root(candidate / "etc/mayos/edition"):
                                raise ValueError("cannot switch editions using a bundle")
                            require_snapshot_client(candidate)
                            release = candidate / "etc/mayos-linux-release"
                            if version(release) <= version(Path("/etc/mayos-linux-release")):
                                raise ValueError("installed update must be newer")
                            for name in ("boot/mayos-linux", "boot/mayos-initrd", "usr/bin/mayos-desktop"):
                                if not (candidate / name).is_file():
                                    raise ValueError("candidate is missing a required boot file")
                        finally:
                            run("umount", candidate)
                    replace_env(settings, "trial", trial_slot="B" if slot == "A" else "A")
                    notice = ("MayOS Linux: trial queued; previous system slot reserved as " +
                              checkpoint["id"] + "; reboot, inspect the trial, then confirm")
            finally:
                run("umount", mount)
    # A failed read or unmount must not emit a successful machine-readable report.
    if notice is not None:
        print(notice, flush=True)
    if report is not None:
        if args.action == "snapshot-status" and not args.json:
            print("Restore point: " + report["state"])
            if "id" in report:
                print(f"ID: {report['id']}  Retained: {report['retained']}  Version: {report['release']}")
                print("Full-slot digest: " + (report["whole_slot_sha256"] or "not sealed"))
            print("Status is metadata only. Requesting recovery rechecks the retained slot.")
        elif args.json:
            print(json.dumps(report, sort_keys=True))
        else:
            print(f"Running: {report['running']}  Confirmed: {report['confirmed']}  "
                  f"Pending: {report['pending'] or '-'}  Attempted: {report['attempted'] or '-'}")
            print(report["guidance"])


@contextmanager
def mounted(device, filesystem, options, parent):
    with tempfile.TemporaryDirectory(prefix="mayos-upgrade-", dir=parent) as directory:
        path = Path(directory)
        run("mount", "-t", filesystem, "-o", options, device, path)
        try:
            yield path
        finally:
            run("umount", path)


def media_recovery_target(target, media=None, *, inspect_only=False):
    if HARDWARE:
        raise ValueError("hardware preview is for fresh installations on blank disks only")
    if os.geteuid() != 0:
        raise ValueError("system upgrades require local administrator access")
    disk = Path(target).resolve(strict=True)
    if disk.parent != Path("/dev") or str(disk) != target or output("lsblk", "-dnro", "TYPE", disk) != "disk":
        raise ValueError("select an exact whole disk path")
    if not inspect_only and output("blockdev", "--getro", disk) != "0":
        raise ValueError("destination is read-only")
    table = json.loads(output("sfdisk", "--json", disk))["partitiontable"]
    rows = table.get("partitions", [])
    validate_layout(table, int(output("blockdev", "--getsize64", disk)))
    disk_id = str(uuid.UUID(table["id"]))
    partitions = [Path(row["node"]).resolve(strict=True) for row in rows]
    if len(set(partitions)) != 4 or any(
            output("lsblk", "-dnro", "PKNAME", partition) != disk.name for partition in partitions):
        raise ValueError("partition identities do not match the selected disk")
    if media is not None and media.stat().st_dev in {device.stat().st_rdev for device in (disk, *partitions)}:
        raise ValueError("destination contains the booted installer media")
    run("sfdisk", "--verify", disk, stdout=subprocess.DEVNULL)
    mounted_devices = {line.split()[2] for line in
                       Path("/proc/self/mountinfo").read_text(errors="surrogateescape").splitlines()}
    for node in (disk, *partitions):
        dev = node.stat().st_rdev
        if f"{os.major(dev)}:{os.minor(dev)}" in mounted_devices:
            raise ValueError("a target partition is in use; boot a separate installer/rescue environment")
    return disk, disk_id, partitions, slot_ids(table)


def acquire_update_lock():
    if os.geteuid() != 0:
        raise ValueError("system upgrades require local administrator access")
    # The installed client has a writable /run. In the stock ISO chroot /run is read-only
    # squashfs and /tmp is tmpfs. Never follow an attacker-owned file or shared-tmp symlink.
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open("/run/mayos-linux-update.lock", flags, 0o600)
    except OSError as err:
        if err.errno != errno.EROFS:
            raise
        private = "/tmp/mayos-ab-recovery-root"
        try:
            os.mkdir(private, 0o700)
        except FileExistsError:
            pass
        parent = os.open(private, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            st = os.fstat(parent)
            if st.st_uid != 0 or stat.S_IMODE(st.st_mode) != 0o700:
                raise ValueError("unsafe offline update lock directory")
            fd = os.open("updater.lock", flags, 0o600, dir_fd=parent)
        finally:
            os.close(parent)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_nlink != 1 or st.st_mode & 0o022:
        os.close(fd)
        raise ValueError("unsafe update lock")
    return os.fdopen(fd, "r+b")


def snapshot_media(args):
    # No disk discovery, formatting, OS installation, writes to root slots or automatic mount of /home.
    notice = None
    with acquire_update_lock() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        inspect_only = args.action == "snapshot-status-media"
        _disk, disk_id, partitions, ids = media_recovery_target(args.target, inspect_only=inspect_only)
        mode = "ro" if inspect_only else "rw"
        with mounted(partitions[0], "vfat", mode + ",nodev,nosuid,noexec,umask=077", "/tmp") as boot:
            settings = boot / ENV_PATH
            if (settings / f"disk-{disk_id}").read_text().strip() != disk_id:
                raise ValueError("boot disk marker mismatch")
            active = grub_env(settings, "active").get("active_slot")
            trial = grub_env(settings, "trial")
            if active not in ("A", "B"):
                raise ValueError("invalid confirmed system")
            rec = load_snapshot(settings, disk_id, ids)
            if args.action == "snapshot-status-media":
                notice = json.dumps(snapshot_report(rec, active, trial), sort_keys=True)
            else:
                spare = partitions[2] if active == "A" else partitions[1]
                notice = request_rollback(settings, rec, args.id, active, trial, spare)
    print(notice, flush=True)


def upgrade_media(args):
    with acquire_update_lock() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        disk, disk_id, partitions, ids = media_recovery_target(args.target, args.media)
        esp, slot_a, slot_b, _home = partitions
        with mounted(esp, "vfat", "nodev,nosuid,noexec,umask=077", "/tmp") as boot:
            settings = boot / ENV_PATH
            if (settings / f"disk-{disk_id}").read_text().strip() != disk_id:
                raise ValueError("boot disk marker mismatch")
            active = grub_env(settings, "active").get("active_slot")
            trial = grub_env(settings, "trial")
            if active not in {"A", "B"} or any(trial.values()):
                raise ValueError("boot the confirmed system and resolve the previous trial before upgrading")
            old = load_snapshot(settings, disk_id, ids)
            replace = args.replace_snapshot
            if old is not None and replace is None and sys.stdin.isatty():
                print(f"The previous restore point is {old['id']} (system {old['release']}).")
                replace = input("This upgrade may replace that restore point. Type its full ID or cancel: ")
            permit_replacement(old, replace)
            active_root, spare = (slot_a, slot_b) if active == "A" else (slot_b, slot_a)
            next_slot = "B" if active == "A" else "A"
            with mounted(active_root, "ext4", "ro,noload,nodev,nosuid,noexec", "/tmp") as current:
                if hardware_root(current / "etc/mayos/edition"):
                    raise ValueError("cannot switch editions using an ISO upgrade")
                checkpoint = make_snapshot(disk_id, ids, active, "pre-update", current)
                installed_release = current / "etc/mayos-linux-release"
                next_release = Path("/etc/mayos-linux-release")
                if version(next_release) <= version(installed_release):
                    raise ValueError("the ISO must contain a newer system than the confirmed slot")
                print(f"Disk: {disk}  Confirmed: {active}  Upgrade target: {spare} (slot {next_slot})")
                print(f"Version: {installed_release.read_text().strip()} -> {next_release.read_text().strip()}")
            for name in ("boot/mayos-linux", "boot/mayos-initrd", "usr/bin/mayos-desktop"):
                if not (Path("/") / name).is_file():
                    raise ValueError("candidate is missing a required boot file")
            if input(f"Type UPGRADE {disk.name} to write the inactive slot: ") != f"UPGRADE {disk.name}":
                raise ValueError("upgrade confirmation did not match")
            print("Checking the ISO payload SHA-256...", flush=True)
            payload = verified(args.bundle, args.sha256, compressed=False)
            try:
                # The old root is already offline, so seal it *before* the first candidate write.
                with whole_slot_seal(active_root, ids[active]) as digest:
                    checkpoint.update(phase="sealed", whole_slot_sha256=digest)
                    with writable_candidate(spare, ids[next_slot]) as target:
                        save_snapshot(settings, checkpoint)
                        copy_slot(payload, target, args.sha256, compressed=False, show_progress=True)
            finally:
                os.close(payload)
            with mounted(spare, "ext4", "ro,noload,nodev,nosuid,noexec", "/tmp") as candidate:
                require_snapshot_client(candidate)
                if hardware_root(candidate / "etc/mayos/edition"):
                    raise ValueError("candidate is a different edition")
                if version(candidate / "etc/mayos-linux-release") != version(Path("/etc/mayos-linux-release")):
                    raise ValueError("verified image does not match the booted upgrade media release")
            print(f"Scheduling trial boot for slot {next_slot}...", flush=True)
            replace_env(settings, "trial", trial_slot=next_slot)
    print(f"Trial slot {next_slot} verified and queued; previous system reserved as {checkpoint['id']}. "
          "After booting and inspecting the trial, explicitly run sudo mayos-linux-update confirm.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    create = actions.add_parser("create", help="install to a new raw UEFI disk image")
    create.add_argument("--output", required=True)
    create.add_argument("--locked-admin", action="store_true", help="lock local administration for build tests")
    target = actions.add_parser("deploy", help="install a prepared image onto an explicitly selected blank disk")
    target.add_argument("--image", required=True)
    target.add_argument("--target", required=True)
    target.add_argument("--confirm", required=True)
    target.add_argument("--sha256", required=True)
    media = actions.add_parser("install-media", help="install the booted Linux64 ISO onto an empty disk")
    media.add_argument("--media", type=Path, required=True)
    media.add_argument("--target", required=True)
    media.add_argument("--confirm", required=True)
    offline = actions.add_parser("upgrade-media", help="stage a newer Linux64 ISO into the inactive slot")
    offline.add_argument("--media", type=Path, required=True)
    offline.add_argument("--target", required=True)
    status = actions.add_parser("status", help="read-only A/B update and recovery status")
    status.add_argument("--json", action="store_true", help="print a versioned machine-readable status")
    snap = actions.add_parser("snapshot-status", help="inspect retained system-slot metadata (no full scan)")
    snap.add_argument("--json", action="store_true")
    rollback = actions.add_parser("rollback", help="verify a retained slot and request one recovery boot")
    rollback.add_argument("--id", required=True, help="exact restore-point ID shown by snapshot-status")
    for name in ("snapshot-status-media", "rollback-media"):
        rescue = actions.add_parser(name, help="inspect or request recovery from independent MayOS media")
        rescue.add_argument("--target", required=True, help="exact whole MayOS disk path; no auto-selection")
        if name == "rollback-media":
            rescue.add_argument("--id", required=True, help="explicit exact restore-point ID")
    for name in ("confirm", "discard", "stage"):
        actions.add_parser(name)
    for command in (offline, actions.choices["stage"]):
        command.add_argument("--replace-snapshot", metavar="ID",
                             help="allow this upgrade to replace that specific previous restore point")
    for command in (create, media, offline, actions.choices["stage"]):
        command.add_argument("--bundle", type=Path, required=True)
        command.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        {"create": provision, "deploy": deploy, "install-media": install_media,
         "upgrade-media": upgrade_media, "snapshot-status-media": snapshot_media,
         "rollback-media": snapshot_media}.get(args.action, upgrade)(args)
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, "\nMayOS Linux: installation interrupted\n")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"MayOS Linux: {error}\n")


if __name__ == "__main__":
    main()
