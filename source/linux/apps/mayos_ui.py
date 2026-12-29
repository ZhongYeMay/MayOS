"""Shared styling for the lightweight Linux64 system applications."""
import tkinter as tk
from weakref import WeakKeyDictionary
from tkinter import ttk
from pathlib import Path

# Match the installed shell and native tools (kernel/design_palette.h).
BACKGROUND = "#d4d0c8"
CANVAS = "#ffffff"
SURFACE = "#e4e0d8"
INK = "#141414"
MUTED = "#444444"
ACCENT = "#0a246a"
BORDER = "#808080"
SELECTION = "#0a246a"


# Content metrics only: leave Tk scaling, window min/max geometry and chrome alone.
def compact(px):
    return (px * 9 + 5) // 10


BODY_FONT = ("DejaVu Sans", compact(10))
EDGE = compact(18)
HEADER = (EDGE, compact(12))
TOOLBAR = (EDGE, 0, EDGE, compact(10))


class AppMenu:
    """Expose local callbacks to the desktop through Tk's WM_PROTOCOLS.

    Register each Python callback once, even for changing playback state.
    Removing a disabled protocol also prevents an already queued request
    from invoking a control that has just become unavailable.
    """
    def __init__(self, root, **commands):
        self.root = root
        self.commands = {name: root.register(callback) for name, callback in commands.items()}
        self.enabled = {}
        self.update(**dict.fromkeys(commands, True))

    def update(self, **states):
        for name, available in states.items():
            if self.enabled.get(name) == bool(available):
                continue
            self.enabled[name] = bool(available)
            self.root.tk.call("wm", "protocol", self.root, "_MAYOS_MENU_" + name,
                              self.commands[name] if available else "")


def setup(title, size, minimum, *, icon_name=None):
    root = tk.Tk(className=title.replace(" ", ""))
    root.withdraw()
    root.title(title)
    icon_name = icon_name or ("Clock" if title.endswith("Clock") else "PDF")
    installed = Path("/usr/share/icons/hicolor")
    dev = Path(__file__).resolve().parents[2] / "assets"
    candidates = (installed / "48x48/apps" / f"org.mayos.{icon_name}.png",
                  installed / "128x128/apps" / f"org.mayos.{icon_name}.png",
                  dev / "classic/fdo/48" / f"{icon_name}.png",
                  dev / "generated-app-icons" / f"{icon_name.lower()}.png")
    icon_path = next((p for p in candidates if p.is_file()), candidates[0])
    if icon_path.is_file():
        root.mayos_icon = tk.PhotoImage(file=icon_path)
        root.iconphoto(True, root.mayos_icon)
    root.configure(background=BACKGROUND)
    root.geometry(size)
    root.minsize(*minimum)
    root.mayos_classic_controls=ClassicControls(root)
    attach_titlebar(root, title, icon_path, size, minimum)
    root.deiconify()
    return root


class ClassicControls:
    """Classic controls with a distinct accessible palette; preserve document pixels."""
    name="mayos-classic"

    def __init__(self,root):
        self.root=root
        self.style=ttk.Style(root)
        from mayos_widgets import Appearance
        self.active=None
        self.pending=None
        self.widgets=WeakKeyDictionary()
        self.refreshers=[]
        if self.name not in self.style.theme_names():
            self.style.theme_create(self.name,parent="clam")
        self.style.theme_use(self.name)
        watch=Appearance(root)
        try:self.apply(watch.read()[1])
        finally:watch.close()

    def paint(self,widget,**roles):
        self.widgets.setdefault(widget,{}).update(roles)
        widget.configure(**{k:getattr(self.colors,v) for k,v in roles.items()})
        return widget

    def request(self,on):
        if self.pending is not None:
            self.root.after_cancel(self.pending)
        self.pending=self.root.after_idle(lambda:self.apply(on))

    def apply(self,on):
        self.pending=None
        if on==self.active:return
        self.active=on
        s=self.style
        from mayos_widgets import palette
        self.colors=p=palette(high_contrast=on)
        for option,value in (("background",p.bg),("foreground",p.ink),("selectBackground",p.selection),
                             ("selectForeground",p.selection_ink),("highlightColor",p.accent),
                             ("activeBackground",p.selection),("activeForeground",p.selection_ink),
                             ("disabledForeground",p.disabled_ink),("insertBackground",p.ink)):
            self.root.option_add("*"+option,value)
        self.root.option_add("*Entry.background",p.surface)
        self.root.option_add("*Listbox.background",p.surface)
        self.root.option_add("*Button.relief","raised")
        self.root.option_add("*Button.borderWidth",2)
        s.configure(".",background=p.bg,foreground=p.ink,font=BODY_FONT,
            bordercolor=p.border,lightcolor="#ffffff",darkcolor=p.border,focuscolor=p.accent)
        s.configure("Title.TLabel",font=("DejaVu Sans",-15,"bold"))
        s.configure("Muted.TLabel",foreground=p.muted)
        s.configure("Accent.TLabel",foreground=p.accent)
        s.configure("Time.TLabel",font=("DejaVu Sans Mono",compact(32)))
        s.configure("TButton",background=p.bg,foreground=p.ink,relief="raised",borderwidth=2,
                    padding=(compact(10),compact(6)))
        s.map("TButton",background=[("pressed",p.selection),("active",p.selection)],
              foreground=[("disabled",p.disabled_ink),("pressed",p.selection_ink),("active",p.selection_ink)])
        s.configure("Transport.TButton",background=p.bg,foreground=p.ink,
                    relief="raised",borderwidth=2,padding=(7,5))
        s.map("Transport.TButton",background=[("pressed",p.selection),("active",p.selection)],
              foreground=[("disabled",p.disabled_ink),("pressed",p.selection_ink),("active",p.selection_ink)])
        s.configure("TEntry",fieldbackground=p.surface,foreground=p.ink,insertcolor=p.ink,
                    selectbackground=p.selection,selectforeground=p.selection_ink,padding=compact(5),
                    relief="sunken",borderwidth=2,bordercolor=p.line,lightcolor=p.border,darkcolor=p.surface)
        s.map("TEntry",bordercolor=[("focus",p.accent)],fieldbackground=[("disabled",p.disabled)])
        s.configure("TCombobox",fieldbackground=p.surface,foreground=p.ink)
        s.map("TCombobox",fieldbackground=[("readonly",p.surface)])
        s.configure("TSpinbox",fieldbackground=p.surface,foreground=p.ink)
        for kind in ("TRadiobutton","TCheckbutton"):
            s.configure(kind,background=p.bg,foreground=p.ink,indicatorcolor=p.surface,focuscolor=p.accent)
            s.map(kind,background=[("active",p.bg)],indicatorcolor=[("selected",p.accent)])
        s.configure("TNotebook",background=p.bg,borderwidth=2,relief="raised",tabmargins=(3,3,3,0))
        s.configure("TNotebook.Tab",background=p.bg,padding=(compact(12),compact(5)),
                    borderwidth=2,relief="raised",focuscolor=p.accent)
        s.map("TNotebook.Tab",background=[("selected",p.selection if on else p.bg),("active",p.disabled)],
              foreground=[("selected",p.selection_ink if on else p.ink)],
              expand=[("selected",(2,2,2,0))])
        s.configure("TScrollbar",background=p.bg,troughcolor=p.bg,arrowcolor=p.muted)
        for kind in ("Horizontal.TScale","Vertical.TScale","Player.Horizontal.TScale"):
            s.configure(kind,background=p.bg,troughcolor=p.surface,
                        bordercolor=p.border,sliderlength=compact(18),gripcount=0)
        s.configure("Treeview",background=p.surface,fieldbackground=p.surface,foreground=p.ink)
        s.configure("Treeview.Heading",background=p.bg,foreground=p.ink,relief="raised",borderwidth=2,
                    font=("DejaVu Sans",compact(10),"bold"),padding=(5,3))
        s.map("Treeview.Heading",relief=[("pressed","sunken"),("!pressed","raised")])
        s.map("Treeview",background=[("selected",p.selection)],foreground=[("selected",p.selection_ink)])
        s.configure("Horizontal.TProgressbar",background=p.accent,troughcolor=p.surface)
        self.root.configure(background=p.bg)
        for widget,roles in list(self.widgets.items()):
            if widget.winfo_exists():
                widget.configure(**{k:getattr(p,v) for k,v in roles.items()})
        for draw in self.refreshers:draw()
        # NativeStyle programs apply their semantic custom widgets after theme
        # switching; the shared watcher also repaints registered tk controls.
        native=getattr(self.root,"mayos_native_style",None)
        if native:
            native.scheme=None


# Keep Tk windows managed (no override-redirect): Openbox remains authoritative
# for focus, Alt+Tab, iconification and the pre-maximize restore rectangle.
def _x11_hints(root, name, native=False):
    import ctypes as c

    x = c.CDLL("libX11.so.6")
    x.XOpenDisplay.argtypes = [c.c_char_p]
    x.XOpenDisplay.restype = c.c_void_p
    display = x.XOpenDisplay(None)
    if not display:
        return False
    x.XCloseDisplay.argtypes = [c.c_void_p]
    x.XFree.argtypes = [c.c_void_p]
    x.XQueryTree.argtypes = [c.c_void_p, c.c_ulong, c.POINTER(c.c_ulong), c.POINTER(c.c_ulong),
                             c.POINTER(c.c_void_p), c.POINTER(c.c_uint)]
    x.XInternAtom.argtypes = [c.c_void_p, c.c_char_p, c.c_int]
    x.XInternAtom.restype = c.c_ulong
    x.XChangeProperty.argtypes = [c.c_void_p, c.c_ulong, c.c_ulong, c.c_ulong,
                                   c.c_int, c.c_int, c.c_void_p, c.c_int]
    try:
        # Tk's WM client is the parent of ".". Never decorate the WM's frame
        # or X root. Set the hints before the first map, not on every focus.
        screen, client, children, count = c.c_ulong(), c.c_ulong(), c.c_void_p(), c.c_uint()
        if not x.XQueryTree(display, root.winfo_id(), c.byref(screen), c.byref(client),
                            c.byref(children), c.byref(count)):
            return False
        if children:
            x.XFree(children)
        if not client.value or client.value == screen.value:
            return False
        hints = (c.c_ulong * 5)(2, 0, int(native), 0, 0)
        motif = x.XInternAtom(display, b"_MOTIF_WM_HINTS", 0)
        x.XChangeProperty(display, client, motif, motif, 32, 0, hints, 5)
        # Tk normalizes the case of className. Match the .desktop file exactly.
        identity = f"{name.lower()}\0{name}\0".encode("ascii")
        wm_class = x.XInternAtom(display, b"WM_CLASS", 0)
        string = x.XInternAtom(display, b"STRING", 0)
        x.XChangeProperty(display, client, wm_class, string, 8, 0, identity, len(identity))
        return True
    finally:
        x.XCloseDisplay(display)


def attach_titlebar(root, title, icon_path, size, minimum):
    if root.tk.call("tk", "windowingsystem") != "x11":
        return
    root.update_idletasks()
    _x11_hints(root, title.replace(" ", ""), True)
    width,height=map(int,size.split("x"))
    sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
    # Match the installed single bottom taskbar, not the legacy top strip.
    top,bottom=0,sh*677//720
    width=min(width,sw)
    height=min(height,max(minimum[1],bottom-top))
    x,y=max(0,(sw-width)//2),max(0,(top+bottom-height)//2)
    root.geometry(f"{width}x{height}+{x}+{y}")
    from mayos_widgets import WindowFrames
    root.mayos_frames=WindowFrames(root,lambda _native:None)
