"""MayOS Classic / Deskwork. Original pixel constructions, integer coordinates."""
from PIL import Image,ImageDraw
from pathlib import Path
import math
NAMES='APPS FOLDER SETTINGS TERMINAL EDITOR EXPLORER FIREFOX TASKS TRASH GAMES DOCUMENT DRIVE SEARCH FAVORITES DESKTOP DISPLAY SOUND NETWORK APPEARANCE UPDATES ABOUT LANGUAGE WIFI OFFLINE NOTIFICATIONS POWER MINIMIZE MAXIMIZE RESTORE CLOSE START TARGET_DISK LICENSE PROFILE BACK FORWARD RELOAD COMPLETE CALCULATOR PHOTOS SCREENSHOT ARCHIVE PDF CLOCK PAINT PLAYER'.split()
EXTRA='DEVICE PACKAGE BACKUP MONITOR WARNING REGION KEYBOARD ACCOUNT PRIVACY WALLPAPER COMPUTER LOCK HELP PRINT HOME CD USB MOUSE RESTORE_POINT BLUETOOTH INSTALLER MAIL'.split()
INSTALLER=dict(region='REGION',keyboard='KEYBOARD',display='DISPLAY',disk='DRIVE',network='NETWORK',account='ACCOUNT',privacy='PRIVACY',appearance='APPEARANCE')
P=dict(ink='#222a36', charcoal='#3f4854', metal='#8b929a', mid='#b6bbbe',silver='#d6d7ce',off='#f0ede0',white='#ffffff',black='#101921',navy='#153e66',blue='#2c68a0',sky='#589bc7',ice='#9fdaeb',foam='#d9f5f1',teal='#2a7379',pine='#296254',green='#408263',leaf='#76b47b',mint='#b5db8a',gold='#e3a743',sand='#f2c767',cream='#ffe6a1',ochre='#aa7336',brown='#745237',red='#ad4d47',brick='#793f40',rose='#e98768',peach='#ffc39d',purple='#695575',lilac='#b49cc5')
def c(k):return P.get(k,k)
def canvas():return Image.new('RGBA',(32,32),(0,0,0,0))
class A:
 def __init__(self): self.im=canvas(); self.d=ImageDraw.Draw(self.im)
 def poly(self,xy,f,ol='ink'):
  self.d.polygon(xy,fill=c(f),outline=c(ol) if ol else None)
 def rec(self,box,f,ol=None): self.d.rectangle(box,fill=c(f),outline=c(ol) if ol else None)
 def line(self,xy,f,w=1):self.d.line(xy,fill=c(f),width=w)
 def dot(self,x,y,f):self.d.point((x,y),fill=c(f))
 def ell(self,b,f,ol='ink'):self.d.ellipse(b,fill=c(f),outline=c(ol) if ol else None)
 def arc(self,b,s,e,f,w=1):self.d.arc(b,s,e,fill=c(f),width=w)
 def panel(self,b,fill='silver',hi='white',lo='metal'):
  x,y,X,Y=b;self.rec(b,fill,'ink');self.line([(x+1,Y-1),(x+1,y+1),(X-1,y+1)],hi);self.line([(X-1,y+2),(X-1,Y-1),(x+2,Y-1)],lo)
 def pst(self,img,x,y,w,h=None):
  if isinstance(img,A):img=img.im
  self.im.alpha_composite(img.resize((w,h or w),Image.Resampling.NEAREST),(x,y))
def window(x=2,y=4,X=29,Y=26):
 a=A();a.panel((x,y,X,Y));a.rec((x+2,y+2,X-2,y+6),'navy');a.line([(x+3,y+2),(X-4,y+2)],'blue');a.dot(x+3,y+4,'ice');a.rec((X-5,y+3,X-3,y+5),'silver');a.rec((x+3,y+8,X-3,Y-3),'off','metal');return a
def folder(opened=True):
 a=A();a.poly([(2,9),(5,6),(12,6),(15,9),(25,9),(27,11),(27,26),(3,26)],'ochre')
 a.line([(3,10),(6,7),(11,7),(14,10),(25,10)],'cream');a.rec((4,11,25,23),'sand');a.line([(5,12),(23,12)],'cream')
 if opened:
  a.poly([(5,26),(7,13),(10,11),(29,11),(30,13),(27,26)],'sand');a.line([(6,24),(8,14),(10,12),(28,12)],'cream');a.line([(7,25),(26,25),(29,14)],'ochre');a.line([(10,15),(24,15)],'gold')
 else:
  a.poly([(3,12),(13,12),(15,10),(26,10),(28,12),(28,25),(26,27),(3,26)],'gold');a.line([(4,13),(13,13),(16,11),(26,11)],'cream');a.rec((6,15,17,18),'cream');a.line([(8,16),(15,16)],'ochre');a.line([(4,25),(26,25),(27,13)],'ochre')
 return a
def paper():
 a=A();a.poly([(6,2),(21,2),(27,8),(27,28),(25,30),(6,30),(4,28),(4,4)],'off');a.line([(6,3),(20,3)],'white');a.line([(5,5),(5,27),(7,29),(24,29)],'silver');a.poly([(21,3),(26,8),(21,8)],'mid','metal');a.line([(8,11),(22,11)],'sky');a.line([(8,14),(22,14)],'metal');a.line([(8,17),(19,17)],'metal');a.line([(8,20),(22,20)],'metal');a.line([(8,23),(18,23)],'metal');return a
def display():
 a=A();a.poly([(3,5),(6,2),(24,2),(29,6),(29,21),(25,25),(14,25),(14,26),(22,26),(25,28),(24,30),(7,30),(5,28),(9,26),(12,26),(12,24),(3,23)],'mid')
 a.poly([(4,5),(7,3),(23,3),(26,5)],'off',None);a.poly([(25,6),(28,5),(28,20),(25,23)],'metal',None)
 a.panel((2,5,25,24));a.rec((5,8,22,20),'charcoal','metal');a.rec((6,9,21,19),'blue','navy');a.poly([(7,10),(20,10),(18,12),(7,16)],'sky',None);a.line([(7,10),(13,10)],'ice');a.line([(18,22),(20,22)],'charcoal');a.dot(22,22,'green');a.line([(8,28),(22,28)],'off');return a
def drive():
 a=A();a.poly([(2,19),(7,8),(22,5),(29,10),(30,22),(26,27),(5,28),(2,26)],'mid')
 a.poly([(3,19),(8,9),(22,6),(28,10),(24,19)],'silver');a.line([(5,18),(9,10),(22,7),(26,10)],'white')
 a.poly([(25,19),(29,11),(29,22),(25,26)],'metal');a.poly([(3,20),(24,20),(24,26),(5,27),(3,25)],'metal');a.line([(5,21),(22,21)],'off');a.rec((6,23,17,24),'charcoal');a.dot(21,24,'mint');a.rec((13,10,20,14),'off');a.line([(14,11),(18,11)],'metal');return a
def console():
 a=A();a.panel((1,4,30,27));a.rec((3,6,28,23),'black','charcoal');a.line([(4,7),(26,7)],'pine');a.line([(6,10),(9,13),(6,16)],'mint',2);a.line([(12,16),(18,16)],'foam',2);a.dot(26,25,'green');return a
def note():
 a=A();a.poly([(6,3),(24,3),(26,5),(26,26),(23,29),(4,29),(3,27),(3,6)],'brown');a.panel((5,5,24,27),'cream','off','gold')
 for y in (12,15,18,21,24):a.line([(8,y),(21,y)],'ochre')
 for x in (8,13,18,23):a.rec((x,2,x+1,7),'charcoal');a.dot(x,2,'metal')
 pencil(a,0,0);return a
def pencil(a,ox,oy):
 def p(xy,f,ol='ink'):a.poly([(x+ox,y+oy) for x,y in xy],f,ol)
 p([(12,23),(24,8),(27,7),(30,10),(29,13),(16,26),(11,28)],'gold');p([(24,9),(26,7),(30,10),(28,13)],'rose');p([(12,23),(16,26),(11,28)],'cream');a.line([(11+ox,28+oy),(12+ox,26+oy)],'ink');a.line([(15+ox,22+oy),(25+ox,11+oy)],'cream')
def gear():
 a=A();q=[]
 for i in range(8):
  for da,r in [(-.49,10),(-.30,13),(.29,13),(.48,10)]:
   t=(i+da)*math.pi/4;q.append((round(15.5+r*math.cos(t)),round(15.5+r*math.sin(t))))
 a.poly([(x+1,y+2) for x,y in q],'metal')
 a.poly(q,'mid');a.arc((6,6,25,25),165,300,'white',2);a.arc((6,6,25,25),-60,105,'metal',2);a.ell((9,9,22,22),'silver','metal');a.ell((12,12,19,19),'navy','ink');a.arc((12,12,19,19),15,155,'white');a.dot(6,8,'white');return a
def globe():
 a=A();a.ell((3,3,28,28),'blue');a.ell((5,4,25,25),'sky',None)
 for x in (8,13,18):a.arc((x,4,31-x//2,26),85,275,'blue')
 a.arc((5,7,27,19),12,165,'ice');a.arc((4,14,27,22),5,173,'blue')
 a.poly([(7,8),(10,6),(15,5),(15,7),(14,8),(15,10),(12,12),(10,12),(9,15),(6,13)],'green',None);a.line([(7,9),(11,7),(14,7)],'mint')
 a.poly([(14,15),(16,14),(20,16),(21,18),(19,21),(17,24),(15,22)],'green',None);a.poly([(21,8),(25,9),(26,12),(23,14),(21,13),(19,11)],'leaf',None);a.arc((3,3,28,28),170,270,'foam');a.arc((3,3,28,28),5,95,'navy',2);return a
def cpu():
 a=A()
 for t in (8,12,16,20,24):
  a.line([(t,3),(t,8)],'charcoal',2);a.line([(t,24),(t,29)],'charcoal',2);a.line([(3,t),(8,t)],'charcoal',2);a.line([(24,t),(29,t)],'charcoal',2)
  for x,y in [(t,3),(t,28),(3,t),(28,t)]:a.dot(x,y,'silver')
 a.panel((6,6,25,25),'pine','leaf','charcoal');a.panel((10,10,21,21),'charcoal','metal','ink');a.line([(12,14),(15,14)],'silver');a.dot(8,8,'cream');return a
def carton():
 a=A();a.poly([(3,10),(15,4),(29,10),(29,24),(17,30),(3,24)],'ochre');a.poly([(3,10),(15,4),(29,10),(17,17)],'sand');a.poly([(4,12),(16,17),(16,28),(4,23)],'gold',None);a.poly([(18,17),(28,12),(28,23),(18,28)],'ochre',None);a.poly([(8,8),(12,6),(24,12),(21,14)],'cream',None);a.poly([(21,14),(24,12),(24,17),(21,19)],'sand',None);a.line([(4,11),(16,16)],'cream');a.rec((6,18,11,21),'off');a.line([(7,19),(9,19)],'brown');return a
def magnifier():
 a=A();a.poly([(17,18),(19,17),(28,25),(29,27),(26,30),(24,29),(16,20)],'ochre');a.line([(20,21),(26,27)],'sand',2);a.ell((3,2,23,22),'metal');a.ell((5,4,21,20),'ice','white');a.ell((7,6,19,18),'sky','navy');a.poly([(8,10),(11,7),(17,7),(9,15)],'foam',None);a.arc((4,3,22,21),170,285,'white');return a
def bookshield():
 a=A();a.poly([(15,2),(20,6),(27,7),(26,18),(22,25),(15,30),(8,25),(5,20),(4,7),(11,6)],'blue')
 a.poly([(6,9),(11,8),(15,5),(15,27),(9,22)],'sky',None);a.line([(7,10),(11,9),(14,7)],'ice');a.line([(24,11),(23,18),(20,23),(16,26)],'navy');a.line([(10,16),(14,20),(21,11)],'white',2);return a
def arrow(a,dir,x=0,y=0,color='green'):
 coords=[(4,16),(15,6),(15,12),(26,12),(27,13),(27,19),(15,19),(15,25)]
 if dir=='right':coords=[(31-X,Y) for X,Y in coords]
 a.poly([(X+x,Y+y) for X,Y in coords],color);pts=[(6,16),(14,9),(14,13),(25,13)]
 if dir=='right':pts=[(31-X,Y) for X,Y in pts]
 a.line([(X+x,Y+y) for X,Y in pts],'mint')
def cycle():
 a=A();a.arc((5,5,26,26),188,323,'ink',6);a.arc((6,6,25,25),188,324,'green',4);a.poly([(19,13),(28,12),(27,4)],'green');a.line([(8,11),(11,8),(15,7)],'mint');a.arc((5,5,26,26),8,150,'ink',6);a.arc((6,6,25,25),8,150,'sky',4);a.poly([(4,27),(5,18),(13,21)],'sky');a.line([(17,24),(20,23),(23,20)],'ice');return a
def wire():
 a=A();a.line([(2,24),(8,24),(8,27),(23,27),(23,22)],'charcoal',2);a.pst(display(),0,0,20);a.pst(display(),13,11,19);return a
def landscape():
 a=A();a.panel((2,5,29,26),'off','white','metal');a.rec((5,8,26,23),'sky','navy');a.ell((19,10,23,14),'cream',None);a.poly([(6,20),(12,13),(17,19),(20,16),(25,19),(25,22),(6,22)],'pine',None);a.poly([(7,21),(13,16),(17,20),(20,18),(25,21),(25,22),(7,22)],'leaf',None);return a
def clock():
 a=A();a.ell((3,3,29,29),'metal');a.ell((2,2,28,28),'silver');a.ell((5,5,25,25),'off','charcoal');a.arc((3,3,27,27),175,285,'white',2);a.arc((3,3,27,27),0,110,'metal');a.line([(15,7),(15,9)],'metal');a.line([(8,15),(10,15)],'metal');a.line([(22,15),(23,15)],'metal');a.line([(15,22),(15,23)],'metal');a.line([(15,15),(15,10)],'ink',2);a.line([(15,15),(20,12)],'blue',2);a.dot(15,15,'red');return a
def palette():
 a=A();a.poly([(3,14),(7,7),(13,4),(22,4),(27,8),(28,12),(25,15),(21,15),(19,18),(20,22),(23,23),(23,26),(19,28),(12,27),(5,23),(2,19)],'ochre');a.poly([(3,14),(7,8),(13,5),(21,5),(26,8),(27,11),(24,13),(20,14),(17,17),(17,22),(21,25),(18,26),(12,25),(6,22),(3,18)],'sand',None)
 for x,y,k in [(8,15,'red'),(12,10,'blue'),(19,9,'green'),(10,21,'purple')]:a.ell((x-2,y-2,x+2,y+2),k,'brown');a.dot(x-1,y-1,'off')
 a.ell((17,19,20,22),'brown',None);return a
def brush(a):
 a.poly([(12,25),(16,18),(27,5),(29,4),(30,6),(29,8),(18,21),(15,27),(9,29)],'brown');a.poly([(9,29),(12,23),(15,20),(18,22),(15,27)],'blue');a.line([(18,18),(28,6)],'sand');a.line([(11,27),(14,24)],'ice')
def warning():
 a=A();a.poly([(14,3),(17,3),(30,26),(29,28),(2,28),(1,26)],'gold');a.line([(3,25),(15,5),(17,7)],'cream',2);a.line([(4,26),(28,26)],'ochre');a.rec((14,11,16,19),'ink');a.rec((14,22,16,24),'ink');return a
def avatar():
 a=A();a.poly([(3,27),(4,22),(8,18),(13,17),(19,17),(25,20),(28,24),(28,28),(24,30),(7,30)],'blue');a.line([(5,24),(8,21),(12,20)],'ice');a.poly([(11,18),(16,22),(20,18),(18,17),(13,17)],'off','navy');a.ell((9,3,22,18),'peach')
 a.poly([(10,11),(9,7),(12,3),(18,3),(21,5),(22,9),(19,9),(17,7),(12,10)],'brown');a.line([(12,5),(16,4)],'gold');a.line([(20,12),(19,15),(16,16)],'rose');return a
def keyboard():
 a=A();a.poly([(2,11),(24,7),(27,8),(30,19),(29,22),(6,26),(2,23),(1,13)],'mid');a.poly([(2,12),(25,8),(28,18),(5,22)],'silver');a.line([(3,12),(24,9)],'white')
 for r in range(3):
  for n in range(7):
   x=4+n*3+r//2;y=13+r*2-n//2
   if r<2 or n in (0,6):a.line([(x,y),(x+1,y)],'charcoal')
 a.line([(9,18),(19,16)],'charcoal',2);a.line([(7,23),(29,19)],'metal');return a
def flopp():
 a=A();a.poly([(4,3),(24,3),(28,7),(28,28),(26,30),(4,30),(2,28),(2,5)],'blue');a.line([(3,27),(3,5),(5,4),(22,4)],'sky');a.panel((8,3,23,14),'mid','off','metal');a.rec((17,5,21,12),'charcoal');a.panel((7,18,24,28),'off','white','metal');a.rec((9,19,22,21),'red');a.line([(10,24),(21,24)],'metal');a.dot(5,26,'navy');return a
def disc():
 a=A();a.ell((2,2,29,29),'silver');a.arc((4,4,27,27),85,195,'ice',4);a.arc((4,4,27,27),270,350,'lilac',4);a.arc((6,6,25,25),80,155,'white',2);a.arc((4,4,27,27),3,55,'cream',2)
 a.ell((12,12,19,19),'metal');a.ell((14,14,17,17),'charcoal','off');return a
def printer():
 a=A();a.panel((8,2,24,17),'off');a.line([(11,6),(21,6)],'metal');a.line([(11,9),(19,9)],'metal');a.panel((2,11,29,24),'mid');a.panel((6,12,25,16),'charcoal','metal','ink');a.dot(26,18,'green');a.poly([(8,20),(24,20),(24,26),(21,30),(5,30),(8,26)],'off');a.line([(10,24),(20,24)],'sky');a.line([(9,27),(17,27)],'metal');return a
def frameMonitor(tasks=False):
 a=window()
 if tasks:
  for n,h in enumerate([5,8,12,9,15]):x=6+n*4;a.rec((x,22-h//2,x+2,22),['teal','blue','leaf','ochre','blue'][n]);a.dot(x,22-h//2,'ice')
  a.line([(5,22),(25,22)],'metal')
 else:
  a.rec((5,13,25,22),'black');a.line([(6,19),(10,19),(12,16),(14,20),(17,14),(19,20),(21,18),(24,18)],'mint')
 return a
def calc():
 a=A();a.panel((5,2,26,29),'mid');a.rec((8,5,23,11),'mint','charcoal');a.line([(17,7),(20,7),(20,9),(17,9)],'pine')
 for j in range(3):
  for i in range(3):
   x=8+i*5;y=14+j*4;a.rec((x,y,x+3,y+2),'off' if i<2 else 'sky','metal' if i<2 else 'navy');a.dot(x,y,'white' if i<2 else 'ice')
 a.line([(8,27),(22,27)],'metal');return a
def camera():
 a=A();a.panel((2,9,29,25),'mid');a.poly([(8,9),(11,5),(18,5),(21,9)],'charcoal');a.line([(12,6),(16,6)],'metal');a.rec((4,7,8,8),'charcoal');a.rec((4,15,27,22),'charcoal');a.ell((11,10,24,23),'metal');a.ell((13,12,22,21),'navy');a.ell((15,13,20,19),'blue');a.dot(16,14,'ice');a.rec((4,11,8,13),'cream','ochre');return a
def bell():
 a=A();a.ell((13,2,17,7),'ochre');a.ell((12,23,19,29),'gold')
 a.poly([(4,24),(7,21),(8,17),(8,12),(10,8),(13,6),(18,6),(22,9),(24,13),(24,18),(25,21),(28,24),(27,26),(5,26)],'gold')
 a.line([(8,21),(10,17),(10,12),(12,9),(15,8)],'cream',2);a.line([(22,13),(22,19),(24,22)],'ochre',2);a.line([(6,24),(25,24)],'cream');return a
def picframe(key):
 a=landscape();a.pst(palette(),12,13,19) if key=='WALLPAPER' else None
 return a
def logo():
 a=A();a.poly([(2,24),(7,7),(11,6),(15,17),(20,6),(25,7),(29,24),(24,26),(21,15),(16,24),(13,24),(10,15),(7,26)],'blue');a.line([(4,23),(8,9),(10,8)],'ice',2);a.line([(16,18),(21,8),(23,9)],'ice',2);a.line([(24,10),(28,23)],'navy');a.line([(8,27),(21,27)],'metal');return a
def build(k):
 if k=='FOLDER':return folder()
 if k=='SETTINGS':return gear()
 if k=='TERMINAL':return console()
 if k=='EDITOR':return note()
 if k=='DOCUMENT':return paper()
 if k=='DRIVE':return drive()
 if k=='DISPLAY':return display()
 if k=='SEARCH':return magnifier()
 if k=='NETWORK':return wire()
 if k=='UPDATES' or k=='RELOAD':return cycle()
 if k in ('PROFILE','ACCOUNT'):return avatar()
 if k=='CLOCK':return clock()
 if k=='CALCULATOR':return calc()
 if k=='SCREENSHOT':return camera()
 if k=='PACKAGE':return carton()
 if k=='MONITOR':return frameMonitor()
 if k=='TASKS':return frameMonitor(True)
 if k=='WARNING':return warning()
 if k=='KEYBOARD':return keyboard()
 if k=='PRIVACY':return bookshield()
 if k=='WALLPAPER':return picframe('WALLPAPER')
 if k=='PRINT':return printer()
 if k=='NOTIFICATIONS':return bell()
 if k=='CD':return disc()
 if k=='START':return logo()
 if k=='BACKUP':
  a=drive();a.pst(flopp(),12,3,19);return a
 if k=='RESTORE_POINT':
  a=clock();a.pst(cycle(),14,16,18);return a
 if k=='PHOTOS':
  a=A();a.panel((5,3,29,23),'silver');a.pst(landscape(),0,3,29);return a
 if k=='PAINT':
  a=palette();brush(a);return a
 if k=='APPEARANCE':
  a=A();a.pst(display(),0,0,26);a.pst(palette(),10,11,22);return a
 if k=='DEVICE':
  a=A();a.pst(cpu(),0,1,28);a.pst(magnifier(),10,11,21);return a
 if k in ('COMPUTER','DESKTOP'):
  a=A();a.pst(display(),0,1,25);a.panel((21,6,30,27),'silver')
  a.rec((23,9,28,10),'charcoal');a.rec((23,13,28,14),'metal');a.dot(26,23,'green');return a
 if k=='EXPLORER':
  a=folder(False);a.pst(magnifier(),12,11,20);return a
 if k=='APPS':
  a=A()
  for x,y,col,d in [(10,2,'sky','blue'),(2,14,'sand','ochre'),(17,15,'leaf','pine')]:
   a.poly([(x,y+3),(x+6,y),(x+12,y+3),(x+12,y+10),(x+6,y+13),(x,y+10)],col)
   a.line([(x+1,y+3),(x+6,y+5),(x+11,y+3)],'off');a.line([(x+6,y+6),(x+6,y+12),(x+11,y+10)],d)
  return a
 if k in ('REGION','FIREFOX','LANGUAGE'):
  a=globe()
  if k=='REGION':
   a.line([(24,5),(28,7),(29,15),(26,22),(22,26),(17,27),(17,29),(23,29)],'ochre',2);a.line([(11,30),(23,30)],'brown',2)
  if k=='LANGUAGE':
   a.panel((16,16,30,28),'off');a.line([(19,25),(22,19),(24,25)],'navy',2);a.line([(20,23),(23,23)],'navy')
  return a
 if k=='TRASH':
  a=A();a.poly([(6,9),(25,9),(23,27),(20,29),(10,29),(8,27)],'mid');a.line([(9,12),(11,26)],'white');a.line([(14,12),(14,27)],'metal');a.line([(18,12),(17,27)],'metal');a.line([(22,12),(20,26)],'charcoal');a.panel((10,4,20,9),'mid');a.panel((4,8,27,11),'silver');return a
 if k=='SOUND':
  a=A();a.poly([(2,12),(8,12),(17,5),(19,6),(19,26),(17,27),(8,20),(2,20)],'mid');a.poly([(9,13),(16,8),(16,24),(9,19)],'silver','metal');a.line([(4,13),(7,13)],'white');a.arc((14,9,24,22),295,65,'blue',2);a.arc((14,5,29,26),299,60,'teal',2);return a
 if k=='OFFLINE' or k=='WIFI':
  a=A()
  for i in range(4):
   x=4+i*6;y=22-i*5;a.panel((x,y,x+4,26),'sky' if k=='WIFI' else 'mid','ice' if k=='WIFI' else 'off','navy' if k=='WIFI' else 'metal')
  if k=='OFFLINE':a.line([(8,9),(23,24)],'ink',4);a.line([(8,8),(23,23)],'red',2)
  return a
 if k=='POWER':
  a=A();a.ell((2,3,29,29),'red');a.arc((4,5,27,27),170,280,'peach',2);a.arc((8,9,23,24),305,235,'off',3);a.line([(15,7),(15,16)],'off',3);return a
 if k in ('FORWARD','BACK'):
  a=A();arrow(a,'right' if k=='FORWARD' else 'left');return a
 if k in ('MINIMIZE','MAXIMIZE','RESTORE','CLOSE'):
  a=A();a.panel((3,4,28,27))
  if k=='CLOSE':
   a.line([(9,9),(22,22)],'ink',3);a.line([(22,9),(9,22)],'ink',3)
  elif k=='MINIMIZE':a.rec((8,20,19,22),'ink')
  elif k=='MAXIMIZE':a.rec((8,9,23,22),'ink');a.rec((10,13,21,20),'silver')
  else:a.rec((12,8,23,18),'ink');a.rec((14,12,21,16),'silver');a.rec((7,13,19,23),'ink');a.rec((9,17,17,21),'silver')
  return a
 if k=='FAVORITES':
  a=A();a.poly([(15,2),(20,11),(30,12),(23,19),(24,29),(15,25),(6,29),(8,19),(1,12),(11,11)],'gold');a.line([(4,13),(12,13),(15,6)],'cream',2);a.line([(21,20),(22,26),(16,23)],'ochre',2);return a
 if k in ('ABOUT','HELP'):
  a=A();a.ell((3,2,28,28),'blue');a.arc((4,3,27,27),169,277,'ice',2);a.arc((4,3,27,27),0,100,'navy',2)
  if k=='ABOUT':a.rec((14,7,17,10),'white');a.rec((14,13,17,22),'white');a.rec((12,21,19,23),'white')
  else:a.arc((10,7,21,17),177,112,'white',3);a.line([(17,15),(15,18),(15,19)],'white',3);a.rec((14,22,16,24),'white')
  return a
 if k=='TARGET_DISK':
  a=drive();a.pst(arrowbadge(),14,-1,19);return a
 if k in ('LICENSE','COMPLETE'):
  a=paper() if k=='LICENSE' else A()
  if k=='LICENSE':a.pst(bookshield(),13,13,18)
  else:
   a.ell((3,3,28,28),'green');a.arc((4,4,27,27),170,280,'mint',2);a.line([(8,16),(13,21),(23,10)],'white',3)
  return a
 if k=='ARCHIVE':
  a=carton();a.poly([(13,11),(16,10),(20,12),(17,14)],'charcoal',None);a.line([(17,15),(17,25)],'charcoal',2)
  for y in (16,19,22):a.dot(18,y,'cream')
  return a
 if k=='PDF':
  a=paper();a.panel((3,16,26,25),'red','rose','brick')
  for x,g in [(5,['110','101','110','100','100']),(12,['110','101','101','101','110']),(19,['111','100','110','100','100'])]:
   for y,row in enumerate(g):
    for n,b in enumerate(row):
     if b=='1':a.dot(x+n,18+y,'white')
  return a
 if k=='PLAYER':
  a=A();a.panel((2,6,29,25),'charcoal','silver','black');a.rec((5,9,26,21),'navy','black');a.poly([(12,10),(12,20),(21,15)],'mint','pine');a.line([(12,11),(12,17)],'cream');a.rec((6,23,17,23),'metal');a.dot(25,23,'green');return a
 if k=='LOCK':
  a=A();a.arc((7,2,24,23),180,360,'ink',5);a.arc((9,4,22,21),180,360,'silver',2);a.panel((4,13,27,28),'gold','cream','ochre');a.ell((13,17,18,22),'charcoal');a.rec((15,21,16,25),'charcoal');return a
 if k=='GAMES':
  a=A();a.poly([(5,11),(9,8),(13,10),(19,10),(23,8),(27,11),(30,24),(28,27),(25,27),(20,22),(12,22),(6,27),(3,26),(2,23)],'mid');a.line([(4,19),(6,12),(9,10)],'white');a.rec((7,13,10,20),'charcoal');a.rec((5,15,12,18),'charcoal');a.ell((21,14,24,17),'red');a.ell((25,11,28,14),'blue');return a
 if k=='HOME':
  a=A();a.panel((6,14,25,28),'cream','off','ochre');a.poly([(2,15),(15,3),(29,15),(27,18),(15,8),(5,18)],'red');a.line([(4,14),(15,4),(24,12)],'rose');a.rec((15,17,21,28),'brown');a.rec((8,17,12,21),'sky','navy');a.dot(20,23,'gold');return a
 if k=='USB':
  a=A();a.poly([(5,19),(16,7),(22,6),(26,10),(26,14),(12,28),(8,28),(4,24)],'sky');a.poly([(16,8),(23,1),(30,8),(23,15)],'silver');a.line([(20,7),(22,5)],'charcoal',2);a.line([(23,10),(25,8)],'charcoal',2);a.line([(6,21),(15,12)],'ice');return a
 if k=='MOUSE':
  a=A();a.line([(15,10),(15,5),(18,2),(23,2)],'charcoal',2);a.ell((7,8,24,29),'silver');a.arc((8,9,23,28),170,270,'white',2);a.line([(8,17),(23,17)],'metal');a.line([(15,9),(15,16)],'charcoal');return a
 if k=='BLUETOOTH':
  a=A();a.ell((5,1,26,30),'blue');a.line([(11,9),(21,21),(15,26),(15,5),(21,10),(10,23)],'white',2);return a
 if k=='INSTALLER':
  a=disc();a.pst(carton(),9,10,22);return a
 if k=='MAIL':
  a=A();a.panel((2,7,29,25),'cream','off','ochre');a.line([(3,9),(15,18),(28,9)],'ochre',2);a.line([(4,23),(11,16)],'ochre');a.line([(27,23),(20,16)],'ochre');return a
 raise KeyError(k)
def arrowbadge():
 a=A();a.poly([(11,3),(20,3),(20,13),(27,13),(15,26),(4,13),(11,13)],'green');a.line([(12,5),(19,5)],'mint');return a
