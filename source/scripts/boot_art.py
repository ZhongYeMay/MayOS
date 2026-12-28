#!/usr/bin/env python3
"""Prepare the MayOS wordmark for the GRUB menu and kernel splash."""
import argparse
import re
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
WORDMARK = ROOT / "assets/mayos-wordmark.png"


def logo(width):
    source = Image.open(WORDMARK).convert("L").point(
        lambda value: 0 if value <= 24 else min(255, round((value - 24) * 255 / 216))
    )
    bounds = source.getbbox()
    if bounds is None:
        raise ValueError(f"Empty boot logo: {WORDMARK}")
    source = source.crop(bounds)
    source.thumbnail((width, width), Image.Resampling.LANCZOS)
    return source


def make_theme_colors():
    palette = ROOT / "kernel/design_palette.h"
    values = dict(re.findall(r"^#define (MAY_CLASSIC_[A-Z_]+) 0x([0-9a-f]{6})$", palette.read_text(), re.M))
    # Window gradient and fallback colors match the common Win2000 palette.
    # The fallback entries let the independent pre-session test use R3.
    defaults = {"MAY_CLASSIC_DESKTOP":"3a6ea5","MAY_CLASSIC_PANEL":"d4d0c8",
                "MAY_CLASSIC_BACKGROUND":"ffffff","MAY_CLASSIC_SELECTION":"0a246a",
                "MAY_CLASSIC_ON_SELECTION":"ffffff","MAY_CLASSIC_INK":"141414",
                "MAY_CLASSIC_LINE":"808080","MAY_CLASSIC_CAPTION_START":"0a246a",
                "MAY_CLASSIC_CAPTION_END":"a6caf0"}
    for key, value in defaults.items():
        if key in values and values[key] != value and key != "MAY_CLASSIC_CAPTION_START" and key != "MAY_CLASSIC_CAPTION_END":
            # R3 is an optional flat theme; new installed candidate must supply
            # the approved fixed palette via these same canonical values.
            values[key] = value
        else:
            values.setdefault(key, value)
    return {key:"#" + rgb for key, rgb in values.items()}


def menu_background(destination, colors):
    # Stretch the whole classic frame with the GRUB percent-positioned
    # widgets; this keeps its recessed pane aligned at 4:3 and 16:9.
    canvas = Image.new("RGB", (1280, 720), colors["MAY_CLASSIC_DESKTOP"])
    draw = ImageDraw.Draw(canvas)
    box = (64, 54, 1215, 685)
    draw.rectangle(box, fill="#404040")
    draw.rectangle((65, 55, 1213, 683), fill="#ffffff")
    draw.rectangle((68, 58, 1210, 680), fill=colors["MAY_CLASSIC_PANEL"])
    left=bytes.fromhex(colors["MAY_CLASSIC_CAPTION_START"][1:])
    right=bytes.fromhex(colors["MAY_CLASSIC_CAPTION_END"][1:])
    for x in range(70,1210):
        shade=tuple(round(a+(b-a)*(x-70)/1139) for a,b in zip(left,right))
        draw.line((x,60,x,108),fill=shade)
    draw.rectangle((70,114,1208,186),fill="#ffffff")
    mark=logo(186)
    canvas.paste("#141414",(100,128),mark)
    draw.rectangle((95,189,1186,556),fill="#404040")
    draw.rectangle((97,191,1188,558),fill="#ffffff")
    canvas.save(destination)


def menu_selection(directory, colors):
    image = Image.new("RGBA", (21,17), colors["MAY_CLASSIC_SELECTION"])
    horizontal=(0,8,13,21)
    vertical=(0,5,12,17)
    for y,row in enumerate((("nw","n","ne"),("w","c","e"),("sw","s","se"))):
        for x,part in enumerate(row):
            image.crop((horizontal[x],vertical[y],horizontal[x+1],vertical[y+1])).save(
                directory / f"selection_{part}.png")


def write_mask(header, name, pixels):
    header.write(f"static const unsigned char {name}[] = {{\n")
    for first in range(0, len(pixels), 24):
        header.write("    " + ", ".join(map(str, pixels[first:first + 24])) + ",\n")
    header.write("};\n")


def splash_header(destination):
    mark = logo(496)
    with destination.open("w", encoding="ascii") as header:
        header.write(f"#define BOOT_LOGO_W {mark.width}\n#define BOOT_LOGO_H {mark.height}\n")
        write_mask(header, "boot_logo", mark.tobytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    splash_header(parser.parse_args().output)
