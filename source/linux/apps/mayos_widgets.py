"""Unified classic controls for MayOS Linux apps; appearance hints are visual only."""
import ctypes as c
from dataclasses import dataclass
import tkinter as tk
from tkinter import font, ttk
from weakref import WeakKeyDictionary

BODY = ("DejaVu Sans", -13)
SMALL = ("DejaVu Sans", -12)
HEADING = ("DejaVu Sans", -21, "bold")
SUBHEAD = ("DejaVu Sans", -16, "bold")
SPACE = 8
INSET = 16
COMPACT_WIDTH = 770


@dataclass(frozen=True)
class Palette:
    bg: str
    surface: str
    ink: str
    muted: str
    line: str
    border: str
    selection: str
    selection_ink: str
    accent: str
    on_accent: str
    accent_hover: str
    disabled: str
    disabled_ink: str
    success: str
    error: str


CLASSIC = Palette("#d4d0c8", "#ffffff", "#141414", "#444444", "#808080", "#404040",
                  "#0a246a", "#ffffff", "#0a246a", "#ffffff", "#183d8f", "#e4e0d8", "#545454",
                  "#205c45", "#983944")
HIGH_CONTRAST = Palette("#000000", "#000000", "#ffffff", "#ffffff", "#ffffff", "#ffffff",
                        "#ffff00", "#000000", "#ffff00", "#000000", "#ffff00", "#000000", "#cccccc",
                        "#b9ffb9", "#ffb9b9")

def palette(dark=False, high_contrast=False, classic=True):
    """Historical wallpaper/appearance flags cannot opt out of classic."""
    return HIGH_CONTRAST if high_contrast else CLASSIC


class Appearance:
    """Dedicated Xlib connection. No subprocess and no change to global Tk scaling."""
    def __init__(self, root):
        self.d = self.x = None
        if root.tk.call("tk", "windowingsystem") != "x11":
            return
        try:
            x = c.CDLL("libX11.so.6")
        except OSError:
            return
        u, p, i, l = c.c_ulong, c.c_void_p, c.c_int, c.c_long
        for name, args, result in (
            ("XOpenDisplay", [c.c_char_p], p), ("XCloseDisplay", [p], i),
            ("XDefaultRootWindow", [p], u), ("XFree", [p], i),
            ("XInternAtom", [p, c.c_char_p, i], u),
            ("XGetWindowProperty", [p, u, u, l, l, i, u, c.POINTER(u), c.POINTER(i),
                                    c.POINTER(u), c.POINTER(u), c.POINTER(p)], i),
        ):
            f = getattr(x, name)
            f.argtypes, f.restype = args, result
        d = x.XOpenDisplay(None)
        if d:
            self.d, self.x = d, x
            self.window = x.XDefaultRootWindow(d)
            self.atom = x.XInternAtom(d, b"_MAYOS_NATIVE_APPEARANCE", 0)

    def read(self):
        if not self.d:
            return True, False
        typ, fmt, count, extra, data = c.c_ulong(), c.c_int(), c.c_ulong(), c.c_ulong(), c.c_void_p()
        status = self.x.XGetWindowProperty(self.d, self.window, self.atom, 0, 3, 0, 6,
                                           c.byref(typ), c.byref(fmt), c.byref(count),
                                           c.byref(extra), c.byref(data))
        try:
            if not status and typ.value == 6 and fmt.value == 32 and count.value == 3 and not extra.value and data:
                version, dark, contrast = c.cast(data, c.POINTER(c.c_ulong * 3)).contents
                if version == 1 and dark in (0, 1) and contrast in (0, 1):
                    return bool(dark), bool(contrast)
            return True, False
        finally:
            if data:
                self.x.XFree(data)

    def classic(self):
        return True

    def close(self):
        if self.d:
            self.x.XCloseDisplay(self.d)
            self.d = None


class WindowFrames(Appearance):
    """X11 property notifications, not a background polling timer. No WM edits."""
    def __init__(self, root, apply):
        super().__init__(root)
        if not self.d:
            return
        x, d = self.x, self.d
        self.root,self.apply=root,apply
        for name,args in (("XSelectInput",[c.c_void_p,c.c_ulong,c.c_long]),
                          ("XConnectionNumber",[c.c_void_p]),("XPending",[c.c_void_p]),
                          ("XNextEvent",[c.c_void_p,c.c_void_p])):
            getattr(x,name).argtypes=args
            getattr(x,name).restype=c.c_int
        x.XSelectInput(d,self.window,1 << 22)  # PropertyChangeMask
        self.fd=x.XConnectionNumber(d)
        root.tk.createfilehandler(self.fd,tk.READABLE,self.ready)
        root.bind("<Destroy>",self.destroy,add="+")
        self.update()

    def update(self):
        self.apply(self.classic())
        dark,contrast=self.read()
        controls=getattr(self.root,"mayos_classic_controls",None)
        if controls:controls.request(contrast)

    def ready(self, fd, mask):
        # XEvent is a union of 24 machine longs. Read notifications only on
        # this dedicated connection; do not steal events from Tk itself.
        event=(c.c_long*24)()
        while self.x.XPending(self.d):
            self.x.XNextEvent(self.d,c.byref(event))
        self.update()

    def destroy(self,event):
        if event.widget is self.root and self.d:
            self.root.tk.deletefilehandler(self.fd)
            self.close()


class NativeStyle:
    """One opted-in app; semantic roles repaint across live appearance changes."""

    def __init__(self, root):
        self.root = root
        root.mayos_native_style=self
        self.watch = Appearance(root)
        self.widgets = WeakKeyDictionary()
        self.refreshers = []
        self.styles = ttk.Style(root)
        self.scheme = None
        self.timer = None
        self.paint(root, bg="bg")
        self.poll()
        root.bind("<Destroy>", self._destroy, add="+")

    def _destroy(self, event):
        if event.widget is self.root:
            if self.timer:
                self.root.after_cancel(self.timer)
            self.watch.close()

    def _options(self, roles):
        return {option: getattr(self.colors, role) for option, role in roles.items()}

    def paint(self, widget, **roles):
        self.widgets.setdefault(widget, {}).update(roles)
        if self.scheme is not None:
            widget.configure(**self._options(roles))
        return widget

    def poll(self):
        scheme = (*self.watch.read(),self.watch.classic())
        if scheme != self.scheme:
            self.scheme, self.colors = scheme, palette(*scheme)
            self._ttk()
            for widget, roles in list(self.widgets.items()):
                if widget.winfo_exists():
                    widget.configure(**self._options(roles))
            title = getattr(self.root, "mayos_titlebar", None)
            if title:
                title.appearance(self.colors)
            for callback in self.refreshers:
                callback()
        if self.watch.d:
            self.timer = self.root.after(530, self.poll)

    def _ttk(self):
        p, s = self.colors, self.styles
        button = dict(font=BODY, padding=(10, 6), relief="raised", borderwidth=2,
                      lightcolor="#ffffff", darkcolor=p.border, focusthickness=2)
        s.configure("Native.TButton", background=p.bg, foreground=p.ink, bordercolor=p.border,
                    focuscolor=p.accent, **button)
        s.map("Native.TButton", background=[("disabled", p.disabled), ("pressed", p.selection), ("active", p.selection)],
              foreground=[("disabled", p.disabled_ink), ("pressed", p.selection_ink), ("active",p.selection_ink)], bordercolor=[("focus", p.accent), ("disabled", p.line)])
        s.configure("Native.Primary.TButton", background=p.accent, foreground=p.on_accent, bordercolor=p.accent,
                    focuscolor=p.on_accent, **button)
        s.map("Native.Primary.TButton", background=[("disabled", p.disabled), ("active", p.accent_hover)],
              foreground=[("disabled", p.disabled_ink)], bordercolor=[("disabled", p.line)])
        s.configure("Native.TEntry", font=BODY, padding=(5,4), fieldbackground=p.surface, foreground=p.ink,
                    insertcolor=p.ink, selectbackground=p.selection, selectforeground=p.selection_ink,
                    relief="sunken",lightcolor=p.border,darkcolor=p.surface,bordercolor=p.line,borderwidth=2)
        s.map("Native.TEntry", foreground=[("disabled", p.disabled_ink)], bordercolor=[
            ("disabled", p.line), ("focus", p.accent)], fieldbackground=[("disabled", p.disabled)])
        s.configure("Native.Vertical.TScrollbar", background=p.surface, troughcolor=p.bg, arrowcolor=p.muted,
                    bordercolor=p.line, lightcolor=p.line, darkcolor=p.line, width=13)
        s.configure("Native.TSizegrip", background=p.bg, lightcolor=p.border, darkcolor=p.border)

    def panel(self, parent, surface=False, **kwargs):
        return self.paint(tk.Frame(parent, **kwargs), bg="surface" if surface else "bg")

    def label(self, parent, text="", *, role="ink", surface=False, font=BODY, **kwargs):
        return self.paint(tk.Label(parent, text=text, font=font, anchor="w", justify="left", borderwidth=0, **kwargs),
                          bg="surface" if surface else "bg", fg=role)

    def button(self, parent, text, command, *, primary=False, **kwargs):
        style = "Native.Primary.TButton" if primary else "Native.TButton"
        return ttk.Button(parent, text=text, command=command, style=style, **kwargs)

    def entry(self, parent, **kwargs):
        return ttk.Entry(parent, font=BODY, style="Native.TEntry", **kwargs)

    def scrollbar(self, parent, command=None):
        return ttk.Scrollbar(parent, command=command, style="Native.Vertical.TScrollbar")

    def listing(self, parent, **kwargs):
        widget = tk.Listbox(parent, font=BODY, activestyle="dotbox", exportselection=False, selectmode="browse",
                            relief="sunken", borderwidth=2, highlightthickness=1, **kwargs)
        return self.paint(widget, bg="surface", fg="ink", highlightbackground="border", highlightcolor="accent",
                          selectbackground="selection", selectforeground="selection_ink")

    def checkbox(self, parent, text, variable):
        widget = tk.Checkbutton(parent, text=text, variable=variable, font=BODY, takefocus=True, anchor="w",
                                borderwidth=0, highlightthickness=2, padx=3)
        return self.paint(widget, bg="bg", fg="ink", activebackground="selection", activeforeground="selection_ink",
                          highlightbackground="bg", highlightcolor="accent", selectcolor="surface",
                          disabledforeground="disabled_ink")


def ellipsize(text, size, measure):
    """Only the display label is clipped; source text remains intact."""
    if measure(text) <= size:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(text[:mid] + "…") <= size:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


class NameLabel(tk.Label):
    """Shrinkable one-line name. The caller provides the full value in details."""
    def __init__(self, parent, skin, *, surface=True, role="ink", font_spec=SUBHEAD):
        super().__init__(parent, width=1, anchor="w", borderwidth=0, font=font_spec)
        self.full = ""
        self.measure = font.Font(root=self, font=font_spec).measure
        self.bind("<Configure>", self._fit)
        skin.paint(self, bg="surface" if surface else "bg", fg=role)

    def set(self, text):
        self.full = text
        self._fit()

    def _fit(self, *_):
        self.configure(text=ellipsize(self.full, max(1, self.winfo_width()-4), self.measure))


class Sheet:
    """Managed, focus-restoring MayOS modal. No grab survives dismissal."""
    def __init__(self, parent, skin, title, klass, width, height, minimum, restore=None):
        self.parent, self.restore = parent, restore or parent.focus_get()
        win = self.win = tk.Toplevel(parent)
        win.withdraw()
        win.transient(parent)
        win.title(title)
        win.minsize(*minimum)
        sw, sh = parent.winfo_screenwidth(), parent.winfo_screenheight()
        width, height = min(width, sw), min(height, sh-36)
        x = max(0, min(sw-width, parent.winfo_rootx()+(parent.winfo_width()-width)//2))
        y = max(0, min(sh-height, parent.winfo_rooty()+28))
        win.geometry(f"{width}x{height}+{x}+{y}")
        skin.paint(win, bg="bg", highlightbackground="border")
        win.configure(highlightthickness=1)
        self.klass = klass
        win.bind("<Escape>", self.close)
        win.protocol("WM_DELETE_WINDOW", self.close)

    def present(self, focus):
        win = self.win
        if win.tk.call("tk", "windowingsystem") == "x11":
            from mayos_ui import _x11_hints
            win.update_idletasks()
            _x11_hints(win, self.klass, True)
        win.deiconify()
        win.wait_visibility()
        win.grab_set()
        focus.focus_set()

    def close(self, *_):
        focus = self.win.tk.call("focus", "-displayof", str(self.win))
        owned_focus = (focus == str(self.win) or str(focus).startswith(str(self.win) + "."))
        if self.win.grab_current() == self.win:
            self.win.grab_release()
        self.win.destroy()
        if self.restore and self.restore.winfo_exists():
            # Escape or a button on an active sheet returns to its parent.
            # Never raise the parent when a background WM close dismissed it.
            restore = self.restore.focus_force if owned_focus else self.restore.focus_set
            self.parent.after_idle(restore)
        return "break"
