"""Shared styling for the lightweight Linux64 system applications."""
import tkinter as tk
from tkinter import ttk, font
from pathlib import Path

# Match the installed shell and native tools (kernel/design_palette.h).
BACKGROUND = "#101013"
CANVAS = "#050506"
SURFACE = "#18181b"
INK = "#f5f5f6"
MUTED = "#a8a8b0"
ACCENT = "#88ced1"
BORDER = "#35353c"
SELECTION = "#29292e"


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
    root.title(title)
    icon_name = icon_name or ("Clock" if title.endswith("Clock") else "PDF")
    dimension = 128 if icon_name in ("Portable", "Devices") else 48
    icon_path = Path(f"/usr/share/icons/hicolor/{dimension}x{dimension}/apps/org.mayos.{icon_name}.png")
    if not icon_path.is_file() and icon_name == "Devices":
        icon_path = Path(__file__).resolve().parents[2] / "assets" / "installer" / "display.png"
    if not icon_path.is_file() and icon_name == "Portable":
        icon_path = Path(__file__).resolve().parents[2] / "assets" / "installer" / "disk.png"
    if not icon_path.is_file():
        icon_path = Path(__file__).resolve().parents[2] / "assets" / "generated-app-icons" / f"{icon_name.lower()}.png"
    if icon_path.is_file():
        root.mayos_icon = tk.PhotoImage(file=icon_path)
        root.iconphoto(True, root.mayos_icon)
    root.configure(background=BACKGROUND)
    root.geometry(size)
    root.minsize(*minimum)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BACKGROUND, foreground=INK, font=BODY_FONT)
    style.configure("Title.TLabel", font=("DejaVu Sans", -15, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Time.TLabel", font=("DejaVu Sans Mono", compact(32)))
    borders = dict(bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    style.configure("TButton", background=SURFACE, padding=(compact(10), compact(6)), **borders)
    style.map("TButton", background=[("pressed", BORDER), ("active", SELECTION)],
              foreground=[("disabled", MUTED)])
    root.option_add("*TEntry.font", BODY_FONT)
    style.configure("TEntry", fieldbackground=SURFACE, insertcolor=INK, padding=compact(6), **borders)
    style.configure("TNotebook", borderwidth=1, **borders)
    style.configure("TNotebook.Tab", background=SURFACE, padding=(compact(12), compact(7)), **borders)
    style.map("TNotebook.Tab", background=[("selected", SELECTION)])
    style.configure("TScrollbar", background=SURFACE, troughcolor=BACKGROUND, arrowcolor=MUTED, **borders)
    attach_titlebar(root, title, icon_path, size, minimum)
    return root


# Keep Tk windows managed (no override-redirect): Openbox remains authoritative
# for focus, Alt+Tab, iconification and the pre-maximize restore rectangle.
def _x11_hints(root, name):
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
        hints = (c.c_ulong * 5)(2, 0, 0, 0, 0)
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


class TitleBar(tk.Canvas):
    """Use the same title geometry and 48px atlas masks as linux/app_chrome.h."""

    HEIGHT, BUTTON, STEP, RIGHT = 36, 33, 36, 14
    TOP = (HEIGHT - BUTTON) // 2
    INSET, ICON, RADIUS = 16, 20, 8
    # Application sizes are the original client request plus a fixed frame
    # allowance. A slimmer title gives the saved space back to the client.
    FRAME_ALLOWANCE = 44

    def __init__(self, root, title, icon, atlas):
        super().__init__(root, height=self.HEIGHT, highlightthickness=0, bg=BACKGROUND)
        self.root = root
        self.title = title.removeprefix("MayOS ")
        self.drag_origin = self.pressed = self.hover = None
        self.images = {}
        self.masks = {}
        self.colors = None
        self.title_font = font.Font(root=root, font=("DejaVu Sans", -15))
        if icon:
            self.image("app", icon, self.ICON)
        # Row-major positions MINIMIZE, MAXIMIZE, RESTORE and CLOSE in linux-icons.png.
        for i, action in enumerate(("min", "max", "restore", "close"), 26):
            left, top = i % 8 * 48, i // 8 * 48
            self.image(action, atlas.crop((left, top, left + 48, top + 48)), self.ICON)
        self.pack(side="top", fill="x")
        self.bind("<Configure>", self.draw)
        self.bind("<Motion>", self.motion)
        self.bind("<Leave>", lambda _: self.motion(None))
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Double-Button-1>", self.double)
        for event in ("<FocusIn>", "<FocusOut>", "<Map>"):
            root.bind(event, self.draw, add="+")
        # Keep corner resizing after removing the window manager's frame.
        self.grip = ttk.Sizegrip(root)
        self.grip.place(relx=1, rely=1, anchor="se", width=14, height=14)
        self.fullscreen = False
        # The WM may enter fullscreen from a maximized window without a
        # size change. Watch the state as well as ConfigureNotify.
        root.bind("<Property>", self.sync_fullscreen, add="+")
        root.bind("<Configure>", self.sync_fullscreen, add="+")

    def sync_fullscreen(self, event):
        if event.widget is not self.root:
            return
        current = bool(self.root.attributes("-fullscreen"))
        if self.fullscreen == current:
            return
        self.fullscreen = current
        self.drag_origin = self.hover = self.pressed = None
        if current:
            self.pack_forget()
            self.grip.place_forget()
        else:
            children = self.root.pack_slaves()
            self.pack(side="top", fill="x", before=children[0] if children else None)
            self.grip.place(relx=1, rely=1, anchor="se", width=14, height=14)
            self.draw()

    def appearance(self, colors):
        self.colors = colors
        self.configure(bg=colors.bg)
        self.grip.configure(style="Native.TSizegrip")
        for key, (mask, size) in list(self.masks.items()):
            self.image(key, mask, size)
        self.draw()

    def image(self, key, mask, size):
        from PIL import Image, ImageTk
        self.masks[key] = mask, size
        muted, ink = (self.colors.muted, self.colors.ink) if self.colors else (MUTED, INK)
        for color in (muted, ink):
            tile = Image.new("RGBA", (size, size), color)
            tile.putalpha(mask.resize(tile.size, Image.Resampling.NEAREST))
            self.images[key, color] = ImageTk.PhotoImage(tile, master=self.root)

    def x(self, index):
        return self.winfo_width() - self.RIGHT - self.BUTTON - (2 - index) * self.STEP

    def hit(self, event):
        if event and self.TOP <= event.y < self.TOP + self.BUTTON:
            for i in range(3):
                if self.x(i) <= event.x < self.x(i) + self.BUTTON:
                    return i
        return None

    def draw(self, _=None):
        self.delete("all")
        width = self.winfo_width()
        # The native Tcl file picker need not have a matching Python widget.
        focus = self.tk.call("focus", "-displayof", ".")
        p = self.colors
        active = bool(focus) and (p is not None or self.tk.call("winfo", "toplevel", focus) == ".")
        ink, muted, line = (p.ink, p.muted, p.line) if p else (INK, MUTED, BORDER)
        maximized = self.root.attributes("-zoomed")
        mid = self.HEIGHT // 2
        if ("app", muted) in self.images:
            self.create_image(self.INSET, mid, anchor="w", image=self.images["app", ink if active and p else muted])
        label = self.title
        x_label = self.INSET + self.ICON + 8
        if p:
            from mayos_widgets import ellipsize
            label = ellipsize(label, self.x(0)-x_label-10, self.title_font.measure)
        self.create_text(x_label, mid, text=label,
                         anchor="w", font=self.title_font, fill=ink if active else muted)
        self.create_line(self.INSET, self.HEIGHT - 1, width - self.INSET, self.HEIGHT - 1, fill=line)
        self.create_line(0, 0, width, 0, fill=(p.border if p else "#5b5c64") if active else line)
        for i, action in enumerate(("min", "restore" if maximized else "max", "close")):
            left = self.x(i)
            highlight = self.hover == i
            if highlight:
                fill = (p.border if self.pressed == i else p.selection) if p else SELECTION
                r, top, right = self.RADIUS, self.TOP, left + self.BUTTON
                bottom = top + self.BUTTON
                self.create_rectangle(left + r, top, right - r, bottom, fill=fill, outline="")
                self.create_rectangle(left, top + r, right, bottom - r, fill=fill, outline="")
                for x in (left, right - 2 * r):
                    for y in (top, bottom - 2 * r):
                        self.create_oval(x, y, x + 2 * r, y + 2 * r, fill=fill, outline="")
            self.create_image(left + (self.BUTTON + 1) // 2, mid,
                              image=self.images[action, ink if highlight else muted])

    def motion(self, event):
        hover = self.hit(event)
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def press(self, event):
        self.pressed = self.hit(event)
        self.drag_origin = None
        if self.colors and self.pressed is not None:
            self.draw()
        if self.pressed is None and not self.root.attributes("-zoomed"):
            self.drag_origin = event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y()

    def drag(self, event):
        if self.drag_origin is not None:
            dx, dy = self.drag_origin
            x = max(0, min(event.x_root - dx, self.winfo_screenwidth() - 80))
            y = max(0, min(event.y_root - dy, self.winfo_screenheight() - self.HEIGHT))
            self.root.geometry(f"+{x}+{y}")
        else:
            self.motion(event)

    def maximize(self):
        self.root.attributes("-zoomed", not self.root.attributes("-zoomed"))

    def double(self, event):
        if self.hit(event) is None:
            self.drag_origin = self.pressed = None
            self.maximize()
        else:
            self.press(event)

    def release(self, event):
        button = self.pressed
        self.drag_origin = self.pressed = None
        if self.colors and button is not None:
            self.draw()
        if button is None or self.hit(event) != button:
            return
        if button == 0:
            self.root.iconify()
        elif button == 1:
            self.maximize()
        else:
            # Respect unsaved Paint documents and stop a running mpv child.
            handler = self.root.protocol("WM_DELETE_WINDOW")
            if handler:
                self.root.tk.call(handler)
            else:
                self.root.destroy()


def attach_titlebar(root, title, icon_path, size, minimum):
    if root.tk.call("tk", "windowingsystem") != "x11":
        return
    from PIL import Image

    atlas_path = Path(__file__).with_name("linux-icons.png")
    if not atlas_path.is_file():
        atlas_path = Path(__file__).resolve().parents[2] / "assets" / "linux-icons.png"
    if not atlas_path.is_file():
        return  # A partial development install keeps its normal WM decorations.
    with Image.open(atlas_path) as source:
        atlas = source.convert("L")
    icon = None
    if icon_path.is_file():
        with Image.open(icon_path) as image:
            icon = image.convert("RGBA").getchannel("A")

    root.withdraw()
    try:
        root.update_idletasks()
        if _x11_hints(root, title.replace(" ", "")):
            width, height = map(int, size.split("x"))
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            top, bottom = sh * 32 // 720, sh * 640 // 720
            allowance = TitleBar.FRAME_ALLOWANCE
            height = min(height + allowance, max(minimum[1] + allowance, bottom - top))
            width = min(width, sw)
            x, y = max(0, (sw - width) // 2), max(0, (top + bottom - height) // 2)
            root.geometry(f"{width}x{height}+{x}+{y}")
            root.minsize(minimum[0], minimum[1] + allowance)
            root.mayos_titlebar = TitleBar(root, title, icon, atlas)
    finally:
        root.deiconify()
