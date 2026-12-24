#!/usr/bin/env python3
"""Pack user-chosen immutable 4K MayOS wordmark for the existing 720p canvas."""
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from PIL import Image
root=Path(__file__).resolve().parents[1]
asset=root/"assets/themes/mayos-factory-4k.png"
expected="149f9189cedb3ab8464f9121e5d9db65b2f21885b73f4d9e947ddd5e77ea119d"
assert sha256(asset.read_bytes()).hexdigest()==expected, "not the approved factory artwork"
with Image.open(asset) as img:
    assert img.size==(3840,2160) and img.mode=="RGB" and img.format=="PNG"
    r,g,b=img.split()
    assert r.tobytes()==g.tobytes()==b.tobytes()
    canvas=r.resize((1280,720),Image.Resampling.BOX).tobytes()
assert len(canvas)==1280*720 and min(canvas)==0 and max(canvas)==255
blob=bytearray()
for k,g in groupby(canvas):
    x=sum(1 for _ in g)
    while x:
        n=min(x,65536);blob.extend((k,(n-1)&255,(n-1)>>8));x-=n
assert len(blob)%3==0 and len(blob)<80*1024
test=bytes(k for i in range(0,len(blob),3) for k in [blob[i]]*(1+blob[i+1]+256*blob[i+2]))
assert test==canvas
target=root/"build/factory_wallpaper.h"
target.parent.mkdir(exist_ok=True)
target.write_text("/* Exact user-approved source SHA256 "+expected+", 3840×2160. */\n"
    "static const u8 mayos_factory_runs[] = {\n"+
    "".join("    "+",".join(map(str,blob[i:i+24]))+",\n" for i in range(0,len(blob),24))+
    "};\n")
print("factory source",expected,"pixels",len(canvas),"RLE bytes",len(blob),"canvas SHA256",sha256(canvas).hexdigest())
