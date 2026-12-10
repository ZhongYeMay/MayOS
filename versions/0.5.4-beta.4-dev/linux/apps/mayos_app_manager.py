#!/usr/bin/python3
"""MayOS Application Manager for the installed Linux64 desktop."""
import json
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from mayos_packages import PACKAGES, installed_version
from mayos_ui import ACCENT, BORDER, INK, SURFACE, setup

PYTHON = "/usr/bin/python3"
HELPER = "/usr/lib/mayos/apps/mayos_packages.py"


def format_bytes(size):
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KiB" if size else "0 B"
    return f"{size / (1024 * 1024):.1f} MiB"


class AppManager:
    def __init__(self, root):
        self.root = root
        self.events = queue.SimpleQueue()
        self.process = None
        self.result = None
        self.action = None
        self.buttons = {}
        self.states = {}
        page = ttk.Frame(root, padding=24)
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="Application Manager", style="Title.TLabel").pack(anchor="w")
        style = ttk.Style(root)
        style.configure("Package.TFrame", background=SURFACE, borderwidth=1, relief="solid")
        style.configure("Package.TLabel", background=SURFACE, foreground=INK,
                        font=("DejaVu Sans", 13, "bold"))
        style.configure("PackageInfo.TLabel", background=SURFACE)
        style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=SURFACE,
                        bordercolor=BORDER, lightcolor=ACCENT, darkcolor=ACCENT)
        for package, (title, description) in PACKAGES.items():
            row = ttk.Frame(page, padding=(14, 10), style="Package.TFrame")
            row.pack(fill="x", pady=(12, 0))
            ttk.Label(row, text=title, style="Package.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
            ttk.Label(row, text=description, style="PackageInfo.TLabel").grid(row=1, column=0, columnspan=3, sticky="w")
            self.states[package] = ttk.Label(row, style="PackageInfo.TLabel")
            self.states[package].grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
            row.columnconfigure(0, weight=1)
            self.buttons[package] = []
            for col, (action, label) in enumerate(
                    (("install", "Install"), ("update", "Check update"), ("remove", "Remove"))):
                button = ttk.Button(row, text=label, command=lambda p=package, a=action: self.start(p, a))
                button.grid(row=3, column=col, sticky="e", padx=(4, 0), pady=(4, 0))
                button.configure(width=12)
                self.buttons[package].append((action, button))

        self.progress = ttk.Progressbar(page, mode="determinate")
        self.progress.pack(fill="x", pady=(18, 7))
        self.status = ttk.Label(page, text="Select an application to manage.", style="Muted.TLabel", wraplength=560)
        self.status.pack(anchor="w")
        page.bind("<Configure>", lambda event: self.status.configure(wraplength=max(120, event.width - 48)))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def refresh(self):
        for package, label in self.states.items():
            version = installed_version(package)
            label.configure(text=f"Installed · {version}" if version else "Available to install")
            for action, button in self.buttons[package]:
                enabled = not self.process and (bool(version) if action != "install" else not version)
                button.configure(state="normal" if enabled else "disabled")

    def start(self, package, action):
        if self.process:
            return
        password = simpledialog.askstring("Administrator authorization", "Enter your MayOS login password",
                                          show="•", parent=self.root)
        if password is None:
            return
        try:
            # Non-interactive sudo consumes this line only when authenticating.
            # -k with a command ignores any cached authentication timestamp.
            self.process = subprocess.Popen(
                ["/usr/bin/sudo", "-k", "-S", "-p", "", PYTHON, "-I", HELPER, package, action],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace",
            )
            self.process.stdin.write(password + "\n")
            self.process.stdin.flush()
        except OSError:
            if self.process:
                self.process.stdin.close()
                self.process.wait()
                self.process = None
            self.status.configure(text="Administrator authorization could not start.")
            self.refresh()
            return
        self.action = action
        self.result = None
        self.status.configure(text="Authorizing…")
        self.set_progress(None)
        self.refresh()
        threading.Thread(target=self.read_events, args=(self.process,), daemon=True).start()
        self.root.after(60, self.poll)

    def read_events(self, process):
        with process.stdout:
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    self.events.put(event)
        self.events.put({"event": "exit", "code": process.wait()})

    def set_progress(self, value):
        self.progress.stop()
        if value is None:
            self.progress.configure(mode="indeterminate")
            self.progress.start(30)
        else:
            self.progress.configure(mode="determinate", value=value)

    def poll(self):
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                self.root.after(60, self.poll)
                return
            kind = event.get("event")
            if kind == "progress":
                self.status.configure(text=event["stage"] + "…")
                self.set_progress(event["percent"])
            elif kind == "plan":
                self.confirm(event)
            elif kind in ("done", "error"):
                self.result = event["message"]
            elif kind == "exit":
                self.set_progress(100 if event["code"] == 0 and self.result != "Cancelled." else 0)
                self.status.configure(text=self.result or "Authorization failed. Check your password and try again.")
                self.process.stdin.close()
                self.process = None
                self.refresh()
                return

    def confirm(self, plan):
        self.set_progress(0)
        if self.action == "remove":
            detail = f"Remove version {plan['current']} from this system slot?"
        else:
            before = f"Current version  {plan['current']}\n" if plan["current"] else ""
            detail = f"{before}Version to install  {plan['candidate']}\nEstimated download  {format_bytes(plan['bytes'])}"
        self.status.configure(text="Review the package changes.")
        confirmed = messagebox.askokcancel("Confirm package change", detail, parent=self.root)
        try:
            decision = "apply" if confirmed else "cancel"
            self.process.stdin.write(f"{decision} {plan['token']}\n")
            self.process.stdin.flush()
        except OSError:
            pass

    def close(self):
        if self.process:
            self.status.configure(text="Wait for the package operation to finish before closing.")
        else:
            self.root.destroy()


if __name__ == "__main__":
    window = setup("MayOS Application Manager", "660x510", (540, 460), icon_name="Apps")
    AppManager(window)
    window.mainloop()
