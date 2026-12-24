#!/usr/bin/env python3
"""Produce a reproducible *non-bootable* MayOS hardware companion disc.

No privilege, mounting, package installation or extraction to host paths.
The exact Debian binary package inputs are independently locked. Data on
the disc is inert; the companion's own root holds the trust record.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "linux/installed/hardware"
ABI = "6.12.121+deb13-amd64"
MODULES = "modules/" + ABI + "/"
VOLUME = "MAYOS_DRIVERS"
PHYSICAL = 2048
NAMES = {
    "firmware-amd-graphics": "AMD.TXT",
    "firmware-intel-graphics": "INTELGPU.TXT",
    "firmware-intel-sound": "INTELSND.TXT",
    "firmware-iwlwifi": "IWLWIFI.TXT",
    "firmware-realtek": "REALTEK.TXT",
    "firmware-sof-signed": "SOF.TXT",
    "linux-image-" + ABI: "KERNEL.TXT",
}
COMMON = {
    "GPL2.TXT": "edaef632cbb643e4e7a221717a6c441a4c1a7c918e6e4d56debc3d8739b233f6",
    "APACHE2.TXT": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "LGPL21.TXT": "20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95",
}
OFFLOAD = (
    "kernel/drivers/net/wireless/",
    "kernel/drivers/gpu/drm/amd/", "kernel/drivers/gpu/drm/i915/",
    "kernel/drivers/gpu/drm/xe/", "kernel/drivers/gpu/drm/nouveau/",
    "kernel/drivers/gpu/drm/radeon/",
    "kernel/sound/pci/", "kernel/sound/soc/", "kernel/sound/usb/",
)
# Referenced by the retained SoundWire platform driver. Pair creation
# independently checks the full modules.dep closure in the matching root.
KEEP = {
    "kernel/sound/soc/snd-soc-core.ko.xz",
    "kernel/sound/soc/sof/intel/snd-sof-intel-hda-mlink.ko.xz",
}


def require(condition, error):
    if not condition:
        raise ValueError(error)


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def hash_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def selected(path):
    if path.startswith("firmware/"):
        return not path.startswith("firmware/rtl_nic/")
    if not path.startswith(MODULES):
        return False
    module = path[len(MODULES):]
    return module.startswith(OFFLOAD) and module.endswith(".ko.xz") and module not in KEEP


def collect(inputs):
    pins = json.loads((DIR / "driver-inputs.json").read_bytes())
    require([p["package"] for p in pins] == sorted(NAMES), "driver input lock mismatch")
    files, licenses = {}, {}
    sources = ["Package\tVersion\tNotice\tBinary SHA256\tBinary source"]
    for pin in pins:
        package = pin["package"]
        name = pin["file"]
        require(re.fullmatch(r"[a-z0-9_.+-]+\.deb", name), "invalid package name")
        path = inputs / name
        require(stat.S_ISREG(path.lstat().st_mode) and path.stat().st_size == pin["bytes"],
                "missing or non-regular input: " + name)
        # Check and unpack the same open descriptor. The extractor never
        # interprets a package path as a host filename and runs no scripts.
        with path.open("rb") as fd:
            require(hashlib.file_digest(fd, "sha256").hexdigest() == pin["sha256"],
                    "SHA-256 mismatch: " + name)
            fd.seek(0)
            with subprocess.Popen(["dpkg-deb", "--fsys-tarfile", "-"], stdin=fd,
                                  stdout=subprocess.PIPE) as proc:
                with tarfile.open(mode="r|", fileobj=proc.stdout) as tar:
                    for item in tar:
                        if not item.isfile():
                            continue  # package links and metadata stay on the base
                        entry = item.name.removeprefix("./")
                        if entry == "usr/share/doc/" + package + "/copyright":
                            licenses[NAMES[package]] = tar.extractfile(item).read()
                        if not entry.startswith("usr/lib/"):
                            continue
                        rel = entry[len("usr/lib/"):]
                        if not selected(rel):
                            continue
                        require(re.fullmatch(r"[A-Za-z0-9_.+@:,=()/-]+", rel)
                                and not {"", ".", ".."}.intersection(rel.split("/"))
                                and rel not in files and 0 < item.size < 16 * 1024**2,
                                "invalid, empty or duplicate payload member")
                        files[rel] = tar.extractfile(item).read()
                # Consume tar end padding to avoid closing a live pipe.
                while proc.stdout.read(65536):
                    pass
                require(proc.wait() == 0, "package extraction failed: " + name)
        sources.append("\t".join([package, pin["version"], NAMES[package],
                                  pin["sha256"], pin["url"]]))
    require(set(licenses) == set(NAMES.values()), "missing package license notice")
    for name, expected in COMMON.items():
        licenses[name] = (DIR / "driver-licenses" / name).read_bytes()
        require(digest(licenses[name]) == expected, "missing or changed common license")
    require(sum(x.startswith(MODULES) for x in files) == 441
            and sum(x.startswith("firmware/") for x in files) == 1432,
            "unexpected driver set")
    return files, licenses, ("\n".join(sources) + "\n").encode("ascii")


def both(n, width):
    return n.to_bytes(width, "little") + n.to_bytes(width, "big")


def record(name, lba, length, directory=False):
    # ECMA-119 9.1, one extent per file. The recording date is deliberately
    # fixed, independent of time zone, archive timestamps and host identity.
    body = (b"\0" + both(lba, 4) + both(length, 4) + bytes((126, 12, 13, 0, 0, 0, 0))
            + bytes((2 if directory else 0, 0, 0)) + both(1, 2) + bytes((len(name),)) + name)
    body += bytes((1 + len(body)) % 2)
    return bytes((1 + len(body),)) + body


def path_table(order):
    def entry(lba, name):
        return (bytes((len(name), 0)) + lba.to_bytes(4, order)
                + (1).to_bytes(2, order) + name + bytes(len(name) % 2))
    return entry(20, b"\0") + entry(21, b"LICENSES")


def sector(data):
    require(len(data) <= PHYSICAL, "directory overflow")
    return data.ljust(PHYSICAL, b"\0")


def descriptor(blocks):
    d = bytearray(PHYSICAL)
    d[:7] = b"\x01CD001\x01"
    d[8:40] = b"MAYOS".ljust(32)
    d[40:72] = VOLUME.encode("ascii").ljust(32)
    d[80:88] = both(blocks, 4)
    d[120:132] = both(1, 2) * 2 + both(PHYSICAL, 2)
    d[132:140] = both(len(path_table("little")), 4)
    d[140:144] = struct.pack("<I", 18)
    d[148:152] = struct.pack(">I", 19)
    d[156:190] = record(b"\x00", 20, PHYSICAL, True)
    d[190:813] = b" " * 623
    d[574:702] = b"MAYOS OFFLINE DRIVER MEDIA".ljust(128)
    d[813:881] = (b"2026121300000000\0" * 2 + b"0000000000000000\0" * 2)
    d[881] = 1
    return bytes(d)


def write_image(path, files, licenses, sources):
    """Two directories, four root files, no extensions, boot record or MBR."""
    index = {"format": 1, "edition": "hardware-v1", "arch": "x86_64", "kernel": ABI,
             "files": [[name, len(files[name]), digest(files[name])] for name in sorted(files)]}
    idx = canonical(index)
    payload_size = sum(map(len, files.values()))
    readme = (b"MayOS Linux64 | Offline driver companion | x86_64 | " + ABI.encode() +
              b"\r\nDATA ONLY. Do not boot from this disc.\r\n"
              b"Use Settings > Hardware Compatibility on the matching installed base.\r\n"
              b"Attach this ISO to the virtual optical drive, verify, install and reboot.\r\n"
              b"No autorun, package scripts or executables are needed from this medium.\r\n"
              b"INDEX.JSON describes the unmodified binary files concatenated in DRIVER.BIN.\r\n"
              b"SOURCES.TSV maps package versions, checksums and LICENSES notices.\r\n"
              b"See the corresponding source distribution with this exact release.\r\n")
    entries = {"DRIVER.BIN": None, "INDEX.JSON": idx, "README.TXT": readme,
               "SOURCES.TSV": sources, **{"LICENSES/" + k: v for k, v in licenses.items()}}
    extents = {}
    pos = 22
    for name, data in sorted(entries.items()):
        size = payload_size if data is None else len(data)
        extents[name] = (pos, size)
        pos += (size + PHYSICAL - 1) // PHYSICAL
    # Align total bytes for optical readers and leave a zeroed tail.
    blocks = ((pos + 31) // 32 + 1) * 32

    def directory(lba, folder):
        records = {k.rsplit("/", 1)[-1]: record((k.rsplit("/", 1)[-1] + ";1").encode(), *v)
                   for k, v in extents.items() if k.rpartition("/")[0] == folder}
        if not folder:
            records["LICENSES"] = record(b"LICENSES", 21, PHYSICAL, True)
        return sector(record(b"\0", lba, PHYSICAL, True) + record(b"\1", 20, PHYSICAL, True)
                      + b"".join(records[k] for k in sorted(records)))

    payload_hash = hashlib.sha256()
    with path.open("xb") as f:
        f.write(bytes(PHYSICAL * 16))
        f.write(descriptor(blocks))
        f.write(sector(b"\xffCD001\x01"))
        f.write(sector(path_table("little")))
        f.write(sector(path_table("big")))
        f.write(directory(20, ""))
        f.write(directory(21, "LICENSES"))
        for name, data in sorted(entries.items()):
            require(f.tell() == extents[name][0] * PHYSICAL, "extent mismatch")
            if data is None:
                for rel in sorted(files):
                    f.write(files[rel])
                    payload_hash.update(files[rel])
            else:
                f.write(data)
            f.write(bytes((-f.tell()) % PHYSICAL))
        f.write(bytes(blocks * PHYSICAL - f.tell()))
    return {"index": index, "iso_bytes": path.stat().st_size, "iso_sha256": hash_file(path),
            "index_offset": extents["INDEX.JSON"][0] * PHYSICAL, "index_bytes": len(idx),
            "index_sha256": digest(idx), "payload_offset": extents["DRIVER.BIN"][0] * PHYSICAL,
            "payload_sha256": payload_hash.hexdigest()}


def build(inputs, output):
    output = output.absolute()
    lock = output.with_suffix(".iso.json")
    sums = output.with_suffix(".iso.sha256")
    require(output.suffix == ".iso" and re.fullmatch(r"[A-Za-z0-9_.+-]+", output.name)
            and all(not os.path.lexists(p) for p in (output, lock, sums)), "choose a new .iso path")
    with tempfile.TemporaryDirectory(prefix=".disc-", dir=output.parent) as tmp:
        disc = Path(tmp) / "data.iso"
        trust = write_image(disc, *collect(inputs))
        (Path(tmp) / "pin").write_bytes(canonical(trust))
        (Path(tmp) / "sha").write_text(trust["iso_sha256"] + "  " + output.name + "\n")
        for dest, src in ((output, disc), (lock, Path(tmp) / "pin"), (sums, Path(tmp) / "sha")):
            dest.hardlink_to(src)
    print(f"{trust['iso_sha256']}  {output.name}", flush=True)
    return trust


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.inputs, args.output)

