"""Read-only exact Git tree transition proof for diagnostic-only source."""
import hashlib,os,re,subprocess as sp,sys
from pathlib import Path

PRISTINE="a677108d1ec78ef53b0088f3b28de63505404afa"
PRISTINE_BLOB="0343c793e5f5bda70b976019761af9dee5b2e2f1"
PRISTINE_FILE="843fac35f9620a2226d6d2b22111c3354a266150bcbe0568723afe317ca776a8"
PRISTINE_LOCK="d5044e3e35f37986886f8d752ffcebadaf1cf37dceba4205fe4fc6a1298dd988"
TARGET="source/linux/installed/notifications.py"

def blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()

def tree_sha(entries):
    raw=b""
    for name,(mode,kind,sha) in sorted(entries.items(),key=lambda it:it[0]+(b"/" if it[1][1]==b"tree" else b"")):
        assert re.fullmatch(rb"(?:040000|100644|100755|120000|160000)",mode)
        assert re.fullmatch(rb"[0-9a-f]{40}",sha)
        assert b"/" not in name and b"\0" not in name
        raw+=mode.lstrip(b"0")+b" "+name+b"\0"+bytes.fromhex(sha.decode())
    return hashlib.sha1(b"tree "+str(len(raw)).encode()+b"\0"+raw).hexdigest()

def entries(git,key):
    assert re.fullmatch(r"[0-9a-f]{40}",key)
    raw=sp.run([*git,"ls-tree","-z",key],env=dict(os.environ,GIT_NO_LAZY_FETCH="1"),
               stdout=sp.PIPE,stderr=sp.PIPE,check=True,timeout=15).stdout
    result={}
    for rec in raw.split(b"\0"):
        if not rec:continue
        info,name=rec.split(b"\t",1);mode,kind,sha=info.split(b" ")
        assert name not in result
        result[name]=(mode,kind,sha)
    assert tree_sha(result)==key
    return result

def record(sha,kind=b"tree",mode=b"040000"):
    return (mode,kind,sha.encode())

def replace_notification(git,src,want_from,want_to):
    change=entries(git,src)
    linux=entries(git,change[b"linux"][2].decode())
    installed=entries(git,linux[b"installed"][2].decode())
    assert installed[b"notifications.py"]==record(want_from,b"blob",b"100755")
    installed[b"notifications.py"]=record(want_to,b"blob",b"100755")
    linux[b"installed"]=record(tree_sha(installed))
    change[b"linux"]=record(tree_sha(linux))
    return tree_sha(change)

def verify_lock(raw,instrumented_file):
    before=("0755\t"+PRISTINE_FILE+"\t50552\t"+TARGET+"\n").encode()
    exact=("0755\t"+hashlib.sha256(instrumented_file).hexdigest()+"\t"+str(len(instrumented_file))+"\t"+TARGET+"\n").encode()
    assert raw.count(exact)==1 and hashlib.sha256(raw.replace(exact,before)).hexdigest()==PRISTINE_LOCK

def verify(work):
    git=["git","-C",str(work)]
    source=sp.check_output(git+["rev-parse","HEAD:source"],timeout=10).decode().strip()
    f=(work/TARGET).read_bytes();target=blob(f)
    assert source!=PRISTINE and target!=PRISTINE_BLOB
    assert replace_notification(git,source,target,PRISTINE_BLOB)==PRISTINE
    verify_lock((work/"qa/w2k-native/source-lock.tsv").read_bytes(),f)

if __name__=="__main__":
    try:
        assert len(sys.argv)==2
        verify(Path(sys.argv[1]).resolve(strict=True))
        print("Verified diagnostic-only source differs from pristine product in exactly one observer file and locked row.")
    except Exception:
        print("QA13 source transition rejected",file=sys.stderr)
        sys.exit(2)
