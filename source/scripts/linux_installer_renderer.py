#!/usr/bin/env python3
"""Build the framebuffer installer's native MayOS painter, without a live desktop."""
import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "linux/installed/installer-ui.c"


def prepare_fonts(stage):
    """Build a private UI atlas; do not replace the desktop's shared font.h."""
    for sub in ("scripts", "kernel", "linux/installed", "build"):
        (stage / sub).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "scripts/font.py", stage / "scripts/font.py")
    for src in ("kernel/locale.h", "kernel/locale_strings.h", "kernel/ime.h",
                "linux/installed/settings.h"):
        (stage / src).symlink_to(ROOT / src)
    # OOBE runs in the installed desktop, not this renderer. Do not pad the
    # installer atlas with its unrelated glyphs.
    (stage / "linux/installed/oobe.h").touch()
    # scripts/font.py extracts Unicode coverage from the installer literals.
    # Include controller messages as well as static labels, never live values.
    inputs = [UI, ROOT / "linux/installed/iso-install"]
    inputs.extend(sorted(UI.parent.glob("*.py")))
    (stage / "linux/installer-ui.c").write_text(
        "\n".join(path.read_text(encoding="utf-8") for path in inputs), encoding="utf-8")
    subprocess.run([sys.executable, stage / "scripts/font.py"], cwd=stage, check=True)


def build(output, *, hardware=False):
    output = output.absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    # GUI includes the common desktop implementations. The linker drops
    # irrelevant application code/assets and rejects unresolved dependencies.
    qa_no_easter = os.environ.get("MAYOS_PUBLIC_QA_NO_EASTER_ART") == "1"
    if qa_no_easter and hardware:
        raise ValueError("the no-Easter native QA variant is Linux64 C only")
    deps = ["build/boot_logo.h", "build/factory_wallpaper.h"]
    if not qa_no_easter:
        deps.append("build/cat_image.h")
    deps.extend(("build/ime_data.h", "build/linux_icons.h", "build/linux_classic_icons.h"))
    subprocess.run(["make", "PYTHON=" + sys.executable, *deps], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory(prefix=".installer-paint-", dir=output.parent) as temp:
        path = Path(temp)
        prepare_fonts(path)
        subprocess.run([sys.executable, ROOT / "scripts/installer_icons.py",
                        path / "build/installer_icons.h"], cwd=ROOT, check=True)
        compiled = path / "installer-ui.so"
        cmd = shlex.split(os.environ.get("CC", "cc")) + [
            "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
            "-fPIC", "-shared", "-fvisibility=hidden", "-fdata-sections",
            "-ffunction-sections", "-Wl,--gc-sections,-z,defs,-z,relro,-z,now",
            *(["-DMAYOS_HARDWARE_PREVIEW"] if hardware else []),
            *(["-DMAYOS_PUBLIC_QA_NO_EASTER_ART"] if qa_no_easter else []),
            "-DMAYOS_LINUX", "-DMAYOS_LINUX_TASK_MANAGER", "-DMAYOS_INSTALLED_X11",
            "-I" + str(path / "build"), "-Ibuild", "-Ikernel", str(UI), "-o", str(compiled)]
        subprocess.run(cmd, cwd=ROOT, check=True)
        os.replace(compiled, output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--hardware", action="store_true")
    args = parser.parse_args()
    if args.output and args.path:
        parser.error("use either a positional output or --output")
    name = "installer-hardware.so" if args.hardware else "installer-ui.so"
    print(build(args.output or args.path or ROOT / "build/linux" / name, hardware=args.hardware))
