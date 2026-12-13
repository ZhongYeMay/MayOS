#!/usr/bin/env python3
"""Exercise an installed Linux64 disk and its offline A/B upgrade under QEMU."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import shutil
import time

import dual_boot_smoke as qemu

PASSWORD = "mayos-qemu-test-only"
SENTINEL = "MayOS installed disk test"


@contextmanager
def boot(args, disk, tag, memory, *, iso=False, uefi=True):
    print(f"Testing {tag} ({memory} MiB)", flush=True)
    code = variables = None
    if uefi:
        code = args.ovmf_code
        variables = args.evidence / f"{tag}.fd"
        shutil.copyfile(args.ovmf_vars, variables)
    vm = qemu.BootVM(
        iso=(args.iso if iso is True else iso) if iso else None, disk=None, tag=tag,
        qemu="qemu-system-x86_64", memory=memory, timeout=180, nic="none",
        ovmf_code=code, ovmf_vars=variables,
        extra_args=("-smp", "1", "-drive",
                    f"file={disk},format=raw,if=virtio,discard=unmap,detect-zeroes=unmap"),
    )
    try:
        yield vm
    finally:
        vm.stop()


def installer(vm, *, upgrade=False):
    vm.wait("Install MayOS Linux64")
    for _ in range(3 if upgrade else 1):
        vm.key("down")
    vm.key("ret")
    vm.wait("Target disk path")
    vm.send_serial("vda\n")
    if upgrade:
        vm.wait("Type UPGRADE vda")
        vm.send_serial("UPGRADE vda\n")
        vm.wait("Upgrade staged.")
    else:
        vm.wait("or INSTALL vda")
        vm.send_serial("INSTALL vda\n")
        vm.wait("Set the local MayOS administrator password:")
        vm.send_serial(PASSWORD + "\n")
        vm.wait("Confirm the administrator password:")
        vm.send_serial(PASSWORD + "\n")
        vm.wait("Installation complete.")
    vm.wait("Press Enter to power off")
    vm.send_serial("\n")
    vm.proc.wait(timeout=60)


def login(vm, *, desktop):
    vm.wait("MayOS: desktop ready" if desktop else "mayos login:")
    vm.send_serial("\n")
    vm.wait("login:")
    vm.send_serial("mayos\n")
    vm.wait("Password:")
    vm.send_serial(PASSWORD + "\n")
    vm.wait("mayos@mayos:")


def admin(vm, command):
    return f"printf '%s\\n' {PASSWORD} | sudo -S -p '' {command}"


def poweroff(vm):
    vm.send_serial(admin(vm, "systemctl poweroff") + "\n")
    deadline = time.monotonic() + 60
    while vm.proc.poll() is None:
        vm.pump()
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Guest did not power off. See {vm.log}")
        time.sleep(.1)
    if vm.proc.returncode != 0:
        raise RuntimeError(f"QEMU exited with code {vm.proc.returncode}. See {vm.stderr_path}")


def verify_desktop(vm, tag):
    login(vm, desktop=True)
    vm.shell_check(
        "mountpoint -q /home && test \"$(findmnt -n -o FSTYPE /)\" = ext4 && "
        "(for app in files photos screenshot archive bing-wallpaper; do "
        "test -x /usr/bin/mayos-$app && "
        "ldd /usr/bin/mayos-$app > /tmp/mayos-app-libs && "
        "! grep -q 'not found' /tmp/mayos-app-libs || "
        "{ echo \"Could not load $app\"; cat /tmp/mayos-app-libs; exit 1; }; "
        "done) && "
        "test -d ~/Documents && test -d ~/Downloads && grep -E '^Mem(Total|Available):' /proc/meminfo",
        "APPS",
    )
    vm.shell_check(
        "test -x /usr/lib/mayos/apps/mayos_paint.py && "
        "test -r /usr/share/applications/org.mayos.Paint.desktop && "
        "python3 -c 'from PIL import ImageTk; import tkinter'",
        "PAINT_RUNTIME",
    )
    vm.shell_check(
        "test -x /usr/lib/mayos/apps/mayos_player.py && "
        "test -r /usr/lib/mayos/apps/mayos_media.py && "
        "test -x /usr/sbin/mayos-install-player && "
        "test -r /usr/share/applications/org.mayos.Player.desktop && "
        "test -r /usr/share/icons/hicolor/48x48/apps/org.mayos.Player.png",
        "PLAYER_RUNTIME",
    )
    release = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
    if release == "0.5.4":
        vm.shell_check(
            "grep -Fx '0.5.4' /etc/mayos-linux-release && "
            "ldd /usr/bin/mayos-desktop | grep -F libXrandr && "
            "test -r /usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "STABLE",
        )
    vm.shot(tag)
    for app in ("files", "photos", "archive", "screenshot"):
        vm.shell_check(
            "env DISPLAY=:0 XAUTHORITY=/run/mayos-x11/Xauthority "
            f"/usr/bin/mayos-{app} >/tmp/mayos-app.log 2>&1 & "
            "app_pid=$!; sleep 1; "
            "if kill -0 \"$app_pid\" 2>/dev/null; then "
            "kill \"$app_pid\"; wait \"$app_pid\" 2>/dev/null || true; "
            "else cat /tmp/mayos-app.log; false; fi",
            f"LAUNCH_{app}",
        )


def verify_slot(vm, running, confirmed, attempted="-"):
    vm.shell_check(
        admin(vm, "mayos-linux-update status") +
        f" | grep -Fx 'Running: {running}  Confirmed: {confirmed}  Pending: -  Attempted: {attempted}'",
        "SLOT",
    )
    vm.shell_check(f"grep -Fx '{SENTINEL}' ~/mayos-acceptance.txt", "HOME")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", type=Path)
    parser.add_argument("--previous-iso", type=Path, help="Install a released ISO as the A/B upgrade source")
    parser.add_argument("--previous-release", choices=("0.5.4-beta.5", "0.5.4-beta.6"), default="0.5.4-beta.5",
                        help="Exact version required on the previous installation")
    parser.add_argument("--ovmf-code", type=Path, required=True)
    parser.add_argument("--ovmf-vars", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    args.evidence = args.evidence.resolve()
    args.evidence.mkdir(parents=True, exist_ok=True)
    qemu.BUILD = args.evidence
    disk = args.evidence / "installed-test.raw"
    with disk.open("xb") as target:
        target.truncate(5 * 1024**3)
    with boot(args, disk, "install-uefi", 512, iso=True) as vm:
        installer(vm)
    with boot(args, disk, "console-64", 64, uefi=False) as vm:
        login(vm, desktop=False)
        vm.shell_check(
            "mountpoint -q /home && test \"$(findmnt -n -o FSTYPE /)\" = ext4 && "
            f"printf '%s\\n' '{SENTINEL}' > ~/mayos-acceptance.txt && "
            "! systemctl is-active --quiet mayos-desktop.service",
            "CONSOLE",
        )
        vm.shot("console-64")
        # The minimal target omits the services used for a desktop shutdown.
        # Flush the user-data write before ending this QEMU instance.
        vm.shell_check("sync", "SYNC")
    with boot(args, disk, "desktop-128-bios", 128, uefi=False) as vm:
        verify_desktop(vm, "desktop-128-bios")
        verify_slot(vm, "A", "A")
        poweroff(vm)
    with boot(args, disk, "desktop-256-uefi", 256) as vm:
        verify_desktop(vm, "desktop-256-uefi")
        verify_slot(vm, "A", "A")
        if not args.previous_iso:
            # Development runs can exercise the trial path with a local version fixture.
            vm.shell_check(admin(vm, "sh -c 'echo 0.5.4-beta.4 > /etc/mayos-linux-release'"), "BASE")
        poweroff(vm)
    if args.previous_iso:
        disk.unlink()
        with disk.open("xb") as target:
            target.truncate(5 * 1024**3)
        with boot(args, disk, "install-previous", 512, iso=args.previous_iso) as vm:
            installer(vm)
        with boot(args, disk, "base-previous", 256) as vm:
            login(vm, desktop=True)
            vm.shell_check(
                f"mountpoint -q /home && grep -Fx '{args.previous_release}' /etc/mayos-linux-release && "
                f"printf '%s\\n' '{SENTINEL}' > ~/mayos-acceptance.txt",
                "PREVIOUS",
            )
            poweroff(vm)
    with boot(args, disk, "upgrade-uefi", 512, iso=True) as vm:
        installer(vm, upgrade=True)
    with boot(args, disk, "upgrade-trial", 256) as vm:
        verify_desktop(vm, "upgrade-trial")
        verify_slot(vm, "B", "A", "B")
        poweroff(vm)
    with boot(args, disk, "upgrade-rollback", 256) as vm:
        login(vm, desktop=True)
        verify_slot(vm, "A", "A", "B")
        vm.shell_check(admin(vm, "mayos-linux-update discard"), "DISCARD")
        poweroff(vm)
    with boot(args, disk, "upgrade-retry", 512, iso=True) as vm:
        installer(vm, upgrade=True)
    with boot(args, disk, "upgrade-confirm", 256) as vm:
        login(vm, desktop=True)
        verify_slot(vm, "B", "A", "B")
        vm.shell_check(admin(vm, "mayos-linux-update confirm"), "CONFIRM")
        poweroff(vm)
    with boot(args, disk, "upgrade-persisted", 256) as vm:
        login(vm, desktop=True)
        verify_slot(vm, "B", "B")
        release = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
        vm.shell_check(f"grep -Fx '{release}' /etc/mayos-linux-release", "RELEASE")
        poweroff(vm)
    disk.unlink()
    print("PASS: local install, low-memory boots, application dependencies, A/B rollback and confirmation")


if __name__ == "__main__":
    main()
