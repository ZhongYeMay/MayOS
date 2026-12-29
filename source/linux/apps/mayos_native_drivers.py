"""Read-only Linux driver inventory for the MayOS x86_64 Device Manager.
No module loading, commands from modprobe.d, network, mounting, or hardware writes.
The original HP5 table is not a substitute for the running kernel's alias index.
"""
import ctypes as ct
import hashlib
import os
from pathlib import Path
import re
import stat

_BASE = Path("/usr/lib/modules")
_SPLIT = Path("/usr/lib/mayos-drivers/current/modules")
_SYS = Path("/sys/bus")
_REL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,79}\Z")
_MOD = re.compile(rb"[A-Za-z0-9][A-Za-z0-9_-]{0,62}\Z")
_D = os.O_DIRECTORY | os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
_F = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW
_SHAPES = {
    "PCI": "pci:v0000(####)d0000(####)sv########sd########bc##sc##i##",
    "USB": "usb:v(####)p(####)d####dc##dsc##dp##ic##isc##ip##in##",
    "SDIO": "sdio:c##v(####)d(####)",
}
_PAT = {k: re.compile(v.replace("#", "[0-9a-fA-F]").encode()) for k, v in _SHAPES.items()}
_R1_NAME = "iwlwifi-cc-a0-77.ucode"
_R1_SHA = "5ce36940730978084db11d36b312dd922841622aa0fdf0c0cfe000e5205d4c11"
_R1_PLAN = "763043e19148d3c0a383c83eb50944fd6a7e1cc6028d2d145640c0b79f728753"
_R1_IMAGE = "1a37280d940acd93856f1aa9c79bd0c4b96ba7c2a4ab35c02718263e82f39ca8"
_R1_KERNEL = "6.12.122+deb13-amd64"
_ROOT_DIGEST = b"7e5e790e795f0e59eb364e1f304960ee46112f0b29fad492a42d50570d5c2f1e\n"


class Uncertain(ValueError):
    pass


def _trusted(st, directory=False):
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(st.st_mode) or st.st_uid or st.st_gid or st.st_mode & 0o022:
        raise Uncertain("untrusted path")


def _parent(path):
    """Open only fixed canonical system paths. Caller owns the parent fd."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or len(path.parts) < 2:
        raise Uncertain("invalid path")
    fd = os.open("/", _D)
    try:
        _trusted(os.fstat(fd), True)
        for component in path.parts[1:-1]:
            nxt = os.open(component, _D, dir_fd=fd)
            os.close(fd)
            fd = nxt
            _trusted(os.fstat(fd), True)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _id(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _regular(path, *, limit, content=False):
    path = Path(path)
    parent = _parent(path)
    try:
        fd = os.open(path.name, _F, dir_fd=parent)
        try:
            st = os.fstat(fd)
            _trusted(st)
            if not 0 < st.st_size <= limit:
                raise Uncertain("size")
            if content:
                with os.fdopen(os.dup(fd), "rb") as stream:
                    raw = stream.read(limit + 1)
                if len(raw) != st.st_size:
                    raise Uncertain("short read")
            if _id(os.stat(path.name, dir_fd=parent, follow_symlinks=False)) != _id(st):
                raise Uncertain("changed")
            return raw if content else st.st_size
        finally:
            os.close(fd)
    finally:
        os.close(parent)


def _r1_pair(release, arch):
    """Never learn trust from a disc; check the protected R1 identity exactly."""
    if (release, arch) != (_R1_KERNEL, "x86_64"):
        return False
    for part in ("edition", "hardware-preview", "driver-base"):
        path = Path("/etc/mayos") / part
        fd = _parent(path)
        try:
            try:
                os.stat(part, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                return False
        finally:
            os.close(fd)
    pins = (("/etc/mayos/r1-firmware-base", b"r1-firmware-v1\n"),
            ("/etc/mayos/r1-origin-root-sha256", _ROOT_DIGEST),
            ("/etc/mayos-linux-release", b"0.5.4\n"))
    for path, wanted in pins:
        if _regular(path, limit=len(wanted), content=True) != wanted:
            return False
    plan = _regular("/usr/share/mayos/r1-firmware-disc.json", limit=751, content=True)
    return len(plan) == 751 and hashlib.sha256(plan).hexdigest() == _R1_PLAN


def paired_r1():
    try:
        u = os.uname()
        return _r1_pair(u.release, u.machine)
    except (OSError, ValueError):
        return False


def r1_file_status():
    """Only the known split-link and protected file, never arbitrary symlink traversal."""
    source = Path("/usr/lib/firmware") / _R1_NAME
    dest = Path("/usr/lib/mayos-r1-firmware/current/firmware") / _R1_NAME
    fd = _parent(source)
    try:
        st = os.stat(source.name, dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISLNK(st.st_mode) or st.st_uid or st.st_gid or os.readlink(source.name, dir_fd=fd) != str(dest):
            raise Uncertain("unexpected firmware slot")
        try:
            raw = _regular(dest, limit=1367700, content=True)
        except FileNotFoundError:
            label = "未在配对插槽中找到固件"
        else:
            label = ("配套固件字节与基盘记录一致" if len(raw) == 1367700 and
                     hashlib.sha256(raw).hexdigest() == _R1_SHA else "固件内容不匹配")
        if _id(st) != _id(os.stat(source.name, dir_fd=fd, follow_symlinks=False)):
            raise Uncertain("changed")
        return label
    finally:
        os.close(fd)


def _read_alias(fd, row):
    part = os.open("modalias", _F, dir_fd=fd)
    try:
        if not stat.S_ISREG(os.fstat(part).st_mode):
            raise Uncertain("alias")
        raw = os.read(part, 160)
    finally:
        os.close(part)
    if not raw.endswith(b"\n") or len(raw) >= 160:
        raise Uncertain("alias")
    match = _PAT[row["bus"]].fullmatch(raw[:-1])
    if not match or b":".join(match.groups()).decode().lower() != row["model"].lower():
        raise Uncertain("identity")
    return raw[:-1]


def _modfile(raw, folder, release):
    if not raw:
        return "未找到模块路径"
    p = Path(os.fsdecode(raw))
    try:
        rel = p.relative_to(folder)
    except ValueError:
        return "路径不属于当前内核"
    if (".." in rel.parts or not rel.parts or
            not re.fullmatch(r"[A-Za-z0-9_.+-]+\.ko(?:\.(?:gz|xz|zst))?", rel.name)):
        return "路径状态未知"
    try:
        fd = _parent(p)
        try:
            st = os.stat(p.name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISLNK(st.st_mode):
                target = _SPLIT / release / rel
                if st.st_uid or st.st_gid or os.readlink(p.name, dir_fd=fd) != str(target):
                    raise Uncertain("unexpected module slot")
                _regular(target, limit=128 << 20)
            else:
                _trusted(st)
                if not 0 < st.st_size <= 128 << 20:
                    raise Uncertain("module size")
        finally:
            os.close(fd)
    except FileNotFoundError:
        return "索引有记录，未找到模块文件"
    except (ValueError, OSError):
        return "模块文件状态未知"
    return "本机有模块文件（未验证可加载性）"


def _kmod(release, alias):
    folder = _BASE / release
    # Do not silently fall back to another release, handwritten aliases or scripts.
    for index in ("modules.dep.bin", "modules.alias.bin"):
        _regular(folder / index, limit=128 << 20)
    # MayOS target is Debian amd64. Use the system library at its ABI path,
    # never an environment search, user config, symlink to arbitrary providers or program.
    lib = ct.CDLL("/usr/lib/x86_64-linux-gnu/libkmod.so.2")
    P, S, I = ct.c_void_p, ct.c_char_p, ct.c_int
    signatures = {
        "kmod_new": (P, [S, ct.POINTER(S)]), "kmod_unref": (P, [P]),
        "kmod_load_resources": (I, [P]),
        "kmod_module_new_from_lookup": (I, [P, S, ct.POINTER(P)]),
        "kmod_list_next": (P, [P, P]), "kmod_module_get_module": (P, [P]),
        "kmod_module_get_path": (S, [P]), "kmod_module_get_name": (S, [P]),
        "kmod_module_get_initstate": (I, [P]),
        "kmod_module_unref": (P, [P]), "kmod_module_unref_list": (I, [P]),
    }
    for symbol, (ret, args) in signatures.items():
        fn = getattr(lib, symbol)
        fn.restype, fn.argtypes = ret, args
    empty = (S * 1)(None)  # Exclude modprobe.d and command aliases.
    ctx = lib.kmod_new(os.fsencode(folder), empty)
    if not ctx:
        raise Uncertain("kmod initialization")
    head = P()
    try:
        if lib.kmod_load_resources(ctx) < 0:
            raise Uncertain("incomplete indexes")
        if lib.kmod_module_new_from_lookup(ctx, alias, ct.byref(head)) < 0:
            raise Uncertain("lookup failed")
        seen, result = set(), []
        pos = head.value
        while pos:
            if len(seen) >= 32 or pos in seen:
                raise Uncertain("oversize match")
            seen.add(pos)
            mod = lib.kmod_module_get_module(pos)
            if not mod:
                raise Uncertain("invalid match")
            try:
                name = lib.kmod_module_get_name(mod)
                if not name or not _MOD.fullmatch(name):
                    raise Uncertain("invalid module name")
                filename = lib.kmod_module_get_path(mod)
                if not filename and lib.kmod_module_get_initstate(mod) == 0:
                    label = "编入内核"
                else:
                    label = _modfile(filename, folder, release)
                record = name.decode("ascii"), label
                if record not in result:
                    result.append(record)
            finally:
                lib.kmod_module_unref(mod)
            pos = lib.kmod_list_next(head, pos)
        return tuple(result)
    finally:
        if head.value:
            lib.kmod_module_unref_list(head)
        lib.kmod_unref(ctx)


def _device_lookup(row, release):
    bus = _SYS / row["bus"].lower()
    outer = os.stat(bus)
    with os.scandir(bus / "devices") as entries:
        for i, entry in enumerate(entries):
            if i >= 512:
                raise Uncertain("inventory bound")
            # The bus directory is kernel-owned; all its entries are sysfs links.
            try:
                node = entry.stat()
            except FileNotFoundError:
                continue
            if f"{node.st_dev}:{node.st_ino}" != row["key"]:
                continue
            fd = os.open(entry.path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                if not os.path.samestat(node, os.fstat(fd)) or not os.path.samestat(outer, os.stat("subsystem", dir_fd=fd)):
                    raise Uncertain("device replaced")
                alias = _read_alias(fd, row)
                candidates = _kmod(release, alias)
                if (alias != _read_alias(fd, row) or
                        not os.path.samestat(node, os.stat(entry.path))):
                    raise Uncertain("device changed")
                return candidates
            finally:
                os.close(fd)
    raise Uncertain("device no longer present")


def inspect_selected(row, partial):
    """Local on-demand facts only; do not merge arbitrary names into copy/export."""
    u = os.uname()
    if u.machine != "x86_64" or not _REL.fullmatch(u.release):
        return "当前 MayOS 构建不支持此内核架构或版本标识。"
    lines = ["运行内核：" + u.release + "  /  " + u.machine]
    if partial or row.get("bus") not in _PAT:
        return "\n".join(lines + ["总线信息不完整，未推断匹配关系。"])
    try:
        candidates = _device_lookup(row, u.release)
    except (AttributeError, OSError, UnicodeError, ValueError, KeyError):
        candidates = ()
        lines.append("无法核实该设备或本机模块索引；不能据此判定缺少驱动。")
    else:
        lines.append("当前系统索引中没有匹配项。" if not candidates else "与设备 modalias 匹配的 Linux 模块：")
        lines.extend("  " + module + "   " + status for module, status in candidates)
    if (row["bus"] == "PCI" and row["model"].lower().startswith("8086:") and
            (row.get("driver") == "iwlwifi" or any(name == "iwlwifi" for name, _ in candidates))
            and paired_r1()):
        try:
            label = r1_file_status()
        except (OSError, ValueError):
            label = "配套固件状态未知"
        lines += ["", "R1 可选 Intel 固件：" + _R1_NAME, label + "。此型号是否需要或已加载它，仍须设备证据。"]
    lines += ["", "匹配不等于已绑定。此页不会加载模块、联网、安装或更改驱动；签名、依赖以及真实设备功能仍须单独验证。"]
    return "\n".join(lines)
