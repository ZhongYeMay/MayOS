"""R2-only success retention. No VM, network, release or ref changes."""
import hashlib,json,os,re,runpy,stat,subprocess,sys
from pathlib import Path

TREE="496f5ed7c29b0a8de85a08ffea74a729d87e1b6c"
LOCK="1aedebc69363316328758796ab827986201cf5880abf1f77f476b3b9bcd46ca3"
QA22="2003e6112737850de2574e41990887291deaef28"
BRANCH="ci/mayos-w2k-r2-provenance-candidate"
TAG="v0.5.4+esd.2"
ISO="MayOS-R2.iso"
LIMIT=471859200
PAYLOAD_LIMIT=472000000
ARCHIVE_LIMIT=475000000
HEX=re.compile(r"[0-9a-f]{64}")
OID=re.compile(r"[0-9a-f]{40}")
OOBE=("welcome","account","language","time","network","appearance","pointer","updates","review","saved")
NAMES=("installer-welcome","installer-partition","installer-confirm")+tuple("oobe-"+n for n in OOBE if n!="account")+("desktop","about","appearance","linux-shell","notification")
ENV={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS","GITHUB_REF":"refs/heads/"+BRANCH,
     "GITHUB_EVENT_NAME":"push","GITHUB_RUN_ATTEMPT":"1","RUNNER_ENVIRONMENT":"github-hosted","RUNNER_OS":"Linux",
     "RUNNER_ARCH":"X64","MAYOS_QA_BOTH_PHASES":"approved","MAYOS_PUBLIC_QA_NO_EASTER_ART":"1",
     "MAYOS_QA_SOURCE_LOCK_SHA256":LOCK,"MAYOS_R2_RELEASE_CANDIDATE":"approved","MAYOS_STATIC_PROVENANCE":"approved"}
PKG=re.compile(r"[a-z0-9][a-z0-9+.-]{0,127}")
VER=re.compile(r"[0-9][A-Za-z0-9.+:~\-]{0,127}")
WIM_SHA="3633db2b6c8b255eb86d3bf3df3059796bd1f08e50b8c9728c7eb66662e51300"

def need(ok,label):
    if not ok: raise ValueError(label)

def directory(path):
    st=path.lstat()
    need(path.resolve(strict=True)==path and stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid(),"noncanonical owned directory")
    return path

def identity(st):
    return (st.st_dev,st.st_ino,st.st_size,st.st_mode,st.st_uid,st.st_mtime_ns,st.st_ctime_ns)

def opened(path,maximum,minimum=1,readonly=False):
    need(path.resolve(strict=True)==path,"noncanonical regular file")
    f=os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC),"rb")
    try:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and minimum<=st.st_size<=maximum and
             (not readonly or not st.st_mode&0o222) and identity(st)==identity(path.lstat()),"wrong file identity, size or mode")
        return f,st
    except BaseException:
        f.close();raise

def stayed(f,st,path):
    need(identity(st)==identity(os.fstat(f.fileno()))==identity(path.lstat()),"sealed input changed")

def locked_read(path,maximum):
    f,st=opened(path,maximum)
    with f:
        raw=f.read(maximum+1);stayed(f,st,path)
    need(len(raw)==st.st_size,"short bounded read")
    return raw

def digest(path,maximum,minimum=1,readonly=False):
    f,st=opened(path,maximum,minimum,readonly)
    with f:
        h=hashlib.file_digest(f,"sha256").hexdigest();stayed(f,st,path)
    return h,st.st_size

def unique(pairs):
    d={}
    for k,v in pairs:
        need(k not in d,"duplicate JSON field");d[k]=v
    return d

def j(raw):
    d=json.loads(raw,object_pairs_hook=unique)
    need(type(d) is dict,"expected JSON object")
    return d

def hexsha(h):return type(h) is str and HEX.fullmatch(h) is not None

def validate(build,accepted):
    req={"schema","variant","source_tree","source_lock_sha256","iso_sha256","root_sha256","sdk_sha256",
         "virtual_disk_bytes","guest_ram_mib","guest_cpu_count","native_phases","isolated_offline",
         "clean_shutdown_both","oobe_steps","stock_root_and_blank_inactive_slot","captures",
         "factory_wallpaper_only","iso_not_published"}
    need(set(accepted)==req and type(accepted["schema"]) is int and accepted["schema"]==1 and
         accepted["variant"]=="W2K-classic-linux-esd" and accepted["source_tree"]==TREE and
         accepted["source_lock_sha256"]==LOCK,"wrong independently accepted receipt")
    need(all(accepted[k] is True for k in ("isolated_offline","clean_shutdown_both",
           "stock_root_and_blank_inactive_slot","factory_wallpaper_only","iso_not_published")),"missing full acceptance")
    for k,v in (("virtual_disk_bytes",34359738368),("guest_ram_mib",3072),("guest_cpu_count",2),("native_phases",2)):
        need(type(accepted[k]) is int and accepted[k]==v,"wrong full native geometry")
    need(accepted["oobe_steps"]==list(OOBE),"wrong OOBE chronology")
    for k in ("iso_sha256","root_sha256","sdk_sha256"):
        need(hexsha(accepted[k]) and accepted[k]==build.get(k),"build/accepted digest disagreement")
    need(build.get("schema")==1 and build.get("variant")==accepted["variant"] and build.get("source_tree")==TREE and
         build.get("source_lock_sha256")==LOCK and build.get("release")=="0.5.4" and build.get("payload")=="esd" and
         build.get("bios_catalog") is True and build.get("uefi_catalog") is True and build.get("hp5") is False,"wrong source/media build receipt")
    need(type(build.get("iso_size")) is int and 1<=build["iso_size"]<=LIMIT,"ISO exceeds authorized limit")
    cap=accepted["captures"]
    need(type(cap) is dict and set(cap)==set(NAMES),"wrong original capture scope")
    for v in cap.values():
        need(type(v) is dict and set(v)=={"sha256","width","height","origin"} and hexsha(v["sha256"]) and
             type(v["width"]) is int and v["width"]==1920 and type(v["height"]) is int and v["height"]==1080 and
             v["origin"]=="QMP screendump PNG","wrong native capture proof")
    need(len({v["sha256"] for v in cap.values()})==17,"duplicate capture")
    return cap

def control_rows(raw):
    need(0<len(raw)<=8_000_000,"oversized public package status")
    data=raw.decode("utf-8","strict")
    for p in data.split("\n\n"):
        out={}
        if not p.strip():continue
        for l in p.splitlines():
            if l.startswith((" ","\t")):continue
            k,sep,v=l.partition(":")
            if k in {"Package","Version","Architecture","Source","Status"}:
                need(sep and k not in out,"ambiguous package metadata");out[k]=v.strip()
        yield out

def package_row(fields,installed):
    need(type(fields) is dict,"invalid package fields")
    if installed:
        s=fields.get("Status","").split()
        if len(s)==3 and s[2]!="installed":return None
        need(s in (["install","ok","installed"],["hold","ok","installed"]),"not an installed public package")
    n=fields.get("Package","");v=fields.get("Version","");a=fields.get("Architecture","")
    need(PKG.fullmatch(n) and VER.fullmatch(v) and a in ("amd64","all"),"wrong package coordinates")
    source=fields.get("Source",n)
    m=re.fullmatch(r"([a-z0-9][a-z0-9+.-]{0,127})(?: \(([0-9][A-Za-z0-9.+:~\-]{0,127})\))?",source)
    need(m is not None,"wrong source coordinates")
    return {"package":n,"version":v,"architecture":a,"source_package":m[1],"source_version":m[2] or v}

def inventory(root,work,root_sha):
    need(digest(root,1610612736,1610612736,True)[0]==root_sha,"sealed root digest mismatch")
    raw=subprocess.check_output(["/usr/sbin/debugfs","-R","cat /var/lib/dpkg/status",str(root)],stderr=subprocess.DEVNULL)
    rows=[r for f in control_rows(raw) if (r:=package_row(f,True)) is not None]
    need(1<=len(rows)<=2048 and len({(r["package"],r["architecture"]) for r in rows})==len(rows),"bad public package inventory")
    need(digest(root,1610612736,1610612736,True)[0]==root_sha,"sealed root changed during public inventory")
    host=[]
    for p in ("grub-common","grub-pc-bin","grub-efi-amd64-bin"):
        x=subprocess.check_output(["/usr/bin/dpkg-query","--show","--showformat=${binary:Package}\t${Version}\t${Architecture}\t${source:Package}\t${source:Version}\n",p],stderr=subprocess.DEVNULL).decode("utf-8","strict")
        t=x.rstrip("\n").split("\t")
        need(len(t)==5 and t[0].split(":")[0]==p and PKG.fullmatch(t[3]) and VER.fullmatch(t[4]),"wrong GRUB public package")
        host.append(package_row(dict(Package=p,Version=t[1],Architecture=t[2],Source=t[3]+" ("+t[4]+")"),False))
    static=[]
    for p in ("libfuse3-dev","libmd-dev","libwim-dev"):
        f=work/"debian"/(p+".deb")
        # The actual package files were authenticated and locked by the unchanged build.
        digest(f,64*1024*1024)
        raw=subprocess.check_output(["/usr/bin/dpkg-deb","--field",str(f)],stderr=subprocess.DEVNULL)
        q=list(control_rows(raw));need(len(q)==1,"wrong SDK metadata")
        r=package_row(q[0],False);need(r["package"]==p,"wrong SDK public package")
        static.append(r)
    need(digest(work/"debian"/"wimlib_1.14.4.orig.tar.gz",64*1024*1024)[0]==WIM_SHA,"source archive hash mismatch")
    return {"installed_package_coordinates":sorted(rows,key=lambda r:(r["package"],r["architecture"])),
        "grub_binary_package_coordinates":host,"sdk_package_coordinates":static,
        "wimlib_original_source":{"filename":"wimlib_1.14.4.orig.tar.gz","sha256":WIM_SHA},
        "source_availability_verified":False,"publication_requires_corresponding_source_review":True}

def copy_exact(src,dest,expected,size):
    f,st=opened(src,LIMIT,1,True)
    try:
        need(st.st_size==size,"input ISO size mismatch")
        h=hashlib.sha256();count=0
        with f, dest.open("xb") as out:
            while b:=f.read(1024*1024):
                count+=len(b);need(count<=size,"ISO grew during copy");h.update(b);out.write(b)
            stayed(f,st,src);need(count==size and h.hexdigest()==expected,"ISO differs from tested bytes")
            out.flush();os.fsync(out.fileno())
        dest.chmod(0o400)
        need(digest(dest,LIMIT,1,True)==(expected,size),"staged ISO readback differs")
    except BaseException:
        f.close();raise

def authorize(env):
    need(all(env.get(k)==v for k,v in ENV.items()),"wrong R2 execution scope")
    oid=env.get("GITHUB_SHA","");run=env.get("GITHUB_RUN_ID","")
    need(OID.fullmatch(oid) is not None and oid!=QA22 and re.fullmatch(r"[1-9][0-9]{0,19}",run) is not None,"wrong candidate run identity")
    return oid,run

def main(args):
    if args==["--check-contract"]:
        print("R2 release-candidate: exact same-run acceptance; three files only; ISO 471859200 B, payload 472000000 B, archive 475000000 B; one-day retention; no publish")
        return
    oid,run=authorize(os.environ)
    need(len(args)==1 and os.getuid()!=0,"wrong release-retention entry")
    temp=directory(Path(os.environ["RUNNER_TEMP"]).resolve(strict=True))
    work=directory(Path(args[0]))
    need(work==temp/"mayos-w2k-qa","wrong owned test work")
    verified=directory(work/"verified");records=directory(work/"records")
    build_raw=locked_read(records/"build.json",64*1024)
    accept_raw=locked_read(verified/"acceptance.json",64*1024)
    build,accepted=j(build_raw),j(accept_raw);cap=validate(build,accepted)
    need({p.name for p in verified.iterdir()}=={n+".png" for n in NAMES}|{"acceptance.json"},"unexpected independent witness output")
    for name,v in cap.items():
        need(digest(verified/(name+".png"),12*1024*1024)[0]==v["sha256"],"accepted frame changed")
    iso=work/"MayOS-W2K-QA.iso";root=work/"native-root.img"
    size=build["iso_size"];expected=accepted["iso_sha256"]
    need(digest(iso,LIMIT,1,True)==(expected,size),"tested sealed ISO bytes changed")
    lic=inventory(root,work,accepted["root_sha256"])
    host_raw=locked_read(records/"host-static-provenance.json",64000)
    host=j(host_raw)
    verify=runpy.run_path(str(Path(__file__).with_name("host-static-proof.py")))
    lock=verify["locked"](Path(__file__).with_name("host-static-pins.json"))
    verify["validate_public"](host,lock,expected,size,accepted["sdk_sha256"])
    final=work/"r2-release-candidate";out=work/"r2-stage-private"
    need(all(not p.exists() and not p.is_symlink() for p in (out,final)),"staging already exists")
    check=(expected+"  "+ISO+"\n").encode("ascii")
    receipt={"schema":1,"kind":"R2-fresh-install-preview-candidate","release_not_published":True,
      "internal_version":"0.5.4","proposed_tag":TAG,"source_tree":TREE,"source_lock_sha256":LOCK,
      "accepted_qa22_commit":QA22,"candidate_activation_commit":oid,"github_run_id":run,"run_attempt":1,
      "iso_filename":ISO,"iso_size_bytes":size,"iso_sha256":expected,"root_sha256":accepted["root_sha256"],
      "sdk_sha256":accepted["sdk_sha256"],"full_native_witness_sha256":hashlib.sha256(accept_raw).hexdigest(),
      "build_receipt_sha256":hashlib.sha256(build_raw).hexdigest(),"original_1080p_frames_independently_verified":17,
      "both_clean_shutdowns":True,"native_phases":2,"isolated_offline":True,"stock_install_sealed":True,
      "oobe_steps":list(OOBE),"virtual_disk_bytes":34359738368,"guest_ram_mib":3072,"guest_cpu_count":2,
      "factory_wallpaper_only":True,"release_scope":"Linux64 ESD x86_64 fresh install; no HP5, anime artwork, online update or physical hardware claim",
      "artifact_size_limits":{"iso_bytes":LIMIT,"payload_bytes":PAYLOAD_LIMIT,"archive_bytes":ARCHIVE_LIMIT},
      "public_source_coordinates":lic,"host_static_provenance":host,"host_static_provenance_sha256":hashlib.sha256(host_raw).hexdigest()}
    data=(json.dumps(receipt,sort_keys=True,separators=(",",":"),ensure_ascii=True)+"\n").encode("ascii")
    need(len(data)<=512000 and size+len(check)+len(data)<=PAYLOAD_LIMIT,"oversized candidate payload")
    out.mkdir(mode=0o700)
    copy_exact(iso,out/ISO,expected,size)
    for n,b in ((ISO+".sha256",check),("release-candidate.json",data)):
        with (out/n).open("xb") as f:f.write(b);f.flush();os.fsync(f.fileno())
        (out/n).chmod(0o400)
    need({p.name for p in out.iterdir()}=={ISO,ISO+".sha256","release-candidate.json"} and
         sum(p.stat().st_size for p in out.iterdir())<=PAYLOAD_LIMIT and
         digest(out/ISO,LIMIT,1,True)==(expected,size) and
         locked_read(out/(ISO+".sha256"),512)==check and locked_read(out/"release-candidate.json",512000)==data,"wrong final three-file stage")
    need(not final.exists() and not final.is_symlink(),"candidate path appeared")
    out.rename(final)
    print("R2 independently accepted ISO staged for bounded 24-hour transfer; not published.")

if __name__=="__main__":
    try:main(sys.argv[1:])
    except Exception:
        print("R2 retention rejected; no valid candidate artifact.",file=sys.stderr);sys.exit(2)
