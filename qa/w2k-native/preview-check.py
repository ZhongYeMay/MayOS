"""Independent SCREENSHOT PREVIEW ONLY witness. Never full acceptance or release."""
import hashlib, json, os, runpy, stat, struct, subprocess as sp, sys, zlib
from pathlib import Path
from PIL import Image

qa=Path(__file__).resolve().parent
old=runpy.run_path(str(qa.parent/"esd-native/check-witness.py"))
native=runpy.run_path(str(qa/"preview-native.py"))
require=old["require"]; safe=old["safe"]; sha=old["sha"]; j=old["j"]; hexsha=old["hexsha"]
SOURCE=native["SOURCE"];TREE=native["TREE"];VARIANT=native["VARIANT"]
A=native["NAMES_A"];B=native["NAMES_B"]

def verify_preview_phase_b(d):
    # Do not fabricate guest_shutdown=True to call old phase(). Preserve
    # every original graph/FD/optical/zero-exit condition independently.
    require(d.get("paused_graph") is True and d.get("pre_cpu_uart_bytes")==0 and
            d.get("no_nic") is d.get("no_share") is True and d.get("optical") is False and
            type(d.get("exit_code")) is int and d.get("exit_code")==0,
            "missing authentic isolated preview phase B")
    choices={"guest-acpi-clean":True,"host-qmp-quit-ack-exit-zero":False,"host-qmp-quit-event-exit-zero":False}
    term=d.get("preview_termination")
    require(isinstance(term,str) and term in choices and type(d.get("guest_shutdown")) is bool and
            d["guest_shutdown"] is choices[term],"dishonest preview termination")
    expected={"firmware-code":"ro","firmware-vars":"rw","sealed-base":"ro","disposable-top":"rw"}
    r=d["fd_access"]
    require(r.keys()==expected.keys(),"changed preview phase descriptor scope")
    for n,a in expected.items():
        require(r[n].get("access")==a and type(r[n].get("count")) is int and r[n]["count"]>=1,
                "missing confirmed expected preview file descriptor")

def verify_schema(b,n,p,seat):
    require(b.get("schema")==n.get("schema")==1 and b.get("variant")==n.get("variant")==VARIANT and
        b.get("source_tree")==n.get("source_tree")==TREE and b.get("release")=="0.5.4" and
        b.get("source_lock_sha256")==n.get("source_lock_sha256")==SOURCE and b.get("payload")=="esd" and
        b.get("bios_catalog") is b.get("uefi_catalog") is True and b.get("hp5") is False and
        hexsha(b.get("iso_sha256")) and b.get("iso_sha256")==n.get("iso_sha256") and
        hexsha(b.get("root_sha256")) and hexsha(b.get("sdk_sha256")) and
        n.get("virtual_disk_bytes")==32*(1<<30) and n.get("sealed_input_unchanged") is True,
        "not joined exact W2K signed build and native receipts")
    require(n.get("preview_only") is True and n.get("full_qa_passed") is False and
            n.get("power_panel_verified") is False and hexsha(n.get("sealed_base_sha256")),
            "not explicit screenshot preview-only receipt")
    a=n["phase_a"];d=n["phase_b"];old["phase"](a,True);verify_preview_phase_b(d)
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
    require(set(a["captures"])==set(A) and set(d["captures"])==set(B) and
            a.get("capture_order")==list(A) and d.get("capture_order")==list(B),
            "wrong exact chronological capture filenames")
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
        print("PREVIEW ONLY: 17 exact original native 1080p PNGs plus preview.json; not full QA, power unverified, no release.")
        return
    required={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS","GITHUB_REF":"refs/heads/ci/mayos-w2k-native-qa21-preview","GITHUB_EVENT_NAME":"push","RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","MAYOS_QA_BOTH_PHASES":"approved","MAYOS_PUBLIC_QA_NO_EASTER_ART":"1","MAYOS_QA_PREVIEW_ONLY":"1"}
    require(len(argv)==1 and all(os.environ.get(k)==v for k,v in required.items()),"reviewed CI entry only")
    work=Path(argv[0]);want=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)/"mayos-w2k-qa"
    require(work==want and work.resolve(strict=True)==work and work.stat().st_uid==os.getuid(),"wrong owned run root")
    b=j(work/"records/build.json");n=j(work/"records/preview-native.json");p=j(work/"debian/fastfetch-closure.json");seat=j(work/"debian/local-seat.json")
    cap=verify_schema(b,n,p,seat)
    iso=work/"MayOS-W2K-QA.iso";root=work/"native-root.img"
    require(not safe(iso).st_mode&0o222 and not safe(root).st_mode&0o222 and safe(iso).st_size==b["iso_size"] and
            safe(root).st_size==1610612736 and sha(iso)==b["iso_sha256"] and sha(root)==b["root_sha256"],"sealed build inputs changed")
    # Independent verification of exact disposable install's immutable
    # phase A blank and sealed base, including after host-only B cleanup.
    blank=work/"vm-A"/"blank.raw";sealed=work/"vm-A"/"installed-sealed.raw"
    require(not safe(blank).st_mode&0o222 and safe(blank).st_size==32*(1<<30) and safe(blank).st_blocks==0 and
            not safe(sealed).st_mode&0o222 and safe(sealed).st_size==32*(1<<30) and
            sha(sealed)==n["sealed_base_sha256"],"original blank or sealed installed base changed")
    ff=sp.check_output(["debugfs","-R","cat /usr/bin/fastfetch",str(root)],stderr=sp.DEVNULL)
    require(ff.startswith(b"\x7fELF") and hashlib.sha256(ff).hexdigest()==p["fastfetch_sha256"],"signed real Fastfetch ELF drift")
    # All decode checks before creating the public-artifact whitelist directory.
    frames={}
    for name in A+B:
        file=work/("vm-A" if name in A else "vm-B")/(name+".png")
        frames[name]=png(file,cap[name])
    out=work/"verified";out.mkdir(mode=0o700)
    for name,raw in frames.items():
        with (out/(name+".png")).open("xb") as f:f.write(raw)
    disclosure={"schema":1,"variant":VARIANT,"source_tree":TREE,"source_lock_sha256":SOURCE,
         "iso_sha256":b["iso_sha256"],"root_sha256":b["root_sha256"],"sdk_sha256":b["sdk_sha256"],
         "virtual_disk_bytes":n["virtual_disk_bytes"],"guest_ram_mib":3072,"guest_cpu_count":2,
         "native_phases":2,"isolated_offline":True,"guest_shutdown_a":True,
         "guest_shutdown_b":n["phase_b"]["guest_shutdown"],"preview_termination_b":n["phase_b"]["preview_termination"],
         "preview_only":True,"full_qa_passed":False,"power_panel_verified":False,
         "capture_order":list(A+B),
         "oobe_steps":list(native["OOBE"]),"stock_root_and_blank_inactive_slot":True,"captures":cap,
         "factory_wallpaper_only":True,"iso_not_published":True}
    with (out/"preview.json").open("x") as f:json.dump(disclosure,f,sort_keys=True)
    print("Verified original 1080p SCREENSHOT PREVIEW ONLY frames:",len(frames))
if __name__=="__main__":
    try:main(sys.argv[1:])
    except Exception:
        print("W2K independent preview witness rejected (non-acceptance).",file=sys.stderr)
        sys.exit(2)
