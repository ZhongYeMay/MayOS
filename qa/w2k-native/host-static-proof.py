"""R2: independently authenticate host static inputs and the embedded decoder; never run a VM."""
import gzip,hashlib,io,json,lzma,os,re,runpy,shutil,stat,subprocess as sp,sys,tarfile,urllib.parse,urllib.request
from pathlib import Path
PIN_SHA="af821b4f887eb6c293de34556e9e8f4025c2c808fdc6b2dce3799fef8c4f646a"
TREE="496f5ed7c29b0a8de85a08ffea74a729d87e1b6c"
SOURCE="1aedebc69363316328758796ab827986201cf5880abf1f77f476b3b9bcd46ca3"
BRANCH="ci/mayos-w2k-r2-provenance-candidate"
FPR="F6ECB3762474EDA9D21B7022871920D1991BC93C"
LIMIT=471859200
RECIPE_SHA="d149b49e78a270c49ba439619cb72fb3ddf5f37e1524b8c68698f53a3b0e135d"
ENV={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS","GITHUB_REF":"refs/heads/"+BRANCH,
     "GITHUB_EVENT_NAME":"push","GITHUB_RUN_ATTEMPT":"1","RUNNER_ENVIRONMENT":"github-hosted","RUNNER_OS":"Linux",
     "RUNNER_ARCH":"X64","MAYOS_QA_BOTH_PHASES":"approved","MAYOS_PUBLIC_QA_NO_EASTER_ART":"1",
     "MAYOS_QA_SOURCE_LOCK_SHA256":SOURCE,"MAYOS_STATIC_PROVENANCE":"approved"}
STATIC=("libc.a","libc_nonshared.a","libpthread.a","libdl.a","libgcc.a","libgcc_eh.a","crt1.o","crti.o","crtn.o","crtbeginT.o","crtend.o")
PROOF_DEBS={"gcc-13-x86-64-linux-gnu","cpp-13-x86-64-linux-gnu","libc6-dev","libgcc-13-dev","binutils-x86-64-linux-gnu"}
SOURCE_C_SHA="b23679c835ab020447026ef1b5292dc3efb43ef871212bca13c5737155df1c0d"
MAP_SCRIPT_SHA="cb55aead8e4d3b5de4f6bb7a7b27bff0f26df55c9bfd48209e1e47a88c458338"
GCCDIR="/usr/lib/gcc/x86_64-linux-gnu/13/"
LIBC="/usr/lib/x86_64-linux-gnu/"
LIBEXEC="/usr/libexec/gcc/x86_64-linux-gnu/13/"
MEMBER={"gcc":("/usr/bin/x86_64-linux-gnu-gcc-13","gcc-13-x86-64-linux-gnu"),
        "cc1":(LIBEXEC+"cc1","cpp-13-x86-64-linux-gnu"),
        "collect2":(LIBEXEC+"collect2","gcc-13-x86-64-linux-gnu"),
        "as":("/usr/bin/x86_64-linux-gnu-as","binutils-x86-64-linux-gnu"),
        "ld":("/usr/bin/x86_64-linux-gnu-ld.bfd","binutils-x86-64-linux-gnu")}
for n in STATIC:
    MEMBER[n]=(GCCDIR+n,"libgcc-13-dev") if n in ("libgcc.a","libgcc_eh.a","crtbeginT.o","crtend.o") else (LIBC+n,"libc6-dev")
SDK_REQUIRED=("wimlib/.libs/libwim.a","sysroot/lib/x86_64-linux-gnu/libfuse3.a","sysroot/lib/x86_64-linux-gnu/libmd.a")

def need(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def digest(p,cap=512*1024*1024):
    st=p.lstat();need(stat.S_ISREG(st.st_mode) and 0<st.st_size<=cap,"bad regular file")
    return {"bytes":st.st_size,"sha256":sha(p)}
def jsonread(p,cap=2_000_000):
    need(p.is_file() and not p.is_symlink() and p.stat().st_size<=cap,"bad metadata")
    def pairs(x):
        d={}
        for k,v in x:
            need(k not in d,"duplicate JSON");d[k]=v
        return d
    return json.loads(p.read_bytes(),object_pairs_hook=pairs)
def locked(path):
    need(sha(path)==PIN_SHA,"unreviewed host pin bytes")
    d=jsonread(path,32000)
    need(d["schema"]==1 and d["product_source_tree"]==TREE and d["product_source_lock"]==SOURCE and
         d["snapshot"]=="https://snapshot.ubuntu.com/ubuntu/20261229T200000Z" and d["archive_signer_fingerprint"]==FPR and
         len(d["binary_packages"])==12 and len(d["source_packages"])==3,"wrong host lock")
    proof_rows=[r for r in d["binary_packages"] if r["archive_member_verification"]]
    need({r["package"] for r in proof_rows}==PROOF_DEBS and len(proof_rows)==5 and
         sum(r["bytes"] for r in proof_rows)==d["verified_package_download_cap_bytes"]==39077784,"unreviewed archive proof set")
    return d
def records(text):
    for block in text.split("\n\n"):
        if not block.strip():continue
        d={};key=None
        for l in block.splitlines():
            if l.startswith((" ","\t")):
                if key:d[key]+="\n"+l.strip()
            else:
                k,s,v=l.partition(":");need(s and k not in d,"bad package metadata");d[k]=v.strip();key=k
        yield d
def src_pair(x):
    n=x["Package"];v=x["Version"]
    m=re.fullmatch(r"([a-z0-9+.-]+)(?: \(([^)]+)\))?",x.get("Source",n))
    need(m is not None,"bad source coordinate");return m[1],m[2] or v
def verify_index_bytes(lock,binary,sources):
    for path,b in (("main/binary-amd64/Packages.xz",binary),("main/source/Sources.xz",sources)):
        x=lock["indices"][path];need(len(b)==x["bytes"] and hashlib.sha256(b).hexdigest()==x["sha256"],"index SHA changed")
    wanted={x["package"]:x for x in lock["binary_packages"]};seen=set()
    for r in records(lzma.decompress(binary,memlimit=512*1024*1024).decode("utf-8","strict")):
        n=r.get("Package")
        if n not in wanted:continue
        w=wanted[n]
        need(n not in seen and (r["Version"],r["Architecture"],*src_pair(r),r["Filename"],int(r["Size"]),r["SHA256"])==
             (w["version"],w["architecture"],w["source_package"],w["source_version"],w["filename"],w["bytes"],w["sha256"]),"binary signed row differs")
        seen.add(n)
    need(seen==set(wanted),"missing signed binary row")
    target={(r["package"],r["version"]):r for r in lock["source_packages"]};seen=set()
    for x in records(lzma.decompress(sources,memlimit=512*1024*1024).decode("utf-8","strict")):
        k=x.get("Package"),x.get("Version")
        if k not in target:continue
        w=target[k];files=[]
        for l in x["Checksums-Sha256"].splitlines():
            if not l.strip():continue
            h,n,f=l.split();files.append({"name":f,"bytes":int(n),"sha256":h})
        need(k not in seen and x["Directory"]==w["directory"] and files==w["files"],"source signed row differs")
        seen.add(k)
    need(seen==set(target),"missing corresponding signed source")
def fetch(url,out,expected,cap):
    u=urllib.parse.urlparse(url)
    need(u.scheme=="https" and u.hostname=="snapshot.ubuntu.com" and u.path.startswith("/ubuntu/20261229T200000Z/"),"unapproved snapshot URL")
    need(0<expected["bytes"]<=cap,"download cap")
    req=urllib.request.Request(url,headers={"Accept-Encoding":"identity","User-Agent":"MayOS-review-provenance/1"})
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args):return None
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=60) as r,out.open("xb") as f:
        need(r.geturl()==url,"unexpected URL redirect")
        count=0
        while b:=r.read(1024*1024):
            count+=len(b);need(count<=expected["bytes"],"download exceeds pin");f.write(b)
    need(digest(out,cap)==expected,"signed input bytes mismatch")
def authenticate_snapshot(lock,work):
    base=lock["snapshot"]+"/dists/"+lock["suite"]
    sig=work/"InRelease";release=work/"Release"
    fetch(base+"/InRelease",sig,{"bytes":lock["inrelease_bytes"],"sha256":lock["inrelease_sha256"]},2_000_000)
    proc=sp.run(["/usr/bin/gpgv","--keyring","/usr/share/keyrings/ubuntu-archive-keyring.gpg","--status-fd","1","--output",str(release),str(sig)],stdout=sp.PIPE,stderr=sp.DEVNULL,check=True)
    statuses=proc.stdout.decode("ascii","strict").splitlines()
    valid=[s.split() for s in statuses if s.startswith("[GNUPG:] VALIDSIG ")]
    need(valid and all(FPR in (s[2],s[-1]) for s in valid) and not any(re.search(r"\] (BADSIG|ERRSIG|REVKEYSIG|EXPKEYSIG|NO_PUBKEY)\b",s) for s in statuses),"snapshot signature not verified")
    f=next(records(release.read_text()))
    need(f["Origin"]=="Ubuntu" and f["Suite"]==lock["suite"] and f["Codename"]=="noble" and f["Date"]==lock["release_date"],"wrong signed snapshot identity")
    out={}
    for path,v in lock["indices"].items():
        l=[s.split() for s in f["SHA256"].splitlines() if s.split() and s.split()[-1]==path]
        need(l==[[v["sha256"],str(v["bytes"]),path]],"index not authenticated by signed release")
        out[path]=work/path.rsplit("/",1)[1];fetch(base+"/"+path,out[path],v,30_000_000)
    verify_index_bytes(lock,out["main/binary-amd64/Packages.xz"].read_bytes(),out["main/source/Sources.xz"].read_bytes())
def pkg_members(deb,package,cap=256*1024*1024):
    # No package installation or extraction: stream regular members only.
    out={};total=0
    with sp.Popen(["/usr/bin/dpkg-deb","--fsys-tarfile",str(deb)],stdout=sp.PIPE,stderr=sp.DEVNULL) as p:
        with tarfile.open(fileobj=p.stdout,mode="r|*") as t:
            for m in t:
                if not m.isfile():continue
                name=m.name.removeprefix("./")
                need(name and not name.startswith("/") and all(v not in ("",".","..") for v in name.split("/")) and "/"+name not in out,"bad package member")
                total+=m.size;need(total<=cap and 0<=m.size<=cap,"package expansion cap")
                f=t.extractfile(m);h=hashlib.file_digest(f,"sha256").hexdigest()
                out["/"+name]={"package":package,"bytes":m.size,"sha256":h}
        tail=p.stdout.read(65537)
        need(len(tail)<=65536 and not any(tail) and p.wait(timeout=30)==0,"package stream failed")
    return out
def prove_member(name,path,catalog):
    p=path.resolve(strict=True);s=str(p)
    need(name in MEMBER and s==MEMBER[name][0] and s in catalog and catalog[s]["package"]==MEMBER[name][1],
         "actual tool or static input not owned at exact reviewed Ubuntu path")
    v=catalog[s];f=digest(p)
    need(f=={k:v[k] for k in ("bytes","sha256")},"installed host bytes do not match authenticated package")
    return {"path":s,**v}
def resolve_tool(value,env):
    p=Path(value)
    if not p.is_absolute():
        q=shutil.which(value,path=env["PATH"]);need(q,"missing tool");p=Path(q)
    return p.resolve(strict=True)
def auth(work):
    need(all(os.environ.get(k)==v for k,v in ENV.items()) and os.getuid()!=0,"not the reviewed disposable provenance run")
    temp=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True);work=Path(work)
    need(work==temp/"mayos-w2k-qa" and work.resolve(strict=True)==work and work.stat().st_uid==os.getuid(),"wrong owned work")
    repo=Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    return work,repo
def pre(lock,work):
    d=work/"host-static-provenance";need(not d.exists() and not d.is_symlink(),"preflight already exists");d.mkdir(mode=0o700)
    authenticate_snapshot(lock,d)
    catalog={};tot=0
    for row in lock["binary_packages"]:
        actual=sp.check_output(["/usr/bin/dpkg-query","-W","--showformat=${Status}\t${Version}\t${Architecture}",row["package"]+":"+row["architecture"]],text=True).split("\t")
        need(actual==["install ok installed",row["version"],row["architecture"]],"installed host package version drift")
        if not row["archive_member_verification"]:continue
        tot+=row["bytes"];need(tot<=lock["verified_package_download_cap_bytes"],"host proof package cap")
        f=d/(row["package"]+".deb")
        fetch(lock["snapshot"]+"/"+row["filename"],f,{"bytes":row["bytes"],"sha256":row["sha256"]},24_000_000)
        for k,v in pkg_members(f,row["package"]).items():
            need(k not in catalog,"multiple owners of host member");catalog[k]=v
        f.unlink()  # exclusively created proof .deb is not needed beyond authenticated member hashing
    need(tot==39077784,"not all five official packages checked")
    env={"PATH":os.defpath,"LC_ALL":"C","TZ":"UTC"}
    gcc=resolve_tool("gcc",env);result={"gcc":prove_member("gcc",gcc,catalog)}
    for x in ("cc1","collect2","as","ld"):
        value=sp.check_output([str(gcc),"-print-prog-name="+x],env=env,text=True).strip()
        result[x]=prove_member(x,resolve_tool(value,env),catalog)
    for x in STATIC:
        value=sp.check_output([str(gcc),"-print-file-name="+x],env=env,text=True).strip()
        need(value!=x and Path(value).is_absolute(),"static input unavailable")
        result[x]=prove_member(x,Path(value),catalog)
    with (d/"pre.json").open("x") as f:json.dump({"pin_sha256":PIN_SHA,"files":result},f,sort_keys=True)
    # Store only bounded exact evidence paths/digests for postflight; no raw catalogue in public output.
    print("Host runtime/toolchain installed members match exact signed package bytes; no ISO yet.")
def parse_loads(text,allowed,generated):
    need(len(text)<=16*1024*1024,"oversized linker map")
    loads=[]
    for line in text.splitlines():
        if line.startswith("LOAD "):
            v=line[5:].strip()
            need(v and Path(v).is_absolute() and "\0" not in v,"unknown linker input")
            p=str(Path(v).resolve(strict=True))
            need(p in allowed or p==generated,"unattributed linker LOAD")
            loads.append(p)
    need(loads and set(loads)==set(allowed)|{generated},"missing or extra linker input")
    # Archive member mentions must name a loaded, proven archive. No raw map export.
    for m in re.finditer(r"(?m)(/[^\s()]+\.a)\([^\n()]+\)",text):
        need(str(Path(m[1]).resolve(strict=True)) in set(loads),"unattributed archive member")
    return sorted(set(loads))
def decoder_from_initrd(initrd,out):
    need(initrd.stat().st_size<=64*1024*1024,"initrd cap")
    with gzip.open(initrd,"rb") as f:b=f.read(128*1024*1024+1)
    need(len(b)<=128*1024*1024,"initrd expansion cap")
    i=0;data=None;ended=False
    while i+110<=len(b):
        hdr=b[i:i+110];need(hdr[:6]==b"070701","not exact newc")
        v=[int(hdr[6+j*8:14+j*8],16) for j in range(13)]
        n=v[11];size=v[6];need(1<=n<=4096,"member name size")
        name=b[i+110:i+110+n];need(name.endswith(b"\0"),"unclosed member name")
        off=(i+110+n+3)&~3;end=off+size;need(end<=len(b),"short member")
        if name==b"bin/mayos-esd\0":
            need(v[1]==stat.S_IFREG|0o500 and v[2:6]==[0,0,1,0],"decoder not canonical root-owned executable")
            need(data is None and 0<size<=16*1024*1024,"unexpected decoder");data=b[off:end]
        if name==b"TRAILER!!!\0":
            need(size==0 and not any(b[(end+3)&~3:]),"trailing initrd payload")
            ended=True;break
        i=(end+3)&~3
    need(ended and data and data[:4]==b"\x7fELF","missing exact decoder")
    with out.open("xb") as f:f.write(data)
    out.chmod(0o400)
    return digest(out,16*1024*1024)
def post(lock,work,repo):
    d=work/"host-static-provenance";proof=jsonread(d/"pre.json")
    need(proof["pin_sha256"]==PIN_SHA and set(proof["files"])=={"gcc","cc1","collect2","as","ld",*STATIC},"missing preflight")
    for v in proof["files"].values():
        need(digest(Path(v["path"]))=={k:v[k] for k in ("bytes","sha256")},"host file changed during build")
    build=jsonread(work/"records"/"build.json");acc=jsonread(work/"verified"/"acceptance.json")
    need(build["source_tree"]==acc["source_tree"]==TREE and build["source_lock_sha256"]==acc["source_lock_sha256"]==SOURCE and
         build["iso_sha256"]==acc["iso_sha256"] and acc["clean_shutdown_both"] is True and acc["iso_not_published"] is True,"no exact full QA witness")
    iso=work/"MayOS-W2K-QA.iso";before=digest(iso,LIMIT);need(before=={"bytes":build["iso_size"],"sha256":build["iso_sha256"]},"sealed ISO mismatch")
    need(not iso.stat().st_mode&0o222 and shutil.disk_usage(work).free>=1_000_000_000,"insufficient isolated relink space")
    relink=d/"relink";relink.mkdir(mode=0o700)
    for med,out in (("/install.esd",relink/"install.esd"),("/boot/mayos-installer-initrd",relink/"initrd")):
        sp.run(["/usr/bin/xorriso","-no_rc","-osirrox","on","-indev",str(iso),"-extract",med,str(out)],stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True)
    actual=relink/"decoder-original";actual_v=decoder_from_initrd(relink/"initrd",actual)
    script=repo/"source/scripts/linux_installed_esd.py";recipe=repo/"source/linux/installed/esd/compile.sh"
    need(sha(recipe)==RECIPE_SHA and sha(script)==MAP_SCRIPT_SHA,"reviewed decoder recipe or ESD map generator changed")
    # Run only the already reviewed source-derived map builder and authenticated wimlib.
    esd=runpy.run_path(str(script));sdk=(work/"sdk").resolve(strict=True)
    sdk_manifest=sdk/"manifest.sha256";need(sha(sdk_manifest)==build["sdk_sha256"]==acc["sdk_sha256"],"wrong sealed SDK manifest")
    esd["sdk_preflight"](sdk,build["sdk_sha256"],recipe.parent)
    esd["verify_wimlib"](sdk)
    sdk_rows={n: h for line in sdk_manifest.read_text().splitlines() for h,n in [line.split("  ",1)]}
    sdk_proof={}
    for n in (*SDK_REQUIRED,"wimlib-imagex"):
        p=sdk/n;v=digest(p);need(sdk_rows[n]==v["sha256"],"SDK input changed");sdk_proof[n]=v
    env=esd["sdk_environment"](sdk)
    esd_sha=esd["build_map"](relink/"install.esd",relink/"esd-map.h",sdk/"wimlib-imagex",env)
    source=repo/"source/linux/installed/esd/esd-root.c";out=relink/"mayos-esd";mapfile=relink/"link.map"
    need(sha(source)==SOURCE_C_SHA,"decoder source not locked")
    # EXACT reviewed compile.sh flags, plus save-temps/map only. Byte identity is mandatory.
    gcc=proof["files"]["gcc"]["path"];argv=[gcc,"-static","-Os","-ffunction-sections","-fdata-sections","-fstack-protector-strong",
        "-D_FORTIFY_SOURCE=2","-Wall","-Wextra","-Werror","-Wl,--gc-sections,-z,noexecstack","-s",
        "-I"+str(relink),"-I"+str(sdk/"wimlib/include"),"-I"+str(sdk/"sysroot/include"),str(source),
        str(sdk/SDK_REQUIRED[0]),"-L"+str(sdk/"sysroot/lib/x86_64-linux-gnu"),"-lfuse3","-lmd","-lpthread","-ldl",
        "-save-temps=obj","-Wl,-Map,"+str(mapfile),"-o",str(out)]
    sp.run(argv,env=env,cwd=relink,stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True)
    verified=esd["static_amd64"](out)
    need(digest(out,16*1024*1024)==actual_v and verified==actual.read_bytes(),
         "instrumented relink is not byte-identical to embedded static x86-64 decoder")
    objs=list(relink.glob("*.o"));need(len(objs)==1,"unexpected decoder object count");obj=objs[0].resolve()
    # libc_nonshared.a may be queried but not linked under -static. Require every actual file be proven;
    # determine used subset from map rather than requiring unused optional archive.
    host_allowed={v["path"] for n,v in proof["files"].items() if n in STATIC}
    sdk_allowed={str((sdk/n).resolve()) for n in SDK_REQUIRED}
    txt=mapfile.read_text();observed=set()
    for line in txt.splitlines():
        if line.startswith("LOAD "):
            v=line[5:].strip();need(Path(v).is_absolute(),"bad LOAD");observed.add(str(Path(v).resolve(strict=True)))
    required={proof["files"][n]["path"] for n in STATIC if n!="libc_nonshared.a"}|sdk_allowed|{str(obj)}
    need(required<=observed<=host_allowed|sdk_allowed|{str(obj)},"wrong link input closure")
    used=parse_loads(txt,observed-{str(obj)},str(obj))
    need(digest(iso,LIMIT)==before,"tested ISO changed during postflight")
    for v in proof["files"].values():need(digest(Path(v["path"]))=={k:v[k] for k in ("bytes","sha256")},"host file changed during relink")
    for n,v in sdk_proof.items():need(digest(sdk/n)==v,"SDK file changed during relink")
    host_linked=[v for n,v in proof["files"].items() if v["path"] in used and n in STATIC]
    receipt={"schema":1,"map_generator_sha256":MAP_SCRIPT_SHA,"esd_map_header":digest(relink/"esd-map.h",256000),"host_pin_sha256":PIN_SHA,"source_tree":TREE,"source_lock_sha256":SOURCE,"iso_sha256":before["sha256"],
       "iso_bytes":before["bytes"],"sdk_sha256":build["sdk_sha256"],"esd_sha256":esd_sha,"embedded_decoder":actual_v,
       "independent_relink_byte_identical":True,"link_map_sha256":sha(mapfile),"decoder_object":digest(obj,16*1024*1024),
       "decoder_source_sha256":sha(source),"decoder_recipe_sha256":sha(recipe),"authenticated_host_toolchain":proof["files"],
       "actual_host_link_inputs":host_linked,"actual_sdk_link_inputs":{n:sdk_proof[n] for n in SDK_REQUIRED},
       "signed_binary_source_coordinates":lock["binary_packages"],"corresponding_source_indices":lock["indices"],
       "source_snapshot":lock["snapshot"],"signed_source_package_coordinates":lock["source_packages"],"signer":FPR,
       "no_raw_map_export":True,"no_package_source_archives_retained":True}
    validate_public(receipt,lock,before["sha256"],before["bytes"],build["sdk_sha256"])
    data=(json.dumps(receipt,sort_keys=True,separators=(",",":"))+"\n").encode()
    need(len(data)<=64000,"bounded provenance receipt cap")
    with (work/"records"/"host-static-provenance.json").open("xb") as f:f.write(data)
    print("Authenticated exact host runtime archive inputs and byte-identical embedded-decoder relink PASS.")
def validate_public(h,lock,iso,size,sdk):
    # A hard, exact output schema: no workspace paths, optional debug messages or surprise fields.
    fixed={"schema":1,"host_pin_sha256":PIN_SHA,"source_tree":TREE,"source_lock_sha256":SOURCE,
           "iso_sha256":iso,"iso_bytes":size,"sdk_sha256":sdk,"independent_relink_byte_identical":True,
           "decoder_source_sha256":SOURCE_C_SHA,"decoder_recipe_sha256":RECIPE_SHA,"map_generator_sha256":MAP_SCRIPT_SHA,
           "signed_binary_source_coordinates":lock["binary_packages"],"corresponding_source_indices":lock["indices"],
           "source_snapshot":lock["snapshot"],"signed_source_package_coordinates":lock["source_packages"],"signer":FPR,
           "no_raw_map_export":True,"no_package_source_archives_retained":True}
    rest={"esd_sha256","embedded_decoder","decoder_object","link_map_sha256","esd_map_header",
          "authenticated_host_toolchain","actual_host_link_inputs","actual_sdk_link_inputs"}
    need(type(h) is dict and set(h)==set(fixed)|rest and all(h[k]==v and type(h[k]) is type(v) for k,v in fixed.items()),
         "noncanonical public provenance fields")
    def hex64(v):return type(v) is str and re.fullmatch("[0-9a-f]{64}",v) is not None
    def measure(v,cap):
        return type(v) is dict and set(v)=={"bytes","sha256"} and type(v["bytes"]) is int and 0<v["bytes"]<=cap and hex64(v["sha256"])
    need(hex64(h["link_map_sha256"]) and hex64(h["esd_sha256"]) and
         measure(h["embedded_decoder"],2*1024*1024) and measure(h["decoder_object"],16*1024*1024) and
         measure(h["esd_map_header"],256000),"invalid public provenance measurements")
    inputs=h["authenticated_host_toolchain"]
    need(type(inputs) is dict and set(inputs)==set(MEMBER),"incomplete host tools")
    for n,(path,package) in MEMBER.items():
        v=inputs[n]
        need(type(v) is dict and set(v)=={"path","package","bytes","sha256"} and v["path"]==path and v["package"]==package and
             measure({k:v[k] for k in ("bytes","sha256")},256*1024*1024),"unexpected host member identity")
    actual=h["actual_host_link_inputs"]
    need(type(actual) is list and len(actual) in (len(STATIC)-1,len(STATIC)) and
         all(type(v) is dict and v in [inputs[n] for n in STATIC] for v in actual),"unknown linked host member")
    names={v["path"] for v in actual}
    required={inputs[n]["path"] for n in STATIC if n!="libc_nonshared.a"}
    need(len(names)==len(actual) and required<=names,"missing required linked host member")
    sdk_files=h["actual_sdk_link_inputs"];need(type(sdk_files) is dict and set(sdk_files)==set(SDK_REQUIRED) and
        all(measure(v,256*1024*1024) for v in sdk_files.values()),"unexpected SDK member")
def main(args):
    need(len(args)>=2,"usage: host-static-proof.py [--pins|--pre|--post] PIN_FILE [WORK]")
    action=args[0];lock=locked(Path(args[1]))
    if action=="--pins" and len(args)==2:
        for x in lock["binary_packages"]:print(x["package"]+"="+x["version"])
        return
    need(action in ("--pre","--post") and len(args)==3,"wrong entry")
    work,repo=auth(args[2])
    if action=="--pre":pre(lock,work)
    else:post(lock,work,repo)
if __name__=="__main__":
    try:main(sys.argv[1:])
    except Exception:
        print("Host static provenance rejected; no release acceptance.",file=sys.stderr);sys.exit(2)
