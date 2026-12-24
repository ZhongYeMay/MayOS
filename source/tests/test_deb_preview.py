"""Read-only Debian preview fixtures, no package install required."""
import gzip
import io
import lzma
from pathlib import Path
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/apps"))
from deb_preview import inspect, Problem


def member(name, raw):
    return (f"{name + '/':16}{0:12}{0:6}{0:6}{100644:8}{len(raw):10}`\n".encode()
            + raw + (b"\n" if len(raw) % 2 else b""))


def fixture(metadata, suffix="", kind=tarfile.REGTYPE, name="./control"):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        item = tarfile.TarInfo(name)
        item.type = kind
        item.size = len(metadata)
        archive.addfile(item, io.BytesIO(metadata))
    raw = stream.getvalue()
    if suffix == ".gz":
        raw = gzip.compress(raw)
    elif suffix == ".xz":
        raw = lzma.compress(raw)
    return b"!<arch>\n" + member("debian-binary", b"2.0\n") + member("control.tar"+suffix, raw)


def main():
    data = b"Package: mayos-qa\nVersion: 1.2-3\nArchitecture: amd64\nInstalled-Size: 902\nDescription: Test only\n harmless\n"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "space 中文.deb"
        for suffix in ("", ".gz", ".xz"):
            blob = fixture(data, suffix)
            path.write_bytes(blob)
            assert inspect(path) == dict(name="mayos-qa", version="1.2-3", arch="amd64",
                                         installed_bytes=902*1024, description="Test only\nharmless",
                                         compression={"": "未压缩", ".gz": "gzip", ".xz": "xz"}[suffix],
                                         scripts=(), dependencies={"pre-depends": (), "depends": (), "recommends": ()},
                                         package_bytes=len(blob), metadata_untrusted=True)
            print("PASS valid", suffix or "raw")
        for label, value in [
            ("invalid magic", b"junk"),
            ("truncated", fixture(data)[:-1]),
            ("symlink control", fixture(data, kind=tarfile.SYMTYPE)),
            ("outside path", fixture(data, name="../../control")),
            ("duplicated field", fixture(data+b"PACKAGE: other\n")),
            ("gzip size cap", fixture(data+b"x"*1024**2, ".gz")),
            ("xz size cap", fixture(data+b"x"*1024**2, ".xz")),
        ]:
            path.write_bytes(value)
            try:
                inspect(path)
            except Problem:
                print("PASS refused", label)
            else:
                raise AssertionError(label)
        path.write_bytes(fixture(data))
        link = path.with_name("link.deb")
        link.symlink_to(path)
        try:
            inspect(link)
        except Problem:
            print("PASS refused symlink package")
        else:
            raise AssertionError("symlink package")


if __name__ == "__main__":
    main()
