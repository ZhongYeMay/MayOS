#!/usr/bin/python3 -I
"""Install one pinned Hardware Preview driver set from a local optical drive.

No mount, archive extraction, shell, media-supplied paths, code or hooks.
Every name, length, extent and digest comes from the matching trusted base.
A private interrupted copy can be resumed, but only a fully verified tree
can become visible through the base system's pre-existing module links.
"""
from contextlib import contextmanager, ExitStack
import errno
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import resource
import signal
import stat
import struct
import sys

LIB = Path("/usr/lib")
ROOT = LIB / "mayos-drivers"
TRUST = Path("/usr/share/mayos/driver-disc.json")
MARKERS = {
    Path("/etc/mayos/edition"): b"hardware-v1\n",
    Path("/etc/mayos/hardware-preview"): b"5\n",
    Path("/etc/mayos/driver-base"): b"1\n",
}
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
HEX = re.compile("[a-f0-9]{64}")
UUID = re.compile("[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
PART = re.compile(r"[a-zA-Z0-9_+@:,=().-]{1,255}")
READ = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
SECTOR = 2048
BLOCK = 1024 * 1024
MIB = 1024 * 1024
LIMIT = 2048 * MIB
# Linux amd64 ABI: linux/cdrom.h and linux/fs.h
CDROM_DRIVE_STATUS, CDSL_CURRENT, CDS_DISC_OK = 0x5326, 0x7fffffff, 4
BLKGETDISKSEQ, BLKGETSIZE64 = 0x80081280, 0x80081272


class DiscError(Exception):
    """Only fixed error categories are returned to Settings."""


def require(condition, code="integrity"):
    if not condition:
        raise DiscError(code)


def valid_file(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == info.st_gid == 0
            and info.st_nlink == 1 and not info.st_mode & 0o022)


def trusted(path, limit):
    try:
        with os.fdopen(os.open(path, READ | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            require(valid_file(info) and 0 < info.st_size <= limit, "unsupported")
            value = stream.read(limit + 1)
            require(len(value) == info.st_size, "unsupported")
            return value
    except OSError:
        raise DiscError("unsupported") from None


def valid_dir(path, device=None):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == info.st_gid == 0
            and not info.st_mode & 0o022 and (device is None or info.st_dev == device), "storage")
    return info


def nonnegative(value):
    return type(value) is int and 0 <= value <= LIMIT


def validate(plan, system):
    require(type(plan) is dict and set(plan) == {
        "index", "iso_bytes", "iso_sha256", "index_offset", "index_bytes", "index_sha256",
        "payload_offset", "payload_sha256"})
    index = plan["index"]
    require(type(index) is dict and set(index) == {"format", "edition", "arch", "kernel", "files"})
    require(type(index["format"]) is int and index["format"] == 1
            and index["edition"] == "hardware-v1" and index["arch"] == system.machine == "x86_64",
            "unsupported")
    kernel = index["kernel"]
    require(kernel == system.release and re.fullmatch(r"[0-9A-Za-z.+_-]{1,80}", kernel), "version")
    for key in ("iso_bytes", "index_offset", "index_bytes", "payload_offset"):
        require(nonnegative(plan[key]) and plan[key])
    for key in ("iso_sha256", "index_sha256", "payload_sha256"):
        require(isinstance(plan[key], str) and HEX.fullmatch(plan[key]))
    raw = (json.dumps(index, sort_keys=True, separators=(",", ":")) + "\n").encode()
    require(len(raw) == plan["index_bytes"] and sha256(raw).hexdigest() == plan["index_sha256"])
    files = index["files"]
    require(type(files) is list and 0 < len(files) <= 20000)
    names, parents = set(), set()
    size = 0
    last = ""
    for item in files:
        require(type(item) is list and len(item) == 3)
        name, length, digest = item
        require(isinstance(name, str) and last < name and len(name) <= 768)
        require(nonnegative(length) and isinstance(digest, str) and HEX.fullmatch(digest))
        parts = name.split("/")
        require(2 <= len(parts) <= 24 and all(
            PART.fullmatch(p) and p not in (".", "..") for p in parts))
        require(name.startswith("firmware/") or
                (name.startswith(f"modules/{kernel}/kernel/") and
                 name.endswith((".ko", ".ko.xz", ".ko.zst", ".ko.gz"))))
        parents.update("/".join(parts[:i]) for i in range(1, len(parts)))
        names.add(name)
        last = name
        size += length
    require(not (parents & names) and 0 < size < LIMIT)
    start, offset = plan["index_offset"], plan["payload_offset"]
    end, full = start + len(raw), plan["iso_bytes"]
    require(start % SECTOR == offset % SECTOR == full % SECTOR == 0)
    require(min(start, offset) >= 17 * SECTOR and end <= full and offset + size <= full)
    require(end <= offset or offset + size <= start)
    return size, parents


def load_plan():
    require(os.geteuid() == 0, "unsupported")
    for path, expected in MARKERS.items():
        require(trusted(path, 32) == expected, "unsupported")
    try:
        plan = json.loads(trusted(TRUST, 8 * MIB))
        size, parents = validate(plan, os.uname())
    except (LookupError, TypeError, ValueError, RecursionError):
        raise DiscError("integrity") from None
    return plan, size, parents


def request(args, stream):
    require(len(args) == 1 and args[0] in ("status", "verify", "install"), "request")
    if args[0] != "install":
        return args[0], None, None
    digest, medium = stream.readline(66), stream.readline(66)
    require(all(re.fullmatch(rb"[a-f0-9]{64}\n", field) for field in (digest, medium))
            and not stream.read(1), "request")
    return args[0], digest[:-1].decode("ascii"), medium[:-1].decode("ascii")


def fingerprint(fd, index):
    info = os.fstat(fd)
    require(stat.S_ISBLK(info.st_mode) and info.st_rdev == os.makedev(11, index), "changed")
    require(fcntl.ioctl(fd, CDROM_DRIVE_STATUS, CDSL_CURRENT) == CDS_DISC_OK, "absent")
    size = struct.unpack("=Q", fcntl.ioctl(fd, BLKGETSIZE64, bytes(8)))[0]
    seq = struct.unpack("=Q", fcntl.ioctl(fd, BLKGETDISKSEQ, bytes(8)))[0]
    require(size > 0 and seq > 0, "absent")
    return size, sha256(f"MayOS-disc-v1:{index}:{seq}:{size}".encode()).hexdigest()


def read_at(fd, offset, length):
    chunks = bytearray()
    try:
        while len(chunks) < length:
            part = os.pread(fd, length - len(chunks), offset + len(chunks))
            require(part, "changed")
            chunks.extend(part)
    except OSError:
        raise DiscError("changed") from None
    return chunks


def open_drive(index, stack):
    # Never follow /dev/cdrom symlinks or accept an arbitrary path. The Linux
    # SCSI optical major is 11, including IDE/ATAPI through libata.
    path = f"/dev/sr{index}"
    info = os.lstat(path)
    require(stat.S_ISBLK(info.st_mode) and info.st_rdev == os.makedev(11, index), "absent")
    fd = os.open(path, READ | os.O_NONBLOCK)
    stack.callback(os.close, fd)
    return fd, fingerprint(fd, index)


def still_here(fd, index, identity):
    try:
        require(fingerprint(fd, index) == identity, "changed")
        # Reopening makes sr revalidate a media change even on a quiet drive.
        with ExitStack() as check:
            require(open_drive(index, check)[1] == identity, "changed")
    except (DiscError, OSError) as exc:
        if isinstance(exc, DiscError) and str(exc) == "timeout":
            raise
        raise DiscError("changed") from None


def select_drive(stack, plan, answer, selected):
    for index in range(16):
        with ExitStack() as candidate:
            try:
                fd, identity = open_drive(index, candidate)
            except (OSError, DiscError) as exc:
                if isinstance(exc, DiscError) and str(exc) != "absent":
                    raise
                continue
            size, medium = identity
            if answer["media"] == "-":
                answer["media"] = medium
            if selected and selected != medium:
                continue
            if size != plan["iso_bytes"]:
                continue
            raw = read_at(fd, plan["index_offset"], plan["index_bytes"])
            if sha256(raw).hexdigest() != plan["index_sha256"]:
                continue
            answer["media"] = medium
            stack.enter_context(candidate.pop_all())
            return fd, index, identity
    if selected:
        raise DiscError("changed")
    if answer["media"] != "-":
        raise DiscError("wrong_media")
    return None


def verify_media(drive, plan, report):
    fd, _index, _identity = drive
    expected = plan["iso_bytes"]
    digest = sha256()
    for pos in range(0, expected, BLOCK):
        chunk = read_at(fd, pos, min(BLOCK, expected - pos))
        digest.update(chunk)
        report(pos + len(chunk), expected)
    still_here(*drive)
    require(digest.hexdigest() == plan["iso_sha256"])


def boot_id():
    text = BOOT_ID.read_text().strip()
    require(UUID.fullmatch(text), "storage")
    return text


def installed(plan):
    target = ROOT / "current"
    try:
        valid_dir(target, ROOT.stat().st_dev)
    except FileNotFoundError:
        return None
    receipt = trusted(target / ".receipt", 160)
    require(re.fullmatch(rb"[a-f0-9]{64}\n[a-f0-9-]{36}\n", receipt))
    digest, prior = receipt.decode("ascii").splitlines()
    require(digest == plan["iso_sha256"] and UUID.fullmatch(prior))
    return "restart" if prior == boot_id() else "installed"


def inspect_staging(folder, files, parents, device):
    # A surviving incomplete tree is never recursively removed. Reject all
    # unexpected entries (including symlinks and multiply-linked files).
    try:
        valid_dir(folder, device)
    except FileNotFoundError:
        return 0
    allowed = {item[0]: item[1] for item in files}
    allowed[".receipt"] = 160
    credit = 0
    def walk(base):
        nonlocal credit
        with os.scandir(base) as entries:
            for entry in entries:
                item = Path(entry.path)
                name = str(item.relative_to(folder))
                if name in parents:
                    valid_dir(item, device)
                    walk(item)
                else:
                    meta = entry.stat(follow_symlinks=False)
                    require(name in allowed and valid_file(meta) and meta.st_dev == device
                            and meta.st_size <= allowed[name], "storage")
                    credit += min(meta.st_size, meta.st_blocks * 512)
    walk(folder)
    return credit


def check_links(files, parents):
    # Only the prearranged placeholders in the trusted base may be activated.
    for parent in parents:
        valid_dir(LIB / parent)
    for name, _, _ in files:
        path = LIB / name
        info = path.lstat()
        require(stat.S_ISLNK(info.st_mode) and info.st_uid == 0
                and os.readlink(path) == str(ROOT / "current" / name), "storage")


def verify_copy(path, length, digest):
    with os.fdopen(os.open(path, READ | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(valid_file(info), "storage")
        if info.st_size != length or stat.S_IMODE(info.st_mode) != 0o644:
            return False
        computed = sha256()
        while data := stream.read(BLOCK):
            computed.update(data)
        return computed.hexdigest() == digest


def save_one(path, chunks, length, digest):
    try:
        valid = verify_copy(path, length, digest)
    except FileNotFoundError:
        pass
    else:
        if valid:
            for _chunk in chunks:
                pass
            return
        path.unlink()  # only a checked, root-owned, single-link private partial
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT | os.O_NOFOLLOW, 0o600),
                   "wb") as output:
        computed = sha256()
        for chunk in chunks:
            computed.update(chunk)
            output.write(chunk)
        require(computed.hexdigest() == digest and output.tell() == length)
        output.flush()
        os.fchmod(output.fileno(), 0o644)
        os.fsync(output.fileno())


def sync_dir(folder):
    fd = os.open(folder, READ | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def install(drive, plan, size, parents, report):
    files = plan["index"]["files"]
    check_links(files, parents)
    staged, live = ROOT / ".partial", ROOT / "current"
    staged.mkdir(0o700, exist_ok=True)
    os.chmod(staged, 0o700)
    for entry in sorted(parents):
        folder = staged / entry
        folder.mkdir(0o755, exist_ok=True)
        os.chmod(folder, 0o755)

    whole = sha256()
    def chunks(pos, length):
        for advance in range(0, length, BLOCK):
            start = pos + advance
            data = read_at(drive[0], plan["payload_offset"] + start, min(BLOCK, length - advance))
            whole.update(data)
            yield data
            report(45 + (start + len(data)) * 35 // size)

    offset = 0
    for name, length, digest in files:
        save_one(staged / name, chunks(offset, length), length, digest)
        offset += length
    require(offset == size and whole.hexdigest() == plan["payload_sha256"])
    complete = 0
    for name, length, digest in files:
        require(verify_copy(staged / name, length, digest))
        complete += length
        report(80 + complete * 18 // size)
    receipt = (plan["iso_sha256"] + "\n" + boot_id() + "\n").encode("ascii")
    save_one(staged / ".receipt", [receipt], len(receipt), sha256(receipt).hexdigest())
    for entry in sorted(parents, reverse=True):
        sync_dir(staged / entry)
    os.chmod(staged, 0o755)
    sync_dir(staged)
    still_here(*drive)
    require(not os.path.lexists(live), "storage")
    # Do not return an error after the commit because of an alarm racing the
    # single visibility change. A restarted broker checks the receipt first.
    signal.alarm(0)
    staged.rename(live)
    try:
        sync_dir(ROOT)
        require(installed(plan) == "restart", "storage")
    except BaseException:
        live.rename(staged)
        sync_dir(ROOT)
        raise


def initial():
    return dict(state="unavailable", sha256="-", media="-", kernel="-", count=0,
                bytes=0, free=0, required=0, error="none")


def execute(operation, digest, selected, answer, progress):
    plan, size, parents = load_plan()
    files = plan["index"]["files"]
    answer.update(kernel=plan["index"]["kernel"], count=len(files), bytes=size)
    require(operation != "install" or digest == plan["iso_sha256"], "changed")
    valid_dir(ROOT)
    with ExitStack() as stack:
        lock = os.open(ROOT, READ | os.O_DIRECTORY)
        stack.callback(os.close, lock)
        mode = fcntl.LOCK_EX if operation == "install" else fcntl.LOCK_SH
        fcntl.flock(lock, mode | fcntl.LOCK_NB)
        state = installed(plan)
        fs = os.fstatvfs(lock)
        needed = size + (len(files) + len(parents) + 1) * fs.f_frsize + 16 * MIB
        if not state:
            needed -= inspect_staging(ROOT / ".partial", files, parents, os.fstat(lock).st_dev)
        answer.update(free=fs.f_bavail * fs.f_frsize, required=needed)
        try:
            drive = select_drive(stack, plan, answer, selected if not state else None)
        except DiscError as exc:
            if not state or str(exc) not in ("wrong_media", "changed"):
                raise
            drive = None
        if state:
            answer.update(state=state, sha256=plan["iso_sha256"])
            return
        if not drive:
            require(operation == "status", "absent")
            answer["state"] = "absent"
            return
        if operation == "status":
            answer["state"] = "inserted"
            return
        last = 45 if operation == "install" else 99
        verify_media(drive, plan, lambda n, total: progress(n * last // total))
        require(answer["free"] >= needed and fs.f_favail >= len(files) + len(parents) + 1, "space")
        if operation == "install":
            install(drive, plan, size, parents, progress)
        answer.update(state="restart" if operation == "install" else "ready", sha256=plan["iso_sha256"])
        progress(100)


def timeout(_sig, _frame):
    raise DiscError("timeout")


def main():
    os.chdir("/")
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LANG="C.UTF-8", HOME="/root")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    answer = initial()
    last = -1
    def progress(value):
        nonlocal last
        if value > last:
            print("progress=" + str(value), flush=True)
            last = value

    try:
        signal.signal(signal.SIGALRM, timeout)
        signal.alarm(8)
        operation, digest, selected = request(sys.argv[1:], sys.stdin.buffer)
        signal.alarm({"status": 30, "verify": 600, "install": 1800}[operation])
        execute(operation, digest, selected, answer, progress)
    except DiscError as exc:
        answer["error"] = str(exc)
    except BlockingIOError:
        answer["error"] = "busy"
    except OSError as exc:
        answer["error"] = "space" if exc.errno in (errno.ENOSPC, errno.EDQUOT) else "storage"
    except Exception:
        answer["error"] = "failed"
    finally:
        signal.alarm(0)
    if answer["error"] != "none":
        answer.update(state="unavailable", sha256="-")
    for key, value in answer.items():
        print(f"{key}={value}")
    return int(answer["error"] != "none")


if __name__ == "__main__":
    sys.exit(main())
