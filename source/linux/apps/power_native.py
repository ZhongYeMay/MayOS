"""Linux-native power data used by MayOS Power. No commands, config files or sysfs writes."""
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re

UNKNOWN = "未报告"
SYS_SUPPLY = Path("/sys/class/power_supply")
SYS_WAKE = Path("/sys/class/wakeup")
SYS_POWER = Path("/sys/power")
SYS_PLATFORM = Path("/sys/firmware/acpi")
DIGITS = re.compile(r"-?[0-9]{1,19}\Z")

def field(path):
    try:
        with path.open("rb", buffering=0) as f:
            raw = f.read(4097)
        if len(raw) > 4096: return None
        value = raw.decode("utf-8", errors="replace").strip()
        if not value: return None
        return "".join(ch if ch.isprintable() else " " for ch in value)[:160]
    except (OSError, ValueError):
        return None

def number(path):
    value = field(path)
    if not value or not DIGITS.fullmatch(value): return None
    return int(value)

def listing(root):
    try: return sorted(root.iterdir(), key=lambda d: d.name)
    except OSError: return None

def battery(d):
    """Keep charge, energy, and relative capacity distinct; never infer pack count."""
    def val(k): return number(d/k)
    status = field(d/"status")
    level = val("capacity")
    result = dict(key=d.name, model=field(d/"model_name"), status=status,
                  level=level if level is not None and 0 <= level <= 100 else None,
                  reported_health=field(d/"health"), cycles=None,
                  full=None, design=None, basis=None, health_pct=None,
                  watts=None, watt_source=None)
    cycle = val("cycle_count")
    if cycle is not None and cycle >= 0: result["cycles"] = cycle
    for basis, units in (("energy", "Wh"), ("charge", "Ah")):
        full, design = val(basis + "_full"), val(basis + "_full_design")
        if full is not None and design is not None and full > 0 and design > 0:
            result.update(full=full/1e6, design=design/1e6, basis=units,
                          health_pct=100*full/design)
            break
    power = val("power_now")
    if power is not None:
        result.update(watts=abs(power)/1e6, watt_source="内核 power_now")
    else:
        current, voltage = val("current_now"), val("voltage_now")
        if current is not None and voltage is not None and voltage > 0:
            result.update(watts=abs(current*voltage)/1e12, watt_source="内核电流 × 电压（换算）")
    return result

def sample_hardware():
    packs, external = [], []
    entries = listing(SYS_SUPPLY)
    for d in (entries or ()):
        kind, scope = field(d/"type"), field(d/"scope")
        if scope == "Device": continue    # mouse/headset battery is not the system battery
        if kind == "Battery" and number(d/"present") != 0:
            packs.append(battery(d))
        elif kind and kind != "Battery":
            online = number(d/"online")
            if online is not None:
                external.append((d.name,kind,online))
    st = field(SYS_POWER/"state")
    mem = field(SYS_POWER/"mem_sleep")
    mem_mode = next((x[1:-1] for x in (mem or "").split() if x.startswith("[") and x.endswith("]")),None)
    wake_entries = listing(SYS_WAKE)
    wake_names = []
    for d in wake_entries or ():
        name=field(d/"name")
        if name:
            # Do not guess from a global wakeup event counter. Some virtual sources have no parent.
            policy=field(d/"device"/"power"/"wakeup")
            wake_names.append((name,policy if policy in ("enabled","disabled") else None))
    return dict(packs=packs, supply_access=entries is not None, external=external,
                states=st, mem=mem_mode, wake_names=wake_names, wake_access=wake_entries is not None,
                platform=field(SYS_PLATFORM/"platform_profile"), choices=field(SYS_PLATFORM/"platform_profile_choices"),
                time=datetime.now().astimezone().strftime("%H:%M:%S"))

class Unavailable(Exception):
    pass

@dataclass(frozen=True)
class Endpoint:
    name: str
    path: str
    iface: str

LOGIN = Endpoint("org.freedesktop.login1","/org/freedesktop/login1","org.freedesktop.login1.Manager")
PROFILE = (Endpoint("org.freedesktop.UPower.PowerProfiles","/org/freedesktop/UPower/PowerProfiles",
                    "org.freedesktop.UPower.PowerProfiles"),
           Endpoint("net.hadess.PowerProfiles","/net/hadess/PowerProfiles","net.hadess.PowerProfiles"))
NAMES = {"power-saver":"节能","balanced":"均衡","performance":"性能"}
CAP = {"yes":"可用","no":"不允许","na":"本机不支持","challenge":"需要额外授权（本工具不提权）"}

class LinuxServices:
    """System bus only. Reads never activate services; all writes use their pinned owner."""
    def __init__(self):
        self.fd = None
        self.conn = self.Gio = self.GLib = None

    def connect(self):
        if self.conn is not None and not self.conn.is_closed(): return
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib
            self.Gio, self.GLib = Gio, GLib
            flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
            c = Gio.DBusConnection.new_for_address_sync("unix:path=/run/dbus/system_bus_socket",flags,None,None)
            c.set_exit_on_close(False)
            self.conn = c
        except (ImportError, ValueError, RuntimeError) as exc:
            raise Unavailable("系统总线或 Gio 不可用。") from exc
        except Exception as exc:
            raise Unavailable("无法连接系统总线。") from exc

    def call(self, name, path, iface, method, args=None, reply=None):
        try:
            r = self.conn.call_sync(name,path,iface,method,args,
                self.GLib.VariantType.new(reply) if reply else None,
                self.Gio.DBusCallFlags.NO_AUTO_START,1500,None)
            return r.unpack()
        except Exception as exc:
            raise Unavailable("系统服务未运行、拒绝了操作或未及时回应。") from exc

    def args(self, kind, value): return self.GLib.Variant(kind,value)

    def owner(self, ep):
        return self.call("org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus",
                         "GetNameOwner", self.args("(s)",(ep.name,)),"(s)")[0]

    def prop(self, ep, owner, name):
        return self.call(owner,ep.path,"org.freedesktop.DBus.Properties","Get",
                         self.args("(ss)",(ep.iface,name)),"(v)")[0]

    def profile(self):
        for ep in PROFILE:
            try: owner=self.owner(ep)
            except Unavailable: continue
            profiles = self.prop(ep,owner,"Profiles")
            if not isinstance(profiles,(tuple,list)): raise Unavailable("服务返回了无效的档位列表。")
            values=tuple(dict.fromkeys(row["Profile"] for row in profiles if isinstance(row,dict)
                         and isinstance(row.get("Profile"),str) and row["Profile"] in NAMES))
            active=self.prop(ep,owner,"ActiveProfile")
            if not isinstance(active,str): raise Unavailable("电源服务没有返回有效的当前档位。")
            return ep,owner,values,active
        raise Unavailable("未检测到运行中的 Linux 电源档位服务；不会擅自启动服务或替换驱动。")

    def capabilities(self):
        result={"modes":(), "active":None,"profile_error":None,"login":False,"policies":{},"sleep":{}}
        try: self.connect()
        except Unavailable as err:
            result["profile_error"]=str(err)
            return result
        try:
            ep,owner,modes,active = self.profile()
            result.update(modes=modes,active=active)
        except Unavailable as err: result["profile_error"]=str(err)
        try: owner=self.owner(LOGIN)
        except Unavailable: return result
        for key in ("CanSuspend","CanHibernate"):
            try: result["sleep"][key]=self.call(owner,LOGIN.path,LOGIN.iface,key,None,"(s)")[0]
            except Unavailable: pass
        for key in ("IdleAction","IdleActionUSec","HandleLidSwitch","HandleLidSwitchDocked","HandleLidSwitchExternalPower"):
            try: result["policies"][key]=self.prop(LOGIN,owner,key)
            except Unavailable: pass
        result["login"]=True
        return result

    @staticmethod
    def ordinary_user():
        if not os.getuid() or os.getuid()!=os.geteuid() or os.getgid()!=os.getegid():
            raise Unavailable("只允许在普通用户会话中更改设置。")

    def change(self, selected):
        self.ordinary_user()
        self.connect()
        ep,owner,modes,active=self.profile()
        if selected not in NAMES or selected not in modes: raise Unavailable("该性能档位已不可用。")
        if active==selected: return
        self.call(owner,ep.path,"org.freedesktop.DBus.Properties","Set",
                  self.args("(ssv)",(ep.iface,"ActiveProfile",self.args("s",selected))),"()")
        if self.prop(ep,owner,"ActiveProfile")!=selected:
            raise Unavailable("服务没有确认切换到所选档位，请刷新状态。")

    def suspend(self):
        self.ordinary_user()
        self.connect()
        owner=self.owner(LOGIN)
        permission=self.call(owner,LOGIN.path,LOGIN.iface,"CanSuspend",None,"(s)")[0]
        if permission!="yes":raise Unavailable("当前会话没有无需额外授权的挂起权限。")
        # No force flag, no direct kernel writes, never bypass inhibitors or ask for privilege.
        self.call(owner,LOGIN.path,LOGIN.iface,"Suspend",self.args("(b)",(False,)),"()")

    def acquire_idle(self):
        self.ordinary_user()
        self.connect()
        if self.fd is not None: return
        owner=self.owner(LOGIN)
        # No interactive-authorization flag. Only inhibit logind's automatic idle action.
        args=self.args("(ssss)",("idle","MayOS Power","User requested keep-awake while this window is open","block"))
        try:
            value,handles=self.conn.call_with_unix_fd_list_sync(owner,LOGIN.path,LOGIN.iface,"Inhibit",args,
                self.GLib.VariantType.new("(h)"),self.Gio.DBusCallFlags.NO_AUTO_START,2500,None,None)
            fd=handles.get(value.unpack()[0])
            if fd < 0: raise ValueError()
            try: os.set_inheritable(fd,False)
            except BaseException:
                os.close(fd)
                raise
            self.fd=fd
        except Exception as exc:
            raise Unavailable("logind 没有授予临时保持唤醒权限。") from exc

    def release_idle(self):
        fd,self.fd=self.fd,None
        if fd is not None: os.close(fd)
