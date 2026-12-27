#!/usr/bin/python3
"""Generate the MayOS *factory* Openbox rc from the pristine distro rc.

Never alter the distro or user rc. Generate a MayOS-owned factory theme and
optionally add a non-forced position rule to normal Thunar windows; no other
keyboard, app, position, margin or sizing policies change.
"""
import os
import re
import stat
import sys
import xml.etree.ElementTree as ET

NS = "{http://openbox.org/3.4/rc}"
LIMIT = 1024 * 1024
RULE = b'''  <!-- MayOS factory: place new ordinary Files windows, respect USPosition; no later reposition. -->
  <application class="Thunar" role="Thunar-*" type="normal">
    <position force="no"><x>center</x><y>center</y></position>
  </application>
'''


def factory_rc(raw, thunar=True):
    if not (0 < len(raw) <= LIMIT) or b"\0" in raw or re.search(br"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("invalid stock rc")
    raw.decode("utf-8", "strict")
    base = ET.fromstring(raw)
    if base.tag != NS + "openbox_config":
        raise ValueError("unexpected stock rc root")
    apps = base.findall(NS + "applications")
    if len(apps) != 1 or len(list(apps[0])) or (apps[0].text or "").strip():
        raise ValueError("stock applications section must contain no active rules")
    marker = list(re.finditer(br"(?m)^([ \t]*)</applications>[ \t]*(?=\r?$)", raw))
    if len(marker) != 1:
        raise ValueError("unrecognized stock applications boundary")
    at = marker[0].start()
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    generated = raw[:at] + (RULE.replace(b"\n", newline) if thunar else b"") + raw[at:]
    # Match only the unique direct theme/name, not font or app names.
    names = base.findall(NS + "theme/" + NS + "name")
    if len(names) != 1 or not (names[0].text or "").strip():
        raise ValueError("stock theme name must be unique")
    match = list(re.finditer(br"(<theme>\s*<name>)([^<]*)(</name>)", generated))
    if len(match) != 1:
        raise ValueError("unrecognized stock theme boundary")
    start, end = match[0].span(2)
    generated = generated[:start] + b"MayOS-Classic" + generated[end:]
    revised = ET.fromstring(generated)
    amended = revised.find(NS + "applications")
    if amended is None or len(list(amended)) != int(thunar):
        raise ValueError("no unique inserted rule")
    if thunar:
        app = list(amended)[0]
        pos = app.find(NS + "position")
        if app.tag != NS + "application" or app.attrib != {"class":"Thunar", "role":"Thunar-*", "type":"normal"} or len(app) != 1 \
                or pos is None or pos.attrib != {"force":"no"} or len(pos) != 2 \
                or [(n.tag, n.text, n.attrib) for n in pos] != [(NS+"x","center",{}),(NS+"y","center",{})]:
            raise ValueError("unexpected inserted rule")
        amended.remove(app)
    revised_name = revised.find(NS + "theme/" + NS + "name")
    if revised_name is None or revised_name.text != "MayOS-Classic":
        raise ValueError("unexpected factory theme")
    revised_name.text = names[0].text
    # Ignoring insignificant whitespace, the parsed original tree must be identical.
    def semantic(node):
        return (node.tag, node.attrib, (node.text or "").strip(),
                (node.tail or "").strip(), tuple(semantic(c) for c in node))
    if semantic(revised) != semantic(base):
        raise ValueError("non-target rc change")
    return generated


def read_stock(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        st = os.fstat(file.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or not 0 < st.st_size <= LIMIT:
            raise ValueError("stock rc must be one bounded regular file")
        raw = file.read(LIMIT + 1)
        end = os.fstat(file.fileno())
        if (len(raw) != st.st_size or
                (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns) !=
                (end.st_dev, end.st_ino, end.st_size, end.st_mtime_ns, end.st_ctime_ns)):
            raise ValueError("changing stock rc")
    return raw


def generate(source, output, thunar=True):
    data = factory_rc(read_stock(source), thunar)
    # An existing path (including a symlink) is never overwritten.
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fchmod(file.fileno(), 0o644)
    except Exception:
        os.unlink(output)
        raise


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or (len(sys.argv) == 4 and sys.argv[3] not in ("native", "thunar")):
        sys.exit("usage: openbox-thunar-config.py STOCK_RC NEW_RC [native|thunar]")
    try:
        generate(sys.argv[1], sys.argv[2], len(sys.argv) == 3 or sys.argv[3] == "thunar")
    except (OSError, ValueError, ET.ParseError) as exc:
        sys.exit("MayOS: refusing unsafe/unrecognized Openbox factory rc: " + str(exc))
