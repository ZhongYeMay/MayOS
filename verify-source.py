#!/usr/bin/env python3
"""Fail-closed parentless QA input verifier. No source execution or network."""
import hashlib as H
from pathlib import Path, PurePosixPath
import os, stat, sys, tarfile, tempfile

def require(ok, message):
    if not ok:
        raise SystemExit(message)

def sha(data):
    return H.sha256(data).hexdigest()

def gitid(kind, data):
    return H.sha1(kind + b" " + str(len(data)).encode("ascii") + b"\0" + data).digest()

def treeid(rows):
    tree = {}
    for mode, oid, _, path in rows:
        cur = tree
        *dirs, leaf = path.split("/")
        for part in dirs:
            cur = cur.setdefault(part, {})
            require(isinstance(cur, dict), "File/directory collision")
        require(leaf not in cur, "Duplicate lock path")
        cur[leaf] = (mode, bytes.fromhex(oid))
    def encode(node):
        entries = []
        for name, v in node.items():
            b = name.encode("utf-8")
            if isinstance(v, dict):
                entries.append((b+b"/", b"40000 "+b+b"\0"+encode(v)))
            else:
                mode, oid = v
                entries.append((b, mode.encode("ascii")+b" "+b+b"\0"+oid))
        return gitid(b"tree", b"".join(v for _, v in sorted(entries)))
    return encode(tree).hex()

def valid_path(name):
    p = PurePosixPath(name)
    return (bool(name) and p.as_posix() == name and not p.is_absolute()
            and ".." not in p.parts and "." not in p.parts and "\\" not in name
            and all(ord(c)>=32 and ord(c)!=127 for c in name))

def main():
    require(len(sys.argv)==7, "Usage: verify-source.py archive lock new_directory tree archive_sha256 lock_sha256")
    ap, lp, out = map(Path, sys.argv[1:4])
    tree, ah, lh = sys.argv[4:7]
    require(ap.is_file() and not ap.is_symlink() and lp.is_file() and not lp.is_symlink(), "Missing ordinary archive/lock")
    require(ap.stat().st_size<=32*1024*1024 and lp.stat().st_size<=4*1024*1024, "Input too large")
    require(sha(ap.read_bytes())==ah and sha(lp.read_bytes())==lh,"Archive or lock SHA mismatch")
    require(not out.exists() and not out.is_symlink() and out.parent.is_dir(), "Output must be new")
    rows=[]
    names=set()
    for line in lp.read_text(encoding="utf-8").splitlines():
        mode, oid, digest, name=line.split("\t",3)
        require(valid_path(name) and name not in names and mode in ("100644","100755"), "Invalid lock path or mode")
        require(len(bytes.fromhex(oid))==20 and len(bytes.fromhex(digest))==32, "Invalid lock hash")
        rows.append((mode,oid,digest,name));names.add(name)
    require(len(rows)==801 and treeid(rows)==tree, "Locked Git tree mismatch")
    locked={r[3]:r for r in rows}
    dirs={"/".join(n.split("/")[:i]) for n in names for i in range(1,len(n.split("/")))}
    with tempfile.TemporaryDirectory(prefix="mayos-source-verified-",dir=out.parent) as t:
        tmp=Path(t)/"source";tmp.mkdir(mode=0o700)
        seen=set();seen_dirs=set();total=0
        with tarfile.open(ap,"r:gz") as tar:
            for info in tar:
                path=info.name
                require(valid_path(path),"Unsafe archive pathname")
                if info.isdir():
                    require(path in dirs and path not in seen_dirs,"Unexpected archive directory")
                    seen_dirs.add(path);continue
                require(info.isfile() and path in locked and path not in seen,"Unexpected or duplicate archive member")
                require(info.size<=32*1024*1024 and total+info.size<=256*1024*1024,"Archive size limit")
                mode,oid,digest,_=locked[path]
                require(not info.mode&0o7000 and bool(info.mode&0o111)==(mode=="100755"), "Archive mode mismatch")
                f=tar.extractfile(info);require(f is not None,"Cannot read file")
                data=f.read();total+=len(data)
                require(len(data)==info.size and sha(data)==digest and gitid(b"blob",data).hex()==oid, "Blob/size mismatch")
                p=tmp/path;p.parent.mkdir(parents=True,exist_ok=True)
                with p.open("xb") as target:target.write(data)
                p.chmod(0o755 if mode=="100755" else 0o644)
                seen.add(path)
        require(seen==names,"Archive incomplete")
        # Validate the actual files created, not merely the input stream.
        actual={str(p.relative_to(tmp)) for p in tmp.rglob("*") if p.is_file()}
        require(actual==names,"Readback path set mismatch")
        for mode,oid,digest,name in rows:
            p=tmp/name;st=p.lstat()
            require(stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==(0o755 if mode=="100755" else 0o644)
                    and sha(p.read_bytes())==digest, "Readback bytes/mode mismatch")
        require(not out.exists(),"Destination appeared")
        tmp.rename(out)
    print("Verified",len(rows),"exact source files; tree",tree,"archive sha256",ah)

if __name__=="__main__":
    main()
