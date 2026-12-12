"""Fixed package catalog and privileged transaction protocol for MayOS."""
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import select
import shlex
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

PACKAGES = {
    "mayos-files": ("Files", "Browse and manage local files"),
    "mayos-settings": ("Settings", "Change system and desktop preferences"),
    "mayos-terminal": ("Terminal", "Open the MayOS shell"),
    "mayos-editor": ("Text Editor", "Edit local text files"),
    "firefox-esr": ("Firefox ESR", "Web browser with the ESR update channel"),
    "mayos-explorer": ("MayOS Explorer", "Lightweight built-in browser"),
    "mayos-task-manager": ("Task Manager", "View resource activity"),
    "mayos-calculator": ("Calculator", "Standard and scientific calculations"),
    "mayos-photos": ("Photos", "View and edit local images"),
    "mayos-screenshot": ("Screenshot", "Capture a screen or selected region"),
    "mayos-archive": ("Archive Manager", "Browse, extract and create archives"),
    "mayos-pdf": ("PDF Reader", "Open and search local PDFs"),
    "mayos-clock": ("Clock", "Timer, stopwatch and alarm"),
    "mayos-paint": ("Paint", "Draw and edit images"),
    "mayos-app-manager": ("Application Manager", "Manage the installed application catalog"),
    "mayos-trash": ("Trash", "Review or restore deleted desktop items"),
    "poppler-utils": ("PDF rendering support", "Render and search PDFs in MayOS PDF Reader"),
}
OPERATIONS = ("install", "check", "update", "remove")
SYSTEM_COMPONENTS = frozenset(("mayos-calculator", "mayos-explorer", "mayos-settings",
                               "mayos-task-manager", "mayos-terminal", "mayos-trash"))
RELEASES = "https://api.github.com/repos/ZhongYeMay/MayOS/releases?per_page=20"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive"}


def installed_version(package):
    result = subprocess.run(
        ["/usr/bin/dpkg-query", "-W", "-f=${db:Status-Status}\t${Version}", package],
        env=ENV, capture_output=True, text=True, check=False,
    )
    status, _, version = result.stdout.partition("\t")
    return version if status == "installed" else ""


def emit(kind, **data):
    print(json.dumps({"event": kind, **data}), flush=True)


def run_apt(options, arguments, *, capture=False, stage=""):
    command = ["/usr/bin/apt-get", *options]
    if stage:
        command += ["-o", "APT::Status-Fd=1"]
    with subprocess.Popen(
        command + arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, env=ENV, text=True, errors="replace",
    ) as process:
        lines = []
        last_error = ""
        for line in process.stdout:
            if capture:
                lines.append(line)
            status = re.match(r"^(dlstatus|pmstatus):[^:]*:([0-9.]+):", line)
            if status:
                emit("progress", stage=stage, percent=min(100, float(status[2])))
            elif line.startswith(("E:", "dpkg: error")):
                last_error = line.strip()
        if process.wait():
            raise RuntimeError(last_error or "The package manager failed. Check your connection and free space.")
    return "".join(lines)


def download_bytes(output):
    total = 0
    for line in output.splitlines():
        if line.startswith("'"):
            fields = shlex.split(line)
            if len(fields) < 3 or not fields[2].isascii() or not fields[2].isdigit():
                raise ValueError("Unexpected APT download information.")
            total += int(fields[2])
    return total


def approve_plan(**data):
    token = secrets.token_hex(16)
    emit("plan", token=token, **data)
    deadline = time.monotonic() + 120
    pending = b""
    while (remaining := deadline - time.monotonic()) > 0:
        ready, _, _ = select.select([0], [], [], remaining)
        if not ready:
            break
        chunk = os.read(0, 4096)
        if not chunk or len(pending) + len(chunk) > 8192:
            break
        *lines, pending = (pending + chunk).split(b"\n")
        for line in lines:
            if line == f"apply {token}".encode():
                return True
            if line == f"cancel {token}".encode():
                return False
    return False


def compare_versions(first, relation, second):
    return subprocess.run(
        ["/usr/bin/dpkg", "--compare-versions", first, relation, second],
        env=ENV, check=False,
    ).returncode == 0


def newer_mayos_release(current):
    request = Request(RELEASES, headers={"Accept": "application/vnd.github+json", "User-Agent": "MayOS-App-Manager"})
    with urlopen(request, timeout=12) as response:
        releases = json.loads(response.read(2 * 1024 * 1024))
    if not isinstance(releases, list):
        raise ValueError("Unexpected MayOS release information.")
    best = current
    for release in releases:
        if release.get("draft"):
            continue
        match = re.fullmatch(r"v(\d+\.\d+\.\d+(?:-(?:beta\.|pre)\d+)?)", release.get("tag_name", ""))
        if not match:
            continue
        version = match[1]
        asset = f"MayOS-{version}-Linux64-Offline-Installer-x86_64.iso"
        assets = {item.get("name") for item in release.get("assets", [])}
        candidate = version.replace("-", "~", 1)
        if {asset, asset + ".sha256"} <= assets and compare_versions(candidate, "gt", best):
            best = candidate
    return best.replace("~", "-", 1) if best != current else ""


def report_mayos_update(current):
    emit("progress", stage="Checking MayOS releases", percent=None)
    candidate = newer_mayos_release(current)
    if candidate:
        emit("done", message=f"MayOS {candidate} is available. Update this component through System Updates.")
    else:
        emit("done", message="This application is current for the published Linux64 system release.")


def transaction(work, package, action):
    before = installed_version(package)
    options = [
        "-o", f"Dir::State::lists={work}/lists",
        "-o", f"Dir::Cache::archives={work}/archives",
        "-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache=",
        "-o", "Acquire::Languages=none", "-o", "Acquire::Retries=1",
        "-o", "Acquire::http::Timeout=20", "-o", "Acquire::https::Timeout=20",
    ]
    if action == "remove":
        if not before:
            emit("done", message="This package is already absent.")
            return
        if not approve_plan(current=before, candidate="", bytes=0):
            emit("done", message="Cancelled.")
            return
        emit("progress", stage="Removing", percent=None)
        result = subprocess.run(
            ["/usr/bin/dpkg", "--remove", package], stdin=subprocess.DEVNULL,
            env=ENV, capture_output=True, text=True, errors="replace",
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "The package could not be removed.")
        emit("done", message="Package removed.")
        return

    if action in ("check", "update") and not before:
        raise RuntimeError("Install this package before checking for an update.")
    if action in ("check", "update") and package in SYSTEM_COMPONENTS:
        report_mayos_update(before)
        return
    local_install = action == "install" and package.startswith("mayos-")
    if local_install:
        options += ["-o", "Dir::Etc::sourcelist=/etc/apt/sources.list.d/mayos-local-apps.list",
                    "-o", "Dir::Etc::sourceparts=-"]
    emit("progress", stage="Checking repositories", percent=None)
    run_apt(options, ["-o", "APT::Update::Error-Mode=any", "update"], stage="Checking repositories")
    args = ["--yes", "--no-install-recommends", "--no-remove"]
    if action in ("check", "update"):
        args.append("--only-upgrade")
    simulation = run_apt(options, ["-s", *args, "install", package], capture=True)
    # Read the candidate selected by APT, including when the target is already current.
    changed = re.search(rf"^Inst {re.escape(package)}(?:\s+\[[^\]]+\])?\s+\((\S+)",
                        simulation, re.MULTILINE)
    if not changed:
        if not before:
            raise RuntimeError("The repository did not provide an installable candidate.")
        if action == "check" and package.startswith("mayos-"):
            report_mayos_update(before)
        else:
            emit("done", message="This package is already up to date.")
        return
    candidate = changed[1]
    if action == "check":
        emit("done", message=f"Update available · {before} → {candidate}. Choose Update to install it.")
        return
    install_args = [*args, "install", f"{package}={candidate}"]
    uris = "" if local_install else run_apt(
        options, ["--print-uris", "--download-only", *install_args], capture=True)
    if not approve_plan(current=before, candidate=candidate, bytes=download_bytes(uris)):
        emit("done", message="Cancelled.")
        return
    if local_install:
        # APT uses file: packages in place and does not copy them to its archives cache.
        run_apt(options, install_args, stage="Installing")
    else:
        run_apt(options, ["--download-only", *install_args], stage="Downloading")
        run_apt(options, ["--no-download", *install_args], stage="Installing")
    if installed_version(package) != candidate:
        raise RuntimeError("The package manager did not report the expected installed version.")
    emit("done", message=f"Installed version {candidate}.")


def main():
    try:
        if len(sys.argv) != 3 or sys.argv[1] not in PACKAGES or sys.argv[2] not in OPERATIONS:
            raise ValueError("Choose an application and a supported operation.")
        if os.geteuid() != 0:
            raise RuntimeError("Administrator authorization is required.")
        if (not Path("/etc/mayos-linux-release").is_file()
                or not re.search(r"(^|\s)mayos\.slot=[AB](\s|$)", Path("/proc/cmdline").read_text())
                or subprocess.run(["/usr/bin/mountpoint", "-q", "/home"], env=ENV).returncode):
            raise RuntimeError("Start the installed MayOS Linux64 system first.")
        with open("/run/mayos-app-manager.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError("Another MayOS package operation is in progress.") from error
            with tempfile.TemporaryDirectory(prefix=".mayos-packages-", dir="/home") as directory:
                work = Path(directory)
                work.chmod(0o755)
                for folder in ("lists", "archives"):
                    (work / folder).mkdir(mode=0o755)
                transaction(work, sys.argv[1], sys.argv[2])
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        emit("error", message=str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
