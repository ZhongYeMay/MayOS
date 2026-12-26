#!/usr/bin/env python3
"""Build the offline UEFI installer from a packaged Firefox-free Linux64 system."""
import argparse
import errno
import gzip
import io
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

from dual_iso import ROOT, sha256, stage_menu
from linux import cpio_member
from pack_offline_recovery import stage_offline_recovery
import linux_installed_esd as esd_backend

MODULES = (
    "loop", "isofs", "squashfs", "crc32c_generic", "ext4", "vfat", "nls_cp437", "nls_iso8859_1", "nls_ascii", "nls_utf8",
    "ata_piix", "ahci", "nvme", "vmd", "virtio_pci", "virtio_blk", "virtio_scsi",
    "sd_mod", "sr_mod", "xhci_pci", "ehci_pci", "uhci_hcd", "usb_storage", "uas",
    "usbhid", "hid_generic", "atkbd", "bochs", "virtio_gpu", "evdev",
)
HARDWARE_MODULES = MODULES + (
    "psmouse", "virtio_input", "sdhci_pci", "sdhci_acpi", "mmc_block", "i2c_hid_acpi", "hid_multitouch",
)


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def dump(image, source, destination):
    run("debugfs", "-R", f'dump "{source}" "{destination}"', image,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not destination.is_file() or not destination.stat().st_size:
        raise ValueError(f"System image is missing {source}")


def verify_hardware_desktop(data):
    # Prevent accidental use of the desktop-only Xvfb linker fixture, a
    # pre-Preview-4 shell or a non-x86-64 file. This is not a signature:
    # the input must still be built locally from trusted sources.
    if (not data.startswith(b"\x7fELF\x02\x01\x01") or data[18:20] != b"\x3e\x00"
            or b"/usr/sbin/mayos-wifi\0" not in data or b"MAYOS_WIFI_FIXTURE" in data):
        raise ValueError("expected the native x86-64 Wi-Fi desktop, not an old shell or test fixture")


def verify_hardware_wifi(image, overlay):
    """Refuse an older, mispermissioned or already configured hardware image."""
    def inspect(operation):
        return subprocess.check_output(["debugfs", "-R", operation, image], stderr=subprocess.DEVNULL,
                                       env={**os.environ, "LC_ALL": "C"})

    def check(path, mode, *, directory=False):
        info = inspect(f"stat {path}")
        expected = b"directory" if directory else b"regular"
        if not (re.search(rb"Type:\s+" + expected + rb"\s+Mode:\s+" + mode + rb"\s", info)
                and re.search(rb"User:\s+0\s+Group:\s+0\s", info)
                and (directory or re.search(rb"Links:\s+1\s", info))):
            raise ValueError(f"unsafe owner, mode or type: {path}")

    verify_hardware_desktop(inspect("cat /usr/bin/mayos-desktop"))
    check("/etc/mayos/hardware-preview", b"0644")
    if inspect("cat /etc/mayos/hardware-preview") != b"4\n":
        raise ValueError("expected Hardware Preview 4")
    for filename, path, mode in (("wifi.py", "/usr/sbin/mayos-wifi", b"0755"),
                                 ("wifi.sudoers", "/etc/sudoers.d/mayos-wifi", b"0440")):
        check(path, mode)
        if inspect(f"cat {path}") != (overlay / filename).read_bytes():
            raise ValueError(f"Wi-Fi overlay mismatch: {path}")
    if inspect("cat /etc/machine-id"):
        raise ValueError("expected an unbooted hardware image")
    # Both persistent keyfile locations must be pristine. Never log profile names.
    for prefix, mode in (("/etc", b"0700"), ("/usr/lib", b"0755")):
        profiles = prefix + "/NetworkManager/system-connections"
        check(profiles, mode, directory=True)
        entries = inspect(f"ls -p {profiles}").strip().splitlines()
        if len(entries) != 2 or not all(re.fullmatch(rb"/[0-9]+/04[0-7]{4}/0/0/\.{1,2}//", line)
                                        for line in entries):
            raise ValueError("expected an empty NetworkManager keyfile directory")


def initramfs(image, modules, busybox, install, output, work, renderer=None, *, hardware=False, esd=None):
    dependencies = {}
    if modules is not None:
        dependency_file = work / "modules.dep"
        dump(image, f"{modules}/modules.dep", dependency_file)
        dependencies = dict(line.split(":", 1) for line in dependency_file.read_text().splitlines())
    lookup = {Path(path).name.split(".ko", 1)[0].replace("-", "_"): path for path in dependencies}
    ordered = {}

    def include(path):
        if path in ordered:
            return
        for dependency in dependencies[path].split():
            include(dependency)
        ordered[path] = None

    for name in (HARDWARE_MODULES if hardware else MODULES):
        if name in lookup:
            include(lookup[name])
    if esd is not None:
        for path in read_esd_fuse_modules(image, modules, dependencies):
            include(path)
    streams = [("bin", stat.S_IFDIR | 0o755, b""),
               ("modules", stat.S_IFDIR | 0o755, b""),
               ("bin/busybox", stat.S_IFREG | 0o755, busybox.read_bytes()),
               ("init", stat.S_IFREG | 0o755, esd.init if esd is not None else install.read_bytes())]
    if esd is not None:
        streams.extend((("bin/mayos-esd", stat.S_IFREG | 0o500, esd.decoder),
                        ("pinned-root.sha256", stat.S_IFREG | 0o400, (esd.root_sha256 + "\n").encode("ascii"))))
    if renderer is not None:
        streams.append(("bin/installer-ui.so", stat.S_IFREG | 0o500, renderer.read_bytes()))
    for name in ("dev", "proc", "sys"):
        streams.append((name, stat.S_IFDIR | 0o755, b""))
    order = []
    for index, path in enumerate(ordered, 1):
        decompressed_name = f"{index:03d}.ko"
        temporary = work / Path(path).name
        dump(image, f"{modules}/{path}", temporary)
        data = temporary.read_bytes()
        if path.endswith(".xz"):
            data = lzma.decompress(data)
        elif path.endswith(".zst"):
            data = subprocess.check_output(["zstd", "-dc", temporary])
        streams.append((f"modules/{decompressed_name}", stat.S_IFREG | 0o644, data))
        order.append(decompressed_name)
    streams.append(("modules/order", stat.S_IFREG | 0o644, "".join(f"{name}\n" for name in order).encode()))
    archive = io.BytesIO()
    for inode, (name, mode, data) in enumerate(streams, 1):
        cpio_member(archive, inode, name, mode, data)
    cpio_member(archive, len(streams) + 1, "TRAILER!!!", 0)
    output.write_bytes(gzip.compress(archive.getbuffer(), compresslevel=3, mtime=0))


def grub_loader(work, config, path, modules):
    path.parent.mkdir(parents=True, exist_ok=True)
    embedded = work / "embedded.cfg"
    embedded.write_text(config)
    run("grub-script-check", embedded)
    # Embed the boot dependencies, leaving unused GRUB modules out of memory.
    run("grub-mkimage", "-d", modules, "-O", "x86_64-efi", "-p", "/boot/grub", "-c", embedded, "-o", path,
        "part_gpt", "fat", "iso9660", "ext2", "search", "search_fs_file", "search_fs_uuid",
        "regexp", "loadenv", "linux", "serial", "normal", "configfile", "all_video",
        "gfxterm", "gfxmenu", "png", "cpuid", "test")
    run("grub-file", "--is-x86_64-efi", path)


def bios_loader(work, modules, config, stage):
    """Embed GRUB's BIOS core in the GPT disk's reserved pre-partition area."""
    embedded = work / "bios.cfg"
    embedded.write_text(config)
    core_path = work / "core.img"
    run("grub-mkimage", "-d", modules, "-O", "i386-pc", "-p", "/boot/grub", "-c", embedded, "-o", core_path,
        "biosdisk", "part_gpt", "fat", "ext2", "search", "search_fs_file", "search_fs_uuid",
        "regexp", "loadenv", "linux", "serial", "normal", "configfile", "all_video",
        "gfxterm", "gfxmenu", "png", "cpuid", "test")
    boot = bytearray((modules / "boot.img").read_bytes())
    core = bytearray(core_path.read_bytes())
    sector = 512
    start = 34  # After the primary GPT header and 128-entry table.
    count = (len(core) + sector - 1) // sector
    if len(boot) != sector or not 1 < count <= 2048 - start:
        raise ValueError("GRUB BIOS core does not fit in the reserved disk area")
    # GRUB i386-pc boot.h defines the core-sector pointer at 0x5c.
    # diskboot.S reads the remaining contiguous core sectors into segment 0x0820.
    struct.pack_into("<Q", boot, 0x5c, start)
    struct.pack_into("<QHH", core, sector - 12, start + 1, count - 1, 0x0820)
    struct.pack_into("<QHH", core, sector - 24, 0, 0, 0)
    (stage / "bios-mbr").write_bytes(boot[:440])
    (stage / "bios-core").write_bytes(core.ljust(count * sector, b"\0"))


def installer_menu(trace="", hardware=False):
    name = "Install MayOS Linux64" + (" Hardware Preview 4" if hardware else "")
    upgrade = "" if hardware else (
        "menuentry 'Upgrade installed MayOS Linux64' {\n"
        "    linux /boot/mayos-linux quiet loglevel=3 console=tty0 mayos.iso=upgrade\n"
        "    initrd /boot/mayos-installer-initrd\n"
        "}\n"
        "menuentry 'Upgrade installed MayOS Linux64 (serial console)' {\n"
        "    linux /boot/mayos-linux quiet loglevel=3 console=tty0 console=ttyS0,115200 mayos.iso=upgrade\n"
        "    initrd /boot/mayos-installer-initrd\n"
        "}\n")
    return (
        "source /boot/grub/menu.cfg\n"
        "set gfxpayload=keep\n"
        f"menuentry '{name} (graphical)' {{\n"
        f"    linux /boot/mayos-linux quiet loglevel=3 console=tty0 mayos.iso=gui{trace}\n"
        "    initrd /boot/mayos-installer-initrd\n"
        "}\n"
        f"menuentry '{name} (serial console)' {{\n"
        "    linux /boot/mayos-linux quiet loglevel=3 console=tty0 console=ttyS0,115200\n"
        "    initrd /boot/mayos-installer-initrd\n"
        "}\n"
        f"{upgrade}"
        "menuentry 'Boot installed MayOS Linux64' {\n"
        "    if search --no-floppy --file --set=mayos_esp /mayos-linux/grub.cfg; then\n"
        "        configfile ($mayos_esp)/mayos-linux/grub.cfg\n"
        "    else\n"
        "        echo 'No installed MayOS Linux64 disk found. Check the disk connection.'\n"
        "        sleep 5\n"
        "    fi\n"
        "}\n"
        f"menuentry '{name} (text console)' {{\n"
        "    linux /boot/mayos-linux quiet loglevel=3 console=tty0\n"
        "    initrd /boot/mayos-installer-initrd\n"
        "}\n")


def module_tree(module_list):
    kernels = [entry.split("/")[5] for entry in module_list.splitlines() if "amd64" in entry]
    if len(kernels) != 1:
        raise ValueError("system image must contain one x86-64 kernel module tree")
    return f"/usr/lib/modules/{kernels[0]}"


def read_esd_fuse_modules(image, modules, dependencies):
    prefix = "/usr/lib/modules/"
    if modules is None or not modules.startswith(prefix):
        raise ValueError("ESD requires a verified Debian module tree")
    abi = modules[len(prefix):]
    if esd_backend.DEBIAN_ABI_RE.fullmatch(abi) is None:
        raise ValueError("invalid Debian module tree for ESD")
    env = {**os.environ, "LC_ALL": "C"}

    def content(path):
        return subprocess.check_output(["debugfs", "-R", f"cat {path}", image],
                                       stderr=subprocess.DEVNULL, env=env)

    present = []
    for rel in esd_backend.FUSE_PROBE_PATHS:
        path = f"{modules}/{rel}"
        result = subprocess.run(["debugfs", "-R", f"stat {path}", image], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, check=True, env=env).stdout
        kinds = re.findall(rb"^Inode:[ \t]+[1-9][0-9]*[ \t]+Type:[ \t]+(\S+)", result, re.MULTILINE)
        absent = sum(line.strip() == path.encode("ascii") + b": File not found by ext2_lookup"
                     for line in result.splitlines())
        if len(kinds) == 1 and not absent:
            if kinds[0] != b"regular":
                raise ValueError("Debian FUSE module candidate is not a regular file")
            present.append(rel)
        elif kinds or absent != 1:
            raise ValueError("cannot determine whether a Debian FUSE module file is present")
    # Both calls are made against the independently root-pinned image (or its pinned
    # staging copy). The normal Debian recipe aliases vmlinuz to mayos-linux.
    return esd_backend.verified_fuse_modules(
        abi, content("/boot/mayos-linux"), content(f"/boot/vmlinuz-{abi}"),
        content(f"/boot/config-{abi}"), content(f"{modules}/modules.builtin"),
        content(f"{modules}/modules.builtin.modinfo"), dependencies, present)


def esd_assembly_preflight(args, parser):
    """Refuse missing dual-boot assembly inputs before the first staging write."""
    # grub-mkrescue uses xorriso to write the image; the other commands
    # are the actual GRUB and FAT staging commands below.
    tools = ("grub-script-check", "grub-mkimage", "grub-file", "grub-mkrescue",
             "xorriso", "mformat", "mmd", "mcopy")
    missing = [name for name in tools if shutil.which(name) is None]
    if missing:
        parser.error("ESD media assembly tools missing: " + ", ".join(missing))

    def readable_file(path, minimum=1):
        return path.is_file() and path.stat().st_size >= minimum and os.access(path, os.R_OK)

    for label, modules in (("UEFI x86-64", args.grub_efi_modules),
                           ("BIOS i386-pc", args.grub_bios_modules)):
        if not modules.is_dir() or not readable_file(modules / "moddep.lst"):
            parser.error(f"ESD requires the readable GRUB {label} module directory and index")
    # bios_loader preserves the first 440 bytes; a truncated input is not usable.
    if not readable_file(args.grub_bios_modules / "boot.img", 440):
        parser.error("ESD requires a readable GRUB BIOS boot.img of at least 440 bytes")
    if not readable_file(args.busybox):
        parser.error("ESD requires a readable, nonempty BusyBox input")


def esd_preflight(args, parser, source, output, overlay):
    supplied = (args.esd_sdk, args.esd_sdk_sha256, args.esd_root_sha256)
    if args.payload_format != "esd":
        if any(v is not None for v in supplied):
            parser.error("ESD options require --payload-format esd")
        return None
    if args.hardware:
        parser.error("ESD is not paired with the separate hardware preview/driver disc")
    if not all(supplied):
        parser.error("ESD requires --esd-sdk, --esd-sdk-sha256 and --esd-root-sha256")
    if args.root_image.is_symlink():
        parser.error("ESD root must not be a symlink")
    sdk = args.esd_sdk.absolute()
    esd_backend.sdk_preflight(sdk, args.esd_sdk_sha256, overlay / "esd")
    esd_backend.init_for_esd((overlay / "iso-init").read_bytes())
    esd_backend.root_pin(source, args.esd_root_sha256)
    if not output.parent.is_dir() or shutil.disk_usage(output.parent).free < 5 * (1 << 30):
        parser.error("ESD needs 5 GiB free in an existing owned output directory")

    def read(operation):
        return subprocess.check_output(["debugfs", "-R", operation, source],
                                       text=True, stderr=subprocess.DEVNULL,
                                       env={**os.environ, "LC_ALL": "C"})

    if read("cat /boot/mayos-kernel-mode").strip() not in ("", "debian"):
        parser.error("ESD currently requires a fresh ordinary Debian Linux64 package root")
    info = read("stat /etc/machine-id")
    # debugfs also shows a Fragment size of 0 for ordinary nonempty files.
    if (not re.search(r"^Inode:.*\bType:\s+regular\b", info, re.MULTILINE)
            or not re.search(r"^User:.*\bSize:\s+0\s*$", info, re.MULTILINE)):
        parser.error("ESD requires an unbooted fresh root (empty machine-id)")
    modules = module_tree(read("ls -p /usr/lib/modules"))
    dependencies = dict(line.split(":", 1) for line in read(f"cat {modules}/modules.dep").splitlines())
    fuse = read_esd_fuse_modules(source, modules, dependencies)
    if any(path.endswith(".zst") for path in fuse) and shutil.which("zstd") is None:
        parser.error("zstd is required to stage the FUSE module closure")
    esd_backend.verify_wimlib(sdk)
    esd_assembly_preflight(args, parser)
    return sdk


class SinglePayloadFormat(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error("select only one payload format")
        setattr(namespace, self.dest, values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root-image", type=Path, required=True, help="fresh 1.5 GiB ext4 image from package-root")
    parser.add_argument("--busybox", type=Path, required=True, help="static x86-64 BusyBox")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--payload-format", choices=("squashfs", "esd"), action=SinglePayloadFormat,
                        help="use Zstd SquashFS (default) or explicitly select the private ESD path")
    parser.add_argument("--esd-sdk", type=Path, help="local, independent locked wimlib/FUSE/MD SDK")
    parser.add_argument("--esd-sdk-sha256", help="trusted SHA-256 of the SDK manifest.sha256")
    parser.add_argument("--esd-root-sha256", help="trusted SHA-256 from the fresh root build")
    parser.add_argument("--grub-efi-modules", type=Path, default=Path("/usr/lib/grub/x86_64-efi"))
    parser.add_argument("--grub-bios-modules", type=Path, default=Path("/usr/lib/grub/i386-pc"))
    parser.add_argument("--hardware", action="store_true", help="opt in to the fresh-install-only hardware preview")
    parser.add_argument("--installer-test-display", action="store_true",
                        help="prefer 1080p and emit non-sensitive GUI stage names on ttyS0 for QA")
    args = parser.parse_args()
    source = args.root_image.resolve()
    output = args.output.absolute()
    checksum = output.with_suffix(".iso.sha256")
    if any(path.exists() or path.is_symlink() for path in (output, checksum)):
        parser.error("choose a new output file")
    if source.stat().st_size != esd_backend.ROOT_BYTES:
        parser.error("root image must be the 1.5 GiB Linux64 ext4 image")
    overlay = ROOT / "linux" / "installed"
    esd_sdk = esd_preflight(args, parser, source, output, overlay)
    with tempfile.TemporaryDirectory(prefix=".mayos-iso-", dir=output.parent) as tmp:
        work = Path(tmp)
        if esd_sdk is not None:
            esd_root_dir = work / "raw"
            esd_root_dir.mkdir()
            staged_root = esd_root_dir / "root.img"
            # A private copy, not a hard link to a potentially changing source.
            run("cp", "--sparse=always", "--reflink=auto", "--", source, staged_root)
            esd_backend.root_pin(staged_root, args.esd_root_sha256)
            source = staged_root
        stage = work / "stage"
        grub = stage / "boot" / "grub"
        grub.mkdir(parents=True)
        release_file = work / "release"
        dump(source, "/etc/mayos-linux-release", release_file)
        release = release_file.read_text().strip()
        if release != (ROOT / "VERSION").read_text().strip():
            raise ValueError("system image version does not match VERSION")
        status = work / "dpkg-status"
        dump(source, "/var/lib/dpkg/status", status)
        forbidden = re.search(r"^Package: firefox(?:-esr)?$", status.read_text(), re.MULTILINE)
        if forbidden or "File not found" not in subprocess.run(
                ["debugfs", "-R", "stat /usr/lib/firefox-esr", source], text=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True).stdout:
            raise ValueError("root image contains Firefox")
        mode = subprocess.check_output(["debugfs", "-R", "cat /boot/mayos-kernel-mode", source],
                                       text=True, stderr=subprocess.DEVNULL).strip()
        edition = subprocess.check_output(["debugfs", "-R", "cat /etc/mayos/edition", source],
                                          stderr=subprocess.DEVNULL)
        if edition != (b"hardware-v1\n" if args.hardware else b""):
            raise ValueError("edition mismatch: the hardware image requires --hardware")
        if args.hardware:
            label = subprocess.check_output(["e2label", source], text=True).strip()
            if mode != "debian" or label != "MayOSHardware":
                raise ValueError("hardware preview needs a modular Debian kernel and its own root label")
            verify_hardware_wifi(source, overlay)
            updater = work / "updater"
            dump(source, "/usr/sbin/mayos-linux-update", updater)
            if updater.read_bytes() != (overlay / "disk.py").read_bytes():
                raise ValueError("hardware image must include the matching edition-aware updater")
        modules = None
        if mode != "builtin":
            module_list = subprocess.check_output(["debugfs", "-R", "ls -p /usr/lib/modules", source],
                                                  text=True, stderr=subprocess.DEVNULL)
            modules = module_tree(module_list)
        esd = None
        if esd_sdk is not None:
            esd = esd_backend.prepare(esd_root_dir, work, esd_sdk, overlay / "esd",
                                      args.esd_root_sha256, (overlay / "iso-init").read_bytes())
        boot = stage / "boot"
        dump(source, "/boot/mayos-linux", boot / "mayos-linux")
        renderer = work / "installer-ui.so"
        run(sys.executable, ROOT / "scripts/linux_installer_renderer.py", "--output", renderer,
            *(["--hardware"] if args.hardware else []))
        initramfs(source, modules, args.busybox.resolve(), overlay / "iso-init",
                  boot / "mayos-installer-initrd", work, renderer, hardware=args.hardware, esd=esd)
        stage_menu(grub)
        if args.hardware:
            dump(source, "/usr/share/mayos/hardware-packages.tsv", stage / "hardware-packages.tsv")
            for package in (overlay / "hardware/packages").read_text().split():
                if package.startswith("firmware-"):
                    dump(source, f"/usr/share/doc/{package}/copyright",
                         stage / "licenses" / f"{package}-copyright.txt")
        trace = ""
        if args.installer_test_display:
            menu = grub / "menu.cfg"
            text = menu.read_text()
            if "set gfxmode=auto," not in text:
                raise ValueError("unexpected shared display policy")
            menu.write_text(text.replace("set gfxmode=auto,", "set gfxmode=1920x1080x32,auto,", 1))
            trace = " mayos.install_log=serial"
        (stage / "MAYOS_LINUX64_INSTALLER").write_text(release + "\n")
        (stage / "root.sha256").write_text((esd.root_sha256 if esd is not None else sha256(source)) + "\n")
        shutil.copy2(overlay / "disk.py", stage / "disk.py")
        shutil.copy2(overlay / "iso-install", stage / "install")
        shutil.copy2(overlay / "installer.py", stage / "installer.py")
        if not args.hardware:
            stage_offline_recovery(overlay, stage)
        shutil.copy2(ROOT / "docs/third-party/dual-boot-licenses/busybox-static-packaging-copyright.txt",
                     stage / "licenses")
        if esd is not None:
            esd_backend.add_payload(stage, esd, esd_sdk)
        else:
            print("Compressing the Firefox-free system image", flush=True)
            staged_root = work / "root.img"
            try:
                os.link(source, staged_root)
            except OSError as error:
                if error.errno not in (errno.EXDEV, errno.EPERM, errno.EACCES, errno.EOPNOTSUPP):
                    raise
                run("cp", "--sparse=always", source, staged_root)
            run("mksquashfs", staged_root, stage / "system.squashfs",
                "-noappend", "-one-file-system", "-all-root", "-comp", "zstd", "-processors", "4",
                "-b", "256K", "-no-progress")
        (grub / "grub.cfg").write_text(installer_menu(trace, args.hardware))

        run("grub-script-check", grub / "grub.cfg")
        loader = stage / "EFI" / "BOOT" / "BOOTX64.EFI"
        grub_loader(work, "search --no-floppy --file --set=root /MAYOS_LINUX64_INSTALLER\n"
                    "configfile /boot/grub/grub.cfg\n", loader, args.grub_efi_modules)
        disk_config = ("search --no-floppy --file --set=root /mayos-linux/grub.cfg\n"
                       "configfile /mayos-linux/grub.cfg\n")
        grub_loader(work, disk_config, stage / "disk-efi/BOOT/BOOTX64.EFI", args.grub_efi_modules)
        bios_loader(work, args.grub_bios_modules, disk_config, stage)
        fat = grub / "efi.img"
        run("mformat", "-C", "-T", "32768", "-i", fat, "::")
        run("mmd", "-i", fat, "::/EFI", "::/EFI/BOOT")
        run("mcopy", "-i", fat, loader, "::/EFI/BOOT/BOOTX64.EFI")
        candidate = work / "installer.iso"
        run("grub-mkrescue", "-d", args.grub_bios_modules, "-o", candidate, stage,
            "--efi-boot", "boot/grub/efi.img", "-efi-boot-part", "--efi-boot-image")
        # Publish without replacing any existing image, even on a concurrent build.
        output.hardlink_to(candidate)
    with checksum.open("x") as digest:
        digest.write(f"{sha256(output)}  {output.name}\n")
    print(output, flush=True)


if __name__ == "__main__":
    main()
