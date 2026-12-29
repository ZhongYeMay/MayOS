#!/usr/bin/env python3
"""Bake Deskwork pixel art to C/PNG or a relocatable hicolor staging root.
Each invocation writes only its selected output; never installs on the host.
"""
import argparse,ast,hashlib,json,os,re,struct,tempfile
from pathlib import Path
from PIL import Image,ImageDraw
from art import build, NAMES,EXTRA,INSTALLER
NEAREST=Image.Resampling.NEAREST
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def raster(key,size=32):
 im=build(key).im.resize((size,size),NEAREST)
 # Small-size redraw: high-value interior detail must not disappear when shrunk.
 if size==16:
  d=ImageDraw.Draw(im)
  if key=='TERMINAL':d.line([(3,5),(5,7),(3,9)],fill='#b5db8a');d.line([(6,9),(9,9)],fill='#d9f5f1')
  elif key in ('CLOCK','RESTORE_POINT'):d.line([(7,5),(7,8),(10,6)],fill='#222a36')
  elif key=='DOCUMENT':d.line([(4,6),(10,6)],fill='#2c68a0');d.line([(4,8),(10,8)],fill='#8b929a')
  elif key=='PDF':d.line([(4,10),(10,10)],fill='#ffffff')
  elif key=='NOTIFICATIONS':d.point((7,14),fill='#745237')
  elif key=='CALCULATOR':d.line([(5,4),(10,4)],fill='#296254')
  elif key in ('BACKUP','RESTORE','DEVICE','SCREENSHOT'):pass
 return im
def mask(k):
 if k not in ('CLOSE','MAXIMIZE','MINIMIZE','RESTORE','RELOAD','BACK','FORWARD','COMPLETE','SEARCH','WIFI','OFFLINE','POWER','NOTIFICATIONS'):
  im=raster(k,48);raw=im.tobytes()
  # Retain outlines/internal key shapes. A silhouette alone turns document,
  # archive, and terminal into nearly identical high-contrast rectangles.
  return Image.frombytes('L',im.size,bytes(a if (r*30+g*59+b*11)<14500 else 0
       for r,g,b,a in struct.iter_unpack('4B',raw)))
 a=Image.new('L',(32,32));d=ImageDraw.Draw(a)
 if k=='CLOSE':d.line([(8,8),(24,24)],fill=255,width=3);d.line([(24,8),(8,24)],fill=255,width=3)
 elif k=='MINIMIZE':d.rectangle((6,21,24,24),fill=255)
 elif k=='MAXIMIZE':d.rectangle((6,6,25,24),outline=255,width=2);d.rectangle((6,7,25,10),fill=255)
 elif k=='RESTORE':d.rectangle((11,5,26,20),outline=255,width=2);d.rectangle((11,6,26,9),fill=255);d.rectangle((6,12,21,26),fill=0,outline=255,width=2);d.rectangle((6,13,21,16),fill=255)
 elif k=='RELOAD':d.arc((5,4,26,25),54,333,fill=255,width=3);d.polygon([(18,12),(27,12),(27,3)],fill=255)
 elif k in ('BACK','FORWARD'):
  xy=[(3,15),(14,5),(14,12),(27,12),(27,19),(14,19),(14,26)]
  if k=='FORWARD':xy=[(31-x,y) for x,y in xy]
  d.polygon(xy,fill=255)
 elif k=='COMPLETE':d.line([(4,15),(12,23),(27,6)],fill=255,width=4)
 elif k=='SEARCH':d.ellipse((3,3,21,21),outline=255,width=3);d.line([(18,18),(28,28)],fill=255,width=4)
 elif k in ('WIFI','OFFLINE'):
  for i in range(4):d.rectangle((3+i*6,22-5*i,6+i*6,26),fill=255)
  if k=='OFFLINE':d.line([(2,4),(27,27)],fill=0,width=5);d.line([(2,4),(27,27)],fill=255,width=2)
 elif k=='POWER':d.arc((5,5,26,27),303,236,fill=255,width=3);d.line([(15,2),(15,16)],fill=255,width=3)
 else:a=build(k).im.getchannel('A')
 return a.resize((48,48),NEAREST)
def ar(im):
 return [(a<<24)|(r<<16)|(g<<8)|b for r,g,b,a in struct.iter_unpack('4B',im.tobytes())]
def emit_table(f,stype,var,keys,data,cols):
 f.write(f'static const {stype} {var} = {{\n')
 for k in keys:
  seq=data(k);f.write(' { /* '+k+' */\n')
  for i in range(0,len(seq),cols):
   f.write('  '+','.join('0x%08xu'%n if stype=='uint32_t' and n else str(n) for n in seq[i:i+cols])+',\n')
  f.write(' },\n')
 f.write('};\n')
def source_names():
 p=Path(__file__).resolve().parents[1]/'linux_icons.py'
 if not p.exists():return None
 mod=ast.parse(p.read_text())
 def assign(name):return next(n.value for n in mod.body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)==name)
 base=ast.literal_eval(assign('NAMES').func.value).split()
 app=list(ast.literal_eval(assign('GENERATED')))
 return base+app
def collect_header(f):
 found=source_names()
 if found is not None and found!=NAMES:raise ValueError('Primary enum drift: compare assets/linux_icons.py and update mapping')
 f.write('/* Generated from original MayOS pixel construction; palette is unpremultiplied AARRGGBB. */\n#pragma once\n#include <stdint.h>\n#include "linux_icons.h"\n')
 f.write('_Static_assert(LINUX_ICON_SIZE == 48 && LINUX_ICON_COUNT == %d,"classic atlas count/size mismatch");\n'%len(NAMES))
 for idx,k in enumerate(NAMES):f.write('_Static_assert(LINUX_ICON_%s == %d, "classic enum drift: %s");\n'%(k,idx,k))
 f.write('enum {\n'+''.join(f' CLASSIC_EXTRA_{k},\n' for k in EXTRA)+' CLASSIC_EXTRA_COUNT\n};\n')
 emit_table(f,'uint32_t','linux_classic_icon_rgba[LINUX_ICON_COUNT][48*48]',NAMES,lambda k:ar(raster(k,48)),16)
 emit_table(f,'uint32_t','linux_classic_extra_rgba[CLASSIC_EXTRA_COUNT][48*48]',EXTRA,lambda k:ar(raster(k,48)),16)
 emit_table(f,'unsigned char','linux_classic_icon_alpha[LINUX_ICON_COUNT][48*48]',NAMES,lambda k:mask(k).tobytes(),32)
def installer_header(f,src):
 # Pull only the audited pure renderer text, not executable Python.
 mod=ast.parse(src.read_text());draw=next(ast.literal_eval(n.value) for n in mod.body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)=='DRAW')
 ids={**INSTALLER,'warning':'WARNING'}
 f.write('/* Original MayOS Classic pixel art, original native installer paint ABI. */\n#pragma once\nenum {\n'+''.join(f' INSTALL_ICON_{k.upper()},\n' for k in ids)+' INSTALL_ICON_COUNT, INSTALL_ICON_SIZE = 128\n};\n')
 emit_table(f,'unsigned char','installer_rgba[INSTALL_ICON_COUNT][128*128*4]',list(ids),lambda k:raster(ids[k],128).tobytes(),96);f.write(draw)
def atomic_header(p,fn):
 p.parent.mkdir(exist_ok=True,parents=True);fd,tmp=tempfile.mkstemp(prefix='.'+p.name+'.',dir=p.parent)
 try:
  with os.fdopen(fd,'w',encoding='ascii',newline='\n') as fo:fn(fo)
  os.chmod(tmp,0o644);os.replace(tmp,p)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
# Identity-scoped names only. Do not override provider or system-wide generic names.
FDO={'Archive':'ARCHIVE','Backup':'BACKUP','Clock':'CLOCK','Devices':'DEVICE','Files':'FOLDER','NotificationCenter':'NOTIFICATIONS','PDF':'PDF','Paint':'PAINT','Photos':'PHOTOS','Player':'PLAYER','Portable':'PACKAGE','Power':'POWER','FeaturePatch':'UPDATES','ThemeImport':'WALLPAPER'}
def fdostage(out):
 for size in [16,24,32,48,128]:
  dr=out/'usr/share/icons/hicolor'/f'{size}x{size}'/'apps';dr.mkdir(exist_ok=True,parents=True)
  for name,k in FDO.items():raster(k,size).save(dr/f'org.mayos.{name}.png')
def export(out):
 out.mkdir(exist_ok=True,parents=True);rows=[];files={}
 def write_img(im,p):
  path=out/p;path.parent.mkdir(exist_ok=True,parents=True);im.save(path,optimize=True);files[p]=digest(path)
 for i,k in enumerate(NAMES+EXTRA):
  row={'id':k,'usage':'runtime' if k in NAMES else 'extension','index':i if k in NAMES else i-len(NAMES),'files':{}}
  for size in (16,24,32,48):
   key=f'icons/{size}/{k.lower()}.png';write_img(raster(k,size),key);row['files'][str(size)]=key
  rows.append(row)
 # 8x5 historical atlas layout retains both originally empty cells.
 for ids,name,mode,rows_n in [(NAMES[:38],'legacy-layout-color','RGBA',5),(NAMES[:38],'legacy-layout-alpha','L',5),(NAMES,'all-primary','RGBA',6),(EXTRA,'extra','RGBA',3)]:
  grid=Image.new(mode,(384,rows_n*48))
  for j,key in enumerate(ids):grid.paste(raster(key,48) if mode=='RGBA' else mask(key),(j%8*48,j//8*48))
  write_img(grid,f'atlas/{name}.png')
 for k,idn in {**INSTALLER,'warning':'WARNING'}.items():write_img(raster(idn,128),f'installer/{k}.png')
 for k in NAMES:write_img(mask(k),f'alpha/{k.lower()}.png')
 fdostage(out/'freedesktop')
 for p in sorted((out/'freedesktop').rglob('*.png')):files[p.relative_to(out).as_posix()]=digest(p)
 info={'schema':1,'title':'MayOS Classic / Deskwork','style':'original code-drawn native pixel assets, no third-party art','sizes':[16,24,32,48],'primary_count':len(NAMES),'extension_count':len(EXTRA),'base_pixels':32,'primary':rows[:len(NAMES)],'extensions':rows[len(NAMES):],'installer':{**INSTALLER,'warning':'WARNING'},'desktop_file_icon_keys':{f'org.mayos.{x}':k for x,k in FDO.items()},'fallbacks':{'FIREFOX':'generic MayOS web launcher; do not use Firefox branding or replace the actual application/hicolor provider icon'},'file_sha256':files}
 (out/'manifest.json').write_text(json.dumps(info,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
def main():
 p=argparse.ArgumentParser();p.add_argument('mode',choices=['header','installer-header','export','stage']);p.add_argument('out',type=Path);p.add_argument('--installer-script',type=Path);a=p.parse_args()
 if a.mode=='header':atomic_header(a.out,collect_header)
 elif a.mode=='installer-header':
  script=a.installer_script or Path(__file__).resolve().parents[2]/'scripts/installer_icons.py';atomic_header(a.out,lambda f:installer_header(f,script))
 elif a.mode=='export':export(a.out)
 else:fdostage(a.out)
if __name__=='__main__':main()
