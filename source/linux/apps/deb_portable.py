"""One reviewed, user-local Debian recipe, not an APT/dpkg installer.

Never infer support from filename or the untrusted control manifest.  The
archive pin is from the Debian trixie signed index already verified for D22.
Runtime decodes only the bounded, exact approved bytes and pulls only the two
allowlisted regular members.  No tools, hooks, system package state or network.
"""
import hashlib
import io
import lzma
import os
import re
import tarfile

ARCHIVE_BYTES = 53228
ARCHIVE_SHA256 = "4536aabbb75ec21ffe161099ee4b97274945770bdb0682e25ec322421211ca5e"
PROVENANCE = "debian-trixie-hello/2.10-5/amd64/" + ARCHIVE_SHA256
APP_ID = "org.gnu.hello"
VERSION = "2.10-5"
INTERPRETER = "/lib64/ld-linux-x86-64.so.2"
MAX_TAR = 512 * 1024
MEMBERS = (
    ("./usr/bin/hello", "bin/hello", 35544,
     "bfda3fef063414535d116a04689caf300568e0691318bcf255f932930508311b"),
    ("./usr/share/doc/hello/copyright", "copyright", 2264,
     "c3d6d02b6210ec90f78926b2da9509ad4372c22450599a0015f26ee05c07a9c6"),
)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def accepted(blob):
    return len(blob) == ARCHIVE_BYTES and digest(blob) == ARCHIVE_SHA256


def prefixed_manifest():
    return {"id": APP_ID, "name": "GNU Hello", "version": VERSION,
            "description": "GNU Hello command; user-local copy with Debian copyright notice.",
            "entry": "bin/hello",
            "files": {dst: {"bytes": size, "sha256": sha} for _, dst, size, sha in MEMBERS}}


def runtime_ok():
    try:
        libc = os.confstr("CS_GNU_LIBC_VERSION")
        m = re.fullmatch(r"glibc ([0-9]+)\.([0-9]+)(?:\.[0-9]+)?", libc or "")
        return (os.uname().sysname == "Linux" and os.uname().machine == "x86_64"
                and m is not None and tuple(map(int, m.groups())) >= (2, 38)
                and os.path.isfile(INTERPRETER))
    except (OSError, ValueError):
        return False


def payload(blob):
    try:
        return _payload(blob)
    except (OSError, EOFError, lzma.LZMAError, tarfile.TarError) as e:
        raise ValueError("cannot decode the approved Debian payload") from e


def _payload(blob):
    if not accepted(blob) or not blob.startswith(b"!<arch>\n"):
        raise ValueError("wrong Debian archive")
    stream = io.BytesIO(blob[8:])
    result = {}
    for expected in (b"debian-binary", b"control.tar.xz", b"data.tar.xz"):
        h = stream.read(60)
        size = h[48:58].strip()
        if (len(h) != 60 or h[:16].strip().rstrip(b"/") != expected
                or h[58:] != b"`\n" or not size.isdigit()):
            raise ValueError("invalid ar member")
        count = int(size)
        if not 0 < count <= ARCHIVE_BYTES:
            raise ValueError("invalid ar member size")
        b = stream.read(count)
        if len(b) != count or (count % 2 and stream.read(1) != b"\n"):
            raise ValueError("short ar member")
        result[expected] = b
    if stream.read(1) or result[b"debian-binary"] != b"2.0\n":
        raise ValueError("invalid Debian archive version")
    xz = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=32 * 1024**2)
    raw = xz.decompress(result[b"data.tar.xz"], max_length=MAX_TAR + 1)
    if not xz.eof or xz.unused_data or not 0 < len(raw) <= MAX_TAR:
        raise ValueError("invalid XZ payload")
    items = {src: (dst, size, sha) for src, dst, size, sha in MEMBERS}
    out = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for item in tar:
            if item.name not in items:
                continue
            dst, size, sha = items[item.name]
            if (dst in out or item.type != tarfile.REGTYPE or item.sparse
                    or item.size != size or item.mode & 0o7022):
                raise ValueError("unexpected allowed member")
            with tar.extractfile(item) as f:
                data = f.read(size + 1)
            if len(data) != size or digest(data) != sha:
                raise ValueError("member checksum mismatch")
            out[dst] = data
    if set(out) != {dst for _, dst, _, _ in MEMBERS}:
        raise ValueError("missing allowlisted member")
    return io.BytesIO(b"".join(out[name] for name in sorted(out)))
