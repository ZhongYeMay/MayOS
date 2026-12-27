"""Failure-only notification control glyph crops. NEVER acceptance evidence.

Private producer binds the already-read final native scanout and pre-click
owner witness. Independent failed-native workflow step rechecks them and may
write only three tiny raw-pixel label crops and a finite receipt. No full frame,
history, title, UART, OCR text, account, other application or guest input export.
"""
from pathlib import Path
import csv,hashlib,io,json,os,re,runpy,stat,struct,subprocess,time,zlib
from PIL import Image

FRAME=(1920,1080)
NAMES=("dnd","sound","app-settings")
GATES=frozenset(("bell","notification"))
PROOF="exact-title,pane,chrome,slots,no-four"
FRAME_CAP=12*(1<<20)
CROP_CAP=64*(1<<10)
RECEIPT_CAP=8*(1<<10)
MAX_READS=24
MAX_SECONDS=18
VARIANTS=(((3,6),1),((3,3),1),((4,7),2),((3,3),2),((4,7),3))
STATES=frozenset(("match","no-match","unavailable"))
STATUS=frozenset(("eligible","not-eligible","owner-unproven","frame-mismatch","title-ambiguous",
                  "pane-ambiguous","controls-ambiguous","unsafe-bounds","budget","ocr-unavailable",
                  "not-retained","planned","verified"))
ENV={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS",
     "GITHUB_REF":"refs/heads/ci/mayos-w2k-native-qa12","GITHUB_EVENT_NAME":"push",
     "RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1",
     "MAYOS_QA_BOTH_PHASES":"approved","MAYOS_PUBLIC_QA_NO_EASTER_ART":"1",
     "MAYOS_QA_FAILURE_LABEL_CROPS":"approved"}
PLAN="notification-failure-private.json"
OUT="notification-control-diagnostic"
RECEIPT="diagnostic-only.json"

class Refused(Exception): pass
class BudgetExceeded(Exception): pass
def require(value):
    if not value:raise Refused

def sha(raw):return hashlib.sha256(raw).hexdigest()
def ishex(value):return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value) is not None
def finite_log(status,match=None,stream=None):
    import sys
    state=status if isinstance(status,str) and status in STATUS else "not-retained"
    match=match if isinstance(match,dict) else {}
    def fixed(value):return value if isinstance(value,str) and value in STATES else "unavailable"
    fields=[k+"="+fixed(match.get(k)) for k in NAMES]
    print("QA notification label diagnostic (not acceptance): status="+state+" "+" ".join(fields),
          file=stream or sys.stdout,flush=True)

def env_ok():
    return all(os.environ.get(k)==v for k,v in ENV.items()) and bool(os.environ.get("RUNNER_TEMP"))

def owned_dir(path):
    st=path.lstat()
    require(path.resolve(strict=True)==path and stat.S_ISDIR(st.st_mode)
            and st.st_uid==os.getuid() and not st.st_mode&0o077)
    return path

def work_root(frame=None,work=None):
    require(env_ok())
    root=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)/"mayos-w2k-qa"
    require(work is None or work==root)
    for p in (root,root/"records",root/"vm-B"):owned_dir(p)
    require(frame is None or frame==root/"vm-B"/"frame.png")
    return root

def read_regular(path,limit,private=False,minimum=1):
    f=os.open(path,os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(f,"rb") as stream:
        st=os.fstat(stream.fileno());require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid()
             and st.st_nlink==1 and minimum<=st.st_size<=limit and not st.st_mode&0o022
             and (not private or not st.st_mode&0o077))
        raw=stream.read(st.st_size+1)
        after=os.fstat(stream.fileno());named=path.lstat()
        require(len(raw)==st.st_size and stat.S_ISREG(named.st_mode)
                and (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)==
                    (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)==
                    (named.st_dev,named.st_ino,named.st_size,named.st_mtime_ns))
    return raw

def png_pixels(data,size,source=False):
    require(data.startswith(b"\x89PNG\r\n\x1a\n") and 32<=len(data)<=(FRAME_CAP if source else CROP_CAP))
    allowed={b"IHDR",b"IDAT",b"IEND"}
    if source:allowed|={b"sRGB",b"sBIT",b"pHYs",b"gAMA"}
    pos=8;count=0;seen_idat=False;ended=False
    while pos+12<=len(data):
        n=int.from_bytes(data[pos:pos+4],"big");k=data[pos+4:pos+8];end=pos+12+n
        require(k in allowed and end<=len(data) and (count==0)==(k==b"IHDR"))
        require(zlib.crc32(data[pos+4:end-4])&0xffffffff==int.from_bytes(data[end-4:end],"big"))
        if k==b"IHDR":
            require(n==13 and struct.unpack(">II",data[pos+8:pos+16])==size
                    and data[pos+16]==8 and data[pos+17] in ((2,6) if source else (2,)))
        elif k==b"IDAT":seen_idat=True
        elif k==b"IEND":
            require(n==0 and end==len(data) and seen_idat);ended=True;pos=end;break
        else:require(n<=12)
        count+=1;pos=end
    require(ended and pos==len(data))
    with Image.open(io.BytesIO(data)) as v:
        require(v.format=="PNG" and v.size==size and v.mode in (("RGB","RGBA") if source else ("RGB",)))
        v.verify()
    with Image.open(io.BytesIO(data)) as v:
        v.load();return v.convert("RGB")

def same_frame(path,last=None,digest=None):
    raw=read_regular(path,FRAME_CAP,minimum=32);actual=png_pixels(raw,FRAME,source=True)
    h=sha(raw)
    if last is not None:
        require(isinstance(last,Image.Image) and last.mode=="RGB" and last.size==FRAME
                and actual.tobytes()==last.tobytes())
    if digest is not None:require(ishex(digest) and h==digest)
    return actual,h

def pack_cursor(cursor):
    require(isinstance(cursor,tuple) and len(cursor)==5)
    ident,n,complete,prefix,session=cursor
    require(isinstance(ident,tuple) and len(ident)==2 and all(type(x)is int and 0<=x<(1<<64) for x in ident)
            and type(n)is int and type(complete)is int and 0<=complete<=n<4*(1<<20)
            and isinstance(prefix,bytes) and len(prefix)==32 and session=="ready")
    return {"identity":list(ident),"size":n,"complete":complete,"prefix":prefix.hex(),"session":"ready"}

def unpack_cursor(obj):
    require(isinstance(obj,dict) and set(obj)=={"identity","size","complete","prefix","session"}
            and isinstance(obj["identity"],list) and ishex(obj["prefix"]))
    cursor=(tuple(obj["identity"]),obj["size"],obj["complete"],bytes.fromhex(obj["prefix"]),obj["session"])
    require(pack_cursor(cursor)==obj)
    return cursor

def owner_positive(frame,cursor,native):
    # Reuse exact existing post-click canonical parser. Private cursor digest
    # never appears in receipt/logs. Require actual same regular UART identity.
    st=frame.with_name("guest.uart").lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1
            and not st.st_mode&0o022 and 0<=st.st_size<4*(1<<20))
    require(pack_cursor(cursor)["identity"]==[st.st_dev,st.st_ino])
    return native["GRUB"]["notice_owned_show"](native["GRUB"]["notice_service_error"](frame,cursor))

def context_ok(q,gate,diag):
    ctx=getattr(q,"diag",None)
    return (gate in GATES and isinstance(ctx,dict) and isinstance(diag,dict)
            and ctx.get("phase")=="installed" and ctx.get("stage")=="guest"
            and ctx.get("operation")=="screendump" and ctx.get("active_gate")==gate
            and ctx.get("last_gate")==("terminal-minimized" if gate=="bell" else "bell")
            and diag.get("center")=="controls" and diag.get("four-controls")==PROOF)

class Budget:
    def __init__(self,words):self.words=words;self.start=time.monotonic();self.count=0
    def check(self):
        if time.monotonic()-self.start>=MAX_SECONDS:raise BudgetExceeded
    def read(self,im,**opts):
        self.check()
        if self.count>=MAX_READS:raise BudgetExceeded
        self.count+=1;out=self.words(im,**opts);self.check();return out

def crop_bounds(im,box,bg,which,lang):
    # Native-pixel ink bounds ONLY within a single fixed source label slot.
    # Conservative single-row, light, matte, small foreground geometry.
    l,t,r,b=box;require(0<=l<r<=1920 and 0<=t<b<=1080 and r-l<=450 and b-t<=66)
    cut=im.crop(box);w,h=cut.size
    require(min(bg)>=170 and max(bg)-min(bg)<=40)
    pixels=list(cut.getdata())
    # Colored icons, photos, foreign widgets or large contrast regions are
    # outside the stock generic labels and fail closed.
    require(all(max(p)-min(p)<=60 for p in pixels))
    xy=[(i%w,i//w) for i,p in enumerate(pixels) if max(abs(x-y) for x,y in zip(p,bg))>=36]
    require(bool(xy))
    x0=min(x for x,y in xy);x1=max(x for x,y in xy)+1
    y0=min(y for x,y in xy);y1=max(y for x,y in xy)+1
    caps=({"dnd":(24,95),"sound":(15,80),"app-settings":(28,130)} if lang=="zh" else
          {"dnd":(24,145),"sound":(15,90),"app-settings":(28,155)})
    lo,hi=caps[which];require(lo<=x1-x0<=hi and 6<=y1-y0<=25)
    rows=sorted({y for x,y in xy});require(all(b-a<=3 for a,b in zip(rows,rows[1:])))
    # The label cannot touch any slot edge: avoid truncated/occluding rows.
    require(x0>=1 and x1<=w-1 and y0>=1 and y1<=h-1)
    out=(l+max(0,x0-2),t+max(0,y0-2),l+min(w,x1+2),t+min(h,y1+2))
    require(12<=out[2]-out[0]<=160 and 8<=out[3]-out[1]<=30)
    return out

def disjoint(rects):
    return all(max(a,c)>=min(u,w) or max(b,d)>=min(v,z)
               for i,(a,b,u,v) in enumerate(rects) for c,d,w,z in rects[i+1:])

def layout_plan(im,visual,native,budget):
    # Additional privacy-only checks, never used by center() acceptance.
    if not isinstance(im,Image.Image) or im.mode!="RGB" or im.size!=FRAME:return "not-eligible",None
    try:
        anchors=visual["title_boxes"](budget.read(im,lang="chi_sim+eng",psm="11",tsv=True),*FRAME)
        if len(anchors)!=1:return "title-ambiguous",None
        lang,title=anchors[0]
        if lang not in ("zh","en"):return "title-ambiguous",None
        panes=list(visual["panels"](im,title))
        if len(panes)!=1:return "pane-ambiguous",None
        pane,bg=panes[0];l,t,r,b=pane
        # Actual default source window center_placement() 426 x 500, no
        # resize/input here. Allow small WM/GTK decoration differences only.
        if not (410<=r-l<=450 and 480<=b-t<=540 and abs((l+r)/2-960)<=40
                and 240<=t<=340 and b<=880):return "unsafe-bounds",None
        arrs=list(visual["arrangements"](im,pane,bg,title,budget.check))
        if len(arrs)!=1:return "controls-ambiguous",None
        arr=arrs[0];a,c,d=arr
        if not native["classic_center_slots_are_disjoint"](pane,title,arr):return "unsafe-bounds",None
        py=min(z[1] for z in arr)-3;dy=max(z[3] for z in arr)+3
        # Exclude heading/count and content/history. Source vertically packs
        # fixed public control bar between 9px-spaced rows.
        if not (title[3]+16<=py and t+40<=py<dy<=t+140 and dy-py<=66):
            return "unsafe-bounds",None
        slots=((a[2]+1,py,c[0]-2,dy),(c[2]+1,py,d[0]-2,dy),(d[0]+4,d[1]+4,d[2]-4,d[3]-4))
        if not (disjoint(slots) and all(l<x<u<r and t<y<v<b for x,y,u,v in slots)):
            return "unsafe-bounds",None
        bp=im.getpixel((d[0]+5,d[1]+5))
        boxes=[crop_bounds(im,box,pixel,name,lang) for box,pixel,name in zip(slots,(bg,bg,bp),NAMES)]
        if not disjoint(boxes):return "unsafe-bounds",None
        budget.check()
        return "eligible",{"language":lang,"title":list(title),"pane":list(pane),"base":list(bg),
                           "arr":[list(z) for z in arr],"boxes":[list(z) for z in boxes]}
    except (BudgetExceeded,visual["FrameBudget"]):return "budget",None
    except Refused:return "unsafe-bounds",None
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.SubprocessError,csv.Error):
        return "ocr-unavailable",None

def probe_slots(im,layout,visual,native,budget):
    # Independently inspect each exact same native slot with the existing
    # OCR alternatives. No cross-slot matches, raw OCR, or acceptance use.
    states={k:"unavailable" for k in NAMES}
    if not layout:return states
    lang=layout["language"];title,pane,bg,arr=(layout[k] for k in ("title","pane","base","arr"))
    model,labels,normalize=visual["MODEL"][lang],visual["LABELS"][lang],visual["label_text"]
    try:
        crops=[]
        for padding,scale in VARIANTS:
            budget.check();cuts=visual["slots"](im,pane,bg,title,arr,padding)
            if cuts is not None:crops.append((cuts,scale))
        if not crops:return states
        read=native["classic_center_reader"](budget.read)
        for k,name in enumerate(NAMES,1):
            # Reflect the same new exact Chinese app-button representation in
            # finite diagnostic-only results, not a route to acceptance.
            if k==3 and lang=="zh":
                budget.check();tight=visual["slots"](im,pane,bg,title,arr,(2,2))
                q=native["classic_app_settings_input"](tight[3]) if tight is not None else None
                if q is not None and normalize(read(q,lang=model,psm="7"))==labels[k]:
                    states[name]="match";continue
            for cuts,scale in crops:
                budget.check();cut=cuts[k]
                q=cut if scale==1 else cut.resize((cut.width*scale,cut.height*scale),Image.Resampling.NEAREST)
                if normalize(read(q,lang=model,psm="7"))==labels[k] or (k==3 and
                      normalize(read(q,lang=model,psm="8"))==labels[k]):
                    states[name]="match";break
            else:states[name]="no-match"
    except (BudgetExceeded,OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
        pass
    return states

def helper():
    return runpy.run_path(str(Path(__file__).resolve().parent.parent/"esd-native/center-visual.py"))

def write_new(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as s:s.write(data);s.flush();os.fsync(s.fileno())

def json_bytes(obj):
    return (json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")

def collect(q,frame,notice,last,diag,gate,native):
    # Called by exact timeout catch only. No QMP actions or export here.
    match=None
    try:
        if not context_ok(q,gate,diag):finite_log("not-eligible");return
        root=work_root(frame=frame)
        if not owner_positive(frame,notice,native):finite_log("owner-unproven");return
        if not isinstance(last,Image.Image) or not native["classic_top"](last):
            finite_log("not-eligible");return
        src,h=same_frame(frame,last=last)
        visual=helper();budget=Budget(native["words"])
        status,layout=layout_plan(src,visual,native,budget)
        if status!="eligible":finite_log(status);return
        if max(abs(a-b) for a,b in zip(layout["base"],(212,208,200)))>12:
            finite_log("unsafe-bounds");return
        match=probe_slots(src,layout,visual,native,budget)
        # Verify no later frame/owner state replaced the input during OCR.
        same_frame(frame,last=last,digest=h)
        require(owner_positive(frame,notice,native))
        plan={"schema":1,"gate":gate,"frame_sha256":h,"cursor":pack_cursor(notice),
              "layout":layout}
        data=json_bytes(plan);require(len(data)<=RECEIPT_CAP)
        write_new(root/"records"/PLAN,data)
        finite_log("planned",match)
    except Refused:finite_log("not-retained",match)
    except Exception:finite_log("not-retained",match)

def export_geometry(layout):
    # Defense in depth at the export boundary, independent of tight ink
    # computation. Every stored box is wholly inside its own raw source slot.
    require(isinstance(layout,dict) and set(layout)=={"language","title","pane","base","arr","boxes"}
            and layout["language"] in ("zh","en"))
    def rect(z):
        require(isinstance(z,list) and len(z)==4 and all(type(x)is int for x in z))
        x,y,u,v=z;require(0<=x<u<=1920 and 0<=y<v<=1080)
        return z
    l,t,r,b=rect(layout["pane"]);title=rect(layout["title"])
    require(410<=r-l<=450 and 480<=b-t<=540 and abs((l+r)/2-960)<=40 and 240<=t<=340 and b<=880)
    require(isinstance(layout["base"],list) and len(layout["base"])==3 and
            all(type(x)is int and 0<=x<=255 for x in layout["base"]))
    require(isinstance(layout["arr"],list) and len(layout["arr"])==3 and
            isinstance(layout["boxes"],list) and len(layout["boxes"])==3)
    a,c,d=map(rect,layout["arr"]);boxes=list(map(rect,layout["boxes"]))
    py=min(z[1] for z in (a,c,d))-3;dy=max(z[3] for z in (a,c,d))+3
    require(l<=title[0]<title[2]<=r and t<=title[1]<title[3]<py and
            title[3]+16<=py and t+40<=py<dy<=t+140 and dy-py<=66)
    require(all(l<x<u<r and t<y<v<b for x,y,u,v in (a,c,d)))
    for z in (a,c):
        require(11<=z[2]-z[0]<=27 and 11<=z[3]-z[1]<=27 and
                abs((z[2]-z[0])-(z[3]-z[1]))<=6)
    require(75<=d[2]-d[0]<=220 and 25<=d[3]-d[1]<=60 and 4<=r-d[2]<=35
            and 4<=a[0]-l<=26 and 40<=c[0]-a[0]<=200 and c[0]-a[2]>=20
            and d[0]-c[2]>=22)
    slots=((a[2]+1,py,c[0]-2,dy),(c[2]+1,py,d[0]-2,dy),(d[0]+4,d[1]+4,d[2]-4,d[3]-4))
    require(disjoint(slots) and disjoint(boxes))
    for box,slot in zip(boxes,slots):
        require(slot[0]<=box[0]<box[2]<=slot[2] and slot[1]<=box[1]<box[3]<=slot[3] and
                12<=box[2]-box[0]<=160 and 8<=box[3]-box[1]<=30)

def strict_json(data):
    def pairs(items):
        result={}
        for k,v in items:
            require(k not in result);result[k]=v
        return result
    obj=json.loads(data.decode("ascii"),object_pairs_hook=pairs)
    require(data==json_bytes(obj))
    return obj

def make_bundle(src,layout,states,gate):
    # Each crop is raw native pixels only. Fresh image from raw byte buffer
    # avoids carrying any source PNG metadata. No full frame in this bundle.
    export_geometry(layout)
    require(gate in GATES and set(states)==set(NAMES) and all(isinstance(v,str) and v in STATES for v in states.values()))
    require(layout["language"] in ("zh","en") and len(layout["boxes"])==3)
    files={};rows={}
    for name,box in zip(NAMES,layout["boxes"]):
        x,y,u,v=box;require(0<=x<u<=1920 and 0<=y<v<=1080 and 12<=u-x<=160 and 8<=v-y<=30)
        crop=src.crop(tuple(box))
        clean=Image.frombytes("RGB",crop.size,crop.tobytes());out=io.BytesIO()
        clean.save(out,format="PNG");raw=out.getvalue()
        require(png_pixels(raw,crop.size).tobytes()==crop.tobytes())
        filename=name+".png";files[filename]=raw
        rows[name]={"sha256":sha(raw),"width":crop.width,"height":crop.height,
                    "source_box":list(box),"exact_label":states[name]}
    require(disjoint(layout["boxes"]))
    receipt={"schema":1,"diagnostic_only":True,"origin":"native QMP control label pixel crops",
             "gate":gate,"owned_show":True,"same_last_frame":True,
             "layout":"unique-disjoint-in-pane","language":layout["language"],"slots":rows}
    files[RECEIPT]=json_bytes(receipt);require(len(files[RECEIPT])<=RECEIPT_CAP)
    return files

def validate_bundle(files,src,layout,states,gate):
    export_geometry(layout)
    require(set(files)=={x+".png" for x in NAMES}|{RECEIPT})
    receipt=strict_json(files[RECEIPT])
    require(set(receipt)=={"schema","diagnostic_only","origin","gate","owned_show","same_last_frame","layout","language","slots"}
            and type(receipt["schema"]) is int and receipt["schema"]==1
            and receipt["diagnostic_only"] is receipt["owned_show"] is receipt["same_last_frame"] is True
            and receipt["origin"]=="native QMP control label pixel crops" and receipt["gate"]==gate
            and receipt["layout"]=="unique-disjoint-in-pane" and receipt["language"]==layout["language"]
            and set(receipt["slots"])==set(NAMES))
    for name,box in zip(NAMES,layout["boxes"]):
        row=receipt["slots"][name];x,y,u,v=box;size=(u-x,v-y);raw=files[name+".png"]
        require(set(row)=={"sha256","width","height","source_box","exact_label"} and row["source_box"]==list(box)
                and type(row["width"])is int and type(row["height"])is int and
                (row["width"],row["height"])==size and row["sha256"]==sha(raw)
                and row["exact_label"]==states[name] and row["exact_label"] in STATES)
        require(png_pixels(raw,size).tobytes()==src.crop(tuple(box)).tobytes())
    require(disjoint(layout["boxes"]) and files[RECEIPT]==json_bytes(receipt))

def publish_bundle(root,bundle,src,layout,states,gate):
    # Never expose a partially written output directory. All validation and
    # writes happen in a hidden fresh scratch directory first. Ubuntu/Linux
    # renameat2(RENAME_NOREPLACE) makes the final exact directory atomic and
    # refuses preexisting targets, even an empty one; no fallback overwrite.
    import ctypes
    validate_bundle(bundle,src,layout,states,gate)
    pending=root/("."+OUT+".pending");dest=root/OUT
    require(not os.path.lexists(dest) and not os.path.lexists(pending))
    pending.mkdir(mode=0o700);owned_dir(pending);before=pending.stat()
    renamed=False
    try:
        for name in sorted(bundle):write_new(pending/name,bundle[name])
        require(set(x.name for x in pending.iterdir())==set(bundle))
        readback={name:read_regular(pending/name,RECEIPT_CAP if name==RECEIPT else CROP_CAP,private=True)
                  for name in bundle}
        validate_bundle(readback,src,layout,states,gate)
        libc=ctypes.CDLL(None,use_errno=True)
        rename=libc.renameat2
        rename.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
        rename.restype=ctypes.c_int
        require(rename(-100,os.fsencode(pending),-100,os.fsencode(dest),1)==0)
        renamed=True
        st=owned_dir(dest).stat()
        require((st.st_dev,st.st_ino)==(before.st_dev,before.st_ino)
                and set(x.name for x in dest.iterdir())==set(bundle))
        readback={name:read_regular(dest/name,RECEIPT_CAP if name==RECEIPT else CROP_CAP,private=True)
                  for name in bundle}
        validate_bundle(readback,src,layout,states,gate)
    finally:
        # Best effort cleanup only our own hidden pending inode and exact
        # expected names; never remove or overwrite any preexisting output.
        if not renamed:
            try:
                st=owned_dir(pending).stat()
                if (st.st_dev,st.st_ino)==(before.st_dev,before.st_ino):
                    for name in bundle:
                        child=pending/name
                        if os.path.lexists(child):child.unlink()
                    pending.rmdir()
            except (OSError,Refused):pass

def verify(work,native):
    import sys
    states=None
    try:
        root=work_root(work=work);frame=root/"vm-B"/"frame.png"
        plan=strict_json(read_regular(root/"records"/PLAN,RECEIPT_CAP,private=True))
        require(isinstance(plan,dict) and set(plan)=={"schema","gate","frame_sha256","cursor","layout"}
                and type(plan["schema"])is int and plan["schema"]==1 and plan["gate"] in GATES)
        cursor=unpack_cursor(plan["cursor"]);require(owner_positive(frame,cursor,native))
        src,h=same_frame(frame,digest=plan["frame_sha256"]);require(native["classic_top"](src))
        visual=helper();budget=Budget(native["words"])
        status,layout=layout_plan(src,visual,native,budget)
        if status!="eligible":finite_log(status,stream=sys.stderr);return False
        require(layout==plan["layout"] and max(abs(a-b) for a,b in zip(layout["base"],(212,208,200)))<=12)
        states=probe_slots(src,layout,visual,native,budget)
        same_frame(frame,last=src,digest=h);require(owner_positive(frame,cursor,native))
        bundle=make_bundle(src,layout,states,plan["gate"])
        publish_bundle(root,bundle,src,layout,states,plan["gate"])
        finite_log("verified",states,stream=sys.stderr);return True
    except Exception:finite_log("not-retained",states,stream=sys.stderr);return False

if __name__=="__main__":
    import sys
    # Stdout is one fixed boolean only; shell sets workflow output only on it.
    try:
        ok=(len(sys.argv)==3 and sys.argv[1]=="--verify" and
            verify(Path(sys.argv[2]),runpy.run_path(str(Path(__file__).with_name("native.py")))))
    except Exception:ok=False
    print("true" if ok else "false")
