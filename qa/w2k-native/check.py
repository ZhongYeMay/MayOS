"""QA13 diagnostic-only branch. Original pixel helpers retained for comparison; acceptance writer disabled."""
import hashlib, json, os, runpy, stat, struct, subprocess as sp, sys, zlib
from pathlib import Path
from PIL import Image

qa=Path(__file__).resolve().parent
old=runpy.run_path(str(qa.parent/"esd-native/check-witness.py"))
native=runpy.run_path(str(qa/"native.py"))
require=old["require"]; safe=old["safe"]; sha=old["sha"]; j=old["j"]; hexsha=old["hexsha"]
SOURCE=native["SOURCE"];TREE=native["TREE"];VARIANT=native["VARIANT"]
A=native["NAMES_A"];B=native["NAMES_B"]

def verify_schema(b,n,p,seat):
    require(b.get("schema")==n.get("schema")==1 and b.get("variant")==n.get("variant")==VARIANT and
        b.get("source_tree")==n.get("source_tree")==TREE and b.get("release")=="0.5.4" and
        b.get("source_lock_sha256")==n.get("source_lock_sha256")==SOURCE and b.get("payload")=="esd" and
        b.get("bios_catalog") is b.get("uefi_catalog") is True and b.get("hp5") is False and
        hexsha(b.get("iso_sha256")) and b.get("iso_sha256")==n.get("iso_sha256") and
        hexsha(b.get("root_sha256")) and hexsha(b.get("sdk_sha256")) and
        n.get("virtual_disk_bytes")==32*(1<<30) and n.get("sealed_input_unchanged") is True,
        "not joined exact W2K signed build and native receipts")
    a=n["phase_a"];d=n["phase_b"];old["phase"](a,True);old["phase"](d,False)
    require(all(a.get(k) is True for k in ("media_verified","blank_disk_checked","explicit_native_confirmation","zero_prior_write")),
            "missing genuine installation safety proof")
    require(all(d.get(k) is True for k in ("native_oobe","installed_no_iso","classic_desktop","about","classic_appearance",
            "ordinary_linux_shell","third_party_notify_send","real_notification_center")) and
            d.get("all_oobe_pages")==list(native["OOBE"]),"missing real ten-page OOBE or installed UI proof")
    require(n["install_disk"]=={"stock_gpt_verified":True,"slot_a_sha256":b["root_sha256"],"inactive_b_zero":True,"home_ext4":True},
            "no stock A/B/home proof")
    require(p.get("proof")=="signed APT closure plus installed byte comparison, not execution" and
            hexsha(p.get("fastfetch_sha256")),"missing signed package receipt")
    pk=p["package_versions"]
    require(set(pk)=={"fastfetch","libyyjson0","libc6","libgcc-s1","gcc-14-base","linux-image-6.12.122+deb13-amd64"} and
            pk["fastfetch"].get("Architecture")=="amd64" and pk["fastfetch"].get("Version")=="2.40.4+dfsg-1" and
            pk["fastfetch"].get("SHA256")=="bcb27d235d2a44b18a44345b5667d382d945891fd3d1b53b1d8bc4e003c32f44",
            "wrong pinned authenticated dependency closure")
    require(b.get("seat_receipt")=="debian/local-seat.json" and seat.get("root_sha256")==b["root_sha256"] and
            seat["members"].get("/etc/pam.d/runuser")=={"sha256":"0e69c94e9e228b89d6fcdc99d736943adf17b1bdef61a75b43122ab73d6ef8e1","mode":0o644,"size":396},
            "wrong signed local session proof")
    require(set(a["captures"])==set(A) and set(d["captures"])==set(B),"wrong exact capture filenames")
    cap=a["captures"]|d["captures"];digests=[]
    for item in cap.values():
        require(set(item)=={"sha256","width","height","origin"} and item["width"]==1920 and item["height"]==1080 and
                item["origin"]=="QMP screendump PNG" and hexsha(item["sha256"]),"wrong original PNG metadata")
        digests.append(item["sha256"])
    require(len(set(digests))==len(A)+len(B),"duplicate native scanout cannot prove multiple pages")
    return cap

def png(path,metadata):
    safe(path,12*(1<<20));raw=path.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==metadata["sha256"] and raw.startswith(b"\x89PNG\r\n\x1a\n"),"native capture digest mismatch")
    i=8; seen=0; ended=False
    while i+12<=len(raw):
        n=int.from_bytes(raw[i:i+4],"big");typ=raw[i+4:i+8];pos=i+12+n
        require(typ in (b"IHDR",b"IDAT",b"IEND",b"sRGB",b"sBIT",b"pHYs",b"gAMA") and pos<=len(raw) and
                (seen==0)==(typ==b"IHDR") and (typ in (b"IHDR",b"IDAT",b"IEND") or n<=12),"unexpected metadata in capture")
        require(zlib.crc32(raw[i+4:pos-4])&0xffffffff==int.from_bytes(raw[pos-4:pos],"big"),"PNG chunk integrity")
        if typ==b"IHDR":require(n==13 and struct.unpack(">II",raw[i+8:i+16])==(1920,1080),"not original 1080p scanout")
        i=pos;seen+=1
        if typ==b"IEND":
            require(n==0 and i==len(raw),"extra PNG payload");ended=True;break
    require(ended,"incomplete PNG")
    with Image.open(path) as im:im.verify()
    with Image.open(path) as im:frame=im.convert("RGB")
    name=path.stem
    if name.startswith("oobe-"):ok=native["oobe_frame"](frame,name.removeprefix("oobe-"))
    elif name=="about":ok=native["about"](frame)
    elif name=="desktop":ok=native["default_desktop"](frame)
    elif name=="appearance":ok=native["appearance"](frame)
    elif name=="linux-shell":ok=native["shell"](frame,True)
    elif name=="notification":ok=native["center"](frame)
    elif name=="installer-welcome":ok=native["installer_welcome"](frame)
    elif name=="installer-partition":ok=native["partition"](frame)
    elif name=="installer-confirm":ok=native["permitted"](frame)
    else:ok=False
    require(ok,"independent real pixel gate failed: "+name)
    return raw

def main(argv):
    if argv==["--check-contract"]:
        print("QA13 diagnostic-only source: acceptance writer disabled; no screenshots or artifacts exported.")
        return
    raise ValueError("QA13 permanently refuses instrumented release or acceptance")
if __name__=="__main__":
    main(sys.argv[1:])
