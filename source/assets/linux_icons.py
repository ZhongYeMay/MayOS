#!/usr/bin/env python3
"""Embed the approved MayOS Linux64 icon artwork as grayscale masks."""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
# Row-major order of the cropped artwork in the atlas.
NAMES = """
    APPS FOLDER SETTINGS TERMINAL EDITOR EXPLORER FIREFOX TASKS TRASH GAMES
    DOCUMENT DRIVE SEARCH FAVORITES DESKTOP DISPLAY SOUND NETWORK APPEARANCE
    UPDATES ABOUT LANGUAGE WIFI OFFLINE NOTIFICATIONS POWER MINIMIZE MAXIMIZE
    RESTORE CLOSE START TARGET_DISK LICENSE PROFILE BACK FORWARD RELOAD COMPLETE
""".split()
GENERATED = {
    "CALCULATOR": "calculator.png",
    "PHOTOS": "photos.png",
    "SCREENSHOT": "screenshot.png",
    "ARCHIVE": "archive.png",
    "PDF": "pdf.png",
    "CLOCK": "clock.png",
    "PAINT": "paint.png",
    "PLAYER": "player.png",
}
SIZE = 48


def main():
    with Image.open(ROOT / "assets/linux-icons.png") as atlas:
        if atlas.mode != "L" or atlas.size != (8 * SIZE, 5 * SIZE):
            raise ValueError("Expected an 8 by 5 grayscale icon atlas")
        masks = {}
        for index, name in enumerate(NAMES):
            x = index % 8 * SIZE
            y = index // 8 * SIZE
            masks[name] = atlas.crop((x, y, x + SIZE, y + SIZE)).tobytes()

    for name, filename in GENERATED.items():
        with Image.open(ROOT / "assets/generated-app-icons" / filename) as icon:
            if icon.mode != "RGBA" or icon.size != (SIZE, SIZE):
                raise ValueError(f"Expected a {SIZE}px RGBA icon for {name}")
            masks[name] = icon.getchannel("A").tobytes()

    out = ROOT / "build/linux_icons.h"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="ascii") as header:
        header.write("#pragma once\nenum {\n")
        for name in masks:
            header.write(f"    LINUX_ICON_{name},\n")
        header.write("    LINUX_ICON_COUNT\n};\n")
        header.write(f"#define LINUX_ICON_SIZE {SIZE}\n")
        header.write(f"static const unsigned char linux_icons[LINUX_ICON_COUNT][{SIZE * SIZE}] = {{\n")
        for name, mask in masks.items():
            if not any(mask):
                raise ValueError(f"Missing icon {name}")
            header.write("    {" + ",".join(map(str, mask)) + "},\n")
        header.write("};\n")



if __name__ == "__main__":
    main()
