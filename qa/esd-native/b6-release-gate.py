"""Read-only checks on real B6 media, and one-boot graphical GRUB editor input.
Never downloads, writes to an existing guest, or uses a guest command shell.
The release menu stays ordinary; diagnostics are selected only in volatile RAM.
"""
import hashlib, os, re, stat, subprocess, sys, tempfile, time
from pathlib import Path

def require(ok, why):
    if not ok: raise ValueError(why)

def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def run(*args):
    return subprocess.run(args,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90).stdout

def check_thunar_factories(stock,derived):
    """Independent stock→factory proof: only the non-forcing normal Files location may differ."""
    from xml.etree import ElementTree as ET
    require(len(stock)==24189 and hashlib.sha256(stock).hexdigest()=="dc4906ce83e6130a4f622871039a80d872d3b3bc72030bc887f2fbe73bbfd38f",
            "signed trixie Openbox factory bytes changed")
    require(len(stock)<len(derived)<=len(stock)+512 and b"<!DOCTYPE" not in derived, "invalid MayOS Openbox rc")
    ns="{http://openbox.org/3.4/rc}"
    a,b=map(ET.fromstring,(stock,derived))
    aa,bb=(x.findall(ns+"applications") for x in (a,b))
    require(a.tag==b.tag==ns+"openbox_config" and len(aa)==len(bb)==1 and len(aa[0])==0
            and len(bb[0])==1, "unexpected enabled Openbox rules")
    app=bb[0][0];pos=app.find(ns+"position")
    require(app.tag==ns+"application" and app.attrib=={"class":"Thunar","role":"Thunar-*","type":"normal"}
            and len(app)==1 and pos is not None and pos.attrib=={"force":"no"} and len(pos)==2
            and [(e.tag,e.text,e.attrib,len(e)) for e in pos]==[(ns+"x","center",{},0),(ns+"y","center",{},0)],
            "wrong MayOS Files-only position rule")
    bb[0].remove(app)
    def semantic(node):
        return (node.tag,sorted(node.attrib.items()),(node.text or "").strip(),
                (node.tail or "").strip(),tuple(semantic(c) for c in node))
    require(semantic(a)==semantic(b), "stock Openbox theme, bindings or other policy changed")


def root_feature_check(source,image):
    src=source/"linux/installed"
    paths={"desktop-session":"/usr/lib/mayos/desktop-session","input-profile":"/usr/lib/mayos/input-profile",
           "notifications.py":"/usr/lib/mayos/mayos-notifications","user_backup.py":"/usr/bin/mayos-backup",
           "../apps/mayos_backup.py":"/usr/lib/mayos/apps/mayos_backup.py","feature_patch.py":"/usr/bin/mayos-feature-patch",
           "feature_patch_ui.py":"/usr/lib/mayos/feature_patch_ui.py","thunar-place":"/usr/lib/mayos/thunar-place",
           "org.mayos.NotificationCenter.desktop":"/usr/share/applications/org.mayos.NotificationCenter.desktop",
           "org.mayos.Backup.desktop":"/usr/share/applications/org.mayos.Backup.desktop",
           "../apps/mayos_portable.py":"/usr/lib/mayos/apps/mayos_portable.py",
           "../apps/deb_portable.py":"/usr/lib/mayos/apps/deb_portable.py",
           "../apps/mayos_devices.py":"/usr/lib/mayos/apps/mayos_devices.py"}
    for a,b in paths.items():
        actual=run("debugfs","-R","cat "+b,str(image))
        require(bool(actual) and actual==(src/a).read_bytes(),"installed application bytes mismatch: "+b)
    require(run("debugfs","-R","cat /usr/lib/mayos/file-manager.kind",str(image))==b"thunar\n","Thunar not installed default")
    for binary in ("thunar","fcitx5","fcitx5-remote","notify-send","aplay"):
        info=run("debugfs","-R","stat /usr/bin/"+binary,str(image))
        require(re.search(rb"^Inode:\s+[1-9][0-9]*\s+Type:\s+regular",info,re.M) and
                re.search(rb"Size:\s+[1-9][0-9]*",info),"missing packaged command: "+binary)
    mime=run("debugfs","-R","cat /etc/xdg/mayos-mimeapps.list",str(image))
    require(b"inode/directory=thunar.desktop;" in mime,"wrong default association")
    # Prove the installed payload carries real Debian Thunar 4.20.2, not the
    # separate Noble 4.18.8 host comparator, both authenticated independently.
    pkg=[row.splitlines() for row in run("debugfs","-R","cat /var/lib/dpkg/status",str(image)).split(b"\n\n")
         if row.startswith(b"Package: thunar\n")]
    require(len(pkg)==1 and all(line in pkg[0] for line in (b"Status: install ok installed",
            b"Version: 4.20.2-1+deb13u1",b"Architecture: amd64")),"wrong installed Debian Thunar package")
    thunar=run("debugfs","-R","cat /usr/bin/thunar",str(image))
    require(len(thunar)==1014656 and hashlib.sha256(thunar).hexdigest()=="bdebd7b2475fc8f8ea9cfd5ad3f3961ea26f919ab0baf212fdba7e04669dfa87",
            "incorrect signed Debian Thunar ELF")
    stock_rc=run("debugfs","-R","cat /etc/xdg/openbox/rc.xml",str(image))
    default_rc=run("debugfs","-R","cat /usr/lib/mayos/openbox-config/openbox/rc.xml",str(image))
    check_thunar_factories(stock_rc,default_rc)
    print("B6 installed root: exact product files and stock Openbox theme/bindings with a single non-forcing Files placement rule verified.",flush=True)

def check_medium(source,iso):
    require(iso.name=="MayOS-B6.iso" and stat.S_ISREG(iso.lstat().st_mode),"not the named real ISO")
    with tempfile.TemporaryDirectory(prefix="read-release-disc-") as temp:
        d=Path(temp)
        def get(path):
            f=d/path.rsplit("/",1)[-1]
            require(not f.exists(),"reused extraction name")
            run("xorriso","-no_rc","-osirrox","on","-indev",str(iso),"-extract",path,str(f))
            require(stat.S_ISREG(f.lstat().st_mode) and not f.is_symlink(),"media entry not regular")
            return f
        menu=get("/boot/grub/menu.cfg")
        cfg=get("/boot/grub/grub.cfg")
        require(menu.read_bytes()==(source/"boot/grub/menu.cfg").read_bytes() and b"set gfxmode=auto," in menu.read_bytes(),
                "public display policy changed")
        c=cfg.read_text()
        require(c.count("mayos.iso=gui")==1 and "mayos.install_log=" not in c and
                "    linux /boot/mayos-linux quiet loglevel=3 console=tty0 mayos.iso=gui\n" in c and
                "    initrd /boot/mayos-installer-initrd\n" in c and "Hardware Preview" not in c,
                "release loader is not the normal graphical Linux installer")
        import zipfile
        rescue=get("/recovery/MayOS-Recovery.pyz")
        with zipfile.ZipFile(rescue) as z:
            require(set(z.namelist())=={"__main__.py","offline_recovery.py","user_backup.py"} and
                    z.testzip() is None,"incorrect rescue zipapp")
            for n in ("offline_recovery.py","user_backup.py"):
                require(z.read(n)==(source/"linux/installed"/n).read_bytes(),"different rescue content")
    print("Release medium: production menu, normal graphical default and offline recovery bytes verified.",flush=True)

def editor_rows(screen):
    """Actual GRUB viewport only. Reassemble verified soft wraps, preserving commands."""
    # Get the actual top and bottom from the same fixed rectangle. Do not
    # ignore an unknown instruction because its text contains a literal pipe.
    edges=[]
    for y,line in enumerate(screen.display):
        m=re.fullmatch(r"( *)[+┌└╭╰]([-─━]{60,})[+┐┘╮╯] *",line)
        if m:edges.append((y,len(m[1]),len(m[1])+len(m[2])+1))
    if len(edges)!=2 or edges[0][1:]!=edges[1][1:]:return [],None
    (top,left,right),(bottom,_,_)=edges
    rows=[];pending="";start=None
    for y in range(top+1,bottom):
        line=screen.display[y]
        if line[left] not in "|│┃¦" or line[right] not in "|│┃¦":return [],None
        piece=line[left+1:right]
        if start is None:start=y
        if piece.endswith(chr(92)):
            pending+=piece[:-1]
        else:
            rows.append((start,y," ".join((pending+piece.rstrip(" ")).split())))
            start=None;pending=""
    if start is not None:return [],None
    return rows,(left,right)

def boot_release(q,serial):
    # A QEMU keyboard acknowledgement confirms delivery to the device, not that
    # graphical GRUB has finished repainting its independent serial frontend.
    # Every move requires an exact, ordered command list read from that frontend.
    import pyte
    def view():
        st=serial.lstat()
        require(stat.S_ISREG(st.st_mode) and 0<=st.st_size<4<<20,"invalid bootloader stream")
        b=serial.read_bytes()
        require(b"MAYOS_INSTALL_PAGE=" not in b and b"Linux version " not in b,"not at the boot menu")
        s=pyte.Screen(80,24)
        pyte.Stream(s).feed(b.decode("utf-8",errors="replace"))
        return s
    until=time.monotonic()+125
    while time.monotonic()<until:
        s=view();v="\n".join(s.display)
        if "Install MayOS Linux64 (graphical)" in v and "Booting " not in v:break
        time.sleep(.08)
    else: raise ValueError("normal release GRUB menu not found")
    q.key("e")
    header="setparams 'Install MayOS Linux64 (graphical)'"
    kernel="linux /boot/mayos-linux quiet loglevel=3 console=tty0 mayos.iso=gui"
    initrd="initrd /boot/mayos-installer-initrd"
    prior=[header,kernel,initrd]
    def state(want,gate,predicate=lambda s,rows,border:True):
        until=time.monotonic()+12
        while time.monotonic()<until:
            s=view();rows,border=editor_rows(s)
            if (border is not None and [c for _,_,c in rows if c]==want and
                predicate(s,rows,border)):
                return s,rows,border
            time.sleep(.12)
        raise ValueError("release GRUB editor did not prove "+gate+"; no boot authorized")
    def kth(rows,command):
        matches=[(a,b) for a,b,c in rows if c==command]
        require(len(matches)==1,"ambiguous validated GRUB command")
        return matches[0]
    def kernel_focus(want):
        s,rows,border=state(want,"original ordered commands")
        for _ in range(12):
            a,b=kth(rows,kernel)
            if a<=s.cursor.y<=b:return
            old_y=s.cursor.y
            q.key("down" if old_y<a else "up")
            s,rows,border=state(want,"one cursor move",lambda s,rows,edge:s.cursor.y!=old_y)
        raise ValueError("release GRUB kernel focus not proven")
    def put(t):
        require(t in (" $t","set t=mayos.install_log=serial","set gfxpayload=1920x1080x32"),"unexpected edit")
        for k in t:
            if k.isalnum():q.key(k)
            elif k==" ":q.key("spc")
            elif k==".":q.key("dot")
            elif k=="_":q.key("shift","minus")
            elif k=="=":q.key("equal")
            elif k=="$":q.key("shift","4")
            else:raise ValueError("unexpected edit key")
    for directive in ("set gfxpayload=1920x1080x32","set t=mayos.install_log=serial"):
        kernel_focus(prior);q.key("home")
        state(prior,"kernel line beginning",lambda s,r,b:s.cursor.y==kth(r,kernel)[0] and s.cursor.x==b[0]+1)
        # GNU GRUB open_line (Ctrl+O) inserts a fresh line ABOVE the kernel and
        # keeps the cursor in that blank line. Never interleave directive bytes
        # with a live kernel command; verify the new line first, then type.
        q.key("ctrl","o")
        state(prior,"new isolated editor line",lambda s,r,b:
            s.cursor.y+1==kth(r,kernel)[0] and s.cursor.x==b[0]+1 and
            any(a==z==s.cursor.y and not c for a,z,c in r))
        put(directive)
        prior=prior[:-2]+[directive,kernel,initrd]
        state(prior,"separate "+("display" if "gfxpayload" in directive else "progress")+" directive",
              lambda s,r,b:s.cursor.y==kth(r,directive)[1])
    kernel_focus(prior);q.key("end")
    state(prior,"kernel line end",lambda s,r,b:s.cursor.y==kth(r,kernel)[1] and
          s.display[s.cursor.y][b[0]+1:s.cursor.x].rstrip().endswith("mayos.iso=gui"))
    put(" $t")
    expected=[header,"set gfxpayload=1920x1080x32","set t=mayos.install_log=serial",kernel+" $t",initrd]
    state(expected,"exact complete script",lambda s,r,b:kth(r,expected[-2])[0]<=s.cursor.y<=kth(r,expected[-2])[1])
    print("Release GRUB: unchanged graphical entry, exact two volatile directives and original initrd verified before boot.",flush=True)
    q.key("ctrl","x")

def notification_flags(t):
    # Keep the original four-semantics, one-language, single-frame predicate.
    return (tuple(v in t for v in ("通知中心","勿扰","提示音","按应用")),
            tuple(v in t for v in ("notificationcenter","donotdisturb","sound","appsettings")))

def native_bell_panel(im,words,compact):
    # Only inspect fixed chrome (never the notification body). A generic title,
    # or a quiet fallback without the explicit second control, cannot be clicked.
    if im.size!=(1920,1080):return "other"
    def px(x,y):return im.getpixel((round(x*1.5),round(y*1.5)))[:3]
    palettes=(((16,16,19),(53,53,60),(24,24,27)),
              ((255,255,255),(217,217,221),(240,240,242)))
    chrome=next(((fill,line,btn) for fill,line,btn in palettes
                 if px(951,112)==px(1040,102)==px(992,240)==fill and
                 px(980,101)==line and px(1040,245)==btn),None)
    if not chrome:return "other"
    def label(r):
        cut=im.crop(tuple(round(v*1.5) for v in r))
        return compact(words(cut.resize((cut.width*2,cut.height*2)),lang="chi_sim+eng",psm="7"))
    fill,line,btn=chrome
    if label((959,62,1090,96))!="通知中心":return "other"
    if px(1107,251)==px(1238,262)==btn and px(1210,273)==line:
        left=label((961,244,1099,274))
        right=label((1106,247,1236,272))
        if ((left in ("标为已读","驱动设置") and right=="打开通知中心") or
            (left in ("markread","driversettings") and right=="opencenter")):
            return "undelivered-open"
    elif (px(1107,251)==px(1238,262)==px(1210,273)==fill and
          label((965,180,1245,216))=="应用和系统提示会显示在此处"):
        return "quiet"
    return "unclassified"

def notice_focus_hint(im,words,compact):
    # Existing top bar copies the actual focused external WM_CLASS, not a file
    # title. Only fixed known results exit this helper; never use it for acceptance.
    if im is None:return "unavailable"
    try:menu=compact(words(im,(8,4,870,44),lang="chi_sim+eng",psm="7"))
    except (OSError,ValueError,subprocess.SubprocessError):return "unavailable"
    if "mayosnotificationcenter" in menu:return "center-label"
    if "shell" in menu and ("terminal" in menu or "终端" in menu):return "terminal-label"
    return "other-or-unreadable"

# A diagnostic cursor only: no notification bodies, paths, process IDs, or
# arbitrary guest log text may leave this helper. The visual gate below is
# independent, and a missing serial record is never evidence for acceptance.
NOTICE_UART_MAX = 4*1024*1024
NOTICE_JOURNAL_RECORD = re.compile(
    rb"(?:\[( {0,4}(?:0|[1-9][0-9]{0,9}))\.([0-9]{6})\] )?"
    rb"start-desktop\[([1-9][0-9]{0,9})\]: (.+)")
NOTICE_SESSION = re.compile(
    rb"MayOS: notification session: (ready|privileged|no-display|no-bus|not-installed|child-exited|other-owner|timed-out|bus-unavailable|unavailable)")
NOTICE_LEGACY_ERROR = re.compile(
    rb"MayOS: notification service unavailable \((?:Error|RuntimeError|OSError|ValueError|ImportError|ModuleNotFoundError|FileNotFoundError|PermissionError)\)")
NOTICE_EVENTS = {
    b"show-client": (b"sent", b"ok", b"timed-out", b"no-owner", b"no-reply",
                     b"disconnected", b"denied", b"bus-error", b"invalid-session", b"other-error"),
    b"show-server": (b"entered", b"returned", b"gtk-error", b"runtime-error", b"type-error", b"other-error"),
    b"show-window": (b"mapped", b"focused", b"unobscured", b"partial", b"obscured"),
    b"daemon": (b"started", b"bus-error", b"runtime-error", b"os-error", b"import-error", b"other-error"),
}
NOTICE_EVENT = re.compile(
    rb"MayOS: notification (show-client|show-server|show-window|daemon): ([a-z-]+)")

def notice_body(raw):
    line=raw.removesuffix(b"\r")
    if line.startswith(b"MayOS: notification "):
        return line
    envelope=NOTICE_JOURNAL_RECORD.fullmatch(line)
    if envelope is None or int(envelope[3])>2147483647:
        return b""
    if envelope[1] is not None and envelope[1]!=f"{int(envelope[1]):5d}".encode("ascii"):
        return b""
    return envelope[4]

def notice_uart(frame):
    # Read one bounded prefix of exactly the observed regular file, without
    # following a final symlink or blocking on a FIFO. A growing serial log is
    # normal; shrinking, disappearance, or replacement invalidates this sample.
    if not isinstance(frame,Path) or frame.name!="frame.png" or frame.parent.name!="vm-B":
        return None
    try:
        directory=os.open(frame.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC|os.O_NOFOLLOW)
        try:
            fd=os.open("guest.uart",os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC|os.O_NOFOLLOW,dir_fd=directory)
            with os.fdopen(fd,"rb") as stream:
                info=os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or not 0<=info.st_size<NOTICE_UART_MAX:
                    return None
                data=stream.read(info.st_size)
                after=os.fstat(stream.fileno())
                named=os.stat("guest.uart",dir_fd=directory,follow_symlinks=False)
                identity=(info.st_dev,info.st_ino)
                if (len(data)!=info.st_size or not info.st_size<=after.st_size<NOTICE_UART_MAX
                        or not stat.S_ISREG(named.st_mode) or not after.st_size<=named.st_size<NOTICE_UART_MAX
                        or (after.st_dev,after.st_ino)!=identity
                        or (named.st_dev,named.st_ino)!=identity):
                    return None
                return identity,data
        finally:
            os.close(directory)
    except (OSError,ValueError):
        return None

def notice_cursor(frame):
    record=notice_uart(frame)
    if record is None:
        return None
    identity,data=record
    complete=data.rfind(b"\n")+1
    session="not-seen"
    for raw in data[:complete].split(b"\n")[:-1]:
        state=NOTICE_SESSION.fullmatch(notice_body(raw))
        if state:
            session=state[1].decode("ascii")
    # The prefix digest is never printed. It detects a same-inode truncation
    # and regrowth or an in-place change to bytes predating the bell click.
    return identity,len(data),complete,hashlib.sha256(data).digest(),session

def notice_service_error(frame,cursor=None):
    unavailable="unavailable session=unavailable"+''.join(
        " "+role.decode("ascii")+"=unavailable" for role in NOTICE_EVENTS)
    record=notice_uart(frame)
    if cursor is None or record is None:
        return unavailable
    identity,data=record
    old_identity,size,complete,prefix,session=cursor
    if (identity!=old_identity or not 0<=complete<=size<=len(data)
            or hashlib.sha256(data[:size]).digest()!=prefix):
        return unavailable
    # A record already partial when we clicked belongs to the earlier
    # interval. Skip its completion instead of treating it as fresh evidence.
    start=size
    if complete!=size:
        end=data.find(b"\n",size)
        start=end+1 if end!=-1 else len(data)
    observed="not-seen"
    seen={role:[] for role in NOTICE_EVENTS}
    for raw in data[start:].split(b"\n")[:-1]:
        body=notice_body(raw)
        if NOTICE_LEGACY_ERROR.fullmatch(body):
            observed="seen"
        event=NOTICE_EVENT.fullmatch(body)
        if event:
            role,value=event.groups()
            if value in NOTICE_EVENTS[role] and value not in seen[role]:
                seen[role].append(value)
    # All fields are finite fixed enumerations; deduplication bounds the output
    # even when the same event is emitted repeatedly. Session is historical.
    return observed+" session="+session+''.join(
        " "+role.decode("ascii")+"="+(",".join(v.decode("ascii") for v in values) or "not-seen")
        for role,values in seen.items())

NOTICE_FAILURE_NAME="MayOS-B6-FAILED-notification-center-1080p.png"
THUNAR_FAILURE_NAME="MayOS-B6-FAILED-thunar-1080p.png"

def keep_failed_notice_frame(q,frame,image):
    return _keep_failed_visual(q,frame,image,"notice")

def keep_failed_thunar_frame(q,frame,image):
    return _keep_failed_visual(q,frame,image,"thunar")

def _keep_failed_visual(q,frame,image,kind):
    """At most one unedited, bounded failure-only frame from the isolated installed VM."""
    from PIL import Image
    import fcntl, io, struct
    ctx=getattr(q,"diag",{})
    if (not isinstance(ctx,dict) or ctx.get("phase")!="installed" or ctx.get("stage")!="guest"
            or ctx.get("operation")!="screendump"):
        return False
    if kind=="notice":
        if (ctx.get("active_gate")!="b6-notification-center" or
                ctx.get("last_gate") not in ("installed-fastfetch","b6-notification-center")
                or ctx.get("b6_thunar_launch") is not None):
            return False
        dirname,name="notification-diagnostic",NOTICE_FAILURE_NAME
    elif kind=="thunar":
        # This token is only held after a real frame identified the launcher and
        # its Files tile, followed by an acknowledged physical click on that tile.
        # A menu, unrelated screen, discarded frame or pre-launch failure is not retained.
        if (ctx.get("b6_thunar_launch")!="verified-tile-click" or
                (ctx.get("active_gate"),ctx.get("last_gate")) not in (
                    ("b6-thunar","b6-thunar-launcher"),("b6-thunar-home","b6-thunar"))):
            return False
        dirname,name="thunar-diagnostic",THUNAR_FAILURE_NAME
    else:
        return False
    required={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"ZhongYeMay/MayOS",
              "GITHUB_REF":"refs/heads/ci/mayos-esd-native-qa","GITHUB_RUN_ATTEMPT":"1",
              "RUNNER_ENVIRONMENT":"github-hosted","MAYOS_QA_BOTH_PHASES":"approved",
              "MAYOS_PUBLIC_QA_NO_EASTER_ART":"1"}
    if any(os.environ.get(k)!=v for k,v in required.items()) or not os.environ.get("RUNNER_TEMP"):
        return False
    if (not isinstance(frame,Path) or image is None or image.size!=(1920,1080)
            or image.mode!="RGB"):
        return False
    try:
        temp=Path(os.environ["RUNNER_TEMP"])
        work=temp/"mayos-native-qa";vm=work/"vm-B"
        if (not temp.is_absolute() or frame!=vm/"frame.png" or vm.resolve(strict=True)!=vm
                or vm.stat().st_uid!=os.getuid() or vm.stat().st_mode&0o077
                or work.stat().st_uid!=os.getuid() or work.stat().st_mode&0o077):
            return False
        # Recheck the exact raw PNG against the pixels used by the failed
        # visual predicate. No reconstructed, resized, later, or edited frame.
        with os.fdopen(os.open(frame,os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
            st=os.fstat(f.fileno())
            if not (stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1
                    and 32<=st.st_size<=12*(1<<20)):
                return False
            raw=f.read(st.st_size+1)
            if len(raw)!=st.st_size:return False
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):return False
        # Only canonical pixel chunks or bounded numeric display metadata.
        # In particular no profile/text, file attachment, or post-IEND bytes.
        i=8;chunks=0;kind=None
        while i+12<=len(raw):
            n=int.from_bytes(raw[i:i+4],"big");kind=raw[i+4:i+8]
            if kind not in (b"IHDR",b"IDAT",b"IEND",b"sRGB",b"sBIT",b"pHYs",b"gAMA") or i+12+n>len(raw):return False
            if ((chunks==0)!=(kind==b"IHDR") or (kind==b"IHDR" and (n!=13
                 or int.from_bytes(raw[i+8:i+12],"big")!=1920 or int.from_bytes(raw[i+12:i+16],"big")!=1080))
                    or (kind not in (b"IHDR",b"IDAT",b"IEND") and n>12)):
                return False
            chunks+=1;i+=12+n
            if kind==b"IEND":
                if n or i!=len(raw):return False
                break
        if i!=len(raw) or kind!=b"IEND":return False
        with Image.open(io.BytesIO(raw)) as im:
            if im.format!="PNG" or im.size!=(1920,1080) or im.mode not in ("RGB","RGBA"):
                return False
            im.verify()
        with Image.open(io.BytesIO(raw)) as im:
            if im.convert("RGB").tobytes()!=image.tobytes():return False
        # Lock the existing isolated work directory while reserving either of the
        # two mutually exclusive destinations. Never overwrite or follow a symlink.
        parent=os.open(work,os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC|os.O_NOFOLLOW)
        try:
            fcntl.flock(parent,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if any(os.path.lexists(work/d) for d in ("notification-diagnostic","thunar-diagnostic")):
                return False
            dest=work/dirname
            dest.mkdir(mode=0o700)
            with os.fdopen(os.open(dest/".pending",os.O_WRONLY|os.O_CLOEXEC|os.O_NOFOLLOW|
                                   os.O_CREAT|os.O_EXCL,0o600),"wb") as out:
                out.write(raw);out.flush();os.fsync(out.fileno())
            os.link(dest/".pending",dest/name,follow_symlinks=False)
            (dest/".pending").unlink()
            return True
        finally:
            os.close(parent)
    except (OSError,ValueError,IndexError,SyntaxError,struct.error,Image.DecompressionBombError):
        return False


def notice_owned_show(evidence):
    # Corroborate the *same* physical bell attempt with the existing bounded
    # product markers. They may never stand in for visible controls. Previous
    # attempts, pre-bell bytes, a wrong owner and method errors cannot qualify.
    fields=evidence.split()
    if not fields or fields[0]!="not-seen":return False
    parts={k:tuple(v.split(",")) for k,v in (x.split("=",1) for x in fields[1:] if "=" in x)}
    view=parts.get("show-window",())
    return (parts.get("session")==("ready",) and parts.get("show-client")==("sent","ok")
            and parts.get("show-server")==("entered","returned")
            and "mapped" in view and "focused" in view and parts.get("daemon")==("not-seen",))

def center_pixels(im,words):
    import runpy
    return runpy.run_path(str(Path(__file__).with_name("center-visual.py")))["center_visual"](im,words)

def gui_features(q,frame,helpers):
    wait_frame,at,words,compact=helpers
    # Click the real bell. gui.c can first show undelivered local notices; the
    # only legitimate onward action is its explicitly labelled Open center.
    serial_cursor=notice_cursor(frame)  # pre-click historical session / complete UART boundary
    at(q,1041,16)
    route="not-clicked";panel="other";last_image=None;visual=("not-run",);qualified=False
    def recognize(im,allow_intermediate):
        nonlocal panel,last_image,visual,qualified
        last_image=im
        matched,visual=center_pixels(im,words)
        qualified=matched and notice_owned_show(notice_service_error(frame,serial_cursor))
        if qualified:
            panel="center"
            return True
        panel=native_bell_panel(im,words,compact)
        return allow_intermediate and panel=="undelivered-open"
    gate="b6-notification-center"
    try:
        wait_frame(q,frame,lambda im:recognize(im,True),seconds=65,gate=gate)
        if panel=="undelivered-open":
            route="clicked-once"
            at(q,1170,260)  # within STATUS_PANEL_X+158,244,138x34; not Mark read
            wait_frame(q,frame,lambda im:recognize(im,False),seconds=65,gate=gate)
        require(panel=="center" and qualified,
                "actual B6 notification center controls were not visible")
    except ValueError as exc:
        if str(exc)=="genuine 1080p frame did not positively match the intended native control: "+gate:
            kept=keep_failed_notice_frame(q,frame,last_image)
            flags=None
            if last_image is not None:
                try:flags=notification_flags(compact(words(last_image,lang="chi_sim+eng",psm="11")))
                except (OSError,ValueError,subprocess.SubprocessError):pass
            bit=lambda group: "".join("1" if value else "0" for value in group)
            zh,en=(bit(group) for group in flags) if flags is not None else ("none","none")
            print("Notification center final diagnostic (non-acceptance; title,dnd,sound,app): zh="+zh+
                  " en="+en+" source-bounded="+",".join(visual)+" failure-frame="+("retained" if kept else "not-retained")+
                  " native-panel="+panel+" open-control="+route+
                  " active-menu="+notice_focus_hint(last_image,words,compact)+
                  " service-error="+notice_service_error(frame,serial_cursor),flush=True)
        raise
    q.key("esc")
    print("Installed B6: genuine notification center and per-app control identified on screen.",flush=True)


def about_update_rects():
    # Exact 824x436 Settings window at (228,128), as rendered by
    # client_window(), settings(), pref_about() and pref_button() in MayOS.
    # Title bar uses rounded 36px/scale. The original native About gate
    # already requires all four release/architecture/kernel/session rows.
    # Enumerate only the supported 100..150% title metrics.
    boxes=set()
    for scale in range(100,151):
        recovered=36-(3600+scale//2)//scale
        extra=recovered
        pane_y=128-recovered+36+12+extra//9+42+extra//16
        # left=452, width=576, then the 159x28 button at the right.
        y=pane_y+(80+extra//7)+12+extra//10+5*(36+extra//11)+13
        boxes.add((869,y,159,28))
    return tuple(sorted(boxes))

def update_button_fill_colors():
    # pref_card_color(), palette(), pref_button() and the normal hover blend.
    def mix(base,ink,alpha):
        return tuple((a*(255-alpha)+b*alpha)//255 for a,b in zip(base,ink))
    colors=set()
    for card,ink,a in (((28,28,32),(245,245,246),18),
                       ((243,243,246),(25,25,28),24)):
        fill=mix(card,ink,a)
        colors.update((fill,mix(fill,ink,26)))
    return frozenset(colors)

def about_update_target(im,words,compact,region):
    if im.size!=(1920,1080):return None,"frame"
    # The genuine 1280x720 surface is sampled by floor-nearest to 1920x1080.
    # Check both interior strips through every row of the exact native
    # 28px-high rectangle. They lie outside the centered label/rounded edges.
    # A stray matching sidebar label or guessed coordinate cannot pass.
    def edge(v):return (3*v+1)//2
    def strip(x,y,w,h):
        area=(edge(x),edge(y),edge(x+w),edge(y+h))
        colors=im.crop(area).getcolors(maxcolors=2)
        return colors[0][1] if colors is not None and len(colors)==1 else None
    verified=[]
    colors=update_button_fill_colors()
    for x,y,w,h in about_update_rects():
        a=strip(x+10,y,8,h)
        b=strip(x+w-18,y,8,h)
        if a is None or a!=b or a not in colors:continue
        # Confirm both exact horizontal edges in the straight center band,
        # including the neighboring non-button pixels. A shifted painted
        # rectangle with the right label must not produce a valid hit.
        if (strip(x,y+10,2,5)!=a or strip(x+w-2,y+10,2,5)!=a or
            strip(x-1,y+10,1,5)==a or strip(x+w,y+10,1,5)==a):continue
        verified.append((x,y,w,h))
    if len(verified)!=1:return None,"shape"
    x,y,w,h=verified[0]
    # Sparse-page OCR of the earlier broad crop cannot segment this small
    # isolated label, even though the exact native painter registered it.
    # Focus single-line OCR on the actual painted control; original pixels
    # still determine the positive label, not a generated/template image.
    label=compact(words(im,region(x+10,y+3,x+w-10,y+h-3),lang="chi_sim+eng",psm="7"))
    if label not in {"系统更新","updates"}:return None,"label"
    # The native shell draws its pointer into the framebuffer. A centre click
    # here can leave its tip/tail on top of the following F1 terminal input.
    # Use the already verified button's right interior, beyond that input row;
    # do not hide/mask the pointer or weaken any terminal pixel checks.
    return (round((x+w-24)*1.5),round((y+h//2)*1.5)),"match"

def from_about(q,frame,api):
    wait_frame,words,compact,region=api
    target=None;status="no-frame"
    def match(im):
        nonlocal target,status
        target,status=about_update_target(im,words,compact,region)
        return target is not None
    try:
        wait_frame(q,frame,match,gate="b6-updates-control")
    except ValueError as exc:
        if str(exc)=="genuine 1080p frame did not positively match the intended native control: b6-updates-control":
            print("Native B6 About update diagnostic (non-acceptance): "+status,flush=True)
        raise
    require(target is not None,"no positively verified About action")
    q.click(*target)
    def overview(im):
        c=compact(words(im,region(410,100,1060,525),lang="chi_sim+eng",psm="11"))
        return (("校验功能补丁" in c and "备份与恢复" in c) or
                ("verifyfeaturepatch" in c and "backup&recovery" in c))
    wait_frame(q,frame,overview,seconds=65,gate="b6-update-and-backup")
    print("Installed B6: native About → Updates shows the real patch verifier and backup entry.",flush=True)

def gui_thunar(q,frame,helpers):
    import runpy
    wait_frame,words=helpers
    launch=runpy.run_path(str(Path(__file__).with_name("thunar-launch.py")))["launch_thunar"]
    vision=runpy.run_path(str(Path(__file__).with_name("thunar-visual.py")))
    # Do not send a window-local Super shortcut or blind search text to a
    # just-hidden external GTK client. Use the real MayOS menu and Files tile.
    launched=launch(q,frame,wait_frame,words)
    require(launched=="verified-tile-click" and q.diag.get("last_gate")=="b6-thunar-launcher" and
            q.diag.get("active_gate")=="none","native Files launcher was not visually verified")
    q.diag["b6_thunar_launch"]="verified-tile-click"
    try:
        def verify(gate,seconds,prior=None,home=None):
            last_image=None;last_states=();binding=None
            def observed(im):
                nonlocal last_image,last_states,binding
                last_image=im
                matched,last_states,binding=vision["thunar_visual"](im,words,prior=prior,expected_home=home)
                return matched and binding is not None
            try:
                wait_frame(q,frame,observed,seconds=seconds,gate=gate)
            except ValueError as exc:
                if str(exc)=="genuine 1080p frame did not positively match the intended native control: "+gate:
                    kept=keep_failed_thunar_frame(q,frame,last_image)
                    # Only enumerated geometry/OCR checks, never raw window titles,
                    # filenames, guest UART/paths, text, pixels or screen coordinates.
                    states=tuple(v for v in last_states if v in vision["THUNAR_STATES"])[:12]
                    print("Thunar final diagnostic (non-acceptance): gate="+gate+
                          " verified-launch=clicked evidence="+(",".join(states) or "none")+
                          " failure-frame="+("retained" if kept else "not-retained"),flush=True)
                raise
            return binding
        # Both checks independently bind title, six ordered menus and GTK
        # address-bar geometry. Stage two must describe the very same window.
        binding=verify("b6-thunar",80)
        q.key("ctrl","l")
        verify("b6-thunar-home",50,binding,"/home/mayos")
    finally:
        q.diag.pop("b6_thunar_launch",None)
    q.key("esc");q.key("alt","f4")
    print("Installed B6: native launcher opened the real default file manager at the guest home.",flush=True)

if __name__=="__main__":
    if len(sys.argv)!=4 or sys.argv[1] not in ("root","medium"): raise SystemExit(2)
    (root_feature_check if sys.argv[1]=="root" else check_medium)(Path(sys.argv[2]),Path(sys.argv[3]))
