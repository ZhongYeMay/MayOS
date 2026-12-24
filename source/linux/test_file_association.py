"""Exercise real Linux MIME defaults and xdg-open in a disposable Xvfb session."""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from PIL import Image, ImageGrab

src = Path(__file__).resolve().parent
binary = Path(sys.argv[1]).resolve()
evidence = Path(sys.argv[2]).resolve()
evidence.parent.mkdir(parents=True, exist_ok=True)
assert os.environ.get("DISPLAY"), "Use a disposable Xvfb display"

def terminate_group(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=3)

with tempfile.TemporaryDirectory(prefix="mayos-association-") as tmp:
    root = Path(tmp)
    for name in ("bin", "config", "system-config", "data/applications", "home", "images"):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "bin/mayos-photos").symlink_to(binary)
    shutil.copyfile(src / "installed/org.mayos.Photos.desktop",
                    root / "data/applications/org.mayos.Photos.desktop")
    shutil.copyfile(src / "installed/mayos-mimeapps.list",
                    root / "system-config/mayos-mimeapps.list")
    env = dict(os.environ, PATH=str(root / "bin") + ":" + os.environ["PATH"],
               HOME=str(root / "home"), XDG_CONFIG_HOME=str(root / "config"),
               XDG_CONFIG_DIRS=str(root / "system-config"), XDG_DATA_HOME=str(root / "data"),
               XDG_DATA_DIRS="/usr/share", XDG_CURRENT_DESKTOP="MayOS")
    def query(*args):
        return subprocess.check_output(["xdg-mime", "query", *args], env=env, text=True).strip()
    fixtures = [
        ("中文 空格.JPG", "JPEG", "image/jpeg", (960,540)),
        ("photo.jpeg", "JPEG", "image/jpeg", (640,360)),
        ("测试 ; file.PNG", "PNG", "image/png", (800,450)),
        ("Miku test.webp", "WEBP", "image/webp", (1280,720)),
    ]
    for name, fmt, mime, size in fixtures:
        path = root / "images" / name
        Image.new("RGB", size, (136,206,209)).save(path, format=fmt)
        assert query("filetype", str(path)) == mime
        assert query("default", mime) == "org.mayos.Photos.desktop"
        with (root / "open.log").open("wb") as log:
            process = subprocess.Popen(["xdg-open", str(path)], env=env,
                                       stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                title = "MayOS Photos | %d x %d" % size
                for _ in range(100):
                    tree = subprocess.check_output(["xwininfo", "-root", "-tree"], text=True)
                    if any(title in line and re.search(r"0x[0-9a-f]+", line) for line in tree.splitlines()):
                        break
                    assert process.poll() is None, (root / "open.log").read_text()
                    time.sleep(.1)
                else:
                    raise RuntimeError("Viewer did not decode " + name)
                time.sleep(.3)
                if fmt == "WEBP":
                    im = ImageGrab.grab()
                    assert im.size == (1920,1080)
                    im.save(evidence)
                print("PASS default application opened " + name, flush=True)
            finally:
                terminate_group(process)
    # A user default takes precedence over the desktop-specific system default.
    (root / "data/applications/user-choice.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=User choice\nExec=/usr/bin/true\nMimeType=image/png;\n")
    (root / "config/mimeapps.list").write_text(
        "[Default Applications]\nimage/png=user-choice.desktop;\n")
    assert query("default", "image/png") == "user-choice.desktop"
    assert query("default", "image/jpeg") == "org.mayos.Photos.desktop"
    print("PASS user MIME override preserved", flush=True)
    plain = root / "images/note.txt"
    plain.write_text("not an image\n")
    assert query("filetype", str(plain)) == "text/plain"
    assert query("default", "text/plain") != "org.mayos.Photos.desktop"
    print("PASS unrelated file type not claimed", flush=True)
