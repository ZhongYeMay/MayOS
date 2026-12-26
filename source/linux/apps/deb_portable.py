"""Two explicit private Debian portable recipes, not an APT/dpkg installer.

Authorization is by immutable whole-archive length and SHA-256, never by
filename, package metadata or discovery catalogs. Only reviewed short regular
members, each with a separate digest, leave the decoder. No scripts or tools.
"""
from dataclasses import dataclass
import hashlib
import io
import lzma
import os
import re
import tarfile

INTERPRETER = "/lib64/ld-linux-x86-64.so.2"
MAX_TAR = 512 * 1024


@dataclass(frozen=True)
class Profile:
    package: str
    version: str
    archive_bytes: int
    sha256: str
    app_id: str
    name: str
    description: str
    entry: str
    members: tuple

    @property
    def provenance(self):
        return f"debian-trixie-{self.package}/{self.version}/amd64/{self.sha256}"

    @property
    def control_identity(self):
        # Both audited archives have exactly these relation and script properties.
        return (self.package, self.version, "amd64", self.archive_bytes, (),
                (), ("libc6 (>= 2.38)",), ())

    def manifest(self):
        return {"id": self.app_id, "name": self.name, "version": self.version,
                "description": self.description, "entry": self.entry,
                "files": {dst: {"bytes": size, "sha256": sha}
                          for _, dst, size, sha in self.members}}


HELLO = Profile(
    "hello", "2.10-5", 53228, "4536aabbb75ec21ffe161099ee4b97274945770bdb0682e25ec322421211ca5e",
    "org.gnu.hello", "GNU Hello", "GNU Hello command; user-local copy with Debian copyright notice.",
    "bin/hello", (
        ("./usr/bin/hello", "bin/hello", 35544, "bfda3fef063414535d116a04689caf300568e0691318bcf255f932930508311b"),
        ("./usr/share/doc/hello/copyright", "copyright", 2264, "c3d6d02b6210ec90f78926b2da9509ad4372c22450599a0015f26ee05c07a9c6"),
    ))
TREE = Profile(
    "tree", "2.2.1-1", 59392, "123f5e15790fee551c52f56bb930e3eadd77f74af0819c8bec243e26521e98f5",
    "org.mayos.portable.tree", "tree", "以树形列出目录内容。便携安装保留命令和 Debian 版权声明，不写入系统目录。",
    "bin/tree", (
        ("./usr/bin/tree", "bin/tree", 93744, "80a66b71d56e9ffc300a07f61e3f3d8d61c184d38afc91c86c701cd10bd4ee9a"),
        ("./usr/share/doc/tree/copyright", "copyright", 916, "4ee5947ea620c8ca12700001ee25e08cc4ada114185b08934f21cd6a89a7b349"),
    ))
PROFILES = (HELLO, TREE)
SIZES = frozenset(p.archive_bytes for p in PROFILES)

# Historical GNU Hello pins used by the original D100 acceptance harness.
ARCHIVE_BYTES, ARCHIVE_SHA256, APP_ID = HELLO.archive_bytes, HELLO.sha256, HELLO.app_id
VERSION, MEMBERS, PROVENANCE = HELLO.version, HELLO.members, HELLO.provenance


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def archive_profile(blob):
    if len(blob) not in SIZES:
        return None
    fingerprint = digest(blob)
    return next((p for p in PROFILES if p.archive_bytes == len(blob) and p.sha256 == fingerprint), None)


def accepted(blob):
    return archive_profile(blob) is not None


def prefixed_manifest():
    # Historical, recipe-specific API. New callers must select by archive bytes.
    return HELLO.manifest()


def manifest_profile(m):
    # Dict equality alone would accept numerically equal JSON floats.
    if (type(m) is not dict or type(m.get("files")) is not dict or
            any(type(v) is not dict or type(v.get("bytes")) is not int for v in m["files"].values())):
        return None
    return next((p for p in PROFILES if m == p.manifest()), None)


def registration_matches(m, label):
    p = manifest_profile(m)
    return p is not None and p.provenance == label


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
    profile = archive_profile(blob)
    if profile is None or not blob.startswith(b"!<arch>\n"):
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
        if not 0 < count <= profile.archive_bytes:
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
    items = {src: (dst, size, sha) for src, dst, size, sha in profile.members}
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
    if set(out) != {dst for _, dst, _, _ in profile.members}:
        raise ValueError("missing allowlisted member")
    return io.BytesIO(b"".join(out[name] for name in sorted(out)))
