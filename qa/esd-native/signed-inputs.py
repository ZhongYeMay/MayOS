#!/usr/bin/env python3
"""D85: authenticate all pinned Debian archive signatures; never install a package."""
import datetime as dt
import email.utils
import hashlib
import io
import tarfile
import json
import lzma
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

MAIN = "https://deb.debian.org/debian/"
SEC = "https://security.debian.org/debian-security/"
KEY_BASE = "https://ftp-master.debian.org/keys/"
KEYS = (
    ("archive-key-13.asc", "8dbd0029697f8c9b009eeb9a153c6536b62ca031fa0a5b4cec74e8d718fccef6"),
    ("release-13.asc", "abced156a22aa8683b228299ac35c1ea51515eef900cec0e562f56716dfe3915"),
    ("archive-key-13-security.asc", "be1a7981908ab9010352131fcbf101a9556f6a61db76a19a1c146d31ef2d72d8"),
    # Debian's old/current archive cross-signatures, not an alternative trust path.
    # Exact installed Debian 13 key packets; both old primary keys certify the
    # already pinned Debian 13 automatic and security certificates.
    ("archive-key-12.asc", "59dbde1397f8edc4e4aa24829ba36f9583ea5b4480091c34b89dad9e56360a19"),
    ("archive-key-12-security.asc", "8bdddebd345030721f22d0f6a7291a4791a2183621bd444cc6a683d7ade73a6e"),
)
# Full signing key fingerprint and primary key fingerprint. Require every
# expected signature, not merely one good signature or a matching key ID.
SIGNERS = {
    "trixie": {
        ("4CB50190207B4758A3F73A796ED0E7B82643E131","B8B80B5B623EAB6AD8775C45B7C5D7D6350947F8"),
        ("B8E5F13176D2A7A75220028078DBA3BC47EF2265","04B54C3CDCA79751B16BC6B5225629DF75B188BD"),
        ("41587F7DB8C774BCCF131416762F67A0B2C39DE4","41587F7DB8C774BCCF131416762F67A0B2C39DE4"),
    },
    "trixie-security": {
        ("B0CAB9266E8C3929798B3EEEBDE6D2B9216EC7A8","05AB90340C0C5E797F44A8C8254CF3B5AEC0A8F0"),
        ("89C87ACEA5DD6B8E6A7068808E9F831205B4BA95","5E04A1E3223A19A20706E20F9904613D4CCE68C6"),
    },
}
# Exact independently verified deb controls and full-file pins from D74/D76/D81.
PINS = {
    "libfuse3-dev": ("trixie","3.17.2-3","amd64",154964,"ed2a1a9ce9cea889aa29cd5dd2124d0f31c8a9e7b1b9578615a5b1ff316e6d54"),
    "libmd-dev": ("trixie","1.1.0-2+b1","amd64",55328,"94904db4c531e3a7ec42a1ad0be8a2a9a2b6d2ac8c4e3b1c1d24853ea0be49c8"),
    "libwim-dev": ("trixie","1.14.4-1.1+b3","amd64",253924,"679a71f6baa217355a1fb3ec018b995b24b0b18c615c12588eaeb665597caffa"),
    "mmdebstrap": ("trixie","1.5.7-1+deb13u1","all",134004,"df731ee92b0ad40f9618b8b1c98c2e90635224f6b21c0905dab65ca099c8fe14"),
    "fastfetch": ("trixie","2.40.4+dfsg-1","amd64",542872,"bcb27d235d2a44b18a44345b5667d382d945891fd3d1b53b1d8bc4e003c32f44"),
    "linux-image-6.12.122+deb13-amd64": ("trixie-security","6.12.122-1","amd64",108794644,"0a8bcdd2e6177a15a3226a1e0e51b9b2d1d7b8f7a4c803fbcf934534f94350f1"),
}
# D100: independently authenticated actual local graphical-session inputs.
SEAT_PINS = {
    "libduktape207": ("trixie","2.7.0-2+b2","amd64",134688,"2d92606f49cf79e23fb4ea67ab7702d52e016a671d32edc51482c4f1e3bade7c"),
    "libpam-modules": ("trixie","1.7.0-5","amd64",178696,"9679ade117f8775ac0471f48a92652ab8e8dcda4e2ff06de75158cded9cfd83c"),
    "libpam-systemd": ("trixie","257.13-1~deb13u1","amd64",297256,"fcf4ee7d09e14ac9e52d8a9adb8f609ba06cc6a3ecbccc205e2c9a1ba1c39d16"),
    "libpolkit-agent-1-0": ("trixie","126-2","amd64",26380,"51e009b34beaf895f87c22a1579f4a46157381342af8f5f5090944d8de0026b5"),
    "libpolkit-gobject-1-0": ("trixie","126-2","amd64",47960,"7f8dd1d863614ab3842906985355c74a7738437c723b7b3736e8db33c3586702"),
    "polkitd": ("trixie","126-2","amd64",122468,"d5a9482759b4f7379eb0d83f7afb49b315165adcfd38ebb00512bb27b7cc5d74"),
    "sgml-base": ("trixie","1.31+nmu1","all",10868,"a355b832d9f0f4dc9eca1a661080db5dc118e6c435f107a5c4dd201d7af59ba8"),
    "systemd": ("trixie","257.13-1~deb13u1","amd64",3093632,"ee81302a1d5b7434762b6e784a572854d4b6cf6235e33e2d104ad4e1cae71ab4"),
    "util-linux": ("trixie","2.41.5-0+deb13u1","amd64",1242392,"7d5b1176cc3d8cc6b290b3ec17af458f362d9200845f30da22057a8198744430"),
    "xml-core": ("trixie","0.19","all",20088,"079ec5e10b1c49aa23a6c53ae8e55e33aec121d1c87a131d2172bdabc3f4030e"),
}
SEAT_MEMBERS = (
    ("libpam-modules","/usr/lib/x86_64-linux-gnu/security/pam_succeed_if.so","782ce3b83b452e8e2f7a234846322e13a4c43c986e2ebf5d6f2023bb3fe1e53e"),
    ("libpam-systemd","/usr/lib/x86_64-linux-gnu/security/pam_systemd.so","83541e048607f357036ba87847f601e79b3bbcbfdb669a6b9b8f38c425070de4"),
    ("polkitd","/usr/lib/polkit-1/polkitd","1137d506d88e30d4ec0ac7a8ae709e10c53aa1ffed578bd9233ef44ba13c3fa9"),
    ("polkitd","/usr/share/dbus-1/system-services/org.freedesktop.PolicyKit1.service","baed12288339ed4b1df90f017beb8af07b56eba1b2edc4a60914880c13617af1"),
    ("systemd","/usr/lib/systemd/systemd-logind","875334a3af73aee39325251c97de2db61665eb1e9099fbf954363a15581536ca"),
    ("systemd","/usr/share/polkit-1/actions/org.freedesktop.login1.policy","b2c416657bac00b38e66d37a3c4a541bdd0000d06aabe0a5f6e94580ea4c7807"),
    ("util-linux","/usr/sbin/runuser","ea71a94cb0097f3e1d5ce2fa8fb775bf1bd1ddd74960fad3ee22d7d8d1ef4488"),
)
PINS.update(SEAT_PINS)
WIM_ORIG = "wimlib_1.14.4.orig.tar.gz"
WIM_SHA = "3633db2b6c8b255eb86d3bf3df3059796bd1f08e50b8c9728c7eb66662e51300"
FAST_DEPS = {"fastfetch","libyyjson0","libc6","libgcc-s1","gcc-14-base"}
HEX = re.compile(r"[0-9a-f]{64}")
PART = re.compile(r"[A-Za-z0-9_.+~-]+")
REL = re.compile(r"[A-Za-z0-9_.+~-]+(?:/[A-Za-z0-9_.+~-]+)*")
RELDEP = re.compile(r"([a-z0-9][a-z0-9+.-]*)(?::(?:any|native|amd64))?(?:\s*\((<<|<=|=|>=|>>)\s+([^\s()]+)\))?")

def require(ok, why):
    if not ok:
        raise ValueError(why)

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def relative(value):
    require(REL.fullmatch(value or "") and not {"..","."}.intersection(value.split("/")), "unsafe signed index path")
    return value

def read_deb822(lines):
    row = {}
    current = None
    for line in lines:
        line = line.rstrip("\r\n")
        if not line:
            if row:
                yield row
            row, current = {}, None
        elif line[:1] in (" ", "\t"):
            require(current is not None, "invalid index continuation")
            row[current] += "\n" + line[1:]
        else:
            current, sep, value = line.partition(":")
            require(sep and current not in row and re.fullmatch(r"[A-Za-z0-9-]+",current), "invalid index field")
            row[current] = value.lstrip()
    if row:
        yield row

def digest_entry(entry):
    fields = entry.split()
    require(len(fields)==3 and HEX.fullmatch(fields[0]) and fields[1].isdigit(), "invalid signed checksum row")
    return relative(fields[2]), int(fields[1]), fields[0]

def release_index(release, kind):
    key = "main/" + {"Sources":"source/Sources.xz","Packages":"binary-amd64/Packages.xz","Packages-all":"binary-all/Packages.xz"}[kind]
    hits = [digest_entry(l) for l in release["SHA256"].splitlines() if l.strip() and l.split()[-1]==key]
    require(len(hits)==1 and 0 < hits[0][1] < 32_000_000, "no unique bounded signed index")
    return hits[0]

def package_pin(rows, name, version=None, arch=None, pin=None):
    hits = [r for r in rows if r.get("Package")==name and
            (version is None or r.get("Version")==version) and
            (arch is None or r.get("Architecture")==arch)]
    require(len(hits)==1, "missing/ambiguous signed package " + name)
    r=hits[0]
    path=relative(r.get("Filename",""))
    require(path.startswith("pool/") and path.endswith(".deb") and HEX.fullmatch(r.get("SHA256",""))
            and r.get("Size","").isdigit(), "malformed signed binary stanza for " + name)
    size=int(r["Size"])
    require(0 < size < 180_000_000, "oversized pinned package")
    if pin:
        require((size,r["SHA256"])==pin, "independent package pin mismatch: " + name)
    return {x:r[x] for x in ("Package","Version","Architecture","Filename","SHA256","Size")}

def source_pin(rows):
    hits = [r for r in rows if r.get("Package")=="wimlib" and r.get("Version")=="1.14.4-1.1"]
    require(len(hits)==1 and relative(hits[0]["Directory"])=="pool/main/w/wimlib", "unknown signed wimlib source")
    items=[digest_entry(l) for l in hits[0]["Checksums-Sha256"].splitlines()
           if l.strip() and l.split()[-1]==WIM_ORIG]
    require(len(items)==1 and items[0][2] == WIM_SHA and 0 < items[0][1] < 2_000_000,
            "D74 upstream wimlib pin mismatch")
    return hits[0]["Directory"]+"/"+items[0][0],items[0][1],items[0][2]

def fetch(url, path, cap, sha_prompt=None, count=None):
    require(any(url.startswith(host) for host in (MAIN,SEC,KEY_BASE)), "unapproved archive host")
    require(not path.exists() and not path.is_symlink(), "refusing a retry/overwrite")
    reply=subprocess.check_output(["curl","--proto","=https","--tlsv1.2","--globoff","--silent","--show-error",
                                   "--fail","--connect-timeout","20","--max-time","160",
                                   "--max-filesize",str(cap),"--output",str(path),
                                   "--write-out","%{http_code}","--",url],text=True)
    require(reply=="200" and stat.S_ISREG(path.lstat().st_mode) and 0<path.stat().st_size<=cap,
            "official input transfer rejected")
    require(count is None or path.stat().st_size==count,"official input length mismatch")
    require(sha_prompt is None or sha(path)==sha_prompt,"official input SHA mismatch")

def decoded_rows(path):
    with lzma.open(path,"rt",encoding="utf-8",errors="strict") as f:
        return list(read_deb822(f))

def verify_signer_status(status, codename):
    # gpgv's successful exit is a separate mandatory condition. In addition,
    # demand one GOODSIG and one VALIDSIG for each exact NEWSIG group.
    # Benign machine metadata is allowed; any other status (including expiry,
    # revocation, bad/unknown signature or future protocol changes) fails closed.
    metadata = {"KEY_CONSIDERED","SIG_ID","PLAINTEXT","PLAINTEXT_LENGTH",
                "TRUST_UNDEFINED","TRUST_FULLY","TRUST_ULTIMATE"}
    groups = []
    for line in status.splitlines():
        require(line.startswith("[GNUPG:] "), "unexpected gpgv status format")
        fields = line[len("[GNUPG:] "):].split()
        require(bool(fields), "empty gpgv status")
        tag = fields[0]
        if tag == "NEWSIG":
            groups.append([])
        elif tag in {"GOODSIG","VALIDSIG"}:
            require(bool(groups), "gpgv signature outside a group")
            groups[-1].append(fields)
        else:
            require(tag in metadata, "unexpected gpgv status: "+tag)
    expected = SIGNERS[codename]
    require(len(groups)==len(expected), "wrong number of Debian archive signatures")
    seen = set()
    for group in groups:
        require(len(group)==2 and group[0][0]=="GOODSIG" and len(group[0])>=2
                and group[1][0]=="VALIDSIG" and len(group[1])==11,
                "incomplete or ambiguous Debian archive signature")
        good,valid=group
        pair=(valid[1],valid[10])
        require(pair in expected and pair not in seen and good[1] in {valid[1],valid[1][-16:]}
                and valid[8] in {"8","9","10"} and valid[9]=="01",
                "unexpected, duplicate or unsupported Debian archive signer")
        seen.add(pair)
    require(seen==expected, "required Debian archive signer missing")
    return sorted(seen)

def official_index(directory, base, codename, keyring, need_source):
    d=directory/codename
    d.mkdir()
    fetch(base+"dists/"+codename+"/InRelease",d/"InRelease",1_000_000)
    status = subprocess.check_output(["gpgv","--homedir",str(directory/"gnupg"),
                                      "--keyring",str(keyring),"--status-fd","1",
                                      "--output",str(d/"Release"),str(d/"InRelease")],
                                     encoding="utf-8",errors="strict")
    signers=verify_signer_status(status,codename)
    print(codename+": verified every expected archive signature ("+str(len(signers))+")")
    release = list(read_deb822((d/"Release").read_text().splitlines()))
    require(len(release)==1 and release[0].get("Codename")==codename
            and release[0].get("Origin") in {"Debian","Debian-Security"}, "wrong signed suite")
    r=release[0]
    now=dt.datetime.now(dt.timezone.utc)
    require(email.utils.parsedate_to_datetime(r["Date"]) <= now + dt.timedelta(minutes=15), "future archive signature")
    if "Valid-Until" in r:
        require(email.utils.parsedate_to_datetime(r["Valid-Until"])>now,"expired signed archive")
    elif codename!="trixie":
        raise ValueError("missing security archive expiry")
    results={}
    info={"release_sha256":sha(d/"Release"),"signers":signers}
    for kind in ["Packages", "Packages-all", "Sources"] if need_source else ["Packages"]:
        rel,sz,ck=release_index(r,kind)
        index=d/(kind+".xz")
        fetch(base+"dists/"+codename+"/"+rel,index,sz,ck,sz)
        results[kind]=decoded_rows(index)
        info[kind]=ck
    return results,info

def controls(p, r):
    for k in ("Package","Version","Architecture"):
        val=subprocess.check_output(["dpkg-deb","--field",str(p),k],text=True).strip()
        require(val==r[k],"received deb control mismatch: " + r["Package"])

def prepare(work):
    work.mkdir(mode=0o700)
    gp=work/"gnupg"
    gp.mkdir(mode=0o700)
    keypaths={}
    for name,digest in KEYS:
        f=work/name
        key=work/(name+".gpg")
        fetch(KEY_BASE+name,f,32768)
        subprocess.run(["gpg","--batch","--no-options","--homedir",str(gp),"--dearmor",
                        "--output",str(key),str(f)],check=True)
        require(sha(key)==digest,"official Debian archive key packet has changed; no trust override")
        keypaths[name]=key
    # Bookworm keys only authenticate additional signatures on the exact
    # preflight suites with SIGNERS above. Keep the previously reviewed APT
    # authority unchanged: mmdebstrap receives only the original Trixie keys.
    rings = {
        "trixie-main.gpg": ("archive-key-13.asc","release-13.asc","archive-key-12.asc"),
        "trixie-security.gpg": ("archive-key-13-security.asc","archive-key-12-security.asc"),
        "trixie-all.gpg": ("archive-key-13.asc","release-13.asc","archive-key-13-security.asc"),
    }
    for path,names in rings.items():
        with (work/path).open("xb") as f:
            for name in names: f.write(keypaths[name].read_bytes())
    m,mi=official_index(work,MAIN,"trixie",work/"trixie-main.gpg",True)
    s,si=official_index(work,SEC,"trixie-security",work/"trixie-security.gpg",False)
    db={"trixie":m["Packages"],"trixie-security":s["Packages"]}
    actual={}
    for n,(suite,ver,arch,sz,ck) in PINS.items():
        r=package_pin(m["Packages-all"] if arch=="all" else db[suite],n,ver,arch,(sz,ck))
        actual[n]=dict(r,suite=suite)
        if n.startswith("linux-image-"):
            continue # Normal mmdebstrap later installs exactly the same authenticated kernel stanza.
        p=work/(n+".deb")
        fetch(MAIN+r["Filename"],p,sz,ck,sz)
        controls(p,r)
    src,sz,ck=source_pin(m["Sources"])
    fetch(MAIN+src,work/WIM_ORIG,sz,ck,sz)
    with (work/"signed-inputs.json").open("x") as f:
        json.dump({"trixie":mi,"trixie-security":si,"packages":actual,"wimlib_source_sha256":ck},f,sort_keys=True)
    print("Signed Debian binaries, verified archive keys, and exact official wimlib source gated.")

def version_compare(current, operation, wanted):
    cmp={"<<":"lt","<=":"le","=":"eq",">=":"ge",">>":"gt"}[operation]
    return subprocess.run(["dpkg","--compare-versions",current,cmp,wanted],check=False).returncode==0

def selected_closure(installed,compare=version_compare):
    done={}
    def visit(n):
        if n in done:return
        require(n in FAST_DEPS and n in installed,"unreviewed or missing Fastfetch dependency: "+n)
        r=installed[n]
        require(r.get("Architecture")=="amd64" and bool(r.get("Version")),"wrong Fastfetch closure architecture")
        done[n]=r
        for field in ["Pre-Depends","Depends"]:
            for rel in r.get(field,"").split(","):
                if not rel.strip():continue
                satisfied=[]
                for opt in rel.strip().split("|"):
                    p=RELDEP.fullmatch(opt.strip())
                    require(p is not None,"unreviewed dependency syntax")
                    name,op,min_v=p.groups()
                    if name in installed and (not op or compare(installed[name]["Version"],op,min_v)):
                        satisfied.append(name)
                require(len(satisfied)==1,"unsatisfied or ambiguous Fastfetch dependency")
                visit(satisfied[0])
    visit("fastfetch")
    require(set(done)==FAST_DEPS and done["fastfetch"]["Version"]==PINS["fastfetch"][1],
            "wrong exact Fastfetch closure")
    return done

def prove_root(work, status, executable):
    with status.open() as f:
        installed={r["Package"]:r for r in read_deb822(f) if r.get("Status")=="install ok installed" and r.get("Architecture")=="amd64"}
    closure=selected_closure(installed)
    with (work/"signed-inputs.json").open() as f:
        receipt=json.load(f)
    indexes=[]
    for suite in ["trixie","trixie-security"]:
        idx=work/suite/"Packages.xz"
        require(sha(idx)==receipt[suite]["Packages"],"authenticated package index changed")
        indexes.append((suite,decoded_rows(idx)))
    kernel=next(n for n in PINS if n.startswith("linux-image-"))
    os_kernel=installed.get(kernel)
    require(os_kernel and os_kernel["Version"]==PINS[kernel][1],"installed signed kernel ABI drift")
    outputs={}
    for n,r in dict(closure,**{kernel:os_kernel}).items():
        matches=[]
        for suite,rows in indexes:
            if any(e.get("Package")==n and e.get("Version")==r["Version"] and e.get("Architecture")=="amd64" for e in rows):
                matches.append(dict(package_pin(rows,n,r["Version"],"amd64"),suite=suite))
        require(matches and len({x["SHA256"] for x in matches})==1,"no unique signed package closure for "+n)
        outputs[n]=matches[0]
        require(n not in PINS or outputs[n]["SHA256"]==PINS[n][4],"installed package pin drift")
    require(executable.is_file() and stat.S_ISREG(executable.lstat().st_mode) and os.access(executable,os.X_OK),
            "native /usr/bin/fastfetch absent or unexpected")
    # No execution: compare staged ELF byte-for-byte against the verified .deb.
    p=subprocess.Popen(["dpkg-deb","--fsys-tarfile",str(work/"fastfetch.deb")],stdout=subprocess.PIPE)
    q=subprocess.run(["tar","-xO","-f","-","./usr/bin/fastfetch"],stdin=p.stdout,stdout=subprocess.PIPE,check=True)
    p.stdout.close()
    require(p.wait()==0 and q.stdout.startswith(b"\x7fELF") and sha(executable)==hashlib.sha256(q.stdout).hexdigest(),
            "staged fastfetch does not match official executable")
    with (work/"fastfetch-closure.json").open("x") as f:
        json.dump({"package_versions":outputs,"fastfetch_sha256":sha(executable),
                   "proof":"signed APT closure plus installed byte comparison, not execution"},f,sort_keys=True)
    print("Exact official Fastfetch ELF and signed installed amd64 dependency closure verified.")


def prove_seat(work, image, root_digest):
    """Inspect only the sealed post-packaging native root; no guest execution."""
    require(HEX.fullmatch(root_digest) and stat.S_ISREG(image.lstat().st_mode)
            and image.stat().st_size==1610612736 and not image.stat().st_mode&0o222
            and sha(image)==root_digest, "wrong sealed local-seat root image")
    with (work/"signed-inputs.json").open() as f:
        signed=json.load(f)
    indexes={"amd64":(work/"trixie"/"Packages.xz",signed["trixie"]["Packages"]),
             "all":(work/"trixie"/"Packages-all.xz",signed["trixie"]["Packages-all"])}
    rows={}
    for arch,(idx,digest) in indexes.items():
        require(sha(idx)==digest,"authenticated seat index changed")
        rows[arch]=decoded_rows(idx)
    def ext_read(path):
        # Paths are fixed and reviewed below. debugfs is deliberately read-only.
        require(path.startswith("/") and relative(path[1:])==path[1:], "wrong local-seat image path")
        return subprocess.check_output(["debugfs","-R","cat "+path,str(image)],stderr=subprocess.DEVNULL)
    status=ext_read("/var/lib/dpkg/status")
    require(0<len(status)<=8_000_000, "wrong installed package-status readback")
    installed={}
    for row in read_deb822(status.decode("utf-8",errors="strict").splitlines()):
        name=row.get("Package")
        if name not in SEAT_PINS:continue
        require(name not in installed and row.get("Status")=="install ok installed", "ambiguous/uninstalled seat package")
        installed[name]=row
    require(installed.keys()==SEAT_PINS.keys(), "missing native seat package")
    proven={}
    for name,(suite,version,arch,size,digest) in SEAT_PINS.items():
        r=installed[name]
        pin=dict(package_pin(rows[arch],name,version,arch,(size,digest)),suite=suite)
        require(r["Version"]==version and r["Architecture"]==arch and signed["packages"][name]==pin,
                "local-seat installed package pin differs")
        p=work/(name+".deb")
        require(stat.S_ISREG(p.lstat().st_mode) and p.stat().st_size==size and sha(p)==digest,
                "signed local-seat .deb changed")
        controls(p,pin)
        proven[name]=pin
    def file_proof(path,expected,mode,length):
        info=subprocess.check_output(["debugfs","-R","stat "+path,str(image)],stderr=subprocess.DEVNULL,text=True)
        require(re.search(r"\bType:\s+regular\b",info) is not None
                and re.search(r"\bMode:\s+0*"+format(mode,"o")+r"\b",info) is not None
                and re.search(r"\bUser:\s+0\s+Group:\s+0\b",info) is not None
                and re.search(r"\bLinks:\s+1\b",info) is not None, "local-seat member metadata differs")
        got=ext_read(path)
        require(len(got)==length and hashlib.sha256(got).hexdigest()==expected,
                "local-seat member bytes differ")
        return {"sha256":expected,"mode":mode,"size":length}
    # Compare security-sensitive files to exact signed vendor artifacts; PAM is
    # the one deliberate config overlay, bound separately to reviewed bytes.
    members={}
    for package,path,expected in SEAT_MEMBERS:
        raw=subprocess.check_output(["dpkg-deb","--fsys-tarfile",str(work/(package+".deb"))])
        require(0<len(raw)<=90_000_000, "oversized local-seat package payload")
        with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as archive:
            hits=[m for m in archive.getmembers() if m.name in ("."+path,path[1:])]
            require(len(hits)==1 and hits[0].isfile() and hits[0].uid==hits[0].gid==0
                    and hits[0].mode in {0o644,0o755}, "signed local-seat member metadata differs")
            m=hits[0]; data=archive.extractfile(m).read()
            require(len(data)==m.size and hashlib.sha256(data).hexdigest()==expected,
                    "signed local-seat member independent pin mismatch")
            members[path]=file_proof(path,expected,m.mode,m.size)
    members["/etc/pam.d/runuser"]=file_proof("/etc/pam.d/runuser","0e69c94e9e228b89d6fcdc99d736943adf17b1bdef61a75b43122ab73d6ef8e1",0o644,396)
    require(sha(image)==root_digest,"sealed native root changed during local-seat proof")
    with (work/"local-seat.json").open("x") as f:
        json.dump({"root_sha256":root_digest,"package_versions":proven,"members":members},f,sort_keys=True)
    print("Reviewed Debian desktop session packages and exact sealed native root members verified.")

def main(argv):
    if len(argv)==2 and argv[0]=="prepare":
        prepare(Path(argv[1]))
    elif len(argv)==4 and argv[0]=="prove-root":
        prove_root(*(Path(a) for a in argv[1:]))
    elif len(argv)==4 and argv[0]=="prove-seat":
        prove_seat(Path(argv[1]),Path(argv[2]),argv[3])
    else: raise ValueError("expected prepare, prove-root or prove-seat")

if __name__=="__main__":
    try:main(sys.argv[1:])
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        print("Debian input proof failed: "+str(exc),file=sys.stderr)
        sys.exit(2)
