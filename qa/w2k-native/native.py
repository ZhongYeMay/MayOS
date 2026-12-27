"""Review-only W2K native test entry, with unchanged R1 isolation/lifecycle.
Only the real QEMU scanout and positive production serial markers qualify.
No screenshots of credential entry, no user artwork, no real disks.
"""
from pathlib import Path
import fcntl, json, os, re, runpy, secrets, shutil, stat, subprocess as sp, sys, time
from collections import Counter
from PIL import Image, ImageOps
sig=runpy.run_path(str(Path(__file__).with_name("visual.py")))["signed"]

legacy=runpy.run_path(str(Path(__file__).resolve().parent.parent/"esd-native/native-session.py"))
need=legacy["need"]; sha=legacy["sha"]; region=legacy["region"]; at=legacy["at"]
words=legacy["words"]; compact=legacy["compact"]; shot=legacy["shot"]
page=legacy["page"]; primary=legacy["primary"]; wait_serial=legacy["wait_serial"]
GRUB=legacy["RELEASE_GATE"]
SOURCE="d5044e3e35f37986886f8d752ffcebadaf1cf37dceba4205fe4fc6a1298dd988"
TREE="a677108d1ec78ef53b0088f3b28de63505404afa"
VARIANT="W2K-classic-linux-esd"
OOBE=("welcome","account","language","time","network","appearance","pointer","updates","review","saved")
OOBE_TITLE=dict(zip(OOBE,("欢迎使用mayos","确认本地账户","选择桌面语言","日期与时间","网络与隐私","桌面外观","指针与窗口","系统更新","核对首次设置","设置完成")))
NAMES_A=("installer-welcome","installer-partition","installer-confirm")
NAMES_B=tuple("oobe-"+x for x in OOBE if x!="account")+("desktop","about","appearance","linux-shell","notification")
GATES=frozenset(NAMES_A+NAMES_B+("owned-disk","permission","menu","shell-ready","bell","power"))

# The old D86/B6 installed UART gate intentionally permits only its shorter
# OOBE route. This reviewed W2K route requires all ten production events.
# Keep the shared legacy helper and gates unchanged, use its exact canonical
# journal envelope and bounded complete-line parser; add only the six fixed
# source-defined events for this exact owned W2K no-ISO phase.
W2K_SERIAL_GATES=frozenset("MayOS OOBE: "+step for step in OOBE)|frozenset((
    "MayOS: desktop ready","MayOS Linux desktop: requesting power off via logind"))
W2K_NEW_SERIAL_GATES=W2K_SERIAL_GATES-legacy["INSTALLED_SERIAL_GATES"]
W2K_CI_CONTEXT={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS",
    "GITHUB_REF":"refs/heads/ci/mayos-w2k-native-qa6","GITHUB_EVENT_NAME":"push",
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
def classic_top(im):
    if im.size!=(1920,1080) or im.mode!="RGB":return False
    c=colors(im,(0,0,1280,32))
    # D4/D0/C8 bar, white upper bevel and dark ink; 0x404040 was
    # formerly sampled above the lower bevel (where it is not painted).
    return (c[(212,208,200)]>40000 and c[(255,255,255)]>900 and
        colors(im,(512,0,690,3))[(255,255,255)]>=240 and
        colors(im,(512,4,690,29))[(212,208,200)]>=8500)
def oobe_frame(im,step):
    return classic(im) and OOBE_TITLE[step] in text(im,(240,162,800,203),"chi_sim+eng","7")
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
def about(im):
    # Keep four independent value rows, not a token appearing anywhere.
    return classic(im) and all(legacy["installed_about_checks"](im))
def default_desktop(im):
    c=colors(im,(10,80,1270,610))
    return classic_top(im) and c[(0,0,0)]>1200000 and sig(im,"desktop-logo")
def menu_about(im):
    return classic_top(im) and sig(im,"about-menu")
def appearance_entry(im):
    # 个性化 is a non-interactive heading. The clickable row is 桌面外观.
    return about(im) and sig(im,"personal-entry")
def appearance(im):
    return classic(im) and all(sig(im,n) for n in ("appearance-caption","appearance-name","appearance-thumb"))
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
    return classic_top(im) and all(sig(im,n) for n in ("bell-title","bell-failed","bell-open"))
def power(im):
    return classic_top(im) and all(sig(im,n) for n in ("power-title","power-warn","power-off"))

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

def center(im,diagnostics=None):
    # Observe exact same acceptance decisions, no pixel/label/scope change.
    def stage(label):
        if diagnostics is not None:diagnostics["center"]=label
    stage("top")
    if not classic_top(im):return False
    stage("controls")
    # Unchanged B6 checker requires exact GTK title, coherent pane, aligned
    # 4 controls in one language. Do not combine different windows: insist
    # on one content title with one physical pane (±2px sampled margins).
    matched,proof=GRUB["center_pixels"](im,classic_center_reader(words))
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
    l,t,r,b=panel
    data=words(im,(l+2,max(t+65,title[3]+36),r-2,b-3),lang="eng",psm="11",tsv=True)
    matched=any(z.get("level")=="5" and z.get("text","").strip().casefold()=="w2kqa" and float(z["conf"])>=0
                for z in csv.DictReader(io.StringIO(data),delimiter="\t"))
    if matched:stage("all-visible")
    return matched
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
    wait_frame(q,frame,default_desktop,gate="desktop");keep(frame,"b",caps,"desktop")
    q.click(32,18)
    wait_frame(q,frame,menu_about,gate="menu")
    at(q,60,87)  # uniquely verified 关于 MayOS row in the production menu
    wait_frame(q,frame,about,gate="about");keep(frame,"b",caps,"about")
    wait_frame(q,frame,appearance_entry,gate="appearance")
    at(q,309,350)  # uniquely verified 桌面外观 row, not its category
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
    # The ordinary terminal may stay open; use the actual top-bar bell.
    notice=GRUB["notice_cursor"](frame)
    at(q,1041,16)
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
            at(q,1170,260)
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
    q.key("alt","f4")
    power_cursor=legacy["terminal_snapshot_cursor"](s)
    need(type(power_cursor) is int and power_cursor>=cursor,"invalid pre-shutdown serial boundary")
    at(q,1075,16)
    wait_frame(q,frame,power,gate="power")
    at(q,1148,183)  # only after the exact title, warning and Shutdown button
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
if __name__=="__main__":
    try:main(sys.argv[1:])
    except (ValueError,OSError,KeyError,TypeError,sp.SubprocessError) as exc:
        print("W2K native candidate rejected: "+str(exc),file=sys.stderr)
        sys.exit(2)
