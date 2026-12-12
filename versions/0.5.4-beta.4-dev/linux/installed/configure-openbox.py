"""Apply MayOS window appearance to the packaged Openbox defaults."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

NS = "http://openbox.org/3.4/rc"


def apply(source, destination):
    ET.register_namespace("", NS)
    tree = ET.parse(source)
    theme = tree.getroot().find(f"{{{NS}}}theme")
    if theme is None:
        raise ValueError("Openbox defaults do not have a theme section")
    for key, value in {"name": "MayOS", "titleLayout": "NLIMC",
                       "keepBorder": "yes", "animateIconify": "no"}.items():
        setting = theme.find(f"{{{NS}}}{key}")
        if setting is None:
            setting = ET.SubElement(theme, f"{{{NS}}}{key}")
        setting.text = value
    for font in theme.findall(f"{{{NS}}}font"):
        if font.get("place") in ("ActiveWindow", "InactiveWindow"):
            size = font.find(f"{{{NS}}}size")
            if size is not None:
                size.text = "9"
    tree.write(destination, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    apply(Path(sys.argv[1]), Path(sys.argv[2]))
