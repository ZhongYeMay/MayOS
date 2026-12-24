#!/usr/bin/python3
"""Lightweight Linux64 player for local media, using Debian's optional mpv."""
from pathlib import Path
import shutil
import sys
import tkinter as tk
from tkinter import filedialog, ttk

from mayos_media import FORMATS, SUBTITLES, Playback, local_file, timestamp
from mayos_ui import CANVAS, ACCENT, INK, MUTED, SURFACE, BODY_FONT, EDGE, HEADER, AppMenu, compact, setup


class Player:
    def __init__(self, root, *, silent=False):
        self.root, self.silent = root, silent
        self.playback = None
        self.dragging = self.paused = self.eof = self.video = False
        self.time = self.duration = 0
        self.loaded = False
        self.subtitle_id = None
        self.sub_visible = True
        self.status = tk.StringVar(value="Open a local MP3, FLAC or MP4 file.")
        self.elapsed = tk.StringVar(value="00:00 / 00:00")

        ttk.Style(root).configure("Player.Horizontal.TScale", background=ACCENT,
                                  troughcolor=SURFACE, bordercolor=SURFACE,
                                  lightcolor=ACCENT, darkcolor=ACCENT,
                                  sliderlength=compact(18), gripcount=0)
        header = ttk.Frame(root, padding=HEADER)
        header.pack(fill="x")
        self.caption = tk.StringVar(value="Local media")
        ttk.Label(header, textvariable=self.caption, style="Title.TLabel", width=1).pack(
            side="left", fill="x", expand=True)
        ttk.Button(header, text="Open file…", command=self.open_dialog).pack(side="right")
        demo = Path.home() / "Videos" / "Bad Apple!!.mp4"
        if demo.is_file():
            ttk.Button(header, text="Local demo", command=lambda: self.open_path(demo)).pack(
                side="right", padx=8)

        self.canvas = tk.Canvas(root, background=CANVAS, highlightthickness=0,
                                width=200, height=100)
        self.canvas.pack(fill="both", expand=True, padx=EDGE)
        self.canvas.bind("<Configure>", self.paint)
        self.canvas.bind("<Button-1>", self.toggle)
        self.title = "Choose a file"
        self.hint = "MP3   /   FLAC   /   MP4"

        timeline = ttk.Frame(root, padding=(EDGE, compact(10), EDGE, compact(6)))
        timeline.pack(fill="x")
        ttk.Label(timeline, textvariable=self.elapsed, style="Muted.TLabel").pack(side="right", padx=(12, 0))
        self.progress = ttk.Scale(timeline, from_=0, to=1, style="Player.Horizontal.TScale")
        self.progress.pack(fill="x", expand=True)
        self.progress.bind("<Button-1>", self.drag)
        self.progress.bind("<B1-Motion>", self.drag)
        self.progress.bind("<ButtonRelease-1>", self.release)
        bar = ttk.Frame(root, padding=(EDGE, 0, EDGE, 0))
        bar.pack(fill="x")
        self.controls = []
        # Leave room for the volume label even at the 640px minimum width.
        ttk.Style(root).configure("Transport.TButton", padding=(7, 5))

        def button(label, cmd, width=None):
            widget = ttk.Button(bar, text=label, command=cmd, style="Transport.TButton",
                                width=width or len(label)+1)
            widget.pack(side="left", padx=(0, 5))
            self.controls.append(widget)
            return widget

        self.play = button("Play", self.toggle, 7)
        button("−10 s", lambda: self.seek(self.time - 10))
        button("+10 s", lambda: self.seek(self.time + 10))
        self.subtitles = button("Subtitles…", self.subtitle_dialog)
        self.captions = button("CC off", self.toggle_subtitles, 7)
        self.volume = ttk.Scale(bar, from_=0, to=100, value=80, length=compact(104),
                                style="Player.Horizontal.TScale", command=self.set_volume)
        self.volume.pack(side="right")
        self.volume_label = ttk.Label(bar, text="Volume", style="Muted.TLabel")
        self.volume_label.pack(side="right", padx=(0, 6))
        ttk.Label(root, textvariable=self.status, style="Muted.TLabel", width=1).pack(
            anchor="w", fill="x", padx=EDGE, pady=compact(10))

        root.bind("<Control-o>", lambda _: self.open_dialog())
        # Avoid a second Tk class action when a transport control retains focus.
        for widget in (root, *self.controls, self.progress, self.volume):
            widget.bind("<space>", self.toggle)
        root.bind("<Left>", lambda _: self.seek(self.time - 10))
        root.bind("<Right>", lambda _: self.seek(self.time + 10))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.menu = AppMenu(root, OPEN=self.open_dialog, PLAY_PAUSE=self.toggle,
                            BACK_10=lambda: self.seek(self.time - 10),
                            FORWARD_10=lambda: self.seek(self.time + 10), SUBTITLES=self.subtitle_dialog)
        self.refresh()
        if not shutil.which("mpv"):
            self.missing_backend()

    def paint(self, _=None):
        self.canvas.delete("all")
        if not self.title:
            return
        x, y = self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2
        self.canvas.create_oval(x-28, y-64, x+28, y-8, fill=SURFACE, outline=ACCENT, width=2)
        if self.loaded and not self.paused and not self.eof:
            for dx in (-8, 4):
                self.canvas.create_rectangle(x+dx, y-46, x+dx+5, y-26, fill=ACCENT, outline="")
        else:
            self.canvas.create_polygon(x-6, y-48, x-6, y-24, x+12, y-36, fill=ACCENT)
        self.canvas.create_text(x, y+20, text=self.title, fill=INK, font=("DejaVu Sans", compact(15), "bold"))
        self.canvas.create_text(x, y+50, text=self.hint, fill=MUTED, font=BODY_FONT)

    def refresh(self):
        seekable = self.loaded and self.duration
        self.menu.update(PLAY_PAUSE=self.loaded, BACK_10=seekable, FORWARD_10=seekable,
                         SUBTITLES=self.loaded and self.video)
        for widget in self.controls:
            widget.configure(state="normal" if self.loaded else "disabled")
        self.progress.configure(state="normal" if self.loaded and self.duration else "disabled")
        self.subtitles.configure(state="normal" if self.loaded and self.video else "disabled")
        self.captions.configure(state="normal" if self.loaded and self.subtitle_id else "disabled",
                                text="CC on" if self.subtitle_id and self.sub_visible else "CC off")
        self.play.configure(text="Replay" if self.eof else "Play" if self.paused or not self.loaded else "Pause")

    def open_dialog(self):
        filename = filedialog.askopenfilename(
            parent=self.root, filetypes=[("Local media", "*.mp3 *.MP3 *.flac *.FLAC *.mp4 *.MP4"),
                                         ("All files", "*")])
        if filename:
            self.open_path(filename)

    def missing_backend(self):
        self.title, self.hint = "Playback needs mpv", "Install once to play local audio and video."
        self.status.set("In the Ctrl+Alt+F2 console: sudo mayos-install-player")
        self.paint()

    def open_path(self, filename):
        try:
            path = local_file(filename, FORMATS)
        except (OSError, ValueError) as error:
            self.status.set(str(error))
            return
        if not shutil.which("mpv"):
            self.missing_backend()
            return
        self.stop()
        self.root.update_idletasks()
        self.caption.set(" ".join(path.name.splitlines()))
        self.status.set("Opening…")
        self.title, self.hint = path.name[:46], "Loading…"
        self.paint()
        try:
            self.playback = Playback(path, self.canvas.winfo_id(), silent=self.silent)
            self.set_volume(self.volume.get())
        except OSError:
            self.failed()

    def stop(self):
        if self.playback:
            self.playback.close()
            self.playback = None
        self.dragging = self.paused = self.eof = self.loaded = self.video = False
        self.subtitle_id = None
        self.sub_visible = True
        self.time = self.duration = 0
        self.progress.configure(to=1)
        self.progress.set(0)
        self.caption.set("Local media")
        self.elapsed.set("00:00 / 00:00")
        self.refresh()

    def failed(self):
        self.stop()
        self.title, self.hint = "Playback unavailable", "Try another local file."
        self.status.set("Check the media file, mpv and the audio or video output.")
        self.paint()

    def control(self, action, *args):
        if self.playback:
            try:
                action(*args)
            except OSError:
                self.failed()

    def set_volume(self, value):
        if self.playback:
            self.control(self.playback.send, "set_property", "volume", float(value))

    def toggle(self, _=None):
        if self.loaded:
            if self.eof:
                self.seek(0)
                if self.playback:
                    self.control(self.playback.send, "set_property", "pause", False)
            else:
                self.control(self.playback.send, "cycle", "pause")
        return "break"

    def seek(self, seconds):
        if self.loaded and self.duration:
            self.control(self.playback.seek, min(seconds, self.duration))
        return "break"

    def drag(self, event):
        if self.loaded and self.duration:
            self.dragging = True
            where = max(0, min(1, event.x / max(1, self.progress.winfo_width())))
            self.progress.set(where * self.duration)
            self.update_time()
        return "break"

    def release(self, event):
        if self.dragging:
            self.drag(event)
            self.dragging = False
            self.seek(self.progress.get())
        return "break"

    def update_time(self):
        position = self.progress.get() if self.dragging else self.time
        self.elapsed.set(f"{timestamp(position)} / {timestamp(self.duration)}")
        if not self.dragging:
            self.progress.set(position)

    def subtitle_dialog(self):
        filename = filedialog.askopenfilename(
            parent=self.root, filetypes=[("Subtitles", " ".join("*" + ext for ext in SUBTITLES)),
                                         ("All files", "*")])
        if filename:
            self.add_subtitle(filename)

    def add_subtitle(self, filename):
        if self.loaded:
            try:
                self.control(self.playback.subtitle, filename)
            except ValueError as error:
                self.status.set(str(error))

    def toggle_subtitles(self):
        if self.loaded and self.subtitle_id:
            self.control(self.playback.send, "cycle", "sub-visibility")

    def event(self, message):
        if message.get("request_id") == 1:
            self.status.set("Subtitle added." if message.get("error") == "success"
                            else "Could not load subtitles.")
        event = message.get("event")
        if event == "file-loaded":
            self.loaded = True
            self.status.set(self.playback.path.name)
            self.hint = "Space to play / pause   ·   ← / → to seek"
        elif event == "end-file" and message.get("reason") == "error":
            self.failed()
            return
        elif event == "property-change":
            name, value = message["name"], message.get("data")
            if name == "time-pos":
                if value is not None:
                    self.time = value
                    self.update_time()
                return
            if name == "duration":
                self.duration = value or 0
                self.progress.configure(to=self.duration or 1)
                self.update_time()
            elif name == "pause":
                self.paused = bool(value)
            elif name == "eof-reached":
                self.eof = bool(value)
            elif name == "sid":
                self.subtitle_id = value if isinstance(value, int) else None
            elif name == "sub-visibility":
                self.sub_visible = bool(value)
            elif name == "video-params" and value:
                self.video = True
                self.title = ""
            else:
                return
        else:
            return
        self.refresh()
        self.paint()

    def poll(self):
        if not self.playback:
            return
        try:
            for message in self.playback.events():
                self.event(message)
                if not self.playback:
                    break
        except (OSError, ValueError):
            self.failed()

    def close(self):
        self.stop()
        self.root.destroy()


def main():
    root = setup("MayOS Media Player", "930x610", (640, 365), icon_name="Player")
    player = Player(root)
    if len(sys.argv) > 1:
        player.open_path(sys.argv[1])

    def tick():
        player.poll()
        root.after(65, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
