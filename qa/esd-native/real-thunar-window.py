#!/usr/bin/python3 -I
"""Genuine private Openbox/MayOS/stock Thunar host placement regression.

[--baseline] ABS_DESKTOP_ELF ABS_PRISTINE_RC ABS_GENERATOR ABS_THUNAR_PLACE
The runner supplies actual signed pristine stock RC; candidate invokes the
reviewed product generator into its private runtime. Baseline uses stock. No /usr/lib installation or
product binary modification here. Direct actual thunar-place substitutes for
the C shell's unavailable hard-coded installed host path; real guest launcher,
stock Debian 4.20.2 and visual/UI acceptance remain separate.
"""
import ctypes as C
import io
import os
import re
import runpy
import signal
import subprocess as sp
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from gi.repository import Gio,GLib

HERE=Path(__file__).resolve().parent
# Use the reviewed native private-session/process/X11 helpers, never a
# separate simulated window manager, and never open local desktop sessions.
S=runpy.run_path(str(HERE/"real-center-stack.py"))
need=S["need"]; Failure=S["Failure"]; launch=S["launch"]; run=S["run"]
cleanup=S["cleanup"]; wait=S["wait"]; stable=S["stable"]; xdo=S["xdo"]
prop=S["prop"]; rect=S["rect"]; root_ids=S["root_ids"]; active=S["active"]
frame_rect=S["frame_rect"]; external_stack=S["external_stack"]; workarea=S["workarea"]
named=S["named"]; classes=S["classes"]; click=S["click"]; log_seen=S["log_seen"]; log_size=S["log_size"]
FRAME=(1920,1080); PY="/usr/bin/python3"; THUNAR=Path("/usr/bin/thunar")
DB="org.freedesktop.DBus"; DBPATH="/org/freedesktop/DBus"; APP_BUS="org.xfce.Thunar"
stage="isolation"
CONTROL=r"""import gi,signal
gi.require_version('Gtk','3.0')
from gi.repository import Gtk,GLib
w=Gtk.Window(title='Private placement control')
w.set_wmclass('mayos-placement-control','MayOSPlacementControl')
w.set_default_size(300,200);w.move(1200,140)
w.add(Gtk.Label(label='Private placement control'))
w.connect('destroy',Gtk.main_quit)
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT,signal.SIGTERM,lambda:(Gtk.main_quit(),False)[1])
w.show_all();w.present();Gtk.main()
"""


def rule_scope(path, baseline, emit=True):
    need(path.is_absolute() and path.is_file(),"explicit stock-derived Openbox config required")
    data=path.read_bytes()
    need(len(data)<=256*1024,"unexpected Openbox config size")
    ns={"ob":"http://openbox.org/3.4/rc"}
    root=ET.fromstring(data)
    theme=root.findtext("ob:theme/ob:name",namespaces=ns)
    need(theme=="Clearlooks","stock Clearlooks decoration not preserved")
    apps=root.find("ob:applications",ns)
    need(apps is not None,"Openbox applications section absent")
    rules=apps.findall("ob:application",ns)
    if baseline:
        need(not rules,"baseline RC has active placement overrides")
    else:
        need(len(rules)==1 and rules[0].attrib=={"class":"Thunar","role":"Thunar-*","type":"normal"},"candidate RC placement scope incorrect")
        pos=rules[0].find("ob:position",ns)
        need(pos is not None and len(rules[0])==1 and pos.attrib=={"force":"no"}
             and [x.tag.rsplit("}",1)[-1] for x in pos]==["x","y"]
             and [x.text for x in pos]==["center","center"],"candidate RC is not exact non-forced normal Thunar centering")
    if emit:print("rc-scope=stock-no-active-rule" if baseline else "rc-scope=normal-Thunar-role-only+non-force-center+stock-Clearlooks",flush=True)


class NativeX:
    """Actual XQueryTree/XQueryPointer on the guarded private Xvfb only."""
    def __init__(self):
        x=self.lib=C.CDLL("libX11.so.6")
        wid=C.c_ulong; display=C.c_void_p; integer=C.c_int
        x.XOpenDisplay.argtypes=[C.c_char_p];x.XOpenDisplay.restype=display
        x.XDefaultRootWindow.argtypes=[display];x.XDefaultRootWindow.restype=wid
        x.XQueryTree.argtypes=[display,wid,C.POINTER(wid),C.POINTER(wid),C.POINTER(C.POINTER(wid)),C.POINTER(C.c_uint)]
        x.XQueryTree.restype=integer
        x.XQueryPointer.argtypes=[display,wid,C.POINTER(wid),C.POINTER(wid),C.POINTER(integer),
                                  C.POINTER(integer),C.POINTER(integer),C.POINTER(integer),C.POINTER(C.c_uint)]
        x.XQueryPointer.restype=integer
        x.XFree.argtypes=[C.c_void_p];x.XFree.restype=integer
        x.XCloseDisplay.argtypes=[display];x.XCloseDisplay.restype=integer
        self.d=x.XOpenDisplay(None);need(self.d,"cannot open guarded private X display")
        self.root=x.XDefaultRootWindow(self.d)
    def top(self,window):
        current=window
        for _ in range(12):
            rt,pa=C.c_ulong(),C.c_ulong(); kids=C.POINTER(C.c_ulong)(); n=C.c_uint()
            okay=self.lib.XQueryTree(self.d,current,C.byref(rt),C.byref(pa),C.byref(kids),C.byref(n))
            if kids:self.lib.XFree(kids)
            need(okay and rt.value==self.root and pa.value,"invalid WM window ancestry")
            if pa.value==self.root:return current
            current=pa.value
        raise Failure("WM frame ancestry exceeded bound")
    def pointer_child(self):
        rt,child=C.c_ulong(),C.c_ulong()
        rx,ry,wx,wy=C.c_int(),C.c_int(),C.c_int(),C.c_int(); mask=C.c_uint()
        ok=self.lib.XQueryPointer(self.d,self.root,C.byref(rt),C.byref(child),C.byref(rx),C.byref(ry),C.byref(wx),C.byref(wy),C.byref(mask))
        need(ok and rt.value==self.root,"private root pointer unavailable")
        return child.value
    def close(self):
        self.lib.XCloseDisplay(self.d)


def stock_version():
    need(THUNAR.is_file() and os.access(THUNAR,os.X_OK),"stock host Thunar absent")
    raw=run("/usr/bin/dpkg-query","-W","-f=${Version}","thunar").strip()
    need(re.fullmatch(r"[0-9][0-9A-Za-z.+~:-]{0,79}",raw),"stock host package version unavailable")
    print("host-stock-Thunar-package="+raw+" host-probe-not-installed-guest",flush=True)
    need(re.fullmatch(r"(?:[0-9]+:)?(?:4\.18\.8|4\.20\.2)(?:[-+~][0-9A-Za-z.+~:-]+)?",raw),
         "supported genuine signed stock Thunar 4.18.8 or 4.20.2 required")
    return raw


def authentic_normal(pid):
    ids=[]
    for wid in root_ids("_NET_CLIENT_LIST"):
        data=prop(wid,"WM_CLASS","_NET_WM_PID","_NET_WM_WINDOW_TYPE","WM_TRANSIENT_FOR")
        if not re.search(r'^WM_CLASS\(STRING\) = "(?:thunar|Thunar)", "Thunar"$',data,re.M):continue
        need(f"_NET_WM_PID(CARDINAL) = {pid}" in data.splitlines(),"unexpected Thunar WM_CLASS window owner")
        trans=re.search(r"WM_TRANSIENT_FOR\(WINDOW\): window id # (0x[0-9a-fA-F]+)",data)
        if "_NET_WM_WINDOW_TYPE_NORMAL" in data and (trans is None or int(trans[1],16)==0):
            ids.append(wid)
    need(len(ids)<=1,"multiple normal Thunar windows")
    return ids


def geometry(x,window):
    outer_id=x.top(window); need(outer_id!=window,"Openbox has not reparented Thunar")
    outer=rect(outer_id); actual=rect(window); estimated=frame_rect(window)
    need(actual[4] and outer[4] and estimated[4],"real frame or client is not IsViewable")
    need(all(abs(i-j)<=3 for i,j in zip(outer[:4],estimated[:4])),"actual WM frame disagrees with EWMH frame extents")
    need(outer[0]<=actual[0]<=outer[0]+16 and 9<=actual[1]-outer[1]<=65
         and actual[2]<=outer[2] and actual[3]<outer[3],"normal decoration/client geometry invalid")
    return outer_id,outer,actual


def centered_and_clear(box,area):
    x,y,w,h,vis=box;ax,ay,aw,ah=area
    center=abs((2*x+w)-(2*ax+aw))<=160 and abs((2*y+h)-(2*ay+ah))<=160
    clear=vis and x>=ax and x+w<=ax+aw and y>=max(ay,48)
    clear=clear and y+h<=min(ay+ah,960)
    return center,clear


def move_frame(native,window,left,top):
    # Genuine WM client move; compensate only for measured frame/client
    # gravity coordinates, no direct X reparenting or forged decoration.
    xx,yy=left,top
    for n in range(2):
        xdo("windowmove","--sync",hex(window),xx,yy)
        after=geometry(native,window)[1]
        if abs(after[0]-left)<=4 and abs(after[1]-top)<=4:return after
        xx+=left-after[0];yy+=top-after[1]
    raise Failure("user move did not put the genuine frame at intended position")


def frame_pixels():
    import gi
    gi.require_version("Gdk","3.0")
    from gi.repository import Gdk
    from PIL import Image
    ready,_=Gdk.init_check([]);need(ready,"private GDK root unavailable")
    root=Gdk.get_default_root_window()
    need(root is not None and tuple(root.get_geometry()[2:])==FRAME,"private GDK root geometry changed")
    p=Gdk.pixbuf_get_from_window(root,0,0,*FRAME)
    need(p is not None and (p.get_width(),p.get_height())==FRAME and p.get_n_channels() in (3,4),
         "actual private frame unavailable")
    mode="RGB" if p.get_n_channels()==3 else "RGBA"
    return Image.frombytes(mode,FRAME,bytes(p.get_pixels()),"raw",mode,p.get_rowstride(),1).convert("RGB")


def title_sample(native,window):
    wid,outer,client=geometry(native,window)
    fx,fy,fw,fh,_=outer; top=client[1]-fy
    need(fx>=0 and fy>=0 and fx+fw<=FRAME[0] and fy+fh<=FRAME[1],"cannot inspect partially out-of-screen frame")
    # Blank titlebar bands on either side of centered window title; avoid
    # window buttons, icon and text. All samples are actual root pixels.
    pts=[(int(fw*f),yy) for f in (.14,.18,.22,.27,.32,.68,.72,.76)
         for yy in (3,max(4,top//2),top-4)]
    im=frame_pixels()
    pixels=[im.getpixel((fx+dx,fy+dy)) for dx,dy in pts]
    return pixels,(fx+int(fw*.18),fy+max(4,top//2))


def decoration_visible(reference,current):
    need(len(reference)==len(current),"title pixel geometry changed")
    matches=sum(max(abs(a-b) for a,b in zip(x,y))<=16 for x,y in zip(reference,current))
    return matches>=.85*len(reference)


def blue_active(pixels):
    return sum(b-r>=25 and g-r>=12 and b>110 for r,g,b in pixels)>=.7*len(pixels)


def topbar_files():
    from PIL import Image
    judge=runpy.run_path(str(HERE/"thunar-visual.py"))
    deadline=time.monotonic()+9
    def ocr(im,lang="chi_sim+eng",psm="7"):
        need(lang in ("chi_sim+eng","chi_sim","eng") and str(psm)=="7","unexpected host OCR command")
        left=deadline-time.monotonic()
        need(left>0,"actual host topbar OCR exceeded budget")
        buf=io.BytesIO();im.save(buf,format="PNG")
        result=sp.run(["/usr/bin/tesseract","stdin","stdout","-l",lang,"--psm","7"],input=buf.getvalue(),
                      stdout=sp.PIPE,stderr=sp.DEVNULL,timeout=min(4,left),check=True,env=dict(os.environ,OMP_THREAD_LIMIT="2"))
        return result.stdout.decode("utf-8")
    return judge["focus_topbar"](frame_pixels(),[],ocr)


def main(shell_binary,pristine_rc,generator,place,baseline):
    global stage
    home,runtime,address=S["private_session"]()
    for p in (shell_binary,pristine_rc,generator,place):
        need(p.is_absolute() and p.is_file(),"explicit reviewed absolute inputs required")
    with shell_binary.open("rb") as f:need(f.read(4)==b"\x7fELF" and os.access(shell_binary,os.X_OK),"not a genuine executable shell ELF")
    rule_scope(pristine_rc,True,emit=baseline)
    version=stock_version()
    os.umask(0o077)
    rc=pristine_rc
    if not baseline:
        rc=runtime/"mayos-real-thunar-rc.xml"
        need(not rc.exists(),"private generated config already exists")
        run(PY,"-I","-B",generator,pristine_rc,rc)
        rule_scope(rc,False)
    os.environ.update(GDK_BACKEND="x11",GSETTINGS_BACKEND="memory",NO_AT_BRIDGE="1",LC_ALL="C.UTF-8",
                      XDG_CURRENT_DESKTOP="MayOS",MAYOS_FILE_MANAGER="thunar")
    for folder in ("Desktop","Documents","Downloads","Pictures","Videos"):(home/folder).mkdir()
    need(not root_ids("_NET_SUPPORTING_WM_CHECK") and not named("MayOS Desktop"),"pre-existing WM or desktop prohibited")
    text=run("/usr/bin/xwininfo","-root","-stats")
    need(re.search(r"^\s*Width:\s*1920\s*$",text,re.M) and re.search(r"^\s*Height:\s*1080\s*$",text,re.M),"private native 1080p Xvfb required")
    conn=Gio.DBusConnection.new_for_address_sync(address,Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT|Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,None,None)
    conn.set_exit_on_close(False)
    def driver(method,value,reply):
        return conn.call_sync(DB,DBPATH,DB,method,GLib.Variant("(s)",(value,)),GLib.VariantType.new(reply),
                              Gio.DBusCallFlags.NO_AUTO_START,1500,None).unpack()[0]
    need(not driver("NameHasOwner",APP_BUS,"(b)"),"unexpected pre-existing Thunar private bus owner")
    stage="real Openbox and installed shell"
    wm=launch(["/usr/bin/openbox","--config-file",str(rc),"--sm-disable"])
    def wm_ready():
        need(wm.poll() is None,"Openbox failed to start")
        clients=root_ids("_NET_SUPPORTING_WM_CHECK")
        return clients and '_NET_WM_NAME(UTF8_STRING) = "Openbox"' in prop(clients[0],"_NET_WM_NAME").splitlines()
    wait(wm_ready,"actual Openbox not ready")
    native=NativeX()
    try:
        with tempfile.TemporaryFile(dir=runtime) as log:
            shell_proc=launch([str(shell_binary)],log=log)
            wait(lambda:shell_proc.poll() is None and log_seen(log,b"MayOS: desktop ready"),"authentic desktop not ready",16)
            shell=wait(lambda:named("MayOS Desktop"),"authentic shell missing")[0]
            need(named("MayOS Desktop")==[shell],"multiple shell windows")
            xdo("windowactivate","--sync",hex(shell));wait(lambda:active(shell),"initial shell focus unavailable")
            before=log_size(log)
            xdo("key","--clearmodifiers","F1")
            wait(lambda:active(shell) and log_seen(log,b"MayOS: active application menu: terminal",before),"real F1 embedded terminal not selected")
            stage="authentic product launch and Thunar identity"
            # Exact MayOS thunar-place is executed directly because its host
            # /usr/lib path is deliberately not installed or overridden.
            thunar=launch([PY,"-I","-B",str(place),"home"])
            def owned_name():
                if not driver("NameHasOwner",APP_BUS,"(b)"):return None
                return driver("GetNameOwner",APP_BUS,"(s)")
            unique=wait(owned_name,"actual Thunar D-Bus name missing",15)
            pid=driver("GetConnectionUnixProcessID",unique,"(u)")
            def identity():
                return (Gio.dbus_is_unique_name(unique) and driver("GetNameOwner",APP_BUS,"(s)")==unique
                        and driver("GetConnectionUnixProcessID",unique,"(u)")==pid
                        and driver("GetConnectionUnixUser",unique,"(u)")==os.getuid() and pid==thunar.pid
                        and thunar.poll() is None and (Path("/proc")/str(pid)/"exe").resolve()==THUNAR.resolve())
            need(identity(),"private Thunar unique owner/PID/UID/executable mismatch")
            window=wait(lambda:authentic_normal(pid),"actual normal Thunar did not map",15)[0]
            wait(lambda:active(window) and rect(window)[4],"actual Thunar not active and viewable")
            role=bool(re.search(r'^WM_WINDOW_ROLE\(STRING\) = "Thunar-[0-9]+-[0-9]+"$',prop(window,"WM_WINDOW_ROLE"),re.M))
            print("host-window-role="+("real-Thunar-main-role" if role else "no-stock-main-role"),flush=True)
            # No fake WM role or test-only configuration: a stock host
            # edition without the real main-window role cannot qualify this
            # production placement rule. Use the exact supported program.
            need(role,"stock host Thunar main-window role absent; production rule not testable here")
            outer_id,initial,client=geometry(native,window);area=workarea()
            center,clear=centered_and_clear(initial,area)
            print("initial=real-Thunar+WM_CLASS+owner+PID+UID+active+map+frame-extents centered="+("yes" if center else "no")+
                  " clear-status-dock="+("yes" if clear else "no"),flush=True)
            if not baseline:
                need(center and clear,"candidate normal Thunar did not center clear of status/Dock")
                stage="candidate natural stacking and actual Files focus"
                stable(lambda:authentic_normal(pid)==[window] and external_stack(shell,window) and centered_and_clear(geometry(native,window)[1],area)==(True,True),
                       "candidate actual Thunar focus/stack/center not stable")
                need(topbar_files(),"actual MayOS native Files focus chrome missing")
            else:
                # Observe default placement exactly as it occurred; only then
                # arrange a visible reference title for the real user move A/B.
                if not (center and clear):
                    ax,ay,aw,ah=area
                    move_frame(native,window,ax+(aw-initial[2])//2,ay+(ah-initial[3])//2)
                    wait(lambda:active(window),"baseline reference window focus unavailable")
            stage="real Openbox decoration reference and user upper-left movement"
            reference,_=title_sample(native,window)
            need(blue_active(reference),"clear active Clearlooks title reference unavailable")
            moved=move_frame(native,window,max(0,area[0]),max(0,area[1]))
            need(moved[0]<=area[0]+4 and moved[1]<=area[1]+4 and moved[1]<48,"real user movement did not intersect status strip")
            wait(lambda:active(window),"Thunar focus lost after actual move")
            need(identity() and authentic_normal(pid)==[window],"owner/window changed after actual move")
            # Allow asynchronous Shape/ConfigureNotify to settle. No
            # screenshots written and no title coordinates or pixels emitted.
            time.sleep(.7)
            now,point=title_sample(native,window); visible=decoration_visible(reference,now) and blue_active(now)
            xdo("mousemove","--sync",*point);time.sleep(.15)
            hit=native.pointer_child();fid=native.top(window)
            hit_frame=bool(hit and hit==fid)
            over_menu=bool(hit and hit in named("MayOS Menu Bar",managed=False))
            if baseline:
                print("baseline-only moved-user-title-visible="+("yes" if visible else "no")+
                      " pointer-root-child="+("frame" if hit_frame else "menu-overlay" if over_menu else "other")+
                      " shell-below="+("yes" if "_NET_WM_STATE_BELOW" in S["state"](shell) else "no"),flush=True)
                cleanup();conn.close_sync(None);return
            stage="candidate unoccluded actual WM frame click"
            need(visible and hit_frame and not over_menu and native.top(window)==fid==outer_id,
                 "candidate user-moved title is obscured or pointer hits shell menu instead of real frame")
            # Real click on the verified same XID's decoration, no guessed
            # event delivery. Verify actual WM active client after click.
            xdo("click",1)
            wait(lambda:active(window) and native.top(window)==fid and native.pointer_child()==fid,
                 "actual title click lost Thunar focus or hit ancestry")
            post,_=title_sample(native,window)
            need(decoration_visible(reference,post) and blue_active(post),"real title click exposed obscuring overlay")
            stable(lambda:active(window) and native.pointer_child()==fid and external_stack(shell,window) and identity(),
                   "candidate real title click/stack not stable")
            print("moved-title=actual-Clearlooks-pixels+XQueryPointer-frame-ancestor+real-click-active+not-menu-overlay",flush=True)
            stage="user movement followed by ordinary focus restoration"
            away=move_frame(native,window,area[0]+95,area[1]+140)
            xdo("windowactivate","--sync",hex(shell));wait(lambda:active(shell),"explicit shell focus unavailable")
            xdo("windowactivate","--sync",hex(window));wait(lambda:active(window),"user Thunar reactivation unavailable")
            again=geometry(native,window)[1]
            need(native.top(window)==fid and all(abs(a-b)<=4 for a,b in zip(again[:4],away[:4])) and identity(),
                 "same Thunar reactivation reset user placement")
            print("user-placement=same-real-XID+retained-on-refocus",flush=True)
            stage="actual transient Thunar dialog outside normal placement rule"
            # Genuine stock Create Folder dialog; Escape cancels. It must
            # remain transient for the real non-centered Thunar window.
            xdo("key","--clearmodifiers","ctrl+shift+n")
            def dialog_window():
                for wid in root_ids("_NET_CLIENT_LIST"):
                    if wid==window:continue
                    data=prop(wid,"WM_TRANSIENT_FOR","_NET_WM_WINDOW_TYPE","_NET_WM_PID","WM_CLASS")
                    transient=re.search(r"WM_TRANSIENT_FOR\(WINDOW\): window id # (0x[0-9a-fA-F]+)",data)
                    if (transient and int(transient[1],16)==window and "_NET_WM_WINDOW_TYPE_DIALOG" in data
                        and f"_NET_WM_PID(CARDINAL) = {pid}" in data.splitlines() and active(wid)):return wid
                return None
            dlg=wait(dialog_window,"actual Thunar transient dialog did not map/activate")
            dr=geometry(native,dlg)[1]; tr=geometry(native,window)[1]
            need(abs((2*dr[0]+dr[2])-(2*tr[0]+tr[2]))<=220 and abs((2*dr[1]+dr[3])-(2*tr[1]+tr[3]))<=220,
                 "normal centering rule appears to affect the actual transient dialog")
            xdo("key","--clearmodifiers","Escape");wait(lambda:dlg not in root_ids("_NET_CLIENT_LIST") and active(window),"dialog cancellation did not restore Thunar")
            print("real-Thunar-dialog=transient+parent-position+cancelled",flush=True)
            stage="ordinary GTK unrelated application placement"
            control=launch([PY,"-I","-B","-c",CONTROL])
            cw=wait(lambda:classes(("mayos-placement-control","MayOSPlacementControl"),control.pid),"ordinary GTK control missing")[0]
            wait(lambda:active(cw),"ordinary GTK control not focused")
            cr=geometry(native,cw)[1]
            need(abs(cr[0]-1200)<=40 and abs(cr[1]-140)<=40 and not centered_and_clear(cr,area)[0],
                 "unrelated requested GTK placement was centered")
            print("other-normal-GTK=real-explicit-position-retained+not-Thunar-rule",flush=True)
            need(identity() and thunar.poll() is None and shell_proc.poll() is None and wm.poll() is None,
                 "authentic session owner unexpectedly exited")
            cleanup()
        conn.close_sync(None)
    finally:
        native.close()


def interrupted(signum,frame):
    raise Failure("global deadline or interruption")


if __name__=="__main__":
    args=sys.argv[1:];baseline=len(args)==5 and args[0]=="--baseline"
    if baseline:args=args[1:]
    if len(args)!=4:sys.exit("usage: real-thunar-window.py [--baseline] ABS_DESKTOP_ELF ABS_PRISTINE_RC ABS_GENERATOR ABS_THUNAR_PLACE")
    signal.signal(signal.SIGALRM,interrupted);signal.signal(signal.SIGTERM,interrupted);signal.alarm(80)
    try:
        try:main(*(Path(arg) for arg in args),baseline)
        finally:signal.alarm(0);cleanup()
    except Failure as exc:
        sys.exit(f"MayOS real Thunar window preflight FAIL ({stage}): {exc}")
    except (OSError,ValueError,KeyError,ET.ParseError,GLib.Error,sp.SubprocessError) as exc:
        sys.exit(f"MayOS real Thunar window preflight FAIL ({stage}): {type(exc).__name__}")
    print("MAYOS_REAL_THUNAR_WINDOW_BASELINE=OBSERVED" if baseline else "MAYOS_REAL_THUNAR_WINDOW_PREFLIGHT=PASS",flush=True)
