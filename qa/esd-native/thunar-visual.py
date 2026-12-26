"""Bounded same-window Thunar visual evidence (QA only; no X11 or VM access).

All geometry is inferred from a single native 1080p frame; no historical
image, coordinate template, process data, or screenshot is loaded here.
Call thunar_visual(im, words, prior=None, expected_home=None).
Return (matched, fixed_evidence, opaque in-memory binding or None).
The caller must separately prove the actual launch/focus and Ctrl+L actions.
"""
import csv
import io
import re
import subprocess
import time
import unicodedata
from collections import defaultdict
from PIL import Image

FRAME=(1920,1080)
MENUS={"en":("file","edit","view","go","bookmarks","help"),
       "zh":("文件","编辑","视图","转到","书签","帮助")}
MODELS={"en":"eng","zh":"chi_sim"}
MAX_SECONDS=18
MAX_CALLS=16
THUNAR_STATES=frozenset(("no-native-frame","no-prior-binding","native-menu-open","no-menubar",
    "no-coherent-menu","no-thunar-title","no-location-toolbar","no-file-pane","different-window",
    "wrong-or-unreadable-home","visual-budget","visual-unavailable","thunar-title","same-window-menu",
    "location-toolbar","file-pane","same-thunar-window","address-entry","exact-home",
    "no-mayos-files-focus","mayos-files-focus","no-location-selection","address-selected","ambiguous-window","unsupported-home","unselected-address-suffix","zh","en"))


class Budget(Exception):
    pass


def compact(s):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",s).lower())


def optical_text(s):
    # Decorative quote/underscore OCR artifacts are not menu semantics.
    return re.sub(r'["“”‘’_]',"",compact(s))


def menu_text(s):
    return re.sub(r"\([a-z]\)","",optical_text(s))


def dist(a,b):
    return max(abs(x-y) for x,y in zip(a,b))


def tokens(raw,size):
    w,h=size; result=[]
    for row in csv.DictReader(io.StringIO(raw),delimiter="\t"):
        try:
            if row["level"]!="5" or float(row["conf"])<0:continue
            token=row["text"].strip()
            x,y,a,b=map(int,(row["left"],row["top"],row["width"],row["height"]))
            if token and 0<=x<x+a<=w and 0<=y<y+b<=h:
                result.append((x,y,x+a,y+b,token))
        except (ValueError,TypeError,KeyError):continue
    return result


def popup_open(ts):
    # The native no-focus MayOS application popup grabs the next key.
    # Restrict this veto to its top-left screen strip, not the file body.
    t=compact(" ".join(a[4] for a in ts if 0<=a[0]<600 and 44<=a[1]<300))
    signals=(("最小化" in t or "minimize" in t),
             ("最大化" in t or "maximize" in t),
             ("关闭窗口" in t or "closewindow" in t or "alt+f4" in t))
    return all(signals)


def seeds(ts):
    """Independent same-baseline lexical hints; never acceptance by themselves."""
    rows=[]
    for lang,labels in MENUS.items():
        hits=[x for x in ts if menu_text(x[4]) in labels]
        for item in hits:
            row=[v for v in hits if abs((v[1]+v[3])-(item[1]+item[3]))<=12
                 and abs(v[0]-item[0])<=375]
            ids={labels.index(menu_text(x[4])) for x in row}
            if len(ids)<2:continue
            left=min(z[0] for z in row);top=min(z[1] for z in row);bottom=max(z[3] for z in row)
            right=max(z[2] for z in row)
            if right-left>465 or bottom-top>28:continue
            rows.append((len(ids),lang,left,top,right,bottom))
    # Highest density first and collapse duplicate seed rows.
    out=[]
    for row in sorted(rows,reverse=True):
        if not any(row[1]==v[1] and abs(row[3]-v[3])<=4 and abs(row[2]-v[2])<=30 for v in out):
            out.append(row)
    return out[:8]


def row_runs(p,y,w,tol=7):
    a=0;base=p[0,y]
    for x in range(1,w):
        if dist(p[x,y],base)>tol:
            if x-a>=200:yield a,x,base
            a=x;base=p[x,y]
    if w-a>=200:yield a,w,base


def header_spans(im,seed):
    _,lang,l,t,r,b=seed
    p=im.load();w,h=im.size
    found=[]
    for y in range(max(2,t-10),min(h-2,b+10)):
        for a,z,base in row_runs(p,y,w):
            if not (1<=a<z<=w-1 and 470<=z-a<=1450 and a+2<=l<=a+180 and r<z-8):continue
            if dist(p[a-1,y],base)<5 or dist(p[z,y],base)<5:continue
            for group in found:
                if abs(group[0]-a)<=4 and abs(group[1]-z)<=4:
                    group[2].add(y)
                    break
            else:found.append([a,z,{y}])
    for a,z,ys in sorted(found,key=lambda q:len(q[2]),reverse=True)[:3]:
        if len(ys)>=2:yield a,z,t,b,lang


def entry_rect(im,l,r,menu_bottom):
    """Find real long inset Gtk entry background below, not an OCR word box."""
    p=im.load(); w,h=im.size; width=r-l
    groups=[]
    for y in range(menu_bottom+3,min(h-2,menu_bottom+61)):
        for a,b,base in row_runs(p,y,w,6):
            if not (l+65<=a<=l+min(295,width//2) and r-min(125,width//4)<=b<=r-8
                    and b-a>=max(235,.40*width)):continue
            if dist(p[a-2,y],base)<5 or dist(p[b+1,y],base)<5:continue
            for group in groups:
                if abs(group[0]-a)<=4 and abs(group[1]-b)<=4 and dist(group[3],base)<=7:
                    group[2].add(y);break
            else:groups.append([a,b,{y},base])
    for a,b,ys,base in sorted(groups,key=lambda q:(q[1]-q[0],len(q[2])),reverse=True)[:5]:
        if len(ys)<3:continue
        # At the blank right interior follow the entry fill vertically.
        x=b-10; mid=sorted(ys)[len(ys)//2]; top=bottom=mid
        while top>menu_bottom and dist(p[x,top-1],base)<=7:top-=1
        while bottom+1<h and bottom<menu_bottom+65 and dist(p[x,bottom+1],base)<=7:bottom+=1
        if not (menu_bottom+2<=top<bottom<h-2 and 20<=bottom-top+1<=54):continue
        if (dist(p[x,top-2],base)<5 or dist(p[x,bottom+2],base)<5):continue
        yield (a,top,b,bottom+1)


def divider(im,l,r,entry):
    """Real vertical separator between sidebar and file pane under toolbar."""
    p=im.load();w,h=im.size
    y0=entry[3]+22; y1=min(h-10,y0+210)
    if y1-y0<140:return None
    for x in range(l+95,min(r-170,l+330)):
        hits=0
        for y in range(y0,y1,3):
            a,b,c=p[x-2,y],p[x,y],p[x+2,y]
            if max(dist(a,b),dist(b,c))>=6:hits+=1
        if hits>=.75*len(range(y0,y1,3)):
            return x
    return None


def title_ok(t):
    s=compact(t).replace("–","-").replace("—","-")
    # Installed gate is a fresh stock account at the actual home basename.
    return s=="mayos-thunar"


def tight_title(im,l,r,t):
    # Contrast against blank same-row margins to isolate the actual title
    # text within its decorated band. No screenshot templates or OCR edits.
    x0=l+(r-l)//5;x1=r-(r-l)//5;y0=t-35;y1=t-4
    if y0<48:return None
    p=im.load();pts=[]
    for y in range(y0,y1):
        base=p[x0+3,y]
        if dist(base,p[x1-4,y])>18:continue
        for x in range(x0+8,x1-8):
            if dist(p[x,y],base)>=45:pts.append((x,y))
    if not pts:return None
    box=(min(x for x,y in pts)-3,min(y for x,y in pts)-2,
         max(x for x,y in pts)+4,max(y for x,y in pts)+3)
    return box if 45<=box[2]-box[0]<=240 and 9<=box[3]-box[1]<=25 else None


def geometric_headers(im,check):
    """Use actual long entry shape and adjacent wider window header.
    This fallback is needed when native-sized text has no whole-frame tokens.
    """
    p=im.load();w,h=im.size; groups=[]
    for y in range(72,h-280,4):
        if y%40==0:check()
        for a,b,base in row_runs(p,y,w,6):
            if not (80<=a<b<=w-10 and 235<=b-a<=1100 and dist(p[a-2,y],base)>=5 and dist(p[b+1,y],base)>=5):continue
            for group in groups[-24:]:
                if y-max(group[2])<=32 and abs(group[0]-a)<=4 and abs(group[1]-b)<=4 and dist(group[3],base)<=7:
                    group[2].add(y);break
            else:groups.append([a,b,{y},base])
    out=[]
    for a,b,ys,base in sorted(groups,key=lambda q:len(q[2]),reverse=True)[:60]:
        check()
        if len(ys)<4 or not 12<=max(ys)-min(ys)<=53:continue
        top=min(ys);span=[]
        for y in range(top-34,top-6):
            if y<55:continue
            for l,r,bg in row_runs(p,y,w):
                if (1<=l<r<=w-1 and 470<=r-l<=1450 and l+65<=a<=l+295
                    and r-125<=b<=r-8 and dist(p[l-1,y],bg)>=5 and dist(p[r,y],bg)>=5):
                    span.append((l,r))
        for l,r in sorted(set(span),key=span.count,reverse=True)[:2]:
            if len([q for q in span if abs(q[0]-l)<=4 and abs(q[1]-r)<=4])<2:continue
            t,bottom=top-24,top-7
            if not any(abs(q[0]-l)<=8 and abs(q[1]-r)<=8 and abs(q[2]-t)<=9 for q in out):
                out.append((l,r,t,bottom,"both"))
    return out[:8]


def crop_ocr(im,box,scale,lang,ocr,psm="7"):
    l,t,r,b=box
    if not (0<=l<r<=im.width and 0<=t<b<=im.height):return ""
    cut=im.crop(box)
    if scale>1:cut=cut.resize((cut.width*scale,cut.height*scale),Image.Resampling.NEAREST)
    return ocr(cut,lang=lang,psm=psm)


def same_binding(a,b):
    return (type(b) is tuple and len(a)==len(b)==10 and b[-1] in MENUS
            and all(type(v) is int for v in b[:-1]) and a[-1]==b[-1]
            and all(abs(x-y)<=8 for x,y in zip(a[:-1],b[:-1])))


def focus_topbar(im,ts,ocr):
    # Current installed x11_menu_refresh derives this combination from the
    # real _NET_ACTIVE_WINDOW's NATIVE_FILES app. Files alone is not enough:
    # an embedded or background file view has a different top menu sequence.
    accepted={"mayosfilesgowindowhelp","mayos文件管理器前往窗口帮助"}
    top=sorted((v for v in ts if v[0]<750 and 0<=v[1]<45),key=lambda z:z[0])
    raw_top="".join(v[4] for v in top)
    if optical_text(raw_top) in accepted:return True
    # Source glyphs at the native topbar can be tiny: use the true language
    # model first, with mixed and other single-language models as fallbacks.
    # Every attempt reads the same fixed chrome crop and shares the outer
    # 16-call/18-second cap. Never repair or replace words that OCR misreads.
    zh_hint=bool(re.search(r"[\u3400-\u9fff]",raw_top))
    langs=("chi_sim","eng","chi_sim+eng") if zh_hint else ("eng","chi_sim","chi_sim+eng")
    for scale in (1,2):
        for lang in langs:
            if optical_text(crop_ocr(im,(0,0,830,45),scale,lang,ocr)) in accepted:return True
    return False


def selected_entry(im,entry):
    # Ctrl+L's real ThunarLocationEntry accepts focus and selects the entire
    # text. Verify a coherent selection background behind the address; a
    # normal unselected entry with the same path is not proof of that action.
    p=im.load();a,t,b,d=entry
    base=p[b-15,(t+d)//2]
    groups=[]
    for y in range(t+4,d-4):
        left=a+20;right=min(b-12,a+220);x=left
        while x<right:
            c=p[x,y];z=x+1
            while z<right and dist(p[z,y],c)<=5:z+=1
            if a+20<=x<=a+48 and 60<=z-x<=175 and dist(c,base)>=18:
                for group in groups:
                    if abs(x-group[0])<=3 and abs(z-group[1])<=3 and dist(c,group[2])<=7:
                        group[3].add(y);break
                else:groups.append([x,z,c,{y}])
            x=z
    for x,z,c,ys in groups:
        if len(ys)<3 or max(ys)-min(ys)<8:continue
        # Selection is a filled band, not a few glyphs or caret.
        total=(z-x)*(max(ys)-min(ys)+1)
        count=sum(dist(p[xx,yy],c)<=7 for xx in range(x,z) for yy in range(min(ys),max(ys)+1))
        if count<.58*total:continue
        # The exact home path has no leading/trailing whitespace. OCR can
        # omit those spaces, so require visible ink at both physical ends of
        # the selected band (allowing ordinary glyph side bearings).
        sy,ey=min(ys),max(ys)+1
        occupied=[xx for xx in range(x,z)
                  if any(dist(p[xx,yy],c)>=24 for yy in range(sy,ey))]
        if not occupied or occupied[0]-x>3 or z-1-occupied[-1]>3:continue
        # After the original Gtk file icon but before the highlight, reject
        # contiguous unselected ink too. The existing independent suffix
        # and whole-field checks still apply after this physical proof.
        if any(dist(p[xx,yy],p[b-10,yy])>=24 and
               ((xx+1<x and dist(p[xx+1,yy],p[b-10,yy])>=24) or
                (yy+1<ey and dist(p[xx,yy+1],p[b-10,yy+1])>=24))
               for xx in range(a+20,x) for yy in range(sy,ey)):continue
        return (x,sy,z,ey)
    return None


def selected_band_read(im,box,ocr):
    # Read the SAME complete selected pixels, without a strip of unselected
    # entry background which Tesseract can mistake for a slash or a letter.
    # Pad only outside the physical highlight, using its dominant real color.
    # No text is drawn, edited, substituted, suggested or whitelisted.
    cut=im.crop(box)
    n=cut.width*cut.height
    if n<1:return ""
    count,background=max(cut.getcolors(n),key=lambda item:item[0])
    if count<.55*n:return ""
    padded=Image.new("RGB",(cut.width+14,cut.height+8),background)
    padded.paste(cut,(7,4))
    pix=padded.resize((padded.width*3,padded.height*3),Image.Resampling.NEAREST)
    return ocr(pix,lang="eng",psm="7").rstrip("\r\n")


def suffix_clear(im,entry,selection):
    # Ctrl+L selects the entire path. Check the remaining actual entry for
    # contrasting ink after the selected text, not just the selected crop.
    # A two-pixel caret at the selection boundary is not path content.
    p=im.load();a,t,b,d=entry;sx,sy,sr,sb=selection
    left,right=sr+3,b-9
    if left>=right:return True
    top,bottom=max(t+5,sy),min(d-5,sb)
    for y in range(top,bottom):
        base=p[b-10,y]
        for x in range(left,right):
            if dist(p[x,y],base)>=24:
                # Require spatial ink support; isolated raster noise is not
                # a suffix. No OCR characters are repaired or stripped.
                if ((x+1<right and dist(p[x+1,y],base)>=24) or
                    (y+1<bottom and dist(p[x,y+1],p[b-10,y+1])>=24)):
                    return False
    return True


def thunar_visual(im,words,prior=None,expected_home=None):
    if im is None or getattr(im,"size",None)!=FRAME:return False,("no-native-frame",),None
    if expected_home is not None and expected_home!="/home/mayos":
        return False,("unsupported-home",),None
    if expected_home is not None and prior is None:
        return False,("no-prior-binding",),None
    begin=time.monotonic();calls=0
    def check():
        if time.monotonic()-begin>=MAX_SECONDS:raise Budget
    def ocr(img,**kw):
        nonlocal calls
        check()
        if calls>=MAX_CALLS:raise Budget
        calls+=1
        result=words(img,**kw)
        check()
        return result
    phase="no-menubar"
    try:
        im=im.convert("RGB")
        ts=tokens(ocr(im,lang="chi_sim+eng",psm="11",tsv=True),im.size)
        if popup_open(ts):return False,("native-menu-open",),None
        if not focus_topbar(im,ts,ocr):return False,("no-mayos-files-focus",),None
        candidates=[]
        def add(candidate):
            l,r,t,b,lang=candidate
            if t<55 or b>=im.height-90:return
            # Duplicate hints of one actual pane are not multiple windows.
            if not any(abs(q[0]-l)<=9 and abs(q[1]-r)<=9 and abs(q[2]-t)<=12 for q in candidates):
                candidates.append(candidate)
        # The previous frame gives a legitimate current-frame search origin;
        # it does not satisfy any current OCR, geometry, focus or path check.
        if (type(prior) is tuple and len(prior)==10 and prior[-1] in MENUS
            and all(type(v) is int for v in prior[:-1])):
            add((*prior[:4],prior[-1]))
        for seed in seeds(ts):
            for candidate in header_spans(im,seed):add(candidate)
        # Always search real address boxes too, so an obscured second window
        # or tiny Chinese menu cannot be silently ignored by lexical seeds.
        for candidate in geometric_headers(im,check):add(candidate)
        # A second independently visible address/side-pane window is already
        # ambiguous, even if its tiny title or one localized menu OCR fails.
        # Do not let incomplete recognition of the active other window make
        # a background home window the unique accepted witness.
        plausible=[]
        for l,r,t,b,hint in candidates:
            check()
            if any(divider(im,l,r,e) is not None for e in entry_rect(im,l,r,b)):
                if not any(abs(q[0]-l)<=9 and abs(q[1]-r)<=9 and abs(q[2]-t)<=12 for q in plausible):
                    plausible.append((l,r,t,b,hint))
        if len(plausible)>1:return False,("ambiguous-window",),None
        results=[]; seen_menus=[]; bound_failures=set()
        for l,r,t,b,hint in candidates:
            check()
            if any(abs(q[0]-l)<=9 and abs(q[1]-r)<=9 and abs(q[2]-t)<=12 for q in seen_menus):continue
            phase="no-coherent-menu"
            menu_boxes=[(l+4,t-up,min(r-3,l+475),b+down) for up,down in ((7,5),(4,4),(2,2))]
            langs=(hint,) if hint in MENUS else ("en","zh")
            lang=None
            for lang_candidate in langs:
                wanted="".join(MENUS[lang_candidate])
                if any(menu_text(crop_ocr(im,box,2,MODELS[lang_candidate],ocr))==wanted for box in menu_boxes):
                    lang=lang_candidate; break
            if lang is None:continue
            seen_menus.append((l,r,t))
            if len(seen_menus)>1:return False,("ambiguous-window",),None
            phase="no-thunar-title"
            tight=tight_title(im,l,r,t)
            title_boxes=([tight] if tight else [])+[(l+(r-l)//5,t-up,r-(r-l)//5,t-down)
                             for up,down in ((26,12),(25,8),(34,5))]
            if not any(title_ok(crop_ocr(im,box,3,"eng",ocr)) for box in title_boxes):
                continue
            phase="no-location-toolbar"
            for entry in entry_rect(im,l,r,b):
                check()
                split=divider(im,l,r,entry)
                if split is None:
                    phase="no-file-pane";continue
                binding=(l,r,t,b,*entry,split,lang)
                if prior is not None and not same_binding(binding,prior):
                    phase="different-window";continue
                if expected_home is None:
                    results.append((("thunar-title","same-window-menu","location-toolbar","file-pane",lang,
                                     "mayos-files-focus"),binding));break
                selection=selected_entry(im,entry)
                if not selection:
                    phase="no-location-selection";bound_failures.add(phase);continue
                if not suffix_clear(im,entry,selection):
                    phase="unselected-address-suffix";bound_failures.add(phase);continue
                phase="wrong-or-unreadable-home";bound_failures.add(phase)
                a,y,z,d=entry
                sx,sy,sr,sb=selection
                selected_box=(max(a+21,sx-3),max(y+2,sy-2),min(z-4,sr+4),min(d-2,sb+3))
                selected_path=crop_ocr(im,selected_box,3,"eng",ocr).rstrip("\r\n")
                # A plausible but different absolute path is a rejection.
                # Retry only a non-path; no expected string goes into the OCR.
                if not selected_path.startswith("/"):
                    selected_path=selected_band_read(im,selection,ocr)
                if selected_path not in (expected_home,expected_home+"/"):continue
                # Also OCR the WHOLE real input content excluding only the
                # original file icon. A partial highlight can never prove home.
                full_boxes=((a+23,y+3,z-7,d-3),(a+25,y+4,z-8,d-4))
                for box,scale in ((full_boxes[0],3),(full_boxes[1],2),(full_boxes[1],3)):
                    full_path=crop_ocr(im,box,scale,"eng",ocr).rstrip("\r\n")
                    if full_path==selected_path:
                        results.append((("same-thunar-window","address-entry","exact-home",lang,
                                         "address-selected","mayos-files-focus"),binding));break
                if results:break
        if len(results)==1 and len(seen_menus)==1:
            check()  # Last geometry must also satisfy the hard native-frame deadline.
            return True,*results[0]
        # A smaller fragment of this Gtk entry can have a different origin.
        # Its later rejection must not hide why the correctly bound entry
        # failed. This changes only failure diagnostics, not any pass path.
        for reason in ("wrong-or-unreadable-home","unselected-address-suffix","no-location-selection"):
            if reason in bound_failures:return False,(reason,),None
        return False,(phase,),None
    except Budget:
        return False,("visual-budget",),None
    except (OSError,ValueError,TypeError,KeyError,csv.Error,subprocess.SubprocessError):
        return False,("visual-unavailable",),None
