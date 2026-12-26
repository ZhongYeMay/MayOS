"""Screen-only MayOS system-menu → Launchpad → stock Files navigation.

The caller supplies genuine native QMP frames and normal mouse clicks, plus the
strict source-visible controls. No shortcut, text input, direct process,
guest shell, file-manager invocation, or extra guest interface is used.
"""
import re
import subprocess
from PIL import Image

FRAME=(1920,1080)
GATES=("b6-thunar-system-menu","b6-thunar-launcher")
# Source gui.c:2684–2701 and kernel/design_palette.h; one coherent palette.
PALETTES=(
    (0x050506,0x101013,0x35353c,0x29292e),  # dark
    (0x050506,0x101013,0x35353c,0x23464b),  # dark Miku
    (0x050506,0x101013,0x88888c,0x404045),  # dark high contrast
    (0xf5f5f6,0xffffff,0xd9d9dd,0xe4e4e8), # light
    (0xf5f5f6,0xffffff,0xd9d9dd,0xd2eff0), # light Miku
    (0xf5f5f6,0xffffff,0x66666a,0xc7c7ca), # light high contrast
)
LANG={
    "zh":("应用启动台","关于mayos","设置","搜索应用","文件管理器"),
    "en":("applicationlauncher","aboutmayos","settings","searchapplications","files"),
}
def edge(v):return (3*v+1)//2
def region(x0,y0,x1,y1):return tuple(edge(v) for v in (x0,y0,x1,y1))
def rgb(v):return (v>>16&255,v>>8&255,v&255)
def flat(im,box,color):
    a=im.crop(region(*box)).getcolors(maxcolors=2)
    return a is not None and len(a)==1 and a[0][1]==rgb(color)
def frame_rgb(im):
    return im.convert("RGB") if im is not None and getattr(im,"size",None)==FRAME else None
def card(im,x,y,w,h,r,line,fill):
    # ui_card = source soft_roundrect outer line, inset 1px interior. Verify
    # straight rails away from corners/text and the immediate internal surface.
    m=(x+w//2,y+h//2)
    outer=((m[0]-6,y,m[0]+6,y+1),(m[0]-6,y+h-1,m[0]+6,y+h),
           (x,m[1]-5,x+1,m[1]+5),(x+w-1,m[1]-5,x+w,m[1]+5))
    inner=((m[0]-6,y+2,m[0]+6,y+4),(m[0]-6,y+h-4,m[0]+6,y+h-2),
           (x+2,m[1]-5,x+4,m[1]+5),(x+w-4,m[1]-5,x+w-2,m[1]+5))
    return all(flat(im,b,line) for b in outer) and all(flat(im,b,fill) for b in inner)
def norm(s):return re.sub(r"\s+","",s).lower()
def label(im,box,want,words,lang):
    # Real source glyphs only, native PSM7 first then a bounded NN enlargement.
    # Never use whole-screen text, fuzzy substitutions or source label templates.
    cut=im.crop(region(*box))
    models=("chi_sim+eng","chi_sim") if lang=="zh" else ("eng",)
    for scale in (1,2):
        q=cut if scale==1 else cut.resize((cut.width*2,cut.height*2),Image.Resampling.NEAREST)
        for model in models:
            if norm(words(q,lang=model,psm="7"))==want:return True
    return False
def bar_target(im,words):
    im=frame_rgb(im)
    if im is None:return None,"no-frame"
    try:
        # gui.c:2885-2912, first top bar menu begins x6 and is branded at x17.
        dark=flat(im,(0,3,5,28),0x050506)
        light=flat(im,(0,3,5,28),0xf9f9fb)
        rails=(0x171719,0x88ced1) if dark else (0xd9d9dd,0x66666a,0x88ced1)
        if not (dark or light) or not any(flat(im,(1,31,80,32),c) for c in rails):
            return None,"bar-pixels"
        if not label(im,(7,2,90,29),"mayos",words,"en"):
            return None,"bar-label"
        # Previously exercised actual top-left MayOS menu target, inside the
        # just-verified source control, not a blind blank desktop click.
        return (32,18),"match"
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):return None,"ocr"
def menu_target(im,words):
    im=frame_rgb(im)
    if im is None:return None,"no-frame"
    try:
        # gui.c:5069-5082,5257-5277,5297-5310. All stocked zh/en labels fit
        # min width 218; mandatory rows launchpad/About/Settings are first.
        palettes={(p[1],p[2]) for p in PALETTES}
        shapes=[(p,ln,n) for p,ln in palettes for n in range(3,7)
                if card(im,6,34,218,12+n*32,13,ln,p)]
        if len(shapes)!=1:return None,"menu-pixels"
        p,ln,n=shapes[0]
        # Cursor is up on top bar. All three mandatory rows must still be
        # unhovered, legible, same-language native menu rows in this pane.
        for i in range(3):
            y=40+i*32
            if not (flat(im,(13,y+8,19,y+25),p) and flat(im,(205,y+8,215,y+25),p)):
                return None,"menu-row-pixels"
        for lang,names in LANG.items():
            if all(label(im,(16,40+i*32+1,218,40+i*32+30),names[i],words,lang) for i in range(3)):
                return ((edge(108),edge(56)),lang),"match"
        return None,"menu-labels"
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):return None,"ocr"
def icon_visible(im,box,background):
    # The stock Files tile has a centered 36x36 painted icon. Require actual
    # visible contrasting strokes, not a rectangle bearing text alone. This
    # does not compare to a screenshot or embed an icon template.
    cut=im.crop(region(*box));w,h=cut.size;base=rgb(background)
    ink=[(i%w,i//w) for i,c in enumerate(cut.getdata()) if max(abs(a-b) for a,b in zip(c,base))>=36]
    if not ink:return False
    return (45<=len(ink)<=w*h*.65
            and len({x for x,y in ink})>=15 and len({y for x,y in ink})>=12)
def files_tile_target(im,words,lang):
    im=frame_rgb(im)
    if im is None:return None,"no-frame"
    if lang not in LANG:return None,"language"
    try:
        # gui.c:4919–4962; launcher fixed logical x212/y112,w856,h450.
        # show only a same-palette panel, empty (unfiltered) search field and
        # initially selected first tile; the source first AppEntry is Files.
        palette=[]
        for bg,p,ln,selected in PALETTES:
            if card(im,212,112,856,450,24,ln,p) and card(im,237,175,806,40,14,ln,bg):
                palette.append((bg,p,ln,selected))
        if not palette:return None,"launcher-pixels"
        if not label(im,(229,125,565,164),LANG[lang][0],words,lang):
            return None,"launcher-title"
        if not label(im,(274,181,535,208),LANG[lang][3],words,lang):
            return None,"launcher-search"
        for bg,p,ln,selected in palette:
            for h,dy,iy in ((74,48,7),(94,56,11)):
                if not card(im,237,240,151,h,14,ln,selected):continue
                # Name row must itself be contained in the confirmed tile.
                if not icon_visible(im,(294,240+iy,330,240+iy+36),selected):continue
                if label(im,(241,240+dy-3,384,240+dy+23),LANG[lang][4],words,lang):
                    return (edge(312),edge(240+h//2)),"match"
        return None,"files-tile"
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):return None,"ocr"

def launch_thunar(q,frame,wait_frame,words):
    """Verified physical topbar/menu/tile clicks; return one fixed marker.

    Caller registers GATES and independently requires real Thunar/home frames.
    This helper's menu and tile gates do not read serial, use text input, or
    treat a marker as visual proof. It does not retry any physical click.
    """
    point=None;state="not-run"
    def run_gate(check,gate,stage,seconds=40):
        nonlocal point,state
        def predicate(im):
            nonlocal point,state
            point,state=check(im)
            return point is not None
        try:
            wait_frame(q,frame,predicate,seconds=seconds,gate=gate)
        except ValueError:
            print("Native launcher diagnostic (non-acceptance): stage="+stage+" visual="+state,flush=True)
            raise
        if point is None:raise ValueError("native launcher target not positively observed")
        return point
    bar=run_gate(lambda im:bar_target(im,words),GATES[0],"bar")
    q.click(*bar)
    menu,lang=run_gate(lambda im:menu_target(im,words),GATES[0],"system-menu")
    q.click(*menu)
    tile=run_gate(lambda im:files_tile_target(im,words,lang),GATES[1],"files-tile")
    q.click(*tile)
    return "verified-tile-click"
