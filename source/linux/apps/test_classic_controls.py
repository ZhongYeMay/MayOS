"""Offline native-skin regression test: no display, user config, or external services."""
import unittest
from types import SimpleNamespace
from weakref import WeakKeyDictionary
from mayos_widgets import palette, CLASSIC, HIGH_CONTRAST, Appearance
from mayos_ui import ClassicControls

def lum(color):
    channels=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=0.04045 else ((v+0.055)/1.055)**2.4 for v in channels]
    return sum(a*b for a,b in zip(linear,(0.2126,0.7152,0.0722)))

class Style:
    def __init__(self): self.values={};self.states={}
    def configure(self,k,**v): self.values.setdefault(k,{}).update(v)
    def map(self,k,**v): self.states.setdefault(k,{}).update(v)

class Root:
    def __init__(self): self.options={};self.values={}
    def configure(self,**v): self.values.update(v)
    def option_add(self,k,v): self.options[k]=v

class ClassicTest(unittest.TestCase):
    def test_palette(self):
        self.assertTrue(Appearance.classic(None))
        for dark in (False,True):
            for classic in (False,True):
                self.assertIs(palette(dark,False,classic),CLASSIC)
                self.assertIs(palette(dark,True,classic),HIGH_CONTRAST)
        self.assertEqual((CLASSIC.bg,CLASSIC.surface,CLASSIC.ink,CLASSIC.selection),
                         ("#d4d0c8","#ffffff","#141414","#0a246a"))
        for p in (CLASSIC,HIGH_CONTRAST):
            for bg,fg in ((p.bg,p.ink),(p.bg,p.muted),(p.surface,p.ink),
                          (p.selection,p.selection_ink),(p.accent,p.on_accent),
                          (p.success,p.bg),(p.error,p.bg),(p.disabled,p.disabled_ink)):
                lo,hi=sorted((lum(bg),lum(fg)))
                self.assertGreaterEqual((hi+.05)/(lo+.05),4.5,(bg,fg))
    def test_apply(self):
        control=ClassicControls.__new__(ClassicControls)
        control.root=Root()
        control.style=Style()
        control.pending=None
        control.active=None
        control.widgets=WeakKeyDictionary()
        control.refreshers=[]
        for hc in (False,True,False):
            control.apply(hc)
            p=palette(high_contrast=hc)
            self.assertEqual(control.root.values["background"],p.bg)
            self.assertEqual(control.style.values["TButton"]["relief"],"raised")
            self.assertEqual(control.style.values["TButton"]["borderwidth"],2)
            self.assertEqual(control.style.states["TButton"]["foreground"][-1],("active",p.selection_ink))
            self.assertEqual(control.style.states["Treeview"]["foreground"],[("selected",p.selection_ink)])
            self.assertEqual(control.root.options["*selectForeground"],p.selection_ink)

if __name__=="__main__":unittest.main()
