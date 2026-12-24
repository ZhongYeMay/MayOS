#!/usr/bin/python3
"""Check that UTF-8 ZIP names survive libarchive and render like native Files."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
from zipfile import ZipFile

from PIL import ImageChops

from test_window_chrome import BIN, frame, geometry, window, x


def capture(program, class_name, path, tag):
    app = subprocess.Popen([BIN / program, path])
    try:
        wid = window(class_name)
        x("windowfocus", "--sync", wid)
        time.sleep(.45)
        left, top, _, _ = geometry(wid)
        return frame(f"MayOS-{tag}-CJK-1080p"), left, top
    finally:
        app.terminate()
        app.wait(timeout=5)


def verify(home):
    records = home / "Documents"
    records.mkdir()
    names = ["テストノート.md", "项目清单.txt"]
    archive = home / "工作区.zip"
    with ZipFile(archive, "w") as stream:
        for item in names:
            (records / item).write_text(item, encoding="utf-8")
            stream.write(records / item, item)
    with ZipFile(archive) as stream:
        assert all(info.flag_bits & 0x800 for info in stream.infolist())
    program = BIN / "mayos-archive"
    listing = subprocess.check_output([program, "--list", archive]).decode("utf-8")
    assert [row.split("\t", 1)[1] for row in listing.splitlines()] == names, listing
    output = home / "extracted"
    subprocess.run([program, "--extract", archive, output], check=True, timeout=10)
    for item in names:
        assert (output / item).read_bytes() == (records / item).read_bytes()
    print("PASS UTF-8 ZIP: names and contents round-trip via list and extract", flush=True)

    files, fx, fy = capture("mayos-files", "MayOSFiles", records, "Files")
    preview, ax, ay = capture("mayos-archive", "MayOSArchive", archive, "Archive")
    # Both readers must draw the same glyphs on their own row backgrounds.
    # Count deltas above the panel contrast rather than comparing backgrounds.
    for index, name in enumerate(names):
        def glyphs(image, start, baseline):
            return image.crop((start, baseline - 15, start + 145, baseline + 6)).convert("L")
        expected = glyphs(files, fx + 209, fy + 164 + index * 32)
        actual = glyphs(preview, ax + 35, ay + 220 + index * 25)
        assert sum(expected.histogram()[130:]) > 70
        delta = ImageChops.difference(expected, actual)
        mismatch = sum(delta.histogram()[25:])
        assert mismatch < 10, (name, mismatch)
    print("PASS Japanese and Chinese names match Files glyphs in archive preview")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mayos-archive-cjk-") as temp:
        os.environ["HOME"] = temp
        verify(Path(temp))
