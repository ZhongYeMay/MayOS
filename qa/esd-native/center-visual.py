"""Conservative screenshot-only candidate. No guest-log coordinates or model templates.

The caller supplies one native PIL frame and a words(im, ..., tsv=...) OCR
adapter. Geometry and OCR come from the same untouched frame. Synthetic source
rendering verifies component logic, not genuine GTK/VM acceptance.
"""
import csv
import io
import re
import subprocess
import time
from collections import defaultdict
from PIL import Image

FRAME=(1920,1080)
# A frame's work must stop independently of guest/visual evidence. The caller
# already caps each individual Tesseract process at 25 seconds. Check before
# and after every call (even a positive final result cannot overrun our budget).
FRAME_SECONDS=18.0
MAX_OCR_CALLS=24
MAX_TITLE_ANCHORS=6
MAX_PANELS=4
MAX_ARRANGEMENTS=6
MAX_SHAPES=64

class FrameBudget(Exception):
    pass
LABELS={
    "zh":("通知中心","勿扰模式","提示音","按应用设置"),
    "en":("notificationcenter","donotdisturb","sound","appsettings"),
}
MODEL={"zh":"chi_sim","en":"eng"}

def label_text(s):
    return re.sub(r"\s+","",s).lower().rstrip("….，。、,")
def dist(a,b):
    return max(abs(x-y) for x,y in zip(a,b))
def bbox_union(boxes):
    return (min(b[0] for b in boxes),min(b[1] for b in boxes),
            max(b[2] for b in boxes),max(b[3] for b in boxes))

def title_boxes(raw,w,h):
    """Exact complete TSV lines only, never substrings or union of frames."""
    rows=defaultdict(list)
    for row in csv.DictReader(io.StringIO(raw),delimiter="\t"):
        try:
            if row["level"]!="5" or float(row["conf"])<0 or not row["text"].strip():continue
            x,y,a,b=[int(row[k]) for k in ("left","top","width","height")]
            if not (0<=x<x+a<=w and 0<=y<y+b<=h):continue
            key=tuple(int(row[k]) for k in ("page_num","block_num","par_num","line_num"))
            rows[key].append((int(row["word_num"]),row["text"],(x,y,x+a,y+b)))
        except (KeyError,TypeError,ValueError):continue
    result=[]
    for words in rows.values():
        words.sort()
        t=label_text("".join(z[1] for z in words))
        lang=next((l for l,caps in LABELS.items() if t==caps[0]),None)
        if lang:
            result.append((lang,bbox_union([z[2] for z in words])))
    return result

def run_flat(get,seed,limit,base,tol=12):
    if dist(get(seed),base)>tol:return None
    a=b=seed
    while a>0 and dist(get(a-1),base)<=tol:a-=1
    while b+1<limit and dist(get(b+1),base)<=tol:b+=1
    return a,b+1

def panels(im,anchor):
    """Find actual bounded, flat-margin content pane near its left title.

    Not a template of a screenshot or a fixed absolute center coordinate.
    A title in the decoration, a fallback status card, an unbounded backdrop,
    or an occluded/split content panel cannot alone establish this region.
    """
    x,y,r,b=anchor
    p=im.load(); w,h=im.size
    if not (7<=b-y<=45 and 24<=r-x<=300):return
    seed=(x+r)//2
    seen=set()
    for yy in (y-4,y-7,y-10,b+3,b+6):
        if not 1<=yy<h-1:continue
        base=p[seed,yy]
        horiz=run_flat(lambda i:p[i,yy],seed,w,base)
        if horiz is None:continue
        l,u=horiz
        if not (2<=l<u<=w-2 and 345<=u-l<=750 and 3<=x-l<=40 and r<u-8):continue
        vertical=[]
        for xx in (l+4,l+7,u-5,u-8):
            z=run_flat(lambda i:p[xx,i],yy,h,base)
            if z and z[0]<y and b<z[1] and 375<=z[1]-z[0]<=760 and 3<=y-z[0]<=42:
                vertical.append(z)
        if len(vertical)<3:continue
        t=max(a for a,_ in vertical);d=min(k for _,k in vertical)
        if not 375<=d-t<=760 or max(a for a,_ in vertical)-min(a for a,_ in vertical)>12 or max(k for _,k in vertical)-min(k for _,k in vertical)>12:continue
        # Three independent horizontal margin/header bands support the same
        # boundary, and both boundary edges contrast with exterior pixels.
        support=0
        for test_y in (t+3,t+6,b+5,b+9,d-4,d-7):
            if not t<=test_y<d:continue
            xs=(l+3,l+7,u-8,u-4)
            if (all(dist(p[xx,test_y],base)<=12 for xx in xs)
                and dist(p[l-2,test_y],base)>12 and dist(p[u+1,test_y],base)>12):
                support+=1
        box=(l,t,u,d)
        if support>=3 and box not in seen:
            seen.add(box);yield box,base

def components(im,box,base,threshold):
    """8-connected foreground components from actual native header pixels."""
    l,t,r,b=box
    crop=im.crop(box); w,h=crop.size
    bits=bytearray(dist(c,base)>=threshold for c in crop.getdata())
    for i in range(w*h):
        if not bits[i]:continue
        bits[i]=0;queue=[i];pts=[]
        for j in queue:
            x=j%w;y=j//w;pts.append((x,y))
            for dy in (-1,0,1):
                for dx in (-1,0,1):
                    xx=x+dx;yy=y+dy
                    if 0<=xx<w and 0<=yy<h and bits[yy*w+xx]:
                        k=yy*w+xx;bits[k]=0;queue.append(k)
        a=min(x for x,y in pts);c=max(x for x,y in pts)+1
        q=min(y for x,y in pts);d=max(y for x,y in pts)+1
        W=c-a;H=d-q
        if W<10 or H<10:continue
        top=len({x for x,y in pts if y-q<=2})/W
        bottom=len({x for x,y in pts if d-y<=3})/W
        left=len({y for x,y in pts if x-a<=2})/H
        right=len({y for x,y in pts if c-x<=3})/H
        # Rectangular chrome (may have rounded corners), not arbitrary words.
        if min(top,bottom)<.60 or min(left,right)<.45:continue
        yield (a+l,q+t,c+l,d+t)

def arrangements(im,panel,base,title,check):
    l,t,r,b=panel
    y=title[1]
    band=(l+4,y+30,r-4,min(b,y+125))
    if band[3]-band[1]<40:return
    found=set()
    for threshold in (15,25,40):
        check()
        shapes=[]
        for shape in components(im,band,base,threshold):
            shapes.append(shape)
            if len(shapes)>MAX_SHAPES:raise FrameBudget
        check()
        squares=[z for z in shapes if 11<=z[2]-z[0]<=27 and 11<=z[3]-z[1]<=27 and abs((z[2]-z[0])-(z[3]-z[1]))<=6]
        buttons=[z for z in shapes if 75<=z[2]-z[0]<=220 and 25<=z[3]-z[1]<=60 and 4<=r-z[2]<=35]
        for a in squares:
            check()
            if not 4<=a[0]-l<=26:continue
            mid=lambda z:(z[1]+z[3])/2
            for c in squares:
                if (not 40<=c[0]-a[0]<=200 or abs(mid(a)-mid(c))>4 or c[0]-a[2]<20
                    or abs((a[2]-a[0])-(c[2]-c[0]))>1 or abs((a[3]-a[1])-(c[3]-c[1]))>1):continue
                for d in buttons:
                    if d[0]-c[2]<22 or abs(mid(a)-mid(d))>8 or abs(mid(c)-mid(d))>8:continue
                    item=a,c,d
                    if item not in found:
                        found.add(item);yield item

def tight(im,box,base,padding):
    # Compute a tight native-pixel crop around actual contrasting ink, with
    # padding. Nothing from other widgets/rows is stitched into the image.
    l,t,r,b=box
    if not (0<=l<r<=im.width and 0<=t<b<=im.height):return None
    cut=im.crop(box);w,h=cut.size
    coords=[(i%w,i//w) for i,c in enumerate(cut.getdata()) if dist(c,base)>=36]
    if not coords:return None
    px,py=padding
    a=max(0,min(x for x,y in coords)-px);q=max(0,min(y for x,y in coords)-py)
    c=min(w,max(x for x,y in coords)+px+1);d=min(h,max(y for x,y in coords)+py+1)
    return cut.crop((a,q,c,d))

def slots(im,panel,base,title,arr,padding):
    l,t,r,b=panel;a,c,d=arr
    # Actual rendered label text between the checked visual rectangles. The
    # left and central labels occupy a single coherent row with right button.
    py=min(z[1] for z in arr)-3;dy=max(z[3] for z in arr)+3
    title_rect=(max(l+2,title[0]-8),max(t+1,title[1]-8),min(r-2,title[2]+9),min(b-1,title[3]+9))
    button_rect=(d[0]+4,d[1]+4,d[2]-4,d[3]-4)
    bp=im.getpixel((d[0]+5,d[1]+5))
    specs=[
        (title_rect,base),
        ((a[2]+1,py,c[0]-2,dy),base),
        ((c[2]+1,py,d[0]-2,dy),base),
        (button_rect,bp),
    ]
    crops=[tight(im,box,bg,padding) for box,bg in specs]
    if all(z is not None for z in crops):return crops

def center_visual(im,words):
    """Return bool plus bounded fixed counts, no OCR/window text leaks.

    Must never replace real guest lifecycle/installer/witness checks. False
    means no positively proven visible center, not proof the daemon is absent.
    """
    if im is None or getattr(im,"size",None)!=FRAME:return False,("no-native-frame",)
    begin=time.monotonic()
    calls=0
    def check():
        if time.monotonic()-begin>=FRAME_SECONDS:raise FrameBudget
    def read_ocr(img,**opts):
        nonlocal calls
        check()
        if calls>=MAX_OCR_CALLS:raise FrameBudget
        calls+=1
        result=words(img,**opts)
        check()
        return result
    found_panel=False;found_controls=False;found_slots=False
    try:
        rgb=im.convert("RGB")
        raw=read_ocr(rgb,lang="chi_sim+eng",psm="11",tsv=True)
        anchors=title_boxes(raw,*rgb.size)
        if not anchors:return False,("no-exact-title",)
        if len(anchors)>MAX_TITLE_ANCHORS:raise FrameBudget
        panel_count=0;arr_count=0
        for lang,title in anchors:
            check()
            for panel,base in panels(rgb,title):
                check()
                panel_count+=1
                if panel_count>MAX_PANELS:raise FrameBudget
                found_panel=True
                candidates=list(arrangements(rgb,panel,base,title,check))
                # Pixel shapes can include individual box-like CJK glyphs.
                # Rank the mutually sized, aligned checks; keep a hard cap.
                candidates.sort(key=lambda z:(abs(z[0][0]-panel[0]-12),
                    abs((z[0][2]-z[0][0])-(z[1][2]-z[1][0]))+abs((z[0][3]-z[0][1])-(z[1][3]-z[1][1])),
                    abs(z[0][1]-z[1][1])))
                for arr in candidates[:3]:
                    check()
                    arr_count+=1
                    if arr_count>MAX_ARRANGEMENTS:raise FrameBudget
                    found_controls=True
                    # Native scale first; only safe whitespace margins or
                    # nearest-neighbor OCR changes, never window/frame content.
                    for padding,scale in (((3,6),1),((3,3),1),((4,7),2),((3,3),2),((4,7),3)):
                        check()
                        cuts=slots(rgb,panel,base,title,arr,padding)
                        if cuts is None:continue
                        found_slots=True
                        app_mode="psm-7"
                        for k,cut in enumerate(cuts):
                            q=cut if scale==1 else cut.resize((cut.width*scale,cut.height*scale),Image.Resampling.NEAREST)
                            if label_text(read_ocr(q,lang=MODEL[lang],psm="7"))==LABELS[lang][k]:
                                continue
                            # The right-packed GTK button is already bounded by
                            # actual chrome and its own independently cropped
                            # text. A single-word segmentation is another exact
                            # OCR read of those *same pixels*; never substitute a
                            # character, normalize a confusable, or relax labels.
                            if k==3 and label_text(read_ocr(q,lang=MODEL[lang],psm="8"))==LABELS[lang][k]:
                                app_mode="psm-8"
                                continue
                            break
                        else:
                            check()
                            return True,("exact-title","pane","chrome","same-language-four",f"scale-{scale}",app_mode)
    except FrameBudget:
        return False,("budget",)
    except (OSError,ValueError,TypeError,subprocess.SubprocessError,csv.Error):
        return False,("ocr-unavailable",)
    return False,("exact-title","pane" if found_panel else "no-pane",
                  "chrome" if found_controls else "no-chrome",
                  "slots" if found_slots else "no-slots","no-four")
