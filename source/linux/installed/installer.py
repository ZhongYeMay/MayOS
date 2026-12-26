#!/usr/bin/env python3
"""MayOS Linux64 graphical installer, run only by the offline ISO initramfs.

The presentation layer sees masked fields and display labels only. All decisions,
including whole-device identity and image/target verification, belong to disk.py.
No protocol on a serial port, environment setting or kernel command line can
supply a target, authorization phrase or password.
"""
import ctypes as ct
import fcntl
import mmap
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import select
import struct
import sys
import termios
import threading
import time

import disk

# Private exit codes interpreted by iso-install and iso-init, not shell commands.
RESTART, POWEROFF, TEXT, UPGRADE = 11, 12, 20, 21
W, H = 1280, 720
PROGRESS = {
    "verify": "校验系统镜像", "scan": "逐块检查空白磁盘",
    "prepare": "准备引导和用户分区", "system": "写入系统槽 A",
    "efi": "写入 EFI 引导分区", "home": "写入用户分区",
    "readback": "回读并核对已写入数据", "gpt": "提交并核对分区表",
    "done": "安装与校验完成",
}
FLOW = ("welcome", "preferences", "media", "disks", "check", "partition",
        "account", "summary", "permission", "writing", "done")
FOCUS = {"disks": "drive0", "partition": "home", "account": "password",
         "recoveryhelp": "back", "permission": "consent", "done": "restart", "quit": "back",
         "error": "choose"}
ORDER = ("drive0", "drive1", "drive2", "drive3", "home", "password",
         "verify", "consent", "phrase", "next", "restart", "maxhome",
         "reset", "refresh", "prevpage", "nextpage", "choose", "text",
         "upgrade", "recoveryhelp", "back", "quit", "poweroff")
FIELDS = ("home", "password", "verify", "phrase")
SERIAL = None


def mark(key, value):
    """Optional test telemetry. Never include field contents, paths or serials."""
    if SERIAL is None:
        return
    # GRUB or the preceding console may have left a partial terminal line.
    # Frame the real event without ever replaying bytes already accepted.
    remaining = memoryview(f"\nMAYOS_INSTALL_{key}={value}\n".encode("ascii"))
    for attempt in range(16):
        try:
            sent = os.write(SERIAL, remaining)
        except InterruptedError:
            continue
        except BlockingIOError:
            # SERIAL is nonblocking; bound both retries and total added sleep.
            if attempt < 15:
                time.sleep(.01)
            continue
        except OSError:
            return
        if not 0 < sent <= len(remaining):
            return
        remaining = remaining[sent:]
        if not remaining:
            return


def label(drive):
    model = "".join(c if " " <= c <= "~" else "?" for c in drive["model"])
    return f"{model[:20] or 'Disk'}  ·  {drive['capacity'] / (1 << 30):.1f} GiB"


def identifier(drive):
    return str(drive["fingerprint"])[-8:].upper()


def reason(drive):
    why = (drive["reason"] or "").lower()
    if not why:
        return ""
    for word, text in (("read-only", "只读"), ("insufficient", "容量不足"),
                       ("sector", "扇区不兼容"), ("media", "安装介质"),
                       ("partit", "已有分区"), ("mount", "已挂载"), ("in use", "使用中")):
        if word in why:
            return text
    return "不可用"


class Installer:
    """Navigation and per-attempt state. No draw routine may authorize a write."""

    def __init__(self, release, resolution):
        self.release = release
        self.resolution = resolution
        self.drives = []
        self.first = 0
        self.page, self.focus, self.back_from_quit = "welcome", "next", "welcome"
        self.dirty = True
        self.result = None
        self.hot = {}
        self.verified = False
        self.stage = self.error = ""
        self.percent = 0
        self.work = None
        self.events = SimpleQueue()
        self.clear_disk()

    def reset_gate(self):
        self.consent = False
        self.fields["phrase"] = ""

    def clear_disk(self):
        self.drive = self.checked = self.layout = None
        self.fields = dict(home="1024", password="", verify="", phrase="")
        self.selected = False
        self.reset_gate()

    def visit(self, page):
        self.page = page
        self.focus = FOCUS.get(page, "next")
        self.hot = {}
        self.error = ""
        self.selected = False
        self.dirty = True
        if page == "error":
            self.focus = "choose" if self.failed == "check" else "quit"
            self.error = {
                "media": "介质校验失败，请更换安装介质后重试。",
                "check": "无法确认整盘为空。请检查磁盘内容和连接。",
                "writing": "安装中止，磁盘可能已部分写入，请勿从该盘启动。",
            }[self.failed]
        elif page == "disks":
            self.clear_disk()
            self.first = 0
            try:
                self.drives = disk.scan()
                self.focus = next((f"drive{i}" for i, d in enumerate(self.drives[:4])
                                   if not d["reason"]), "refresh")
            except Exception:
                self.drives = []
                self.error = "无法读取磁盘列表，请检查连接后重新检测。"
            if not self.drives and not self.error:
                self.error = "没有检测到可用磁盘，请检查连接后重新检测。"
        elif page == "permission":
            self.reset_gate()
        elif page in ("media", "check", "writing"):
            self.start(page)

    def start(self, page):
        if self.work is not None:
            raise RuntimeError("operation already in flight")
        self.percent = 0
        self.stage = "scan" if page == "check" else "verify"
        if page == "media":
            self.verified = False
        if page == "check":
            self.checked = None
        self.work = threading.Thread(target=self.worker, args=(page,))
        self.work.start()

    def worker(self, page):
        def report(stage, percent):
            self.events.put((stage, min(100, max(0, int(percent)))))

        try:
            if page == "media":
                disk.verify_media(report)
            elif page == "check":
                disk.check(self.drive, report)
            elif page == "writing":
                disk.install(self.drive, self.layout["home_mib"], self.fields["phrase"],
                             report, password=self.fields["password"],
                             confirm_password=self.fields["verify"])
            else:
                raise RuntimeError("unknown task")
        except Exception as exc:
            # No exception strings/tracebacks: a backend can include input data.
            self.events.put(("failed", type(exc).__name__))
        else:
            self.events.put(("success", page))

    def poll(self):
        while self.work:
            try:
                event, value = self.events.get_nowait()
            except Empty:
                return
            self.dirty = True
            if event not in ("failed", "success"):
                if event != self.stage:
                    mark("STAGE", event if event in PROGRESS else "other")
                self.stage, self.percent = event, value
                continue
            self.work.join()
            self.work = None
            if self.page == "writing":
                self.fields["password"] = self.fields["verify"] = ""
                self.reset_gate()
            if event == "failed":
                self.failed = self.page
                self.visit("error")
                mark("FAILED", self.failed + ":" + value)
                return
            self.percent = 100
            if self.page == "media":
                self.verified = True
            elif self.page == "check":
                self.checked = self.drive.copy()
                self.update_layout()
            elif self.page == "writing":
                self.visit("done")
            mark("READY", self.page)

    def update_layout(self):
        self.layout = None
        home = self.fields["home"]
        if not self.checked:
            return
        if home.isdigit() and len(home) <= 12:
            try:
                self.layout = disk.plan(self.drive, int(home))
            except ValueError:
                pass
        self.error = "" if self.layout else "请在允许的范围内输入 /home 容量。"

    def valid(self):
        if self.work:
            return False
        if self.page == "media":
            return self.verified
        if self.page == "disks":
            return bool(self.drive and not self.drive["reason"] and self.verified)
        if self.page == "check":
            return self.checked is not None and self.checked == self.drive
        if self.page in ("partition", "account", "summary", "permission"):
            if not (self.verified and self.layout and self.checked == self.drive and self.drive):
                return False
            if self.page != "partition":
                try:
                    disk.validate_password(self.fields["password"], self.fields["verify"])
                except ValueError:
                    return False
            if self.page == "permission":
                name = self.drive["path"].removeprefix("/dev/")
                return self.consent and self.fields["phrase"] == "INSTALL " + name
        return self.page in FLOW[:9]

    def advance(self):
        if not self.valid():
            if self.page == "account":
                self.error = "口令至少 10 位、至多 255 字节，两次输入须一致。"
            elif self.page == "permission":
                self.error = "请勾选确认，并准确输入上方的安装指令。"
            self.dirty = True
            return
        self.visit(FLOW[FLOW.index(self.page) + 1])

    def select(self, cmd):
        self.focus = cmd
        self.selected = False
        self.dirty = True

    def click(self, cmd):
        if self.work or cmd not in self.hot:
            return
        self.select(cmd)
        if cmd == "next":
            self.advance()
        elif cmd == "recoveryhelp" and self.page == "welcome" and not disk.HARDWARE:
            self.visit("recoveryhelp")
        elif cmd == "back":
            if self.page == "recoveryhelp":
                self.visit("welcome")
            elif self.page == "quit":
                self.visit(self.back_from_quit)
            elif self.page == "partition":
                self.visit("disks")
            elif self.page == "disks":
                self.visit("preferences")
            elif self.page in FLOW[1:9]:
                self.visit(FLOW[FLOW.index(self.page) - 1])
        elif cmd == "quit" and self.page not in ("writing", "done"):
            self.back_from_quit = self.page
            self.visit("quit")
        elif cmd == "poweroff" and self.page in ("done", "quit", "error"):
            self.result = POWEROFF
        elif cmd == "restart" and self.page == "done":
            self.result = RESTART
        elif cmd in ("text", "upgrade") and self.page not in ("writing", "done", "error"):
            if cmd != "upgrade" or not disk.HARDWARE:
                self.result = TEXT if cmd == "text" else UPGRADE
        elif cmd == "choose" and (self.page == "permission" or
                                  (self.page == "error" and self.failed == "check")):
            self.visit("disks")
        elif self.page == "disks":
            if cmd.startswith("drive"):
                index = self.first + int(cmd[-1])
                if index < len(self.drives) and not self.drives[index]["reason"]:
                    self.clear_disk()
                    self.drive = self.drives[index]
                    self.focus = "next"
            elif cmd in ("prevpage", "nextpage"):
                self.clear_disk()
                self.first = min(self.last, max(0, self.first + (4 if cmd == "nextpage" else -4)))
                self.select("drive0")
            elif cmd == "refresh":
                self.visit("disks")
        elif self.page == "partition" and cmd in ("reset", "maxhome"):
            self.fields["home"] = "1024" if cmd == "reset" else str(self.drive["max_home_mib"])
            self.update_layout()
            self.select("home")
        elif self.page == "permission" and cmd == "consent":
            self.consent = not self.consent
            self.error = ""

    @property
    def last(self):
        return max(0, (len(self.drives) - 1) // 4 * 4)

    def key(self, key, char, control, shift):
        if self.work:
            return
        self.dirty = True
        if key in (15, 103, 108):
            order = [k for k in ORDER if k in self.hot
                     or (k == "next" and self.hot and self.valid())]
            if order:
                index = order.index(self.focus) if self.focus in order else -1
                self.select(order[(index + (-1 if shift or key == 103 else 1)) % len(order)])
        elif key == 1:
            if "back" in self.hot:
                self.click("back")
            elif "quit" in self.hot:
                self.click("quit")
        elif key in (28, 96):
            if self.focus == "password":
                self.select("verify")
            elif self.focus == "phrase":
                if self.valid():
                    self.select("next")
                else:
                    self.advance()
            elif self.focus in ("home", "verify") or (self.focus == "next" and self.hot):
                self.advance()
            else:
                self.click(self.focus)
        elif self.focus in FIELDS:
            if control and key == 30:
                self.selected = True
                return
            old = self.fields[self.focus]
            if key not in (14, 111) and (not char or control):
                return
            if self.focus == "home" and char and not char.isdigit():
                return
            if self.selected:
                old = ""
                self.selected = False
            limit = {"home": 12, "phrase": 80}.get(self.focus, 255)
            self.fields[self.focus] = old[:-1] if key in (14, 111) else (old + char)[:limit]
            self.error = ""
            if self.focus == "home":
                self.update_layout()
        elif key == 57:
            self.click(self.focus)

    def state(self):
        # Stable ABI for installer-ui.c: never expose a plaintext credential.
        drive = self.drive
        layout = self.layout or {}
        items = [self.page, self.focus, self.error, time.strftime("%H:%M", time.gmtime()),
                 label(drive) if drive else "", drive["path"] if drive else "",
                 identifier(drive) if drive else "", layout.get("home_mib", 1024),
                 layout.get("unallocated_mib", 0), drive["max_home_mib"] if drive else 0,
                 self.fields["home"], self.percent, PROGRESS.get(self.stage, "准备安装"),
                 "*" * min(len(self.fields["password"]), 44),
                 "*" * min(len(self.fields["verify"]), 44), int(self.consent), self.fields["phrase"],
                 int(self.verified), int(self.checked is not None),
                 f"{self.first // 4 + 1} / {self.last // 4 + 1}"]
        for d in self.drives[self.first:self.first + 4]:
            items.extend((label(d), d["path"], identifier(d), reason(d)))
        items.extend([""] * (36 - len(items)))
        items.extend([self.release, PROGRESS.get(self.stage, ""), self.resolution,
                      int(getattr(self, "failed", None) == "check"), int(not self.valid())])
        return [str(v) for v in items]


class Framebuffer:
    """True-color fbdev using the desktop's own fit and pointer geometry."""

    def __init__(self):
        self.lib = ct.CDLL("/tmp/mayos-installer/renderer.so")
        self.lib.mayos_render.argtypes = [ct.c_void_p, ct.POINTER(ct.c_char_p)]
        self.lib.mayos_hotspots.argtypes = []
        self.lib.mayos_hotspots.restype = ct.c_char_p
        self.lib.mayos_present.argtypes = [ct.c_void_p, ct.c_int, ct.c_int, ct.c_int]
        self.buffer = None  # painter presents its logical surface directly
        with open("/dev/fb0", "r+b", buffering=0) as fb:
            var = struct.unpack_from("24I", fcntl.ioctl(fb, 0x4600, bytes(256)))
            fixed = fcntl.ioctl(fb, 0x4602, bytes(256))
            self.w, self.h = var[:2]
            self.stride = struct.unpack_from("I", fixed, 48)[0]
            if (var[4:8] != (0, 0, 32, 0) or var[8:17] != (16, 8, 0, 8, 8, 0, 0, 8, 0)
                    or self.stride < self.w * 4 or self.stride * self.h > 128 * 1024**2
                    or not (640 <= self.w <= 8192 and 480 <= self.h <= 8192)):
                raise ValueError("Unsupported framebuffer; text mode required")
            self.screen = mmap.mmap(fb.fileno(), self.stride * self.h)
        self.addr = ct.addressof(ct.c_char.from_buffer(self.screen))
        self.dw, self.dh = self.w, self.w * H // W
        if self.dh > self.h:
            self.dw, self.dh = self.h * W // H, self.h
        self.left, self.top = (self.w - self.dw) // 2, (self.h - self.dh) // 2
        self.x, self.y = self.w // 2, self.h // 2
        self.under = []
        self.visible = False
        self.pointer = []
        for y in range(24):
            row = []
            for x in range(16):
                if ((x <= y * 2 // 3 and y <= 17 and y <= 22 - x)
                        or (6 <= x <= 11 and 14 <= y < 23 and y // 2 - 3 <= x <= y // 2)):
                    edge = x == 0 or x == y * 2 // 3 or y == 17 or y == 22 - x or y >= 22
                    row.append((x, 0x151519 if edge else 0xf4f4f7))
            self.pointer.append(row)

    def paint(self, app):
        items = app.state()
        state = (ct.c_char_p * len(items))(*(s.encode("utf-8") for s in items))
        if self.lib.mayos_render(self.buffer, state) != 0:
            raise RuntimeError("renderer rejected state")
        hot = {}
        for line in self.lib.mayos_hotspots().decode("ascii").splitlines():
            name, x, y, width, height = line.split("\t")
            hot[name] = tuple(map(int, (x, y, width, height)))
        app.hot = hot
        if self.lib.mayos_present(self.addr, self.w, self.h, self.stride) != 0:
            raise RuntimeError("unsupported surface")
        self.under.clear()
        self.cursor()
        app.dirty = False

    def cursor(self):
        if not self.visible:
            return
        for addr, old in self.under:
            self.screen[addr:addr + len(old)] = old
        self.under.clear()
        length = 4 * min(16, self.w - self.x)
        for dy, row in enumerate(self.pointer[:self.h - self.y]):
            addr = (self.y + dy) * self.stride + self.x * 4
            data = self.screen[addr:addr + length]
            self.under.append((addr, data))
            new = bytearray(data)
            for dx, color in row:
                if dx * 4 < length:
                    struct.pack_into("I", new, dx * 4, color)
            self.screen[addr:addr + length] = new

    def hit(self, app):
        x = (self.x - self.left) * W // self.dw
        y = (self.y - self.top) * H // self.dh
        for cmd, (left, top, width, height) in app.hot.items():
            if left <= x < left + width and top <= y < top + height:
                app.click(cmd)
                return

    def move(self, axis, distance, absolute=None):
        self.visible = True
        size, old = (self.w, self.x) if axis == 0 else (self.h, self.y)
        if absolute:
            low, high = absolute
            new = (distance - low) * (size - 1) // max(1, high - low)
        else:
            new = old + distance
        new = min(size - 1, max(0, new))
        if axis == 0:
            self.x = new
        else:
            self.y = new


# Linux evdev scancodes, initial installer layout only. No tty echo or key log.
KEYS = {}
for first, lower, upper in (
        (2, "1234567890-=", "!@#$%^&*()_+"),
        (16, "qwertyuiop[]", "QWERTYUIOP{}"),
        (30, "asdfghjkl;'`", 'ASDFGHJKL:"~'),
        (43, "\\zxcvbnm,./", "|ZXCVBNM<>?"),
        (57, " ", " "), (71, "789-456+1230.", "789-456+1230.")):
    KEYS.update({first + i: pair for i, pair in enumerate(zip(lower, upper))})

EVENT = struct.Struct("llHHi")


class Controls:
    def __init__(self):
        self.open = {}
        self.modifiers = set()
        self.caps = False
        self.rescan = 0

    def close(self):
        for fd in list(self.open):
            self.remove(fd)

    def remove(self, fd):
        os.close(fd)
        del self.open[fd]
        self.modifiers.clear()

    def scan(self):
        self.rescan = time.monotonic() + 1
        known = {str(d[0]) for d in self.open.values()}
        for path in sorted(Path("/dev/input").glob("event*")):
            if str(path) in known:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                continue
            try:
                codes = int.from_bytes(fcntl.ioctl(fd, 0x80604521, bytes(96)), "little")
                keyboard = bool(codes & 1 << 28 and codes & 1 << 30)
                if not keyboard and not (codes & 1 << 272 or codes & 1 << 330):
                    continue
                fcntl.ioctl(fd, 0x40044590, 1)  # EVIOCGRAB
                absolute = {}
                for axis in (0, 1):
                    try:
                        data = fcntl.ioctl(fd, 0x80184540 + axis, bytes(24))
                        absolute[axis] = struct.unpack_from("ii", data, 4)
                    except OSError:
                        pass
                self.open[fd] = path, keyboard, absolute
            except OSError:
                pass
            finally:
                if fd not in self.open:
                    os.close(fd)
        return any(d[1] for d in self.open.values())

    def pump(self, app, screen):
        if time.monotonic() >= self.rescan:
            self.scan()
        readable, _, _ = select.select(list(self.open), [], [], .06)
        moved = False
        for fd in readable:
            try:
                data = os.read(fd, 128 * EVENT.size)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if not data:
                self.remove(fd)
                continue
            for _, _, event, code, value in EVENT.iter_unpack(data):
                if event == 1:
                    if code in (42, 54, 29, 97):
                        if value:
                            self.modifiers.add(code)
                        else:
                            self.modifiers.discard(code)
                    elif code == 58 and value == 1:
                        self.caps = not self.caps
                    elif code in (272, 330) and value == 1:
                        screen.hit(app)
                    elif value == 1 or (value == 2 and code == 14):
                        shift = bool(self.modifiers & {42, 54})
                        ctrl = bool(self.modifiers & {29, 97})
                        lower, upper = KEYS.get(code, ("", ""))
                        char = upper if shift ^ (self.caps and lower.isalpha()) else lower
                        app.key(code, char, ctrl, shift)
                elif event in (2, 3) and code in (0, 1):
                    limits = self.open[fd][2].get(code) if event == 3 else None
                    screen.move(code, value, limits)
                    moved = True
        if moved and not app.dirty:
            screen.cursor()


def run():
    global SERIAL
    cmdline = Path("/proc/cmdline").read_text().split()
    if (os.geteuid() or "mayos.iso=gui" not in cmdline or not Path("/run/root.img").is_file()
            or not Path("/mnt/MAYOS_LINUX64_INSTALLER").is_file()
            or not os.statvfs("/mnt").f_flag & os.ST_RDONLY):
        return 1
    if "mayos.install_log=serial" in cmdline:
        try:
            SERIAL = os.open("/dev/ttyS0", os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError:
            pass
    devices = Controls()
    tty = term = app = None
    try:
        fb = Framebuffer()
        if not devices.scan():
            return TEXT
        tty = os.open("/dev/tty1", os.O_RDWR | os.O_NOCTTY)
        term = termios.tcgetattr(tty)
        quiet = list(term)
        quiet[3] &= ~(termios.ECHO | termios.ICANON | termios.ISIG)
        termios.tcsetattr(tty, termios.TCSAFLUSH, quiet)
        fcntl.ioctl(tty, 0x4b3a, 1)  # KDSETMODE / KD_GRAPHICS
        release = Path("/etc/mayos-linux-release").read_text().strip()
        app = Installer(release, f"{fb.w} × {fb.h}")
        shown = None
        last = 0
        while app.result is None:
            app.poll()
            now = time.monotonic()
            if now - last >= 30:
                app.dirty = True
            if app.dirty and (not app.work or shown != app.page or now - last > .5):
                fb.paint(app)
                last = now
                if shown != app.page:
                    shown = app.page
                    mark("PAGE", shown)
            devices.pump(app, fb)
        return app.result
    except Exception as exc:
        mark("FAILED", "display:" + type(exc).__name__)
        # No switching to another installer after a write has been authorized.
        if app and app.work:
            app.work.join()
        if app is None or app.page == "welcome":
            return TEXT
        return 1
    finally:
        if tty is not None:
            if term is not None:
                fcntl.ioctl(tty, 0x4b3a, 0)
                termios.tcsetattr(tty, termios.TCSAFLUSH, term)
            os.close(tty)
        devices.close()


if __name__ == "__main__":
    sys.exit(run())
