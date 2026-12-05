"""Archive Manager data and filesystem regression tests."""
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

binary = Path(sys.argv[1]).resolve()


def run(*args, ok=True):
    result = subprocess.run([binary, *args], capture_output=True, text=True, timeout=20)
    assert (result.returncode == 0) == ok, (args, result.stderr)
    return result.stdout


with tempfile.TemporaryDirectory(prefix="mayos-archive-test-") as directory:
    root = Path(directory)
    text = root / "问候 test.txt"
    text.write_text("MayOS archive test\n")
    other = root / "second.txt"
    other.write_text("second file\n")
    archive = root / "test.zip"
    run("--zip", archive, text, other)
    assert text.name in run("--list", archive)
    target = root / "zip-out"
    run("--extract", archive, target)
    assert (target / text.name).read_bytes() == text.read_bytes()
    assert (target / other.name).read_bytes() == other.read_bytes()
    preserved = archive.read_bytes()
    run("--zip", archive, other, ok=False)
    run("--extract", archive, target, ok=False)
    assert archive.read_bytes() == preserved

    archive = root / "test.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(text, arcname="./nested/" + text.name)
    run("--extract", archive, root / "tar-out")
    assert (root / "tar-out/nested" / text.name).read_bytes() == text.read_bytes()

    seven_zip = shutil.which("7zz") or shutil.which("7z")
    if seven_zip:
        archive = root / "test.7z"
        subprocess.run([seven_zip, "a", str(archive), text.name], cwd=root, check=True, capture_output=True)
        assert text.name in run("--list", archive)
        run("--extract", archive, root / "7z-out")
        assert (root / "7z-out" / text.name).read_bytes() == text.read_bytes()

    for name in ("../outside.txt", str(root / "outside.txt")):
        archive = root / "bad.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("safe-first.txt", b"safe")
            zf.writestr(name, b"unsafe")
        run("--extract", archive, root / "bad-out", ok=False)
        assert not (root / "outside.txt").exists()
        assert not (root / "bad-out").exists()

    archive = root / "links.tar"
    with tarfile.open(archive, "w") as tf:
        entry = tarfile.TarInfo("link")
        entry.type = tarfile.SYMTYPE
        entry.linkname = ".."
        tf.addfile(entry)
        tf.addfile(tarfile.TarInfo("link/outside.txt"), io.BytesIO())
    run("--extract", archive, root / "bad-out", ok=False)
    assert not (root / "bad-out").exists()

    archive = root / "damaged.zip"
    archive.write_bytes(b"not an archive")
    run("--list", archive, ok=False)
    run("--extract", archive, root / "bad-out", ok=False)
    assert not (root / "bad-out").exists()
    assert not list(root.glob(".mayos-archive-*")), "Temporary output was left behind"

print("PASS archive listing, extraction, ZIP creation, safe paths, rollback and no overwrite")
