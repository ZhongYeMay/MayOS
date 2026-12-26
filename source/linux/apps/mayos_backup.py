#!/usr/bin/python3 -I
"""MayOS user backup/recovery window. All I/O delegated to unprivileged B1 CLI."""
import datetime
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile

BACKEND="/usr/bin/mayos-backup"
MAX_OUTPUT=16*1024*1024
ID=re.compile(r"b-[0-9a-f]{32}\Z")

class Refusal(ValueError):
    pass

def require(value,message):
    if not value: raise Refusal(message)

def absolute(value):
    require(type(value) is str and value.startswith("/") and value!="/" and
            len(value.encode("utf-8"))<=4096 and ".." not in value.split("/") and
            all(ord(c)>=32 and ord(c)!=127 for c in value),"请选择有效、明确的绝对目录。")
    return os.path.abspath(value)

def snapshot_id(value):
    require(type(value) is str and ID.fullmatch(value),"无效的备份编号。")
    return value

def name(value):
    require(type(value) is str and value not in ("",".","..") and "/" not in value and
            len(value.encode("utf-8"))<=255 and all(ord(c)>=32 and ord(c)!=127 for c in value) and
            not value.startswith(".mayos-"),"请输入新的文件夹名称，不含路径。")
    return value

def root_owned(path,is_dir=False):
    try:
        s=os.lstat(path)
        if is_dir: return stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022
        return (stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022)
    except OSError:return False

def installed_ready():
    if os.getuid()==0 or os.geteuid()!=os.getuid(): return False
    base="/usr/lib/mayos/apps"
    dirs=("/usr","/usr/bin","/usr/lib","/usr/lib/mayos",base)
    files=(BACKEND,base+"/mayos_backup.py",base+"/mayos_ui.py",base+"/mayos_widgets.py",
           base+"/linux-icons.png")
    return all(root_owned(d,True) for d in dirs) and all(root_owned(f) for f in files) and os.access(BACKEND,os.X_OK)

def ints(obj,key,minimum,maximum):
    value=obj[key]
    require(type(value) is int and minimum<=value<=maximum,"备份工具返回了无效的数据。")
    return value

def once(pairs):
    obj={}
    for k,v in pairs:
        require(k not in obj,"备份工具返回了重复数据。")
        obj[k]=v
    return obj

def report(raw,verb,expected=None,expected_target=None):
    require(0<len(raw)<=MAX_OUTPUT,"备份工具返回的数据过大或为空。")
    try:
        obj=json.loads(raw.decode("utf-8"),object_pairs_hook=once)
        require(type(obj) is dict,"备份工具返回了无效的结果。")
        if verb=="list":
            require(set(obj)=={"content_verified","snapshots"} and obj["content_verified"] is False and
                    type(obj["snapshots"]) is list and len(obj["snapshots"])<=20000,"备份目录结果无效。")
            seen=set()
            for item in obj["snapshots"]:
                require(type(item) is dict and type(item.get("metadata_ok")) is bool,"无效的快照元数据。")
                bid=snapshot_id(item.get("snapshot"))
                require(bid not in seen,"快照编号重复。")
                seen.add(bid)
                known={"snapshot","metadata_ok"}
                if item["metadata_ok"]:
                    known|={"created_ns","entries","bytes"}
                    ints(item,"created_ns",0,2**63-1);ints(item,"entries",1,20000);ints(item,"bytes",0,2**63-1)
                require(set(item)==known,"未知的快照元数据。")
            return obj
        keys={"snapshot","entries","bytes"}
        if verb=="create":
            keys.add("different_filesystem")
            require(type(obj.get("different_filesystem")) is bool,"备份目标状态未知。")
        if verb=="restore":
            keys.add("restored_to")
            require(obj.get("restored_to")==expected_target,"恢复路径与所选目标不符。")
        require(set(obj)==keys,"备份工具返回了未知字段。")
        bid=snapshot_id(obj["snapshot"])
        require(expected is None or bid==expected,"快照编号与所选项不符。")
        ints(obj,"entries",1,20000);ints(obj,"bytes",0,2**63-1)
        return obj
    except (UnicodeError,ValueError,KeyError,TypeError,OverflowError,RecursionError) as e:
        if isinstance(e,Refusal): raise
        raise Refusal("无法读取备份工具的结果。") from e

def safe_failure(stderr):
    # Do not present arbitrary names, control sequences or raw application data in the GUI.
    for marker,message in (
        (b"published, but parent-directory sync failed","目录可能已写出，但无法确认已持久保存。请重新列出或核验。"),
        (b"destination exists","目标已存在；原文件不被覆盖。"),
        (b"File exists","目标已存在；原文件不被覆盖。"),
        (b"same filesystem","请选择另一个文件系统，或明确允许本盘备份。"),
        (b"not enough free space","目标可用空间不足。"),
        (b"No space left on device","目标可用空间不足。"),
        (b"no saved notification settings","没有保存过的通知偏好，无需备份。"),
        (b"notification preference","通知偏好文件格式或权限无效；未创建备份。"),
        (b"notification application rule","按应用规则不符合当前格式；未创建备份。"),
        (b"notification controls","全局通知开关格式无效；未创建备份。"),
        (b"source changed","源内容发生变化，请关闭应用后重试。"),
        (b"source file changed","源文件发生变化，请关闭应用后重试。"),
        (b"checksum","内容校验失败，请勿使用此快照。"),
        (b"missing","备份文件不完整。"),
        (b"private directory","所选目录须属于当前用户，且权限为 0700。"),
        (b"disjoint","源目录与备份目录不能重叠。"),
        (b"symlink","包含不支持的链接或特殊文件。"),
        (b"extended metadata","包含当前版本不能安全保存的扩展属性或 ACL。"),
        (b"unsupported","文件系统或数据包含不支持的内容。"),
        (b"Permission denied","无法访问所选位置。"),
    ):
        if marker in stderr:return message
    return "操作未能确认完成。请查看目录实际状态，或用 MayOS 终端查询状态。"

class Result:
    def __init__(self,code,out,error,cancelled):
        self.code,self.out,self.error,self.cancelled=code,out,error,cancelled

class Job:
    """Fixed argv; anonymous temporary stream files avoid deadlocking a UI thread on full pipes."""
    def __init__(self,argv):
        self.out=tempfile.TemporaryFile()
        try:
            self.err=tempfile.TemporaryFile()
            try:
                self.proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=self.out,stderr=self.err,
                                           cwd="/",env={"PATH":"/usr/bin:/bin","LC_ALL":"C.UTF-8"})
            except BaseException:
                self.err.close()
                raise
        except BaseException:
            self.out.close()
            raise
        self.cancelled=False

    def cancel(self):
        if self.proc.poll() is None:
            self.cancelled=True
            try:self.proc.send_signal(signal.SIGTERM)
            except ProcessLookupError:pass

    def poll(self):
        code=self.proc.poll()
        if code is None:return None
        try:
            self.out.seek(0);self.err.seek(0)
            return Result(code,self.out.read(MAX_OUTPUT+1),self.err.read(16*1024),self.cancelled)
        finally:self.out.close();self.err.close()

class Runner:
    def __init__(self,backend):
        self.backend=backend
    def launch(self,verb,args):
        return Job(["/usr/bin/python3","-I",self.backend,verb,*args])

class Controller:
    """The same callbacks serve real Tk controls and deterministic, unprivileged QA."""
    def __init__(self,runner,schedule,status,busy,render,confirm,closed):
        self.runner,self.schedule,self.status,self.busy,self.render,self.confirm,self.closed=runner,schedule,status,busy,render,confirm,closed
        self.job=None;self.operation=None;self.closing=False
        self.source=self.repo=None;self.notification_only=False;self.items=[];self.selected=None;self.verified=None
    def reset_results(self):
        self.items=[];self.selected=None;self.verified=None
        self.render(self.items,self.selected,self.verified)
    def source_path(self,value):
        if self.job:return
        self.source=absolute(value)
        self.notification_only=False
        self.status("已选择源目录","先关闭正在向该目录写入的应用。")
    def notification_source(self):
        if self.job:return None
        xdg=os.environ.get("XDG_CONFIG_HOME","")
        root=xdg if os.path.isabs(xdg) else os.path.join(os.path.expanduser("~"),".config")
        result=absolute(os.path.join(root,"mayos-notifications"))
        self.source=result
        self.notification_only=True
        self.status("已选择通知偏好","仅备份已保存的全局开关和按应用规则，不备份通知记录或其他文件。")
        return result
    def repo_path(self,value):
        if self.job:return
        self.repo=absolute(value)
        self.reset_results()
        self.status("已选择备份位置","请点击读取备份，或创建新备份。")
    def select(self,bid):
        if self.job:return
        self.selected=bid if any(x["snapshot"]==bid and x["metadata_ok"] for x in self.items) else None
        self.render(self.items,self.selected,self.verified)
    def create(self,require_other):
        if self.job:return False
        require(self.source and self.repo,"请选择源目录和备份位置。")
        require(type(require_other) is bool,"未知的目标设置。")
        detail=f"源目录：{self.source}\n备份位置：{self.repo}\n"
        if self.notification_only:detail+="范围：仅通知偏好（全局开关、按应用规则），不含消息记录。\n"
        detail+=("要求另一文件系统。" if require_other else "允许本盘备份，磁盘故障可能同时损坏原件与备份。")
        detail+="\n不会覆盖源文件。备份不加密，请确认应用已退出。"
        if not self.confirm("创建用户数据备份",detail):return False
        return self.start("create",[f"--source={self.source}",f"--repo={self.repo}"]+
                          (["--notification-settings-only"] if self.notification_only else [])+
                          (["--require-other-filesystem"] if require_other else []))
    def inventory(self):
        if self.job:return False
        require(self.repo,"请先选择备份位置。")
        self.reset_results()
        return self.start("list",[f"--repo={self.repo}"])
    def verify(self):
        if self.job:return False
        require(self.repo and self.selected,"请选择一份元数据完整的备份。")
        self.verified=None;self.render(self.items,self.selected,self.verified)
        return self.start("verify",[f"--repo={self.repo}",f"--id={self.selected}"],bid=self.selected)
    def restore(self,parent,folder):
        if self.job:return False
        require(self.repo and self.selected,"请选择备份。")
        require(self.verified==self.selected,"请先完成所选备份的内容校验。")
        target=os.path.join(absolute(parent),name(folder))
        detail=f"备份编号：{self.selected}\n恢复到新目录：{target}\n\n" \
               "不会覆盖任何已有路径或合并至原应用。恢复时再次校验备份。"
        if not self.confirm("确认恢复副本",detail):return False
        return self.start("restore",[f"--repo={self.repo}",f"--id={self.selected}",f"--to-new={target}"],
                          bid=self.selected,target=target)
    def start(self,verb,args,bid=None,target=None):
        require(self.job is None and not self.closing,"已有任务正在运行。")
        try: self.job=self.runner.launch(verb,args)
        except OSError as e:raise Refusal("无法启动本地备份工具。") from e
        self.operation=(verb,bid,target)
        self.busy(True)
        self.status({"create":"正在创建备份","list":"正在读取元数据","verify":"正在逐文件校验","restore":"正在恢复到新目录"}[verb],
                    "任务进行中。此阶段无法准确获知百分比；请等待完成或取消。")
        self.schedule(80,self.poll)
        return True
    def poll(self):
        if not self.job:return
        result=self.job.poll()
        if result is None:
            self.schedule(80,self.poll);return
        self.job=None
        verb,bid,target=self.operation;self.operation=None
        self.busy(False)
        refresh=False
        if result.cancelled or result.code==130:
            self.verified=None
            self.status("已请求取消；未确认完成","若刚好到达提交点，先检查备份列表或所选恢复目录，再决定是否重试。")
        elif result.code!=0:
            self.verified=None
            self.status("未确认完成",safe_failure(result.error))
        else:
            try:
                require(not result.error,"备份工具返回了异常状态，请核对实际目录。")
                obj=report(result.out,verb,bid,target)
                if verb=="list":
                    self.items=obj["snapshots"];self.selected=None;self.verified=None
                    self.status("已读取备份列表",f"{len(self.items)} 份快照；仅检查元数据，未校验文件内容。")
                elif verb=="verify":
                    self.verified=bid
                    self.status("文件内容校验通过",f"{obj['entries']} 项 · {size(obj['bytes'])}；可恢复到新目录。")
                elif verb=="create":
                    where="另一文件系统" if obj["different_filesystem"] else "同一文件系统（不能抵御本盘故障）"
                    self.status("备份已创建并读回校验",f"{obj['entries']} 项 · {size(obj['bytes'])} · {where}\n编号：{obj['snapshot']}")
                    self.reset_results();refresh=True
                elif verb=="restore":
                    self.status("恢复副本完成并校验",f"{obj['entries']} 项 · {size(obj['bytes'])}\n{target}")
            except Refusal as error:
                self.verified=None
                self.status("未确认完成",str(error))
        self.render(self.items,self.selected,self.verified)
        if self.closing:self.closed()
        elif refresh:
            # Preserve the commit-confirmation result. Refresh is explicit to avoid replacing it with a weaker metadata status.
            pass
    def cancel(self):
        if self.job:
            self.job.cancel()
            self.status("正在请求取消","等待备份工具清理本次未提交的数据；不要拔出目标存储。")
    def close(self):
        if self.job:
            if not self.confirm("任务正在运行","要取消当前任务并等待清理，然后关闭吗？"):return
            self.closing=True;self.cancel()
        else:self.closed()

def size(n):
    for unit,divisor in (("TiB",2**40),("GiB",2**30),("MiB",2**20),("KiB",2**10)):
        if n>=divisor:return f"{n/divisor:.1f} {unit}"
    return f"{n} B"

def date(ns):
    try:return datetime.datetime.fromtimestamp(ns//10**9).strftime("%Y-%m-%d  %H:%M:%S")
    except (ValueError,OverflowError,OSError):return "日期不可用"

def main():
    if not installed_ready():return 1
    # Deliberately load existing shared MayOS chrome + palette from its fixed installed directory.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import tkinter as tk
    from tkinter import filedialog,messagebox,simpledialog
    from mayos_ui import setup
    from mayos_widgets import NativeStyle,HEADING,SUBHEAD,BODY
    root=setup("MayOS Backup","890x588",(740,520),icon_name="Portable")
    root.title("备份与恢复")
    if hasattr(root,"mayos_titlebar"):root.mayos_titlebar.title="备份与恢复"
    skin=NativeStyle(root)
    frame=skin.panel(root);frame.pack(fill="both",expand=True,padx=18,pady=(12,10))
    skin.label(frame,"备份与恢复",font=HEADING).pack(fill="x")
    skin.label(frame,"用户文档和应用数据 · 独立备份 · 不替换原文件",role="muted",font=BODY).pack(fill="x",pady=(3,9))
    picker=skin.panel(frame,surface=True);picker.pack(fill="x")
    controls=[]
    source_var=tk.StringVar(value="尚未选择");repo_var=tk.StringVar(value="尚未选择")
    def guarded(fun):
        def do():
            try:fun()
            except (Refusal,OSError,ValueError) as error: messagebox.showerror("备份与恢复",str(error),parent=root)
        return do
    def choose(which,var):
        result=filedialog.askdirectory(parent=root,title="选择源目录" if which=="source" else "选择私有备份目录",mustexist=True,initialdir="/")
        if result:
            getattr(controller,which+"_path")(result);var.set(result)
    for row,(title,which,var) in enumerate((("源目录","source",source_var),("备份位置","repo",repo_var))):
        skin.label(picker,title,surface=True).grid(row=row,column=0,sticky="w",padx=12,pady=5)
        field=skin.entry(picker,textvariable=var,state="readonly");field.grid(row=row,column=1,sticky="ew",padx=6,pady=5)
        button=skin.button(picker,"选择…",guarded(lambda a=which,b=var:choose(a,b)));button.grid(row=row,column=2,padx=12,pady=5);controls.append(button)
    def pick_notifications():
        chosen=controller.notification_source()
        if chosen:source_var.set("仅通知设置："+chosen)
    nt=skin.button(picker,"仅通知设置",guarded(pick_notifications))
    nt.grid(row=0,column=3,padx=(0,9),pady=5);controls.append(nt)
    picker.columnconfigure(1,weight=1)
    top=skin.panel(frame);top.pack(fill="x",pady=(8,6))
    other=tk.BooleanVar(value=True);ck=skin.checkbox(top,"要求另一文件系统",other);ck.pack(side="left");controls.append(ck)
    make=skin.button(top,"创建备份",guarded(lambda:controller.create(bool(other.get()))),primary=True);make.pack(side="right");controls.append(make)
    bar=skin.panel(frame);bar.pack(fill="x",pady=(3,4))
    skin.label(bar,"备份列表",font=SUBHEAD).pack(side="left")
    scan=skin.button(bar,"读取 / 刷新",guarded(lambda:controller.inventory()));scan.pack(side="right");controls.append(scan)
    table=skin.panel(frame,surface=True);table.pack(fill="both",expand=True)
    records=skin.listing(table,height=4);records.pack(side="left",fill="both",expand=True)
    scroll=skin.scrollbar(table,records.yview);scroll.pack(side="right",fill="y");records.configure(yscrollcommand=scroll.set)
    bottom=skin.panel(frame);bottom.pack(fill="x",pady=7)
    checking=skin.label(bottom,"选中后可校验文件",role="muted");checking.pack(side="left")
    def recover():
        parent=filedialog.askdirectory(parent=root,title="选择已有的私有父目录",mustexist=True,initialdir="/")
        if parent:
            folder=simpledialog.askstring("恢复到新目录","输入新文件夹名称（不得存在）：",initialvalue="MayOS-Recovered",parent=root)
            if folder is not None:controller.restore(parent,folder)
    restore=skin.button(bottom,"恢复到新目录…",guarded(recover),primary=True);restore.pack(side="right",padx=(6,0))
    verify=skin.button(bottom,"校验内容",guarded(lambda:controller.verify()));verify.pack(side="right")
    info=skin.panel(frame,surface=True);info.pack(fill="x")
    title=skin.label(info,"准备就绪",surface=True,font=SUBHEAD);title.pack(fill="x",padx=10,pady=(7,2))
    body=skin.label(info,"只保护明确选择的数据。不是系统还原点或启动恢复。",surface=True,role="muted",wraplength=600);body.pack(fill="x",padx=10,pady=(0,8))
    cancel=skin.button(info,"取消任务",lambda:controller.cancel());cancel.pack(anchor="e",padx=10,pady=(0,6));cancel.configure(state="disabled")
    def status(a,b):title.configure(text=a);body.configure(text=b)
    displayed=[]
    def render(items,selected,verified):
        # Rebuild only if rows changed; a selection event must not recursively reselect.
        if displayed!=items:
            displayed[:]=items
            records.delete(0,"end")
            for x in items:
                detail=(date(x["created_ns"])+"   ·   "+size(x["bytes"])+"   ·   "+str(x["entries"])+" 项"
                        if x["metadata_ok"] else "元数据异常 · 不可恢复")
                records.insert("end",detail+"   ·   "+x["snapshot"])
        available=selected is not None and controller.job is None
        verify.configure(state="normal" if available else "disabled")
        restore.configure(state="normal" if available and verified==selected else "disabled")
        checking.configure(text="本次内容校验通过" if available and verified==selected else "列表不代表文件已通过校验")
    def selected(_event):
        indexes=records.curselection()
        controller.select(displayed[indexes[0]]["snapshot"] if indexes else None)
    records.bind("<<ListboxSelect>>",selected)
    def busy(state):
        for widget in controls:widget.configure(state="disabled" if state else "normal")
        records.configure(state="disabled" if state else "normal")
        cancel.configure(state="normal" if state else "disabled")
        if state:verify.configure(state="disabled");restore.configure(state="disabled")
    controller=Controller(Runner(BACKEND),root.after,status,busy,render,
                          lambda a,b:messagebox.askyesno(a,b,parent=root,default="no"),root.destroy)
    render([],None,None)
    root.protocol("WM_DELETE_WINDOW",controller.close)
    root.mainloop()
    return 0

if __name__=="__main__":sys.exit(main())
