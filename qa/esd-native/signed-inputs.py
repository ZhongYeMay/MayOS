#!/usr/bin/env python3
"""D85: authenticate all pinned Debian archive signatures; never install a package."""
import datetime as dt
import email.utils
import hashlib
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

def main(argv):
    if len(argv)==2 and argv[0]=="prepare":
        prepare(Path(argv[1]))
    elif len(argv)==4 and argv[0]=="prove-root":
        prove_root(*(Path(a) for a in argv[1:]))
    else: raise ValueError("expected prepare WORK or prove-root WORK DPKG-STATUS FASTFETCH-ELF")

if __name__=="__main__":
    try:main(sys.argv[1:])
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        print("Debian input proof failed: "+str(exc),file=sys.stderr)
        sys.exit(2)
