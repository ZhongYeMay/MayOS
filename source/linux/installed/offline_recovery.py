"""离线导出 MayOS B1 用户备份。不挂载、不修复启动、不写系统槽。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from queue import Queue, Empty
import sys
from threading import Thread

import user_backup as backup


def ordinary():
    backup.need(sys.platform.startswith("linux") and os.getuid() == os.geteuid() != 0,
                "请在独立 Linux 桌面以普通用户启动，勿使用 sudo。")


def absolute(path):
    backup.need(isinstance(path, str) and os.path.isabs(path), "请选择绝对路径。")
    backup.parts(path)
    return path


def candidates(repo):
    ordinary()
    rows, budget = [], 32 * 1024 * 1024
    with backup.directory(absolute(repo), private=True) as fd, os.scandir(fd) as it:
        for index, e in enumerate(it):
            backup.need(index < 4096, "备份库目录项目过多，停止扫描。")
            if not backup.ID.fullmatch(e.name) or not e.is_dir(follow_symlinks=False):
                continue
            backup.need(len(rows) < 256, "备份库内快照超过 256 个，请使用较小的备份库。")
            row = {"id": e.name, "metadata": "unreadable"}
            try:
                with backup.fd_at(fd, e.name) as stage:
                    size = os.stat("manifest.json", dir_fd=stage, follow_symlinks=False).st_size
                    if size <= min(budget, backup.MAX_MANIFEST):
                        budget -= size
                        manifest, size = backup.parse(stage, e.name)
                        row.update(metadata="read", created_ns=manifest["created_ns"],
                                   entries=len(manifest["entries"]), bytes=size)
                    else:
                        row["metadata"] = "preview-limit"
            except ERRORS:
                pass  # Retain the candidate and visibly label it. Never mark data as verified.
            rows.append(row)
    rows.sort(key=lambda r: (r.get("created_ns", -1), r["id"]), reverse=True)
    return {"snapshots": rows, "content_verified": False}


def verify(repo, snap, expected=None):
    ordinary()
    backup.need(bool(backup.ID.fullmatch(snap)), "无效的备份代号。")
    if expected is not None:
        backup.need(bool(backup.HEX.fullmatch(expected)), "清单摘要必须为 64 位小写十六进制。")
    with backup.directory(absolute(repo), private=True) as fd, backup.fd_at(fd, snap) as stage:
        # Pin the exact manifest which the shared verifier consumes (no check/reopen gap).
        pin = hashlib.sha256(backup.small_read(stage, "manifest.json", backup.MAX_MANIFEST)).hexdigest()
        backup.need(expected is None or expected == pin, "与另存的清单摘要不符。")
        result = backup.check(stage, snap, expected_manifest=pin)
    return dict(result, manifest_sha256=pin)


def destination_kind(parent, repo_fd, manifest):
    # Only source and target directories selected explicitly; do not scan the user's disks.
    device = os.fstat(parent).st_dev
    backup.need(device != os.fstat(repo_fd).st_dev, "目标必须与备份库位于不同文件系统。")
    backup.need(device != os.stat("/").st_dev, "不能导出到当前运行系统的根文件系统。")
    backup.need(device != manifest["source"][0], "目标与记录的原始数据设备相同；请换用其他介质。")
    mnt = backup.mount_id(parent)
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as table:
        record = next((line.partition(" - ") for line in table if line.split(" ", 1)[0] == str(mnt)), None)
    backup.need(record and record[1], "无法确认所选目标的挂载类型。")
    left, right = record[0].split(), record[2].split()
    backup.need("rw" in left[5].split(",") and not os.fstatvfs(parent).f_flag & os.ST_RDONLY,
                "所选目标只读。")
    if right[0] == "tmpfs":
        return "volatile-tmpfs"
    backup.need(right[0] in {"ext2", "ext3", "ext4", "xfs"}, "请选择支持 Unix 权限的可移动文件系统。")
    _removable_guard(device, (os.fstat(repo_fd).st_dev, os.stat("/").st_dev), Path("/sys"))
    return "removable"


def _removable_guard(device, protected_devices, sysroot):
    # Do not open block devices. Read identity metadata for the chosen volumes only.
    def disk_for(number):
        link = sysroot / "dev/block" / ("%d:%d" % (os.major(number), os.minor(number)))
        if not link.exists(): return None
        node = link.resolve(strict=True)
        for p in (node, *node.parents):
            if sysroot / "devices" not in p.parents: break
            uevent = p / "uevent"
            if uevent.is_file() and "DEVTYPE=disk" in uevent.read_text().splitlines(): return p
        return None
    disk = disk_for(device)
    backup.need(disk is not None and (disk / "removable").read_text().strip() == "1",
                "无法确定这是可移动设备，拒绝写入。")
    for protected in protected_devices:
        backup.need(disk_for(protected) != disk, "目标与备份库或当前系统共用同一磁盘。")
    for entry in disk.iterdir():
        if (entry / "partition").is_file():
            fields = (entry / "uevent").read_text().splitlines()
            backup.need(not any(f.startswith("PARTNAME=MAYOS-") for f in fields),
                        "目标磁盘含 MayOS 系统分区，拒绝写入。")


def export(repo, snap, pin, target, allow_volatile=False):
    ordinary()
    backup.need(bool(backup.ID.fullmatch(snap)) and bool(backup.HEX.fullmatch(pin)),
                "请先完整校验备份并核对清单摘要。")
    absolute(repo); absolute(target)
    kind = None
    def guard(parent, source, manifest):
        nonlocal kind
        kind = destination_kind(parent, source, manifest)
        backup.need(kind != "volatile-tmpfs" or allow_volatile,
                    "所选位置是内存盘，关机后会丢失。请换盘或明确同意临时导出。")
    # The ordinary B1 action still owns all opens, restore checks, staging, read-back,
    # no-replace commit and cleanup; B4 can only impose a stronger destination check.
    result = backup.action(repo, snap, target, expected_manifest=pin, destination_check=guard)
    return dict(result, destination=result["restored_to"], destination_kind=kind, manifest_sha256=pin)


ERRORS = (OSError, backup.Refusal, ValueError, UnicodeError, OverflowError,
          RecursionError, RuntimeError)


def gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog
    root = tk.Tk()
    root.title("MayOS · 离线数据救援")
    root.geometry("780x520")
    root.minsize(590, 440)
    # Apply classic style to this process only. Keep native host file dialogs,
    # safety checks and ordinary-user recovery behavior independent.
    palette = {"bg": "#d4d0c8", "fg": "#141414", "select": "#0a246a"}
    root.configure(background=palette["bg"])
    root.option_add("*Background", palette["bg"], 60)
    root.option_add("*Foreground", palette["fg"], 60)
    root.option_add("*selectBackground", palette["select"], 60)
    root.option_add("*selectForeground", "#ffffff", 60)
    style = ttk.Style(root)
    if "classic" in style.theme_names():
        style.theme_use("classic")
    style.configure(".", background=palette["bg"], foreground=palette["fg"])
    style.configure("TButton", relief="raised", padding=(8,3))
    style.map("TButton", relief=[("pressed","sunken")],
              foreground=[("disabled","#67645e")])
    panel = ttk.Frame(root, padding=12)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="导出用户备份", font=("sans-serif", 13, "bold")).pack(anchor="w")
    ttk.Label(panel, text="不会挂载磁盘、安装系统或替换现有文件。请确保故障系统盘已拔出或只读。").pack(anchor="w", pady=(4, 14))
    source = tk.StringVar(value="未选择备份库")
    note = tk.StringVar(value="选择包含 b-… 快照目录的备份库。")
    ttk.Label(panel, textvariable=source, wraplength=710).pack(anchor="w")
    toolbar = ttk.Frame(panel); toolbar.pack(fill="x", pady=(6, 2))
    bookmarks = tk.Listbox(panel, exportselection=False, height=7, background="#ffffff", relief="sunken", borderwidth=2); bookmarks.pack(fill="both", expand=True, pady=8)
    ttk.Label(panel, textvariable=note, wraplength=710).pack(anchor="w", pady=(2, 6))
    actions = ttk.Frame(panel); actions.pack(fill="x")
    messages = Queue()
    state = {"busy": False, "repo": None, "snap": None, "pin": None, "rows": []}

    def toggle():
        work = state["busy"]
        choose.configure(state="disabled" if work else "normal")
        check.configure(state="normal" if state["snap"] and not work else "disabled")
        copy.configure(state="normal" if state["pin"] and not work else "disabled")
        bookmarks.configure(state="disabled" if work else "normal")

    def task(title, fn, done):
        state["busy"] = True; note.set(title); toggle()
        def worker():
            try: messages.put((True, fn()))
            except Exception as err: messages.put((False, str(err)))
        def poll():
            try: good, value = messages.get_nowait()
            except Empty:
                root.after(100, poll); return
            state["busy"] = False; toggle()
            if good: done(value)
            else: state["pin"] = None; note.set("操作未确认成功：" + value)
            toggle()
        Thread(target=worker, daemon=False).start()
        root.after(80, poll)

    def invalidate(_=None):
        if state["busy"]: return
        sel = bookmarks.curselection()
        snap = state["rows"][sel[0]]["id"] if sel else None
        if snap != state["snap"]:
            state.update(snap=snap, pin=None)
            note.set("所选备份尚未校验。")
        toggle()

    def locate():
        repo = filedialog.askdirectory(mustexist=True, title="选择备份库（不选择单个快照）")
        if not repo: return
        state.update(repo=repo, snap=None, pin=None, rows=[]); source.set(repo); bookmarks.delete(0, "end")
        def done(v):
            state["rows"] = v["snapshots"]
            for row in state["rows"]:
                if row["metadata"] == "read":
                    when = datetime.fromtimestamp(row["created_ns"] // 10**9, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                    label = "%s · %d 个条目 · %d 字节" % (when, row["entries"], row["bytes"])
                else:
                    label = "无元数据预览" if row["metadata"] == "preview-limit" else "元数据异常"
                bookmarks.insert("end", label + "   " + row["id"])
            note.set("发现 %d 个候选，选择后校验；列表本身不代表数据完好。" % len(v["snapshots"]))
        task("正在查找备份…", lambda: candidates(repo), done)

    def inspect():
        repo, snap = state["repo"], state["snap"]
        expected = simpledialog.askstring("核对来源（可选）", "如另存有可信的清单 SHA-256，请粘贴；留空仅检查内部一致性。")
        if expected is None: return
        state["pin"] = None
        def done(v):
            state["pin"] = v["manifest_sha256"]
            note.set("已校验 %d 个条目、%d 字节。清单 SHA-256：%s" %
                     (v["entries"], v["bytes"], state["pin"]))
        task("正在校验清单和每个文件…", lambda: verify(repo, snap, expected.strip() or None), done)

    def save():
        repo, snap, pin = state["repo"], state["snap"], state["pin"]
        parent = filedialog.askdirectory(title="选择另一可移动介质上的私有目录（0700）", mustexist=True)
        if not parent: return
        target = os.path.join(parent, "MayOS-" + snap)
        # Never volunteer volatile storage. Require a separate explicit warning if chosen.
        try:
            with backup.directory(repo, private=True) as r, backup.fd_at(r, snap) as s, \
                 backup.directory(parent, private=True) as d:
                m, _ = backup.parse(s, snap, expected_manifest=pin)
                kind = destination_kind(d, r, m)
        except ERRORS as err:
            messagebox.showerror("目标不可用", str(err)); return
        warning = "这是临时内存盘，关机将丢失，不能作为持久备份。\n" if kind == "volatile-tmpfs" else ""
        if not messagebox.askyesno("确认导出", warning + "仅新建以下目录，不覆盖文件：\n" + target): return
        task("正在导出并回读文件…", lambda: export(repo, snap, pin, target, kind == "volatile-tmpfs"),
             lambda v: note.set("导出成功：" + v["destination"]))

    choose = ttk.Button(toolbar, text="选择备份库…", command=locate); choose.pack(side="left")
    check = ttk.Button(actions, text="校验所选备份", command=inspect); check.pack(side="left")
    copy = ttk.Button(actions, text="导出到新目录…", command=save); copy.pack(side="right")
    bookmarks.bind("<<ListboxSelect>>", invalidate)
    def close():
        if state["busy"]: messagebox.showinfo("操作进行中", "请等待本次操作结束再关闭。")
        else: root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    toggle(); root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action")
    for action in ("list", "verify", "export"):
        sub = subs.add_parser(action)
        sub.add_argument("--repo", required=True)
        if action != "list":
            sub.add_argument("--id", required=True)
            sub.add_argument("--manifest-sha256", required=action == "export")
        if action == "export":
            sub.add_argument("--to-new", required=True)
            sub.add_argument("--allow-volatile", action="store_true")
    args = parser.parse_args()
    try:
        ordinary(); os.umask(0o077)
        if args.action is None: gui(); return 0
        if args.action == "list": result = candidates(args.repo)
        elif args.action == "verify": result = verify(args.repo, args.id, args.manifest_sha256)
        else: result = export(args.repo, args.id, args.manifest_sha256, args.to_new, args.allow_volatile)
        print(json.dumps(result, sort_keys=True)); return 0
    except (KeyboardInterrupt, InterruptedError):
        print("操作已中断；请检查目标后再重试。", file=sys.stderr); return 130
    except Exception as err:
        print("MayOS Recovery:", str(err), file=sys.stderr); return 1
