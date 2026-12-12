#!/usr/bin/python3
"""MayOS editor for local plain-text files."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

from mayos_ui import BACKGROUND, INK, SURFACE, setup

LIMIT = 2 * 1024 * 1024
ENCODINGS = {
    "UTF-8": "utf-8", "UTF-8 BOM": "utf-8-sig", "UTF-16 LE": "utf-16-le",
    "UTF-16 BE": "utf-16-be", "GB18030": "gb18030", "Big5": "big5",
    "Shift-JIS (CP932)": "cp932", "Korean (CP949)": "cp949",
    "Windows-1252": "cp1252",
}
BOMS = {"UTF-16 LE": b"\xff\xfe", "UTF-16 BE": b"\xfe\xff", "UTF-8 BOM": b"\xef\xbb\xbf"}


def read_file(path):
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("The editor opens files up to 2 MiB.")
    return data


def decode(data, choice):
    if choice == "Auto":
        choice = next((label for label, bom in BOMS.items() if data.startswith(bom)), "UTF-8")
    payload = data.removeprefix(BOMS[choice]) if choice in ("UTF-16 LE", "UTF-16 BE") else data
    content = payload.decode(ENCODINGS[choice])
    if "\x00" in content:
        raise ValueError("This file contains binary data or uses a different encoding.")
    newline = "\r\n" if "\r\n" in content else "\r" if "\r" in content else "\n"
    return content.replace("\r\n", "\n").replace("\r", "\n"), choice, newline


def atomic_write(path, data):
    path = path.resolve()
    mode = stat.S_IMODE(path.stat().st_mode) & 0o777 if path.exists() else 0o600
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".mayos-edit-", delete=False) as out:
            temporary = Path(out.name)
            os.fchmod(out.fileno(), mode)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Editor:
    def __init__(self, root, recovery_dir=None):
        self.root = root
        state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.recovery_dir = recovery_dir or state / "mayos-editor"
        self.draft = self.recovery_dir / f"{os.getpid()}-{uuid4().hex}.json"
        self.path = None
        self.digest = None
        self.newline = "\n"
        self.dirty = False
        self.pending = None
        self.encoding = tk.StringVar(value="UTF-8")
        self.query = tk.StringVar()
        self.replacement = tk.StringVar()
        self.status = tk.StringVar(value="UTF-8")
        header = ttk.Frame(root, padding=(18, 12))
        header.pack(fill="x")
        ttk.Label(header, text="Text Editor", style="Title.TLabel").pack(side="left")
        for label, action in (("Save", self.save), ("Open…", self.open_dialog), ("Recover…", self.recover)):
            ttk.Button(header, text=label, command=action).pack(side="right", padx=3)
        self.search = ttk.Frame(root, padding=(18, 0, 18, 10))
        for col, (label, var) in enumerate((("Find", self.query), ("Replace", self.replacement))):
            ttk.Label(self.search, text=label).grid(row=0, column=col * 2, padx=(4, 6))
            entry = ttk.Entry(self.search, textvariable=var, width=12)
            entry.grid(row=0, column=col * 2 + 1, sticky="ew", padx=(0, 5))
            self.search.columnconfigure(col * 2 + 1, weight=1)
            if not col:
                self.find_entry = entry
                entry.bind("<Return>", lambda _: self.find())
        ttk.Button(self.search, text="Next", command=self.find).grid(row=0, column=4, padx=3)
        ttk.Button(self.search, text="Replace all", command=self.replace_all).grid(row=0, column=5)
        body = ttk.Frame(root, padding=(18, 0))
        self.text = tk.Text(body, undo=True, wrap="word", bg=BACKGROUND, fg=INK,
                            insertbackground=INK, selectbackground="#405873",
                            highlightthickness=1, highlightbackground=SURFACE,
                            font=("monospace", 12), padx=12, pady=10)
        scrollbar = ttk.Scrollbar(body, command=self.text.yview)
        scrollbar.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.pack(fill="both", expand=True)
        self.text.bind("<<Modified>>", self.modified)
        footer = ttk.Frame(root, padding=(18, 8))
        footer.pack(side="bottom", fill="x")
        style = ttk.Style(root)
        style.configure("Encoding.TCombobox", arrowcolor=INK, padding=4)
        style.map("Encoding.TCombobox", fieldbackground=[("readonly", SURFACE)],
                  foreground=[("readonly", INK)])
        ttk.Combobox(footer, state="readonly", width=18, textvariable=self.encoding,
                     values=tuple(ENCODINGS), style="Encoding.TCombobox").pack(side="right")
        ttk.Label(footer, text="Save encoding").pack(side="right", padx=8)
        ttk.Label(footer, textvariable=self.status, style="Muted.TLabel").pack(side="left", fill="x", expand=True)
        body.pack(fill="both", expand=True)
        self.find_entry.bind("<Escape>", lambda _: self.hide_search())
        self.text.tag_configure("match", background="#426565", foreground=INK)
        for sequence, action in (("<Control-o>", self.open_dialog), ("<Control-s>", self.save),
                                 ("<Control-Shift-S>", self.save_as), ("<Control-f>", self.show_search),
                                 ("<Control-h>", self.show_search)):
            root.bind(sequence, lambda _, command=action: (command(), "break")[1])
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.footer = footer
        self.text.focus_set()

    def set_text(self, content):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.edit_reset()
        self.text.edit_modified(False)

    def value(self):
        return self.text.get("1.0", "end-1c")

    def modified(self, _event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        self.dirty = True
        self.status.set("Unsaved changes")
        if self.pending is None:
            self.pending = self.root.after(700, self.store_draft)

    def store_draft(self):
        self.pending = None
        if not self.dirty:
            return
        try:
            content = self.value()
            if len(content.encode("utf-8")) > LIMIT:
                raise ValueError
            self.recovery_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            data = dict(text=content, path=str(self.path) if self.path else None,
                        digest=self.digest, encoding=self.encoding.get(), newline=self.newline)
            atomic_write(self.draft, json.dumps(data, ensure_ascii=False).encode("utf-8"))
        except (OSError, ValueError):
            self.status.set("Unsaved changes • recovery copy unavailable")

    def may_leave(self):
        self.modified()
        if not self.dirty:
            return True
        response = messagebox.askyesnocancel("Unsaved changes", "Save this document before leaving?", parent=self.root)
        return response is False or (response is True and self.save())

    def clear_draft(self):
        if self.pending is not None:
            self.root.after_cancel(self.pending)
            self.pending = None
        try:
            self.draft.unlink(missing_ok=True)
        except OSError:
            self.status.set("Could not remove the recovery copy")

    def load(self, path, choice="Auto"):
        data = read_file(path)
        content, encoding, self.newline = decode(data, choice)
        self.clear_draft()
        self.path, self.digest = path, hashlib.sha256(data).hexdigest()
        self.encoding.set(encoding)
        self.dirty = False
        self.set_text(content)
        self.status.set(f"{path.name} • {encoding}")

    def open_path(self, path):
        try:
            self.load(path)
        except (UnicodeError, ValueError) as error:
            dialog = tk.Toplevel(self.root)
            dialog.title("Open text file")
            dialog.transient(self.root)
            dialog.grab_set()
            frame = ttk.Frame(dialog, padding=18)
            frame.pack(fill="both", expand=True)
            ttk.Label(frame, text="Choose the original encoding").pack(anchor="w")
            choice = tk.StringVar(value="GB18030")
            ttk.Combobox(frame, textvariable=choice, state="readonly", values=tuple(ENCODINGS)).pack(pady=10)
            status = ttk.Label(frame, text=str(error), wraplength=350)
            status.pack(anchor="w")

            def retry():
                try:
                    self.load(path, choice.get())
                except (OSError, UnicodeError, ValueError) as failure:
                    status.configure(text=str(failure))
                else:
                    dialog.destroy()

            ttk.Button(frame, text="Open", command=retry).pack(side="right", padx=4)
            ttk.Button(frame, text="Cancel", command=dialog.destroy).pack(side="right")
        except OSError as error:
            self.status.set(str(error))

    def open_dialog(self):
        if self.may_leave():
            path = filedialog.askopenfilename(parent=self.root)
            if path:
                self.open_path(Path(path))

    def save_as(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".txt",
                                            initialfile=self.path.name if self.path else "Untitled.txt")
        return self.save(Path(path)) if path else False

    def save(self, path=None):
        self.modified()
        path = path or self.path
        if path is None:
            return self.save_as()
        try:
            if path == self.path:
                current = hashlib.sha256(read_file(path)).hexdigest() if path.exists() else None
                if current != self.digest and not messagebox.askyesno(
                        "File changed", "The disk copy changed. Overwrite it?", parent=self.root):
                    return False
            encoding = self.encoding.get()
            data = self.value().replace("\n", self.newline).encode(ENCODINGS[encoding])
            if encoding in ("UTF-16 LE", "UTF-16 BE"):
                data = BOMS[encoding] + data
            if len(data) > LIMIT:
                raise ValueError("The edited file exceeds 2 MiB.")
            atomic_write(path, data)
        except (OSError, UnicodeError, ValueError) as error:
            self.status.set(f"Save failed: {error}")
            return False
        self.path, self.digest, self.dirty = path, hashlib.sha256(data).hexdigest(), False
        self.status.set(f"Saved {path.name} • {encoding}")
        self.clear_draft()
        return True

    def recover(self):
        if not self.may_leave():
            return
        path = filedialog.askopenfilename(parent=self.root, initialdir=self.recovery_dir,
                                          filetypes=[("MayOS recovery copies", "*.json")])
        if path:
            self.restore(Path(path))

    def restore(self, path):
        try:
            if path.stat().st_size > 6 * LIMIT:
                raise ValueError
            data = json.loads(path.read_text(encoding="utf-8"))
            content = data["text"]
            if data["encoding"] not in ENCODINGS or data["newline"] not in ("\n", "\r\n", "\r"):
                raise ValueError
            if not isinstance(content, str) or len(content.encode("utf-8")) > LIMIT:
                raise ValueError
            target = Path(data["path"]) if data["path"] else None
        except (OSError, ValueError, KeyError, TypeError):
            self.status.set("Could not read this recovery copy")
            return False
        self.clear_draft()
        self.path, self.digest, self.newline = target, data.get("digest"), data["newline"]
        self.encoding.set(data["encoding"])
        self.set_text(content)
        self.dirty = True
        self.store_draft()
        self.status.set(f"Recovered {target.name if target else 'Untitled'} • Unsaved")
        return True

    def show_search(self):
        self.search.pack(fill="x", before=self.text.master)
        self.find_entry.focus_set()

    def hide_search(self):
        self.search.pack_forget()
        self.text.focus_set()

    def find(self):
        query = self.query.get()
        if not query:
            return
        length = tk.IntVar()
        match = self.text.search(query, "insert", stopindex="end", count=length) or self.text.search(
            query, "1.0", stopindex="insert", count=length)
        self.text.tag_remove("match", "1.0", "end")
        if match:
            end = f"{match}+{length.get()}c"
            self.text.tag_add("match", match, end)
            self.text.mark_set("insert", end)
            self.text.see(match)
        self.status.set("Match found" if match else "No matching text")

    def replace_all(self):
        query = self.query.get()
        if not query:
            return
        content = self.value()
        count = content.count(query)
        if count:
            changed = content.replace(query, self.replacement.get())
            if len(changed.encode("utf-8")) > LIMIT:
                self.status.set("Replacement exceeds the 2 MiB limit")
                return
            self.text.edit_separator()
            self.text.replace("1.0", "end-1c", changed)
            self.text.tag_remove("match", "1.0", "end")
            self.text.edit_separator()
            self.modified()
        self.status.set(f"{count} matches replaced")

    def close(self):
        if self.may_leave():
            self.clear_draft()
            self.root.destroy()


if __name__ == "__main__":
    window = setup("MayOS Text Editor", "700x510", (590, 330), icon_name="Editor")
    editor = Editor(window)
    if len(sys.argv) == 2:
        editor.open_path(Path(sys.argv[1]))
    elif editor.recovery_dir.is_dir() and any(editor.recovery_dir.glob("*.json")):
        editor.status.set("Recovery copies available • select Recover…")
    window.mainloop()
