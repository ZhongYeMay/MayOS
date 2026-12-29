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
    at=a.find(ns+"theme/"+ns+"name"); bt=b.find(ns+"theme/"+ns+"name")
    require(at is not None and bt is not None and bt.text=="MayOS-Classic",
            "classic Openbox theme not selected")
    bt.text=at.text
    def semantic(node):
        return (node.tag,sorted(node.attrib.items()),(node.text or "").strip(),
                (node.tail or "").strip(),tuple(semantic(c) for c in node))
    require(semantic(a)==semantic(b), "unrelated Openbox bindings or other policy changed")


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
           "../apps/mayos_devices.py":"/usr/lib/mayos/apps/mayos_devices.py",
           "../apps/mayos_native_drivers.py":"/usr/lib/mayos/apps/mayos_native_drivers.py",
           "../apps/mayos_driver_media.py":"/usr/lib/mayos/apps/mayos_driver_media.py",
           "../apps/mayos_power.py":"/usr/lib/mayos/apps/mayos_power.py",
           "../apps/power_native.py":"/usr/lib/mayos/apps/power_native.py",
           "org.mayos.Power.desktop":"/usr/share/applications/org.mayos.Power.desktop",
           "disk.py":"/usr/sbin/mayos-linux-update",
           "prepare-miku-theme.py":"/usr/bin/mayos-prepare-miku"}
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
    # Compare production staged classic files, not an approximation of toolkit behavior.
    for local, target in {
        "classic-gtk.css":"/usr/share/themes/MayOS-Classic/gtk-3.0/gtk.css",
        "classic-controls.css":"/usr/share/themes/MayOS-Classic/gtk-3.0/classic-controls.css",
        "classic-gtk-hc.css":"/usr/share/themes/MayOS-Classic-HC/gtk-3.0/gtk.css",
        "classic-openbox.themerc":"/usr/share/themes/MayOS-Classic/openbox-3/themerc",
        "classic-gtk-settings.ini":"/etc/gtk-3.0/settings.ini",
    }.items():
        require(run("debugfs","-R","cat "+target,str(image))==(src/local).read_bytes(),
                "classic installed byte mismatch: "+target)
    for px in (16,24,32,48,128):
        target=f"/usr/share/icons/hicolor/{px}x{px}/apps/org.mayos.NotificationCenter.png"
        require(run("debugfs","-R","cat "+target,str(image))==
                (source/f"assets/classic/fdo/{px}/NotificationCenter.png").read_bytes(),
                "notification icon drift")
    require(run("debugfs","-R","cat /usr/bin/mayos-desktop",str(image))==
            (source/"build/linux/mayos-desktop-installed").read_bytes(),"installed desktop ELF drift")
    print("W2K installed root: exact classic GTK, Openbox, icons, native desktop and real Thunar.")


def check_medium(source,iso):
    require(iso.name=="MayOS-W2K-QA.iso" and stat.S_ISREG(iso.lstat().st_mode),"not the named real ISO")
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


if __name__=="__main__":
    require(len(sys.argv)==4 and sys.argv[1] in ("root","medium"),"usage: gate.py root|medium SOURCE IMAGE")
    (root_feature_check if sys.argv[1]=="root" else check_medium)(Path(sys.argv[2]),Path(sys.argv[3]))
