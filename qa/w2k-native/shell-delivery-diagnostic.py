"""QA-only finite shell delivery observation. Never used for acceptance.
No images, raw text, IDs, bytes, paths or errors leave this module.
"""
import os,re,stat,struct,time
from pathlib import Path
from PIL import Image

COMMAND="notify-send -p W2KQA; echo W2KEXIT$?"
STATUS="W2KEXIT"
PROMPT="mayos$ "
X,Y,CELL,HEIGHT,ROW,RIGHT=308,202,7,18,19,969
FRAME=(1920,1080)
SAMPLE_COUNT=24
SAMPLE_SECONDS=35
SAMPLE_INTERVAL=1.5
EARLY_SECONDS=3
BOTTOM=546
ROWS=(BOTTOM-Y-HEIGHT)//ROW+1
READ_LIMIT=16*1024*1024
ECHO=frozenset(("seen","not-seen","unavailable"))
COMPLETION=frozenset(("observed-by-3s","observed-after-3s","not-observed","unavailable"))
REPLY=frozenset(("positive-u32","unconfirmed-completed","unconfirmed","unavailable"))
EXIT=frozenset(("success","nonzero","unconfirmed","unavailable"))
UNKNOWN=("unavailable",)*4

def edge(v):
    return (3*v+1)//2

def atlas_elf(data):
    # Only the already-built reviewed native desktop's own symbol data.
    # Never execute it, never read/print an unrelated ELF section.
    if (type(data) is not bytes or not 64<=len(data)<=READ_LIMIT or data[:6]!=b'\x7fELF\x02\x01'):
        raise ValueError("noncanonical atlas carrier")
    off=struct.unpack_from("<Q",data,40)[0]
    esz,num,idx=struct.unpack_from("<HHH",data,58)
    if esz!=64 or not 1<=num<=512 or idx>=num or off+esz*num>len(data):
        raise ValueError("invalid ELF sections")
    secs=[struct.unpack_from("<IIQQQQIIQQ",data,off+j*esz) for j in range(num)]
    def section(i):
        if not 0<=i<num:raise ValueError("section out of bounds")
        h=secs[i];first,size=h[4],h[5]
        if h[1]==8 or first+size>len(data):raise ValueError("non-file section")
        return data[first:first+size]
    symbols=[(i,h) for i,h in enumerate(secs) if h[1]==2]
    if len(symbols)!=1:raise ValueError("no unique symbol table")
    j,h=symbols[0]
    if h[9]!=24 or h[5]%24:raise ValueError("noncanonical symbol table")
    st=section(h[6]);table=section(j);out={}
    for pos in range(0,len(table),24):
        n,kind,other,si,v,size=struct.unpack_from("<IBBHQQ",table,pos)
        if n>=len(st):raise ValueError("symbol name outside table")
        end=st.find(b"\0",n)
        if end<0:raise ValueError("unterminated symbol")
        name=st[n:end]
        if name not in (b"font_code",b"font_bits"):continue
        if name in out or not 0<si<num or not 0<size<=1600000:
            raise ValueError("ambiguous atlas")
        q=secs[si];start=v-q[3]
        body=section(si)
        if start<0 or start+size>len(body):raise ValueError("atlas outside section")
        out[name]=body[start:start+size]
    if set(out)!={b"font_code",b"font_bits"}:raise ValueError("missing atlas")
    a,b=out[b"font_code"],out[b"font_bits"]
    if len(a)%2 or not 95<=len(a)//2<=4096 or len(b)!=len(a)//2*320:
        raise ValueError("atlas dimensions")
    codes=struct.unpack("<"+"H"*(len(a)//2),a)
    if list(codes)!=sorted(set(codes)) or not set(range(32,127))<=set(codes):
        raise ValueError("atlas codepoint contract")
    return {chr(cp):b[i*320:(i+1)*320] for i,cp in enumerate(codes) if 32<=cp<127}

def read_atlas():
    # Public CI scratch source build, not guest files or user directories.
    repo=Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    src=repo/"source"/"build"/"linux"/"mayos-desktop-installed"
    if src.resolve(strict=True)!=src:
        raise ValueError("redirected atlas")
    fd=os.open(src,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_size>READ_LIMIT:
            raise ValueError("unsafe atlas")
        with os.fdopen(fd,"rb",closefd=False) as f:data=f.read(READ_LIMIT+1)
        if len(data)!=st.st_size or os.fstat(fd).st_mtime_ns!=st.st_mtime_ns:
            raise ValueError("atlas changed")
    finally:os.close(fd)
    return atlas_elf(data)

def glyph(bits):
    # Exact source gui.c app_glyph() bilinear alpha, native 8x20 -> 7x18.
    out=[];dx=(8<<8)//CELL;dy=(20<<8)//HEIGHT
    for j in range(HEIGHT):
        fy=max(0,j*dy+dy//2-128);sy,ry=divmod(fy,256);ny=min(sy+1,19)
        for i in range(CELL):
            fx=max(0,i*dx+dx//2-128);sx,rx=divmod(fx,256);nx=min(sx+1,7)
            top=bits[sy*16+sx]*(256-rx)+bits[sy*16+nx]*rx
            bottom=bits[ny*16+sx]*(256-rx)+bits[ny*16+nx]*rx
            alpha=(top*(256-ry)+bottom*ry+32768)>>16
            out.append((232*alpha)//255) # classic foreground e8e8e8 on black
    return bytes(out)

class Raster:
    def __init__(self,atlas):
        if set(atlas)!=set(map(chr,range(32,127))) or any(len(v)!=320 for v in atlas.values()):
            raise ValueError("invalid ASCII glyph atlas")
        self.glyphs={c:glyph(b) for c,b in atlas.items()}
        # No ambiguous required glyphs, including digits against other ASCII.
        for c in set(PROMPT+COMMAND+STATUS+"0123456789"):
            if any(c!=other and self.glyphs[c]==p for other,p in self.glyphs.items()):
                raise ValueError("ambiguous required cell")
        if any(self.glyphs[" "]):raise ValueError("nonblank space")
    def cell(self,c,x,y):
        xmap=[i for i in range(CELL) for _ in range(edge(x+i+1)-edge(x+i))]
        ymap=[j for j in range(HEIGHT) for _ in range(edge(y+j+1)-edge(y+j))]
        native=self.glyphs[c]
        return bytes(native[j*CELL+i] for j in ymap for i in xmap)
    @staticmethod
    def gray_cell(im,x,y):
        # Exact RGB channel equality for the positively verified black shell.
        q=im.crop((edge(x),edge(y),edge(x+CELL),edge(y+HEIGHT)))
        r,g,b=q.split()
        rr,gg,bb=r.tobytes(),g.tobytes(),b.tobytes()
        return rr if rr==gg==bb else None
    def exact(self,im,n,value,caret=False):
        y=Y+n*ROW
        for k,c in enumerate(value):
            x=X+k*CELL
            if self.gray_cell(im,x,y)!=self.cell(c,x,y):return False
        end=X+len(value)*CELL
        rest=im.crop((edge(end),edge(y),edge(RIGHT),edge(y+HEIGHT)))
        if rest.getbbox() is None:return True
        # Only source-visible caret for the returned prompt, exact RGB and
        # geometry (6 x 14 native pixels) on otherwise black row tail.
        if not caret:return False
        box=(0,edge(y+2)-edge(y),edge(end+6)-edge(end),edge(y+16)-edge(y))
        return rest.getbbox()==box and rest.crop(box).getextrema()==((255,255),)*3
    def prefix(self,im,n,value):
        y=Y+n*ROW
        return all(self.gray_cell(im,X+k*CELL,y)==self.cell(c,X+k*CELL,y)
                   for k,c in enumerate(value))
    def decimal(self,im,n,prefix,limit,max_digits,zero=False):
        # Parse strictly canonical standalone decimal after the fixed prefix,
        # without retaining or printing any return value or notification ID.
        if not self.prefix(im,n,prefix):return None
        y=Y+n*ROW;digits=[]
        for j in range(max_digits+1):
            x=X+(len(prefix)+j)*CELL;v=self.gray_cell(im,x,y)
            if v is None:return None
            if v==self.cell(" ",x,y):break
            hit=[c for c in "0123456789" if v==self.cell(c,x,y)]
            if len(hit)!=1:return None
            digits.append(hit[0])
        if not 1<=len(digits)<=max_digits:return None
        if digits[0]=="0" and (len(digits)>1 or not zero):return None
        value=int("".join(digits))
        if value>limit:return None
        tail=im.crop((edge(X+(len(prefix)+len(digits))*CELL),edge(y),edge(RIGHT),edge(y+HEIGHT)))
        return value if tail.getbbox() is None else None
    def classify(self,im):
        # Return only finite private component states; unknown is not failure.
        # An exit observation requires one exact current echo, one exact status
        # row and the immediately following full prompt in this SAME frame.
        if not isinstance(im,Image.Image) or im.mode!="RGB" or im.size!=FRAME:return UNKNOWN
        echo=self.exact(im,0,PROMPT+COMMAND)
        if not echo:return ("not-seen","not-observed","unconfirmed","unconfirmed")
        incomplete=("seen","not-observed","unconfirmed","unconfirmed")
        gaps=any(im.crop((edge(X),edge(Y+i*ROW+HEIGHT),edge(RIGHT),edge(Y+(i+1)*ROW))).getbbox()
                 for i in range(ROWS-1))
        if gaps:return incomplete
        # Detect every status-prefix row first, so duplicate/ambiguous
        # status-looking lines (including a truncated last row) cannot pass.
        candidates=[i for i in range(1,ROWS) if self.prefix(im,i,STATUS)]
        if len(candidates)!=1:return incomplete
        n=candidates[0]
        if n+1>=ROWS:return incomplete
        status=self.decimal(im,n,STATUS,255,3,True)
        if status is None or not self.exact(im,n+1,PROMPT,caret=True):return incomplete
        # A previous prompt (even one followed by input) disqualifies the
        # transcript. Other intervening output may be an error and is not read.
        if any(self.prefix(im,i,PROMPT) for i in range(1,n)):return incomplete
        extra=im.crop((edge(X),edge(Y+(n+1)*ROW+HEIGHT),edge(RIGHT),edge(BOTTOM))).getbbox()
        if extra is not None:return incomplete
        # Strong D-Bus reply evidence is only the exact four-row success
        # grammar: first current echo, second positive uint32, third status0,
        # fourth complete returned prompt; never infer success from exit alone.
        reply="positive-u32" if (status==0 and n==2 and
            self.decimal(im,1,"",4294967295,10) is not None) else "unconfirmed-completed"
        return ("seen","completed",reply,"success" if status==0 else "nonzero")

def observe(q,frame,shot,owned_shell):
    # One fixed observation interval over existing private scanouts. Do not
    # interrupt an existing QMP request or alter global VM behavior; a late
    # response is discarded. 35s is the valid-evidence window, not a promise
    # the existing QMP transport cannot block while one request is in flight.
    result=UNKNOWN
    begin=time.monotonic();deadline=begin+SAMPLE_SECONDS
    try:
        raster=Raster(read_atlas())
        next_start=begin
        for _ in range(SAMPLE_COUNT):
            now=time.monotonic()
            if now>=deadline:break
            wait=max(0,next_start-now)
            if now+wait>=deadline:break
            if wait:time.sleep(wait)
            start=time.monotonic()
            if start>=deadline:break
            next_start=start+SAMPLE_INTERVAL
            try:im=shot(q,frame)
            except Exception:continue
            if time.monotonic()>=deadline:break
            if not owned_shell(im):continue
            candidate=raster.classify(im)
            done=time.monotonic()
            if done>=deadline:break
            if candidate==UNKNOWN:continue
            if candidate[1]=="completed":
                result=(candidate[0],"observed-by-3s" if done-begin<=EARLY_SECONDS
                        else "observed-after-3s",candidate[2],candidate[3])
                break
            # For incomplete observations only latch the fact that the exact
            # echo was seen in one valid frame. Never combine ID/status/prompt.
            result=("seen" if result[0]=="seen" or candidate[0]=="seen" else "not-seen",
                    "not-observed","unconfirmed","unconfirmed")
    except Exception:pass
    evidence=tuple(x if x in allowed else "unavailable"
                   for x,allowed in zip(result,(ECHO,COMPLETION,REPLY,EXIT)))
    print("QA shell delivery finite diagnostic (not acceptance): echo="+evidence[0]+
          " completion="+evidence[1]+" reply="+evidence[2]+" exit="+evidence[3],flush=True)
