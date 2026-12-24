"""Read-only Debian control manifest preview. No scripts, data archive or package manager."""
import ctypes as c
import io
import lzma
import os
import re
import stat
import tarfile
import zlib

from portable_store import Problem, directory

LIMIT = 1024 * 1024
FORMAT = "不是受支持的 Debian 软件包，或控制清单已损坏。"
ZSTD_LIB = "/usr/lib/x86_64-linux-gnu/libzstd.so.1"
FORMATS = {b"control.tar": "未压缩", b"control.tar.gz": "gzip",
           b"control.tar.xz": "xz", b"control.tar.zst": "zstd"}
SCRIPTS = ("preinst", "postinst", "prerm", "postrm", "config")
RELATIONS = ("pre-depends", "depends", "recommends")


def need(condition):
    if not condition:
        raise Problem(FORMAT)


def decompress_zstd(raw):
    """One standard frame, fixed output storage, no external dictionary or subprocess."""
    need(0 < len(raw) <= LIMIT and raw.startswith(b"\x28\xb5\x2f\xfd"))
    try:
        lib = c.CDLL(ZSTD_LIB)
        frame_size = lib.ZSTD_findFrameCompressedSize
        frame_size.argtypes, frame_size.restype = [c.c_char_p, c.c_size_t], c.c_size_t
        decompress = lib.ZSTD_decompress
        decompress.argtypes = [c.c_void_p, c.c_size_t, c.c_char_p, c.c_size_t]
        decompress.restype = c.c_size_t
    except (OSError, AttributeError):
        raise Problem("缺少系统 zstd 解码库，无法预览此控制清单。") from None
    # Both functions return a large size_t on error. Never derive an allocation
    # from the untrusted frame header; the one-shot decoder uses our output buffer.
    need(frame_size(raw, len(raw)) == len(raw))
    output = c.create_string_buffer(LIMIT)
    size = decompress(output, LIMIT, raw, len(raw))
    need(0 < size <= LIMIT)
    return output.raw[:size]


def decode_control(name, raw):
    if name not in FORMATS:
        raise Problem("仅支持未压缩、gzip、xz 和 zstd 格式的控制清单。")
    if name == b"control.tar.gz":
        dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = dec.decompress(raw, LIMIT + 1)
        need(dec.eof and not dec.unused_data)
    elif name == b"control.tar.xz":
        dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=32 * LIMIT)
        raw = dec.decompress(raw, max_length=LIMIT + 1)
        need(dec.eof and not dec.unused_data)
    elif name == b"control.tar.zst":
        raw = decompress_zstd(raw)
    need(0 < len(raw) <= LIMIT)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        found = None
        scripts = set()
        for item in archive:
            if item.name in ("control", "./control"):
                need(found is None and item.type in (tarfile.REGTYPE, tarfile.AREGTYPE)
                     and not item.sparse and 0 < item.size <= 64 * 1024)
                found = archive.extractfile(item).read()
                need(len(found) == item.size)
            elif item.name.removeprefix("./") in SCRIPTS:
                scripts.add(item.name.removeprefix("./"))
        need(found is not None)
        return found.decode("utf-8"), FORMATS[name], tuple(x for x in SCRIPTS if x in scripts)


def control(stream, size):
    need(stream.read(8) == b"!<arch>\n")
    version = False
    for _ in range(32):
        header = stream.read(60)
        need(len(header) == 60 and header[-2:] == b"`\n")
        name = header[:16].strip().rstrip(b"/")
        length = header[48:58].strip()
        need(length.isdigit())
        count = int(length)
        start = stream.tell()
        need(start + count + (count % 2) <= size)
        if name == b"debian-binary":
            need(not version and count == 4 and stream.read(4) == b"2.0\n")
            version = True
        elif name.startswith(b"control.tar"):
            need(version and 0 < count <= LIMIT)
            raw = stream.read(count)
            need(len(raw) == count)
            return decode_control(name, raw)
        stream.seek(start + count + (count % 2))
    raise Problem(FORMAT)


def relations(value):
    """Display declared clauses, NOT a dependency solver or list of missing packages."""
    if not value:
        return ()
    need(len(value) <= 16384)
    groups = tuple(" ".join(g.split()) for g in value.split(","))
    need(len(groups) <= 512 and all(0 < len(g) <= 1024 and g.isascii() and g.isprintable()
                                     and all(alt.strip() for alt in g.split("|")) for g in groups))
    return groups


def inspect(path):
    path = os.fspath(path)
    need(path.lower().endswith(".deb"))
    parent, name = os.path.split(path)
    try:
        with directory(parent, owned=False) as parent_fd:
            fd = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent_fd)
            try:
                st = os.fstat(fd)
                need(stat.S_ISREG(st.st_mode))
                with open(f"/proc/self/fd/{fd}", "rb") as stream:
                    data, compression, scripts = control(stream, st.st_size)
            finally:
                os.close(fd)
        fields = {}
        key = None
        for line in data.split("\n"):
            if line.startswith((" ", "\t")):
                need(key is not None)
                if key == "description" or key in RELATIONS:
                    fields[key].append(line.lstrip())
            elif line:
                tag, sep, value = line.partition(":")
                key = tag.lower()
                need(bool(sep and re.fullmatch(r"[a-zA-Z0-9-]+", tag) and key not in fields))
                fields[key] = [value.strip()]
            elif fields:
                break
        fields = {k: ("\n" if k == "description" else " ").join(v) for k, v in fields.items()}
        for field, pattern in (("package", r"[a-z0-9][a-z0-9+.-]{1,127}"),
                               ("version", r"[0-9][A-Za-z0-9.+:~\-]{0,127}"),
                               ("architecture", r"[a-z0-9][a-z0-9-]{0,31}")):
            need(re.fullmatch(pattern, fields.get(field, "")))
        installed = fields.get("installed-size", "")
        need(not installed or re.fullmatch("[0-9]{1,12}", installed))
        desc = "".join(c if c.isprintable() or c == "\n" else " " for c in fields.get("description", ""))[:1800]
        return dict(name=fields["package"], version=fields["version"], arch=fields["architecture"],
                    description=desc, package_bytes=st.st_size, compression=compression, scripts=scripts,
                    dependencies={k: relations(fields.get(k, "")) for k in RELATIONS},
                    installed_bytes=int(installed) * 1024 if installed else None, metadata_untrusted=True)
    except Problem:
        raise
    except (OSError, ValueError, EOFError, zlib.error, RecursionError, lzma.LZMAError, tarfile.TarError):
        raise Problem(FORMAT) from None
