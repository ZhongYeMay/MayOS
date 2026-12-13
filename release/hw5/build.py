#!/usr/bin/env python3
"""Offline output generation after SHA-pinned HTTPS downloads. No token, root or mounts."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tarfile
import tempfile

THIS = Path(__file__).resolve().parent
PROJECT = THIS.parents[1] / "versions/0.5.4-beta.4-dev"
DEBS = PROJECT / "linux/installed/hardware/driver-inputs.json"
SOURCE = THIS / "driver-sources.json"
ISO = "MayOS-Linux64-Hardware-Preview-5-Drivers.iso"
TAR = "MayOS-Linux64-Hardware-Preview-5-Linux-Sources.tar"
KERNEL = "linux-image-6.12.121+deb13-amd64"
NAMES = {"GPL-2":"GPL2.TXT", "LGPL-2.1":"LGPL21.TXT", "Apache-2.0":"APACHE2.TXT"}
LICENCES = {
    "GPL-2": "edaef632cbb643e4e7a221717a6c441a4c1a7c918e6e4d56debc3d8739b233f6",
    "LGPL-2.1": "20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95",
    "Apache-2.0": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
}


def require(test, msg):
    if not test:
        raise ValueError(msg)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def materialize(entry, path):
    if not path.exists():
        url = entry["url"]
        require(url.startswith(("https://deb.debian.org/debian/pool/",
                                "https://deb.debian.org/debian-security/pool/updates/")), "unexpected host")
        with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
            sp.run(["curl", "-q", "--proto", "=https", "--proto-redir", "=https", "--retry", "3",
                    "--retry-all-errors", "--max-time", "300", "--connect-timeout", "15", "-fsSL",
                    "--max-filesize", str(entry["bytes"]), "-o", tmp.name, url], check=True)
            path.hardlink_to(Path(tmp.name))
    require(path.is_file() and not path.is_symlink() and path.stat().st_size == entry["bytes"]
            and digest(path) == entry["sha256"], "corrupt input: " + path.name)


def read_deb(deb, paths):
    wanted = {"./usr/share/" + s for s in paths}
    result = {}
    with sp.Popen(["dpkg-deb", "--fsys-tarfile", deb], stdout=sp.PIPE) as cmd:
        with tarfile.open(fileobj=cmd.stdout, mode="r|") as tf:
            for m in tf:
                if m.name in wanted:
                    require(m.isfile() and 0 < m.size <= 400000 and m.name not in result, "invalid notice")
                    result[m.name] = tf.extractfile(m).read()
        cmd.stdout.read()
        require(cmd.wait() == 0 and set(result) == wanted, "missing notice in " + deb.name)
    return {name.removeprefix("./usr/share/"): data for name, data in result.items()}


def check_dsc(pkg, records, source_dir):
    ds, = [e for e in records if e["name"].endswith(".dsc")]
    txt = (source_dir / ds["name"]).read_text()
    name, version = pkg.split()
    require(("Source: " + name) in txt.splitlines() and ("Version: " + version) in txt.splitlines(),
            "unexpected Debian source")
    listed = re.findall(r"^ ([a-f0-9]{64})\s+(\d+)\s+(\S+)$", txt, re.M)
    expected = [(rec["sha256"], str(rec["bytes"]), rec["name"]) for rec in records if rec != ds]
    require(expected and sorted(listed) == sorted(expected), "incomplete source set: " + pkg)


def fetch(cache):
    inputs = cache / "inputs"
    sources = cache / "sources"
    for d in inputs, sources:
        d.mkdir(parents=True, exist_ok=True)
    require(digest(SOURCE) == "f47c2a8b1c3b53e5f82b46e736eac8ab6b082bda6547a3e51d66180c8bedd078",
            "source lock changed")
    require(digest(DEBS) == "3073ba84bc813530b49f26ddabf5b740ce304327be2a6010d3bdad1109d828d5",
            "binary lock changed")
    packages = json.loads(SOURCE.read_bytes())["source_packages"]
    require(set(packages) == {"linux 6.12.121-1", "linux-signed-amd64 6.12.121+1"}, "wrong target ABI")
    items = {"debian-sources.json": SOURCE, "driver-inputs.json": DEBS}
    for name, records in packages.items():
        for entry in records:
            path = sources / entry["name"]
            materialize(entry, path)
            items[path.name] = path
        check_dsc(name, records, sources)

    notices = {}
    for entry in json.loads(DEBS.read_bytes()):
        deb = inputs / entry["file"]
        materialize(entry, deb)
        key = entry["package"]
        if key == KERNEL:
            prov = sp.check_output(["dpkg-deb", "-f", deb, "Source", "Built-Using"], text=True)
            require("Source: linux-signed-amd64 (6.12.121+1)" in prov.splitlines()
                    and "Built-Using: linux (= 6.12.121-1)" in prov.splitlines(), "wrong source provenance")
        path = "doc/" + key + "/copyright"
        content = read_deb(deb, [path])[path]
        notices["notices/" + key + ".txt"] = content
    require(len(notices) == 7, "incomplete third-party notices")
    for title, sha in LICENCES.items():
        data = (DEBS.parent / "driver-licenses" / NAMES[title]).read_bytes()
        require(hashlib.sha256(data).hexdigest() == sha, "licence text mismatch")
        notices["common-licenses/" + title] = data
    items.update(notices)
    return inputs, items


def archive(out, items):
    message = """MayOS Linux64 Hardware Preview 5 - optional driver disc
This separate download accompanies the unmodified Debian Linux modules.
Both corresponding source packages are here, not just download links.
After extracting this archive, verify with sha256sum -c SHA256SUMS.
Use dpkg-source -x linux_6.12.121-1.dsc and
dpkg-source -x linux-signed-amd64_6.12.121+1.dsc in this directory.
The Debian patches, configs, build recipes and signing wrapper are included.
No private signing key or private installer image is part of this archive.
The separate firmware files are unmodified binaries under vendor terms,
not Linux source or MayOS MIT code. See notices/ for exact package notices
and common-licenses/ for the accompanying license texts. No endorsement.
"""
    items["README.txt"] = message.encode()
    checks = []
    for name, obj in sorted(items.items()):
        h = digest(obj) if isinstance(obj, Path) else hashlib.sha256(obj).hexdigest()
        checks.append(f"{h}  {name}\n")
    items["SHA256SUMS"] = "".join(checks).encode()
    with tarfile.open(out, "x:", format=tarfile.USTAR_FORMAT) as tar:
        for name, obj in sorted(items.items()):
            info = tarfile.TarInfo(name)
            info.size = obj.stat().st_size if isinstance(obj, Path) else len(obj)
            info.mode = 0o644
            with obj.open("rb") if isinstance(obj, Path) else io.BytesIO(obj) as src:
                tar.addfile(info, src)
    check = f"{digest(out)}  {out.name}\n"
    out.with_name(out.name + ".sha256").write_text(check)
    print(check, end="", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--source-only", action="store_true", help="Prepare GPL archive only; cannot publish")
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    inputs, files = fetch(args.cache.resolve())
    archive(out / TAR, files)
    if not args.source_only:
        sp.run([sys.executable, "-IB", "scripts/linux_driver_disc.py", "--inputs", inputs,
                "--output", out / ISO], cwd=PROJECT, check=True)


if __name__ == "__main__":
    main()
