"""Exercise the real package backend in the disposable Debian test container."""
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

import mayos_packages as app


def main():
    assert os.geteuid() == 0
    repo = Path("/usr/share/mayos/app-packages")
    bundled = {name for name in app.PACKAGES if name.startswith("mayos-")}
    versions = {name: app.installed_version(name) for name in bundled}
    assert all(versions.values())
    assert {path.name.split("_")[0] for path in repo.glob("*.deb")} == bundled
    with tempfile.TemporaryDirectory() as directory, patch.object(app, "approve_plan", return_value=True):
        work = Path(directory)
        work.chmod(0o755)
        for folder in ("lists", "archives"):
            (work / folder).mkdir(mode=0o755)
        app.transaction(work, "mayos-photos", "remove")
        assert not app.installed_version("mayos-photos") and not Path("/usr/bin/mayos-photos").exists()
        app.transaction(work, "mayos-photos", "install")
        assert app.installed_version("mayos-photos") == versions["mayos-photos"]
        assert Path("/usr/bin/mayos-photos").is_file()
        app.transaction(work, "mayos-terminal", "remove")
        marker = Path("/usr/share/mayos/app-components/mayos-terminal")
        assert not marker.exists()
        app.transaction(work, "mayos-terminal", "install")
        assert marker.is_file()
        app.transaction(work, "mayos-app-manager", "remove")
        assert not app.installed_version("mayos-app-manager")
        subprocess.run(["/usr/sbin/mayos-apps", "restore", "manager"], check=True)
        assert app.installed_version("mayos-app-manager") == versions["mayos-app-manager"]
    print("PASS offline package catalog, removal, reinstallation and manager recovery")


if __name__ == "__main__":
    main()
