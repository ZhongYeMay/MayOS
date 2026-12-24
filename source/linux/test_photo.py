"""Run the standalone photo decoder regression; requires Pillow and codec dev libs."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

from PIL import Image

src = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix="mayos-photo-") as directory:
    root = Path(directory)
    good = [root / ("中文 空格." + ext) for ext in ("jpg", "png", "webp")]
    for path in good:
        Image.new("RGB", (16, 12), (255, 0, 0)).save(path)
    (root / "broken.jpg").write_bytes(b"\xff\xd8bad")
    Image.new("RGB", (4096, 4096)).save(root / "oversized.png")
    with (root / "huge.jpg").open("wb") as file:
        file.truncate(16 * 1024 * 1024 + 1)
    os.mkfifo(root / "fifo")
    flags = shlex.split(subprocess.check_output(
        ["pkg-config", "--cflags", "--libs", "libpng", "libjpeg", "libwebp"], text=True))
    for name, options in (("normal", ["-O2"]), ("sanitized", ["-g", "-fsanitize=address,undefined"])):
        binary = root / name
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
                        *options, str(src / "photo_image.c"), str(src / "test_photo.c"), *flags,
                        "-o", str(binary)], check=True)
        subprocess.run([str(binary), *map(str, good), *(str(root / p) for p in
                       ("broken.jpg", "oversized.png", "huge.jpg", "missing.jpg", "fifo"))], check=True, timeout=30)
