#!/usr/bin/env python3
"""Offline MayOS user data snapshots. No root, network, extraction tools or overwrite."""
import argparse
from contextlib import contextmanager, ExitStack
import ctypes
import errno
import hashlib
import json
import os
import re
import secrets
import signal
import stat
import sys
import time
import unicodedata

FMT = "mayos-user-backup/1"
MAX_OBJECTS, MAX_DEPTH, MAX_MANIFEST, CHUNK = 20_000, 64, 8*1024*1024, 1024*1024
MAX_TIME, MAX_BYTES = 2**63-1, 2**63-1
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
RD = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
WR = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
ID = re.compile(r"b-[0-9a-f]{32}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
class Refusal(Exception):
    pass

def need(ok, why):
    if not ok:
        raise Refusal(why)

def uid():
    return os.geteuid()

def component(x):
    return (type(x) is str and x not in ("", ".", "..") and "/" not in x and
            not any(ord(c)<32 or ord(c)==127 for c in x) and len(x.encode("utf-8"))<=255)

def parts(p):
    need(p and "\0" not in p and ".." not in p.split("/"), "invalid path; no parent traversal")
    return tuple(x for x in os.path.abspath(p).split("/") if x)

@contextmanager
def fd_at(parent, name, flags=DIR, mode=0o600):
    fd=os.open(name,flags,mode,dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)

@contextmanager
def directory(p, *, private=False):
    nodes=parts(p)
    need(bool(nodes),"refusing filesystem root")
    with ExitStack() as stack:
        fd=stack.enter_context(fd_at(None, "/"))
        for n in nodes:
            need(component(n),"unsupported directory name")
            fd=stack.enter_context(fd_at(fd,n))
        s=os.fstat(fd)
        need(s.st_uid==uid(),"selected directory is not owned by this user")
        need(not private or stat.S_IMODE(s.st_mode)==0o700,
             "choose an existing private directory owned by you (mode 0700)")
        yield fd

def identity(fd):
    s=os.fstat(fd)
    return (s.st_dev,s.st_ino)

def inside(fd, root_id):
    cur=os.dup(fd)
    try:
        while True:
            current=identity(cur)
            if current==tuple(root_id):
                return True
            parent=os.open("..",DIR,dir_fd=cur)
            if identity(parent)==current:
                os.close(parent)
                return False
            os.close(cur)
            cur=parent
    finally:
        os.close(cur)

def disjoint(a,b):
    need(not inside(a,identity(b)) and not inside(b,identity(a)),
         "source and backup locations must be disjoint")

def mount_id(fd):
    with open("/proc/self/fdinfo/%s" % fd,encoding="ascii") as f:
        for line in f:
            if line.startswith("mnt_id:"):
                return int(line.split()[1])
    raise Refusal("cannot identify source mount")

def stable(s):
    return (s.st_dev,s.st_ino,s.st_mode,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink,s.st_uid)

def secure_node(fd, expected, dev, mnt):
    s=os.fstat(fd)
    need(stable(expected)==stable(s),"source changed; retry with application closed")
    need(s.st_uid==uid() and s.st_dev==dev and mount_id(fd)==mnt,
         "unsupported ownership or mount crossing")
    need(not s.st_mode & 0o7000,"special permissions are not supported")
    try:
        attrs=os.listxattr(fd)
    except OSError as e:
        if e.errno not in (errno.ENOTSUP,errno.EOPNOTSUPP): raise
        attrs=[]
    need(all(x=="security.selinux" for x in attrs),"extended metadata is not supported")
    need(-MAX_TIME<=s.st_mtime_ns<=MAX_TIME,"unsupported modification time")
    return s

def room(fd, amount):
    v=os.fstatvfs(fd)
    need(v.f_bavail*v.f_frsize >= amount,"not enough free space at selected destination")

def write_all(fd,data):
    mv=memoryview(data)
    while mv:
        n=os.write(fd,mv)
        if not n:
            raise OSError(errno.EIO,"short write")
        mv=mv[n:]

def transfer(src,dest,expected):
    h=hashlib.sha256()
    done=0
    while True:
        block=os.read(src,min(CHUNK,expected-done+1))
        if not block:
            break
        done+=len(block)
        need(done<=expected,"file grew or has unexpected length")
        if dest is not None:
            write_all(dest,block)
        h.update(block)
    need(done==expected,"truncated or changed file")
    return h.hexdigest()

def small_read(fd,name,limit):
    with fd_at(fd,name,RD) as f:
        s=os.fstat(f)
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size<=limit,
             "invalid snapshot metadata")
        chunks=[]
        n=0
        while True:
            b=os.read(f,min(65536,limit+1-n))
            if not b: break
            n+=len(b)
            need(n<=limit,"oversized snapshot metadata")
            chunks.append(b)
        need(n==s.st_size,"changed snapshot metadata")
        return b"".join(chunks)

def small_write(fd,name,data):
    with fd_at(fd,name,WR) as out:
        write_all(out,data)
        os.fsync(out)

def publish(parent,stage,name):
    # Do not replace even an empty directory created by someone else in the meantime.
    lib=ctypes.CDLL(None,use_errno=True)
    fn=getattr(lib,"renameat2",None)
    need(fn is not None,"atomic no-replace publish unsupported on this system")
    fn.argtypes=(ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint)
    fn.restype=ctypes.c_int
    if fn(parent,os.fsencode(stage),parent,os.fsencode(name),1)!=0:  # RENAME_NOREPLACE
        e=ctypes.get_errno()
        raise OSError(e,os.strerror(e))
    try:
        os.fsync(parent)
    except OSError as e:
        raise Refusal("published, but parent-directory sync failed; verify before relying on it") from e

def absent_at(fd,name):
    try: os.stat(name,dir_fd=fd,follow_symlinks=False)
    except FileNotFoundError: return
    raise Refusal("destination exists; existing data will not be replaced")

def prune(fd):
    # Staged restored dirs may carry read-only source modes. Never follow links.
    for n in os.listdir(fd):
        s=os.stat(n,dir_fd=fd,follow_symlinks=False)
        if stat.S_ISDIR(s.st_mode):
            with fd_at(fd,n) as child:
                os.fchmod(child,0o700)
                prune(child)
            os.rmdir(n,dir_fd=fd)
        else:
            os.unlink(n,dir_fd=fd)

@contextmanager
def staged(parent):
    temp=".mayos-partial-"+secrets.token_hex(16)
    os.mkdir(temp,0o700,dir_fd=parent)
    try:
        with fd_at(parent,temp) as stage:
            yield temp,stage
    finally:
        try: handle=os.open(temp,DIR,dir_fd=parent)
        except FileNotFoundError: pass
        else:
            try:
                os.fchmod(handle,0o700)
                prune(handle)
            finally: os.close(handle)
            os.rmdir(temp,dir_fd=parent)

def compact(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")

NOTIFY_FILES = {"controls.json": 128, "apps-v1.json": 16384}

def notification_entries(fd):
    # Do not enumerate unrelated files, including notification logs or other apps' state.
    names=[]
    for n in sorted(NOTIFY_FILES):
        try: os.stat(n,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError: continue
        names.append(n)
    need(names,"no saved notification settings; nothing to back up")
    return names

def preference_bytes(fd,n,st):
    # Validate the exact bytes that will be archived, never reopen a checked pathname.
    need(stat.S_IMODE(st.st_mode)==0o600 and 0<st.st_size<=NOTIFY_FILES[n],
         "unsafe notification preference size or permissions")
    data=bytearray()
    while len(data)<=st.st_size:
        b=os.read(fd,st.st_size+1-len(data))
        if not b:break
        data.extend(b)
    need(len(data)==st.st_size,"notification preference changed")
    try:obj=json.loads(bytes(data).decode("utf-8"),object_pairs_hook=unique)
    except (ValueError,UnicodeError,RecursionError):raise Refusal("invalid notification preference JSON") from None
    need(type(obj) is dict,"invalid notification preference schema")
    if n=="controls.json":
        need(set(obj)=={"dnd","sound"} and all(type(x) is bool for x in obj.values()),
             "invalid notification controls")
    else:
        need(len(obj)<=32,"invalid notification rule count")
        for key,mode in obj.items():
            kind,sep,val=key.partition(":")
            ok=(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",val,re.ASCII) is not None
                if kind=="desktop" else kind=="name" and 0<len(val)<=72 and val==" ".join(val.split())
                and not any(unicodedata.category(c).startswith("C") for c in val))
            need(sep and ok and type(mode) is str and mode in ("silent","center"),
                 "invalid notification application rule")
    return bytes(data)

def recheck_source(root, observation):
    # Reading back the staged copy checks the stored bytes, not whether a file
    # visited earlier in the walk changed after it was copied. Recheck only
    # entries actually captured; do not rescan unrelated notification state.
    # Best effort: applications requiring an atomic point-in-time snapshot
    # must still be quiesced (or use a filesystem snapshot).
    msg="source changed; no backup published; close the application and retry"
    def visit(fd, node):
        before, entries=node
        need(stable(os.fstat(fd))==before,msg)
        for name, child in entries:
            fingerprint, children=child
            if children is None:
                s=os.stat(name,dir_fd=fd,follow_symlinks=False)
                need(stable(s)==fingerprint,msg)
            else:
                with fd_at(fd,name) as sub:
                    visit(sub,child)
        need(stable(os.fstat(fd))==before,msg)
    try:
        visit(root,observation)
    except OSError as exc:
        if exc.errno in (errno.ENOENT,errno.ENOTDIR,errno.ELOOP,errno.ESTALE):
            raise Refusal(msg) from exc
        raise

def backup(source,repository,require_other=False,*,notification_settings=False):
    if notification_settings:
        need(parts(source)[-1:]==("mayos-notifications",),"choose the notification settings directory")
    with directory(source,private=notification_settings) as src,directory(repository,private=True) as repo:
        disjoint(src,repo)
        sid=identity(src); mnt=mount_id(src)
        separate=sid[0]!=identity(repo)[0]
        need(not require_other or separate,"source and backup are on the same filesystem")
        snap="b-"+secrets.token_hex(16)
        with staged(repo) as (tmp,stage):
            os.mkdir("data",0o700,dir_fd=stage)
            rows=[]; seen=set(); total=0; names_budget=0
            def add(row):
                nonlocal names_budget
                need(len(rows)<MAX_OBJECTS,"too many entries for this backup format")
                names_budget+=len(compact(row))+1
                need(names_budget+256<=MAX_MANIFEST,"manifest limit exceeded")
                rows.append(row)
            with fd_at(stage,"data") as blobs:
                def walk(fd,path,expect):
                    nonlocal total
                    s=secure_node(fd,expect,sid[0],mnt)
                    need(identity(fd) not in seen,"duplicate source directory")
                    seen.add(identity(fd))
                    need(len(path)<=MAX_DEPTH,"directory too deep")
                    observed=[]
                    mode=stat.S_IMODE(s.st_mode)
                    need(mode & 0o500==0o500,"unreadable source directory")
                    add({"p":path,"t":"d","m":mode,"ns":s.st_mtime_ns})
                    # Bound memory without first materializing an unlimited listdir().
                    if notification_settings:
                        names=notification_entries(fd)
                    else:
                        names=[]
                        with os.scandir(fd) as it:
                            for e in it:
                                names.append(e.name)
                                need(len(names)+len(rows)<=MAX_OBJECTS,"too many entries")
                    for n in sorted(names):
                        need(component(n) and len(path)<MAX_DEPTH,"unsupported source name or depth")
                        st=os.stat(n,dir_fd=fd,follow_symlinks=False)
                        p=path+[n]
                        if notification_settings:
                            need(not path and stat.S_ISREG(st.st_mode),"invalid notification preference entry")
                        if stat.S_ISDIR(st.st_mode):
                            with fd_at(fd,n) as child:
                                observed.append((n,walk(child,p,st)))
                        elif stat.S_ISREG(st.st_mode):
                            with fd_at(fd,n,RD) as f:
                                fs=secure_node(f,st,sid[0],mnt)
                                need(fs.st_nlink==1,"hard links are not supported")
                                need(bool(fs.st_mode & 0o400),"unreadable source file")
                                room(blobs,fs.st_size+65536)
                                obj="%08d" % len(rows)
                                with fd_at(blobs,obj,WR) as out:
                                    if notification_settings:
                                        data=preference_bytes(f,n,fs)
                                        write_all(out,data)
                                        digest=hashlib.sha256(data).hexdigest()
                                    else:
                                        digest=transfer(f,out,fs.st_size)
                                    os.fsync(out)
                                need(stable(os.fstat(f))==stable(fs),"source file changed during backup")
                                add({"p":p,"t":"f","m":stat.S_IMODE(fs.st_mode),"ns":fs.st_mtime_ns,
                                     "b":fs.st_size,"h":digest})
                                observed.append((n,(stable(fs),None)))
                                total+=fs.st_size
                        else:
                            raise Refusal("symlink or special source entry; no backup published")
                    need(stable(os.fstat(fd))==stable(s),"source folder changed during backup")
                    return stable(s),observed
                observation=walk(src,[],os.fstat(src))
                os.fsync(blobs)
            raw=compact({"format":FMT,"id":snap,"created_ns":time.time_ns(),"source":list(sid),"entries":rows})
            need(len(raw)<=MAX_MANIFEST,"manifest limit exceeded")
            room(stage,len(raw)+65536)
            small_write(stage,"manifest.json",raw)
            small_write(stage,"manifest.sha256",(hashlib.sha256(raw).hexdigest()+"\n").encode("ascii"))
            # Read back real staged bytes before publishing a new immutable-by-convention snapshot.
            check(stage,snap)
            os.fsync(stage)
            recheck_source(src,observation)
            publish(repo,tmp,snap)
            return dict(snapshot=snap,bytes=total,entries=len(rows),different_filesystem=separate)

def unique(pairs):
    result={}
    for k,v in pairs:
        need(k not in result,"duplicate metadata field")
        result[k]=v
    return result

def integer(value,lo,hi):
    return type(value) is int and lo<=value<=hi

def names_equal(fd, expected):
    # Bounded scan; unexpected extra entries fail immediately.
    with os.scandir(fd) as it:
        left=set(expected)
        for entry in it:
            need(entry.name in left,"unexpected snapshot content")
            left.remove(entry.name)
        need(not left,"snapshot content missing")

def parse(stage,snap,*,expected_manifest=None):
    names_equal(stage,{"manifest.json","manifest.sha256","data"})
    raw=small_read(stage,"manifest.json",MAX_MANIFEST)
    seal=small_read(stage,"manifest.sha256",65)
    digest=hashlib.sha256(raw).hexdigest()
    need(digest.encode()+b"\n"==seal,"manifest checksum mismatch")
    need(expected_manifest is None or digest==expected_manifest,"verified manifest changed")
    m=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
    need(type(m) is dict and set(m)=={"format","id","created_ns","source","entries"} and
         integer(m["created_ns"],0,MAX_TIME) and
         m["format"]==FMT and m["id"]==snap,"wrong backup identity or format")
    need(type(m["source"]) is list and len(m["source"])==2 and
         all(integer(n,0,2**64-1) for n in m["source"]),"invalid source identity")
    rows=m["entries"]
    need(type(rows) is list and 0<len(rows)<=MAX_OBJECTS,"invalid manifest length")
    known={}; total=0; objects=set()
    for i,e in enumerate(rows):
        need(type(e) is dict and type(e.get("t")) is str and e["t"] in ("d","f"),
             "invalid entry type")
        f=e["t"]=="f"
        fields={"p","t","m","ns"} | ({"b","h"} if f else set())
        need(set(e)==fields and integer(e["m"],0,0o777) and integer(e["ns"],-MAX_TIME,MAX_TIME),
             "invalid entry metadata")
        need(type(e["p"]) is list and len(e["p"])<=MAX_DEPTH and all(component(n) for n in e["p"]),
             "unsafe restore path")
        p=tuple(e["p"])
        need(p not in known and ((i==0 and p==() and not f) or
             (i!=0 and bool(p) and known.get(p[:-1])=="d")),"duplicate path or missing directory")
        need((e["m"] & (0o400 if f else 0o500))==(0o400 if f else 0o500),
             "inaccessible entry mode")
        known[p]=e["t"]
        if f:
            need(integer(e["b"],0,MAX_BYTES) and type(e["h"]) is str and HEX.fullmatch(e["h"]),
                 "invalid file metadata")
            total+=e["b"]
            need(total<=MAX_BYTES,"invalid total size")
            objects.add("%08d"%i)
    with fd_at(stage,"data") as data: names_equal(data,objects)
    return m,total

@contextmanager
def subdir(root,path):
    with ExitStack() as stack:
        fd=root
        for n in path: fd=stack.enter_context(fd_at(fd,n))
        yield fd

def sync_meta(fd,row,*,private_root=False):
    mode=row["m"] & (0o700 if private_root else 0o777)
    os.fchmod(fd,mode)
    os.utime(fd,ns=(row["ns"],row["ns"]))
    os.fsync(fd)

def check(stage,snap,out=None,*,restore_parent=None,expected_manifest=None):
    m,total=parse(stage,snap,expected_manifest=expected_manifest)
    if out is not None:
        need(not inside(restore_parent,m["source"]),"restore outside the original source tree")
        room(out,total+max(65536,4096*len(m["entries"])))
    dirs=[]
    with fd_at(stage,"data") as blobs:
        for i,row in enumerate(m["entries"]):
            p=row["p"]
            if row["t"]=="d":
                if out is not None:
                    if p:
                        with subdir(out,p[:-1]) as parent: os.mkdir(p[-1],0o700,dir_fd=parent)
                    dirs.append(row)
                continue
            with fd_at(blobs,"%08d"%i,RD) as blob:
                s=os.fstat(blob)
                need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size==row["b"],"invalid stored file")
                if out is None: digest=transfer(blob,None,row["b"])
                else:
                    with subdir(out,p[:-1]) as parent,fd_at(parent,p[-1],WR) as dest:
                        digest=transfer(blob,dest,row["b"])
                        sync_meta(dest,row)
                    with subdir(out,p[:-1]) as parent,fd_at(parent,p[-1],RD) as written:
                        need(transfer(written,None,row["b"])==row["h"],"restored file read-back mismatch")
                need(digest==row["h"] and stable(os.fstat(blob))==stable(s),"stored file checksum or stability mismatch")
    if out is not None:
        for row in reversed(dirs):
            with subdir(out,row["p"]) as fd: sync_meta(fd,row,private_root=not row["p"])
    return dict(snapshot=snap,bytes=total,entries=len(m["entries"]))

def action(repository,snap,destination=None,*,expected_manifest=None,destination_check=None):
    need(ID.fullmatch(snap),"invalid snapshot ID")
    with directory(repository,private=True) as repo,fd_at(repo,snap) as stage:
        if destination is None:
            return check(stage,snap,expected_manifest=expected_manifest)
        path=parts(destination)
        need(bool(path) and component(path[-1]) and not path[-1].startswith(".mayos-"),
             "invalid new destination")
        with directory("/"+"/".join(path[:-1]),private=True) as parent:
            # A sibling of the repo under a shared parent is OK; do not restore inside the repo.
            need(not inside(parent,identity(repo)),"restore outside the backup repository")
            if destination_check is not None:
                m,_=parse(stage,snap,expected_manifest=expected_manifest)
                destination_check(parent,repo,m)
            absent_at(parent,path[-1])
            with staged(parent) as (tmp,out):
                result=check(stage,snap,out,restore_parent=parent,expected_manifest=expected_manifest)
                publish(parent,tmp,path[-1])
            return dict(result,restored_to="/"+"/".join(path))

def inventory(repository):
    with directory(repository,private=True) as repo:
        found=[]
        with os.scandir(repo) as it:
            for item in it:
                if not ID.fullmatch(item.name): continue
                need(len(found)<MAX_OBJECTS,"too many snapshots to list")
                try:
                    with fd_at(repo,item.name) as snap:
                        m,n=parse(snap,item.name)
                        found.append(dict(snapshot=item.name,created_ns=m["created_ns"],bytes=n,
                                          entries=len(m["entries"]),metadata_ok=True))
                except (Refusal,OSError,ValueError,UnicodeError,RecursionError,OverflowError):
                    found.append(dict(snapshot=item.name,metadata_ok=False))
        return dict(snapshots=sorted(found,key=lambda x:(x.get("created_ns",-1),x["snapshot"]),reverse=True),
                    content_verified=False)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="verb",required=True)
    b=subs.add_parser("create"); b.add_argument("--source",required=True)
    b.add_argument("--repo",required=True); b.add_argument("--require-other-filesystem",action="store_true")
    b.add_argument("--notification-settings-only",action="store_true",help="Back up only validated MayOS notification preferences, not history or neighbouring files.")
    q=subs.add_parser("list"); q.add_argument("--repo",required=True)
    for v in ("verify","restore"):
        a=subs.add_parser(v); a.add_argument("--repo",required=True); a.add_argument("--id",required=True)
        if v=="restore": a.add_argument("--to-new",required=True)
    a=p.parse_args(argv)
    try:
        need(uid()!=0,"run as an ordinary user, not root")
        if a.verb=="create": result=backup(a.source,a.repo,a.require_other_filesystem,notification_settings=a.notification_settings_only)
        elif a.verb=="list": result=inventory(a.repo)
        else: result=action(a.repo,a.id,getattr(a,"to_new",None))
        print(json.dumps(result,ensure_ascii=True,sort_keys=True))
        return 0
    except (KeyboardInterrupt,InterruptedError):
        print("mayos-backup: cancelled; if interrupted at commit, inspect inventory or destination",file=sys.stderr); return 130
    except (Refusal,OSError,ValueError,UnicodeError,RecursionError,OverflowError) as e:
        print("mayos-backup:",str(e),file=sys.stderr); return 1

if __name__=="__main__":
    os.umask(0o077)
    def cancel(_signum,_frame): raise KeyboardInterrupt()
    for signum in (signal.SIGTERM,signal.SIGINT): signal.signal(signum,cancel)
    sys.exit(main())
