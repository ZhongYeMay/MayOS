"""Review-only W2K native test entry, with unchanged R1 isolation/lifecycle.
Only the real QEMU scanout and positive production serial markers qualify.
No screenshots of credential entry, no user artwork, no real disks.
"""
from pathlib import Path
import fcntl, hashlib, json, os, re, runpy, secrets, shutil, stat, subprocess as sp, sys, time
from collections import Counter
from PIL import Image, ImageOps
sig=runpy.run_path(str(Path(__file__).with_name("visual.py")))["signed"]

legacy=runpy.run_path(str(Path(__file__).resolve().parent.parent/"esd-native/native-session.py"))
need=legacy["need"]; sha=legacy["sha"]; region=legacy["region"]; at=legacy["at"]
words=legacy["words"]; compact=legacy["compact"]; shot=legacy["shot"]
page=legacy["page"]; primary=legacy["primary"]; wait_serial=legacy["wait_serial"]
GRUB=legacy["RELEASE_GATE"]
SOURCE="1aedebc69363316328758796ab827986201cf5880abf1f77f476b3b9bcd46ca3"
TREE="496f5ed7c29b0a8de85a08ffea74a729d87e1b6c"
VARIANT="W2K-classic-linux-esd"
OOBE=("welcome","account","language","time","network","appearance","pointer","updates","review","saved")
OOBE_TITLE=dict(zip(OOBE,("欢迎使用mayos","确认本地账户","选择桌面语言","日期与时间","网络与隐私","桌面外观","指针与窗口","系统更新","核对首次设置","设置完成")))
NAMES_A=("installer-welcome","installer-partition","installer-confirm")
NAMES_B=tuple("oobe-"+x for x in OOBE if x!="account")+("desktop","about","appearance","linux-shell","notification")
GATES=frozenset(NAMES_A+NAMES_B+("owned-disk","permission","menu-category","menu","shell-ready","terminal-minimize-ready","terminal-minimized","bell","power"))

# The old D86/B6 installed UART gate intentionally permits only its shorter
# OOBE route. This reviewed W2K route requires all ten production events.
# Keep the shared legacy helper and gates unchanged, use its exact canonical
# journal envelope and bounded complete-line parser; add only the six fixed
# source-defined events for this exact owned W2K no-ISO phase.
W2K_SERIAL_GATES=frozenset("MayOS OOBE: "+step for step in OOBE)|frozenset((
    "MayOS: desktop ready","MayOS Linux desktop: requesting power off via logind"))
W2K_NEW_SERIAL_GATES=W2K_SERIAL_GATES-legacy["INSTALLED_SERIAL_GATES"]
W2K_CI_CONTEXT={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS",
    "GITHUB_REF":"refs/heads/ci/mayos-w2k-native-qa22-focus-close","GITHUB_EVENT_NAME":"push",
    "RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1",
    "MAYOS_QA_BOTH_PHASES":"approved","MAYOS_PUBLIC_QA_NO_EASTER_ART":"1"}

def w2k_installed_record(line,positive):
    if positive not in W2K_SERIAL_GATES:return False
    if positive in legacy["INSTALLED_SERIAL_GATES"]:
        return legacy["installed_record"](line,positive)
    if line==positive:return True
    m=legacy["INSTALLED_CONSOLE_RECORD"].fullmatch(line.encode("utf-8"))
    if m is None or m[4]!=positive.encode("ascii") or int(m[3])>2147483647:return False
    return m[1] is None or m[1]==f"{int(m[1]):5d}".encode("ascii")

def wait_installed(serial,positive,cursor,timeout):
    need(all(os.environ.get(k)==v for k,v in W2K_CI_CONTEXT.items()) and
         bool(os.environ.get("RUNNER_TEMP")) and isinstance(serial,Path) and
         positive in W2K_SERIAL_GATES and type(cursor) is int and cursor>=0,
         "installed serial gate is for the exact reviewed W2K phase B only")
    work=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)/"mayos-w2k-qa"
    phase=work/"vm-B"
    need(serial==phase/"guest.uart","not the owned W2K phase B UART")
    for folder in (work,phase):
        info=folder.lstat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid==os.getuid() and
             not info.st_mode&0o077 and folder.resolve(strict=True)==folder,
             "unsafe W2K installed phase directory")
    end=time.monotonic()+timeout
    data=b""
    identity=None
    while time.monotonic()<end:
        st=legacy["regular"](serial)
        need(st.st_uid==os.getuid() and st.st_nlink==1 and not st.st_mode&0o022,
             "unsafe W2K installed UART owner or link")
        # The existing B6 reader takes a bounded, regular, no-follow,
        # nonblocking snapshot and checks stable inode/observed length.
        got=GRUB["notice_uart"](phase/"frame.png")
        need(got is not None,"unsafe or excessive UART")
        seen,data=got
        current=legacy["regular"](serial)
        need(seen==(st.st_dev,st.st_ino)==(current.st_dev,current.st_ino) and
             (identity is None or seen==identity) and current.st_uid==os.getuid() and
             current.st_nlink==1 and not current.st_mode&0o022,
             "W2K installed UART identity changed")
        identity=seen
        need(cursor<=len(data)<4*legacy["MIB"] and (cursor==0 or data[cursor-1:cursor]==b"\n"),
             "installed UART shrank, exceeded bound or lost record boundary")
        need(b"MAYOS_INSTALL_FAILED=" not in data and b"MayOS OOBE: save failed" not in data,
             "genuine native stage returned failure")
        for offset,line in legacy["installed_lines"](data,cursor):
            if w2k_installed_record(line,positive):return offset
        time.sleep(.4)
    # Keep the legacy finite non-acceptance diagnostic; never print UART text.
    flags=tuple(label+"="+("seen" if any(legacy["installed_record"](line,message)
                for _,line in legacy["installed_lines"](data,0)) else "missing")
                for label,message in legacy["INSTALLED_BOOT_DIAG"])
    print("Installed boot diagnostic (non-acceptance): "+" ".join(flags),flush=True)
    raise ValueError("native stage did not become ready: "+positive)
def colors(im,box):
    return Counter(im.crop(region(*box)).getdata())
def text(im,box=None,lang="chi_sim+eng",psm="6"):
    return compact(words(im,region(*box) if box else None,lang,psm))
def classic(im,box=(228,125,1052,565)):
    # Exact production colors, bevel edges and active blue-to-light-blue gradient.
    c=colors(im,box)
    return (c[(212,208,200)]>3000 and c[(128,128,128)]>32 and
            c[(64,64,64)]>32 and c[(255,255,255)]>300 and
            sum(v for k,v in c.items() if 8<=k[0]<=170 and 32<=k[1]<=206 and
                100<=k[2]<=244 and 45<=k[2]-k[0]<=145)>700)
def classic_bottom(im):
    if im.size!=(1920,1080) or im.mode!="RGB":return False
    c=colors(im,(0,677,1280,720))
    # Exact integrated classic bottom-bar production colours, white bevel,
    # independently bound Start, bell (its two exact source states) and power.
    return (c[(212,208,200)]>40000 and c[(255,255,255)]>900 and
        colors(im,(512,677,690,680))[(255,255,255)]>=240 and
        sig(im,"taskbar-start") and sig(im,"taskbar-power") and
        (sig(im,"taskbar-bell") or sig(im,"taskbar-bell-missed")))
def oobe_frame(im,step):
    return classic(im) and OOBE_TITLE[step] in text(im,(290,150,850,191),"chi_sim+eng","7")
def installer_welcome(im):
    return classic(im) and sig(im,"iw-title") and sig(im,"iw-action")
def owned_disk(im,picked):
    v=("media32-picked","vda-picked","radio-picked") if picked else ("media32","vda","radio")
    return classic(im) and sig(im,"id-title") and all(sig(im,n) for n in v)
def partition(im):
    return classic(im) and sig(im,"part-title") and sig(im,"home1024")
def auth_target(im):
    return classic(im) and all(sig(im,n) for n in ("confirm-title","confirm-size","confirm-path","confirm-home"))
def danger(im):
    # Exact shape of the red ink of enabled 开始安装, not solid red rectangle.
    return sig(im,"start-red")
def awaiting_consent(im):
    return auth_target(im) and sig(im,"check-false") and sig(im,"field-empty") and not danger(im)
def permitted(im):
    # The entire input interior: exactly INSTALL vda (case-sensitive),
    # optionally its native one-pixel active-field caret. Not a substring.
    return (auth_target(im) and sig(im,"check-true") and danger(im) and
            (sig(im,"field-active") or sig(im,"field-unfocused")))
def wait_frame(q,frame,check,seconds=60,*,gate):
    need(gate in GATES,"unknown private candidate scanout gate")
    q.diag["active_gate"]=gate
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:im=shot(q,frame)
        except legacy["PendingScanout"]:
            time.sleep(.75);continue
        if check(im):
            q.diag["last_gate"]=gate;q.diag["active_gate"]="none"
            return im
        time.sleep(.75)
    raise ValueError("genuine 1080p candidate visual proof missing: "+gate)
def park(q):
    # Move the guest's real pointer off verified fields; no buttons/contact
    # and no alteration of the original captured pixels.
    q.call("input-send-event",{"events":[
        {"type":"abs","data":{"axis":"x","value":round(1850*32767/1919)}},
        {"type":"abs","data":{"axis":"y","value":round(950*32767/1079)}}]})
def keep(frame,phase,caps,name):
    need(name in (NAMES_A if phase=="a" else NAMES_B) and name not in caps,"unknown or duplicate capture")
    dst=frame.parent/(name+".png")
    need(not dst.exists(),"capture already exists")
    shutil.copyfile(frame,dst)
    caps[name]={"sha256":sha(dst),"width":1920,"height":1080,"origin":"QMP screendump PNG"}
def installer(q,s,frame):
    caps={}
    GRUB["boot_release"](q,s)
    wait_serial(s,"MAYOS_INSTALL_PAGE=welcome",360)
    wait_frame(q,frame,installer_welcome,gate="installer-welcome")
    keep(frame,"a",caps,"installer-welcome")
    q.key("ret");page(s,"preferences")
    primary(q);page(s,"media");wait_serial(s,"MAYOS_INSTALL_READY=media",360)
    primary(q);page(s,"disks")
    wait_frame(q,frame,lambda im:owned_disk(im,False),gate="owned-disk")
    at(q,489,290)
    wait_frame(q,frame,lambda im:owned_disk(im,True),gate="owned-disk")
    primary(q);page(s,"check")
    wait_serial(s,"MAYOS_INSTALL_READY=check",780)
    primary(q);page(s,"partition")
    wait_frame(q,frame,partition,gate="installer-partition")
    keep(frame,"a",caps,"installer-partition")
    primary(q);page(s,"account")
    # Never request screendump while on account page, and do not export UART.
    secret="".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(20))
    try:
        q.type(secret);q.key("ret");q.type(secret);q.key("ret");page(s,"summary")
    finally:del secret
    primary(q);page(s,"permission");park(q)
    before=wait_frame(q,frame,awaiting_consent,gate="permission")
    old=before.crop(region(454,371,467,384)).tobytes()
    q.key("spc");q.key("tab");q.type("INSTALL vda")
    wait_frame(q,frame,lambda im:permitted(im) and im.crop(region(454,371,467,384)).tobytes()!=old,gate="installer-confirm")
    keep(frame,"a",caps,"installer-confirm")
    q.zero_writes()
    primary(q);page(s,"writing",50)
    wait_serial(s,"MAYOS_INSTALL_READY=done",1200)
    page(s,"done");primary(q)
    return {"media_verified":True,"blank_disk_checked":True,"explicit_native_confirmation":True,"zero_prior_write":True,
            "captures":caps}
ABOUT_FIELDS=(((1085,161,1242,207),"0.5.4"),
              ((779,344,1201,370),"linux6.12.122+deb13-amd64"),
              ((779,385,1201,411),"x86_64"))
def exact_x11(im):
    # Full native value field includes blank remainder. Independently require
    # three exact complete reads on its same tight token, no substitutions.
    if not sig(im,"about-session-complete"):return False
    crop=im.crop(region(782,427,809,449))
    up=crop.resize((crop.width*2,crop.height*2),Image.Resampling.NEAREST)
    # Calibration reproduced these exact raw OCR strings; require byte-for-
    # byte output including the line ending, without even whitespace/case repair.
    return all(words(z,None,"eng",psm)==expected
               for z,psm,expected in ((crop,"7","X11\n"),(crop,"8","x11\n"),(up,"8","x11\n")))
def about(im):
    # All four independent production fields on the SAME native scanout.
    return (classic(im) and classic_bottom(im) and
            all(compact(words(im,region(*box),"eng","7"))==expected
                for box,expected in ABOUT_FIELDS) and exact_x11(im))
def default_desktop(im):
    c=colors(im,(10,80,1270,610))
    return (classic_bottom(im) and c[(0,0,0)]>1200000 and sig(im,"desktop-logo") and
            im.crop(region(0,0,1280,32)).getextrema()==((0,0),(0,0),(0,0)))
DESKTOP_DIAG_FIELDS=("format","factory-black","wordmark","top-black","bar-panel",
                     "bar-highlight","bar-bevel","start","power","bell-normal","bell-missed")

def fixed_desktop_failure(im):
    """Closed finite non-acceptance hint from an existing rejected RGB frame."""
    status=dict.fromkeys(DESKTOP_DIAG_FIELDS,"unavailable")
    try:
        if isinstance(im,Image.Image):
            eligible=im.size==(1920,1080) and im.mode=="RGB"
            status["format"]="yes" if eligible else "no"
            if eligible:
                c=colors(im,(0,677,1280,720))
                observed=(
                    colors(im,(10,80,1270,610))[(0,0,0)]>1200000,
                    sig(im,"desktop-logo"),
                    im.crop(region(0,0,1280,32)).getextrema()==((0,0),(0,0),(0,0)),
                    c[(212,208,200)]>40000,
                    c[(255,255,255)]>900,
                    colors(im,(512,677,690,680))[(255,255,255)]>=240,
                    sig(im,"taskbar-start"),
                    sig(im,"taskbar-power"),
                    sig(im,"taskbar-bell"),
                    sig(im,"taskbar-bell-missed"))
                if len(observed)!=len(DESKTOP_DIAG_FIELDS)-1 or not all(type(v) is bool for v in observed):
                    raise ValueError("invalid fixed diagnostic state")
                status.update((k,"yes" if v else "no") for k,v in zip(DESKTOP_DIAG_FIELDS[1:],observed))
    except Exception:
        status=dict.fromkeys(DESKTOP_DIAG_FIELDS,"unavailable")
    return "QA desktop fixed diagnostics (not acceptance): "+" ".join(k+"="+status[k] for k in DESKTOP_DIAG_FIELDS)

def wait_desktop(q,frame):
    last_rejected=None
    def original(im):
        nonlocal last_rejected
        accepted=default_desktop(im)
        if not accepted:last_rejected=im
        return accepted
    try:
        return wait_frame(q,frame,original,gate="desktop")
    except ValueError as exc:
        if str(exc)=="genuine 1080p candidate visual proof missing: desktop":
            print(fixed_desktop_failure(last_rejected),flush=True)
        raise
    finally:
        last_rejected=None

def menu_category(im):
    return classic_bottom(im) and sig(im,"category-mayos")
def menu_about(im):
    return classic_bottom(im) and sig(im,"about-menu")
def appearance_entry(im):
    # The classic Control Panel clickable category is 桌面外观.
    return about(im) and sig(im,"personal-entry")
def appearance(im):
    return classic(im) and classic_bottom(im) and all(sig(im,n) for n in ("appearance-tab","appearance-caption","appearance-name","appearance-thumb"))
def shell(im,ready=False):
    if not classic(im,(278,130,1002,580)) or colors(im,(320,230,960,510))[(0,0,0)]<300000:return False
    if not ready:return sig(im,"mayshell-tab") and sig(im,"pre-active")
    if not all(sig(im,n) for n in ("pty-tabs","ordinary-footer","prompt")):return False
    # The unprivileged PTY prompt is fixed by linux_pty.c: "mayos$ ".
    # Require nothing else on the first row and all later command rows.
    # The only permissible nonblack after '$' is the exact native caret.
    rest=im.crop(region(350,200,969,224))
    ext=rest.getbbox()
    if ext is not None:
        # QMP/MaySurface use floor mapping; this is NOT approximate rounding.
        edge=lambda x:(3*x+1)//2
        l,t=region(350,200,969,224)[:2]
        expected=tuple(edge(v)-(l if i%2==0 else t) for i,v in enumerate((357,204,363,218)))
        if ext!=expected or rest.crop(ext).getextrema()!=((255,255),)*3:return False
    return im.crop(region(308,224,969,546)).getbbox() is None
def classic_bell(im):
    return classic_bottom(im) and all(sig(im,n) for n in ("bell-title","bell-failed","bell-open"))
def power(im):
    return classic_bottom(im) and all(sig(im,n) for n in ("power-title","power-warn","power-off"))

# On actual notification-stage timeout only: no raw UART, OCR text, title/payload,
# image, paths, process IDs or arbitrary service/exception words leave this helper.
NOTICE_STATE_FIELDS=("session","show-client","show-server","show-window","daemon")
NOTICE_SESSION_VALUES=frozenset(("ready","privileged","no-display","no-bus","not-installed","child-exited",
    "other-owner","timed-out","bus-unavailable","unavailable","not-seen"))
NOTICE_STAGE_VALUES=frozenset(("top","controls","pane","marker","all-visible","not-checked"))
NOTICE_CONTROL_VALUES=frozenset(("no-native-frame","no-exact-title","exact-title","pane","no-pane",
    "chrome","no-chrome","slots","no-slots","same-language-four","scale-1","scale-2","scale-3",
    "psm-7","psm-8","no-four","budget","ocr-unavailable","unrecognized","not-checked"))
NOTICE_FOCUS_VALUES=frozenset(("center-label","terminal-label","other-or-unreadable","unavailable"))
def finite_notice_value(value,allowed,fallback="unavailable"):
    return value if isinstance(value,str) and value in allowed else fallback

def fixed_notice_state(value):
    """The existing B6 reader supplies bounded known event states. Re-check
    its exact shape/values before emitting so raw content cannot escape."""
    roles=GRUB["NOTICE_EVENTS"]
    unknown="unavailable "+" ".join(k+"=unavailable" for k in NOTICE_STATE_FIELDS)
    if not isinstance(value,str) or len(value)>1024:return unknown
    fields=value.split()
    if len(fields)!=6 or fields[0] not in ("seen","not-seen","unavailable"):return unknown
    parsed={}
    for f,expected in zip(fields[1:],NOTICE_STATE_FIELDS):
        k,sep,v=f.partition("=")
        if not sep or k!=expected:return unknown
        tokens=v.split(",")
        allowed=(NOTICE_SESSION_VALUES if k=="session" else
                 frozenset(x.decode("ascii") for x in roles[k.encode("ascii")])|{"unavailable","not-seen"})
        if len(tokens)!=len(set(tokens)) or not all(x in allowed for x in tokens):return unknown
        if k=="session" and len(tokens)!=1:return unknown
        if any(x in ("not-seen","unavailable") for x in tokens) and len(tokens)!=1:return unknown
        parsed[k]=",".join(tokens)
    return fields[0]+" "+" ".join(k+"="+parsed[k] for k in NOTICE_STATE_FIELDS)

def print_notice_diagnostic(frame,notice,im,diag):
    # No new QMP capture or guest input. The prior owned frame (if any) is
    # read once by the bounded, finite existing focus hint; no image is saved.
    evidence=fixed_notice_state(GRUB["notice_service_error"](frame,notice))
    telemetry="yes" if GRUB["notice_owned_show"](evidence) else "no"
    try:focus=GRUB["notice_focus_hint"](im,words,compact)
    except (ValueError,OSError,TypeError,sp.SubprocessError):focus="unavailable"
    focus=finite_notice_value(focus,NOTICE_FOCUS_VALUES)
    controls=diag.get("four-controls","not-checked")
    if not isinstance(controls,str) or len(controls)>120:controls="unavailable"
    else:
        values=controls.split(",")
        controls=",".join(finite_notice_value(v,NOTICE_CONTROL_VALUES,"unrecognized") for v in values[:6])
    checked=lambda k:finite_notice_value(diag.get(k),frozenset(("yes","no","not-checked")))
    print("QA notification fixed diagnostics (not acceptance): center="+finite_notice_value(diag.get("center"),NOTICE_STAGE_VALUES)+
          " four-controls="+controls+" owned-show="+checked("owned-show")+" native-open="+checked("native-open")+
          " focus="+focus+" owned-telemetry="+telemetry+" uart="+evidence,flush=True)

def classic_center_reader(read):
    # Preserve the legacy geometry, exact four same-language labels and
    # every original OCR read. For a failed small Chinese line read only,
    # take one bounded alternate OCR read of the SAME native slot pixels.
    # Pango/Cairo's real small CJK glyphs can merge under the legacy
    # nearest-neighbor path: exact source 勿扰模式 -> 勿抗模式 at 12px.
    # Contrast-preserving bilinear 2x + fixed blank border + PSM6 recovers
    # the full string. No expected characters are injected or substituted.
    labels=frozenset(("通知中心","勿扰模式","提示音","按应用设置"))
    normalized=lambda text: re.sub(r"\s+","",text).lower().rstrip("….，。、,")
    added=0
    begin=time.monotonic()
    def words_from_same_slot(crop,**opts):
        nonlocal added
        text=read(crop,**opts)
        if (opts!={"lang":"chi_sim","psm":"7"} or normalized(text) in labels
            or added>=6 or time.monotonic()-begin>=15
            or not isinstance(crop,Image.Image) or crop.mode!="RGB"
            or not (12<=crop.width<=160 and 8<=crop.height<=40)):
            return text
        gray=ImageOps.grayscale(crop)
        lo,hi=gray.getextrema()
        if hi-lo<36:return text
        w,h=gray.size
        if sum(gray.getpixel(z)>=128 for z in ((0,0),(w-1,0),(0,h-1),(w-1,h-1)))<3:
            return text
        line=ImageOps.autocontrast(gray)
        line=line.resize((2*w,2*h),Image.Resampling.BILINEAR)
        line=ImageOps.expand(line,border=10,fill=255)
        added+=1
        if time.monotonic()-begin>=15:return text
        alternate=read(line,lang="chi_sim",psm="6")
        # The existing slot checker must still compare this raw OCR result to
        # its own exact expected label; different known label stays wrong.
        return alternate if normalized(alternate) in labels else text
    return words_from_same_slot

def classic_center_slots_are_disjoint(panel,title,arr):
    # Match the pinned legacy slots() bounds exactly. Enforce every full
    # physical slot stays inside this pane and is distinct/nonoverlapping.
    l,t,r,b=panel;a,c,d=arr
    py=min(z[1] for z in arr)-3;dy=max(z[3] for z in arr)+3
    rects=((max(l+2,title[0]-8),max(t+1,title[1]-8),min(r-2,title[2]+9),min(b-1,title[3]+9)),
           (a[2]+1,py,c[0]-2,dy),(c[2]+1,py,d[0]-2,dy),(d[0]+4,d[1]+4,d[2]-4,d[3]-4))
    if not all(l<=x<u<=r and t<=y<v<=b for x,y,u,v in rects):return False
    return not any(max(x,a)<min(u,c) and max(y,b)<min(v,d)
                   for i,(x,y,u,v) in enumerate(rects) for a,b,c,d in rects[i+1:])

def classic_app_settings_input(crop):
    # Actual QA8 native 81x17 right button label read as 技应用设置 with
    # the original CI OCR5.3.4, while native 1x grayscale + 10px blank
    # margin reads the full exact label 按应用设置… . Do not rescale,
    # map characters or accept partial results. The caller owns the same
    # bounded, disjoint button slot and crops its ink with (2,2) padding.
    if not isinstance(crop,Image.Image) or crop.mode!="RGB":return None
    if not (28<=crop.width<=160 and 8<=crop.height<=30):return None
    gray=ImageOps.grayscale(crop);w,h=gray.size
    lo,hi=gray.getextrema()
    if hi-lo<36:return None
    # The complete native line has visible light margin on all four sides;
    # clipped text, another control or a uniform image cannot qualify.
    if min(min(gray.crop(box).getextrema()) for box in
           ((0,0,w,1),(0,h-1,w,h),(0,0,1,h),(w-1,0,w,h)))<170:return None
    return ImageOps.expand(gray,border=10,fill=255)

def classic_exact_four(crops,lang,visual,read,check,app_crop=None):
    # Each independent label is allowed the original OCR scale/padding
    # variants of its own already bounded native pixels. Never carry a match
    # to another arrangement, pane, title, language, frame, or slot.
    model,labels,normalize=visual["MODEL"][lang],visual["LABELS"][lang],visual["label_text"]
    for k,expected in enumerate(labels):
        # One additional bounded actual Chinese right-slot read, before
        # exhausting the old alternatives, charged to the same frame budget.
        if k==3 and lang=="zh":
            check();q=classic_app_settings_input(app_crop)
            if q is not None and normalize(read(q,lang=model,psm="7"))==expected:continue
        for cuts,scale in crops:
            check()
            cut=cuts[k]
            q=cut if scale==1 else cut.resize((cut.width*scale,cut.height*scale),Image.Resampling.NEAREST)
            if normalize(read(q,lang=model,psm="7"))==expected:break
            if k==3 and normalize(read(q,lang=model,psm="8"))==expected:break
        else:return False
    check()
    return True

def classic_center_pixels(im,words):
    # Keep the inherited B6 helper bytes pinned and reuse all its geometry,
    # native-pixel crops, candidate ordering, exact labels and frame limits.
    # The guest installs WQY Micro Hei with no Noto CJK, and the usual
    # Sans 10 at 96dpi is 13.333px. The real font component shows title/
    # sound/app exact at one old variant and DND exact at another; requiring
    # all independent fields to use the same OCR magnification falsely fails.
    import csv
    visual=runpy.run_path(str(Path(__file__).resolve().parent.parent/"esd-native/center-visual.py"))
    FrameBudget=visual["FrameBudget"]
    if im is None or getattr(im,"size",None)!=visual["FRAME"]:return False,("no-native-frame",)
    begin=time.monotonic();calls=0
    def check():
        if time.monotonic()-begin>=visual["FRAME_SECONDS"]:raise FrameBudget
    def read_ocr(image,**opts):
        nonlocal calls
        check()
        if calls>=visual["MAX_OCR_CALLS"]:raise FrameBudget
        calls+=1
        result=words(image,**opts)
        check()
        return result
    # Even QA6 alternate OCR reads now count toward the SAME 24-read /
    # 18-second legacy budget, not an additional allowance.
    read_slot=classic_center_reader(read_ocr)
    found_panel=found_controls=found_slots=False
    try:
        rgb=im.convert("RGB")
        anchors=visual["title_boxes"](read_ocr(rgb,lang="chi_sim+eng",psm="11",tsv=True),*rgb.size)
        if not anchors:return False,("no-exact-title",)
        if len(anchors)>visual["MAX_TITLE_ANCHORS"]:raise FrameBudget
        np=na=0
        for lang,title in anchors:
            check()
            for pane,base in visual["panels"](rgb,title):
                check();np+=1
                if np>visual["MAX_PANELS"]:raise FrameBudget
                found_panel=True
                candidates=list(visual["arrangements"](rgb,pane,base,title,check))
                candidates.sort(key=lambda z:(abs(z[0][0]-pane[0]-12),
                    abs((z[0][2]-z[0][0])-(z[1][2]-z[1][0]))+abs((z[0][3]-z[0][1])-(z[1][3]-z[1][1])),
                    abs(z[0][1]-z[1][1])))
                for arr in candidates[:3]:
                    check();na+=1
                    if na>visual["MAX_ARRANGEMENTS"]:raise FrameBudget
                    found_controls=True
                    if not classic_center_slots_are_disjoint(pane,title,arr):continue
                    # These are the exact original variants; each is a crop
                    # from this same fixed actual layout in this same frame.
                    crops=[]
                    for padding,scale in (((3,6),1),((3,3),1),((4,7),2),((3,3),2),((4,7),3)):
                        check()
                        cuts=visual["slots"](rgb,pane,base,title,arr,padding)
                        if cuts is not None:crops.append((cuts,scale))
                    if not crops:continue
                    found_slots=True
                    # Same title/pane/arrangement and exact same legacy physical
                    # button rect/ink threshold36, only a 2px margin crop.
                    app_crop=None
                    if lang=="zh":
                        check();tight=visual["slots"](rgb,pane,base,title,arr,(2,2))
                        if tight is not None:app_crop=tight[3]
                    if classic_exact_four(crops,lang,visual,read_slot,check,app_crop):
                        return True,("exact-title","pane","chrome","same-language-four")
    except FrameBudget:return False,("budget",)
    except (OSError,ValueError,TypeError,sp.SubprocessError,csv.Error):return False,("ocr-unavailable",)
    return False,("exact-title","pane" if found_panel else "no-pane",
                  "chrome" if found_controls else "no-chrome",
                  "slots" if found_slots else "no-slots","no-four")

def center(im,diagnostics=None):
    # Observe exact same acceptance decisions, no pixel/label/scope change.
    def stage(label):
        if diagnostics is not None:diagnostics["center"]=label
    stage("top")
    if not classic_bottom(im):return False
    stage("controls")
    # Unchanged B6 checker requires exact GTK title, coherent pane, aligned
    # 4 controls in one language. Do not combine different windows: insist
    # on one content title with one physical pane (±2px sampled margins).
    matched,proof=classic_center_pixels(im,words)
    if diagnostics is not None:
        finite=frozenset(("no-native-frame","no-exact-title","exact-title","pane","no-pane",
            "chrome","no-chrome","slots","no-slots","same-language-four","scale-1",
            "scale-2","scale-3","psm-7","psm-8","no-four","budget","ocr-unavailable"))
        diagnostics["four-controls"]=",".join(v if isinstance(v,str) and v in finite else "unrecognized" for v in (proof[:6] if isinstance(proof,(tuple,list)) else ("unrecognized",)))
    if not matched:return False
    stage("pane")
    visual=runpy.run_path(str(Path(__file__).resolve().parent.parent/"esd-native/center-visual.py"))
    import csv,io
    raw=words(im,lang="chi_sim+eng",tsv=True,psm="11")
    panes=[(box,title) for _lang,title in visual["title_boxes"](raw,1920,1080)
           for box,_fill in visual["panels"](im,title)]
    if not panes or len({title for _,title in panes})!=1:return False
    panel,title=panes[0]
    if any(max(abs(a-b) for a,b in zip(panel,p))>2 for p,_ in panes):return False
    stage("marker")
    # QA14: the original broad sparse OCR reproducibly misses exact
    # rasterized source-font marker ink and can misread near tokens. Use
    # one complete bounded native line from this SAME positively identified
    # pane/scanout, no guest trace, templates, guessed coordinates or OCR
    # character repair. All native/nearest reads must agree on one exact word.
    matched=runpy.run_path(str(Path(__file__).with_name("marker_visible.py")))["marker_visible"](im,panel,title,words)
    if matched:stage("all-visible")
    return matched
# Actual focused native app name is derived from the focused client's WM_CLASS
# by x11_menu_refresh() -> menu_label(MENU_APP) -> classic_taskbar().
# Exact production RGB component, independently matched on the QA21 native
# successful preview. No new screenshot or metadata is exported.
FOCUS_MENU_RECT=(110,688,246,710)
NOTICE_FOCUS_SHA="73d938e4a8ba2adb977699e6b8768cb7f7bb4db3853b8c50068bd4817f4d2638"
APPEARANCE_FOCUS_SHA="42cbfed415e9a589188335da9d6a572156dcb44b0fa7c25949aa9d13b745fddf"
APPEARANCE_ACTIVE_TITLE_SHA="64a2ad2568ea2d2aa7836385a898fa37cd008f70004866cd67583a14622029d7"
APPEARANCE_RESTORE_RECTS=(FOCUS_MENU_RECT,(455,45,1195,63),(500,185,770,480))

def focus_menu_rgb(im):
    if im.mode!="RGB" or im.size!=(1920,1080):return None
    return hashlib.sha256(im.crop(region(*FOCUS_MENU_RECT)).tobytes()).hexdigest()

def notification_focused(im):
    return classic_bottom(im) and focus_menu_rgb(im)==NOTICE_FOCUS_SHA

def appearance_restore_key(im):
    if not appearance(im) or focus_menu_rgb(im)!=APPEARANCE_FOCUS_SHA:return None
    result=tuple(hashlib.sha256(im.crop(region(*rect)).tobytes()).hexdigest()
                 for rect in APPEARANCE_RESTORE_RECTS)
    return result if result[1]==APPEARANCE_ACTIVE_TITLE_SHA else None

def desktop(q,s,frame):
    cursor=0;caps={}
    for step in OOBE:
        cursor=wait_installed(s,"MayOS OOBE: "+step,cursor,360)
        # Account acknowledgement is still serial-confirmed, never captured.
        if step!="account":
            gate="oobe-"+step
            wait_frame(q,frame,lambda im:oobe_frame(im,step),gate=gate)
            keep(frame,"b",caps,gate)
        q.key("ret") # actual default step-by-step, not historical quick path
    cursor=wait_installed(s,"MayOS: desktop ready",cursor,130)
    park(q)  # Move the actual guest pointer off the exact factory wordmark.
    wait_desktop(q,frame);keep(frame,"b",caps,"desktop")
    at(q,180,698)  # bottom menu button after positive bare desktop
    park(q)
    wait_frame(q,frame,menu_category,gate="menu-category")
    at(q,150,520)  # exact MayOS category in actual classic menu
    park(q)
    wait_frame(q,frame,menu_about,gate="menu")
    at(q,150,520)  # independently verified 关于 MayOS row
    wait_frame(q,frame,about,gate="about");keep(frame,"b",caps,"about")
    wait_frame(q,frame,appearance_entry,gate="appearance")
    at(q,87,340)  # exact source Control Panel 桌面外观 tile
    wait_frame(q,frame,appearance,gate="appearance")
    keep(frame,"b",caps,"appearance")
    park(q);q.key("f1")
    # Confirm the actual terminal first, then explicitly choose Linux Shell F6.
    wait_frame(q,frame,lambda im:shell(im),gate="shell-ready")
    q.key("f6")
    wait_frame(q,frame,lambda im:shell(im,True),gate="linux-shell")
    keep(frame,"b",caps,"linux-shell")
    # Only this fixed harmless command in the positively identified ordinary
    # user shell, no guest filesystem/network/credentials or admin commands.
    q.type("notify");q.key("minus");q.type("send W2KQA");q.key("ret")
    # QA12: keep the original single third-party notification command.
    # The actual QA11 completed after 3s, within its 35s validity window.
    # Its longer command line reproduced exact-title OCR interference beside
    # the historical center title in independent source-native components.
    # Wait a fixed bounded ordinary settle period; do not require any new
    # diagnostic command, status output, or extended sampling.
    time.sleep(35)
    # Minimize the positively verified embedded ordinary Terminal only. In
    # the actual product this sets windows[2].min and restores the visible
    # window focus; it neither closes Linux Shell nor terminates its PTY.
    # Exact active 150% native Classic minimize-control RGB component from
    # the reviewed source-built ELF's role/alpha data, bevel and floor map.
    def minimize_ready(im):
        return (im.size==(1920,1080) and im.mode=="RGB" and classic_bottom(im)
                and classic(im,(278,130,1002,580))
                and colors(im,(320,230,960,510))[(0,0,0)]>=300000
                and all(sig(im,n) for n in ("pty-tabs","ordinary-footer","prompt"))
                and hashlib.sha256(im.crop((1418,207,1437,227)).tobytes()).hexdigest()
                    =="41df31f37107eae4ea039bc1e48399607101d33996b5d15727f3541c2993d4d5")
    wait_frame(q,frame,minimize_ready,30,gate="terminal-minimize-ready")
    at(q,951,144) # window_control_hit(..., index=0) on positive Terminal surface
    # Confirm the actual previously verified Settings Appearance view is back,
    # not merely that a title disappeared. All three terminal masks must be
    # absent. Only the existing ephemeral navigation scanout is overwritten.
    def minimized(im):
        return (classic_bottom(im) and appearance(im)
                and not any(sig(im,n) for n in ("pty-tabs","ordinary-footer","prompt")))
    before_bell=wait_frame(q,frame,lambda im:minimized(im) and appearance_restore_key(im) is not None,
                           30,gate="terminal-minimized")
    restored_key=appearance_restore_key(before_bell)
    need(restored_key is not None,"appearance focus not proven before notification")
    del before_bell
    # Now use the actual bottom-bar bell, original strict four controls,
    # W2KQA visible marker, and same owned Show evidence. No new artifact.
    notice=GRUB["notice_cursor"](frame)
    at(q,1068,698)
    park(q)  # Real cursor must leave the immutable bell-icon ROI.
    last_notice_frame=None
    notice_diagnostic={"center":"not-checked","four-controls":"not-checked","owned-show":"not-checked",
                       "native-open":"not-checked"}
    def qualified(im):
        nonlocal last_notice_frame
        last_notice_frame=im
        notice_diagnostic.update({"center":"not-checked","four-controls":"not-checked","owned-show":"not-checked"})
        if not center(im,notice_diagnostic):return False
        owned=GRUB["notice_owned_show"](GRUB["notice_service_error"](frame,notice))
        notice_diagnostic["owned-show"]="yes" if owned else "no"
        return owned
    def bell(im):
        notice_diagnostic["native-open"]="not-checked"
        if qualified(im):return True
        opened=classic_bell(im)
        notice_diagnostic["native-open"]="yes" if opened else "no"
        return opened
    try:
        im=wait_frame(q,frame,bell,65,gate="bell")
        if not qualified(im):
            need(classic_bell(im),"not the real bell's open control")
            at(q,1171,646)
        wait_frame(q,frame,qualified,65,gate="notification")
    except ValueError as exc:
        # Existing B6 UART helper outputs only fixed states for the single
        # bounded post-click interval, never the raw contents. This adds no
        # new artifact, no extra QMP / guest reads, and no new test action.
        if str(exc) in ("genuine 1080p candidate visual proof missing: bell",
                       "genuine 1080p candidate visual proof missing: notification"):
            try:print_notice_diagnostic(frame,notice,last_notice_frame,notice_diagnostic)
            except Exception:print("QA notification fixed diagnostics unavailable (not acceptance)",flush=True)
        raise
    keep(frame,"b",caps,"notification")
    # Do not type privileged commands, use the native power panel only.
    # WM_CLOSE must target the real notification center, not another shell
    # window. Keep the full same-frame four controls, marker and owned Show
    # requirement; additionally bind the real focused application menu.
    try:
        wait_frame(q,frame,lambda im:notification_focused(im) and qualified(im),30,gate="notification")
    except ValueError as exc:
        if str(exc)=="genuine 1080p candidate visual proof missing: notification":
            raise ValueError("notification focus not proven before close") from exc
        raise
    q.key("alt","f4")
    # GTK hide/WM focus can complete after the key release. Before one
    # and only one power-icon click, demand the previously accepted
    # embedded Appearance content AND active title/menu be restored.
    # This is a native transition proof, not a delay or replacement gate.
    try:
        wait_frame(q,frame,lambda im:minimized(im) and appearance_restore_key(im)==restored_key,
                   30,gate="terminal-minimized")
    except ValueError as exc:
        if str(exc)=="genuine 1080p candidate visual proof missing: terminal-minimized":
            raise ValueError("appearance focus not restored after notification close") from exc
        raise
    power_cursor=legacy["terminal_snapshot_cursor"](s)
    need(type(power_cursor) is int and power_cursor>=cursor,"invalid pre-shutdown serial boundary")
    at(q,1098,698)
    park(q)  # Same observation-only move off the immutable power-icon ROI.
    wait_frame(q,frame,power,gate="power")
    at(q,1148,573)  # only after exact source title, warning and Shutdown button
    wait_installed(s,"MayOS Linux desktop: requesting power off via logind",power_cursor,30)
    return {"native_oobe":True,"all_oobe_pages":list(OOBE),"installed_no_iso":True,
            "classic_desktop":True,"about":True,"classic_appearance":True,
            "ordinary_linux_shell":True,"third_party_notify_send":True,"real_notification_center":True,"captures":caps}
def main(argv):
    if argv==["--check-contract"]:
        print("W2K native review: exact isolated R1 QEMU A/B lifecycle; real installer, ten OOBE steps, classic desktop and notification")
        return
    need(len(argv)==1 and all(os.environ.get(k)==v for k,v in W2K_CI_CONTEXT.items()),"exclusive reviewed CI entry only")
    work=Path(argv[0]);want=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)/"mayos-w2k-qa"
    need(work==want and work.resolve(strict=True)==work and work.stat().st_uid==os.getuid(),"wrong owned run root")
    report=json.loads((work/"records/build.json").read_text())
    need(report["variant"]==VARIANT and report["release"]=="0.5.4" and report["source_tree"]==TREE and
         report["payload"]=="esd" and report["bios_catalog"] is report["uefi_catalog"] is True and
         report["hp5"] is False and report["source_lock_sha256"]==SOURCE,"wrong genuine build record")
    iso=work/"MayOS-W2K-QA.iso";immutable=legacy["immutable"];DISK=legacy["DISK"];scratch=legacy["scratch"];phase=legacy["phase"]
    immutable(iso,report["iso_size"]);iso_ck=sha(iso);need(iso_ck==report["iso_sha256"],"ISO SHA changed")
    a=scratch(work/"vm-A");raw=a/"blank.raw";test=legacy["blank"](raw)
    with (work/"native-slot.lock").open("xb") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        top,first=phase(a,raw,iso,installer)
        need(immutable(raw,DISK).st_ino==test.st_ino and raw.stat().st_blocks==0 and sha(iso)==iso_ck,"protected phase A input changed")
        protected=a/"installed-sealed.raw"
        sp.run(["qemu-img","convert","-f","qcow2","-O","raw","-S","4096",str(top),str(protected)],check=True)
        protected.chmod(0o400);st=immutable(protected,DISK);before=sha(protected)
        disk=legacy["gpt"](protected,report["root_sha256"])
        b=scratch(work/"vm-B");_,second=phase(b,protected,None,desktop)
        need(immutable(protected,DISK).st_ino==st.st_ino and sha(protected)==before and sha(iso)==iso_ck,"protected phase B input changed")
        legacy["json_out"](work/"records/native.json",{"schema":1,"variant":VARIANT,"source_tree":TREE,"virtual_disk_bytes":DISK,
                 "iso_sha256":iso_ck,"source_lock_sha256":SOURCE,"sealed_input_unchanged":True,
                 "install_disk":disk,"phase_a":first,"phase_b":second})
def finite_native_failure(exc):
    # Only exact bounded prior gate names, never arbitrary exception details.
    if isinstance(exc,ValueError):
        value=str(exc)
        visual=frozenset("genuine 1080p candidate visual proof missing: "+x for x in GATES)
        serial=frozenset("native stage did not become ready: "+x for x in W2K_SERIAL_GATES|frozenset((
            "MAYOS_INSTALL_PAGE=welcome","MAYOS_INSTALL_READY=media","MAYOS_INSTALL_READY=check",
            "MAYOS_INSTALL_READY=done")))
        if value in visual|serial|frozenset((
            "QMP timed out","missing QMP reply","QMP ended before required receipt",
            "genuine native stage returned failure","guest QEMU exit was not clean",
            "protected phase A input changed","protected phase B input changed",
            "wrong genuine build record","ISO SHA changed","exclusive reviewed CI entry only")):
            return value
    return "other-closed"
if __name__=="__main__":
    try:main(sys.argv[1:])
    except Exception as exc:
        print("W2K native candidate rejected: "+finite_native_failure(exc),file=sys.stderr)
        sys.exit(2)
