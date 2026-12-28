#!/usr/bin/python3
"""MayOS screenshot annotation and image editing."""
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

from mayos_ui import CANVAS, ACCENT, BODY_FONT, EDGE, HEADER, TOOLBAR, AppMenu, compact, setup

MAX_PIXELS = 8_000_000
MAX_SIDE = 8192
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


class Paint:
    def __init__(self, root):
        self.root = root
        self.skin = root.mayos_classic_controls
        self.image = Image.new("RGBA", (960, 540), "white")
        self.previous = None
        self.path = None
        self.dirty = False
        self.color = "#265ad3"
        self.tool = tk.StringVar(value="Brush")
        self.status = tk.StringVar()
        self.selection = None
        self.origin = None
        self.last = None
        self.offset = (0, 0)
        self.scale = 1
        self.redraw_pending = False

        head = ttk.Frame(root, padding=HEADER)
        head.pack(fill="x")
        self.caption = tk.StringVar(value="Untitled")
        ttk.Label(head, textvariable=self.caption, style="Title.TLabel", width=1).pack(
            side="left", fill="x", expand=True)
        ttk.Button(head, text="Save as…", command=self.save_dialog).pack(side="right")
        ttk.Button(head, text="Open…", command=self.open_dialog).pack(side="right", padx=6)
        bar = ttk.Frame(root, padding=TOOLBAR)
        bar.pack(fill="x")
        for name in ("Brush", "Text", "Crop"):
            ttk.Radiobutton(bar, text=name, value=name, variable=self.tool,
                            command=self.change_tool).pack(side="left", padx=(0, 7))
        self.swatch = tk.Button(bar, text="Color", command=self.choose_color,
                                bg=self.color, fg="white", font=BODY_FONT, relief="raised",borderwidth=2, padx=8)
        self.swatch.pack(side="left", padx=6)
        ttk.Button(bar, text="Resize…", command=self.resize_dialog).pack(side="right")
        self.crop_button = ttk.Button(bar, text="Apply crop", command=self.crop)
        self.crop_button.pack(side="right", padx=4)
        self.undo_button = ttk.Button(bar, text="Undo", command=self.undo)
        self.undo_button.pack(side="right", padx=4)

        self.canvas = tk.Canvas(root, bg=CANVAS, highlightthickness=0, cursor="crosshair")
        self.skin.paint(self.canvas,bg="surface")
        self.skin.refreshers.append(self.queue_redraw)
        self.canvas.pack(fill="both", expand=True, padx=EDGE)
        self.canvas.bind("<Configure>", self.queue_redraw)
        self.canvas.bind("<Button-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        ttk.Label(root, textvariable=self.status, style="Muted.TLabel").pack(anchor="w", padx=EDGE, pady=compact(10))
        root.bind("<Control-o>", lambda _: self.open_dialog())
        root.bind("<Control-s>", lambda _: self.save_dialog())
        root.bind("<Control-z>", lambda _: self.undo())
        root.bind("<Escape>", lambda _: self.change_tool())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.menu = AppMenu(root, OPEN=self.open_dialog, SAVE_AS=self.save_dialog,
                            UNDO=self.undo, RESIZE=self.resize_dialog, COLOR=self.choose_color)
        self.update_status()

    def update_status(self, message=None):
        name = self.path.name if self.path else "Untitled"
        width, height = self.image.size
        self.caption.set(" ".join(name.splitlines()) + (" •" if self.dirty else ""))
        self.status.set(message or f"{name}{' • Unsaved' if self.dirty else ''}    {width} × {height} px")
        self.undo_button.configure(state="normal" if self.previous else "disabled")
        self.menu.update(UNDO=self.previous is not None)
        self.crop_button.configure(state="normal" if self.selection else "disabled")

    def queue_redraw(self, _event=None):
        if not self.redraw_pending:
            self.redraw_pending = True
            self.root.after(24, self.redraw)

    def redraw(self):
        self.redraw_pending = False
        width, height = self.image.size
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.scale = min(1, max(1, cw - 24) / width, max(1, ch - 24) / height)
        size = (max(1, round(width * self.scale)), max(1, round(height * self.scale)))
        self.offset = ((cw - size[0]) // 2, (ch - size[1]) // 2)
        self.tk_image = ImageTk.PhotoImage(self.image.resize(size, Image.Resampling.BILINEAR))
        self.canvas.delete("all")
        self.canvas.create_image(*self.offset, image=self.tk_image, anchor="nw")
        if self.selection:
            left, top, right, bottom = self.selection
            x, y = self.offset
            self.canvas.create_rectangle(x + left * self.scale, y + top * self.scale,
                                         x + right * self.scale, y + bottom * self.scale,
                                         outline=self.skin.colors.accent, width=2, dash=(5, 3))

    def coordinate(self, event, *, clamp=False):
        x, y = self.offset
        point = int((event.x - x) // self.scale), int((event.y - y) // self.scale)
        width, height = self.image.size
        if clamp:
            return min(width - 1, max(0, point[0])), min(height - 1, max(0, point[1]))
        if 0 <= point[0] < width and 0 <= point[1] < height:
            return point
        return None

    def change_tool(self):
        self.selection = self.origin = self.last = None
        self.queue_redraw()
        self.update_status("Drag across the image to select a crop." if self.tool.get() == "Crop" else None)

    def choose_color(self):
        _, value = colorchooser.askcolor(initialcolor=self.color, parent=self.root)
        if value:
            self.color = value
            self.swatch.configure(bg=value, fg=self.contrast(value))

    @staticmethod
    def contrast(color):
        rgb = [int(color[offset:offset + 2], 16) for offset in (1, 3, 5)]
        return "black" if sum(channel * weight for channel, weight in zip(rgb, (.299, .587, .114))) > 145 else "white"

    def checkpoint(self, *, inplace=False):
        self.previous = self.image.copy() if inplace else self.image
        self.dirty = True

    def undo(self):
        if self.previous is not None:
            self.image, self.previous = self.previous, None
            self.dirty = True
            self.change_tool()

    def brush(self, start, end):
        draw = ImageDraw.Draw(self.image)
        draw.line((start, end), fill=self.color, width=5)
        x, y = end
        draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=self.color)
        self.queue_redraw()

    def press(self, event):
        point = self.coordinate(event)
        if point is None:
            return
        if self.tool.get() == "Brush":
            self.checkpoint(inplace=True)
            self.brush(point, point)
            self.last = point
        elif self.tool.get() == "Crop":
            self.origin = point
            self.selection = None
            self.queue_redraw()
        else:
            text = simpledialog.askstring("Text annotation", "Text to add", parent=self.root)
            if text:
                self.annotate(point, text)

    def drag(self, event):
        if self.last is not None:
            point = self.coordinate(event, clamp=True)
            self.brush(self.last, point)
            self.last = point
        elif self.origin is not None:
            x, y = self.coordinate(event, clamp=True)
            x0, y0 = self.origin
            self.selection = min(x, x0), min(y, y0), max(x, x0) + 1, max(y, y0) + 1
            self.queue_redraw()

    def release(self, event):
        self.drag(event)
        self.origin = self.last = None
        self.update_status()

    def annotate(self, position, text):
        self.checkpoint(inplace=True)
        source = ImageFont.truetype(FONT, 26)
        ImageDraw.Draw(self.image).text(position, text[:500], fill=self.color, font=source)
        self.queue_redraw()
        self.update_status()

    def crop(self):
        if self.selection:
            self.checkpoint()
            self.image = self.image.crop(self.selection)
            self.change_tool()

    def resize(self, width, height):
        verify_size(width, height)
        if (width, height) != self.image.size:
            resized = self.image.resize((width, height), Image.Resampling.LANCZOS)
            self.checkpoint()
            self.image = resized
            self.change_tool()

    def resize_dialog(self):
        current = f"{self.image.width} × {self.image.height}"
        value = simpledialog.askstring("Resize image", "Width × height in pixels",
                                       initialvalue=current, parent=self.root)
        if value:
            try:
                width, height = (int(part.strip()) for part in value.lower().replace("x", "×").split("×"))
                self.resize(width, height)
            except ValueError:
                self.update_status("Use width × height within 8192 px per side and 8 megapixels.")

    def open_path(self, path):
        try:
            with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as source:
                verify_size(*source.size)
                converted = ImageOps.exif_transpose(source).convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError):
            self.update_status("Could not open this PNG, JPEG or WebP image.")
            return False
        self.image, self.path, self.previous = converted, Path(path), None
        self.dirty = False
        self.change_tool()
        return True

    def open_dialog(self):
        if not self.may_discard():
            return
        path = filedialog.askopenfilename(parent=self.root, filetypes=[
            ("Images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*")])
        if path:
            self.open_path(path)

    def save_path(self, path):
        path = Path(path)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".mayos-paint-", delete=False) as stream:
                temporary = Path(stream.name)
                self.image.save(stream, format="PNG")
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(path)
        except OSError:
            self.update_status("Could not save the PNG to this location.")
            return False
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self.path, self.dirty = path, False
        self.update_status()
        return True

    def save_dialog(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".png",
                                          initialfile=f"{self.path.stem if self.path else 'Untitled'}.png",
                                          filetypes=[("PNG image", "*.png")])
        return self.save_path(path) if path else False

    def may_discard(self):
        if not self.dirty:
            return True
        save = messagebox.askyesnocancel("Unsaved image", "Save changes to the current image?", parent=self.root)
        return save is False or (save is True and self.save_dialog())

    def close(self):
        if self.may_discard():
            self.root.destroy()


def verify_size(width, height):
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE and width * height <= MAX_PIXELS):
        raise ValueError("Image dimensions exceed MayOS Paint limits.")


if __name__ == "__main__":
    window = setup("MayOS Paint", "960x650", (700, 420), icon_name="Paint")
    paint = Paint(window)
    if len(sys.argv) == 2:
        paint.open_path(sys.argv[1])
    window.mainloop()
