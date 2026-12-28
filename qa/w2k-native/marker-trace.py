"""QA13 observer-boundary and independent finite UART filter. Never acceptance.
Only one owned diagnostic run; no new guest process/query, screenshots or upload.
The fixture tests use in-memory fake serial records, never an actual guest."""
import hashlib,json,os,re,runpy,stat,sys
from pathlib import Path

CTX={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS",
     "GITHUB_REF":"refs/heads/ci/mayos-w2k-native-qa13","GITHUB_EVENT_NAME":"push",
     "RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1",
     "MAYOS_QA_BOTH_PHASES":"approved","MAYOS_PUBLIC_QA_NO_EASTER_ART":"1",
     "MAYOS_QA13_DIAGNOSTIC_ONLY":"approved"}
MARK=b"MayOS QA13 marker trace"
PATTERN=re.compile(
    rb"MayOS QA13 marker trace v1: ingress=(seen|not-observed|ambiguous)"
    rb" reply=(returned|not-observed|unknown)"
    rb" store=(history|active-only|neither|unknown)"
    rb" show-history=(same|missing|changed|unknown)"
    rb" row=(exact-label|missing|changed|unknown)"
    rb" viewport=(inside|partial|outside|unmapped|unknown)")
KEYS=("ingress","reply","store","show-history","row","viewport")
CAP=4*1024*1024
GRUB=runpy.run_path(str(Path(__file__).resolve().parent.parent/"esd-native/b6-release-gate.py"))

def require(b):
    if not b:raise ValueError("unavailable")

def owned_dir(d):
    s=d.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and
            not s.st_mode&0o077 and d.resolve(strict=True)==d)

def run_context(work):
    require(all(os.environ.get(k)==v for k,v in CTX.items()))
    sh=os.environ.get("GITHUB_SHA","")
    run=os.environ.get("GITHUB_RUN_ID","")
    require(re.fullmatch("[0-9a-f]{40}",sh) and re.fullmatch("[1-9][0-9]{0,18}",run))
    want=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)/"mayos-w2k-qa"
    require(type(work) is not str and work==want)
    for p in (work,work/"records",work/"vm-B"):owned_dir(p)
    return {"sha":sh,"run":run,"attempt":"1"}

def check_uart(frame):
    s=frame.with_name("guest.uart").lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and s.st_nlink==1 and
            not s.st_mode&0o022 and 0<=s.st_size<CAP)
    return (s.st_dev,s.st_ino)

def pack(cursor):
    require(type(cursor) is tuple and len(cursor)==5)
    ident,size,complete,digest,session=cursor
    require(type(ident) is tuple and len(ident)==2 and all(type(v) is int and 0<=v<2**64 for v in ident) and
            type(size) is int and type(complete) is int and 0<=complete<=size<CAP and
            type(digest) is bytes and len(digest)==32 and session=="ready")
    return {"identity":list(ident),"size":size,"complete":complete,"prefix":digest.hex(),"session":"ready"}

def unpack(row):
    require(type(row) is dict and set(row)=={"identity","size","complete","prefix","session"})
    require(type(row["identity"]) is list and type(row["prefix"]) is str and
            re.fullmatch("[0-9a-f]{64}",row["prefix"]))
    cur=(tuple(row["identity"]),row["size"],row["complete"],bytes.fromhex(row["prefix"]),row["session"])
    require(pack(cur)==row)
    return cur

def capture_boundary(q,frame,cursor):
    # This is the existing verified QA12 pre-bell cursor, NOT an extra guest
    # read or request. Save it privately after the exact navigation gates.
    work=frame.parent.parent
    ctx=run_context(work)
    require(frame==work/"vm-B"/"frame.png")
    d=getattr(q,"diag",None)
    require(type(d) is dict and d.get("phase")=="installed" and d.get("stage")=="guest" and
            d.get("operation")=="screendump" and d.get("active_gate")=="none" and
            d.get("last_gate")=="terminal-minimized")
    encoded=pack(cursor)
    require(tuple(encoded["identity"])==check_uart(frame))
    record={"schema":1,"run":ctx,"cursor":encoded,"previous":"terminal-minimized"}
    name=work/"records"/"qa13-marker-boundary.private.json"
    raw=json.dumps(record,sort_keys=True,separators=(",",":")).encode("ascii")
    require(len(raw)<1024)
    fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(raw)

def read_boundary(work):
    ctx=run_context(work);p=work/"records"/"qa13-marker-boundary.private.json"
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1 and
                stat.S_IMODE(st.st_mode)==0o600 and 0<st.st_size<1024)
        raw=f.read(1024);after=os.fstat(f.fileno());named=p.lstat()
        require(len(raw)==st.st_size==after.st_size==named.st_size and
                (st.st_dev,st.st_ino)==(after.st_dev,after.st_ino)==(named.st_dev,named.st_ino))
    def unique(pairs):
        result={}
        for k,v in pairs:
            require(k not in result)
            result[k]=v
        return result
    record=json.loads(raw,object_pairs_hook=unique)
    require(raw==json.dumps(record,sort_keys=True,separators=(",",":")).encode("ascii"))
    require(type(record) is dict and set(record)=={"schema","run","cursor","previous"} and
            type(record["schema"]) is int and record["schema"]==1 and
            record["run"]==ctx and record["previous"]=="terminal-minimized")
    return unpack(record["cursor"])

def body(raw):
    raw=raw.removesuffix(b"\r")
    if raw.startswith(MARK):
        return raw
    # Match the same actual service envelope as B6, including PID bound and
    # canonical timestamp. This wrapper is internal; never emit its bytes.
    env=GRUB["NOTICE_JOURNAL_RECORD"].fullmatch(raw)
    if env is None or int(env[3])>2147483647:return b""
    if env[1] is not None and env[1]!=f"{int(env[1]):5d}".encode("ascii"):return b""
    return env[4]

def semantic(v):
    ingress,reply,store,history,row,viewport=v
    if ingress=="ambiguous":
        return (reply,store,history,row,viewport)==("unknown",)*5
    if ingress=="not-observed":
        return (reply,store,history,row,viewport)==("not-observed","unknown","unknown","unknown","unknown")
    if reply=="unknown" or (store=="unknown" and (reply!="not-observed" or history!="unknown")):
        return False
    if history=="same" and store!="history":return False
    if history!="same" and row!="unknown":return False
    if row!="exact-label" and viewport!="unknown":return False
    return True

def parse(data,identity,cursor):
    ident,n,complete,prefix,session=cursor
    require(session=="ready" and identity==ident and
            type(data) is bytes and 0<=complete<=n<=len(data)<CAP and
            hashlib.sha256(data[:n]).digest()==prefix and
            (complete==0 or data[complete-1:complete]==b"\n"))
    # Earlier marker receipt, even malformed, is stale. A partial pre-click
    # record cannot count as fresh; malformed/partial marker text is rejected.
    require(MARK not in data[:n] and data[:n].rfind(b"\n")+1==complete)
    latest=None
    for line in data[:complete].split(b"\n")[:-1]:
        found=GRUB["NOTICE_SESSION"].fullmatch(GRUB["notice_body"](line))
        if found:latest=found[1]
    require(latest==b"ready")
    start=n
    if complete!=n:
        end=data.find(b"\n",n)
        require(end!=-1)
        require(MARK not in data[complete:end])
        start=end+1
    lines=data[start:].split(b"\n")
    require(MARK not in lines[-1])
    hits=[];events={};owned={role:[] for role in GRUB["NOTICE_EVENTS"]};legacy_error=False
    for no,line in enumerate(lines[:-1]):
        if MARK in line:
            m=PATTERN.fullmatch(body(line))
            require(m is not None)
            hits.append((no,tuple(v.decode("ascii") for v in m.groups())))
        b=GRUB["notice_body"](line)
        if GRUB["NOTICE_LEGACY_ERROR"].fullmatch(b):legacy_error=True
        e=GRUB["NOTICE_EVENT"].fullmatch(b)
        if e:
            name,value=e.groups()
            if value in GRUB["NOTICE_EVENTS"][name] and value not in owned[name]:
                owned[name].append(value)
            if (name,value) in ((b"show-client",b"sent"),(b"show-client",b"ok"),
                                (b"show-server",b"entered"),(b"show-server",b"returned")):
                events.setdefault((name,value),[]).append(no)
    require(not legacy_error and owned[b"show-client"]==[b"sent",b"ok"] and
            owned[b"show-server"]==[b"entered",b"returned"] and
            b"mapped" in owned[b"show-window"] and b"focused" in owned[b"show-window"] and
            not owned[b"daemon"])
    require(len(hits)==1 and len(events)==4 and all(len(v)==1 for v in events.values()))
    no,v=hits[0]
    sent=events[b"show-client",b"sent"][0];entered=events[b"show-server",b"entered"][0]
    returned=events[b"show-server",b"returned"][0];ok=events[b"show-client",b"ok"][0]
    require(sent<entered<returned<ok<no and semantic(v))
    return v

def verify(work):
    cursor=read_boundary(work);frame=work/"vm-B"/"frame.png"
    identity=check_uart(frame);sample=GRUB["notice_uart"](frame)
    require(sample is not None and sample[0]==identity==check_uart(frame) and
            frame.with_name("guest.uart").lstat().st_size==len(sample[1]))
    # Independent same-frame-prefix owned Show and receipt from ONE bounded
    # snapshot, no split-sample TOCTOU, broad discovery or guest query.
    return parse(sample[1],identity,cursor)

def main(args):
    if args==["--check-contract"]:
        print("QA13 diagnostic trace: exact single finite enum receipt; no acceptance, screenshots or artifacts.")
        return 0
    try:
        require(len(args)==1)
        v=verify(Path(args[0]))
        print("QA13 diagnostic trace (not acceptance): "+" ".join(k+"="+a for k,a in zip(KEYS,v)))
        return 0
    except Exception:
        print("QA13 diagnostic trace: unavailable")
        return 2

if __name__=="__main__":
    sys.exit(main(sys.argv[1:]))
