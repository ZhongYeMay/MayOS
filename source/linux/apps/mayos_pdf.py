#!/usr/bin/python3
"""Local PDF reader using Poppler's Debian tools."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, ttk

from mayos_ui import CANVAS, MUTED, EDGE, HEADER, TOOLBAR, AppMenu, compact, setup


def poppler(command, *arguments, output=subprocess.PIPE):
    return subprocess.run(
        [command, *arguments], check=True, timeout=20, stdin=subprocess.DEVNULL,
        stdout=output, stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"},
    ).stdout


def page_count(path):
    info = poppler("pdfinfo", str(path)).decode("utf-8", "replace")
    match = re.search(r"^Pages:\s+([1-9][0-9]*)$", info, re.MULTILINE)
    if not match:
        raise ValueError("Could not read the PDF page count.")
    return int(match.group(1))


def render(path, page, size):
    page = str(page)
    return poppler("pdftoppm", "-f", page, "-l", page, "-singlefile", "-scale-to", str(size), str(path))


def matching_pages(path, total, query):
    with tempfile.TemporaryFile() as text:
        poppler("pdftotext", "-enc", "UTF-8", str(path), "-", output=text)
        text.seek(0)
        content = text.read(16 * 1024 * 1024 + 1)
        if len(content) > 16 * 1024 * 1024:
            raise ValueError("This PDF contains too much text to search.")
    return [index for index, page in enumerate(content.decode("utf-8", "replace").split("\f")[:total], 1)
            if query in page.casefold()]


class Reader:
    def __init__(self, root):
        self.root = root
        self.skin = root.mayos_classic_controls
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.path = None
        self.total = 0
        self.number = 1
        self.size = 1000
        self.busy = False
        self.picture = None
        self.matches = []
        self.last_query = ""
        self.controls = []

        header = ttk.Frame(root, padding=HEADER)
        header.pack(fill="x")
        self.caption = tk.StringVar(value="No document")
        ttk.Label(header, textvariable=self.caption, style="Title.TLabel", width=1).pack(
            side="left", fill="x", expand=True)
        self.button(header, "Open PDF…", self.open_dialog, side="right")
        bar = ttk.Frame(root, padding=TOOLBAR)
        bar.pack(fill="x")
        self.previous = self.button(bar, "‹", lambda: self.go(self.number - 1))
        self.following = self.button(bar, "›", lambda: self.go(self.number + 1))
        self.page = ttk.Entry(bar, width=5)
        self.page.pack(side="left", padx=(8, 3))
        self.controls.append(self.page)
        self.page.bind("<Return>", self.jump)
        self.page_total = ttk.Label(bar, text="/ —")
        self.page_total.pack(side="left", padx=(0, 12))
        self.button(bar, "−", lambda: self.zoom(-250))
        self.button(bar, "+", lambda: self.zoom(250))
        self.button(bar, "Find next", self.search, side="right")
        self.query = ttk.Entry(bar, width=15)
        self.query.pack(side="right", padx=5)
        self.controls.append(self.query)
        self.query.bind("<Return>", self.search)

        content = ttk.Frame(root)
        content.pack(fill="both", expand=True, padx=EDGE)
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(content, bg=CANVAS, highlightthickness=0)
        self.skin.paint(self.canvas,bg="surface")
        self.skin.refreshers.append(self.paint)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        for orient, row, column, method, sticky in [
            ("vertical", 0, 1, self.canvas.yview, "ns"),
            ("horizontal", 1, 0, self.canvas.xview, "ew"),
        ]:
            scrollbar = ttk.Scrollbar(content, orient=orient, command=method)
            scrollbar.grid(row=row, column=column, sticky=sticky)
            self.canvas.configure(**{("y" if orient == "vertical" else "x") + "scrollcommand": scrollbar.set})
        self.canvas.bind("<Button-4>", lambda _: self.canvas.yview_scroll(-3, "units"))
        self.canvas.bind("<Button-5>", lambda _: self.canvas.yview_scroll(3, "units"))
        self.canvas.bind("<Configure>", lambda _: self.paint())
        self.status = tk.StringVar(value="Open a local PDF to get started.")
        ttk.Label(root, textvariable=self.status, style="Muted.TLabel").pack(anchor="w", padx=EDGE, pady=compact(10))
        root.bind("<Control-o>", lambda _: self.open_dialog())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.menu = AppMenu(root, OPEN=self.open_dialog, PREVIOUS=lambda: self.go(self.number - 1),
                            NEXT=lambda: self.go(self.number + 1), ZOOM_IN=lambda: self.zoom(250),
                            ZOOM_OUT=lambda: self.zoom(-250))
        self.paint()
        self.refresh_controls()

    def button(self, parent, text, callback, side="left"):
        width = 3 if text in ("‹", "›", "−", "+") else len(text) + 2
        widget = ttk.Button(parent, text=text, command=callback, width=width)
        widget.pack(side=side, padx=(0, 4))
        if text != "Open PDF…":
            self.controls.append(widget)
        return widget

    def refresh_controls(self):
        ready = self.path and not self.busy
        self.menu.update(OPEN=not self.busy, PREVIOUS=ready and self.number > 1,
                         NEXT=ready and self.number < self.total,
                         ZOOM_IN=ready and self.size < 2000, ZOOM_OUT=ready and self.size > 500)
        for widget in self.controls:
            widget.configure(state="normal" if self.path and not self.busy else "disabled")
        if self.path and not self.busy:
            self.previous.configure(state="normal" if self.number > 1 else "disabled")
            self.following.configure(state="normal" if self.number < self.total else "disabled")

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def process(self, operation, complete):
        self.busy = True
        self.refresh_controls()
        future = self.pool.submit(operation)

        def poll():
            if not future.done():
                self.root.after(40, poll)
                return
            self.busy = False
            try:
                complete(future.result())
            except (OSError, subprocess.SubprocessError, ValueError, tk.TclError) as error:
                detail = str(error) if isinstance(error, ValueError) else "The PDF could not be processed."
                self.status.set(detail)
            self.refresh_controls()

        self.root.after(40, poll)

    def open_dialog(self):
        if self.busy:
            return
        filename = filedialog.askopenfilename(parent=self.root, filetypes=[("PDF documents", "*.pdf *.PDF")])
        if filename:
            self.open_path(filename)

    def open_path(self, filename):
        if not all(shutil.which(tool) for tool in ("pdfinfo", "pdftoppm", "pdftotext")):
            self.status.set("To enable PDFs, run: sudo apt install poppler-utils")
            return
        path = Path(filename).absolute()
        if not path.is_file():
            self.status.set("Could not open this file.")
            return

        def load():
            return page_count(path), render(path, 1, 1000)

        def finish(result):
            total, pixels = result
            self.show(pixels, 1)
            self.path, self.total, self.size = path, total, 1000
            self.caption.set(" ".join(path.name.splitlines()))
            self.matches, self.last_query = [], ""
            self.page_total.configure(text=f"/ {total}")
            self.status.set(path.name)

        self.status.set("Opening PDF…")
        self.process(load, finish)

    def paint(self):
        self.canvas.delete("all")
        viewport = self.canvas.winfo_width()
        if self.picture:
            width = max(viewport, self.picture.width() + 32)
            self.canvas.create_image(width // 2, 16, anchor="n", image=self.picture)
            self.canvas.configure(scrollregion=(0, 0, width, self.picture.height() + 32))
        else:
            self.canvas.create_text(viewport // 2, self.canvas.winfo_height() // 2,
                                    text="Open a PDF", fill=self.skin.colors.muted, font=("DejaVu Sans", compact(17)))

    def show(self, data, page):
        self.picture = tk.PhotoImage(data=data, format="PPM")
        self.number = page
        self.page.configure(state="normal")
        self.page.delete(0, "end")
        self.page.insert(0, str(page))
        self.paint()
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)

    def go(self, number, size=None, message=None):
        if self.busy or not 1 <= number <= self.total:
            return
        size = self.size if size is None else size
        path = self.path

        def finish(data):
            self.show(data, number)
            self.size = size
            self.status.set(message or path.name)

        self.status.set(f"Rendering page {number}…")
        self.process(lambda: render(path, number, size), finish)

    def jump(self, _event):
        value = self.page.get().strip()
        if not value.isdecimal() or len(value) > 9 or not 1 <= int(value) <= self.total:
            self.status.set(f"Enter a page number from 1 to {self.total}.")
            return
        self.go(int(value))

    def zoom(self, increment):
        size = max(500, min(2000, self.size + increment))
        if size != self.size:
            self.go(self.number, size)

    def search(self, _event=None):
        query = self.query.get().strip().casefold()
        if self.busy or not self.path or not query:
            return
        if query == self.last_query:
            if self.matches:
                page = next((page for page in self.matches if page > self.number), self.matches[0])
                self.go(page, message=f"{len(self.matches)} matching pages")
            return

        def finish(matches):
            self.last_query, self.matches = query, matches
            if matches:
                self.go(next((page for page in matches if page >= self.number), matches[0]),
                        message=f"{len(matches)} matching pages")
            else:
                self.status.set("No matching text in this PDF.")

        path, total = self.path, self.total
        self.status.set("Searching PDF…")
        self.process(lambda: matching_pages(path, total, query), finish)


if __name__ == "__main__":
    window = setup("MayOS PDF Reader", "940x690", (720, 380))
    reader = Reader(window)
    if len(sys.argv) == 2:
        reader.open_path(sys.argv[1])
    window.mainloop()
