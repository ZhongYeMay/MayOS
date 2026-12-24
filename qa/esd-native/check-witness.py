#!/usr/bin/env python3
"""Independently reject incomplete or non-native D86 evidence before staging two PNGs."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess as sp
import sys

SOURCE="e66fa310eada6ab52df6ada799b1474e392702f2204cc26a586e683fe1196f3b"
VARIANT="D86-no-easter-native-qa"
ABOUT="MayOS-QA-About-1080p.png"
FAST="MayOS-QA-Terminal-fastfetch-1080p.png"
PNG=b"\x89PNG\r\n\x1a\n"

def require(ok, why):
    if not ok: raise ValueError(why)

def safe(path,limit=None):
    f=path.lstat()
    require(stat.S_ISREG(f.st_mode) and (limit is None or 0<f.st_size<=limit),
            "wrong evidence object or size")
    return f

def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def j(path):
    safe(path,128_000)
    with path.open() as f:return json.load(f)

def hexsha(value):
    return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value) is not None

def phase(p, optical):
    require(p.get("paused_graph") is True and p.get("pre_cpu_uart_bytes")==0
            and p.get("no_nic") is p.get("no_share") is p.get("guest_shutdown") is True
            and p.get("optical") is optical and p.get("exit_code")==0,
            "missing authentic clean offline phase receipt")
    expected={"firmware-code":"ro","firmware-vars":"rw","sealed-base":"ro","disposable-top":"rw"}
    if optical:expected["verified-optical"]="ro"
    r=p["fd_access"]
    require(r.keys()==expected.keys(),"changed phase file descriptor scope")
    for n,a in expected.items():
        require(r[n].get("access")==a and type(r[n].get("count")) is int and r[n]["count"]>=1,
                "missing confirmed expected file descriptor")

def verified_schema(b,n,package):
    require(b.get("schema")==n.get("schema")==1 and b.get("variant")==n.get("variant")==VARIANT
            and b.get("source_lock_sha256")==n.get("source_lock_sha256")==SOURCE
            and b.get("release")=="0.5.4" and b.get("payload")=="esd"
            and b.get("bios_catalog") is b.get("uefi_catalog") is True
            and b.get("hp5") is False and hexsha(b.get("iso_sha256"))
            and b.get("iso_sha256")==n.get("iso_sha256") and hexsha(b.get("root_sha256"))
            and hexsha(b.get("sdk_sha256")) and n.get("virtual_disk_bytes")==32*(1<<30)
            and n.get("sealed_input_unchanged") is True, "bad signed-build/native evidence join")
    a=n["phase_a"];p=n["phase_b"]
    phase(a,True);phase(p,False)
    require(all(a.get(key) is True for key in ("media_verified","blank_disk_checked",
            "explicit_native_confirmation","zero_prior_write")),"missing real installer consent or disk check")
    require(all(p.get(key) is True for key in ("native_oobe","installed_no_iso","about","fastfetch_native_f6")),
            "not the native post-install UI and F6")
    install=n["install_disk"]
    require(install=={"stock_gpt_verified":True,"slot_a_sha256":b["root_sha256"],
                      "inactive_b_zero":True,"home_ext4":True},"installed A/B or home proof missing")
    require(package.get("proof")=="signed APT closure plus installed byte comparison, not execution"
            and hexsha(package.get("fastfetch_sha256")), "no signed real Fastfetch ELF receipt")
    pk=package["package_versions"]
    require(set(pk)=={"fastfetch","libyyjson0","libc6","libgcc-s1","gcc-14-base",
                     "linux-image-6.12.122+deb13-amd64"},
            "unexpected selected dependency closure")
    far=pk["fastfetch"]
    require(far.get("Architecture")=="amd64" and far.get("Version")=="2.40.4+dfsg-1"
            and far.get("SHA256")=="bcb27d235d2a44b18a44345b5667d382d945891fd3d1b53b1d8bc4e003c32f44",
            "official Fastfetch input not proven")
    captures=p["captures"]
    require(captures.keys()=={ABOUT,FAST},"exactly two unscaled native captures required")
    for item in captures.values():
        require(set(item)=={"sha256","width","height","origin"} and item["width"]==1920 and item["height"]==1080
                and hexsha(item["sha256"]) and item["origin"]=="QMP screendump PNG","untrusted capture provenance")
    require(captures[ABOUT]["sha256"]!=captures[FAST]["sha256"],"the same frame cannot satisfy both requests")
    return captures

def png_check(path, item):
    from PIL import Image
    safe(path,16_000_000)
    require(sha(path)==item["sha256"],"frame digest mismatch")
    with path.open("rb") as f:head=f.read(24)
    require(head[:8]==PNG and head[8:16]==b"\0\0\0\rIHDR" and struct.unpack(">II",head[16:24])==(1920,1080),
            "not an original 1080p PNG")
    with Image.open(path) as im:
        require(im.format=="PNG" and im.size==(1920,1080),"invalid decoded PNG")
        im.verify()
    text=sp.check_output(["tesseract",str(path),"stdout","-l","eng","--psm","11"],
                         stderr=sp.DEVNULL,timeout=25,text=True)
    text=re.sub(r"\s+","",text).lower()
    if path.name==ABOUT:
        require(all(q in text for q in ("version0.5.4","kernel","linuxx86")),"About controls/identity not visible")
    elif path.name==FAST:
        require(all(q in text for q in ("fastfetchoutput","kernel","memory","uptime"))
                and "notfastfetch" not in text and "unavailable" not in text,"real Fastfetch output not visible")
    else: raise ValueError("unreviewed output filename")

def promote(work):
    b=j(work/"records/build.json"); native=j(work/"records/native.json")
    p=j(work/"debian/fastfetch-closure.json")
    cap=verified_schema(b,native,p)
    iso=work/"MayOS-esd-qa.iso";root=work/"native-root.img"
    require(not safe(iso).st_mode&0o222 and not safe(root).st_mode&0o222
            and safe(iso).st_size==b["iso_size"] and safe(root).st_size==1610612736
            and sha(iso)==b["iso_sha256"] and sha(root)==b["root_sha256"],
            "ephemeral sealed build inputs changed")
    iso_binary=sp.check_output(["debugfs","-R","cat /usr/bin/fastfetch",str(root)],stderr=sp.DEVNULL)
    require(iso_binary.startswith(b"\x7fELF") and hashlib.sha256(iso_binary).hexdigest()==p["fastfetch_sha256"],
            "native installed slot root lacked the exact real Fastfetch ELF")
    for name in (ABOUT,FAST):png_check(work/"vm-B"/name,cap[name])
    out=work/"verified";out.mkdir(mode=0o700)
    for name in (ABOUT,FAST):
        data=(work/"vm-B"/name).read_bytes()
        require(hashlib.sha256(data).hexdigest()==cap[name]["sha256"],"capture bytes changed before staging")
        with (out/name).open("xb") as f:f.write(data)
        print(name,cap[name]["sha256"])

def main(argv):
    if argv==["--check-contract"]:
        print("Only two verified real 1080p native PNGs can be promoted; no ISO, raw, credentials, log or substitute.")
        return
    require(len(argv)==1 and os.environ.get("GITHUB_ACTIONS")=="true"
            and os.environ.get("GITHUB_REPOSITORY")=="ZhongYeMay/MayOS"
            and os.environ.get("GITHUB_REF")=="refs/heads/ci/mayos-esd-native-qa"
            and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"
            and os.environ.get("GITHUB_RUN_ATTEMPT")=="1"
            and os.environ.get("MAYOS_QA_BOTH_PHASES")=="approved","only the reviewed native CI may stage proof outputs")
    work=Path(argv[0]); temp=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(work==temp/"mayos-native-qa" and work.resolve(strict=True)==work and work.stat().st_uid==os.getuid(),
            "wrong disposable run root")
    promote(work)

if __name__=="__main__":
    try:main(sys.argv[1:])
    except (ValueError,OSError,KeyError,TypeError,sp.SubprocessError) as exc:
        print("Native proof rejected: "+str(exc),file=sys.stderr)
        sys.exit(2)
