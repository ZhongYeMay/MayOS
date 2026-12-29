#!/usr/bin/python3 -I
"""Unprivileged, local MayOS Classic power settings (Python stdlib + built-in PyGObject)."""
import os
from pathlib import Path
import queue
import stat
import sys
import threading
import tkinter as tk
from tkinter import ttk

APP = Path("/usr/lib/mayos/apps")

def trusted(path, directory=False):
    try: s=path.lstat()
    except OSError: return False
    kind=stat.S_ISDIR(s.st_mode) if directory else (stat.S_ISREG(s.st_mode) and s.st_nlink==1)
    return kind and s.st_uid==0 and not (s.st_mode & 0o022)

def main():
    if not os.getuid() or os.geteuid()!=os.getuid() or os.getegid()!=os.getgid(): return 1
    if not all(trusted(p,True) for p in (Path("/usr"),Path("/usr/lib"),APP.parent,APP)): return 1
    if not all(trusted(APP/name) for name in ("mayos_power.py","power_native.py","mayos_ui.py","mayos_widgets.py")):
        return 1
    sys.path.insert(0,str(APP))
    from mayos_ui import setup
    import power_native as native
    root=setup("MayOS Power","820x590",(660,520),icon_name="Power")
    return run_power_window(root,native)

def run_power_window(root,native):
    """Build the native window. main() alone chooses the trusted real services."""
    from mayos_widgets import NativeStyle, HEADING, SMALL, Sheet
    root.title("电源管理 属性")
    if hasattr(root,"mayos_titlebar"): root.mayos_titlebar.title="电源管理 属性"
    skin=NativeStyle(root)
    top=skin.panel(root,relief="raised",borderwidth=1)
    top.pack(fill="x",padx=7,pady=(5,2))
    if getattr(root,"mayos_icon",None):
        skin.label(top,image=root.mayos_icon).pack(side="left",padx=(8,3),pady=6)
    heading=skin.panel(top);heading.pack(side="left",fill="x",expand=True,padx=7,pady=6)
    skin.label(heading,"电源管理",font=HEADING).pack(anchor="w")
    skin.label(heading,"查看本机供电、服务档位及睡眠能力",font=SMALL,role="muted").pack(anchor="w")
    refresh=skin.button(top,"刷新设备与服务",lambda: issue("scan"))
    refresh.pack(side="right",padx=9)
    # Scope tab relief and selection to Power and repaint high-contrast changes.
    def power_chrome():
        q=skin.colors;st=skin.styles
        st.configure("Power.TNotebook",background=q.bg,borderwidth=2,tabmargins=(2,3,2,0))
        st.configure("Power.TNotebook.Tab",padding=(12,6),background=q.bg,foreground=q.ink)
        st.map("Power.TNotebook.Tab",background=[("selected",q.bg)],foreground=[("selected",q.ink)])
    power_chrome();skin.refreshers.append(power_chrome)
    foot=skin.panel(root,relief="sunken",borderwidth=1);foot.pack(side="bottom",fill="x",padx=7,pady=(1,5))
    page_path=tk.StringVar(value="控制面板  /  电源管理")
    skin.label(foot,textvariable=page_path,font=SMALL,role="muted").pack(side="left",padx=6)
    tabs=ttk.Notebook(root,style="Power.TNotebook");tabs.pack(fill="both",expand=True,padx=12,pady=(11,5))
    def page_changed(_event):
        page=tabs.select()
        if page:page_path.set("控制面板  /  电源管理  /  "+tabs.tab(page,"text"))
    tabs.bind("<<NotebookTabChanged>>",page_changed,add="+")
    def tab(title):
        # At smaller resolutions keep every real control reachable. The
        # actual content determines scrolling; the footer never overlays it.
        outer=skin.panel(tabs);tabs.add(outer,text=title)
        outer.rowconfigure(0,weight=1);outer.columnconfigure(0,weight=1)
        view=skin.paint(tk.Canvas(outer,width=1,height=1,borderwidth=0,highlightthickness=0),bg="bg")
        view.grid(row=0,column=0,sticky="nsew")
        frame=skin.panel(view);frame.columnconfigure(1,weight=1)
        handle=view.create_window(0,0,anchor="nw",window=frame)
        rail=skin.scrollbar(outer,view.yview);rail.grid(row=0,column=1,sticky="ns")
        view.configure(yscrollcommand=rail.set)
        def size(_event=None):
            width=max(1,view.winfo_width())
            height=max(1,frame.winfo_reqheight())
            view.itemconfigure(handle,width=width);view.configure(scrollregion=(0,0,width,height))
            if height>view.winfo_height()+1:rail.grid()
            else:rail.grid_remove();view.yview_moveto(0)
        frame.bind("<Configure>",size,add="+");view.bind("<Configure>",size,add="+")
        def reveal_focus(event):
            if not str(event.widget).startswith(str(frame)+"."):return
            offset=event.widget.winfo_rooty()-frame.winfo_rooty()
            if offset<view.canvasy(0) or offset+event.widget.winfo_height()>view.canvasy(view.winfo_height()):
                view.yview_moveto(max(0,offset-6)/max(1,frame.winfo_reqheight()))
        root.bind("<FocusIn>",reveal_focus,add="+")
        return frame
    battery=tab("电池与供电");profile=tab("性能档位");sleep=tab("睡眠与唤醒")
    def row(frame,index,key):
        skin.label(frame,key,role="muted").grid(row=index,column=0,sticky="nw",padx=(12,8),pady=5)
        var=tk.StringVar(value="读取中…")
        skin.label(frame,textvariable=var,wraplength=440).grid(row=index,column=1,sticky="ew",padx=8,pady=5)
        return var
    def selector(frame,index,key,callback):
        skin.label(frame,key,role="muted").grid(row=index,column=0,sticky="w",padx=(12,8),pady=7)
        box=ttk.Combobox(frame,state="disabled",width=28)
        box.grid(row=index,column=1,sticky="w",padx=8,pady=7)
        if callback: box.bind("<<ComboboxSelected>>",lambda _: callback())
        return box
    def hint(frame,index,text):
        skin.label(frame,text,role="muted",font=SMALL,wraplength=540).grid(row=index,column=0,columnspan=2,sticky="w",padx=12,pady=(8,6))
    battbox=selector(battery,0,"电池",lambda: show_pack())
    external=row(battery,1,"外部供电");status=row(battery,2,"电池状态")
    capacity=row(battery,3,"剩余电量");health=row(battery,4,"容量健康度")
    caps=row(battery,5,"满充 / 设计容量");firmware=row(battery,6,"驱动报告的健康状态")
    cycles=row(battery,7,"循环次数");watts=row(battery,8,"电池端瞬时功率")
    hint(battery,9,"功率仅代表所选电池的充放电，不是整机墙上功率；0 和没有读数会分别显示。健康度为满充容量 ÷ 设计容量，与当前电量不同。")
    active=row(profile,0,"当前服务档位");mode_box=selector(profile,1,"切换到",lambda: sync_buttons())
    change=skin.button(profile,"应用所选档位…",lambda: confirm_mode());change.grid(row=2,column=1,sticky="w",padx=8,pady=5)
    platform=row(profile,3,"固件平台档位（只读）");choices=row(profile,4,"固件公布的可选值")
    profile_info=row(profile,5,"服务状态")
    hint(profile,6,"只允许应用本机服务实际公布的档位。仅有固件接口而没有运行中的电源档位服务时，只显示信息，不会直接改内核参数。")
    states=row(sleep,0,"内核睡眠状态");mem=row(sleep,1,"当前内存睡眠模式")
    allowed=row(sleep,2,"当前会话权限");idle=row(sleep,3,"系统空闲策略")
    lid=row(sleep,4,"合盖策略（普通 / 插电 / 扩展坞）")
    wake=row(sleep,5,"注册的唤醒源")
    sleep_buttons=skin.panel(sleep);sleep_buttons.grid(row=6,column=1,sticky="w",padx=8,pady=(0,4))
    inspect=skin.button(sleep_buttons,"查看唤醒源…",lambda: wake_detail());inspect.pack(side="left")
    suspend=skin.button(sleep_buttons,"现在挂起…",lambda:
        confirm("让设备进入睡眠","请先保存工作。将通过系统服务请求挂起；恢复方式由硬件决定，休眠和强制挂起均不会被调用。",lambda:issue("suspend")))
    suspend.pack(side="left",padx=4)
    hold=row(sleep,7,"临时空闲策略")
    lock=skin.button(sleep,"仅此窗口打开时保持唤醒…",lambda: confirm_idle());lock.grid(row=8,column=1,sticky="w",padx=8,pady=2)
    hint(sleep,9,"临时策略只阻止 logind 的自动空闲动作，不拦截手动睡眠或合盖。关闭窗口即解除；不写入系统配置。")
    bar_var=tk.StringVar(value="正在读取本机数据…")
    skin.label(foot,textvariable=bar_var,font=SMALL,role="muted").pack(side="right",padx=6)

    service=native.LinuxServices()
    actions=queue.Queue(); closed=threading.Event()
    state={"busy":False,"hw":{},"svc":{},"holds":False,"ids":(),"packs":{},"bar":""}
    undef=native.UNKNOWN
    def pretty(x):
        values={"Charging":"正在充电","Discharging":"正在放电","Not charging":"未充电","Full":"已充满",
                "Unknown":"驱动未报告","Good":"良好","idle":"空闲","ignore":"不执行动作",
                "suspend":"挂起","hibernate":"休眠","lock":"锁定","poweroff":"关机","reboot":"重启",
                "hybrid-sleep":"混合睡眠","suspend-then-hibernate":"先挂起后休眠"}
        return values.get(x,x) if isinstance(x,str) and x else undef
    def sync_buttons():
        busy=state["busy"]; svc=state["svc"]; idx=mode_box.current(); modes=state["ids"]
        refresh.configure(state="disabled" if busy else "normal")
        mode_box.configure(state="readonly" if modes and not busy else "disabled")
        change.configure(state="normal" if not busy and 0<=idx<len(modes) and modes[idx]!=svc.get("active") else "disabled")
        lock.configure(state="normal" if not busy and (state["holds"] or svc.get("login")) else "disabled",
                       text="解除临时保持唤醒" if state["holds"] else "仅此窗口打开时保持唤醒…")
        inspect.configure(state="normal" if state["hw"].get("wake_names") else "disabled")
        suspend.configure(state="normal" if not busy and svc.get("sleep",{}).get("CanSuspend")=="yes" else "disabled")
    def confirm(title,text,apply):
        sheet=Sheet(root,skin,title,"MayOSPowerConfirm",470,175,(380,150))
        body=skin.panel(sheet.win);body.pack(fill="both",expand=True,padx=12,pady=8)
        skin.label(body,text,wraplength=350).pack(fill="x",expand=True)
        line=skin.panel(body);line.pack(fill="x",side="bottom")
        def accepted():
            sheet.close()
            apply()
        skin.button(line,"确认更改",accepted).pack(side="right")
        cancel=skin.button(line,"取消",sheet.close);cancel.pack(side="right",padx=6)
        sheet.present(cancel)
    def confirm_mode():
        idx=mode_box.current(); modes=state["ids"]
        if state["busy"] or not 0<=idx<len(modes): return
        mode=modes[idx]
        confirm("切换性能档位",f"将这台设备的 Linux 电源档位更改为「{native.NAMES[mode]}」？该更改可能影响性能和续航。", lambda:issue("set",mode))
    def confirm_idle():
        if state["holds"]: issue("release");return
        confirm("临时变更空闲策略","在电源管理窗口关闭前阻止 logind 自动处理空闲？手动睡眠和合盖策略不会改变。",lambda:issue("hold"))
    def wake_detail():
        # A window-managed classic list. Kernel registration does not prove a device woke this machine.
        names=state["hw"].get("wake_names",[])
        if not names: return
        sheet=Sheet(root,skin,"内核注册的唤醒源","MayOSPowerSources",490,360,(340,230))
        frame=skin.panel(sheet.win);frame.pack(fill="both",expand=True,padx=8,pady=6)
        skin.label(frame,"列表不是上次唤醒原因。允许状态来自内核；没有可读取的关联设备时显示未报告。",role="muted",wraplength=440).pack(fill="x")
        body=skin.panel(frame);body.pack(fill="both",expand=True,pady=5)
        tree=ttk.Treeview(body,columns=("name","policy"),show="headings",height=10)
        tree.heading("name",text="Linux 唤醒源");tree.column("name",anchor="w",width=260)
        tree.heading("policy",text="设备允许唤醒");tree.column("policy",anchor="w",width=125)
        scroll=skin.scrollbar(body,tree.yview)
        tree.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
        for name,policy in names:tree.insert("","end",values=(name,{"enabled":"已允许","disabled":"未允许"}.get(policy,undef)))
        done=skin.button(frame,"关闭",sheet.close);done.pack(anchor="e")
        sheet.present(done)
    def show_pack():
        p=state["packs"].get(battbox.get(),{})
        for var in (status,capacity,health,caps,firmware,cycles,watts): var.set(undef if p else "不适用")
        if not p:return
        status.set(pretty(p["status"]));firmware.set(pretty(p["reported_health"]))
        if p["level"] is not None:capacity.set(f'{p["level"]}%')
        if p["cycles"] is not None:cycles.set(str(p["cycles"]))
        if p["health_pct"] is not None:
            health.set(f'{p["health_pct"]:.1f}%')
            caps.set(f'{p["full"]:.2f} / {p["design"]:.2f} {p["basis"]}')
        if p["watts"] is not None: watts.set(f'{p["watts"]:.3f} W · {p["watt_source"]}')
    def draw_hardware(hw):
        state["hw"]=hw
        packs={(p["key"]+(" · "+p["model"] if p["model"] else "")):p for p in hw["packs"]};state["packs"]=packs
        prev=battbox.get();battbox.configure(values=tuple(packs),state="readonly" if packs else "disabled")
        battbox.set(prev if prev in packs else next(iter(packs),"未检测到系统电池" if hw["supply_access"] else "供电接口不可用"))
        show_pack()
        external.set("；".join(k+" "+{0:"未连接",1:"已连接",2:"已连接（可编程）"}.get(v,"状态 "+str(v)) for k,_,v in hw["external"]) or undef)
        platform.set(hw["platform"] or undef);choices.set(hw["choices"] or undef)
        states.set(hw["states"] or undef);mem.set(hw["mem"] or undef)
        wake.set((str(len(hw["wake_names"]))+" 个已命名的注册源") if hw["wake_access"] else "内核未提供可读列表")
    def draw_service(svc):
        state["svc"]=svc
        modes=svc["modes"];state["ids"]=modes
        mode_box.configure(values=tuple(native.NAMES[m] for m in modes))
        current=svc["active"];active.set(native.NAMES.get(current,current) or undef)
        if current in modes:mode_box.current(modes.index(current))
        else:mode_box.set("")
        profile_info.set(svc["profile_error"] or ("已连接" if modes else "服务未公布可切换的标准档位"))
        abilities=svc["sleep"];pol=svc["policies"]
        allowed.set("挂起："+native.CAP.get(abilities.get("CanSuspend"),undef)+"；休眠："+native.CAP.get(abilities.get("CanHibernate"),undef))
        idle_time=pol.get("IdleActionUSec")
        idle.set(pretty(pol.get("IdleAction"))+(" · "+str(idle_time//1000000)+" 秒" if pol.get("IdleAction") not in (None,"ignore") and type(idle_time) is int and 0<=idle_time<2**63 else ""))
        lid.set(" / ".join(pretty(pol.get(k)) for k in ("HandleLidSwitch","HandleLidSwitchExternalPower","HandleLidSwitchDocked")))
    def issue(action,arg=None):
        if closed.is_set() or state["busy"]:return
        state["busy"]=True;sync_buttons()
        if action!="sample":bar_var.set("正在读取本机服务…" if action=="scan" else "等待系统服务确认…")
        def worker():
            hw=svc=error=None
            try:
                if action=="set":service.change(arg)
                elif action=="suspend":service.suspend()
                elif action=="hold":service.acquire_idle()
                elif action=="release":service.release_idle()
            except (native.Unavailable,OSError) as exc:error=str(exc)
            except Exception:error="系统服务返回了无法识别的响应；请刷新确认当前状态。"
            try:
                hw=native.sample_hardware()
                if action!="sample":svc=service.capabilities()
            except Exception:error=error or "本次读取未完成，请刷新。"
            finally:
                if closed.is_set():service.release_idle()
                else:actions.put((hw,svc,error,action,service.fd is not None))
        threading.Thread(target=worker,daemon=True,name="mayos-power-read").start()
    def tick():
        if closed.is_set():return
        try:hw,svc,error,action,holds=actions.get_nowait()
        except queue.Empty:pass
        else:
            state["busy"]=False;state["holds"]=holds
            if hw:draw_hardware(hw)
            if svc:draw_service(svc)
            hold.set("本窗口持有空闲抑制锁" if holds else "不覆盖系统策略")
            if action!="sample":state["bar"] = error or {"scan":"未更改任何设置","set":"已重新读取并确认档位","suspend":"系统已接受挂起请求（不代表硬件恢复已验证）","hold":"已获得临时保持唤醒许可","release":"已解除临时保持唤醒"}.get(action,"")
            bar_var.set(("电源采样 "+hw["time"]+"  |  " if hw else "")+(error or state["bar"]))
            sync_buttons()
        root.after(120,tick)
    def periodic():
        if closed.is_set():return
        if root.grab_current() is None: issue("sample")
        root.after(10000,periodic)
    def close():
        closed.set()
        if not state["busy"]:service.release_idle()
        root.destroy()    # exit closes every process-owned inhibitor descriptor, including pending calls
    root.protocol("WM_DELETE_WINDOW",close)
    root.bind("<F5>",lambda _:issue("scan") if root.grab_current() is None else None)
    sync_buttons()
    root.after_idle(lambda: issue("scan"));root.after(120,tick);root.after(10000,periodic)
    root.mainloop();return 0
if __name__=="__main__": raise SystemExit(main())
