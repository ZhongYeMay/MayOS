#!/usr/bin/python3 -I
"""MayOS theme file picker: local only, previews before writing any user's data."""
from __future__ import annotations
import argparse, base64, io, os, secrets, stat, struct, sys, warnings, zlib
from pathlib import Path

from PIL import Image, ImageOps

SLOTS=("我的本地图片","中二病也要谈恋爱","尼古喵喵","租借女友","五等分","新海诚作品","FX战士久留美","初音未来")
MAX_FILE=32<<20
OUTPUT=(1280,720)
MIN_SHORT,MIN_LONG=480,640
Image.MAX_IMAGE_PIXELS=32<<20
warnings.simplefilter("error",Image.DecompressionBombWarning)
PROFILE_FLAGS=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC

def snapshot(path: str) -> bytes:
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK),"rb") as handle:
        st=os.fstat(handle.fileno())
        if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=MAX_FILE:
            raise ValueError("请选择不超过 32 MiB 的普通图片文件。")
        data=handle.read(MAX_FILE+1)
        end=os.fstat(handle.fileno())
        if len(data)!=st.st_size or (st.st_size,st.st_mtime_ns,st.st_ctime_ns)!=(end.st_size,end.st_mtime_ns,end.st_ctime_ns):
            raise ValueError("图片在读取时发生变化，请重新选择。")
    return data

def read_image(data: bytes) -> Image.Image:
    if not 0<len(data)<=MAX_FILE:raise ValueError("图片太大或为空。")
    with Image.open(io.BytesIO(data),formats=("PNG","JPEG","WEBP")) as f:
        if getattr(f,"n_frames",1)!=1:raise ValueError("请选择单帧图片。")
        w,h=f.size
        # Reject impossible shapes and oversized decodes before allocating/transposing.
        if min(w,h)<MIN_SHORT or max(w,h)<MIN_LONG or w*h>Image.MAX_IMAGE_PIXELS:
            raise ValueError("原图短边至少 480 像素，长边至少 640 像素。")
        if max(w,h)>8*min(w,h):raise ValueError("图片比例过长，未导入。")
        im=ImageOps.exif_transpose(f)
        # Canonical black transparency matches the factory backdrop; never modify the input.
        if im.mode in ("RGBA","LA") or "transparency" in im.info:
            rgba=im.convert("RGBA")
            im=Image.alpha_composite(Image.new("RGBA",rgba.size,(0,0,0,255)),rgba)
        return im.convert("RGB")

def compose(im: Image.Image, mode: str="fit") -> Image.Image:
    if mode not in ("fit","crop"):raise ValueError("请选择完整显示或居中裁剪。")
    if im.mode!="RGB":raise ValueError("图像预览未准备好。")
    w,h=im.size;ow,oh=OUTPUT
    if w*oh==h*ow:
        # Exact 16:9 stays bit-identical to the previously verified canonical result.
        return im.resize(OUTPUT,Image.Resampling.LANCZOS)
    if mode=="crop":
        return ImageOps.fit(im,OUTPUT,Image.Resampling.LANCZOS,centering=(0.5,0.5))
    if w*oh>h*ow:
        dw,dh=ow,min(oh,(h*ow+w//2)//w)
    else:
        dw,dh=min(ow,(w*oh+h//2)//h),oh
    frame=Image.new("RGB",OUTPUT,(0,0,0))
    frame.paste(im.resize((dw,dh),Image.Resampling.LANCZOS),((ow-dw)//2,(oh-dh)//2))
    return frame

def decode(data: bytes, mode: str="fit") -> tuple[Image.Image,str]:
    source=read_image(data)
    return compose(source,mode),f"{source.width} × {source.height}"

def open_profile() -> int:
    own=os.getuid()
    path=os.environ.get("MAYOS_PROFILE_DIR","")
    if not own or own!=os.geteuid() or not path.startswith("/") or len(path)>250:
        raise OSError("当前会话没有可用的本地用户配置。")
    d=os.open(path,PROFILE_FLAGS)
    st=os.fstat(d)
    if st.st_uid!=own or st.st_mode&0o022:
        os.close(d)
        raise PermissionError("当前本地用户配置不可写。")
    return d

def payload(im:Image.Image) -> bytes:
    if im.size!=OUTPUT or im.mode!="RGB":raise ValueError("图像预览未准备好。")
    data=im.tobytes("raw","BGRX")
    return b"MAYLOCAL"+struct.pack("<I",zlib.crc32(data))+data

def commit(slot:int,im:Image.Image) -> None:
    if type(slot) is not int or not 0<=slot<len(SLOTS):raise ValueError("未知的主题。")
    output=payload(im)
    uid=os.getuid()
    d=open_profile()
    name=f"appearance-photo-{slot}.mwb"
    tmp=".appearance-incoming-"+secrets.token_hex(10)
    created=False
    try:
        try:old=os.stat(name,dir_fd=d,follow_symlinks=False)
        except FileNotFoundError:pass
        else:
            if not (stat.S_ISREG(old.st_mode) and old.st_uid==uid and old.st_nlink==1 and not old.st_mode&0o077):
                raise PermissionError("该主题的本地图片有冲突，未覆盖。")
        f=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=d)
        created=True
        with os.fdopen(f,"wb") as stream:
            stream.write(output);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,name,src_dir_fd=d,dst_dir_fd=d)
        created=False
        # The previous temp path no longer exists after an atomic replacement.
        os.fsync(d)
    finally:
        if created:os.unlink(tmp,dir_fd=d)
        os.close(d)

def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument("--slot",type=int,choices=range(len(SLOTS)),required=True)
    args=parser.parse_args(argv)
    try:
        d=open_profile();os.close(d)
    except OSError:return 1
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import tkinter as tk
    from tkinter import filedialog,ttk
    from mayos_ui import setup
    # The shell's X11 identity is ASCII; localized presentation is independent.
    root=setup("MayOS Theme Import","550x446",(460,410),icon_name="ThemeImport")
    visible_title="MayOS 本地主题图片"
    root.title(visible_title)
    if hasattr(root,"mayos_titlebar"):root.mayos_titlebar.title=visible_title
    frame=ttk.Frame(root,padding=16);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text=f"本地壁纸 · {SLOTS[args.slot]}",style="Title.TLabel").pack(anchor="w")
    status=tk.StringVar(value="选择本地 PNG、JPG 或 WebP；先确认显示方式，再保存。")
    text=ttk.Label(frame,textvariable=status,style="Muted.TLabel",wraplength=485)
    text.pack(anchor="w",pady=(7,8),fill="x")
    choice=tk.StringVar(value="fit")
    controls=ttk.Frame(frame);controls.pack(fill="x",pady=(0,4))
    ttk.Label(controls,text="显示方式").pack(side="left",padx=(0,14))
    preview=ttk.Label(frame,text="尚未选择图片",anchor="center")
    preview.pack(fill="both",expand=True)
    actions=ttk.Frame(frame);actions.pack(fill="x",pady=(12,0))
    source=[]
    selection=[]
    def refresh():
        if not source:return
        try:
            origin=source[0]
            im=compose(origin,choice.get())
            rendered=io.BytesIO();im.resize((384,216),Image.Resampling.LANCZOS).save(rendered,"PNG")
            material=tk.PhotoImage(data=base64.b64encode(rendered.getvalue()).decode("ascii"),format="png")
        except (OSError,ValueError,MemoryError,tk.TclError):
            selection.clear();preview.configure(image="",text="无法预览");preview.image=None
            status.set("无法生成预览，没有保存任何更改。")
            apply.configure(state="disabled");return
        selection[:]=[im]
        preview.configure(image=material,text="");preview.image=material
        status.set(f"原图 {origin.width} × {origin.height} · 保存适配后的 1280 × 720，原图不改动")
        apply.configure(state="normal")
    fit=ttk.Radiobutton(controls,text="完整显示",value="fit",variable=choice,command=refresh,state="disabled")
    crop=ttk.Radiobutton(controls,text="铺满（居中裁剪）",value="crop",variable=choice,command=refresh,state="disabled")
    fit.pack(side="left",padx=(0,14));crop.pack(side="left")
    def choose():
        downloads=Path.home()/"Downloads"
        file=filedialog.askopenfilename(parent=root,title="选择要预览的本地图片",
            initialdir=downloads if downloads.is_dir() else Path.home(),filetypes=[
            ("图片","*.png *.jpg *.jpeg *.webp"),("所有文件","*")])
        if not file:return
        try:
            im=read_image(snapshot(file))
        except (OSError,ValueError,MemoryError,Image.DecompressionBombError,Image.DecompressionBombWarning) as err:
            source.clear();selection.clear();preview.configure(image="",text="无法预览");preview.image=None
            status.set(str(err) if type(err) is ValueError else "无法读取这张图片。没有保存任何更改。")
            fit.configure(state="disabled");crop.configure(state="disabled");apply.configure(state="disabled");return
        source[:]=[im]
        choice.set("fit")
        fit.configure(state="normal");crop.configure(state="normal")
        refresh()
    def save():
        if not selection:return
        try:commit(args.slot,selection[0])
        except (OSError,ValueError):
            status.set("保存失败，未覆盖其他主题或原有导入。")
            return
        status.set("已保存适配结果，原图不改动。返回壁纸页选择「使用」。")
        apply.configure(state="disabled")
    ttk.Button(actions,text="选择图片…",command=choose).pack(side="left")
    ttk.Button(actions,text="关闭",command=root.destroy).pack(side="right")
    apply=ttk.Button(actions,text="保存这张图片",state="disabled",command=save)
    apply.pack(side="right",padx=(0,8))
    root.mainloop()
    return 0

if __name__=="__main__":raise SystemExit(main())
