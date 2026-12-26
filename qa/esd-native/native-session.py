#!/usr/bin/env python3
"""D86: genuine local QEMU clean-install + no-ISO native session. No fixture-image mode."""
import errno
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import runpy
import select
import shutil
import stat
import struct
import subprocess as sp
import sys
import time
import zlib

GIB=1<<30
MIB=1<<20
DISK=32*GIB
FRAME=(1920,1080)
SOURCE="944ebedf4fb0a65f12d0fe79c531587eeac02b80b0d281be31643389beca89e9"
ABOUT="MayOS-QA-About-1080p.png"
FAST="MayOS-QA-Terminal-fastfetch-1080p.png"
RELEASE_GATE=runpy.run_path(str(Path(__file__).with_name("b6-release-gate.py")))
OVMF_CODE=Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
OVMF_VARS=Path("/usr/share/OVMF/OVMF_VARS_4M.fd")

def need(ok, why):
    if not ok: raise ValueError(why)

def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def json_out(path, info):
    with path.open("x") as f: json.dump(info,f,sort_keys=True)

def scratch(path,mode=0o700):
    path.mkdir(mode=mode)
    return path

def regular(path, size=None):
    st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and (size is None or st.st_size==size),"unexpected regular test file")
    return st

def immutable(path,size=None):
    st=regular(path,size)
    need(not st.st_mode & 0o222,"protected test backing is not read-only")
    return st

def blank(path):
    with path.open("xb") as f: f.truncate(DISK)
    path.chmod(0o400)
    st=immutable(path,DISK)
    need(st.st_uid==os.getuid() and st.st_blocks==0,"new scratch backing is not wholly sparse")
    with path.open("rb") as f:
        try: os.lseek(f.fileno(),0,os.SEEK_DATA)
        except OSError as e: need(e.errno==errno.ENXIO,"cannot prove all-zero disk")
        else: raise ValueError("new disk already has a data extent")
    return st

def block(driver,node,**kwargs):
    return ["-blockdev",json.dumps(dict(driver=driver,**{"node-name":node},**kwargs),separators=(",",":"))]

def graph(paused, nodes, pdev, nic, optical):
    need(paused.get("running") is False and paused.get("status") in {"paused","prelaunch"},"QEMU CPU is not paused")
    expected={"fw-code-file":True,"fw-code":True,"fw-vars-file":False,"fw-vars":False,
              "data-base-file":True,"data-base":True,"data-top-file":False,"data-top":False}
    if optical: expected.update({"qa-iso-file":True,"qa-iso":True})
    actual={n["node-name"]:n for n in nodes}
    need(len(actual)==len(nodes) and actual.keys()==expected.keys(),"unexpected QEMU data graph")
    for name,v in expected.items():
        need(actual[name].get("ro") is v,"QEMU node has wrong write state: "+name)
    wanted_drivers={k:"file" if k.endswith("-file") else "qcow2" if k=="data-top" else "raw" for k in expected}
    need(all(actual[k].get("drv")==v for k,v in wanted_drivers.items()),"wrong QEMU backend format")
    need(actual["data-top"]["image"]["virtual-size"]==DISK and actual["data-base"]["image"]["virtual-size"]==DISK,
         "not the owned 32 GiB qcow2 over raw")
    parents=actual["data-top"]["image"].get("backing-image",{})
    need(parents.get("format")=="raw" and parents.get("virtual-size")==DISK and not parents.get("backing-image"),
         "QEMU qcow2 backing chain not exact")
    wanted={"qa-vga","qa-disk","qa-usb","qa-tablet"}|({"qa-cd"} if optical else set())
    need({n["name"] for n in pdev if n.get("type","").startswith("child<")} == wanted,"unexpected guest peripheral")
    need(nic==[],"guest NIC exists")
    return True

def inspect_fds(pid,files):
    got={}
    for name,path,writable in files:
        st=regular(path)
        matches=[]
        for fd in Path(f"/proc/{pid}/fd").iterdir():
            try:
                target=fd.stat()
                if (target.st_dev,target.st_ino)!=(st.st_dev,st.st_ino):continue
                info=Path(f"/proc/{pid}/fdinfo/{fd.name}").read_text()
            except FileNotFoundError: continue
            flags=int(re.search(r"^flags:\s+([0-7]+)$",info,re.M)[1],8)
            matches.append(flags & os.O_ACCMODE)
        need(bool(matches) and set(matches)==({os.O_RDWR} if writable else {os.O_RDONLY}),"incorrect or missing host FD: "+name)
        got[name]={"access":"rw" if writable else "ro","count":len(matches)}
    return got

# Fixed operation/stage labels for failure localization only. No QMP command
# arguments, pressed keys, IDs, process identifiers, guest logs or images.
QMP_DIAG_OPERATIONS=frozenset(("greeting","qmp_capabilities","send-key",
    "input-send-event","query-blockstats","query-status","query-named-block-nodes",
    "qom-list","query-rx-filter","cont","screendump","shutdown-event"))
QMP_DIAG_STAGES=frozenset(("handshake","preflight","start","guest","shutdown","postcheck"))
QMP_DIAG_REJECTIONS={"QMP timed out":"read-timeout",
    "missing QMP reply":"reply-deadline","QMP ended before required receipt":"ended"}

def qmp_diagnostic_context(optical):
    return {"phase":"installer" if optical else "installed",
            "stage":"handshake","operation":"greeting",
            "active_gate":"none","last_gate":"none"}

def report_qmp_diagnostic(ctx,proc,exc):
    reason=QMP_DIAG_REJECTIONS.get(str(exc))
    if reason is None:return
    def bounded(key,allowed):
        value=ctx.get(key)
        return value if isinstance(value,str) and value in allowed else "unknown"
    code=proc.poll()
    status="running" if code is None else "exit-zero" if code==0 else "exit-nonzero"
    fields=(("phase",bounded("phase",("installer","installed"))),
            ("stage",bounded("stage",QMP_DIAG_STAGES)),
            ("operation",bounded("operation",QMP_DIAG_OPERATIONS)),
            ("active-gate",bounded("active_gate",FRAME_GATES|{"none"})),
            ("last-positive-gate",bounded("last_gate",FRAME_GATES|{"none"})),
            ("process",status),("reason",reason))
    print("Native QMP diagnostic (non-acceptance): "+" ".join(k+"="+v for k,v in fields),flush=True)

class Qmp:
    def __init__(self, proc, diag):
        self.p=proc
        self.diag=diag
        self.buf=b""
        self.events=[]
        self.serial_num=0
        need("QMP" in self.read(12),"missing independent QMP handshake")
        self.call("qmp_capabilities")
    def read(self, seconds):
        limit=time.monotonic()+seconds
        fd=self.p.stdout.fileno()
        while b"\n" not in self.buf:
            need(time.monotonic()<limit,"QMP timed out")
            if not select.select([fd],[],[],max(0,limit-time.monotonic()))[0]: continue
            more=os.read(fd,65536)
            need(bool(more),"QMP ended before required receipt")
            self.buf+=more
            need(len(self.buf)<8*MIB,"excess QMP output")
        line,self.buf=self.buf.split(b"\n",1)
        return json.loads(line)
    def call(self, name, arg=None):
        self.diag["operation"]=name if name in QMP_DIAG_OPERATIONS else "unknown"
        self.serial_num+=1
        entry={"execute":name,"id":self.serial_num}
        if arg is not None:entry["arguments"]=arg
        self.p.stdin.write(json.dumps(entry,separators=(",",":")).encode()+b"\n")
        self.p.stdin.flush()
        limit=time.monotonic()+25
        while time.monotonic()<limit:
            r=self.read(max(0,limit-time.monotonic()))
            if "event" in r:
                self.events.append(r)
                continue
            need(r.get("id")==self.serial_num and "return" in r,"QMP returned error for "+name)
            return r["return"]
        raise ValueError("missing QMP reply")
    def key(self,*keys):
        self.call("send-key",{"keys":[{"type":"qcode","data":k} for k in keys],"hold-time":85})
        time.sleep(.16)
    def type(self,value):
        for char in value:
            need(char.isascii() and (char.isalnum() or char==" "),"unsupported verified native entry")
            if char==" ":self.key("spc")
            elif char.isupper():self.key("shift",char.lower())
            else:self.key(char)
    def click(self,x,y):
        need(0<x<FRAME[0] and 0<y<FRAME[1],"out-of-frame input refused")
        self.call("input-send-event", {"events":[
            {"type":"abs","data":{"axis":"x","value":round(x*32767/(FRAME[0]-1))}},
            {"type":"abs","data":{"axis":"y","value":round(y*32767/(FRAME[1]-1))}}]})
        self.call("input-send-event",{"events":[{"type":"btn","data":{"down":True,"button":"left"}}]})
        time.sleep(.09)
        self.call("input-send-event",{"events":[{"type":"btn","data":{"down":False,"button":"left"}}]})
        time.sleep(.2)
    def wait_shutdown(self):
        self.diag["operation"]="shutdown-event"
        limit=time.monotonic()+120
        while not any(r.get("event")=="SHUTDOWN" and r.get("data",{}).get("guest") is True and r.get("data",{}).get("reason")=="guest-shutdown" for r in self.events):
            self.events.append(self.read(max(0,limit-time.monotonic())))
        need(self.p.wait(timeout=20)==0,"guest QEMU exit was not clean")
    def zero_writes(self):
        rows=self.call("query-blockstats",{"query-nodes":True})
        r=[r["stats"] for r in rows if r.get("node-name")=="data-top"]
        need(len(r)==1 and r[0]["wr_bytes"]==r[0]["wr_operations"]==0,"guest wrote before explicit install")

def phase(dirpath, base, iso, operate):
    immutable(base,DISK)
    code=OVMF_CODE
    original_vars=OVMF_VARS
    need(code.is_file() and original_vars.is_file() and not os.access(code,os.W_OK),"missing protected OVMF")
    code=code.resolve(strict=True); original_vars=original_vars.resolve(strict=True)
    st=regular(code); oldcode=sha(code)
    vars=dirpath/"vars.fd"
    shutil.copyfile(original_vars,vars)
    vars.chmod(0o600)
    need(sha(vars)==sha(original_vars),"wrong pristine firmware variables")
    top=dirpath/"top.qcow2"
    sp.run(["qemu-img","create","-f","qcow2","-F","raw","-b",str(base),str(top),str(DISK)],check=True,stdout=sp.DEVNULL)
    check=json.loads(sp.check_output(["qemu-img","info","--output=json","--backing-chain",str(top)]))
    need([(i["format"],i["virtual-size"]) for i in check]==[("qcow2",DISK),("raw",DISK)]
         and Path(check[1]["filename"]).resolve(strict=True)==base and check[0]["actual-size"]<MIB*2,
         "wrong fresh disposable qcow2")
    serial=dirpath/"guest.uart"
    capture=dirpath/"frame.png"
    args=["qemu-system-x86_64","-no-user-config","-nodefaults","-no-reboot","-S",
          "-machine","q35,accel=tcg,pflash0=fw-code,pflash1=fw-vars",
          "-m","3072","-smp","2","-nic","none","-display","none","-qmp","stdio","-monitor","none",
          "-serial","file:"+str(serial),"-device","VGA,id=qa-vga,edid=on,xres=1920,yres=1080",
          "-device","qemu-xhci,id=qa-usb","-device","usb-tablet,bus=qa-usb.0,id=qa-tablet"]
    fds=[("firmware-code",code,False),("firmware-vars",vars,True),("sealed-base",base,False),("disposable-top",top,True)]
    for h,p,ro in [("fw-code",code,True),("fw-vars",vars,False),("data-base",base,True),("data-top",top,False)]+(
        [("qa-iso",iso,True)] if iso is not None else []):
        args+=block("file",h+"-file",filename=str(p),**{"read-only":ro})
        opts={"file":h+"-file","read-only":ro}
        if h=="data-top":opts["backing"]="data-base"
        args+=block("qcow2" if h=="data-top" else "raw",h,**opts)
    args+=["-device","virtio-blk-pci,id=qa-disk,drive=data-top,bootindex="+("2" if iso else "1")]
    if iso is not None:
        immutable(iso)
        args+=["-device","ide-cd,id=qa-cd,bus=ide.2,drive=qa-iso,bootindex=1"]
        fds.append(("verified-optical",iso,False))
    context=qmp_diagnostic_context(bool(iso))
    with (dirpath/"qemu.own.stderr").open("xb") as err:
        p=sp.Popen(args,stdin=sp.PIPE,stdout=sp.PIPE,stderr=err,bufsize=0)
        try:
            q=Qmp(p,context)
            context["stage"]="preflight"
            graph(q.call("query-status"),q.call("query-named-block-nodes"),
                  q.call("qom-list",{"path":"/machine/peripheral"}),q.call("query-rx-filter"),bool(iso))
            b=[r for r in q.call("query-named-block-nodes") if r.get("node-name")=="data-top"][0]
            need(Path(b["image"]["backing-image"]["filename"]).resolve(strict=True)==base,"QMP selected a different backing")
            f=inspect_fds(p.pid,fds)
            need(regular(serial).st_size==0,"pre-CPU guest UART was not empty")
            q.zero_writes()
            context["stage"]="start"
            q.call("cont")
            context["stage"]="guest"
            result=operate(q,serial,capture)
            context["stage"]="shutdown"
            q.wait_shutdown()
            context["stage"]="postcheck"
            need((regular(code).st_dev,regular(code).st_ino)==(st.st_dev,st.st_ino) and sha(code)==oldcode,
                 "firmware code changed")
            return top,{"paused_graph":True,"pre_cpu_uart_bytes":0,"no_nic":True,"no_share":True,
                       "optical":bool(iso),"fd_access":f,"guest_shutdown":True,"exit_code":0,**result}
        except ValueError as exc:
            report_qmp_diagnostic(context,p,exc)
            raise
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=10)
                except sp.TimeoutExpired:p.kill();p.wait()
            p.stdin.close();p.stdout.close()

def wait_serial(serial, positive, timeout=80, *, mid_probe=None):
    end=time.monotonic()+timeout
    probe_at=end-timeout*2/3
    while time.monotonic()<end:
        need(regular(serial).st_size<4*MIB,"unsafe or excessive UART")
        data=serial.read_text(errors="replace").splitlines()
        need(not any("MAYOS_INSTALL_FAILED=" in s or "MayOS OOBE: save failed" in s for s in data),
             "genuine native stage returned failure")
        if positive in data:return
        if mid_probe is not None and time.monotonic()>=probe_at:
            mid_probe()
            mid_probe=None
        time.sleep(.4)
    raise ValueError("native stage did not become ready: "+positive)

# Phase B's installed X11 process is the unprivileged MayOS account. Its
# existing systemd service forwards stderr to the serial console; journald
# frames an actual log message with the ExecStart basename, PID, and optional
# canonical monotonic timestamp. Recognize only these fixed native events.
INSTALLED_SERIAL_GATES = frozenset(("MayOS OOBE: welcome", "MayOS OOBE: account",
                                    "MayOS OOBE: review", "MayOS OOBE: saved",
                                    "MayOS: desktop ready",
                                    "MayOS Linux desktop: requesting power off via logind"))
INSTALLED_BOOT_DIAG = (("home-mounted","MayOS Linux: mounted separate ext4 user data"),
                       ("x11-ready","MayOS Linux desktop: installed X11 backend ready"),
                       ("profile-ready","MayOS Linux: persistent desktop storage ready"),
                       ("oobe-welcome","MayOS OOBE: welcome"),
                       ("desktop-ready","MayOS: desktop ready"))
INSTALLED_CONSOLE_RECORD = re.compile(
    rb"(?:\[( {0,4}(?:0|[1-9][0-9]{0,9}))\.([0-9]{6})\] )?"
    rb"start-desktop\[([1-9][0-9]{0,9})\]: (.+)")

def installed_record(line,positive):
    if positive not in INSTALLED_SERIAL_GATES and positive not in tuple(x[1] for x in INSTALLED_BOOT_DIAG):
        return False
    if line==positive:
        return True
    # Both complete direct UART lines and exact known service envelopes are
    # genuine native source events. No substring, broad prefix or ANSI stripping.
    # The root mount-home script reports directly, not through start-desktop.
    if positive=="MayOS Linux: mounted separate ext4 user data":
        return False
    m=INSTALLED_CONSOLE_RECORD.fullmatch(line.encode("utf-8"))
    if m is None or m[4]!=positive.encode("ascii") or int(m[3])>2147483647:
        return False
    return m[1] is None or m[1]==f"{int(m[1]):5d}".encode("ascii")

def installed_lines(data,start):
    # Only LF-terminated complete records, optionally the UART's CRLF.
    # Offsets keep the next ordered installed event out of earlier history.
    cursor=start
    for line in data[start:].split(b"\n")[:-1]:
        cursor+=len(line)+1
        yield cursor,line.removesuffix(b"\r").decode("utf-8",errors="replace")

def wait_installed_serial(serial,positive,cursor,timeout):
    need(serial.name=="guest.uart" and serial.parent.name=="vm-B" and
         positive in INSTALLED_SERIAL_GATES and type(cursor) is int and cursor>=0,
         "installed serial gate is for the reviewed phase B only")
    end=time.monotonic()+timeout
    data=b""
    while time.monotonic()<end:
        need(regular(serial).st_size<4*MIB,"unsafe or excessive UART")
        data=serial.read_bytes()
        need(cursor<=len(data)<4*MIB and (cursor==0 or data[cursor-1:cursor]==b"\n"),
             "installed UART shrank, exceeded bound or lost record boundary")
        need(b"MAYOS_INSTALL_FAILED=" not in data and b"MayOS OOBE: save failed" not in data,
             "genuine native stage returned failure")
        for offset,line in installed_lines(data,cursor):
            if installed_record(line,positive):
                return offset
        time.sleep(.4)
    # Fixed presence/missing flags only from the genuine isolated UART;
    # diagnostic state can never satisfy the required event or emit raw text.
    flags=tuple(label+"="+("seen" if any(installed_record(line,message)
                                         for _,line in installed_lines(data,0)) else "missing")
                for label,message in INSTALLED_BOOT_DIAG)
    print("Installed boot diagnostic (non-acceptance): "+" ".join(flags),flush=True)
    raise ValueError("native stage did not become ready: "+positive)

class PendingScanout(ValueError):
    pass

def shot(q,path):
    from PIL import Image
    if path.exists(): regular(path);path.unlink()
    q.call("screendump",{"filename":str(path),"format":"png"})
    with Image.open(path) as im:
        need(im.format=="PNG","QMP did not emit native PNG")
        if im.size!=FRAME: raise PendingScanout("native scanout not yet 1920x1080")
        im.load()
        return im.convert("RGB")

def words(im, box=None, lang="chi_sim+eng", psm="6", tsv=False):
    data=io.BytesIO()
    (im.crop(box) if box else im).save(data,format="PNG")
    return sp.run(["tesseract","stdin","stdout","-l",lang,"--psm",psm]+(["tsv"] if tsv else []),
                  input=data.getvalue(),stdout=sp.PIPE,stderr=sp.DEVNULL,check=True,timeout=25).stdout.decode("utf-8")

def compact(s):
    return re.sub(r"\s+","",s).lower()

FRAME_GATES = frozenset(("installer-welcome-frame", "installer-owned-disk-row",
                         "installer-permission-phrase", "installed-oobe-welcome",
                         "installed-system-menu", "installed-about",
                         "installed-native-terminal", "installed-fastfetch", "b6-notification-center", "b6-updates-control", "b6-update-and-backup",
                         "b6-thunar-system-menu", "b6-thunar-launcher", "b6-thunar", "b6-thunar-home", "b6-terminal-return-visible", "b6-terminal-return"))

def wait_frame(q,path,check,seconds=50,*,gate):
    need(gate in FRAME_GATES,"unknown fixed native frame gate")
    q.diag["active_gate"]=gate
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:im=shot(q,path)
        except PendingScanout:
            time.sleep(.75);continue
        if check(im):
            q.diag["last_gate"]=gate
            q.diag["active_gate"]="none"
            return im
        time.sleep(.75)
    raise ValueError("genuine 1080p frame did not positively match the intended native control: "+gate)

def region(x0,y0,x1,y1): return tuple(round(v*1.5) for v in (x0,y0,x1,y1))
def at(q,x,y): q.click(round(x*1.5),round(y*1.5))
def primary(q): at(q,1008,525)
def page(s,n,seconds=80): wait_serial(s,"MAYOS_INSTALL_PAGE="+n,seconds)

def red_enabled(im):
    # Exact C painter color on button interior, away from text and border.
    return sum(px==(199,78,74) for px in im.crop(region(1001,515,1018,535)).getdata())>=60

# D89: bounded diagnostic-only observations before the first installer input.
# Never log raw UART, OCR, screenshots, guest names, account fields or host paths.
# These tokens do not satisfy a readiness gate, even when the GUI is visible.
PREWELCOME_TOKENS = (
    ("grub_text", ("GNU GRUB", "Install MayOS Linux64 (graphical)")),
    ("grub_graphical_boot", ("Booting `Install MayOS Linux64 (graphical)'",)),
    ("firmware_boot_error_text", ("No bootable device", "No bootable option", "BdsDxe: failed to load")),
    ("kernel_panic", ("Kernel panic - not syncing",)),
    ("offline_init", ("MayOS Linux64  |  Offline installer",)),
    ("installation_driver_failed", ("Could not load installation driver",)),
    ("media_not_detected", ("MayOS installation media was not detected",)),
    ("fuse_unavailable", ("the verified decoder or FUSE is unavailable",)),
    ("root_checksum_mismatch", ("root checksum record mismatch",)),
    ("esd_checking", ("MayOS ESD: checking compressed system before mounting",)),
    ("esd_verified", ("MayOS ESD: verified. Opening read-only system image",)),
    ("esd_rejected", ("cannot open verified payload", "size or SHA-256 mismatch")),
    ("root_missing", ("The system image is missing from the payload",)),
    ("loop_missing", ("No loop device is available for the system image",)),
    ("loop_attach_failed", ("Could not attach the system image",)),
    ("root_mount_failed", ("Could not mount the system image",)),
    ("text_installer", ("Continuing in the text installer", "Target disk path (for example /dev/sda)")),
    ("installer_closed", ("Installer closed. Power on to retry",)),
)

def prewelcome_tokens(data):
    # Strip ANSI CSI only for matching, then normalize spacing. No content returned.
    cleaned = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", data)
    flat = " ".join(cleaned.casefold().split())
    found = [label for label, phrases in PREWELCOME_TOKENS
             if any(" ".join(p.casefold().split()) in flat for p in phrases)]
    if any(line == "MAYOS_INSTALL_PAGE=welcome" for line in cleaned.splitlines()):
        found.append("welcome_marker")
    if any(line.startswith("MAYOS_INSTALL_FAILED=") for line in cleaned.splitlines()):
        found.append("installer_failed_marker")
    if re.search(r"MAYOS_INSTALL_PAGE=(?!welcome(?:\r?\n|$))", cleaned):
        found.append("unexpected_page_marker")
    if "安装mayos" in compact(cleaned) and "全新安装" in compact(cleaned):
        found.append("welcome_screen_text")
    return found

def prewelcome_uart(serial):
    try:
        if regular(serial).st_size >= 4*MIB:
            return {"uart": "oversize", "uart_tokens": []}
        with serial.open("rb") as stream:
            data = stream.read(4*MIB)
        if len(data) >= 4*MIB:
            return {"uart": "oversize", "uart_tokens": []}
        return {"uart": "present" if data else "empty",
                "uart_tokens": prewelcome_tokens(data.decode("utf-8", errors="replace"))}
    except (OSError, ValueError):
        return {"uart": "unavailable", "uart_tokens": []}

def prewelcome_scanout(q, frame):
    from PIL import Image
    path = frame.with_name("prewelcome-diagnostic.png")
    if path.exists() or path.is_symlink():
        return {"scanout": "unexpected_path", "screen_tokens": []}
    try:
        q.call("screendump", {"filename": str(path), "format": "png"})
        if regular(path).st_size > 40*MIB:
            return {"scanout": "oversize", "screen_tokens": []}
        with Image.open(path) as im:
            if im.format != "PNG" or not (0 < im.width <= 4096 and 0 < im.height <= 2160):
                return {"scanout": "unsupported", "screen_tokens": []}
            resolution = [im.width, im.height]
            im.load()
            # OCR is diagnostic only, and no raw OCR text or screenshot leaves this function.
            tokens = prewelcome_tokens(words(im.convert("RGB"), psm="11"))
        return {"scanout": "observed", "resolution": resolution, "screen_tokens": tokens}
    except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
        return {"scanout": "unavailable", "screen_tokens": []}
    finally:
        # The directory was created exclusively for this VM; never retain this frame.
        if path.exists() or path.is_symlink():
            path.unlink()

def prewelcome_diagnostic(q, serial, frame, when):
    need(when in ("mid_wait", "rejected"), "invalid diagnostic phase")
    result = {"phase": when, **prewelcome_uart(serial), "qemu": "unavailable",
              "scanout": "not_sampled", "screen_tokens": []}
    if q.p.poll() is not None:
        result["qemu"] = "exited"
    else:
        try:
            status = q.call("query-status").get("status")
            if status in ("running", "paused", "shutdown", "internal-error", "guest-panicked", "io-error", "prelaunch"):
                result["qemu"] = status
        except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
            pass
        # Never take a diagnostic frame if the serial stream already shows a later page.
        if (result["qemu"] in ("running", "paused", "guest-panicked", "internal-error", "io-error")
                and result["uart"] in ("empty", "present")
                and "unexpected_page_marker" not in result["uart_tokens"]):
            try:
                result.update(prewelcome_scanout(q, frame))
            except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
                result["scanout"] = "unavailable"
    print("Pre-welcome diagnostic (non-acceptance): "+json.dumps(result, sort_keys=True), flush=True)

def safe_prewelcome_diagnostic(q, serial, frame, when):
    # A diagnostic error is not an authorization, and cannot end or pass the original wait.
    try:
        prewelcome_diagnostic(q, serial, frame, when)
    except Exception:
        print("Pre-welcome diagnostic unavailable (non-acceptance).", flush=True)

def installer(q,s,frame):
    RELEASE_GATE["boot_release"](q,s)
    try:
        wait_serial(s,"MAYOS_INSTALL_PAGE=welcome",360,
                    mid_probe=lambda:safe_prewelcome_diagnostic(q,s,frame,"mid_wait"))
    except (ValueError,OSError) as exc:
        if str(exc) in ("native stage did not become ready: MAYOS_INSTALL_PAGE=welcome",
                        "genuine native stage returned failure"):
            safe_prewelcome_diagnostic(q,s,frame,"rejected")
        raise
    wait_frame(q,frame,lambda im:True,gate="installer-welcome-frame")
    # Controller focus starts on the native first (fresh graphical) choice.
    q.key("ret"); page(s,"preferences")
    primary(q);page(s,"media");wait_serial(s,"MAYOS_INSTALL_READY=media",360)
    primary(q);page(s,"disks")
    def is_owned_row(im):
        t=compact(words(im,region(620,272,945,309),"eng","7"))
        return "32.0" in t and "vda" in t and not re.search(r"(vdb|sda|nvme)",t)
    wait_frame(q,frame,is_owned_row,gate="installer-owned-disk-row")
    at(q,489,290); primary(q);page(s,"check")
    wait_serial(s,"MAYOS_INSTALL_READY=check",780)
    primary(q);page(s,"partition"); primary(q);page(s,"account")
    # Never screendump, log or export any account-input frames or credential.
    secret="".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(20))
    try:
        # The painted account page starts with password focus. Keep both entries
        # on the same keyboard event queue; the real controller's Enter handlers
        # switch focus, then run its ordinary validation-gated advance.
        q.type(secret);q.key("ret")
        q.type(secret);q.key("ret");page(s,"summary")
    finally:del secret
    primary(q);page(s,"permission")
    before=shot(q,frame)
    target=compact(words(before,region(510,255,1022,351),"eng"))
    need("vda" in target and "1024" in target and not red_enabled(before),"target/unchecked confirmation not proven")
    check_box=region(455,373,466,384)
    before_box=before.crop(check_box).tobytes()
    # The painted permission page starts with native consent focus. Use one
    # keyboard event queue: Space checks consent, Tab selects phrase, then type.
    # No Enter or other advance action is sent before the full visual gate.
    q.key("spc");q.key("tab");q.type("INSTALL vda")
    last_permission_checks=None
    def permission(im):
        nonlocal last_permission_checks
        from PIL import Image, ImageOps
        # Preserve every pixel of the exact native crop, including the caret.
        # Contrast inversion and integral enlargement improve small bitmap OCR;
        # no masking, text substitution or fallback acceptance is used.
        crop=ImageOps.invert(im.crop(region(459,430,650,459)).convert("L"))
        crop=crop.resize((crop.width*3,crop.height*3),Image.Resampling.NEAREST)
        field=compact(words(crop,lang="eng",psm="7"))
        last_permission_checks=(field in ("installvda","installvda|"),
                                red_enabled(im), im.crop(check_box).tobytes()!=before_box)
        return all(last_permission_checks)
    try:
        wait_frame(q,frame,permission,gate="installer-permission-phrase")
    except ValueError as exc:
        if str(exc)=="genuine 1080p frame did not positively match the intended native control: installer-permission-phrase":
            # Fixed non-acceptance detail only, never emit source pixels or OCR text.
            if last_permission_checks is None:
                print("Native permission final predicate: no-1080p-match-frame",flush=True)
            else:
                states=tuple("match" if v else "mismatch" for v in last_permission_checks)
                print("Native permission final predicate: OCR="+states[0]+
                      " red="+states[1]+" checkbox="+states[2],flush=True)
        raise
    q.zero_writes()
    primary(q);page(s,"writing",50)
    wait_serial(s,"MAYOS_INSTALL_READY=done",1200)
    page(s,"done")
    primary(q)
    return {"media_verified":True,"blank_disk_checked":True,"explicit_native_confirmation":True,"zero_prior_write":True}

def gpt(path,root_sha):
    def read_at(f,off,n):
        f.seek(off); b=f.read(n);need(len(b)==n,"short disk readback");return b
    with path.open("rb") as f:
        mbr=read_at(f,0,512)
        need(mbr[510:]==b"\x55\xaa" and mbr[450]==0xee,"not a protective GPT MBR")
        maps=[]
        end=DISK//512-1
        for current,other in [(1,end),(end,1)]:
            hdr=read_at(f,current*512,512)
            need(hdr[:8]==b"EFI PART","GPT header missing")
            size,crc=struct.unpack_from("<II",hdr,12)
            here,backup=struct.unpack_from("<QQ",hdr,24)
            need(92<=size<=512 and (here,backup)==(current,other)
                 and zlib.crc32(hdr[:16]+bytes(4)+hdr[20:size])==crc,"invalid GPT header checksum/identity")
            entries,num,width,expected=struct.unpack_from("<QIII",hdr,72)
            need(1<=num<=256 and width==128 and 2<=entries<end,"unexpected GPT table layout")
            table=read_at(f,entries*512,num*width)
            need(zlib.crc32(table)==expected,"invalid GPT table checksum")
            maps.append(table)
        need(maps[0]==maps[1],"inconsistent GPT tables")
        parts=[]
        for i in range(0,len(maps[0]),128):
            row=maps[0][i:i+128]
            if row[:16]==bytes(16):continue
            first,last=struct.unpack_from("<QQ",row,32)
            parts.append((row[56:128].decode("utf-16-le").rstrip("\x00"),first*512,(last-first+1)*512))
        expected=[("MAYOS-EFI",MIB,64*MIB),("MAYOS-A",65*MIB,1536*MIB),
                  ("MAYOS-B",1601*MIB,1536*MIB),("MAYOS-HOME",3137*MIB,1024*MIB)]
        need(parts==expected,"unexpected stock C GPT partitions, refusing to boot")
        for idx in (1,2):
            _,off,left=parts[idx]
            f.seek(off);h=hashlib.sha256()
            while left:
                block=f.read(min(left,4*MIB));need(bool(block),"short slot readback");left-=len(block)
                if idx==2:need(block==bytes(len(block)),"inactive slot B is not zero")
                else:h.update(block)
            if idx==1:need(h.hexdigest()==root_sha,"installed A differs from approved ESD root")
        need(read_at(f,parts[3][1]+1080,2)==b"\x53\xef","invalid new home ext4")
    return {"stock_gpt_verified":True,"slot_a_sha256":root_sha,"inactive_b_zero":True,"home_ext4":True}

def box_from_menu(im):
    # C groups text by TSV line. Only the actual dropdown region is inspected.
    lines={}
    for row in words(im,(0,30,520,285),tsv=True).splitlines()[1:]:
        cols=row.split("\t")
        if len(cols)!=12 or cols[0]!="5" or not cols[11].strip():continue
        l=lines.setdefault(tuple(cols[1:5]),[])
        l.append((cols[11],*(int(c) for c in cols[6:10])))
    found=[]
    for rows in lines.values():
        t=compact(" ".join(x[0] for x in rows))
        if "关于" not in t and "about" not in t:continue
        x,y,_,h=rows[0][1:]
        found.append((x+5,y+30+h//2))
    return found[0] if len(found)==1 else None

# Native X11 Settings uses pref_about(), not the legacy Version/Kernel card.
# Source-derived fixed logical ROIs for the default Settings window cover its
# installed title metrics at 100–150%; each value must be in its own real row.
INSTALLED_ABOUT_FIELDS = (
    ((850,226,1021,272),"0.5.4"),
    ((680,378,1021,415),"linux6.12.122+deb13-amd64"),
    ((820,413,1021,452),"x86_64"),
    ((850,451,1021,491),"x11"),
)

def installed_about_checks(im):
    return tuple(compact(words(im,region(*box),"eng","7"))==expected
                 for box,expected in INSTALLED_ABOUT_FIELDS)

# Exact NATIVE renderer fields at the default terminal window. The native
# frame coordinates derive from title chrome 36px / scale 100 or 150,
# APP_ORIGIN43, tab43, text baseline12, compact row APP_PX(21)=19.
TERMINAL_ROW_TOPS=(215,227)
TERMINAL_PROMPT="mayos@mayos:~$"
TERMINAL_FOOTER="mayshell/linux/x86_64"
TERMINAL_KERNEL="linux6.12.122+deb13-amd64"
TERMINAL_OS="os:mayoslinux640.5.4x86_64"
def terminal_line(im,top,row,os_row=False):
    y=top+row*19
    box=region(305,y-1,975,y+18)
    if os_row:
        from PIL import Image,ImageOps
        scan=ImageOps.invert(im.crop(box).convert("L"))
        scan=scan.resize((scan.width*3,scan.height*3),Image.Resampling.NEAREST)
        return compact(words(scan,lang="eng",psm="7"))
    return compact(words(im,box,"eng","7"))

def empty_command_pixels(im):
    # Native dark MayShell command line: full unpainted command area or
    # exactly the source painter's uniquely located blinking block caret.
    # Source surface_sample() scales 1280x720 to 1920x1080 with floor
    # nearest sampling on the original QMP pixels, not a masked image.
    edge=lambda v:(v*3+1)//2
    left,top,right,bottom=map(edge,(421,533,975,555))
    cx0,cy0,cx1,cy1=map(edge,(421,539,427,553))
    bg=(9,9,10);accent=(236,236,239)
    data=im.crop((left,top,right,bottom)).getdata()
    width=right-left
    blank=True;caret=True
    for i,pixel in enumerate(data):
        x=left+i%width;y=top+i//width
        blank=blank and pixel==bg
        caret=caret and pixel==(accent if cx0<=x<cx1 and cy0<=y<cy1 else bg)
        if not blank and not caret:return False
    return blank or caret

def terminal_frame_predicates(im,ready=False):
    footer=compact(words(im,region(305,558,580,582),"eng","7"))==TERMINAL_FOOTER
    # Full actual prompt glyphs are before the source caret at x421.
    # Every pixel to the right is separately checked above; no hidden text.
    prompt=compact(words(im,(458,800,632,833),"eng","7"))==TERMINAL_PROMPT
    command_area=empty_command_pixels(im)
    kernel=not ready or any(terminal_line(im,y,1)==TERMINAL_KERNEL for y in TERMINAL_ROW_TOPS)
    return footer,prompt,command_area,kernel

def terminal_frame_checks(im,ready=False):
    return all(terminal_frame_predicates(im,ready))

def fastfetch_values(memory,uptime):
    size=r"(?:(?:0|[1-9][0-9]*)b|(?:0|[1-9][0-9]*)\.[0-9]{2}[kmg]ib)"
    m=re.fullmatch(r"memory:("+size+r")/("+size+r")\((0|[1-9][0-9]?|100)%\)",memory)
    if not m:return False
    def bytes_approx(val):
        n,u=re.fullmatch(r"([0-9]+(?:\.[0-9]{2})?)(b|[kmg]ib)",val).groups()
        return float(n)*{"b":1,"kib":1024,"mib":1024**2,"gib":1024**3}[u]
    used,total=bytes_approx(m[1]),bytes_approx(m[2])
    # Exact disposable QEMU guest is -m 3072 MiB; MemTotal is below
    # that with the kernel reservation, not zero or a tiny OCR false match.
    if not 0<=used<=total or not 2*(1024**3)<=total<=3*(1024**3):return False
    # Source 2.40.4 ffParseDuration: seconds under one minute, then
    # rounded minutes and optional hours. The fresh guest cannot age days.
    if re.fullmatch(r"uptime:(?:[0-9]|[1-5][0-9])seconds",uptime):
        return True
    return re.fullmatch(r"uptime:(?:1hour(?:,(?:1min|(?:[2-9]|[1-5][0-9]|60)mins))?|1min|(?:[2-9]|[1-5][0-9]|60)mins)",uptime) is not None

def installed_fastfetch_checks(im):
    if not terminal_frame_checks(im):return False
    for top in TERMINAL_ROW_TOPS:
        if terminal_line(im,top,4)!=(TERMINAL_PROMPT+"fastfetch"):continue
        if terminal_line(im,top,5)!="fastfetchoutput:":continue
        if terminal_line(im,top,6,True)!=TERMINAL_OS:continue
        if terminal_line(im,top,7)!="kernel:"+TERMINAL_KERNEL:continue
        cpu=terminal_line(im,top,8)
        if not cpu.startswith("cpu:") or len(cpu)<=4 or any(v in cpu for v in ("error","unavailable","notfastfetch","unknown")):continue
        if not fastfetch_values(terminal_line(im,top,9),terminal_line(im,top,10)):continue
        # Retain the original explicit fallback rejection over the entire
        # original frame, in addition to exact source-row positive evidence.
        text=compact(words(im,lang="eng",psm="11"))
        return "notfastfetch" not in text and "unavailable" not in text
    return False

# Fixed non-acceptance telemetry for diagnosing the actual native F1 route.
# The source set_focus(2) emits this exact complete line. Never promote it
# to a readiness gate or expose the UART text, account, or process values.
TERMINAL_FOCUS_MESSAGE="MayOS: active application menu: terminal"
def terminal_focus_record(line):
    if line==TERMINAL_FOCUS_MESSAGE:return True
    m=INSTALLED_CONSOLE_RECORD.fullmatch(line.encode("utf-8"))
    if m is None or m[4]!=TERMINAL_FOCUS_MESSAGE.encode("ascii") or int(m[3])>2147483647:
        return False
    return m[1] is None or m[1]==f"{int(m[1]):5d}".encode("ascii")

def terminal_diag_uart(serial):
    if serial.name!="guest.uart" or serial.parent.name!="vm-B":return None
    try:
        if regular(serial).st_size>=4*MIB:return None
        with serial.open("rb") as f:data=f.read(4*MIB)
        return data if len(data)<4*MIB else None
    except (OSError,ValueError):
        return None

def terminal_snapshot_cursor(serial):
    data=terminal_diag_uart(serial)
    return None if data is None else data.rfind(b"\n")+1

def terminal_focus_state(serial,cursor):
    data=terminal_diag_uart(serial)
    if data is None or type(cursor) is not int or not 0<=cursor<=len(data):
        return "unavailable"
    if cursor and data[cursor-1:cursor]!=b"\n":return "unavailable"
    return "seen" if any(terminal_focus_record(line) for _,line in installed_lines(data,cursor)) else "missing"

def return_to_mayshell(q,frame):
    """One source-verified physical focus click after the external Files close."""
    from PIL import Image
    edge=lambda v:(3*v+1)//2
    bg=(9,9,10)
    state="not-run"
    def flat(im,box,want=bg):
        colors=im.crop(tuple(edge(v) for v in box)).getcolors(maxcolors=2)
        return colors is not None and len(colors)==1 and colors[0][1]==want
    def visible_terminal(im):
        # Reuse genuine fixed MayShell footer, prompt, completely blank
        # command line and its initial kernel row (unchanged after Fastfetch).
        # The approved prior Fastfetch run used rows 4–10 only; the lower
        # content band and side margins must again be truly unobscured.
        if im is None or getattr(im,"size",None)!=FRAME:return "no-frame"
        if not terminal_frame_checks(im,ready=True):return "terminal-predicate"
        if not (flat(im,(306,448,976,521))
                and flat(im,(297,230,305,530))
                and flat(im,(979,230,987,530))):
            return "terminal-occluded"
        return "visible"
    def before(im):
        nonlocal state
        state=visible_terminal(im)
        if state!="visible":return False
        # gui.c: terminal x290,y136,w700,h448. Footer is y555+, left
        # caption ends before x580 and right help begins x771. Body click
        # at x690,y570 has no tab, title or action and no input characters.
        if not flat(im,(678,565,704,578)):
            state="unsafe-focus-patch"
            return False
        state="clickable"
        return True
    def exact_label(im,box,want,langs):
        cut=im.crop(tuple(edge(v) for v in box))
        for factor in (1,2):
            qimg=cut if factor==1 else cut.resize((cut.width*2,cut.height*2),Image.Resampling.NEAREST)
            for lang in langs:
                if compact(words(qimg,lang=lang,psm="7"))==want:return True
        return False
    def after(im):
        nonlocal state
        state=visible_terminal(im)
        if state!="visible":return False
        # Default branded top bar places native app text x103 and independent
        # Shell menu next to it (zh x159, en x191). Shell only exists for
        # internal Terminal focus with no external X11 owner. Exact separate
        # labels plus actual MayShell again; arbitrary top-bar text is not enough.
        # Do not re-test the click patch now: the real pointer is sitting there,
        # clear of the prompt, lower band, margins, footer OCR and menu crops.
        if not flat(im,(0,3,5,28),(5,5,6)):
            state="active-bar-pixels"
            return False
        if not (flat(im,(92,31,244,32),(23,23,25))
                or flat(im,(92,31,244,32),(136,206,209))):
            state="active-bar-rail"
            return False
        try:
            for title,title_box,shell_box,langs in (
                ("终端",(98,3,142,29),(153,3,205,29),("chi_sim+eng","chi_sim")),
                ("terminal",(98,3,174,29),(185,3,238,29),("eng",)),
            ):
                if exact_label(im,title_box,title,langs) and exact_label(im,shell_box,"shell",("eng",)):
                    state="active-mayshell"
                    return True
        except (OSError,ValueError,sp.SubprocessError):
            state="active-menu-ocr"
            return False
        state="not-active-mayshell"
        return False
    try:
        wait_frame(q,frame,before,seconds=45,gate="b6-terminal-return-visible")
        q.click(edge(690),edge(570))
        wait_frame(q,frame,after,seconds=45,gate="b6-terminal-return")
    except ValueError:
        print("MayShell return diagnostic (non-acceptance): "+state,flush=True)
        raise
    return "verified-mayshell-return"

def desktop(q,s,frame):
    cursor=0
    for step in ("welcome","account","review","saved"):
        cursor=wait_installed_serial(s,"MayOS OOBE: "+step,cursor,360)
        if step=="welcome":
            wait_frame(q,frame,lambda im: "推荐设置" in compact(words(im)),gate="installed-oobe-welcome")
            q.key("down") # default is step-by-step; select native offline recommendations
        q.key("ret")
    cursor=wait_installed_serial(s,"MayOS: desktop ready",cursor,130)
    q.click(32,18)
    menu=wait_frame(q,frame,lambda im:box_from_menu(im) is not None,gate="installed-system-menu")
    q.click(*box_from_menu(menu))
    last_about_checks=None
    def installed_about(im):
        nonlocal last_about_checks
        last_about_checks=installed_about_checks(im)
        return all(last_about_checks)
    try:
        wait_frame(q,frame,installed_about,gate="installed-about")
    except ValueError as exc:
        if str(exc)=="genuine 1080p frame did not positively match the intended native control: installed-about":
            # Fixed non-acceptance flags only; never emit OCR text or pixels.
            if last_about_checks is None:
                print("Native About final predicate: no-1080p-match-frame",flush=True)
            else:
                states=tuple("match" if v else "mismatch" for v in last_about_checks)
                print("Native About final predicate: release="+states[0]+" kernel="+states[1]+
                      " architecture="+states[2]+" session="+states[3],flush=True)
        raise
    outdir=s.parent
    shutil.copyfile(frame,outdir/ABOUT)
    RELEASE_GATE["from_about"](q,frame,(wait_frame,words,compact,region))
    focus_cursor=terminal_snapshot_cursor(s)
    q.key("f1") # actual installed X11 global native Terminal opener
    last_terminal_checks=None
    def native_terminal_ready(im):
        nonlocal last_terminal_checks
        last_terminal_checks=terminal_frame_predicates(im,ready=True)
        return all(last_terminal_checks)
    try:
        wait_frame(q,frame,native_terminal_ready,gate="installed-native-terminal")
    except ValueError as exc:
        if str(exc)=="genuine 1080p frame did not positively match the intended native control: installed-native-terminal":
            status=terminal_focus_state(s,focus_cursor)
            if last_terminal_checks is None:
                fields="no-1080p-match-frame"
            else:
                fields=" ".join(k+"="+("match" if v else "mismatch")
                    for k,v in zip(("footer","prompt","empty-command","kernel"),last_terminal_checks))
            print("Native terminal diagnostic (non-acceptance): focus="+status+" "+fields,flush=True)
        raise
    q.type("fastfetch");q.key("ret")
    wait_frame(q,frame,installed_fastfetch_checks,gate="installed-fastfetch")
    shutil.copyfile(frame,outdir/FAST)
    result={"native_oobe":True,"installed_no_iso":True,"about":True,"fastfetch_native_mayshell_f1":True,
            "captures":{n:{"sha256":sha(outdir/n),"width":1920,"height":1080,"origin":"QMP screendump PNG"} for n in (ABOUT,FAST)}}
    RELEASE_GATE["gui_features"](q,frame,(wait_frame,at,words,compact))
    RELEASE_GATE["gui_thunar"](q,frame,(wait_frame,words))
    # Alt+F4 in an external app does not synchronously restore keyboard focus.
    # Never type a power command into an unverified window or input field.
    need(return_to_mayshell(q,frame)=="verified-mayshell-return","native MayShell did not regain focus")
    result.update(b6_notification_center=True,b6_update_backup_ui=True,b6_thunar_home=True)
    power_cursor=terminal_snapshot_cursor(s)
    need(type(power_cursor) is int and power_cursor>=cursor,"no valid pre-shutdown guest serial boundary")
    q.type("shutdown");q.key("ret")
    wait_installed_serial(s,"MayOS Linux desktop: requesting power off via logind",power_cursor,30)
    return result

def main(argv):
    if argv==["--check-contract"]:
        print("QEMU pre-CPU paused graph and FD gates; only stock C 32 GiB graphical install; native About / F1 MayShell official Fastfetch")
        return
    need(len(argv)==1 and os.environ.get("GITHUB_ACTIONS")=="true"
         and os.environ.get("GITHUB_REPOSITORY")=="ZhongYeMay/MayOS"
         and os.environ.get("GITHUB_REF")=="refs/heads/ci/mayos-esd-native-qa"
         and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"
         and os.environ.get("GITHUB_RUN_ATTEMPT")=="1"
         and os.environ.get("MAYOS_QA_BOTH_PHASES")=="approved",
         "exclusive reviewed native CI only; root must authorize both VM phases")
    work=Path(argv[0])
    want=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)/"mayos-native-qa"
    need(work==want and work.resolve(strict=True)==work and work.stat().st_uid==os.getuid(),"wrong private run root")
    report=json.loads((work/"records/build.json").read_text())
    need(report["variant"]=="B6-stock-linux-esd" and report["release"]=="0.5.4"
         and report["payload"]=="esd" and report["bios_catalog"] is report["uefi_catalog"] is True
         and report["hp5"] is False and report["source_lock_sha256"]==SOURCE,"wrong genuine build record")
    iso=work/"MayOS-B6.iso"
    immutable(iso,report["iso_size"])
    iso_ck=sha(iso)
    need(iso_ck==report["iso_sha256"],"ISO SHA changed")
    a=scratch(work/"vm-A")
    raw=a/"blank.raw"
    test=blank(raw)
    with (work/"native-slot.lock").open("xb") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        top,first=phase(a,raw,iso,installer)
        need(immutable(raw,DISK).st_ino==test.st_ino and raw.stat().st_blocks==0 and sha(iso)==iso_ck,
             "phase A changed a protected input")
        protected=a/"installed-sealed.raw"
        sp.run(["qemu-img","convert","-f","qcow2","-O","raw","-S","4096",str(top),str(protected)],check=True)
        protected.chmod(0o400)
        st=immutable(protected,DISK)
        before=sha(protected)
        disk=gpt(protected,report["root_sha256"])
        b=scratch(work/"vm-B")
        _,second=phase(b,protected,None,desktop)
        need(immutable(protected,DISK).st_ino==st.st_ino and sha(protected)==before and sha(iso)==iso_ck,
             "phase B changed a protected input")
        json_out(work/"records/native.json",{"schema":1,"variant":report["variant"],"virtual_disk_bytes":DISK,
                 "iso_sha256":iso_ck,"source_lock_sha256":SOURCE,"sealed_input_unchanged":True,
                 "install_disk":disk,"phase_a":first,"phase_b":second})

if __name__=="__main__":
    try:main(sys.argv[1:])
    except (ValueError,OSError,KeyError,TypeError,sp.SubprocessError) as exc:
        print("Native session rejected: "+str(exc),file=sys.stderr)
        sys.exit(2)
