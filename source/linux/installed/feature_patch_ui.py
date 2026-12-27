#!/usr/bin/python3 -I
"""MayOS base Settings helper: local feature patch inspection only."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import unicodedata

VERIFIER = "/usr/bin/mayos-feature-patch"
MAX_REPLY = 16384
HEX = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,6})\.(?:0|[1-9][0-9]{0,6})\.(?:0|[1-9][0-9]{0,6})(?:(?:-pre|-beta\.)(?:0|[1-9][0-9]{0,6}))?")
FILES = {"usr/lib/mayos/apps/" + name + ".py" for name in (
    "mayos_pdf", "mayos_clock", "mayos_paint", "mayos_player", "mayos_portable",
    "mayos_devices", "mayos_ui", "mayos_theme_import", "mayos_media", "deb_preview", "mayos_widgets",
)}


class Refused(ValueError):
    """Safe UI refusal, no raw package paths or external output are shown."""


def verifier_ready():
    if os.getuid() == 0 or os.geteuid() == 0:
        return False
    try:
        for parent in ("/usr", "/usr/bin"):
            directory = os.lstat(parent)
            if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != 0 or directory.st_mode & 0o022:
                return False
        info = os.lstat(VERIFIER)
        return (stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1 and
                stat.S_IMODE(info.st_mode) == 0o755 and os.access(VERIFIER, os.X_OK))
    except OSError:
        return False


def object_once(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Refused("校验器返回了重复字段。")
        result[key] = value
    return result


def parse_report(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_REPLY:
        raise Refused("校验器返回了无效的结果。")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=object_once)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise Refused("无法读取校验器的结果。") from error
    if not isinstance(obj, dict) or set(obj) != {
        "schema_version", "status", "activation_allowed", "revision_checked_against_ledger",
        "manifest_sha256", "base_version", "from_revision", "to_revision", "changelog",
        "files", "payload_bytes",
    }:
        raise Refused("校验器返回了未知的状态结构。")
    if (type(obj["schema_version"]) is not int or obj["schema_version"] != 1 or
            obj["status"] != "verified-only" or obj["activation_allowed"] is not False or
            obj["revision_checked_against_ledger"] is not False):
        raise Refused("此界面只能读取未安装、未激活的校验结果。")
    digest, version, note = obj["manifest_sha256"], obj["base_version"], obj["changelog"]
    if (not isinstance(digest, str) or not HEX.fullmatch(digest) or
            not isinstance(version, str) or not VERSION.fullmatch(version) or
            not isinstance(note, str) or not 1 <= len(note) <= 256 or
            any(unicodedata.category(c).startswith("C") for c in note)):
        raise Refused("校验结果的基础版本、摘要或更新说明无效。")
    old, new, size = obj["from_revision"], obj["to_revision"], obj["payload_bytes"]
    if (type(old) is not int or type(new) is not int or not 0 <= old < new <= 1_000_000 or
            type(size) is not int or not 0 < size <= 16 * 1024 * 1024):
        raise Refused("校验结果的修订号或载荷大小无效。")
    paths = obj["files"]
    if (not isinstance(paths, list) or not 1 <= len(paths) <= len(FILES) or
            any(not isinstance(path, str) or path not in FILES for path in paths) or
            paths != sorted(set(paths))):
        raise Refused("校验结果包含未知或重复的应用文件。")
    return obj


# Match only diagnostics emitted verbatim by the fixed verifier. A local
# pathname or OS error can contain any words; neither is a compatibility result.
# These strings are recovery guidance, not additional verification decisions.
REASONS = {
    "path outside feature-patch application allowlist": (
        "超出应用补丁范围", "此包包含不在应用补丁清单内的项目。若更新涉及桌面、驱动或固定依赖，"
        "请使用单独发布并验证的基础系统更新；不要改名或强行安装此包。"),
    "feature patch targets a different system release": (
        "基础版本不匹配", "请选择适用于本机系统版本的官方补丁；不要跳过基础版本检查。"),
    "installed application digest does not match patch base": (
        "应用起点不匹配", "本机应用文件不是此补丁所需的版本。请选择与已安装版本匹配的官方补丁。"),
    "unsupported feature-patch architecture": (
        "补丁架构不匹配", "此通道只支持 x86_64 应用补丁。请选择对应架构的官方包。"),
    "unsupported feature-patch edition": (
        "补丁版本类型不匹配", "此通道只支持 MayOS Linux64 标准版的应用补丁。请核对包的版本类型。"),
    "unsupported feature-patch format": (
        "补丁格式不支持", "此校验器不支持该功能补丁格式。请选择当前系统支持的 .maypatch。"),
    # Previous shipped verifier did not distinguish these three checks.
    "wrong format, architecture or edition": (
        "补丁目标不匹配", "请核对包格式、体系结构及系统版本类型；当前校验器没有区分具体原因。"),
    "unsupported host architecture": (
        "本机架构不支持", "此应用补丁通道只支持 x86_64。此提示不代表补丁签名已通过。"),
    "this edition does not support feature patch verification": (
        "本机没有此通道", "此版本类型没有应用补丁通道。此提示不代表补丁签名已通过。"),
    "feature-patch trust key is not provisioned": (
        "未配置发布公钥", "基础系统没有独立的功能补丁发布公钥。请使用可信系统版本，不要导入包内密钥。"),
    "missing or invalid independent feature-patch Ed25519 key": (
        "本机发布公钥无效", "无法用基础系统的独立发布公钥校验补丁。请检查受信任的基础系统。"),
    "feature patch signature not accepted by trusted key": (
        "签名未通过", "此包未通过系统发布公钥的签名验证。不要安装。"),
    "invalid feature-patch container": (
        "文件格式不符", "需要 .maypatch 功能补丁；源码差异文件、ZIP 和系统镜像不是应用补丁。"),
    "invalid manifest length": (
        "补丁结构无效", "补丁头部长度无效。请重新获取发布方提供的原文件。"),
    "payload length or trailing bytes mismatch": (
        "载荷校验失败", "补丁长度与清单不符。请重新获取发布方提供的原文件。"),
    "candidate payload digest mismatch": (
        "载荷校验失败", "补丁内容与清单摘要不符。请重新获取发布方提供的原文件。"),
    "selected feature patch file not found": (
        "找不到所选文件", "文件可能已被移动或删除。请重新选择本地 .maypatch 文件。"),
}


class ReportedRefusal(Refused):
    def __init__(self, title, detail, *, comparison=False):
        super().__init__(detail)
        self.title = title + (" · 未比对" if comparison else " · 未安装")


def refusal(stderr, *, comparison=False):
    generic = Refused("没有可确认的兼容性诊断。请在 MayOS 终端查看只读校验器的错误。")
    if not isinstance(stderr, bytes) or len(stderr) > MAX_REPLY:
        return generic
    prefix = b"MayOS feature patch rejected: "
    if not stderr.startswith(prefix) or not stderr.endswith(b"\n"):
        return generic
    message = stderr[len(prefix):-1]
    try:
        known = REASONS.get(message.decode("ascii"))
    except UnicodeDecodeError:
        return generic
    return ReportedRefusal(*known, comparison=comparison) if known else generic


def _query_local(path, *, comparison):
    if not verifier_ready():
        raise Refused("系统校验器不可用，或当前不是普通用户。")
    if not isinstance(path, (str, os.PathLike)):
        raise Refused("请先选择本地 .maypatch 补丁文件。")
    path = Path(path)
    if not path.is_absolute() or path.suffix.lower() != ".maypatch":
        raise Refused("请选择本地 .maypatch 文件。")
    # Fixed absolute device-independent command, no shell or user-provided
    # option. The verifier opens and bounds the original selected file itself.
    try:
        result = subprocess.run([VERIFIER, "compare" if comparison else "verify", "--", str(path)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25,
                                cwd="/", env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired as error:
        raise Refused("只读检查超时，未更改系统。") from error
    except OSError as error:
        raise Refused("无法启动本地校验器。") from error
    if result.returncode:
        if result.returncode == 1 and result.stdout == b"":
            raise refusal(result.stderr, comparison=comparison)
        raise Refused("校验器未返回标准拒绝结果，无法判断兼容性。")
    # An unexpected stderr or bad schema may not be represented as success.
    if result.stderr:
        raise Refused("校验器返回了异常状态。")
    return parse_comparison(result.stdout) if comparison else parse_report(result.stdout)


def verify_local(path):
    return _query_local(path, comparison=False)


def compare_local(path):
    return _query_local(path, comparison=True)


STATE_LABELS = {"target": "目标内容", "base": "原版内容", "different": "其他内容",
                "missing": "路径不存在", "unavailable": "无法可靠读取"}


def parse_comparison(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_REPLY:
        raise Refused("本机文件比对结果无效。")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=object_once)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise Refused("本机文件比对结果无效。") from error
    if (not isinstance(obj, dict) or set(obj) != {"schema_version", "status", "activation_allowed",
            "revision_checked_against_ledger", "running_state_checked", "base_version",
            "manifest_sha256", "files"} or type(obj["schema_version"]) is not int or
            obj["schema_version"] != 1 or obj["status"] != "compared-only" or
            any(obj[key] is not False for key in ("activation_allowed", "running_state_checked",
                                                  "revision_checked_against_ledger")) or
            not isinstance(obj["base_version"], str) or not VERSION.fullmatch(obj["base_version"]) or
            not isinstance(obj["manifest_sha256"], str) or not HEX.fullmatch(obj["manifest_sha256"])):
        raise Refused("本机文件比对结果结构无效。")
    rows = obj["files"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(FILES):
        raise Refused("比对文件清单无效。")
    paths = []
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"path", "state"} or
                not isinstance(row["path"], str) or row["path"] not in FILES or
                not isinstance(row["state"], str) or row["state"] not in STATE_LABELS):
            raise Refused("比对文件状态无效。")
        paths.append(row["path"])
    if paths != sorted(set(paths)):
        raise Refused("比对文件重复或顺序无效。")
    return obj


def comparison_view(report):
    report = parse_comparison(json.dumps(report, ensure_ascii=True).encode("ascii"))
    rows = report["files"]
    matched = sum(row["state"] == "target" for row in rows)
    unavailable = any(row["state"] == "unavailable" for row in rows)
    title = (f"部分文件未能读取 · {matched}/{len(rows)} 项匹配目标" if unavailable else
             f"本机文件比对 · {matched}/{len(rows)} 项匹配目标")
    detail = "\n".join(f" • {Path(row['path']).name}：{STATE_LABELS[row['state']]}" for row in rows)
    states = {row["state"] for row in rows}
    if states == {"base"}:
        advice = "文件与补丁起点一致。如需核对补丁，请使用独立的“校验补丁”操作。"
    elif states == {"target"}:
        advice = "文件内容均与目标一致，不要为消除提示而重复安装。功能是否生效仍需在应用中验证。"
    elif states <= {"target", "base"}:
        advice = "同时发现原版和目标内容。请核对更新来源和备份，不要逐个强制替换文件。"
    else:
        advice = "有其他版本、缺失或不可读的项目。请核对本机版本与可信备份，不要覆盖现有文件。"
    return (title, f"系统基础版本：{report['base_version']}\n" + detail + "\n\n" + advice +
            "\n\n只按签名清单逐项读取固定路径。目标内容相同不等于已安装或正在使用本补丁。"
            "\n未检查进程、暂存区或代际账本；不更改文件，不执行安装或修复。")


def presentation(report):
    # Revalidate display boundary as well as process boundary.
    report = parse_report(json.dumps(report, ensure_ascii=True).encode("ascii"))
    return ("校验通过 · 未安装",
            f"基础系统版本：{report['base_version']}\n"
            f"签名修订号：{report['from_revision']} → {report['to_revision']}\n"
            f"载荷大小：{report['payload_bytes']:,} 字节\n"
            f"变更说明：{report['changelog']}\n\n"
            "签名和当前对应应用字节匹配：\n" +
            "\n".join(" • " + Path(path).name for path in report["files"]) +
            "\n\n此页不验证固定依赖或原生二进制接口（ABI）。代际账本尚未验证。\n"
            "未暂存、未安装、未激活；此结果不授权更新应用。")


class Controller:
    """Actual chooser callback and asynchronous verification state."""
    def __init__(self, schedule, choose, show, busy, executor):
        self.schedule, self.choose, self.show, self.busy = schedule, choose, show, busy
        self.executor = executor
        self.future = None
        self.closed = False
        self.comparison = False

    def select(self, *, comparison=False):
        if self.closed or self.future is not None:
            return
        path = self.choose()
        if not path:
            return
        self.busy(True)
        self.comparison = comparison
        self.show("正在比对…" if comparison else "正在校验…", "只读取所选本地补丁与基础系统文件，不修改系统。")
        try:
            self.future = self.executor.submit(compare_local if comparison else verify_local, path)
        except RuntimeError:
            self.busy(False)
            self.show("比对未开始" if comparison else "校验失败", "无法启动只读任务，未修改系统。")
            return
        self.schedule(50, self.poll)

    def poll(self):
        if self.closed or self.future is None:
            return
        if not self.future.done():
            self.schedule(50, self.poll)
            return
        future, self.future = self.future, None
        self.busy(False)
        try:
            view = comparison_view if self.comparison else presentation
            title, detail = view(future.result())
        except ReportedRefusal as error:
            title, detail = error.title, str(error)
        except Refused as error:
            title = "无法比对本机文件" if self.comparison else "校验失败 · 未安装"
            detail = str(error)
        except Exception:
            title = "无法比对本机文件" if self.comparison else "校验失败 · 未安装"
            detail = "只读任务未返回有效结果。"
        self.show(title, detail)

    def close(self):
        self.closed = True
        self.executor.shutdown(wait=False, cancel_futures=True)


def action_buttons(skin, row, controller):
    # Reserve a separate action row so status text cannot hide a control.
    verify = skin.button(row, "校验补丁…", controller.select, primary=True)
    compare = skin.button(row, "比对本机文件…", lambda: controller.select(comparison=True))
    verify.pack(side="left")
    compare.pack(side="left", padx=(6, 0))
    return verify, compare


def main():
    if not verifier_ready():
        return 1
    # Fixed base components, never modules from a staged generation or an
    # application-selected PYTHONPATH. This helper itself is not patchable.
    sys.path.insert(0, "/usr/lib/mayos/apps")
    import tkinter as tk
    from tkinter import filedialog
    from mayos_ui import setup
    from mayos_widgets import NativeStyle, HEADING, SUBHEAD, BODY
    root = setup("MayOS Feature Patch", "750x480", (540, 360), icon_name="FeaturePatch")
    skin = NativeStyle(root)
    whole = skin.panel(root, padx=16, pady=14)
    whole.pack(fill="both", expand=True)
    skin.label(whole, "功能更新 · 本地补丁校验", font=HEADING).pack(fill="x")
    skin.label(whole, "验证单独下载的功能补丁，不下载 ISO，不修改系统。",
               role="muted").pack(fill="x", pady=(4, 10))
    row = skin.panel(whole)
    row.pack(fill="x")
    status = skin.label(whole, "尚未选择补丁", font=SUBHEAD)
    status.pack(fill="x", pady=(10, 0))
    panel = skin.panel(whole, surface=True)
    panel.pack(fill="both", expand=True, pady=(10, 0))
    details = tk.Text(panel, font=BODY, wrap="word", borderwidth=0, padx=12, pady=12, state="disabled")
    skin.paint(details, bg="surface", fg="ink", insertbackground="ink")
    bar = skin.scrollbar(panel, details.yview)
    details.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    details.pack(side="left", expand=True, fill="both")

    def show(title, body):
        status.configure(text=title)
        details.configure(state="normal")
        details.delete("1.0", "end")
        details.insert("1.0", body)
        details.configure(state="disabled")

    def choose():
        return filedialog.askopenfilename(parent=root, title="选择本地功能补丁",
                                          filetypes=(("MayOS 功能补丁", "*.maypatch"),))

    executor = ThreadPoolExecutor(max_workers=1)
    def busy(occupied):
        for control in controls:
            control.configure(state="disabled" if occupied else "normal")
    controller = Controller(root.after, choose, show, busy, executor)
    controls = action_buttons(skin, row, controller)
    def close():
        controller.close()
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    show("尚未选择补丁", "先选择已下载的 .maypatch。\n\n"
         "应用功能补丁只能更改清单内的应用文件。桌面、驱动和固定依赖不走这个通道。\n"
         "“校验补丁”检查签名及起点。“比对本机文件”逐项显示原版、目标或其他内容。两者都不会安装，也不验证原生 ABI 或修订号账本。")
    root.mainloop()
    controller.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
