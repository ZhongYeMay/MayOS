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
    print("B6 installed root: 13 exact product files, Thunar + Pinyin + notifications and MIME verified",flush=True)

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

def gui_features(q,frame,helpers):
    wait_frame,at,words,compact=helpers
    # Click the real shell's top-right bell, not a background command or DBus
    # back door: 964 + 2*34 + glyph center, y=16 logical pixels.
    at(q,1041,16)
    def center(im):
        t=compact(words(im,lang="chi_sim+eng",psm="11"))
        return (("通知中心" in t and "勿扰" in t and "提示音" in t and "按应用" in t) or
                ("notificationcenter" in t and "donotdisturb" in t and "sound" in t and "appsettings" in t))
    wait_frame(q,frame,center,seconds=65,gate="b6-notification-center")
    q.key("esc")
    print("Installed B6: genuine notification center and per-app control identified on screen.",flush=True)


def from_about(q,frame,api):
    wait_frame,words,compact,region=api
    box=region(755,475,1050,668)
    def button(im,area,labels):
        groups={}
        for row in words(im,area,lang="chi_sim+eng",psm="11",tsv=True).splitlines()[1:]:
            c=row.split("\t")
            if len(c)==12 and c[0]=="5" and c[11].strip():
                groups.setdefault(tuple(c[1:5]),[]).append((c[11],*(int(x) for x in c[6:10])))
        matches=[]
        for rs in groups.values():
            a=compact("".join(r[0] for r in rs))
            if a not in labels:continue
            x0=min(z[1] for z in rs);y0=min(z[2] for z in rs)
            x1=max(z[1]+z[3] for z in rs);y1=max(z[2]+z[4] for z in rs)
            matches.append((area[0]+(x0+x1)//2,area[1]+(y0+y1)//2))
        return matches[0] if len(matches)==1 else None
    allowed={"系统更新","updates"}
    image=wait_frame(q,frame,lambda im:button(im,box,allowed) is not None,gate="b6-updates-control")
    q.click(*button(image,box,allowed))
    def overview(im):
        c=compact(words(im,region(410,100,1060,525),lang="chi_sim+eng",psm="11"))
        return (("校验功能补丁" in c and "备份与恢复" in c) or
                ("verifyfeaturepatch" in c and "backup&recovery" in c))
    wait_frame(q,frame,overview,seconds=65,gate="b6-update-and-backup")
    print("Installed B6: native About → Updates shows the real patch verifier and backup entry.",flush=True)

def gui_thunar(q,frame,helpers):
    wait_frame,words,compact=helpers
    # The shell maps a physical Super key to its launcher; ASCII 'files'
    # resolves the stock Debian file manager regardless of display language.
    q.key("meta_l");q.type("files");q.key("ret")
    def files_window(im):
        t=compact(words(im,lang="chi_sim+eng",psm="11"))
        return (("thunar" in t or "filemanager" in t or "文件管理器" in t)
                and (("edit" in t and "view" in t and ("bookmarks" in t or "places" in t)) or
                     ("编辑" in t and "查看" in t and ("书签" in t or "位置" in t))))
    wait_frame(q,frame,files_window,seconds=80,gate="b6-thunar")
    q.key("ctrl","l")
    def location(im):
        t=compact(words(im,lang="eng",psm="11"))
        return "/home/mayos" in t
    wait_frame(q,frame,location,seconds=30,gate="b6-thunar-home")
    q.key("esc");q.key("alt","f4")
    print("Installed B6: native launcher opened the real default file manager at the guest home.",flush=True)

if __name__=="__main__":
    if len(sys.argv)!=4 or sys.argv[1] not in ("root","medium"): raise SystemExit(2)
    (root_feature_check if sys.argv[1]=="root" else check_medium)(Path(sys.argv[2]),Path(sys.argv[3]))
