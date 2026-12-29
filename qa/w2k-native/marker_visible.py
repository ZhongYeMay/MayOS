"""Private candidate: recognize one complete marker line from one native pane.

Only native RGB pixels are inspected. No guest telemetry, predicted pixel/title
coordinates, generated templates, character substitutions, image stitching, or
cross-frame state. Synthetic components are tests, never acceptance evidence.
Caller must independently prove native controls and same-click owned Show.
"""
import collections
import csv
import io
import math
import subprocess
import time
from PIL import Image

FRAME=(1920,1080)
MAX_COMPONENTS=512
MAX_LINES=4
MAX_CALLS=16
SECONDS=12.0
INK=36
MARGIN=4
WORD='w2kqa'

class Budget(Exception):
    pass

def dist(a,b):
    return max(abs(x-y) for x,y in zip(a,b))

def components(im,check):
    """Local scanline dominant-background mask; preserve all contrasting ink.
    Unsupported rows are obstacles, not guessed background. Bounded 8-neighbor
    detection does not match the marker's glyph shapes or font templates.
    """
    w,h=im.size
    if not (100<=w<=746 and 100<=h<=690 and w*h<=514740):raise Budget
    pix=list(im.getdata())
    bits=bytearray(w*h)
    for y in range(h):
        if y%24==0:check()
        row=pix[y*w:(y+1)*w]
        bg,n=collections.Counter(row).most_common(1)[0]
        if n*5<w*3:
            bits[y*w:(y+1)*w]=b'\1'*w
        else:
            bits[y*w:(y+1)*w]=bytearray(dist(c,bg)>=INK for c in row)
    out=[]
    for n in range(w*h):
        if n%(24*w)==0:check()
        if not bits[n]:continue
        if len(out)>=MAX_COMPONENTS:raise Budget
        q=[n];bits[n]=0
        l=r=n%w;t=b=n//w
        for j,i in enumerate(q):
            if j%2048==0:check()
            x,y=i%w,i//w;l=min(l,x);r=max(r,x);t=min(t,y);b=max(b,y)
            for yy in range(max(0,y-1),min(h,y+2)):
                row=yy*w
                for xx in range(max(0,x-1),min(w,x+2)):
                    k=row+xx
                    if bits[k]:bits[k]=0;q.append(k)
        out.append((l,t,r+1,b+1,len(q)))
    return out

def complete_lines(roi,check):
    """Find bounded entire compact text-line candidates by native ink only.
    Do not select a subset of components from a longer line. Neighboring glyphs can touch or merge at native font sizes. Side chrome is allowed only
    outside the padded crop, and never used as text. All four crop margins
    must be genuine uniform background pixels.
    """
    w,h=roi.size; comps=components(roi,check)
    glyphs=[i for i,(l,t,r,b,n) in enumerate(comps)
            if 2<=r-l<=110 and 6<=b-t<=34 and n>=5 and n<.94*(r-l)*(b-t)]
    seen=set();found=[]
    for i in glyphs:
        check();ai=comps[i];ah=ai[3]-ai[1]
        group=tuple(j for j in glyphs if
            2*max(0,min(ai[3],comps[j][3])-max(ai[1],comps[j][1]))>=min(ah,comps[j][3]-comps[j][1]))
        if not 3<=len(group)<=8 or group in seen:continue
        seen.add(group)
        boxes=sorted((comps[j] for j in group),key=lambda b:b[0]);heights=[b[3]-b[1] for b in boxes]
        l=min(b[0] for b in boxes);t=min(b[1] for b in boxes);r=max(b[2] for b in boxes);b=max(b[3] for b in boxes)
        if not (26<=r-l<=190 and 6<=b-t<=36 and 2*(b-t)<=r-l<=8*(b-t) and min(heights)*3>=max(heights)*2):continue
        if (min(z[3] for z in boxes)-max(z[1] for z in boxes))*3<min(heights)*2:continue
        if any(not -1<=q[0]-p[2]<=max(2,max(heights)//2) for p,q in zip(boxes,boxes[1:])):continue
        if not (MARGIN<l<r<w-MARGIN and MARGIN<t<b<h-MARGIN):continue
        box=(l-MARGIN,t-MARGIN,r+MARGIN,b+MARGIN)
        # Refuse another glyph/punctuation on the same line anywhere in the
        # ROI, even if OCR would ignore it. Only large side structural ink
        # wholly outside the crop may coexist. Horizontal/overlapping ink
        # and clipped/partial glyphs at crop boundaries cannot qualify.
        other=False
        for j,z in enumerate(comps):
            if j in group or z[1]>=b+MARGIN or z[3]<=t-MARGIN:continue
            overlaps=z[0]<box[2] and z[2]>box[0]
            # A thin frame outline may surround a line, but may not enter
            # this crop (the full contrast check below verifies that). Its
            # bounding box alone is not ink occupancy.
            enclosing=(z[0]<box[0] and z[2]>box[2] and z[1]<box[1] and z[3]>box[3] and
                       z[2]-z[0]>=w*.6 and z[4]*5<(z[2]-z[0])*(z[3]-z[1]))
            structural=enclosing or (z[3]-z[1]>=max(40,2*(b-t)) and (z[2]<=box[0] or z[0]>=box[2]))
            if not structural and (overlaps or (z[1]<b and z[3]>t)):
                other=True;break
        if other:continue
        cut=roi.crop(box);cw,ch=cut.size;px=cut.load();base=px[0,0]
        if any(dist(px[x,y],base)>12 for x,y in ((x,0) for x in range(cw))) or any(dist(px[x,ch-1],base)>12 for x in range(cw)) or any(dist(px[0,y],base)>12 or dist(px[cw-1,y],base)>12 for y in range(ch)):continue
        # No background transition within the word's margin; all native text
        # components arise in one visible complete line. Reject unexpected ink
        # outside the complete native text component bounding boxes in this crop.
        clean=True
        for y in range(ch):
            for x in range(cw):
                if dist(px[x,y],base)>=INK and not any(z[0]<=box[0]+x<z[2] and z[1]<=box[1]+y<z[3] for z in boxes):
                    clean=False;break
            if not clean:break
        if not clean:continue
        if len(found)>=MAX_LINES:raise Budget
        found.append((cut,tuple((z[0]-box[0],z[1]-box[1],z[2]-box[0],z[3]-box[1]) for z in boxes)))
    return found

def exact_line(raw,img,boxes,scale):
    # One whole OCR line and one exact token. Every component's native
    # ink box must fall in the recognized word's bbox (small pixel rounding
    # tolerance only). Never strip internal punctuation or confusables.
    if not isinstance(raw,str) or len(raw)>16384:return False
    try:
        rows=[]
        for z in csv.DictReader(io.StringIO(raw),delimiter='\t'):
            if z.get('level')!='5' or not z.get('text','').strip():continue
            conf=float(z['conf'])
            if not math.isfinite(conf) or conf<0:return False
            rows.append((z,conf))
            if len(rows)>1:return False
        if len(rows)!=1:return False
        z,conf=rows[0]
        if z['text'].strip().casefold()!=WORD:return False
        l,t,w,h=(int(z[k]) for k in ('left','top','width','height'));r=l+w;b=t+h
        if not (0<=l<r<=img.width and 0<=t<b<=img.height):return False
        tol=scale*2
        return all(l-tol<=a*scale and t-tol<=c*scale and e*scale<=r+tol and f*scale<=b+tol for a,c,e,f in boxes)
    except (ValueError,TypeError,KeyError,csv.Error):return False

def marker_visible(frame,panel,title,words):
    """One native frame and already independently verified pane/title only."""
    if not isinstance(frame,Image.Image) or frame.size!=FRAME or frame.mode!='RGB':return False
    if (not isinstance(panel,tuple) or not isinstance(title,tuple) or len(panel)!=4 or len(title)!=4 or
        any(type(x) is not int for x in panel+title)):return False
    l,t,r,b=panel;x,y,a,d=title
    if not (2<=l<r<=1918 and 2<=t<b<=1078 and 345<=r-l<=750 and 375<=b-t<=760 and l<x<a<r and t<y<d<b):return False
    # Unchanged source gate's marker ROI, never find text outside this pane.
    roi=frame.crop((l+2,max(t+65,d+36),r-2,b-3))
    end=time.monotonic()+SECONDS;calls=0
    def check():
        if time.monotonic()>=end:raise Budget
    try:
        lines=complete_lines(roi,check)
        positives=0
        for cut,boxes in lines:
            check()
            # Two separate segmentations and native/nearest-only scales.
            # Require agreement, not any positive alternative.
            passed=True
            for scale,psm in ((1,'7'),(2,'7'),(2,'8'),(1,'8')):
                check();calls+=1
                if calls>MAX_CALLS:raise Budget
                im=cut if scale==1 else cut.resize((cut.width*2,cut.height*2),Image.Resampling.NEAREST)
                raw=words(im,lang='eng',psm=psm,tsv=True);check()
                if not exact_line(raw,im,boxes,scale):passed=False;break
            positives+=passed
            if positives>1:return False
        check()
        return positives==1
    except (Budget,OSError,ValueError,TypeError,subprocess.SubprocessError):return False
