#!/usr/bin/env python3
"""Import a user-selected, licensed 16:9 HD wallpaper into the MayOS X11 profile."""
import argparse
import os
from pathlib import Path
import stat
import tempfile
import warnings

from PIL import Image

MAX_BYTES = 32 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 32 * 1024 * 1024
warnings.simplefilter("error", Image.DecompressionBombWarning)

def atomic_write(directory, name, data):
    fd, tmp = tempfile.mkstemp(prefix=".wallpaper-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(tmp, directory / name)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--profile", type=Path, default=Path(os.environ.get(
        "MAYOS_PROFILE_DIR", str(Path.home() / ".mayos-desktop"))))
    args = parser.parse_args()
    if not args.profile.is_absolute():
        parser.error("Profile path must be absolute")
    fd = os.open(args.image, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_BYTES:
            parser.error("Expected a regular image file up to 32 MiB")
        with Image.open(source, formats=["JPEG", "PNG", "WEBP"]) as image:
            w, h = image.size
            if w < 1920 or h < 1080 or w * 9 != h * 16:
                parser.error("Original image must be 16:9 and at least 1920x1080")
            if getattr(image, "n_frames", 1) != 1:
                parser.error("Animated wallpapers are not supported")
            rgb = image.convert("RGB")
            cache = rgb.resize((1280, 720), Image.Resampling.LANCZOS).tobytes("raw", "BGRX")
        source.seek(0)
        original = source.read(MAX_BYTES + 1)
        if len(original) != info.st_size or len(original) > MAX_BYTES:
            parser.error("Image changed while importing")
    profile = args.profile
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = profile.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        parser.error("Profile must be a user-owned, non-writable-by-others directory")
    atomic_write(profile, "miku-wallpaper.original", original)
    atomic_write(profile, "miku-wallpaper.mwb", b"MAYMIKU1" + b"00000000" + cache)
    print(f"Imported {w}x{h}; select Miku wallpaper in MayOS personalization")

if __name__ == "__main__":
    main()
