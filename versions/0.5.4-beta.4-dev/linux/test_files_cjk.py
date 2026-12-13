#!/usr/bin/python3
"""Compare rendered glyph masks, not just filenames on disk. Requires a CJK font."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

from test_window_chrome import BIN, frame, geometry, window, x


with tempfile.TemporaryDirectory(prefix="mayos-fonts-") as temp:
    home = Path(temp)
    # First and third rows have the same background and identical byte counts.
    for letter in ("あ", "中", "漢"):
        name = letter * 60 + ".x"
        assert len(name.encode()) == 182
        (home / name).touch()
    files = subprocess.Popen([BIN / "mayos-files", home], env=dict(os.environ, HOME=temp))
    try:
        wid = window("MayOSFiles")
        x("windowfocus", "--sync", wid)
        time.sleep(.5)
        left, top, _, _ = geometry(wid)
        picture = frame("MayOS-Files-CJK-1080p")
        def row(index):
            y = top + 144 + index * 32 + 4
            return picture.crop((left + 250, y, left + 497, y + 24)).convert("L")
        a, b = row(0), row(2)
        assert min(a.getextrema()[1], b.getextrema()[1]) > 120
        assert sum(abs(p - q) > 30 for p, q in zip(a.getdata(), b.getdata())) > 150
        print("PASS 182-byte Japanese and Chinese names render distinct nonempty glyphs")
    finally:
        files.terminate()
        files.wait(timeout=5)
