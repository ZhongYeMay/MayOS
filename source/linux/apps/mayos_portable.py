#!/usr/bin/python3 -I
"""MayOS Portable Apps: graphical front end for signed, self-contained ELF apps."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import errno
import os
import shlex
import sys
from pathlib import Path
import tkinter as tk
from tkinter import font


# Isolated mode excludes the working directory, PYTHONPATH and user imports.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mayos_ui import setup, AppMenu
from mayos_widgets import NativeStyle, NameLabel, Sheet, INSET, SPACE, BODY, SMALL, HEADING, SUBHEAD, COMPACT_WIDTH, ellipsize
import portable_store as store
import deb_preview


def human(n):
    for scale, suffix in ((2**30, "GiB"), (2**20, "MiB"), (1024, "KiB")):
        if n >= scale:
            return f"{n / scale:.1f} {suffix}"
    return f"{n} B"


def deb_space(installed):
    """Advisory comparison, not an installability assessment or target selection."""
    try:
        stats = os.statvfs("/")
        free = stats.f_frsize * stats.f_bavail
    except OSError:
        return "无法读取系统分区可用空间。", "muted"
    prefix = f"系统分区可用 {human(free)}"
    if installed is None:
        return prefix + "  ·  软件包未声明安装大小", "muted"
    if installed > free:
        return prefix + f"  ·  比包内声明的大小少 {human(installed - free)}", "error"
    return prefix + "  ·  实际占用取决于依赖和系统布局", "muted"


def deb_sections(info):
    deps = info["dependencies"]
    accepted = info.get("deb_verified", False)
    yield "控制清单", info["compression"] + ("  ·  与 Debian 签名索引记录一致" if accepted else "  ·  未验证来源，仅供参考")
    yield "安装位置", ("可把程序和版权文本便携安装到所选用户目录；不安装 Debian 系统包。"
                      if accepted else "由 Debian 软件包规定，不能在此更改。")
    if accepted:
        yield "便携写入", f"{info['portable_bytes']:,} 字节文件；不写系统目录或 dpkg 登记。"
        yield "原包 SHA-256", info["fingerprint"]
    yield "维护脚本", "、".join(info["scripts"]) or "控制清单中未发现常见维护脚本"
    state, matches = info.get("host_dependencies", ("unavailable", {}))
    required = deps["pre-depends"] + deps["depends"]
    if state == "checked":
        summary = (f"已确认 {sum(g in matches for g in required)}/{len(required)} 组必要依赖；"
                   "未确认不等于缺失。只读核对已登记的软件包，不检查完整依赖链。")
    else:
        summary = {"empty": "包未声明直接依赖。", "arch": "当前架构不在本机核对范围。",
                   "unavailable": "本机软件包登记不可用，无法核对依赖。"}[state]
    yield "本机核对", summary
    yield "使用说明", ("仅使用本机已有的 glibc；不会安装依赖或运行维护脚本。使用 MayOS 终端启动。"
                       if accepted else "同一组用 | 分隔的依赖可任选其一；核对结果不代表可安装，不会自动下载。")
    for key, title in (("pre-depends", "前置依赖"), ("depends", "运行依赖"), ("recommends", "推荐安装")):
        groups = deps[key]
        if groups or key == "depends":
            rows = []
            for group in groups:
                hit = matches.get(group)
                marker = ("已登记：" + " ".join(hit) if hit else "未确认") if state == "checked" else "未核对"
                rows.append(f"  •  {group}  [{marker}]")
            yield title, (f"{len(groups)} 组\n" + "\n".join(rows)) if groups else "未声明"


def reason(exc):
    if isinstance(exc, store.Problem):
        return str(exc)
    return {
        errno.ENOENT: "找不到文件或目录。请确认原分区仍然挂载。",
        errno.ELOOP: "不允许使用符号链接。",
        errno.ENOTDIR: "目录无效，或路径中包含符号链接。",
        errno.EACCES: "没有访问权限，请选择自己的可写目录。",
        errno.EPERM: "权限不足，未更改权限。",
        errno.ENOSPC: "磁盘空间不足。",
        errno.EROFS: "分区只读。",
        errno.EEXIST: "同名文件已经存在。不会覆盖。",
        errno.EAGAIN: "有其他安装任务，请稍后再试。",
        errno.ENOEXEC: "入口不是此系统可运行的程序。",
    }.get(getattr(exc, "errno", None), "无法完成操作。请检查软件包、分区和可用空间。")


def expand(text):
    if text == "~" or text.startswith("~/"):
        return os.fspath(Path.home()) + text[1:]
    return text


def display(text):
    home = os.fspath(Path.home())
    if text == home or text.startswith(home + "/"):
        return "~" + text[len(home):]
    return text


def target_key(volume):
    """Remember the approved directory, not a label, free-space value or path alone."""
    return volume.path, volume.identity, volume.mount_id


def checked_target(path):
    # Same eligibility policy as final preview/installation. Do not resolve links.
    with store.directory(path) as fd:
        return store.probe(fd, path)


def picker_candidate(pos, entries, *, current, packages):
    if pos:
        return entries[pos[0]][1] if 0 <= pos[0] < len(entries) else None
    # The opening list is a set of shortcuts, not a default location.
    # A real folder can be explicitly confirmed even when it has no children.
    return current if not packages and current else None


class PathPicker:
    """One managed sheet for packages or existing, explicitly chosen destinations."""
    def __init__(self, owner, *, packages=False, restore=None):
        self.owner, self.packages = owner, packages
        self.current, self.history, self.selected = "", [], None
        self.selected_key = self.folder_parent = self.folder_button = None
        skin = self.skin = owner.skin
        title = "选择 Linux 软件包" if packages else "选择安装位置"
        self.sheet = Sheet(owner.root, skin, title, "MayOSChoosePackage" if packages else "MayOSChooseLocation",
                           560, 395, (440, 326), restore)
        win = self.win = self.sheet.win
        box = skin.panel(win)
        box.pack(fill="both", expand=True, padx=INSET, pady=INSET)
        header = skin.panel(box)
        header.pack(fill="x")
        if not packages:
            self.folder_button = skin.button(header, "新建文件夹…", self.begin_folder)
            self.folder_button.pack(side="right")
        skin.label(header, title if packages else "选择安装目录", font=SUBHEAD).pack(side="left")
        self.here = NameLabel(box, skin, surface=False, role="muted", font_spec=BODY)
        self.here.pack(fill="x", pady=(6, 8))
        if not packages:
            self.folder_panel = skin.panel(box)
            skin.label(self.folder_panel, "名称").pack(side="left")
            self.folder_name = skin.entry(self.folder_panel, width=1)
            skin.button(self.folder_panel, "创建", self.create_folder, primary=True).pack(side="right")
            skin.button(self.folder_panel, "取消新建", self.cancel_folder).pack(side="right", padx=SPACE)
            self.folder_name.pack(side="left", fill="x", expand=True, padx=SPACE)
            self.folder_name.bind("<Return>", self.create_folder)
            self.folder_name.bind("<Control-Return>", lambda _: "break")
        middle = self.middle = skin.panel(box)
        middle.pack(fill="both", expand=True)
        scroll = skin.scrollbar(middle)
        self.rows = skin.listing(middle, yscrollcommand=scroll.set, takefocus=True)
        self.rows.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        scroll.configure(command=self.rows.yview)
        self.note = skin.label(box, role="muted", height=2, font=SMALL)
        self.note.pack(fill="x", pady=(6, 4))
        box.bind("<Configure>", lambda e: self.note.configure(wraplength=max(10, e.width-8)))
        buttons = skin.panel(box)
        buttons.pack(fill="x")
        self.up = skin.button(buttons, "返回", self.back)
        self.up.pack(side="left")
        self.open = skin.button(buttons, "进入目录", self.browse)
        self.open.pack(side="left", padx=SPACE)
        self.cancel = skin.button(buttons, "取消", self.sheet.close)
        self.cancel.pack(side="left")
        self.ok = skin.button(buttons, "打开软件包" if packages else "选用此位置", self.accept, primary=True)
        self.ok.pack(side="right")
        self.rows.bind("<<ListboxSelect>>", self.choose)
        self.rows.bind("<Double-Button-1>", self.browse)
        self.rows.bind("<Return>", self.browse)
        self.rows.bind("<KeyPress>", self.jump)
        self.rows.bind("<Home>", lambda _: self.jump_to(0))
        self.rows.bind("<Control-Return>", self.accept)
        win.bind("<Control-Return>", self.accept)
        win.bind("<Alt-Left>", self.back)
        win.bind("<BackSpace>", self.back)
        win.bind("<Escape>", self.escape)
        self.show("")
        if packages and self.show(str(Path.home() / "Downloads")):
            self.history.append("")
        self.sheet.present(self.rows)

    def message(self, text, role="muted"):
        self.note.configure(text=text)
        self.skin.paint(self.note, fg=role)

    def show(self, current):
        paths, packages = [], set()
        try:
            if current:
                with store.directory(current, owned=False) as d, os.scandir(d) as files:
                    for x in files:
                        if x.name.startswith(".") or not x.name.isprintable():
                            continue
                        path = os.path.join(current, x.name)
                        if x.is_dir(follow_symlinks=False):
                            paths.append((x.name + "/", path))
                        elif (self.packages and x.name.lower().endswith((".mayapp", ".deb"))
                              and x.is_file(follow_symlinks=False)):
                            packages.add(path)
                            paths.append((x.name, path))
                paths.sort(key=lambda item: (item[1] in packages, item[0].casefold()))
            else:
                paths = [("主目录    ~", str(Path.home()))]
                for path, fs in store.volumes():
                    if path != str(Path.home()):
                        paths.append((f"已挂载    {path}    ·    {fs}", path))
        except (OSError, ValueError) as e:
            self.message(reason(e), "error")
            return False
        if self.folder_button:
            ready = False
            if current and not self.packages:
                try:
                    checked_target(current)
                    ready = True
                except (OSError, ValueError):
                    pass
            self.folder_button.configure(state="normal" if ready else "disabled")
        self.current, self.paths, self.files = current, paths, packages
        prompt = "请选择软件包所在的目录。" if self.packages else "选择一项，进入目录或确认使用。没有默认位置。"
        self.here.set(display(current) if current else prompt)
        self.rows.delete(0, "end")
        for name, _ in paths:
            self.rows.insert("end", name)
        self.rows.selection_clear(0, "end")
        self.up.configure(state="normal" if current else "disabled")
        self.choose()
        return True

    def begin_folder(self, *_):
        if self.packages or not self.current or self.folder_parent is not None:
            return "break"
        try:
            self.folder_parent = checked_target(self.current)
        except (OSError, ValueError) as e:
            self.message(reason(e), "error")
            return "break"
        self.folder_name.delete(0, "end")
        self.folder_panel.pack(fill="x", before=self.middle, pady=(0, 6))
        for control in (self.rows, self.ok, self.up, self.open, self.folder_button):
            control.configure(state="disabled")
        self.message("只在当前目录中新建文件夹。取消选择不会删除已创建的文件夹。")
        self.folder_name.focus_set()
        return "break"

    def cancel_folder(self, *_):
        if self.folder_parent is not None:
            self.folder_parent = None
            self.folder_panel.pack_forget()
            self.rows.configure(state="normal")
            if not self.show(self.current):
                self.history.clear()
                self.show("")
            self.rows.focus_set()
        return "break"

    def create_folder(self, *_):
        parent = self.folder_parent
        if parent is None or self.packages:
            return "break"
        try:
            created = store.create_install_folder(parent, self.folder_name.get())
        except (OSError, ValueError) as e:
            self.message(reason(e), "error")
            return "break"
        self.cancel_folder()
        if self.show(created.path) and self.selected_key == target_key(created):
            self.history.append(parent.path)
            self.message("文件夹已创建。点击“使用当前目录”才会选用，不会自动安装。", "success")
        else:
            self.selected = self.selected_key = None
            self.ok.configure(state="disabled")
            self.message("已创建，但未能确认当前目录。请重新选择安装位置。", "error")
        return "break"

    def escape(self, *_):
        return self.cancel_folder() if self.folder_parent is not None else self.sheet.close()

    def jump_to(self, i):
        if self.folder_parent is not None:
            return "break"
        if 0 <= i < len(self.paths):
            self.rows.selection_clear(0, "end")
            self.rows.selection_set(i)
            self.rows.activate(i)
            self.rows.see(i)
            self.choose()
        return "break"

    def jump(self, event):
        if event.char and event.char.isalnum() and not event.state & 4:
            for i, (name, _) in enumerate(self.paths):
                if name.casefold().startswith(event.char.casefold()):
                    return self.jump_to(i)

    def choose(self, *_):
        if self.folder_parent is not None:
            return
        self.selected = self.selected_key = None
        pos = self.rows.curselection()
        current = not pos and not self.packages and bool(self.current)
        if not self.packages:
            self.ok.configure(text="使用当前目录" if current else "选用此位置")
        self.ok.configure(state="disabled")
        self.open.configure(state="disabled")
        path = picker_candidate(pos, self.paths, current=self.current, packages=self.packages)
        if not path:
            self.message("仅显示 .mayapp 和 .deb 文件。打开不会自动安装。" if self.packages
                         else "请选择分区或目录，没有默认位置。")
            return
        if self.packages and path in self.files:
            self.selected = path
            self.ok.configure(state="normal")
            self.message("先预览；仅经校验的受支持包可便携安装。" if path.lower().endswith(".deb")
                         else "打开后验证清单签名。")
            return
        if pos:
            self.open.configure(state="normal")
        if self.packages:
            self.message("进入目录查看软件包。")
            return
        try:
            vol = checked_target(path)
        except (OSError, ValueError) as e:
            self.message(reason(e) + " 请选择其他可用目录。", "error")
        else:
            self.selected, self.selected_key = path, target_key(vol)
            self.ok.configure(state="normal")
            self.message(f"{display(path)}  ·  {vol.fs}  ·  可用 {human(vol.free)}", "accent")

    def browse(self, *_):
        if self.folder_parent is not None:
            return "break"
        pos = self.rows.curselection()
        if pos:
            if self.paths[pos[0]][1] in self.files:
                self.choose()
                return self.accept()
            previous = self.current
            if self.show(self.paths[pos[0]][1]):
                self.history.append(previous)
                self.rows.focus_set()
        return "break"

    def back(self, *_):
        if self.folder_parent is not None:
            return "break"
        if self.history and self.show(self.history[-1]):
            self.history.pop()
            self.rows.focus_set()
        return "break"

    def accept(self, *_):
        if self.folder_parent is not None:
            return "break"
        path = picker_candidate(self.rows.curselection(), self.paths, current=self.current, packages=self.packages)
        if not self.selected or path != self.selected:
            return "break"
        if self.packages:
            self.owner.source.set(display(path))
            self.owner.src.xview_moveto(1)
        else:
            # An unmounted disk or a freshly created directory at the same
            # spelling is not the location the user just reviewed.
            try:
                key = target_key(checked_target(path))
                store.require(key == self.selected_key, "目录或分区已更换，请重新选择。")
            except (OSError, ValueError) as e:
                self.selected = self.selected_key = None
                self.ok.configure(state="disabled")
                self.message(reason(e), "error")
                return "break"
            self.owner.location.set(display(path))
            # The StringVar write resets the previous plan/selection first.
            self.owner.picked_target = key
            self.owner.dst.xview_moveto(1)
        self.sheet.close()
        return "break"


def terminal_command_card(win, skin, path, on_close):
    skin.label(win, "在 MayOS 终端运行", font=SUBHEAD).pack(fill="x", padx=INSET, pady=(12, 4))
    skin.label(win, "这是命令行程序。按 F6 打开 MayOS 终端，粘贴下面的命令。", role="muted",
               font=SMALL, wraplength=420).pack(fill="x", padx=INSET, pady=(2, SPACE))
    command = shlex.quote(os.fspath(path))
    value = tk.StringVar(master=win, value=command)
    field = skin.entry(win, textvariable=value, state="readonly", width=1)
    field._command_value = value  # Keep the Tk StringVar alive for the dialog lifetime.
    field.pack(fill="x", padx=INSET)
    actions = skin.panel(win)
    actions.pack(fill="x", padx=INSET, pady=SPACE)

    def copy():
        win.clipboard_clear()
        win.clipboard_append(command)
        copy_button.configure(text="已复制")

    copy_button = skin.button(actions, "复制命令", copy, primary=True)
    copy_button.pack(side="left")
    skin.button(actions, "关闭", on_close).pack(side="right")
    return field


class Portable:
    def __init__(self, root):
        self.root, self.skin = root, NativeStyle(root)
        skin = self.skin
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.plan = self.retry_plan = self.picked_target = None
        self.children = []
        self.installed = []
        self.cli_ids = set()
        self.list_titles = []
        self.list_measure = font.Font(root=root, font=BODY).measure
        self.launching = False
        self.source, self.location = tk.StringVar(), tk.StringVar()
        self.detail_path = tk.StringVar()
        self.shortcut = tk.BooleanVar(value=False)
        self.inspect_timer = self.info = None
        self.inspection = self.pending = None
        self.epoch = 0
        self.deb, self.compact, self.show_list = False, None, False
        self.activity_timer = None
        self.icon_mask = store.DEFAULT_ICON
        if hasattr(root, "mayos_titlebar"):
            root.mayos_titlebar.title = "软件包安装器"
            root.mayos_titlebar.draw()
        self.menu = AppMenu(root, OPEN=self.pick_package, LOCATION=self.pick_location, REFRESH=self.refresh)
        top = skin.panel(root)
        top.pack(fill="x", padx=INSET, pady=(SPACE, 5))
        self.heading = skin.label(top, "Linux 软件包", font=HEADING)
        self.heading.pack(side="left")
        self.toggle = skin.button(top, "已安装应用", self.toggle_view)
        self.hint = skin.label(root, "安装 .mayapp 或受支持的 Debian 便携包；其他 .deb 仅预览。", role="muted", font=SMALL)
        self.hint.pack(fill="x", padx=INSET, pady=(0, SPACE))
        body = skin.panel(root)
        body.pack(fill="both", expand=True, padx=INSET, pady=(0, INSET))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.left = left = skin.panel(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, INSET))
        self.controls = []

        def field(parent, title, variable, command):
            skin.label(parent, title).pack(fill="x")
            row = skin.panel(parent)
            row.pack(fill="x", pady=(3, 7))
            entry = skin.entry(row, textvariable=variable, width=1)
            entry.pack(side="left", fill="x", expand=True)
            button = skin.button(row, "选择…", command, width=7)
            button.pack(side="left", padx=(SPACE, 0))
            self.controls.extend([entry, button])
            return entry

        self.src = field(left, "软件包", self.source, self.pick_package)
        mode = skin.panel(left)
        mode.pack(fill="x")
        self.destinations = skin.panel(mode)
        self.read_only = skin.panel(mode)
        skin.label(self.read_only, "Debian 软件包  ·  仅预览", role="accent", font=SUBHEAD).pack(fill="x", pady=(5, 4))
        limits = skin.label(self.read_only, "这类软件包规定了系统安装路径，不能自选目录。这里不会安装软件或执行维护脚本。",
                            role="muted", font=BODY)
        limits.pack(fill="x", pady=(0, 12))
        mode.bind("<Configure>", lambda e: self.wrap(e.width-2, limits))
        self.dst = field(self.destinations, "安装位置  ·  已挂载数据分区中的现有目录",
                         self.location, self.pick_location)
        self.add_link = skin.checkbox(self.destinations, "在桌面创建快捷方式", self.shortcut)
        self.add_link.pack(anchor="w", pady=(0, 5))
        summary = skin.panel(left, surface=True, padx=11, pady=8)
        head = skin.panel(summary, surface=True)
        head.pack(fill="x")
        self.icon = skin.paint(tk.Canvas(head, width=44, height=44, highlightthickness=0), bg="selection")
        self.icon.pack(side="left", padx=(0, SPACE))
        self.more = skin.button(head, "详情", self.details, state="disabled", width=5)
        self.more.pack(side="right", padx=(SPACE, 0))
        self.name = NameLabel(head, skin)
        self.name.pack(fill="x", pady=(2, 0))
        self.meta = NameLabel(head, skin, role="muted", font_spec=SMALL)
        self.meta.pack(fill="x", pady=(3, 0))
        self.summary = skin.label(summary, role="muted", surface=True, font=SMALL)
        self.summary.pack(fill="x", pady=(5, 0))
        self.space = skin.paint(tk.Canvas(summary, height=3, highlightthickness=0), bg="surface")
        self.space.pack(fill="x", pady=(5, 3))
        self.space.bind("<Configure>", self.capacity)
        self.volume_line = skin.label(summary, role="muted", surface=True, font=SMALL)
        self.volume_line.pack(fill="x")
        summary.bind("<Configure>", lambda e: self.wrap(e.width-22, self.summary, self.volume_line))

        actions = skin.panel(left)
        actions.pack(side="bottom", fill="x", pady=(7, 0))
        self.check = skin.button(actions, "检查安装条件", self.preview)
        self.check.pack(side="left")
        self.apply = skin.button(actions, "安装", self.install, primary=True, state="disabled", width=11)
        self.apply.pack(side="right")
        self.deb_details = skin.button(actions, "查看依赖", lambda: self.details(dependencies=True),
                                       primary=True, state="disabled", width=11)
        self.status = skin.label(left, role="muted", font=SMALL)
        self.status.pack(side="bottom", fill="x", pady=(5, 0))
        self.activity = skin.paint(tk.Canvas(left, height=3, highlightthickness=0), bg="bg")
        self.activity.pack(side="bottom", fill="x", pady=(4, 0))
        left.bind("<Configure>", lambda e: self.wrap(e.width-2, self.status))
        summary.pack(fill="both", expand=True)

        self.right = right = skin.panel(body, width=236, height=220)
        right.grid(row=0, column=1, sticky="nsew")
        right.pack_propagate(False)
        list_head = skin.panel(right)
        list_head.pack(fill="x", pady=(0, SPACE))
        self.count = skin.label(list_head, "已安装", font=SUBHEAD)
        self.count.pack(side="left")
        self.reload = skin.button(list_head, "刷新", self.refresh, width=5)
        self.reload.pack(side="right")
        list_row = skin.panel(right)
        scroll = skin.scrollbar(list_row)

        def update_scroll(start, end):
            if float(start) <= 0 and float(end) >= 1:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side="right", fill="y", before=self.listing)
            scroll.set(start, end)

        self.listing = skin.listing(list_row, yscrollcommand=update_scroll)
        self.listing.pack(fill="both", expand=True)
        scroll.configure(command=self.listing.yview)
        self.listing.bind("<<ListboxSelect>>", self.select)
        self.listing.bind("<Configure>", self.fit_list)
        self.listing.bind("<Return>", lambda event: self.launch() if not event.state & 4 else None)
        self.run = skin.button(right, "启动所选应用", self.launch, state="disabled")
        self.run.pack(side="bottom", fill="x", pady=(SPACE, 0))
        self.impact = skin.button(right, "管理安装 / 卸载…", self.review_removal, state="disabled")
        self.impact.pack(side="bottom", fill="x", pady=(SPACE, 0))
        self.recover_removed = skin.button(right, "找回暂存的安装…", self.find_removed)
        self.recover_removed.pack(side="bottom", fill="x", pady=(SPACE, 0))
        self.reconnect = skin.button(right, "重新连接原分区…", self.find_original)
        self.run_status = skin.label(right, role="muted", font=SMALL)
        self.run_status.pack(side="bottom", fill="x")
        self.path_view = skin.entry(right, textvariable=self.detail_path, state="readonly", width=1)
        self.path_view.pack(side="bottom", fill="x")
        self.detail = skin.label(right, "尚未安装应用", role="muted", font=SMALL)
        self.detail.pack(side="bottom", fill="x", pady=(7, 4))
        list_row.pack(fill="both", expand=True)
        right.bind("<Configure>", lambda e: self.wrap(e.width-4, self.detail, self.run_status))
        for key, callback in (("Control-o", self.pick_package), ("Control-l", self.pick_location),
                              ("Control-r", self.refresh), ("F5", self.preview),
                              ("Control-k", self.shortcut_choice), ("Control-i", self.details),
                              ("Control-Return", self.install), ("Alt-r", self.launch),
                              ("Alt-p", lambda: self.focus(self.src)), ("Alt-d", lambda: self.focus(self.dst)),
                              ("Alt-i", self.toggle_view), ("Alt-m", self.find_original)):
            root.bind("<" + key + ">", lambda _, fn=callback: fn())
        root.bind("<Configure>", self.resize, add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.skin.refreshers.append(self.repaint)
        self.source.trace_add("write", self.changed_package)
        self.location.trace_add("write", self.destination_changed)
        self.changed_package()
        self.refresh()
        self.src.focus_set()
        root.after(1500, self.reap)

    @staticmethod
    def wrap(width, *labels):
        for target in labels:
            target.configure(wraplength=max(40, width))

    def resize(self, event):
        if event.widget is self.root and (event.width < COMPACT_WIDTH) != self.compact:
            compact = event.width < COMPACT_WIDTH
            focused = self.root.focus_get()
            self.show_list = bool(compact and focused and
                                  str(focused).startswith(str(self.right) + "."))
            self.layout(compact)
            if not compact and focused is self.toggle:
                self.src.focus_set()

    def layout(self, compact):
        self.compact = compact
        self.left.grid_remove()
        self.right.grid_remove()
        if not compact:
            self.left.grid(row=0, column=0, padx=(0, INSET), sticky="nsew")
            self.right.grid(row=0, column=1, sticky="nsew")
            self.toggle.pack_forget()
        else:
            active = self.right if self.show_list else self.left
            active.grid(row=0, column=0, padx=0, sticky="nsew")
            self.toggle.configure(text="返回安装器" if self.show_list else "已安装应用")
            self.toggle.pack(side="right")
        self.heading.configure(text="已安装应用" if compact and self.show_list else "Linux 软件包")
        self.hint.configure(text="请选择应用后启动；断开的分区不会改用其他位置。" if compact and self.show_list
                            else "安装 .mayapp 或受支持的 Debian 便携包；其他 .deb 仅预览。")

    def toggle_view(self):
        self.show_list = not self.show_list if self.compact else False
        self.layout(bool(self.compact))
        (self.listing if self.show_list or not self.compact else self.src).focus_set()

    def shortcut_choice(self):
        if not self.compact or not self.show_list:
            self.add_link.invoke()

    def signal(self, text, role="muted"):
        target = self.run_status if self.launching else self.status
        target.configure(text=text)
        self.skin.paint(target, fg=role)

    def volume(self, text, role="muted"):
        self.volume_line.configure(text=text)
        self.skin.paint(self.volume_line, fg=role)

    def repaint(self):
        self.draw_icon(self.icon_mask)
        self.capacity()

    def reap(self):
        self.children = [p for p in self.children if p.poll() is None]
        self.root.after(1500, self.reap)

    def close(self):
        if not self.busy:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self.root.destroy()
        else:
            self.signal("正在处理，请完成后再关闭。")

    def focus(self, entry):
        if not self.busy and not entry.instate(("disabled",)):
            if self.compact and self.show_list:
                self.show_list = False
                self.layout(True)
            entry.focus_set()
            entry.select_range(0, "end")

    def capacity(self, *_):
        p = self.skin.colors
        self.space.delete("all")
        if self.plan:
            v = self.plan.destination
            width = self.space.winfo_width()
            used = int(width * (v.total - v.free) / max(v.total, 1))
            self.space.create_rectangle(0, 0, width, 3, fill=p.line, outline="")
            self.space.create_rectangle(0, 0, used, 3, fill=p.accent, outline="")

    def changed_package(self, *_):
        if self.inspect_timer:
            self.root.after_cancel(self.inspect_timer)
            self.inspect_timer = None
        self.info = None
        self.deb = self.source.get().lower().endswith(".deb")
        self.shortcut.set(False)
        self.location.set("")
        self.more.configure(state="disabled")
        self.deb_details.configure(state="disabled")
        self.package_controls()
        if self.deb:
            self.signal("正在核对 Debian 包；普通软件包只可预览。")
        self.draw_icon(store.DEFAULT_ICON)
        self.name.set("选择 Linux 软件包")
        self.meta.set(".mayapp  ·  .deb")
        self.summary.configure(text="正在读取控制清单…" if self.deb else
                               "放在已挂载的用户数据目录中，不扩大系统分区。")
        if self.source.get():
            self.inspect_timer = self.root.after(150, self.describe)

    def deb_installable(self):
        return bool(self.deb and self.info and self.info.get("deb_installable"))

    def package_controls(self):
        preview_only = self.deb and not self.deb_installable()
        if preview_only:
            self.destinations.pack_forget()
            self.read_only.pack(fill="x")
            self.apply.pack_forget()
            self.deb_details.pack(side="right")
            self.check.configure(text="重新读取")
        else:
            self.read_only.pack_forget()
            self.destinations.pack(fill="x")
            self.deb_details.pack_forget()
            self.apply.pack(side="right")
            self.check.configure(text="检查安装条件")
        self.update_controls()

    def draw_icon(self, mask):
        self.icon_mask = mask
        self.icon.delete("all")
        for i, char in enumerate(mask):
            for bit in range(4):
                if int(char, 16) & (8 >> bit):
                    x = (i % 4 * 4 + bit) * 11 // 4
                    y = i // 4 * 11 // 4
                    self.icon.create_rectangle(x, y, x+3, y+3, fill=self.skin.colors.selection_ink, outline="")

    def describe(self, check=False):
        self.inspect_timer = None
        source, location = self.source.get(), self.location.get()
        if not source or self.busy:
            return
        self.pending = (source, location if check else "", self.epoch, self.deb)
        if not self.inspection:
            self.next_inspection()

    def next_inspection(self):
        if not self.pending:
            return
        request, self.pending = self.pending, None
        source, location, epoch, deb = request

        def inspect():
            path = expand(source)
            if deb:
                snapshot = store.deb_install_metadata(path, include_snapshot=True)
                info = deb_preview.inspect_pinned(snapshot[2]) if snapshot else deb_preview.inspect(path)
                info["host_dependencies"] = deb_preview.dependency_snapshot(info)
                if snapshot:
                    match, expected, _ = snapshot
                    deps = info["dependencies"]
                    store.require((info["name"], info["version"], info["arch"], info["package_bytes"],
                                   info["scripts"], deps["pre-depends"], deps["depends"], deps["recommends"])
                                  == expected, "软件包与内置便携配置不符。")
                    manifest = match["manifest"]
                    info.update(deb_verified=True, deb_installable=match["runtime_ok"], manifest=manifest,
                                fingerprint=match["fingerprint"], name=manifest["name"],
                                portable_bytes=sum(f["bytes"] for f in manifest["files"].values()))
            else:
                info = store.metadata(path)
            try:
                plan = store.preview(path, expand(location)) if location else None
                if plan:
                    store.require(plan.manifest == info["manifest"] and plan.fingerprint == info["fingerprint"],
                                  "检查过程中软件包已更换，请重新选择。")
            except (OSError, ValueError) as ex:
                return info, None, ex
            return info, plan, None

        self.inspection = self.pool.submit(inspect)
        if location:
            self.signal("正在核对软件包与所选分区…", "accent")
        elif not self.info:
            self.signal("正在读取软件包…", "accent")

        def ready():
            if not self.inspection.done():
                self.root.after(45, ready)
                return
            done, self.inspection = self.inspection, None
            if source == self.source.get() and not self.busy and epoch == self.epoch:
                try:
                    self.info, plan, error = done.result()
                except (OSError, ValueError) as exc:
                    self.name.set("无法读取软件包")
                    self.meta.set("没有安装或运行任何文件")
                    self.summary.configure(text="请确认所选文件完整且格式正确。")
                    self.deb_details.configure(state="disabled")
                    self.signal(reason(exc), "error")
                    self.info = self.plan = None
                    self.package_controls()
                    self.more.configure(state="disabled")
                    self.apply.configure(state="disabled")
                else:
                    self.display_metadata(self.info)
                    if plan:
                        self.checked(plan)
                    elif error:
                        self.signal(reason(error), "error")
            self.next_inspection()

        ready()

    def display_metadata(self, info):
        self.package_controls()
        self.draw_icon(info.get("icon", store.DEFAULT_ICON))
        self.more.configure(state="normal")
        self.name.set(info["name"])
        self.meta.set(f"版本 {info['version']}  ·  {info['arch']}")
        installed = human(info["installed_bytes"]) if info["installed_bytes"] is not None else "未声明"
        label = "包内声明" if self.deb else "安装大小"
        size = f"软件包 {human(info['package_bytes'])}  ·  {label} {installed}"
        desc = " ".join(info["description"].split())
        snippet = desc if len(desc) <= 54 else desc[:53] + "…"
        self.summary.configure(text=size + "\n" + (snippet or info.get("id", "无简介")))
        if self.deb:
            accepted = info.get("deb_verified")
            deps = info["dependencies"]
            self.deb_details.configure(state="normal")
            if accepted:
                self.volume(f"Debian 目录便携安装  ·  写入文件 {human(info['portable_bytes'])}", "accent")
                if self.deb_installable():
                    self.signal("Debian 摘要已核对。请选择本次目录；不会写入系统。")
                else:
                    self.signal("需要 x86-64 Linux 和 glibc 2.38 或以上，本机仅可查看。", "error")
            else:
                self.signal(*deb_space(info["installed_bytes"]))
                self.volume(f"未验证来源  ·  {info['compression']}  ·  前置依赖 {len(deps['pre-depends'])} 组"
                            f"  ·  运行依赖 {len(deps['depends'])} 组", "accent")
        else:
            self.volume(f"清单签名有效  ·  公钥 {info['fingerprint'][:16]}…", "accent")
            self.signal("选择本次安装位置，再检查安装条件。")

    def details(self, dependencies=False):
        if not self.info or self.busy:
            return
        m = self.info
        info = [("应用名称", m["name"]), ("版本", m["version"]), ("架构", m["arch"]),
                ("包大小", f"{m['package_bytes']:,} 字节"),
                ("安装大小", "未声明" if m["installed_bytes"] is None else f"{m['installed_bytes']:,} 字节")]
        if self.deb:
            info[-1] = ("声明大小", info[-1][1] + "（不含额外依赖）")
            info.extend(deb_sections(m))
        else:
            info.extend([("应用标识", m["id"]), ("文件数", str(m["count"])),
                         ("签名公钥 SHA-256", m["fingerprint"])])
        info.append(("简介", m["description"] or "未提供"))
        skin = self.skin
        title = "软件包依赖" if dependencies else "软件包详情"
        sheet = Sheet(self.root, skin, title, "MayOSPackageDetails",
                      610 if self.deb else 545, 476 if self.deb else 380, (435, 305),
                      self.deb_details if dependencies else self.more)
        win = sheet.win
        skin.label(win, title, font=SUBHEAD).pack(fill="x", padx=INSET, pady=(12, 0))
        if self.deb:
            warning = ("已核对 Debian 签名索引  ·  仅便携写入  ·  不执行维护脚本" if m.get("deb_verified")
                       else "仅供参考  ·  未验证软件包来源  ·  不执行维护脚本")
            skin.label(win, warning, role="muted", font=SMALL).pack(fill="x", padx=INSET, pady=(4, 0))
        box = skin.panel(win, surface=True)
        box.pack(fill="both", expand=True, padx=INSET, pady=SPACE)
        text = skin.paint(tk.Text(box, wrap="word", font=BODY, borderwidth=0, highlightthickness=1,
                                  padx=10, pady=8, spacing3=6, takefocus=True), bg="surface", fg="ink",
                          selectbackground="selection", selectforeground="selection_ink",
                          highlightbackground="border", highlightcolor="accent")
        scroll = skin.scrollbar(box, text.yview)
        scroll.pack(side="right", fill="y")
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        if dependencies:
            info = [pair for pair in info if pair[0] in ("应用名称", "本机核对", "使用说明", "前置依赖", "运行依赖", "推荐安装")]
        text.tag_configure("field", font=BODY + ("bold",))
        for key, value in info:
            text.insert("end", key + "    ", "field")
            text.insert("end", value + "\n")
        text.configure(state="disabled")
        # Reserve the footer before the Text widget requests all available height.
        skin.button(win, "关闭", sheet.close).pack(side="bottom", before=box, pady=(0, 10))
        sheet.present(text)

    def destination_changed(self, *_):
        self.retry_plan = self.picked_target = None
        self.reset()

    def reset(self, *_):
        self.epoch += 1
        self.plan = None
        self.apply.configure(state="disabled")
        self.capacity()
        self.volume("")
        self.signal("每次安装都必须主动选位置，不沿用上次目录。")
        self.update_controls()

    def accepts_location(self):
        return self.source.get().lower().endswith(".mayapp") or self.deb_installable()

    def update_controls(self):
        allow = self.accepts_location() and not self.busy
        for control in (self.dst, self.controls[3], self.add_link):
            control.configure(state="normal" if allow else "disabled")
        refresh = self.deb and not self.deb_installable() and not self.busy
        self.check.configure(state="normal" if refresh or (allow and self.location.get()) else "disabled")
        self.menu.update(OPEN=not self.busy, LOCATION=allow, REFRESH=not self.busy)

    def pick_package(self):
        if not self.busy:
            if self.compact and self.show_list:
                self.show_list = False
                self.layout(True)
            picker = PathPicker(self, packages=True, restore=self.src)
            self.root.wait_window(picker.win)

    def pick_location(self):
        if not self.busy and not getattr(self, "choosing_location", False) and self.accepts_location():
            if self.compact and self.show_list:
                self.show_list = False
                self.layout(True)
            # Keep the checked form on cancel, but don't let a queued install
            # shortcut commit that old plan while the new selection is pending.
            self.choosing_location = True
            try:
                picker = PathPicker(self, restore=self.dst)
                self.root.wait_window(picker.win)
            finally:
                self.choosing_location = False

    def preview(self):
        if self.busy or (self.compact and self.show_list):
            return
        if self.deb and not self.deb_installable():
            self.changed_package()
            return
        if self.inspect_timer:
            self.root.after_cancel(self.inspect_timer)
            self.inspect_timer = None
        self.reset()
        self.describe(check=bool(self.location.get()))

    def checked(self, plan):
        if self.picked_target is not None and self.picked_target != target_key(plan.destination):
            self.shortcut.set(False)
            self.location.set("")
            self.signal("所选目录或分区已更换，请重新选择安装位置。", "error")
            return
        previous = self.retry_plan
        if previous:
            # Restoring free space/access is not permission to change the
            # package or use a different directory or mount at the old path.
            a, b = previous.destination, plan.destination
            if ((previous.source, previous.manifest, previous.fingerprint, a.path, a.identity, a.mount_id)
                    != (plan.source, plan.manifest, plan.fingerprint, b.path, b.identity, b.mount_id)):
                self.shortcut.set(False)
                self.location.set("")
                self.signal("软件包或安装位置已变更，请重新选择安装位置。", "error")
                return
        self.plan = plan
        v = plan.destination
        home = str(Path.home()) + "/"
        volume = "主目录所在分区" if home.startswith(v.target + "/") else v.target
        self.capacity()
        b = plan.budget
        self.volume(f"{volume}  ·  {v.fs}  ·  预计占用 {human(b.target_bytes)}，安装后约余 {human(b.target_after)}")
        note = "已计入登记文件" if b.same_volume else f"主目录另需 {human(b.home_bytes)}"
        mode = "Debian 便携安装不会修改 dpkg；" if self.deb else ""
        self.signal(mode + note + "，预留 8 MiB。安装后不会自动启动。", "success")
        self.apply.configure(state="normal")

    def working(self, busy):
        self.busy = busy
        for control in self.controls + [self.check, self.reload, self.listing]:
            control.config(state="disabled" if busy else "normal")
        self.update_controls()
        self.apply.config(state="normal" if not busy and self.plan else "disabled")
        self.toggle.configure(state="disabled" if busy else "normal")
        self.more.configure(state="disabled" if busy or not self.info else "normal")
        self.deb_details.configure(state="normal" if self.deb and self.info and not busy else "disabled")
        self.select()
        if self.activity_timer:
            self.root.after_cancel(self.activity_timer)
            self.activity_timer = None
        if not busy:
            self.activity.delete("all")
        else:
            self.animate(0)

    def animate(self, step):
        if not self.busy:
            return
        self.activity.delete("all")
        width = self.activity.winfo_width()
        head = step * 15 % max(1, width)
        self.activity.create_rectangle(head, 0, min(head+48, width), 3,
                                       fill=self.skin.colors.accent, outline="")
        self.activity_timer = self.root.after(70, lambda: self.animate(step+1))

    def perform(self, action, done):
        self.working(True)
        future = self.pool.submit(action)

        def poll():
            if not future.done():
                self.root.after(80, poll)
                return
            self.working(False)
            try:
                value = future.result()
            except (OSError, ValueError) as e:
                self.refresh()
                self.reset()
                self.signal(reason(e), "error")
                self.launching = False
                return
            done(value)
            self.launching = False

        poll()

    def install(self):
        if (self.busy or getattr(self, "choosing_location", False) or not self.accepts_location()
                or not self.plan or (self.compact and self.show_list)):
            return
        # Consume the checked plan before starting. Keep the form on
        # failure, but require a fresh check for this same package/location.
        plan, self.plan = self.plan, None
        self.retry_plan = plan
        requested = self.shortcut.get()
        deb_mode = plan.source.lower().endswith(".deb")
        self.signal("正在校验并写入所选分区，请不要断开存储设备。", "accent")

        def complete(_):
            self.shortcut.set(False)
            self.location.set("")
            self.source.set("")
            self.draw_icon(plan.manifest.get("icon", store.DEFAULT_ICON))
            self.meta.set(plan.manifest["id"])
            self.refresh(plan.manifest["id"])
            self.name.set(plan.manifest["name"] + ("  ·  已便携安装" if deb_mode else "  ·  已安装"))
            self.summary.config(text=("用 MayOS 终端运行；没有安装 Debian 系统包。"
                                      if deb_mode else "下一次安装请重新选择便携包和目标位置。"))
            self.space.delete("all")
            self.volume("已安装到 " + display(os.path.join(plan.destination.path, plan.manifest["id"])))
            if requested:
                try:
                    store.create_shortcut(plan.manifest["id"])
                except (OSError, ValueError) as e:
                    self.signal("已安装，但未创建快捷方式：" + reason(e), "error")
                    return
            self.signal("已安装并创建桌面快捷方式。" if requested else "安装完成，未创建快捷方式。", "success")

        self.perform(lambda: store.install(plan), complete)

    def refresh(self, preferred=None):
        if self.busy:
            return
        selected = self.listing.curselection()
        if preferred is None and selected and selected[0] < len(self.installed):
            preferred = self.installed[selected[0]][0]
        self.installed.clear()
        self.cli_ids.clear()
        self.list_titles.clear()
        self.listing.delete(0, "end")
        try:
            keys = store.entries()
        except (OSError, ValueError) as e:
            self.select()
            self.detail.config(text=reason(e))
            self.skin.paint(self.detail, fg="error")
            return
        for key in keys:
            try:
                reg = store.load(key)
                m = reg.manifest
                if reg.kind == "deb":
                    self.cli_ids.add(key)
                item = f"{m['name']}   {m['version']}"
                with store.opened(reg):
                    pass
                detail = display(os.path.join(reg.location, key))
                valid = True
            except (OSError, ValueError) as e:
                item, detail, valid = key + "  ·  不可用", reason(e), False
            self.installed.append((key, detail, valid))
            self.list_titles.append(item)
            self.listing.insert("end", ellipsize(item, max(20, self.listing.winfo_width()-17), self.list_measure))
        self.count.configure(text=f"已安装 · {len(keys)}")
        if keys:
            pos = keys.index(preferred) if preferred in keys else 0
            self.listing.selection_set(pos)
            self.listing.see(pos)
        self.select()

    def fit_list(self, event):
        if not self.list_titles or event.width < 20:
            return
        at = self.listing.curselection()
        scroll = self.listing.yview()[0]
        self.listing.delete(0, "end")
        self.listing.insert("end", *(ellipsize(item, event.width-17, self.list_measure) for item in self.list_titles))
        if at:
            self.listing.selection_set(at[0])
            self.listing.activate(at[0])
        self.listing.yview_moveto(scroll)

    def select(self, *_):
        selection = self.listing.curselection()
        if selection:
            _, detail, valid = self.installed[selection[0]]
            self.detail.configure(text="安装目录（可选中复制）" if valid else detail)
            self.detail_path.set(detail if valid else "")
            self.path_view.xview_moveto(1)
        else:
            valid = False
            self.detail_path.set("")
            self.detail.configure(text="尚未安装应用")
        self.skin.paint(self.detail, fg="error" if selection and not valid else "muted")
        self.path_view.configure(state="readonly" if valid else "disabled")
        cli = bool(selection and self.installed[selection[0]][0] in self.cli_ids)
        self.run.configure(text="显示 MayOS 终端命令" if cli else "启动所选应用",
                           state="normal" if valid and not self.busy else "disabled")
        self.impact.configure(state="normal" if selection and not self.busy else "disabled")
        if hasattr(self,"recover_removed"):
            self.recover_removed.configure(state="disabled" if self.busy else "normal")
        if selection and not valid:
            self.reconnect.configure(state="disabled" if self.busy else "normal")
            self.reconnect.pack(side="bottom", fill="x", pady=(SPACE, 0), before=self.run_status)
        else:
            self.reconnect.pack_forget()

    def review_removal(self):
        at = self.listing.curselection()
        if self.busy or not at or at[0] >= len(self.installed):
            return
        key = self.installed[at[0]][0]
        self.launching = True
        self.signal("正在只读核对应用文件和快捷方式…", "accent")

        def inspect():
            try:
                return store.preview_removal(key), None
            except (OSError, ValueError) as exc:
                return None, exc

        def ready(result):
            impact, error = result
            if error is not None:
                self.signal("无法预览：" + reason(error), "error")
            else:
                self.signal("预览完成，未更改任何文件。")
                self.root.after_idle(self.removal_sheet, impact)

        self.perform(inspect, ready)

    def removal_sheet(self, impact):
        skin = self.skin
        sheet = Sheet(self.root, skin, "管理安装 · 卸载预览", "MayOSRemovalImpact",
                      580, 405, (460, 390), self.impact)
        win = sheet.win
        title = NameLabel(win, skin, role="accent", font_spec=SUBHEAD)
        title.set(impact.name)
        title.pack(fill="x", padx=INSET, pady=(14, 6))

        def path_row(label, path):
            skin.label(win, label, role="muted", font=SMALL).pack(fill="x", padx=INSET, pady=(5, 2))
            value = tk.StringVar(master=win, value=display(path))
            field = skin.entry(win, textvariable=value, state="readonly", width=1)
            field._path_value = value
            field.pack(fill="x", padx=INSET)
            field.xview_moveto(1)

        if impact.location is not None:
            path_row("登记的应用目录", impact.location)
        else:
            skin.label(win, "登记的路径无效，无法核对。", role="error", font=SMALL).pack(fill="x", padx=INSET)
        if impact.status == "verified":
            message = f"目录内有 {len(impact.files)} 个文件与应用清单一致。"
            if impact.plan is not None:
                message += f" 程序及版权文件共 {impact.plan.size:,} 字节。"
        elif impact.status == "unavailable":
            message = "无法核对原安装位置。若原分区未挂载，请接回后再查看；应用文件范围未知。"
        else:
            message = "目录内容无法与清单完整核对（可能有额外、修改或缺失的文件）；范围未知。"
        skin.label(win, message, role="muted", font=SMALL, wraplength=412).pack(fill="x", padx=INSET, pady=(7, 3))
        if impact.shortcut is not None:
            path_row("已核对的桌面快捷方式", impact.shortcut)
        else:
            skin.label(win, "未找到可核对的桌面快捷方式。", role="muted", font=SMALL).pack(fill="x", padx=INSET)
        actions = skin.panel(win)
        actions.pack(side="bottom", fill="x", padx=INSET, pady=SPACE)
        close = skin.button(actions, "关闭", sheet.close)
        close.pack(side="right")
        plan = impact.plan
        if plan is not None:
            text = ("确认后从已安装列表移除；原程序、登记" + ("和上述快捷方式" if plan.with_link else "")
                    + "在各自目录暂存。不会释放空间。可撤销，也可稍后从“找回暂存的安装”恢复。")
            def accept():
                if self.busy: return
                sheet.close()
                self.change_install_state(plan)
            skin.button(actions, "确认卸载并保留副本", accept).pack(side="left")
        else:
            text = impact.blocked or "仅供查看；来源或内容无法完整核对时，不会移动任何文件。"
        skin.label(win, text, role="muted", font=SMALL, wraplength=425).pack(fill="x", padx=INSET, pady=(8, 4))
        sheet.present(close)  # Enter / Escape never approves the destructive-looking action.

    def change_install_state(self, plan, *, undo=False):
        if self.busy: return
        self.launching = True
        self.signal("正在复核并恢复安装…" if undo else "正在复核登记、安装目录与快捷方式…", "accent")
        def changed(_):
            self.refresh(plan.app_id if undo else None)
            if undo:
                self.signal(plan.name + " 已恢复原安装位置和登记。", "success")
            else:
                self.signal(plan.name + " 已从已安装列表移除，文件仍在暂存。", "success")
                self.root.after_idle(self.retired_sheet, plan)
        self.perform(lambda: store.retire(plan, undo=undo), changed)

    def find_removed(self):
        if self.busy: return
        self.launching = True
        self.signal("正在只读检查本机登记的暂存安装…")
        def found(plans):
            if not plans:
                self.signal("没有可安全恢复的暂存安装。若原分区未挂载、文件已更改或原位置已占用，请先检查。")
            else:
                self.root.after_idle(self.retired_sheet, plans[0], plans, 0)
        self.perform(store.saved_installs,found)

    def retired_sheet(self, plan, choices=(), index=0):
        s = self.skin
        title = "找回暂存的安装" if choices else "已卸载 · 保留副本"
        sheet = Sheet(self.root,s,title,"MayOSRemoved",585,325,(455,310),self.impact)
        w = sheet.win
        heading = (f"{plan.name}  ·  {index+1}/{len(choices)}" if choices else plan.name + " 已卸载")
        s.label(w,heading,font=SUBHEAD).pack(fill="x",padx=INSET,pady=(14,6))
        s.label(w,"原安装位置：" + display(os.path.join(plan.location,plan.app_id)),role="muted",
                font=SMALL,wraplength=440).pack(fill="x",padx=INSET,pady=(0,5))
        s.label(w,"本次安装的暂存路径（可复制）",role="muted",font=SMALL).pack(fill="x",padx=INSET)
        var = tk.StringVar(master=w,value=plan.backup_path())
        field = s.entry(w,textvariable=var,state="readonly",width=1); field._path_value = var
        field.pack(fill="x",padx=INSET,pady=(3,7)); field.xview_moveto(1)
        s.label(w,"保留副本不会释放存储空间。现在可以撤销；如果原位置已被占用，则不会覆盖。",
                role="muted",font=SMALL,wraplength=435).pack(fill="x",padx=INSET,pady=SPACE)
        bar = s.panel(w); bar.pack(side="bottom",fill="x",padx=INSET,pady=SPACE)
        def restore():
            if self.busy: return
            sheet.close()
            self.change_install_state(plan,undo=True)
        s.button(bar,"确认恢复到原位置" if choices else "撤销本次卸载",restore).pack(side="left")
        def page(step):
            nxt = index + step
            if 0 <= nxt < len(choices):
                sheet.close()
                self.retired_sheet(choices[nxt],choices,nxt)
        if len(choices)>1:
            s.button(bar,"上一项",lambda:page(-1),state="normal" if index else "disabled").pack(side="left")
            s.button(bar,"下一项",lambda:page(1),state="normal" if index+1<len(choices) else "disabled").pack(side="left")
        close = s.button(bar,"完成",sheet.close); close.pack(side="right")
        sheet.present(close)

    def find_original(self):
        at = self.listing.curselection()
        if self.busy or not at or self.installed[at[0]][2]:
            return
        if self.compact and not self.show_list:
            self.toggle_view()
            return
        key = self.installed[at[0]][0]
        self.launching = True
        self.signal("正在验证原分区、签名和应用文件…", "accent")
        def check():
            # The list may still mark the app unavailable after its original
            # volume has returned at the same path. Verify without relinking.
            registration = store.load(key)
            with ExitStack() as scope:
                try:
                    root = scope.enter_context(store.opened(registration))
                except (OSError, store.Problem):
                    return False, store.prepare_reconnect(key)
                with store.verified(root, registration.manifest):
                    return True, None

        def ready(result):
            same_location, plan = result
            if not same_location:
                self.root.after_idle(self.confirm_original, plan)
                return
            self.refresh(key)
            if any(app_id == key and valid for app_id, _, valid in self.installed):
                self.signal("已在原位置找到并验证应用。安装登记和快捷方式未更改。", "success")
            else:
                self.signal("原分区又不可用。请重新连接后刷新。", "error")

        self.perform(check, ready)

    def confirm_original(self, plan):
        skin = self.skin
        sheet = Sheet(self.root, skin, "重新连接原分区", "MayOSReconnect", 530, 305,
                      (430, 295), self.listing)
        win = sheet.win
        skin.label(win, "重新连接原分区", font=SUBHEAD).pack(fill="x", padx=INSET, pady=(14, 4))
        title = NameLabel(win, skin, role="accent")
        title.pack(fill="x", padx=INSET, pady=(0, 4))
        title.set(plan.name + "  ·  原卷、目录、签名和文件均已核对")
        paths = []
        for label, path in (("原安装位置", plan.original), ("新挂载位置", plan.destination)):
            skin.label(win, label, role="muted", font=SMALL).pack(fill="x", padx=INSET, pady=(4, 2))
            paths.append(tk.StringVar(value=path))
            field = skin.entry(win, textvariable=paths[-1], state="readonly", width=1)
            field.pack(fill="x", padx=INSET)
        actions = skin.panel(win)
        actions.pack(side="bottom", fill="x", padx=INSET, pady=SPACE)
        skin.label(win, "只更新登记路径，不会移动文件或启动应用。", role="muted",
                   font=SMALL).pack(fill="x", padx=INSET, pady=(9, 0))
        confirmed = False

        def accept(*_):
            nonlocal confirmed
            confirmed = True
            return sheet.close()

        cancel = skin.button(actions, "取消", sheet.close)
        cancel.pack(side="left")
        ok = skin.button(actions, "重新连接", accept, primary=True)
        ok.pack(side="right")
        win.bind("<Control-Return>", accept)
        sheet.present(cancel)
        self.root.wait_window(win)
        self.launching = True
        if not confirmed:
            self.signal("已取消，安装位置未变。")
            self.launching = False
            return
        self.signal("正在复核并更新登记…", "accent")

        def connected(_):
            self.refresh(plan.app_id)
            self.signal("已重新连接，原快捷方式仍可使用。", "success")

        self.perform(lambda: store.reconnect(plan), connected)

    def launch(self):
        if self.busy or self.run.instate(["disabled"]):
            return
        if self.compact and not self.show_list:
            self.toggle_view()
            return
        key = self.installed[self.listing.curselection()[0]][0]
        self.launching = True
        self.signal("正在复查分区和文件…", "accent")

        def started(child):
            self.children.append(child)
            self.signal("文件验证通过，已启动应用。", "success")

        if key in self.cli_ids:
            def show(path):
                sheet = Sheet(self.root, self.skin, "MayOS 终端命令", "MayOSDebCommand",
                              570, 220, (438, 190), self.run)
                field = terminal_command_card(sheet.win, self.skin, path, sheet.close)
                sheet.present(field)
                self.signal("命令路径已复核；程序没有运行。", "success")
            self.perform(lambda: store.deb_command_path(store.load(key)), show)
        else:
            self.perform(lambda: store.launch(key), started)


def main(argv):
    store.unprivileged()
    if len(argv) == 2 and argv[0] in ("--shortcut", "--launch-id"):
        path = argv[1] if argv[0] == "--shortcut" else None
        app_id = os.path.basename(path).removesuffix(".maylink") if path else argv[1]
        try:
            registration = store.shortcut_registration(app_id, path)
            if registration.kind == "deb":
                command = store.deb_command_path(registration)
                root = setup("MayOS Portable Apps", "570x220", (438, 190), icon_name="Portable")
                root.title("MayOS 终端命令")
                skin = NativeStyle(root)
                field = terminal_command_card(root, skin, command, root.destroy)
                field.focus_set()
                root.mainloop()
                return 0
            return store.launch(app_id).wait()
        except (OSError, ValueError) as e:
            from tkinter import messagebox
            messagebox.showerror("无法启动应用", reason(e))
            return 1
    if argv and (argv[0] != "--open" or len(argv)>2):
        return 2
    root = setup("MayOS Portable Apps", "866x502", (558, 432), icon_name="Portable")
    root.title("MayOS Package Installer")
    app = Portable(root)
    if len(argv) == 2:
        app.source.set(display(argv[1]))
        app.src.xview_moveto(1)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
