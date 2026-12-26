#!/usr/bin/env python3
"""Independently reject incomplete or non-native D86 evidence before staging two PNGs."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess as sp
import sys

SOURCE="944ebedf4fb0a65f12d0fe79c531587eeac02b80b0d281be31643389beca89e9"
VARIANT="B6-stock-linux-esd"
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
    require(all(p.get(key) is True for key in ("native_oobe","installed_no_iso","about","fastfetch_native_mayshell_f1","b6_notification_center","b6_update_backup_ui","b6_thunar_home")),
            "not the native post-install UI and F1 MayShell")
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

def words(im, box=None, lang="chi_sim+eng", psm="6", tsv=False):
    data=io.BytesIO()
    (im.crop(box) if box else im).save(data,format="PNG")
    return sp.run(["tesseract","stdin","stdout","-l",lang,"--psm",psm]+(["tsv"] if tsv else []),
                  input=data.getvalue(),stdout=sp.PIPE,stderr=sp.DEVNULL,check=True,timeout=25).stdout.decode("utf-8")

def compact(s):
    return re.sub(r"\s+","",s).lower()

def region(x0,y0,x1,y1): return tuple(round(v*1.5) for v in (x0,y0,x1,y1))

# Native X11 Settings uses pref_about(), not the legacy Version/Kernel card.
# Source-derived fixed logical ROIs for the default Settings window cover its
# installed title metrics at 100–150%; each value must be in its own real row.
INSTALLED_ABOUT_FIELDS = (
    ((850,226,1021,272),"0.5.4"),
    ((680,378,1021,415),"linux6.12.122+deb13-amd64"),
    ((820,413,1021,452),"x86_64"),
    ((850,451,1021,491),"x11"),
)

def installed_about_checks(im):
    return tuple(compact(words(im,region(*box),"eng","7"))==expected
                 for box,expected in INSTALLED_ABOUT_FIELDS)

# Exact NATIVE renderer fields at the default terminal window. The native
# frame coordinates derive from title chrome 36px / scale 100 or 150,
# APP_ORIGIN43, tab43, text baseline12, compact row APP_PX(21)=19.
TERMINAL_ROW_TOPS=(215,227)
TERMINAL_PROMPT="mayos@mayos:~$"
TERMINAL_FOOTER="mayshell/linux/x86_64"
TERMINAL_KERNEL="linux6.12.122+deb13-amd64"
TERMINAL_OS="os:mayoslinux640.5.4x86_64"
def terminal_line(im,top,row,os_row=False):
    y=top+row*19
    box=region(305,y-1,975,y+18)
    if os_row:
        from PIL import Image,ImageOps
        scan=ImageOps.invert(im.crop(box).convert("L"))
        scan=scan.resize((scan.width*3,scan.height*3),Image.Resampling.NEAREST)
        return compact(words(scan,lang="eng",psm="7"))
    return compact(words(im,box,"eng","7"))

def empty_command_pixels(im):
    # Native dark MayShell command line: full unpainted command area or
    # exactly the source painter's uniquely located blinking block caret.
    # Source surface_sample() scales 1280x720 to 1920x1080 with floor
    # nearest sampling on the original QMP pixels, not a masked image.
    edge=lambda v:(v*3+1)//2
    left,top,right,bottom=map(edge,(421,533,975,555))
    cx0,cy0,cx1,cy1=map(edge,(421,539,427,553))
    bg=(9,9,10);accent=(236,236,239)
    data=im.crop((left,top,right,bottom)).getdata()
    width=right-left
    blank=True;caret=True
    for i,pixel in enumerate(data):
        x=left+i%width;y=top+i//width
        blank=blank and pixel==bg
        caret=caret and pixel==(accent if cx0<=x<cx1 and cy0<=y<cy1 else bg)
        if not blank and not caret:return False
    return blank or caret

def terminal_frame_predicates(im,ready=False):
    footer=compact(words(im,region(305,558,580,582),"eng","7"))==TERMINAL_FOOTER
    # Full actual prompt glyphs are before the source caret at x421.
    # Every pixel to the right is separately checked above; no hidden text.
    prompt=compact(words(im,(458,800,632,833),"eng","7"))==TERMINAL_PROMPT
    command_area=empty_command_pixels(im)
    kernel=not ready or any(terminal_line(im,y,1)==TERMINAL_KERNEL for y in TERMINAL_ROW_TOPS)
    return footer,prompt,command_area,kernel

def terminal_frame_checks(im,ready=False):
    return all(terminal_frame_predicates(im,ready))

def fastfetch_values(memory,uptime):
    size=r"(?:(?:0|[1-9][0-9]*)b|(?:0|[1-9][0-9]*)\.[0-9]{2}[kmg]ib)"
    m=re.fullmatch(r"memory:("+size+r")/("+size+r")\((0|[1-9][0-9]?|100)%\)",memory)
    if not m:return False
    def bytes_approx(val):
        n,u=re.fullmatch(r"([0-9]+(?:\.[0-9]{2})?)(b|[kmg]ib)",val).groups()
        return float(n)*{"b":1,"kib":1024,"mib":1024**2,"gib":1024**3}[u]
    used,total=bytes_approx(m[1]),bytes_approx(m[2])
    # Exact disposable QEMU guest is -m 3072 MiB; MemTotal is below
    # that with the kernel reservation, not zero or a tiny OCR false match.
    if not 0<=used<=total or not 2*(1024**3)<=total<=3*(1024**3):return False
    # Source 2.40.4 ffParseDuration: seconds under one minute, then
    # rounded minutes and optional hours. The fresh guest cannot age days.
    if re.fullmatch(r"uptime:(?:[0-9]|[1-5][0-9])seconds",uptime):
        return True
    return re.fullmatch(r"uptime:(?:1hour(?:,(?:1min|(?:[2-9]|[1-5][0-9]|60)mins))?|1min|(?:[2-9]|[1-5][0-9]|60)mins)",uptime) is not None

def installed_fastfetch_checks(im):
    if not terminal_frame_checks(im):return False
    for top in TERMINAL_ROW_TOPS:
        if terminal_line(im,top,4)!=(TERMINAL_PROMPT+"fastfetch"):continue
        if terminal_line(im,top,5)!="fastfetchoutput:":continue
        if terminal_line(im,top,6,True)!=TERMINAL_OS:continue
        if terminal_line(im,top,7)!="kernel:"+TERMINAL_KERNEL:continue
        cpu=terminal_line(im,top,8)
        if not cpu.startswith("cpu:") or len(cpu)<=4 or any(v in cpu for v in ("error","unavailable","notfastfetch","unknown")):continue
        if not fastfetch_values(terminal_line(im,top,9),terminal_line(im,top,10)):continue
        # Retain the original explicit fallback rejection over the entire
        # original frame, in addition to exact source-row positive evidence.
        text=compact(words(im,lang="eng",psm="11"))
        return "notfastfetch" not in text and "unavailable" not in text
    return False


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
    # Reopen the exact original verified PNG for independent OCR checks;
    # cropped/transformed pixels exist only in memory, never in output files.
    with Image.open(path) as im:
        frame=im.convert("RGB")
        if path.name==ABOUT:
            require(all(installed_about_checks(frame)),"About controls/identity not visible")
        elif path.name==FAST:
            require(installed_fastfetch_checks(frame),"real native MayShell Fastfetch output not visible")
        else: raise ValueError("unreviewed output filename")

def promote(work):
    b=j(work/"records/build.json"); native=j(work/"records/native.json")
    p=j(work/"debian/fastfetch-closure.json")
    seat=j(work/"debian/local-seat.json")
    require(b.get("seat_receipt")=="debian/local-seat.json" and seat.get("root_sha256")==b["root_sha256"],
            "missing sealed local graphical-session package proof")
    require(seat["members"].get("/etc/pam.d/runuser")==
            {"sha256":"0e69c94e9e228b89d6fcdc99d736943adf17b1bdef61a75b43122ab73d6ef8e1","mode":0o644,"size":396},
            "wrong local graphical-session configuration proof")
    cap=verified_schema(b,native,p)
    iso=work/"MayOS-B6.iso";root=work/"native-root.img"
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
    checksum=work/"MayOS-B6.iso.sha256"
    expected=(b["iso_sha256"]+"  MayOS-B6.iso\n").encode("ascii")
    require(safe(checksum,128).st_size==len(expected) and checksum.read_bytes()==expected,
            "checksum is not for the immutable accepted ISO")
    # Consumer image is retained only AFTER both original PNGs and all extra
    # B6 predicates passed. Never retain the disk, UART, metadata or other inputs.
    os.link(iso,out/"MayOS-B6.iso",follow_symlinks=False)
    with (out/"MayOS-B6.iso.sha256").open("xb") as dest: dest.write(expected)
    require(sha(out/"MayOS-B6.iso")==b["iso_sha256"],"staged ISO changed")
    print("Verified stock ISO candidate SHA-256:",b["iso_sha256"])

def main(argv):
    if argv==["--check-contract"]:
        print("Only two verified native 1080p PNGs and the tested immutable ISO+checksum; no raw, credentials, logs or commit/release rights.")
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
