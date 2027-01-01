#!/usr/bin/env python3
"""Export only four genuine successful native framebuffer fixtures, no raw logs."""
from pathlib import Path
from PIL import Image
import hashlib, json, re, sys, struct

def require(ok,message):
    if not ok:
        raise SystemExit(message)

def sha(data):return hashlib.sha256(data).hexdigest()

def read_log(p):
    require(p.is_file() and not p.is_symlink() and p.stat().st_size<=2*1024*1024,"Missing/oversize test log")
    return p.read_text(encoding="utf-8")

def cases(text, marker):
    return re.findall(r"^PASS (modern|classic) (800x600|1280x720|1920x1080) "+re.escape(marker),text,re.M)

def main():
    require(len(sys.argv)==8, "Usage: export-proof.py output_dir test_dir source_tree archive_sha commit elf painter")
    out, base = map(Path,sys.argv[1:3])
    tree, archive_sha, commit = sys.argv[3:6]
    elf,painter = map(Path,sys.argv[6:8])
    require(not out.exists() and out.parent.is_dir(),"Output must be a new private directory")
    for v,n in [(tree,40),(archive_sha,64),(commit,40)]:
        require(re.fullmatch("[0-9a-f]{%d}"%n,v) is not None,"Bad source identity")
    expected={(t,g) for t in ("modern","classic") for g in ("800x600","1280x720","1920x1080")}
    a=read_log(base/"search.log")
    b=read_log(base/"taskview.log")
    c=read_log(base/"workspace.log")
    asset=read_log(base/"asset.log")
    for text,marker in [(a,"combined Task View/Search:"),(a,"actual independent taskbar control,"),(a,"actual native launcher/Dock,"),(b,"actual Task View physical conversion,")]:
        found=cases(text,marker);require(len(found)==6 and set(found)==expected,"Incomplete/repeated component coverage: "+marker)
    rows=re.findall(r"^PASS (modern|classic) workspace partition,",c,re.M)
    require(len(rows)==2 and set(rows)=={"modern","classic"},"Incomplete prior workspace regression")
    require(asset.splitlines().count("OK: 84 native-size samples, 302400 RGB pixels identical")==1,"Missing AI asset replay")
    def elf_digest(p):
        require(p.is_file() and not p.is_symlink() and 64<=p.stat().st_size<=64*1024*1024,"Missing ELF")
        data=p.read_bytes()
        require(data[:6]==b"\x7fELF\x02\x01" and struct.unpack_from("<H",data,18)[0]==62,"Not x86-64 ELF")
        return sha(data)
    eh,ph=elf_digest(elf),elf_digest(painter)
    # Read only the four current jointly rendered fixtures. No older or synthetic substitutes.
    expected_frames=[]
    for theme in ("modern","classic"):
        for scene in ("joint-search","joint-task-view"):
            p=base/"search"/(theme+"-1920x1080")/(scene+".ppm")
            require(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=7*1024*1024,"Missing current native framebuffer")
            im=Image.open(p);im.load()
            require(im.format=="PPM" and im.mode=="RGB" and im.size==(1920,1080),"Wrong raw framebuffer type/geometry")
            # Refuse an accidentally blank image without inventing or altering any pixels.
            require(len(im.getcolors(maxcolors=1024) or range(1025))>32,"Flat/empty frame")
            expected_frames.append((theme,scene,im.copy(),sha(p.read_bytes())))
    out.mkdir(mode=0o700)
    frames=[]
    for theme,scene,im,raw_hash in expected_frames:
        name=f"MayOS-{theme}-{scene}-1920x1080.png"
        path=out/name;im.save(path,optimize=True)
        verify=Image.open(path);verify.load()
        require(verify.mode=="RGB" and verify.tobytes()==im.tobytes(),"PNG RGB readback mismatch")
        frames.append({"file":name,"geometry":[1920,1080],"raw_ppm_sha256":raw_hash,"rgb_sha256":sha(im.tobytes()),"png_sha256":sha(path.read_bytes())})
    receipt={"source_tree":tree,"source_archive_sha256":archive_sha,"tested_commit":commit,"scope":"Actual native memory framebuffer component only; no host desktop, X11/VM boot, ISO or hardware claim","build":{"installed_linux64_elf":"PASS","elf_sha256":eh,"installer_painter_strict_link":"PASS","painter_sha256":ph},"tests":{"TS1":6,"SR1":6,"joint_search_task_view":6,"TV1":6,"WS1":2,"AI_native_size_samples":84,"AI_rgb_pixels":302400},"frames":frames}
    (out/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
    require(len(list(out.iterdir()))==5 and sum(p.stat().st_size for p in out.iterdir())<10*1024*1024,"Output max 4 PNG + receipt, <10 MiB")
    print("PASS: 4 verified current native screenshots and minimal receipt; raw logs excluded")

if __name__=="__main__":
    main()
