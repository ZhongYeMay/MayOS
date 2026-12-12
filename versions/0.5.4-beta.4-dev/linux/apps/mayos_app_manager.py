#!/usr/bin/python3
"""MayOS Application Manager for the installed Linux64 desktop."""
import json
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from mayos_packages import PACKAGES, SYSTEM_COMPONENTS, installed_version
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
        self.versions = {}
        page = ttk.Frame(root, padding=16)
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="Application Manager", style="Title.TLabel").pack(anchor="w")
        self.search = tk.StringVar()
        search = ttk.Entry(page, textvariable=self.search)
        search.pack(fill="x", pady=(6, 8))
        search.configure(takefocus=True)
        ttk.Label(page, text="Search applications", style="Muted.TLabel").pack(anchor="w", before=search)
        self.search.trace_add("write", lambda *_: self.show_catalog())
        listing = ttk.Frame(page)
        listing.pack(fill="both", expand=True)
        style = ttk.Style(root)
        style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                        foreground=INK, rowheight=23, bordercolor=BORDER)
        style.map("Treeview", background=[("selected", "#344155")], foreground=[("selected", INK)])
        self.catalog = ttk.Treeview(listing, columns=("status",), show="tree headings", selectmode="browse")
        self.catalog.heading("#0", text="Application", anchor="w")
        self.catalog.heading("status", text="Installed version", anchor="w")
        self.catalog.column("#0", width=245, minwidth=165)
        self.catalog.column("status", width=190, minwidth=120)
        scroll = ttk.Scrollbar(listing, command=self.catalog.yview)
        self.catalog.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.catalog.pack(side="left", fill="both", expand=True)
        self.catalog.bind("<<TreeviewSelect>>", lambda _: self.select())
        self.detail = ttk.Label(page, style="Muted.TLabel")
        self.detail.pack(anchor="w", pady=(7, 3))
        controls = ttk.Frame(page)
        controls.pack(fill="x")
        self.buttons = {}
        for action, label in (("install", "Install"), ("remove", "Uninstall"),
                              ("check", "Check update"), ("update", "Update")):
            button = ttk.Button(controls, text=label, command=lambda key=action: self.start_selected(key))
            button.pack(side="left", padx=(0, 5))
            self.buttons[action] = button
        style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=SURFACE,
                        bordercolor=BORDER, lightcolor=ACCENT, darkcolor=ACCENT)
        self.progress = ttk.Progressbar(page, mode="determinate")
        self.progress.pack(fill="x", pady=(10, 5))
        self.status = ttk.Label(page, text="Select an application to manage.", style="Muted.TLabel", wraplength=520)
        self.status.pack(anchor="w")
        page.bind("<Configure>", lambda event: self.status.configure(wraplength=max(120, event.width - 32)))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def refresh(self):
        self.versions = {package: installed_version(package) for package in PACKAGES}
        self.show_catalog()

    def show_catalog(self):
        previous = self.catalog.selection()
        query = self.search.get().strip().casefold()
        self.catalog.delete(*self.catalog.get_children())
        for package, (title, description) in PACKAGES.items():
            if query in f"{title} {description} {package}".casefold():
                self.catalog.insert("", "end", iid=package, text=title, values=(self.versions[package] or "Available",))
        if previous and self.catalog.exists(previous[0]):
            self.catalog.selection_set(previous[0])
        items = self.catalog.get_children()
        if items and not self.catalog.selection():
            self.catalog.selection_set(items[0])
        self.select()

    def select(self):
        selected = self.catalog.selection()
        package = selected[0] if selected else ""
        version = self.versions.get(package)
        self.detail.configure(text=PACKAGES[package][1] if package else "No matching applications.")
        for action, button in self.buttons.items():
            enabled = package and not self.process and (not version if action == "install" else version)
            if action == "update" and package in SYSTEM_COMPONENTS:
                enabled = False
            button.configure(state="normal" if enabled else "disabled")

    def start_selected(self, action):
        selected = self.catalog.selection()
        if selected:
            self.start(selected[0], action)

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
        self.package = package
        self.result = None
        self.status.configure(text="Authorizing…")
        self.set_progress(None)
        self.select()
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
            if self.package == "mayos-app-manager":
                detail += "\n\nTo restore it later, run sudo mayos-apps restore manager in a Linux console."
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
    window = setup("MayOS Application Manager", "580x435", (530, 405), icon_name="Apps")
    AppManager(window)
    window.mainloop()
