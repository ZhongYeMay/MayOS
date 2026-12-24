#!/usr/bin/python3 -I
"""MayOS Devices. Unprivileged read-only PCI / USB / SDIO inventory."""
import ctypes as c
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
from mayos_ui import setup, AppMenu
from mayos_widgets import NativeStyle, NameLabel, Sheet, SMALL, HEADING, SUBHEAD, BODY

KINDS = ("存储控制器", "网络控制器", "Wi-Fi", "显示适配器", "音频设备",
         "输入设备", "摄像头", "USB 控制器", "蓝牙", "其他设备")
STALE = "读取失败，已清空上次的结果。按 F5 重试。"


def load_probe():
    lib = c.CDLL(str(APP / "device-probe.so"))
    for name, args in (("may_devices", [c.c_char_p, c.c_size_t]),
                       ("may_watch", []), ("may_changed", [c.c_int])):
        fn = getattr(lib, name)
        fn.argtypes = args
        fn.restype = c.c_int
    return lib


def snapshot(lib):
    buf = c.create_string_buffer(65536)
    length = lib.may_devices(buf, len(buf))
    if length < 0 or length >= len(buf):
        raise ValueError("invalid inventory size")
    packet = json.loads(buf.raw[:length])
    if packet["v"] != 1 or len(packet["devices"]) > 128:
        raise ValueError("unknown inventory")
    return packet


def identity(d):
    return d["key"], d["bus"], d["model"]


def name(d):
    label = KINDS[d["kind"]]
    return "USB 存储" if d["bus"] == "USB" and d["kind"] == 0 else label


def state(d):
    if d["firmware"]:
        return "缺少固件", "error", "内核记录了固件加载失败，且没有可用的网络接口。请查看设置中的 Wi-Fi 兼容助手。"
    if d["transport"]:
        return "仅总线已绑定", "accent", "已找到传输驱动，还不能确认功能驱动是否可用。"
    if d["binding"] == 2:
        return "已绑定", "success", "Linux 内核已关联这个驱动。请在相应应用中测试设备的实际功能。"
    if d["binding"] != 1:
        return "状态未知", "muted", "暂时无法读取驱动状态。可稍后重新检测。"
    if not d["trusted"]:
        return "未绑定", "muted", "当前系统、内核版本或设备标识与兼容目录不匹配，已停用驱动推荐。"
    if d["hint"] == 1:
        return "有可选驱动", "accent", "系统盘中没有匹配的模块文件。可在「设置 › 硬件兼容性 › 驱动光盘」中核验并按需安装。"
    if d["hint"] == 2:
        return "模块未绑定", "accent", "已找到匹配的模块文件，但尚未绑定。请检查内核日志或设备连接。"
    if d["hint"] == 3:
        return "模块待核实", "muted", "未能确认本机模块文件状态，暂不推荐安装。"
    return "无匹配项", "muted", "本版驱动光盘没有对应模块。设备可能由系统内置驱动管理。"


def matches(d, query):
    words = (name(d), d["model"], d["driver"], d["candidate"], d["bus"], state(d)[0])
    return all(q in " ".join(words).lower() for q in query.lower().split())


# Public summary is a separate, small allowlist. Never serialize the inventory,
# raw kernel labels, sysfs instance key, alias, product text, or log lines.
# Names mirror the checked-in HP5 pn_modules[]; regression tests pin this set.
HP5_MODULES = frozenset("""
adm8211 amdgpu ar5523 at76c50x_usb ath10k_pci ath10k_usb ath11k_pci ath12k ath5k ath6kl_sdio
ath6kl_usb ath9k ath9k_htc brcmfmac carl9170 i915 ipw2200 iwl3945 iwl4965 iwlwifi libertas_sdio
libertas_tf_usb mt7601u mt7615e mt7663u mt76x0e mt76x0u mt76x2e mt76x2u mt7915e mt7921e mt7921u
mt7925e mt7925u mt7996e mwifiex_pcie mwifiex_sdio mwifiex_usb mwl8k nouveau p54pci p54usb
radeon rsi_usb rt2400pci rt2500pci rt2500usb rt2800pci rt2800usb rt61pci rt73usb rtl8187
rtl8188ee rtl818x_pci rtl8192ce rtl8192cu rtl8192de rtl8192ee rtl8192se rtl8723ae rtl8723be
rtl8821ae rtl8xxxu rtw88_8723cs rtw88_8723de rtw88_8723ds rtw88_8723du rtw88_8821ce
rtw88_8821cs rtw88_8821cu rtw88_8822be rtw88_8822bs rtw88_8822bu rtw88_8822ce rtw88_8822cs
rtw88_8822cu rtw89_8851be rtw89_8852ae rtw89_8852be rtw89_8852bte rtw89_8852ce rtw89_8922ae
snd_acp_pci snd_ad1889 snd_ali5451 snd_als300 snd_als4000 snd_asihpi snd_atiixp
snd_atiixp_modem snd_au8810 snd_au8820 snd_au8830 snd_azt3328 snd_bcd2000 snd_bt87x snd_ca0106
snd_cmipci snd_cs4281 snd_cs46xx snd_ctxfi snd_darla20 snd_darla24 snd_echo3g snd_emu10k1
snd_emu10k1x snd_ens1370 snd_ens1371 snd_es1938 snd_es1968 snd_fm801 snd_gina20 snd_gina24
snd_hda_intel snd_hdsp snd_hdspm snd_ice1712 snd_ice1724 snd_indigo snd_indigodj snd_indigodjx
snd_indigoio snd_indigoiox snd_intel8x0 snd_intel8x0m snd_korg1212 snd_layla20 snd_layla24
snd_lola snd_lx6464es snd_maestro3 snd_mia snd_mixart snd_mona snd_nm256 snd_oxygen
snd_pci_acp3x snd_pci_acp5x snd_pci_acp6x snd_pci_ps snd_pcxhr snd_riptide snd_rme32 snd_rme96
snd_rme9652 snd_rn_pci_acp3x snd_rpl_pci_acp6x snd_soc_avs snd_sof_amd_rembrandt
snd_sof_pci_intel_apl snd_sof_pci_intel_cnl snd_sof_pci_intel_icl snd_sof_pci_intel_lnl
snd_sof_pci_intel_mtl snd_sof_pci_intel_ptl snd_sof_pci_intel_skl snd_sof_pci_intel_tgl
snd_sof_pci_intel_tng snd_sonicvibes snd_trident snd_ua101 snd_usb_6fire snd_usb_audio
snd_usb_caiaq snd_usb_hiface snd_usb_pod snd_usb_podhd snd_usb_toneport snd_usb_us122l
snd_usb_usx2y snd_usb_variax snd_via82xx snd_via82xx_modem snd_virtuoso snd_vx222 snd_ymfpci
usb8xxx wil6210 xe zd1211rw
""".split())
PUBLIC_DRIVERS = HP5_MODULES | frozenset("""
ahci ata_piix nvme virtio-pci virtio_blk virtio_net virtio_gpu virtio_scsi
virtio_balloon virtio_console virtio_rng virtio_input virtiofs vmw_vmci
vmwgfx bochs bochs-drm vga qxl xhci_hcd ehci-pci uhci_hcd ohci-pci
usb-storage uas usbhid uvcvideo btusb cdc_acm cdc_ether r8152 e1000
e1000e r8169 igc igb ixgbe tg3 snd-hda-intel snd-usb-audio
""".split())
KINDS_EN = ("Storage controller", "Network controller", "Wi-Fi", "Display adapter",
            "Audio device", "Input device", "Camera", "USB controller", "Bluetooth", "Other")
STATE_EN = {
    "缺少固件": "Firmware load failed", "仅总线已绑定": "Transport only",
    "已绑定": "Driver bound", "状态未知": "Binding unknown",
    "未绑定": "Unbound; catalog not verified",
    "有可选驱动": "Unbound; optional driver candidate",
    "模块未绑定": "Matching module present, not bound",
    "模块待核实": "Module availability unknown",
    "无匹配项": "No match in this catalog",
}


def device_summary(d, *, partial=False, english=False):
    """Snapshot of a single selected interface, not an installation verdict."""
    def text(zh, en):
        return en if english else zh

    for k, limit in (("kind", len(KINDS)), ("binding", 3), ("hint", 4),
                     ("trusted", 2), ("transport", 2), ("firmware", 2), ("multiple", 2)):
        if type(d.get(k)) is not int or not 0 <= d[k] < limit:
            raise ValueError("bad device flags")
    bus, model = d.get("bus"), d.get("model")
    if (bus not in ("PCI", "USB", "SDIO") or not isinstance(model, str)
            or not re.fullmatch("[a-fA-F0-9]{4}:[a-fA-F0-9]{4}", model)):
        raise ValueError("bad hardware ID")
    # A firmware diagnosis needs the probe's verified single-adapter evidence.
    # For inconsistent or partial rows, report the lower-confidence state.
    if d["firmware"] and (not d["trusted"] or partial or d["kind"] != 2
                         or bus != "PCI" or not model.lower().startswith("8086:")):
        d = dict(d, firmware=0)
    if d["transport"] and d["binding"] != 2:
        raise ValueError("inconsistent transport")
    label = state(d)[0]
    kind = "USB storage" if bus == "USB" and d["kind"] == 0 else KINDS_EN[d["kind"]]
    lines = ["MayOS · " + text(name(d), kind),
             text("硬件 ID", "Hardware ID") + ": " + bus + " " + model.lower(),
             text("状态", "Status") + ": " + text(label, STATE_EN[label])]
    if d["binding"] == 2:
        driver = d.get("driver")
        value = driver if isinstance(driver, str) and driver in PUBLIC_DRIVERS else text("名称已省略", "Name omitted")
        field = text("总线驱动", "Transport driver") if d["transport"] else text("内核驱动", "Kernel driver")
        lines.append(field + ": " + value)
    elif d["binding"] == 1 and d["trusted"] and d["hint"] and not d["firmware"]:
        module = d.get("candidate")
        if d["multiple"]:
            value = text("多个匹配项", "Multiple matches")
        elif isinstance(module, str) and module in HP5_MODULES:
            value = module
        else:
            value = text("名称已省略", "Name omitted")
        lines.append(text("HP5 候选模块", "HP5 candidate") + ": " + value)
    if partial:
        lines.append(text("部分设备信息不可读。", "Some device information was unavailable."))
    lines.append(text("仅反映检测状态，未测试设备功能。", "Detection only. Device function not tested."))
    return "\n".join(lines)


class SummarySheet(Sheet):
    """Pin a visible snapshot. A newly selected device must never replace it."""
    def __init__(self, owner, row):
        super().__init__(owner.root, owner.skin, "设备摘要", "MayOSDeviceSummary",
                         490, 320, (436, 304), owner.report)
        self.owner, self.row = owner, row.copy()
        self.partial, self.english, self.expired = owner.partial, False, False
        win, skin = self.win, owner.skin
        box = skin.panel(win)
        box.pack(fill="both", expand=True, padx=18, pady=16)
        header = skin.panel(box)
        header.pack(fill="x")
        self.lang = skin.button(header, "English", self.translate)
        self.lang.pack(side="right")
        self.heading = skin.label(header, font=SUBHEAD)
        self.heading.pack(side="left")
        footer = skin.panel(box)
        footer.pack(side="bottom", fill="x")
        self.copy = skin.button(footer, "复制到剪贴板", self.copy_now, primary=True)
        self.copy.pack(side="right")
        self.dismiss = skin.button(footer, "关闭", self.close)
        self.dismiss.pack(side="right", padx=10)
        self.notice = skin.label(box, role="muted", font=SMALL, wraplength=388, height=2)
        self.notice.pack(side="bottom", fill="x", pady=6)
        body = skin.panel(box, surface=True)
        body.pack(fill="both", expand=True, pady=(12, 0))
        self.preview = skin.label(body, surface=True, wraplength=364)
        self.preview.pack(fill="both", expand=True, padx=14, pady=6)
        body.bind("<Configure>", lambda e: self.preview.configure(wraplength=max(240, e.width - 30)))
        self.render()

    def translate(self):
        self.english = not self.english
        self.render()

    def render(self):
        en = self.english
        self.lang.configure(text="简体中文" if en else "English")
        self.heading.configure(text="Device summary" if en else "设备摘要")
        self.dismiss.configure(text="Close" if en else "关闭")
        self.copy.configure(text="Copy to clipboard" if en else "复制到剪贴板")
        self.notice.configure(text=("Only this preview is copied. No serial numbers or logs. No upload."
                                    if en else "只复制上面的内容，不含序列号和日志，不会自动上传。"))
        self.owner.skin.paint(self.notice, fg="muted")
        try:
            self.value = device_summary(self.row, partial=self.partial, english=en)
        except ValueError:
            self.expired = True
            self.value = ""
        self.preview.configure(text=self.value)
        self.sync()

    def sync(self):
        current = self.owner.selected()
        if self.row != current or self.partial != self.owner.partial:
            self.expired = True
        if self.expired:
            self.copy.state(["disabled"])
            self.preview.configure(text="")
            self.notice.configure(text=("Device data changed. Close and reopen this preview."
                                       if self.english else "设备信息已变化或不可用。请关闭后重新查看。"))
            self.owner.skin.paint(self.notice, fg="error")
        else:
            self.copy.state(["disabled" if self.owner.scanning() else "!disabled"])

    def copy_now(self):
        self.sync()
        if self.copy.instate(["disabled"]):
            return
        try:
            self.owner.root.clipboard_clear()
            self.owner.root.clipboard_append(self.value)
        except tk.TclError:
            self.notice.configure(text="Clipboard unavailable." if self.english else "无法使用剪贴板。")
            self.owner.skin.paint(self.notice, fg="error")
            return
        self.notice.configure(text="Copied. Paste before closing Device Manager." if self.english
                              else "已复制。请在关闭设备管理器前粘贴。")
        self.owner.skin.paint(self.notice, fg="success")

    def close(self, *_):
        self.owner.sheet = None
        return super().close()


class Devices:
    def __init__(self, root):
        self.root = root
        self.skin = skin = NativeStyle(root)
        self.lib, self.fd = None, -1
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="devices")
        self.pending, self.closed = None, False
        self.next_scan = self.second = self.deadline = 0
        self.previous, self.selection = None, None
        self.await_selection = False
        self.partial, self.sheet = False, None
        self.all_rows, self.rows = [], []
        self.changed = ""
        self.menu = AppMenu(root, REFRESH=self.rescan)

        page = skin.panel(root)
        page.pack(fill="both", expand=True, padx=20, pady=16)
        header = skin.panel(page)
        header.pack(fill="x", pady=(0, 12))
        self.refresh = skin.button(header, "重新检测", self.rescan, primary=True)
        self.refresh.pack(side="right")
        self.report = skin.button(header, "设备摘要", self.show_summary)
        self.report.pack(side="right", padx=(0, 8))
        self.report.state(["disabled"])
        skin.label(header, "本机设备", font=HEADING).pack(side="left")
        self.summary = skin.label(header, "正在读取硬件…", role="muted")
        self.summary.pack(side="left", padx=14)
        footer = skin.panel(page)
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        self.status = skin.label(footer, "正在启动…", role="muted", font=SMALL)
        self.status.pack(side="left")
        skin.label(footer, "只读检测  ·  不会自动安装驱动", role="muted", font=SMALL).pack(side="right")

        column = skin.panel(page)
        column.pack(side="left", fill="both", expand=True, padx=(0, 16))
        search = skin.panel(column)
        search.pack(fill="x", pady=(0, 8))
        skin.label(search, "搜索", role="muted").pack(side="left", padx=(0, 8))
        self.query = tk.StringVar()
        self.search = skin.entry(search, textvariable=self.query, width=10)
        self.search.pack(side="left", fill="x", expand=True)
        self.clear = skin.button(search, "清除", self.empty)
        self.clear.pack(side="right", padx=(8, 0))

        self.listing = skin.listing(column, width=12, height=8)
        self.listing.configure(font=("DejaVu Sans", -15), activestyle="underline")
        bar = skin.scrollbar(column, command=self.listing.yview)
        self.listing.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.listing.pack(side="left", fill="both", expand=True)
        self.listing.bind("<<ListboxSelect>>", self.choose)
        self.listing.bind("<Return>", self.choose)
        self.listing.bind("<Control-Shift-C>", self.show_summary)

        details = skin.panel(page, surface=True, width=355)
        details.pack(side="right", fill="both", expand=True)
        details.pack_propagate(False)
        self.details = details
        def field(text="", role="ink", typeface=BODY, pad=3):
            label = skin.label(details, text, surface=True, role=role, font=typeface)
            label.pack(fill="x", padx=16, pady=pad)
            return label
        field("设备详情", "muted", SMALL, (16, 4))
        self.label = field("请选择设备", "ink", SUBHEAD)
        self.state = field("", "accent", SUBHEAD, (2, 12))
        self.values = []
        for label in ("硬件 ID", "连接总线", "内核驱动", "可选模块"):
            line = skin.panel(details, surface=True)
            line.pack(fill="x", padx=16, pady=4)
            skin.label(line, label, width=10, role="muted", surface=True).pack(side="left")
            value = NameLabel(line, skin, font_spec=BODY)
            value.pack(side="left", fill="x", expand=True)
            self.values.append(value)
        self.note = field("", "ink", BODY, (14, 2))
        details.bind("<Configure>", lambda e: self.note.configure(wraplength=max(180, e.width - 36)))
        self.query.trace_add("write", lambda *_: self.reset_filter())
        self.search.bind("<Return>", self.focus_list)
        self.search.bind("<Down>", self.focus_list)
        for sequence in ("<Control-r>", "<F5>"):
            root.bind(sequence, self.rescan)
        root.bind("<Control-f>", self.find)
        root.bind("<Escape>", self.escape)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.clear.state(["disabled"])
        root.after(80, self.focus_list)
        self.loop()

    def selected(self):
        index = self.listing.curselection()
        return self.rows[index[0]] if index and index[0] < len(self.rows) else None

    def scanning(self):
        return self.closed or self.pending is not None or bool(self.deadline or self.second)

    def sync_summary(self):
        ready = self.selected() is not None and not self.scanning()
        self.report.state(["!disabled" if ready else "disabled"])
        if self.sheet:
            self.sheet.sync()

    def show_summary(self, *_):
        row = self.selected()
        if row and not self.scanning() and self.sheet is None:
            self.sheet = SummarySheet(self, row)
            self.sheet.present(self.sheet.copy)
        return "break"

    def focus_list(self, *_):
        self.listing.focus_set()
        return "break"

    def find(self, *_):
        self.search.focus_set()
        self.search.selection_range(0, "end")
        return "break"

    def empty(self):
        self.query.set("")
        self.focus_list()

    def escape(self, *_):
        if self.query.get() or self.root.focus_get() is self.search:
            self.empty()
        else:
            self.close()
        return "break"

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def rescan(self, *_):
        self.next_scan = 0
        return "break"

    def loop(self):
        if self.closed:
            return
        now = time.monotonic()
        if not self.lib and now >= self.next_scan:
            try:
                self.lib = load_probe()
                self.fd = self.lib.may_watch()
            except (OSError, AttributeError):
                self.present(None)
                self.next_scan = now + 3
        if self.fd >= 0 and self.lib.may_changed(self.fd):
            # Coalesce a USB interface storm, then allow drivers to settle.
            if not self.deadline:
                self.deadline = now + .32
            self.second = now + 1.4
        if self.deadline and now >= self.deadline:
            self.deadline = self.next_scan = 0
        if self.second and now >= self.second:
            self.second = self.next_scan = 0
        if self.pending and self.pending.done():
            try:
                data = self.pending.result()
            except (OSError, ValueError, KeyError, TypeError):
                data = None
            self.pending = None
            self.refresh.state(["!disabled"])
            self.menu.update(REFRESH=True)
            self.present(data)
        if self.lib and now >= self.next_scan and not self.pending:
            self.pending = self.pool.submit(snapshot, self.lib)
            self.next_scan = now + (12 if self.fd >= 0 else 2.5)
            self.refresh.state(["disabled"])
            self.menu.update(REFRESH=False)
        self.sync_summary()
        self.root.after(120, self.loop)

    def present(self, data):
        if data is None:
            self.all_rows = []
            self.previous = None
            self.summary.configure(text="检测不可用")
            self.status.configure(text=STALE)
            self.skin.paint(self.status, fg="error")
            self.relist()
            return
        self.partial = bool(data["partial"])
        rows = data["devices"]
        old = {identity(d): d for d in self.all_rows}
        new = {identity(d): d for d in rows}
        if self.previous is not None and new != old:
            added = [d for d in rows if identity(d) not in old]
            gone = [d for d in self.all_rows if identity(d) not in new]
            if added and not gone:
                self.changed = "已接入：" + name(added[0]) if len(added) == 1 else f"新增 {len(added)} 个接口"
            elif gone and not added:
                self.changed = "已移除：" + name(gone[0]) if len(gone) == 1 else f"移除 {len(gone)} 个接口"
            else:
                self.changed = "设备状态已变化"
        live = "自动刷新" if self.fd >= 0 else "定时刷新"
        msg = self.changed or ("兼容目录未启用" if not data["abi"] else "PCI / USB / SDIO")
        self.status.configure(text=f"{live}  ·  " + ("部分信息不可读" if data["partial"] else msg))
        self.skin.paint(self.status, fg="error" if data["partial"] else "muted")
        if data == self.previous:
            return
        if self.selection is not None and self.selection not in new:
            # Refresh removed this selection. Do not choose another device for the user.
            self.selection = None
            self.await_selection = True
        self.previous = data
        self.all_rows = rows
        bound = sum(d["binding"] == 2 and not d["transport"] for d in rows)
        optional = sum(d["hint"] == 1 for d in rows)
        self.summary.configure(text=f"{len(rows)} 个接口    ·    {bound} 已绑定    ·    {optional} 可选驱动")
        self.relist()

    def reset_filter(self):
        self.clear.state(["!disabled"] if self.query.get() else ["disabled"])
        self.relist()

    def relist(self):
        self.rows = [d for d in self.all_rows if matches(d, self.query.get())]
        self.listing.delete(0, "end")
        index = None if self.await_selection else 0
        for i, d in enumerate(self.rows):
            if identity(d) == self.selection:
                index = i
            self.listing.insert("end", f' {name(d)}    ·    {d["model"]}    {state(d)[0]}')
        if self.rows and index is not None:
            self.listing.select_set(index)
            self.listing.activate(index)
            self.listing.selection_anchor(index)
            self.listing.see(index)
        self.choose()

    def choose(self, *_):
        d = self.selected()
        if d:
            self.selection = identity(d)
            self.await_selection = False
            label, color, note = state(d)
            self.label.configure(text=name(d))
            candidate = "多个候选" if d["multiple"] else d["candidate"]
            values = d["model"], d["bus"], d["driver"] or "—", candidate or "—"
        else:
            label, color, note = "", "muted", ""
            title = "请选择一个设备" if self.rows else (
                "没有匹配的设备" if self.all_rows else "暂无设备信息")
            self.label.configure(text=title)
            values = ("—",) * 4
        for widget, value in zip(self.values, values):
            widget.set(value)
        self.state.configure(text=label)
        self.skin.paint(self.state, fg=color)
        self.note.configure(text=note)
        self.sync_summary()


def main():
    if os.getuid() == 0 or os.getuid() != os.geteuid():
        return 1
    root = setup("MayOS Devices", "866x502", (690, 430), icon_name="Devices")
    title = "设备管理器"
    root.title(title)
    if hasattr(root, "mayos_titlebar"):
        root.mayos_titlebar.title = title
    Devices(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

