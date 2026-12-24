"""Exercise the installed MIME integration entirely in an isolated XDG tree."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parents[1] / "linux"
CONFIG = SOURCE / "installed"
DESKTOP = "org.mayos.Portable.desktop"


def run():
    with tempfile.TemporaryDirectory() as tmp:
        here = Path(tmp)
        data, config = here / "share", here / "config"
        mime, apps = data / "mime", data / "applications"
        (mime / "packages").mkdir(parents=True)
        apps.mkdir()
        config.mkdir()
        env = dict(os.environ, HOME=str(here), XDG_DATA_HOME=str(data),
                   XDG_CONFIG_HOME=str(config), XDG_CACHE_HOME=str(here / "cache"),
                   XDG_DATA_DIRS="/usr/share", XDG_CONFIG_DIRS=str(config),
                   XDG_CURRENT_DESKTOP="MayOS", LC_ALL="C")

        def run_cmd(*args):
            return subprocess.check_output(args, text=True, env=env).strip()

        shutil.copy2(CONFIG / "org.mayos.Portable.xml", mime / "packages")
        shutil.copy2(CONFIG / "mayos-mimeapps.list", config)
        run_cmd("desktop-file-validate", CONFIG / DESKTOP)
        desktop = (CONFIG / DESKTOP).read_text()
        assert "Exec=/usr/lib/mayos/apps/mayos_portable.py --open %f\n" in desktop
        launcher = here / "mayos_portable.py"
        shutil.copy2(SOURCE / "apps" / "mayos_portable.py", launcher)
        launcher.chmod(0o755)
        (apps / DESKTOP).write_text(desktop.replace("/usr/lib/mayos/apps/mayos_portable.py", str(launcher)))
        run_cmd("update-mime-database", mime)
        run_cmd("update-desktop-database", apps)
        print("PASS desktop entry and shared MIME databases")
        for extension, expected in (("mayapp", "application/x-mayos-portable"),
                                    ("deb", "application/vnd.debian.binary-package")):
            path = here / ("Filename with spaces ; $data." + extension)
            path.write_bytes(b"MayOS.Portable/x86_64/v1\n" if extension == "mayapp" else b"!<arch>\n")
            # Use shared-mime-info via GIO. xdg-mime's generic filetype fallback
            # uses /usr/bin/file when Perl's mimetype isn't installed.
            result = run_cmd("gio", "info", "-a", "standard::content-type", path).rsplit(" ", 1)[-1]
            assert result == expected, result
            print("PASS filetype", extension, result)
            result = run_cmd("xdg-mime", "query", "default", expected)
            assert result == DESKTOP, result
            print("PASS default", extension, result)


if __name__ == "__main__":
    run()
