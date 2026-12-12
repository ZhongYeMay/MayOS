"""Check transaction decisions and exercise the Tk package manager on X11."""
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch

from PIL import ImageGrab

import mayos_packages as packages
from mayos_app_manager import AppManager
from mayos_ui import setup

URI = "'https://debian.example/firefox.deb' firefox.deb 95232 SHA256:test\n"
SIMULATION = "Inst firefox-esr (140.1 Debian:stable [amd64])\n"
assert packages.download_bytes("'https://debian.example/test.deb' test.deb 42\n") == 42


def operations(work):
    for action, version in (("install", ""), ("update", "139")):
        with (patch.object(packages, "installed_version", side_effect=[version, "140.1"]),
              patch.object(packages, "approve_plan", return_value=True) as approve,
              patch.object(packages, "run_apt", side_effect=["", SIMULATION, URI, "", ""]) as apt,
              patch.object(packages, "emit") as events):
            packages.transaction(work, "firefox-esr", action)
        approve.assert_called_once_with(current=version, candidate="140.1", bytes=95232)
        assert apt.call_args_list[3].kwargs["stage"] == "Downloading"
        assert apt.call_args_list[4].kwargs["stage"] == "Installing"
        assert "--no-download" in apt.call_args_list[4].args[1]
        assert ("--only-upgrade" in apt.call_args_list[4].args[1]) == (action == "update")
        assert events.call_args.args == ("done",)

    with (patch.object(packages, "installed_version", return_value="139"),
          patch.object(packages, "run_apt", side_effect=["", SIMULATION]) as apt,
          patch.object(packages, "emit") as events):
        packages.transaction(work, "firefox-esr", "check")
    assert apt.call_count == 2 and "140.1" in events.call_args.kwargs["message"]

    with (patch.object(packages, "installed_version", return_value="0.5.4~beta.6"),
          patch.object(packages, "newer_mayos_release", return_value="0.5.4-beta.7") as latest,
          patch.object(packages, "run_apt") as apt, patch.object(packages, "emit") as events):
        packages.transaction(work, "mayos-calculator", "check")
    latest.assert_called_once_with("0.5.4~beta.6")
    apt.assert_not_called()
    assert "System Updates" in events.call_args.kwargs["message"]

    with (patch.object(packages, "installed_version", return_value="139"),
          patch.object(packages, "approve_plan", return_value=False),
          patch.object(packages, "run_apt", side_effect=["", SIMULATION, URI]) as apt,
          patch.object(packages, "emit") as events):
        packages.transaction(work, "firefox-esr", "update")
    assert apt.call_count == 3 and events.call_args.kwargs["message"] == "Cancelled."

    with (patch.object(packages, "installed_version", return_value="139"),
          patch.object(packages, "approve_plan", return_value=True),
          patch.object(packages.subprocess, "run", return_value=Mock(returncode=0)) as command,
          patch.object(packages, "emit")):
        packages.transaction(work, "firefox-esr", "remove")
    assert command.call_args.args[0] == ["/usr/bin/dpkg", "--remove", "firefox-esr"]

    with (patch.object(packages, "installed_version", return_value="139"),
          patch.object(packages, "run_apt", side_effect=RuntimeError("Repository unavailable")),
          patch.object(packages, "emit")):
        try:
            packages.transaction(work, "firefox-esr", "update")
        except RuntimeError as error:
            assert str(error) == "Repository unavailable"
        else:
            raise AssertionError("APT error was swallowed")


def interface(output):
    window = setup("MayOS Application Manager", "660x510", (540, 460), icon_name="Apps")
    try:
        with patch("mayos_app_manager.installed_version", side_effect=lambda name: "" if name == "firefox-esr" else "25.03"):
            app = AppManager(window)
            assert len(app.catalog.get_children()) == len(packages.PACKAGES)
            app.search.set("firefox")
            assert app.catalog.get_children() == ("firefox-esr",)
            assert str(app.buttons["install"].cget("state")) == "normal"
            app.search.set("poppler")
            assert str(app.buttons["check"].cget("state")) == "normal"
            app.search.set("")
            window.geometry("540x460")
            window.update()
            last = app.buttons["update"]
            assert last.winfo_rootx() + last.winfo_width() <= window.winfo_rootx() + window.winfo_width()
            window.geometry("660x510")
            window.update()
            x, y = window.winfo_rootx(), window.winfo_rooty()
            ImageGrab.grab(bbox=(x, y, x + window.winfo_width(), y + window.winfo_height())).save(
                output / "MayOS-Application-Manager.png")
            app.process = Mock()
            app.action = "install"
            with patch("mayos_app_manager.messagebox.askokcancel", return_value=True) as prompt:
                app.confirm({"current": "", "candidate": "140.1", "bytes": 95232, "token": "test"})
            assert "93.0 KiB" in prompt.call_args.args[1]
            app.process.stdin.write.assert_called_once_with("apply test\n")
            for event in [
                {"event": "progress", "stage": "Downloading", "percent": 55},
                {"event": "error", "message": "Repository unavailable"},
                {"event": "exit", "code": 1},
            ]:
                app.events.put(event)
            app.poll()
            assert app.process is None and app.status.cget("text") == "Repository unavailable"
            app.search.set("firefox")
            assert str(app.buttons["install"].cget("state")) == "normal"
    finally:
        window.destroy()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        operations(Path(directory))
    result = subprocess.run([sys.executable, packages.__file__, "unlisted", "install"],
                            capture_output=True, text=True)
    assert result.returncode == 1 and "supported operation" in result.stdout
    interface(Path(sys.argv[1]))
    print("PASS manager package policies, update, removal, cancellation, download size, progress and retry")
