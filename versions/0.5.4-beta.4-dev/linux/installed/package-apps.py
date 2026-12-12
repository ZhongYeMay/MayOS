#!/usr/bin/env python3
"""Build and install the MayOS app packages shipped with the offline image."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
APPLICATIONS = {
    "files": ("Files", "mayos-files", None),
    "editor": ("Editor", None, "mayos_editor"),
    "photos": ("Photos", "mayos-photos", None),
    "screenshot": (None, "mayos-screenshot", None),
    "archive": ("Archive", "mayos-archive", None),
    "pdf": ("PDF", None, "mayos_pdf"),
    "clock": ("Clock", None, "mayos_clock"),
    "paint": ("Paint", None, "mayos_paint"),
    "app-manager": ("AppManager", None, "mayos_app_manager"),
    "settings": (None, None, None),
    "terminal": (None, None, None),
    "explorer": (None, None, None),
    "task-manager": (None, None, None),
    "calculator": (None, None, None),
    "trash": (None, None, None),
}


def copy(source, root, destination, mode=0o644):
    target = root / destination
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    target.chmod(mode)


def build(root, version, binaries):
    repo = root / "usr/share/mayos/app-packages"
    repo.mkdir(parents=True)
    index = []
    for name, (desktop, binary, module) in APPLICATIONS.items():
        package = f"mayos-{name}"
        fields = (f"Package: {package}\nVersion: {version}\nArchitecture: amd64\n"
                  f"Maintainer: MayOS <maintainers@mayos.local>\nDescription: MayOS {name} application\n")
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory)
            (stage / "DEBIAN").mkdir()
            (stage / "DEBIAN/control").write_text(fields)
            marker = stage / f"usr/share/mayos/app-components/{package}"
            marker.parent.mkdir(parents=True)
            marker.write_text(version + "\n")
            if binary:
                copy(binaries / binary, stage, f"usr/bin/{binary}", 0o755)
            if module:
                copy(HERE / f"../apps/{module}.py", stage, f"usr/lib/mayos/apps/{module}.py", 0o755)
            if desktop:
                entry = HERE / f"org.mayos.{desktop}.desktop"
                if entry.is_file():
                    copy(entry, stage, f"usr/share/applications/{entry.name}")
                icon = HERE / f"../../assets/generated-app-icons/{desktop.lower()}.png"
                if icon.is_file():
                    copy(icon, stage, f"usr/share/icons/hicolor/48x48/apps/org.mayos.{desktop}.png")
            filename = f"{package}_{version}_amd64.deb"
            output = repo / filename
            subprocess.run(["dpkg-deb", "--root-owner-group", "--build", stage, output], check=True)
        payload = output.read_bytes()
        index.append(f"{fields}Filename: ./{filename}\nSize: {len(payload)}\n"
                     f"SHA256: {hashlib.sha256(payload).hexdigest()}\n")
    (repo / "Packages").write_text("\n".join(index))
    source = root / "etc/apt/sources.list.d/mayos-local-apps.list"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("deb [trusted=yes] file:/usr/share/mayos/app-packages ./\n")
    paths = [f"/usr/share/mayos/app-packages/{file.name}" for file in sorted(repo.glob("*.deb"))]
    subprocess.run(["chroot", root, "dpkg", "--install", *paths], check=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2].replace("-", "~", 1), Path(sys.argv[3]))
