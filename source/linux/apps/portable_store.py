"""MayOS portable app v1. Regular files, one Linux/x86-64 ELF, no install hooks.

The signed file list doubles as a constrained archive index. There is no
general unpacker, arbitrary path expansion, or runtime installer dependency.
"""
import base64
from contextlib import contextmanager, ExitStack
import ctypes
import errno
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import subprocess
import deb_portable

MAGIC = b"MayOS.Portable/x86_64/v1\n"
KEY = Path(__file__).with_name("portable-ed25519.der")
DER = bytes.fromhex("302a300506032b6570032100")
OPENSSL = "/usr/bin/openssl"
MAX_METADATA, MAX_FILES, MAX_SIZE = 65536, 256, 2 * 1024**3
REGISTRY = ".mayos-portable"
RESERVE = 8 * 1024**2
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
WRITE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
FILESYSTEMS = {"ext4", "xfs", "btrfs", "f2fs"}
ID = re.compile(r"[a-z][a-z0-9-]{0,31}(?:\.[a-z][a-z0-9-]{0,31}){1,3}")
COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,95}")


class Problem(ValueError):
    """An expected refusal, safe to surface in the desktop."""


def require(condition, message):
    if not condition:
        raise Problem(message)


def unprivileged():
    require(0 not in os.getresuid() and len(set(os.getresuid())) == 1
            and len(set(os.getresgid())) == 1 and 0 not in os.getresgid(),
            "请使用普通用户，不要用管理员身份运行。")
    with open("/proc/self/status", encoding="utf8") as f:
        for line in f:
            if line.startswith(("CapPrm:", "CapEff:", "CapAmb:")):
                require(not int(line.split()[1], 16), "不能以特权进程运行。")
    # Set before launching any child. This is a privilege ceiling, NOT isolation.
    if ctypes.CDLL(None, use_errno=True).prctl(38, 1, 0, 0, 0):
        raise Problem("无法禁用提权，已停止。")


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf8")


def decode(data):
    try:
        value = json.loads(data.decode("utf8"))
        require(isinstance(value, dict) and encode(value) == data, "清单重复或格式不规范。")
        return value
    except (ValueError, RecursionError, TypeError):
        raise Problem("清单损坏或格式不规范。") from None


def folders(files):
    return {"/".join(p.split("/")[:i]) for p in files for i in range(1, len(p.split("/")))}


DEFAULT_ICON = "000000003ffc200420042004218427e423c42184200420043ffc000000000000"


def validate(m, *, debian=False):
    require(isinstance(m.get("icon", DEFAULT_ICON), str)
            and re.fullmatch(r"[0-9a-f]{64}", m.get("icon", DEFAULT_ICON))
            and int(m.get("icon", DEFAULT_ICON), 16) != 0, "应用图标格式无效。")
    description = m.get("description", "")
    require(isinstance(description, str) and len(description) <= 200 and description.isprintable(),
            "应用简介格式无效。")
    require(set(m) - {"description", "icon"} == {"id", "name", "version", "entry", "files"}
            and all(isinstance(m[key], str) for key in ("id", "name", "version", "entry"))
            and ID.fullmatch(m["id"])
            and (deb_portable.manifest_profile(m) is not None if debian else
                 re.fullmatch(r"\d{1,6}(?:\.\d{1,6}){1,3}", m["version"], re.ASCII))
            and m["name"].strip() and len(m["name"]) <= 48 and m["name"].isprintable(),
            "应用标识、名称或版本无效。")
    items = m["files"]
    require(isinstance(items, dict) and 0 < len(items) <= MAX_FILES and m["entry"] in items,
            "文件数或入口无效。")
    for name, info in items.items():
        require(len(name) <= 240 and name.count("/") < 8 and
                all(COMPONENT.fullmatch(part) for part in name.split("/")),
                "文件路径不安全。")
        require(isinstance(info, dict) and set(info) == {"bytes", "sha256"}
                and type(info["bytes"]) is int and 0 <= info["bytes"] <= MAX_SIZE
                and isinstance(info["sha256"], str) and re.fullmatch("[0-9a-f]{64}", info["sha256"]),
                "文件类型、大小或摘要无效。")
    require(not folders(items).intersection(items), "目录和文件重名。")
    size = sum(v["bytes"] for v in items.values())
    require(items[m["entry"]]["bytes"] >= 64 and size <= MAX_SIZE, "入口太小或软件包超过 2 GiB。")
    return size


def unsigned(m):
    validate(m)
    data = encode(m)
    require(len(data) <= MAX_METADATA, "清单过大。")
    return MAGIC + struct.pack(">I", len(data)) + data


def verify(document, signature):
    # Pinned Ed25519 SPKI from the system installation; never read a key
    # supplied by the package, the destination or a caller's environment.
    try:
        with os.fdopen(os.open(KEY, READ), "rb") as key:
            st = os.fstat(key.fileno())
            require(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022
                    and st.st_uid == os.stat(__file__).st_uid, "公钥来源或权限不可信。")
            public = key.read(45)
    except OSError:
        raise Problem("系统没有配置便携应用公钥，无法验证。") from None
    require(len(public) == 44 and public.startswith(DER) and len(signature) == 64,
            "公钥或签名格式无效。")
    with ExitStack() as stack:
        files = []
        for blob in (public, document, signature):
            stream = stack.enter_context(os.fdopen(os.memfd_create("mayos-verify"), "w+b"))
            stream.write(blob)
            stream.seek(0)
            files.append(stream.fileno())
        pub, body, sig = [f"/proc/self/fd/{n}" for n in files]
        try:
            result = subprocess.run([OPENSSL, "pkeyutl", "-verify", "-pubin", "-keyform", "DER",
                                     "-inkey", pub, "-rawin", "-in", body, "-sigfile", sig],
                                    pass_fds=files, env={"LC_ALL": "C"}, timeout=10,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            raise Problem("无法使用系统签名验证器。") from None
        require(result.returncode == 0, "签名无效或发布者不受信任。")
    return hashlib.sha256(public).hexdigest()


@contextmanager
def directory(path, *, owned=True):
    # Open every component, never Path.resolve()/check-then-open. Paths entered
    # by the user can contain Chinese characters and spaces, not control codes.
    path = os.fspath(path)
    parts = path.split("/")
    require(path.startswith("/") and len(path) < 4096 and path.isprintable()
            and all(p not in ("", ".", "..") for p in parts[1:]),
            "请指定已有目录的完整绝对路径。")
    fd = os.open("/", DIRECTORY)
    try:
        for part in parts[1:]:
            new = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = new
            st = os.fstat(fd)
            if owned:
                require(st.st_uid in (0, os.getuid()) and
                        (not st.st_mode & 0o022 or st.st_mode & stat.S_ISVTX),
                        "上级目录可被其他用户替换。")
        if owned:
            require(st.st_uid == os.getuid() and not st.st_mode & 0o022,
                    "请选择自己拥有、其他用户不可写的目录。")
        yield fd
    finally:
        os.close(fd)


def mount(fd):
    with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as f:
        number = next((l.split()[1] for l in f if l.startswith("mnt_id:")), None)
    with open("/proc/self/mountinfo", encoding="utf8", errors="surrogateescape") as f:
        for line in f:
            if line.split(" ", 1)[0] != number:
                continue
            left, right = line.split(" - ", 1)
            fields = left.split()
            target = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])
            return number, target, right.split()[0], fields[3]
    raise Problem("分区未挂载或已移除。")


def volumes():
    """Suggestions only: an accessible subfolder may be needed at a mount root."""
    roots = {}
    with open("/proc/self/mountinfo", encoding="utf8", errors="surrogateescape") as file:
        for line in file:
            left, right = line.split(" - ", 1)
            target = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), left.split()[4])
            fs = right.split()[0]
            # Show only public data-volume roots, not file bind mounts,
            # private service mounts or unrelated system paths. Unusual
            # mount points remain available by typing the absolute path.
            public = ("/home", "/media", "/mnt", "/run/media", "/data")
            if fs in FILESYSTEMS and target.isprintable() and any(
                    target == root or target.startswith(root + "/") for root in public):
                if "/." not in target and os.path.isdir(target) and not os.path.islink(target):
                    roots[target] = fs
    return sorted(roots.items())


@dataclass(frozen=True)
class Volume:
    path: str
    fs: str
    target: str
    identity: tuple
    mount_id: str
    free: int
    total: int
    required: int


def ext4_uuid(fd):
    # udev's privileged index, never a label or an app-supplied UUID file.
    device = os.fstat(fd).st_dev
    found = []
    try:
        with directory("/dev/disk/by-uuid", owned=False) as index:
            st = os.fstat(index)
            if st.st_uid != 0 or st.st_mode & 0o022:
                return None
            for name in os.listdir(index):
                if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", name):
                    continue
                try:
                    link = os.stat(name, dir_fd=index, follow_symlinks=False)
                    if link.st_uid != 0 or not stat.S_ISLNK(link.st_mode):
                        continue
                    dev = os.stat(name, dir_fd=index)
                except OSError:
                    continue
                if stat.S_ISBLK(dev.st_mode) and dev.st_rdev == device:
                    found.append(name)
    except OSError:
        return None
    return found[0] if len(found) == 1 else None


def probe(fd, path, files=None):
    number, target, fs, root = mount(fd)
    info = os.fstatvfs(fd)
    require(not info.f_flag & os.ST_NOEXEC, "此分区禁止执行程序（noexec）。")
    require(not info.f_flag & os.ST_RDONLY, "此分区只读。")
    require(fs in FILESYSTEMS, "仅支持已挂载的 ext4、XFS、Btrfs 或 F2FS。")
    require(target != "/" and os.fstat(fd).st_dev != os.stat("/").st_dev,
            "请使用独立数据分区，不能安装到系统盘槽位。")
    require(os.access(".", os.X_OK | os.W_OK, dir_fd=fd), "目录不可写或不可进入。")
    block = info.f_frsize
    required = 0
    if files:
        nodes = len(files) + len(folders(files)) + 2
        required = sum(((v["bytes"] + block - 1) // block) * block for v in files.values())
        required += (len(folders(files)) + 2) * block
        require(info.f_favail >= nodes, "分区可用文件节点不足。")
        require(info.f_bavail * block >= required + RESERVE, "空间不足，需要另外保留 8 MiB。")
    # st_dev and the kernel mount ID can change across boots. Persist fsid,
    # mount point/subvolume and directory inode, check mount ID within a plan.
    identity = (fs, info.f_fsid, target, root, os.fstat(fd).st_ino)
    if fs == "ext4" and root == "/" and info.f_fsid:
        uuid = ext4_uuid(fd)
        if uuid:
            identity += (uuid,)
    return Volume(path, fs, target, identity, number, info.f_bavail * block, (info.f_blocks - info.f_bfree + info.f_bavail) * block, required)


def create_install_folder(parent, name):
    """Create exactly one private empty directory; never install, register or overwrite."""
    unprivileged()
    require(isinstance(name, str) and name and name.isprintable() and name == name.strip()
            and not name.startswith(".") and "/" not in name and chr(92) not in name,
            "请输入一个可见文件夹名称，不能使用路径、控制字符或首尾空格。")
    child = os.path.join(parent.path, name)
    with directory(parent.path) as pfd:
        current = probe(pfd, parent.path)
        require((current.identity, current.mount_id) == (parent.identity, parent.mount_id),
                "上级目录或分区已更换，未创建。")
        require(len(os.fsencode(name)) <= os.fpathconf(pfd, "PC_NAME_MAX")
                and len(os.fsencode(child)) < 4096, "名称或路径太长。")
        os.mkdir(name, 0o700, dir_fd=pfd)  # EEXIST never opens or reuses existing content.
        try:
            with ExitStack() as stack:
                cfd = os.open(name, DIRECTORY, dir_fd=pfd)
                stack.callback(os.close, cfd)
                st = os.fstat(cfd)
                require(st.st_uid == os.getuid() and not st.st_mode & 0o077,
                        "新目录不是当前用户专用目录。")
                pinned = probe(cfd, child)
                require(pinned.mount_id == parent.mount_id, "新目录位于不同挂载点。")
                visible = probe(stack.enter_context(directory(child)), child)
                require((pinned.mount_id, pinned.identity) == (visible.mount_id, visible.identity),
                        "目录或分区已更换。")
                os.fsync(pfd)
                return pinned
        except (OSError, ValueError):
            raise Problem("目录创建请求已完成，但无法确认结果；请重新查看目录，不要重复创建。") from None


def approved_deb_match(path):
    parent, name = os.path.split(path)
    with directory(parent, owned=False) as d:
        fd = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=d)
        try:
            st = os.fstat(fd)
            require(stat.S_ISREG(st.st_mode), "软件包必须是普通文件。")
            if st.st_size not in deb_portable.SIZES:
                return None
            with open(f"/proc/self/fd/{fd}", "rb") as stream:
                data = stream.read(st.st_size + 1)
        finally:
            os.close(fd)
    if len(data) != st.st_size:
        return None
    profile = deb_portable.archive_profile(data)
    return (profile, data) if profile is not None else None


def approved_deb(path):
    match = approved_deb_match(path)
    return match[1] if match else None


def deb_install_snapshot(path):
    unprivileged()
    path = os.fspath(path)
    match = approved_deb_match(path) if path.lower().endswith(".deb") else None
    if match is None:
        return None
    profile, raw = match
    return ({"manifest": profile.manifest(), "fingerprint": profile.sha256,
             "runtime_ok": deb_portable.runtime_ok()}, profile.control_identity, raw)


def deb_install_metadata(path, *, include_snapshot=False):
    snapshot = deb_install_snapshot(path)
    return snapshot if include_snapshot or snapshot is None else snapshot[0]


@contextmanager
def package(path):
    path = os.fspath(path)
    if path.lower().endswith(".deb"):
        match = approved_deb_match(path)
        require(match is not None, "该 Debian 包不在受支持的便携方案内，只能预览。")
        require(deb_portable.runtime_ok(), "此便携包需要 x86-64 Linux 与 glibc 2.38 或以上。")
        profile, raw = match
        m = profile.manifest()
        validate(m, debian=True)
        try:
            stream = deb_portable.payload(raw)
        except (OSError, ValueError, EOFError):
            raise Problem("已验证的 Debian 包无法读出指定文件。") from None
        with stream:
            yield stream, m, profile.provenance, profile.sha256
        return
    require(path.lower().endswith(".mayapp"), "请选择 MayOS 便携包或受支持的 Debian 包。")
    parent, name = os.path.split(path)
    with directory(parent, owned=False) as d:
        raw = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=d)
        try:
            st = os.fstat(raw)
            require(stat.S_ISREG(st.st_mode), "软件包必须是普通文件。")
            stream = open(f"/proc/self/fd/{raw}", "rb")
        finally:
            os.close(raw)
    with stream:
        header = stream.read(len(MAGIC) + 4)
        require(len(header) == len(MAGIC) + 4 and header.startswith(MAGIC), "不是 MayOS 便携包。")
        n, = struct.unpack(">I", header[-4:])
        require(0 < n <= MAX_METADATA, "清单长度无效。")
        data, signature = stream.read(n), stream.read(64)
        fingerprint = verify(header + data, signature)
        m = decode(data)
        size = validate(m)
        require(st.st_size == stream.tell() + size, "软件包不完整或附加了未声明的数据。")
        yield stream, m, signature, fingerprint


@contextmanager
def registry(create=False):
    with directory(Path.home()) as home:
        probe(home, str(Path.home()))
        if create:
            try:
                os.mkdir(REGISTRY, 0o700, dir_fd=home)
                os.fsync(home)
            except FileExistsError:
                pass
        d = os.open(REGISTRY, DIRECTORY, dir_fd=home)
        try:
            st = os.fstat(d)
            require(st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700
                    and mount(d)[0] == mount(home)[0], "应用登记目录权限或挂载位置异常。")
            if create:
                fcntl.flock(d, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield d
        finally:
            os.close(d)


def available(fd, name):
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise Problem("已安装同名应用，或目标已存在。不会覆盖。")


@dataclass(frozen=True)
class Budget:
    target_bytes: int
    home_bytes: int
    same_volume: bool
    target_after: int
    home_after: int


@dataclass(frozen=True)
class Plan:
    source: str
    manifest: dict
    fingerprint: str
    destination: Volume
    budget: Budget


def record_bytes(m, signature, volume):
    if isinstance(signature, str):
        require(deb_portable.registration_matches(m, signature), "Debian 便携应用与来源不一致。")
        authentication = {"debian": signature}
    else:
        authentication = {"signature": base64.b64encode(signature).decode()}
    return encode({"manifest": m, **authentication, "parent": volume.path, "volume": volume.identity})


def registration_cost(stats, length, first=False):
    # Count the staged record and directory growth; first install also creates
    # the registry directory. No separate copy is made by a local rename.
    block = stats.f_frsize
    return (((length + block - 1) // block + 1 + int(first)) * block, 1 + int(first))


def budget(dest, volume, home, length, files, *, first=False):
    # The registry cannot be a separate mount from HOME (see registry()).
    # Compare both device and fsid; btrfs subvolumes can have different st_dev.
    x, h = os.fstatvfs(dest), os.fstatvfs(home)
    same = (os.fstat(dest).st_dev == os.fstat(home).st_dev or
            (x.f_fsid and x.f_fsid == h.f_fsid and volume.fs == mount(home)[2]))
    amount, nodes = registration_cost(h, length, first)
    targets = len(files) + len(folders(files)) + 2
    d_free, h_free = x.f_bavail*x.f_frsize, h.f_bavail*h.f_frsize
    if same:
        remaining = min(d_free, h_free) - volume.required - amount
        require(min(x.f_favail, h.f_favail) >= targets + nodes, "应用和登记文件共用分区，文件节点不足。")
        require(remaining >= RESERVE, "应用和登记文件共用分区，空间不足，需另留 8 MiB。")
        return Budget(volume.required+amount, amount, True, remaining, remaining)
    require(x.f_favail >= targets, "安装分区文件节点不足。")
    require(h.f_favail >= nodes, "用户分区登记文件节点不足。")
    require(d_free >= volume.required + RESERVE, "安装分区空间不足，需另留 8 MiB。")
    require(h_free >= amount + RESERVE, "用户分区登记空间不足，需另留 8 MiB。")
    return Budget(volume.required, amount, False, d_free-volume.required, h_free-amount)


def check_reserve(*fds):
    for d in fds:
        info = os.fstatvfs(d)
        require(info.f_bavail * info.f_frsize >= RESERVE, "可用空间已变化，剩余不足 8 MiB，已停止。")


def check_registry(reg):
    with registry() as fresh:
        require(os.path.samestat(os.fstat(reg), os.fstat(fresh)) and mount(reg)[0] == mount(fresh)[0],
                "应用登记目录已变化，请重试。")


def preview(source, location):
    unprivileged()
    require(bool(location), "每次安装都要主动选择位置，不会自动沿用上次目录。")
    with package(source) as (_, m, signature, fingerprint), directory(location) as d:
        volume = probe(d, os.fspath(location), m["files"])
        available(d, m["id"])
        length = len(record_bytes(m, signature, volume))
        with directory(Path.home()) as h:
            probe(h, str(Path.home()))
            try:
                os.stat(REGISTRY, dir_fd=h, follow_symlinks=False)
            except FileNotFoundError:
                cost = budget(d, volume, h, length, m["files"], first=True)
            else:
                with registry() as reg:
                    available(reg, m["id"] + ".json")
                    cost = budget(d, volume, reg, length, m["files"])
        return Plan(os.fspath(source), m, fingerprint, volume, cost)


@contextmanager
def subdir(root, path):
    d = os.dup(root)
    try:
        for part in path.split("/") if path else ():
            child = os.open(part, DIRECTORY, dir_fd=d)
            os.close(d)
            d = child
            st = os.fstat(d)
            require(st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700
                    and mount(d)[0] == mount(root)[0], "应用目录权限或挂载位置发生变化。")
        yield d
    finally:
        os.close(d)


def check_bytes(stream, info, executable, output=None):
    remaining = info["bytes"]
    h = hashlib.sha256()
    head = b""
    while remaining:
        data = stream.read(min(remaining, 256 * 1024))
        require(data, "文件被截断。")
        if not head:
            head = data[:64]
        remaining -= len(data)
        h.update(data)
        if output is not None:
            output.write(data)
    require(h.hexdigest() == info["sha256"], "文件摘要不匹配，已停止。")
    if executable:
        require(len(head) == 64 and head[:7] == b"\x7fELF\x02\x01\x01"
                and struct.unpack_from("<H", head, 16)[0] in (2, 3) and head[18:20] == b">\0",
                "只支持 Linux x86-64 ELF 程序，不执行安装脚本。")


def extract(stream, m, root):
    for name in sorted(folders(m["files"])):
        parent, child = os.path.split(name)
        with subdir(root, parent) as d:
            os.mkdir(child, 0o700, dir_fd=d)
            os.fsync(d)
    for name, info in sorted(m["files"].items()):
        parent, child = os.path.split(name)
        with subdir(root, parent) as d:
            with os.fdopen(os.open(child, WRITE, 0o600, dir_fd=d), "wb") as out:
                check_bytes(stream, info, name == m["entry"], out)
                out.flush()
                os.fchmod(out.fileno(), 0o500 if name == m["entry"] else 0o400)
                os.fsync(out.fileno())
            os.fsync(d)
    require(not stream.read(1), "软件包包含未声明的内容。")


def publish(d, old, new):
    # Linux renameat2(RENAME_NOREPLACE). No check-then-replace fallback.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(d, os.fsencode(old), d, os.fsencode(new), 1):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def install(plan):
    unprivileged()
    volume, m = plan.destination, plan.manifest
    name, record = m["id"], m["id"] + ".json"
    with package(plan.source) as (stream, current, signature, fingerprint), directory(volume.path) as dest:
        require(m == current and fingerprint == plan.fingerprint, "软件包已更换，请重新检查。")
        check = probe(dest, volume.path, m["files"])
        require((check.identity, check.mount_id) == (volume.identity, volume.mount_id),
                "目标目录或分区已变更，请重新选择。")
        available(dest, name)
        with registry(True) as reg:
            available(reg, record)
            info = record_bytes(m, signature, volume)
            budget(dest, check, reg, len(info), m["files"])
            token = secrets.token_hex(16)
            tmp, stage = ".record-" + token, ".incoming-" + token
            pending = active = False
            os.mkdir(stage, 0o700, dir_fd=dest)
            identity = os.stat(stage, dir_fd=dest, follow_symlinks=False)
            try:
                with subdir(dest, stage) as root:
                    extract(stream, m, root)
                    with verified(root, m):
                        tracked = ownership_tree(root, m) if isinstance(signature, str) else None
                with os.fdopen(os.open(tmp, WRITE, 0o600, dir_fd=reg), "wb") as f:
                    pending = True
                    f.write(info)
                    if tracked is not None:
                        origin = dict(token=token, record=object_key(f.fileno()),
                                      digest=hashlib.sha256(info).hexdigest(), tree=tracked)
                        optional_tag(f.fileno(), RECORD_TAG, encode(origin))
                    f.flush()
                    os.fsync(f.fileno())
                with directory(volume.path) as fresh:
                    require(mount(fresh)[0] == volume.mount_id and
                            os.path.samestat(os.fstat(fresh), os.fstat(dest)), "安装位置已断开或被替换。")
                    require(probe(fresh, volume.path).identity == volume.identity, "安装位置已变化。")
                check_registry(reg)
                check_reserve(dest, reg)
                publish(dest, stage, name)
                stage = name
                os.fsync(dest)
                check_reserve(dest, reg)
                publish(reg, tmp, record)  # The one activation point, never auto-run.
                pending, active = False, True
                try:
                    os.fsync(reg)
                except OSError as e:
                    raise Problem("已登记，但持久化失败。请检查磁盘并重新确认。") from e
            finally:
                if pending:
                    os.unlink(tmp, dir_fd=reg)
                if not active and os.path.samestat(identity, os.stat(stage, dir_fd=dest, follow_symlinks=False)):
                    # MayOS uses Python 3.13 with the fd-relative symlink-safe rmtree.
                    shutil.rmtree(stage, dir_fd=dest)
                    os.fsync(dest)


def entries():
    unprivileged()
    try:
        with registry() as reg:
            return sorted(n[:-5] for n in os.listdir(reg) if n.endswith(".json") and ID.fullmatch(n[:-5]))
    except FileNotFoundError:
        return []


@dataclass(frozen=True)
class Registration:
    manifest: dict
    location: str
    volume: tuple
    kind: str = "mayapp"


def read_record(reg, app_id, *, saved_token=None):
    require(ID.fullmatch(app_id), "应用标识无效。")
    leaf = app_id + ".json" if saved_token is None else saved_leaf(saved_token, "record")
    with os.fdopen(os.open(leaf, READ, dir_fd=reg), "rb") as f:
        st = os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                and stat.S_IMODE(st.st_mode) == 0o600 and st.st_size <= 2 * MAX_METADATA,
                "登记文件不安全。")
        r = decode(f.read())
    common = {"manifest", "volume", "parent"}
    require(set(r) in (common | {"signature"}, common | {"debian"})
            and isinstance(r["manifest"], dict) and r["manifest"].get("id") == app_id
            and isinstance(r["parent"], str)
            and isinstance(r["volume"], list) and len(r["volume"]) in (5, 6)
            and all(isinstance(r["volume"][n], str) for n in (0, 2, 3))
            and all(type(r["volume"][n]) is int for n in (1, 4))
            and (len(r["volume"]) == 5 or isinstance(r["volume"][5], str)), "登记的信息异常。")
    if "signature" in r:
        require(isinstance(r["signature"], str), "签名格式无效。")
        verify(unsigned(r["manifest"]), base64.b64decode(r["signature"], validate=True))
    else:
        require(deb_portable.registration_matches(r["manifest"], r["debian"]),
                "Debian 便携应用登记与内置校验不一致。")
    return r


def load(app_id):
    unprivileged()
    with registry() as reg:
        r = read_record(reg, app_id)
    return Registration(r["manifest"], r["parent"], tuple(r["volume"]),
                        "deb" if "debian" in r else "mayapp")


@contextmanager
def opened(reg):
    with directory(reg.location) as base:
        # v1 identifiers without a udev UUID are valid only at their original path.
        actual = probe(base, reg.location).identity
        require(actual[:len(reg.volume)] == reg.volume,
                "原分区未连接或目录已更换。请接回原分区。")
        with subdir(base, reg.manifest["id"]) as root:
            yield root


@contextmanager
def verified(root, m):
    # Shared by pre-activation disk read-back and every subsequent launch.
    with ExitStack() as stack:
        names = set(m["files"]) | folders(m["files"])
        for folder in {""} | folders(m["files"]):
            with subdir(root, folder) as d:
                require(set(os.listdir(d)) == {os.path.basename(p) for p in names if os.path.dirname(p) == folder},
                        "发现未声明或缺失的文件。")
        root_mount = mount(root)[0]
        for name, info in m["files"].items():
            parent, child = os.path.split(name)
            with subdir(root, parent) as d:
                f = stack.enter_context(os.fdopen(os.open(child, READ, dir_fd=d), "rb"))
            st = os.fstat(f.fileno())
            executable = name == m["entry"]
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()
                    and st.st_size == info["bytes"] and mount(f.fileno())[0] == root_mount
                    and stat.S_IMODE(st.st_mode) == (0o500 if executable else 0o400), "文件状态异常。")
            check_bytes(f, info, executable)
            if executable:
                entry = f.fileno()
            else:
                f.close()
        yield entry


@dataclass(frozen=True)
class Reconnect:
    app_id: str
    name: str
    original: str
    destination: str
    identity: tuple
    mount_id: str
    previous_hash: str


def reconnect_plan(r):
    # Only the mount prefix is allowed to change. Never search the disk for an
    # executable, or trust an identical directory name on a replacement disk.
    old = tuple(r["volume"])
    require(len(old) == 6 and old[0] == "ext4" and old[1] and old[3] == "/" and old[5],
            "未记录独立 ext4 卷标识，请将原分区接回原路径。")
    parent = r["parent"]
    require(parent == old[2] or parent.startswith(old[2]+"/"), "登记的安装位置异常。")
    suffix = parent[len(old[2]):]
    found = []
    for target, fs in volumes():
        if fs != "ext4":
            continue
        # Check device identity before traversing any user directory.
        try:
            with directory(target, owned=False) as mountpoint:
                if ext4_uuid(mountpoint) != old[5]:
                    continue
        except (OSError, Problem):
            continue
        found.append(target)
    require(found, "未检测到原分区。请接回并挂载后重试。")
    require(len(found) == 1, "原分区有多个挂载点，请只保留一个。")
    target = found[0]
    require(target != old[2], "挂载点未变，请刷新并检查原目录。")
    path = target + suffix
    m = r["manifest"]
    with directory(path) as d:
        v = probe(d, path)
        require(v.identity == old[:2] + (target,) + old[3:], "卷或原目录不匹配，未更改安装位置。")
        with subdir(d, m["id"]) as root, verified(root, m):
            pass
    return Reconnect(m["id"], m["name"], parent, path, v.identity, v.mount_id,
                     hashlib.sha256(encode(r)).hexdigest())


def prepare_reconnect(app_id):
    unprivileged()
    with registry() as reg:
        return reconnect_plan(read_record(reg, app_id))


def reconnect(plan):
    # Commit only on separate, explicit confirmation. No auto-run, auto-mount
    # or copy; the .maylink shortcut stores the application ID, not its path.
    unprivileged()
    with registry(True) as reg:
        r = read_record(reg, plan.app_id)
        require(reconnect_plan(r) == plan, "应用登记或挂载点发生变化，请重新确认。")
        record = plan.app_id + ".json"
        data = encode(dict(r, parent=plan.destination, volume=plan.identity))
        stats = os.fstatvfs(reg)
        amount, nodes = registration_cost(stats, len(data))
        require(stats.f_favail >= nodes and stats.f_bavail*stats.f_frsize >= RESERVE + amount,
                "用户分区登记空间或文件节点不足。")
        tmp = ".record-" + secrets.token_hex(16)
        with os.fdopen(os.open(tmp, WRITE, 0o600, dir_fd=reg), "wb") as f:
            pending = True
            try:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
                check_registry(reg)
                check_reserve(reg)
                require(read_record(reg, plan.app_id) == r, "应用登记已变化，请刷新。")
                with directory(plan.destination) as d:
                    v = probe(d, plan.destination)
                    require((v.identity, v.mount_id) == (plan.identity, plan.mount_id),
                            "原分区已断开或更换。")
                    os.replace(tmp, record, src_dir_fd=reg, dst_dir_fd=reg)
                pending = False
                try:
                    os.fsync(reg)
                except OSError as exc:
                    raise Problem("登记已更新，但持久化失败。请重新检查磁盘。") from exc
            finally:
                if pending:
                    os.unlink(tmp, dir_fd=reg)


def deb_command_path(reg):
    require(reg.kind == "deb", "不是已验证的 Debian 命令行应用。")
    require(deb_portable.runtime_ok(), "此便携程序需要 x86-64 Linux 与 glibc 2.38 或以上。")
    with opened(reg) as root, verified(root, reg.manifest):
        return os.path.join(reg.location, reg.manifest["id"], reg.manifest["entry"])


def launch(app_id):
    # Validate the signed registration and every installed byte again, including
    # inert resources. No shell, no fallback path, no inherited loader overrides.
    reg = load(app_id)
    require(reg.kind != "deb", "这是命令行工具，请在 MayOS 终端使用。")
    m = reg.manifest
    with opened(reg) as root, verified(root, m) as entry:
        env = {k: os.environ[k] for k in (
            "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "DISPLAY", "XAUTHORITY",
            "XDG_RUNTIME_DIR", "XDG_CURRENT_DESKTOP", "DBUS_SESSION_BUS_ADDRESS"
        ) if k in os.environ}
        env["PATH"] = "/usr/bin:/bin"
        return subprocess.Popen([os.path.join(reg.location, app_id, m["entry"])],
                                executable=f"/proc/self/fd/{entry}", pass_fds=(root, entry),
                                cwd=f"/proc/self/fd/{root}", env=env, stdin=subprocess.DEVNULL)

def metadata(path):
    """Public display info. Signature covers format/architecture and all fields."""
    unprivileged()
    with package(path) as (stream, m, provenance, fingerprint):
        # Debian decoding produces a bounded BytesIO, not a filesystem handle.
        if isinstance(provenance, str):
            profile = deb_portable.manifest_profile(m)
            require(profile is not None and profile.provenance == provenance,
                    "Debian 便携应用与来源不一致。")
            size = profile.archive_bytes
        else:
            size = os.fstat(stream.fileno()).st_size
        return dict(name=m["name"], id=m["id"], arch="x86-64", version=m["version"],
                    package_bytes=size,
                    installed_bytes=sum(i["bytes"] for i in m["files"].values()),
                    count=len(m["files"]), description=m.get("description", ""),
                    icon=m.get("icon", DEFAULT_ICON), fingerprint=fingerprint,
                    manifest=m, metadata_untrusted=False)


def marker(m):
    return ("MayOS-Link:1\n" + m["id"] + "\n" + m["name"] + "\n"
            + m.get("icon", DEFAULT_ICON) + "\n").encode("utf8")


def create_shortcut(app_id):
    """Only called after a successful install and an explicit per-install opt-in."""
    reg = load(app_id)
    raw = marker(reg.manifest)
    tag = None
    if reg.kind == "deb":
        with registry() as book:
            r = read_record(book, app_id)
            with tracked_record(book, app_id + ".json", r, optional=True) as seal:
                if seal is not None:
                    tag = seal["token"]
    with directory(Path.home() / "Desktop") as desktop:
        name = app_id + ".maylink"
        available(desktop, name)
        temp = ".shortcut-" + secrets.token_hex(16)
        pending = False
        try:
            with os.fdopen(os.open(temp, WRITE, 0o600, dir_fd=desktop), "wb") as f:
                pending = True
                f.write(raw)
                if tag is not None:
                    optional_tag(f.fileno(), LINK_TAG, encode(dict(token=tag, key=object_key(f.fileno()))))
                f.flush()
                os.fchmod(f.fileno(), 0o400)
                os.fsync(f.fileno())
            publish(desktop, temp, name)
            pending = False
            os.fsync(desktop)
        finally:
            if pending:
                os.unlink(temp, dir_fd=desktop)


def shortcut_registration(app_id, selected_path=None):
    reg = load(app_id)
    name = app_id + ".maylink"
    base = Path.home()/"Desktop"
    if selected_path is not None:
        require(os.fspath(selected_path) == str(base/name), "只能启动本机桌面上的已登记快捷方式。")
    with directory(base) as desktop:
        with os.fdopen(os.open(name, READ, dir_fd=desktop), "rb") as f:
            st = os.fstat(f.fileno())
            require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                    and stat.S_IMODE(st.st_mode) == 0o400 and f.read(385) == marker(reg.manifest),
                    "快捷方式无效或已更改。")
    return reg


# Optional inode-bound provenance on new, reviewed Debian installs. It does not grant trust:
# the signed-index recipe, canonical receipt, volume identity and complete payload are rechecked.
# Existing JSON/marker formats stay unchanged. No xattrs (or legacy copy) => preview only.
RECORD_TAG = "user.mayos.deb-receipt-v1"
LINK_TAG = "user.mayos.deb-shortcut-v1"
MISSING_TAG = {errno.ENODATA, errno.ENOTSUP, errno.EOPNOTSUPP}


def object_key(fd):
    return [os.fstatvfs(fd).f_fsid, os.fstat(fd).st_ino]


def optional_tag(fd, key, data):
    try:
        os.setxattr(fd, key, data, flags=os.XATTR_CREATE)
    except OSError as exc:
        if exc.errno not in {errno.ENOTSUP, errno.EOPNOTSUPP, errno.EACCES, errno.EPERM}:
            raise


def ownership_tree(root, m):
    # Only the tiny, exact immutable Hello/tree recipes reach this function.
    require(deb_portable.manifest_profile(m) is not None, "仅支持已审核的 Debian 便携应用。")
    nodes = {".": os.fstat(root).st_ino}
    for name in sorted(folders(m["files"]) | set(m["files"])):
        parent, leaf = os.path.split(name)
        with subdir(root, parent) as d:
            nodes[name] = os.stat(leaf, dir_fd=d, follow_symlinks=False).st_ino
    return nodes


def saved_leaf(token, kind):
    require(isinstance(token, str) and re.fullmatch(r"[0-9a-f]{32}", token)
            and kind in {"files","link","record"}, "暂存标识无效。")
    return ".mayos-removed-" + token + "-" + kind


@contextmanager
def tracked_record(reg, leaf, r, *, optional=False):
    with os.fdopen(os.open(leaf, READ, dir_fd=reg), "rb") as f:
        fd = f.fileno(); st = os.fstat(fd)
        raw = encode(r)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                and stat.S_IMODE(st.st_mode) == 0o600 and mount(fd)[0] == mount(reg)[0]
                and st.st_size == len(raw) and f.read(len(raw)+1) == raw, "登记已变化。")
        try:
            data = os.getxattr(fd, RECORD_TAG)
        except OSError as e:
            if e.errno not in MISSING_TAG | {errno.EPERM, errno.EACCES}: raise
            if not optional: raise Problem("没有本机安装记录，只能预览。") from None
            yield None
            return
        require(len(data) <= 2048, "本机安装记录异常。")
        seal = decode(data)
        require(set(seal) == {"token","record","digest","tree"}
                and isinstance(seal["token"],str) and re.fullmatch(r"[0-9a-f]{32}", seal["token"])
                and encode(seal["record"]) == encode(object_key(fd))
                and seal["digest"] == hashlib.sha256(raw).hexdigest(), "登记来源或内容已经变化。")
        yield seal


@dataclass(frozen=True)
class RetirePlan:
    app_id: str
    name: str
    location: str
    token: str
    # Pin mount+volume+parent identity for this individual preview/confirmation cycle.
    parents: tuple
    nodes: tuple
    record_sha: str
    size: int
    with_link: bool

    def backup_path(self):
        return os.path.join(self.location, saved_leaf(self.token, "files"))


def _stat_name(d, name):
    try: return os.stat(name, dir_fd=d, follow_symlinks=False)
    except FileNotFoundError: return None


def _state(stack, book, app_id, saved_token=None, *, recover=False):
    """All reads are fd-relative; archive names derive only from the local receipt."""
    require(app_id in {p.app_id for p in deb_portable.PROFILES}, "该应用只支持只读预览。")
    # At most one of the two registered names may exist. An interrupted
    # same-parent rename never leaves a half file, even if the process died.
    reg_token = saved_token
    if recover and _stat_name(book, saved_leaf(saved_token, "record")) is None:
        reg_token = None
    r = read_record(book, app_id, saved_token=reg_token)
    m = r["manifest"]
    require("debian" in r and deb_portable.registration_matches(m,r["debian"]), "不是已审核的便携安装。")
    rec = app_id + ".json"
    leaf = rec if reg_token is None else saved_leaf(reg_token,"record")
    seal = stack.enter_context(tracked_record(book, leaf, r))
    token = seal["token"]
    require(saved_token in (None, token), "暂存登记不匹配。")
    base = stack.enter_context(directory(r["parent"]))
    v = probe(base,r["parent"])
    require(v.identity[:len(r["volume"])] == tuple(r["volume"]), "安装分区或登记的父目录已变化。")
    archived = saved_token is not None
    def pair(d, kind, active):
        archive = saved_leaf(token,kind)
        saved = _stat_name(d,archive) is not None if recover else archived
        return (archive,active) if saved else (active,archive)
    data_src, data_dst = pair(base,"files",app_id)
    root = stack.enter_context(subdir(base,data_src))
    with verified(root,m):
        require(encode(ownership_tree(root,m)) == encode(seal["tree"]), "安装文件或目录已被替换，保留原样。")
    require(_stat_name(base,data_dst) is None, "目标已有内容，不会覆盖或合并。")
    reg_src, reg_dst = pair(book,"record",rec)
    require(_stat_name(book,reg_dst) is None, "登记目标已有内容，不会覆盖。")
    def parent_key(fd):
        return tuple(object_key(fd)) + (mount(fd)[0],os.fstat(fd).st_dev)
    parents = [parent_key(base),parent_key(book)]
    nodes = [(base,data_src,data_dst,os.fstat(root))]
    with_link = False
    try:
        desk = stack.enter_context(directory(Path.home()/"Desktop"))
    except FileNotFoundError:
        desk = None
    if desk is not None:
        parents.append(parent_key(desk))
        link_src,link_dst = pair(desk,"link",app_id+".maylink")
        require(_stat_name(desk,link_dst) is None, "桌面目标存在同名项目，保留原样。")
        st = _stat_name(desk,link_src)
        if st is not None:
            require(stat.S_ISREG(st.st_mode), "桌面同名项目不是本应用的原快捷方式。")
            f = stack.enter_context(os.fdopen(os.open(link_src, READ, dir_fd=desk), "rb"))
            fd = f.fileno(); st = os.fstat(fd); body = marker(m)
            require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                    and stat.S_IMODE(st.st_mode) == 0o400 and mount(fd)[0] == mount(desk)[0]
                    and st.st_size == len(body) and f.read(len(body)+1) == body, "快捷方式已变更，保留原样。")
            try: link_seal = os.getxattr(fd, LINK_TAG)
            except OSError as e:
                if e.errno not in MISSING_TAG: raise
                raise Problem("同名快捷方式没有本次安装的来源记录，保留原样。") from None
            require(link_seal == encode(dict(token=token,key=object_key(fd))), "快捷方式不是本次安装创建的原文件。")
            nodes.append((desk,link_src,link_dst,st))
            with_link = True
    # tracked_record holds a checked descriptor; compare the inode named at commit as well.
    rst = os.stat(reg_src,dir_fd=book,follow_symlinks=False)
    require(rst.st_ino == seal["record"][1], "登记文件已被替换。")
    nodes.append((book,reg_src,reg_dst,rst))
    plan = RetirePlan(app_id,m["name"],r["parent"],token,tuple(parents),
                      tuple((s.st_dev,s.st_ino) for _,_,_,s in nodes),
                      seal["digest"],sum(i["bytes"] for i in m["files"].values()),with_link)
    return plan,nodes


def prepare_retire(app_id):
    unprivileged()
    with registry() as reg, ExitStack() as stack:
        return _state(stack,reg,app_id)[0]


def saved_installs():
    """Find intact recoverable records, not applications by scanning other disks.
    A receipt can still be in its live name if interrupted before the last rename.
    No files are created here and nothing is automatically reactivated.
    """
    unprivileged()
    with ExitStack() as stack:
        try: book = stack.enter_context(registry())
        except FileNotFoundError: return ()
        tokens = set()
        with os.scandir(book) as listing:
            for i, entry in enumerate(listing):
                require(i < 8192, "登记目录条目太多，已停止读取。")
                hit = re.fullmatch(r"\.mayos-removed-([0-9a-f]{32})-record", entry.name)
                if hit:
                    tokens.add(hit[1])
                    require(len(tokens) <= 128, "暂存登记超过 128 项，已停止读取。")
        ids = sorted(p.app_id for p in deb_portable.PROFILES)
        for app_id in ids:
            try:
                r = read_record(book, app_id)
                with tracked_record(book, app_id+".json",r,optional=True) as seal:
                    if seal is not None: tokens.add(seal["token"])
            except (OSError, ValueError): continue
        plans = []
        for token in sorted(tokens):
            for app_id in ids:
                try:
                    with ExitStack() as reads:
                        plan,nodes = _state(reads,book,app_id,token,recover=True)
                        if any(src.startswith(".mayos-removed-") for _,src,_,_ in nodes):
                            plans.append(plan)
                except (OSError,ValueError): continue
        return tuple(sorted(plans,key=lambda p:(p.name,p.location,p.token)))


def retire(plan, *, undo=False):
    """Move (or undo) verified objects intact within their parents. Never unlink or rmtree."""
    unprivileged()
    require(type(plan) is RetirePlan, "请先查看本次移除范围。")
    with registry() as reg, ExitStack() as held:
        fcntl.flock(reg,fcntl.LOCK_EX | fcntl.LOCK_NB)
        actual,nodes = _state(held,reg,plan.app_id,plan.token if undo else None,recover=undo)
        require(actual == plan, "预览后文件、快捷方式或挂载已变更，请重新确认。")
        if undo:
            nodes = [n for n in nodes if n[1].startswith(".mayos-removed-")]
            require(nodes, "文件都已在原位，无需重复恢复。")
        check_registry(reg)
        moved = []
        try:
            for d,src,dst,expected in nodes:
                st = _stat_name(d,src)
                require(st is not None and os.path.samestat(st,expected),"原文件已经变化，停止移动。")
                publish(d,src,dst)  # renameat2(RENAME_NOREPLACE); no destructive path fallback
                moved.append((d,src,dst,expected))
                require(os.path.samestat(os.stat(dst,dir_fd=d,follow_symlinks=False),expected),"移动时文件已变化。")
                os.fsync(d)
            with ExitStack() as fresh:
                check_registry(reg)
                after,_ = _state(fresh,reg,plan.app_id,None if undo else plan.token)
                require(after == plan,"移后复核失败，尝试还原。")
        except (OSError, ValueError):
            restored = True
            for d,src,dst,expected in reversed(moved):
                try:
                    st = _stat_name(d,dst)
                    if st is None or not os.path.samestat(st,expected):
                        restored = False
                        continue
                    publish(d,dst,src)  # never overwrite concurrently added content
                    os.fsync(d)
                except OSError:
                    restored = False
            if not restored:
                raise Problem("未能完整还原；已保留所有文件。请检查原目录及隐藏暂存名 .mayos-removed-"+plan.token+"-*。") from None
            raise
    return plan


@dataclass(frozen=True)
class RemovalImpact:
    name: str
    location: str | None
    status: str
    files: tuple[str, ...] | None
    shortcut: str | None
    plan: RetirePlan | None = None
    blocked: str = ""


def preview_removal(app_id):
    """Read the recorded app only. Do not change records or suggest unknown files."""
    reg = load(app_id)
    m = reg.manifest
    parent = reg.location
    path = (os.path.join(parent, app_id) if parent.startswith("/") and
            len(parent) < 4096 and parent.isprintable() else None)
    status, files = "unavailable", None
    with ExitStack() as reads:
        try:
            root = reads.enter_context(opened(reg))
        except (OSError, Problem):
            pass  # The original volume or exact directory could not be verified.
        else:
            status = "unverified"
            try:
                with verified(root, m):
                    files = tuple(sorted(m["files"]))
            except (OSError, Problem):
                pass  # Even an extra unlisted file makes the set uncertain.
            else:
                status = "verified"

    # A matching Desktop marker is independent of the mounted app files.
    shortcut = None
    try:
        marked = shortcut_registration(app_id)
    except (OSError, Problem):
        pass
    else:
        require(marked == reg, "应用登记已变更，请刷新后再预览。")
        shortcut = str(Path.home() / "Desktop" / (app_id + ".maylink"))
    plan, blocked = None, ""
    if reg.kind == "deb" and status == "verified":
        try:
            candidate = prepare_retire(app_id)
            require(path == os.path.join(candidate.location,app_id) and m["name"] == candidate.name
                    and (shortcut is not None) == candidate.with_link, "预览期间登记或快捷方式已变化，请刷新。")
            plan = candidate
        except (OSError, ValueError) as exc:
            blocked = str(exc) if isinstance(exc,Problem) else "无法安全核对暂存位置，只能预览。"
    return RemovalImpact(m["name"], path, status, files, shortcut, plan, blocked)


def launch_shortcut(app_id, selected_path=None):
    shortcut_registration(app_id, selected_path)
    return launch(app_id)
