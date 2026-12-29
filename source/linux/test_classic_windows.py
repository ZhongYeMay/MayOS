#!/usr/bin/env python3
"""Targeted MayOS Classic acceptance; real X11, stock Openbox and MayOS clients.
Usage: python3 linux/test_classic_windows.py OUTPUT [BINDIR]
Starts its own 1920x1080 private display and temporary unprivileged user profile.
"""
import contextlib, os, re, secrets, subprocess as sp, sys, tempfile, time
from pathlib import Path
from PIL import ImageGrab

src=Path(__file__).resolve().parents[1]
out=Path(sys.argv[1]).resolve()
out.mkdir(parents=True,exist_ok=True)
binaries=(Path(sys.argv[2]) if len(sys.argv)>2 else src/'build/linux').resolve()
def call(*cmd):
    return sp.check_output([str(s) for s in cmd],stderr=sp.DEVNULL,timeout=5,text=True).strip()
def until(fn,t=12):
    end=time.monotonic()+t
    while time.monotonic()<end:
        try:
            value=fn()
            if value:return value
        except (sp.SubprocessError,FileNotFoundError):pass
        time.sleep(.10)
    raise AssertionError(getattr(fn,'__name__','condition')+' timed out')
def x(*args): return call('xdotool',*args)
def prop(w,name): return call('xprop','-root',name) if w=='root' else call('xprop','-id',w,name)
def style():return prop('root','_MAYOS_CLASSIC_WINDOWS').rsplit('=',1)[-1].strip()
def caps(w): return [int(v) for v in re.findall(r'\d+',prop(w,'_NET_FRAME_EXTENTS').partition('=')[2])]
def win(name):return until(lambda: x('search','--onlyvisible','--limit','1','--name','^'+name+'$'))
def click_logical(xpos,ypos):
    x('mousemove',str(xpos*3//2),str(ypos*3//2),'click','1')
    time.sleep(.20)
def key(*names):x('key','--clearmodifiers','--delay','70',*names);time.sleep(.15)
def activate(w):x('windowactivate','--sync',w)
def grab(name):
    image=ImageGrab.grab(xdisplay=os.environ['DISPLAY'])
    assert image.size==(1920,1080)
    image.save(out/name)
    return image
def launch_settings(desk,log):
    activate(desk)
    key('Super_L')
    x('type','--clearmodifiers','--delay','42','settings')
    key('Return')
    until(lambda:'active application menu: settings' in log.read_text())
    key('slash')
    x('type','--clearmodifiers','--delay','42','appearance')
    key('Return')
    click_logical(940,219)  # Personalization > Interface
    x('mousemove','1820','925')
    time.sleep(.35)
@contextlib.contextmanager
def process(log,*cmd):
    with log.open('w') as buf:
        p=sp.Popen(cmd,stdout=buf,stderr=buf,stdin=sp.DEVNULL)
        try:yield p
        finally:
            if p.poll() is None:p.terminate()
            try:p.wait(timeout=5)
            except sp.TimeoutExpired:p.kill();p.wait()
def run(tmp):
    home=Path(tmp);os.chmod(home,0o700);os.umask(0o077)
    profile=home/'profile';profile.mkdir(mode=0o700)
    (profile/'.mayos-profile-enabled').write_text('MayOS-Profile-v1\n')
    dpy=':'+str(300+secrets.randbelow(250))
    os.environ.update(DISPLAY=dpy, HOME=str(home), XDG_CONFIG_HOME=str(home/'.config'),
       XDG_DATA_HOME=str(home/'.local/share'), XDG_CACHE_HOME=str(home/'cache'),
       XDG_CURRENT_DESKTOP='MayOS', XAUTHORITY=str(home/'xauth'),
       MAYOS_PROFILE_DIR=str(profile), PYTHONDONTWRITEBYTECODE='1')
    os.environ.pop('SESSION_MANAGER',None)
    (home/'xauth').touch(mode=0o600)
    call('xauth','-f',home/'xauth','add',dpy,'MIT-MAGIC-COOKIE-1',secrets.token_hex(16))
    with contextlib.ExitStack() as s:
        start=lambda log,*args: s.enter_context(process(out/log,*args))
        start('xvfb.log','Xvfb',dpy,'-screen','0','1920x1080x24','-nolisten','tcp','-auth',str(home/'xauth'))
        until(lambda:call('xdpyinfo'))
        start('wm.log','openbox','--sm-disable')
        until(lambda:'(WINDOW)' in prop('root','_NET_SUPPORTING_WM_CHECK'))
        time.sleep(.7)
        deskp=start('desktop.log',binaries/'mayos-desktop-installed')
        until(lambda:'desktop ready' in (out/'desktop.log').read_text())
        desk=win('MayOS Desktop')
        until(lambda:style()=='1')
        assert not (profile/'classic-windows.v1').exists()
        clockp=start('clock.log',sys.executable,str(src/'linux/apps/mayos_clock.py'))
        clock=win('MayOS Clock')
        arc=start('archive.log',binaries/'mayos-archive')
        archive=win('MayOS Archive Manager')
        until(lambda:len(caps(clock))==4 and caps(clock)[2]>10 and len(caps(archive))==4 and caps(archive)[2]>10)
        # A different WM_CLASS outside the MayOS bridge remains unchanged.
        other=start('control.log','xmessage','-title','WM control','Unrelated window')
        ctrl=win('WM control')
        usual=caps(ctrl); assert len(usual)==4 and usual[2]>10,usual
        print('PASS fresh profile: mandatory classic chrome, no marker; standalone controls mapped',flush=True)
        try:
            launch_settings(desk,out/'desktop.log')
            grab('00-Window-style-classic.png')
            until(lambda:style()=='1')
            assert not (profile/'classic-windows.v1').exists()
            assert caps(ctrl)==usual
            until(lambda:caps(clock)[2]>10 and caps(archive)[2]>10)
            assert len(set((clock,archive,ctrl)))==3 and clockp.poll() is None and arc.poll() is None
            print('PASS mandatory Classic mode active in Settings and standalone native WM frames',flush=True)
            x('mousemove','1790','900');time.sleep(.4)
            pic=grab('01-MayOS-Classic-Settings-1080p.png')
            # Active internal title over a dark workspace; not the theme swatch.
            r,g,b=pic.getpixel((550,204))[:3];assert b>r+25 and g>r+8,(r,g,b)
            activate(clock);time.sleep(.25)
            x('windowmove',clock,'165','390')
            time.sleep(.35)
            before=grab('02-MayOS-Classic-Clock-1080p.png')
            # Openbox, not MayOS, handles these EWMH controls.
            call('wmctrl','-ir',clock,'-b','add,maximized_vert,maximized_horz')
            until(lambda:'_NET_WM_STATE_MAXIMIZED_VERT' in prop(clock,'_NET_WM_STATE'))
            call('wmctrl','-ir',clock,'-b','remove,maximized_vert,maximized_horz')
            until(lambda:'_NET_WM_STATE_MAXIMIZED_VERT' not in prop(clock,'_NET_WM_STATE'))
            call('wmctrl','-ir',archive,'-b','add,fullscreen')
            until(lambda:'_NET_WM_STATE_FULLSCREEN' in prop(archive,'_NET_WM_STATE'))
            call('wmctrl','-ir',archive,'-b','remove,fullscreen')
            until(lambda:'_NET_WM_STATE_FULLSCREEN' not in prop(archive,'_NET_WM_STATE'))
            # Hide the standalone clients and restart the actual shell; classic is invariant.
            for w in (ctrl,clock,archive):x('windowminimize',w)
            deskp.terminate();deskp.wait(timeout=6)
            late=start('restored.log',binaries/'mayos-desktop-installed')
            until(lambda:'desktop ready' in (out/'restored.log').read_text())
            until(lambda:style()=='1')
            desk=win('MayOS Desktop')
            launch_settings(desk,out/'restored.log')
            until(lambda:style()=='1')
            assert not (profile/'classic-windows.v1').exists()
            activate(clock);activate(archive)
            until(lambda:caps(clock)[2]>10 and caps(archive)[2]>10)
            assert caps(ctrl)==usual
            print('PASS shell restart remains Classic; original live clients remain under native WM frames',flush=True)
            print('PASS Openbox focus, maximize/restore, fullscreen/restore and unrelated control unchanged',flush=True)
        except Exception:
            grab('debug-only.png');raise
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='mayos-classic-proof-') as home:run(home)
