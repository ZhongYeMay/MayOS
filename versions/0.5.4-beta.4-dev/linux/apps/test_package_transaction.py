"""Exercise real APT and dpkg in a disposable Debian test container."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from mayos_packages import installed_version, transaction

PACKAGE = "poppler-utils"


def run(action, decision=None):
    with subprocess.Popen(
        [sys.executable, __file__, action],
        text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as process:
        events = []
        try:
            for line in process.stdout:
                event = json.loads(line)
                events.append(event)
                if event["event"] == "plan":
                    assert decision in ("apply", "cancel"), event
                    process.stdin.write(f"{decision} {event['token']}\n")
                    process.stdin.flush()
            assert process.wait(timeout=30) == 0
        finally:
            if process.poll() is None:
                process.terminate()
    assert events[-1]["event"] == "done", events
    return events


if __name__ == "__main__":
    if os.geteuid() != 0 or not Path("/.dockerenv").is_file():
        sys.exit("Run in the disposable Debian container.")
    if len(sys.argv) == 2:
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            work.chmod(0o755)
            for folder in ("lists", "archives"):
                (work / folder).mkdir()
            transaction(work, PACKAGE, sys.argv[1])
    else:
        assert not installed_version(PACKAGE), "The test requires a fresh Debian image."
        report = run("install", "cancel")
        assert next(event["bytes"] for event in report if event["event"] == "plan") > 0
        assert not installed_version(PACKAGE)
        report = run("install", "apply")
        stages = [event["stage"] for event in report if event["event"] == "progress"]
        assert "Downloading" in stages and "Installing" in stages
        assert installed_version(PACKAGE)
        assert run("update")[-1]["message"] == "This package is already up to date."
        run("remove", "apply")
        assert not installed_version(PACKAGE)
        print("PASS signed Debian package metadata, cancel, install, current version check and remove")
