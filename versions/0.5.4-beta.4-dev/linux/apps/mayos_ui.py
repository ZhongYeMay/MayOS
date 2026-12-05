"""Shared styling for the lightweight Linux64 system applications."""
import tkinter as tk
from tkinter import ttk
from pathlib import Path

BACKGROUND = "#111318"
SURFACE = "#1c2028"
INK = "#edf0f5"
MUTED = "#a7afbd"
ACCENT = "#a7d7dc"
BORDER = "#373c47"


def setup(title, size, minimum, *, icon_name=None):
    root = tk.Tk(className=title.replace(" ", ""))
    root.title(title)
    icon_name = icon_name or ("Clock" if title.endswith("Clock") else "PDF")
    icon_path = Path(f"/usr/share/icons/hicolor/48x48/apps/org.mayos.{icon_name}.png")
    if icon_path.is_file():
        root.mayos_icon = tk.PhotoImage(file=icon_path)
        root.iconphoto(True, root.mayos_icon)
    root.configure(background=BACKGROUND)
    root.geometry(size)
    root.minsize(*minimum)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BACKGROUND, foreground=INK, font=("DejaVu Sans", 10))
    style.configure("Title.TLabel", font=("DejaVu Sans", 20, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Time.TLabel", font=("DejaVu Sans Mono", 32))
    borders = dict(bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    style.configure("TButton", background=SURFACE, padding=(10, 6), **borders)
    style.map("TButton", background=[("pressed", "#313b48"), ("active", "#27313e")],
              foreground=[("disabled", MUTED)])
    style.configure("TEntry", fieldbackground=SURFACE, insertcolor=INK, padding=6, **borders)
    style.configure("TNotebook", borderwidth=1, **borders)
    style.configure("TNotebook.Tab", background=SURFACE, padding=(12, 7), **borders)
    style.map("TNotebook.Tab", background=[("selected", "#303947")])
    style.configure("TScrollbar", background=SURFACE, troughcolor=BACKGROUND, arrowcolor=MUTED, **borders)
    return root
