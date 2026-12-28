#!/usr/bin/env python3
"""Headless Classic toolkit QA. No GTK/GDK initialization, X server, VM,
or personal theme/config files. Optional stock Openbox rc path is read only.
"""
import ctypes as C
import ctypes.util
import importlib.util
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

SRC = Path(__file__).resolve().parents[1]
INST = SRC / 'linux/installed'
sys.dont_write_bytecode = True

def elf_path(soname):
    rows = subprocess.check_output(['ldconfig', '-p'], text=True)
    for row in rows.splitlines():
        fields = row.split()
        if len(fields) >= 4 and fields[0] == soname and fields[-2] == '=>':
            return fields[-1]
    raise RuntimeError(f'{soname} not installed')

def parse_gtk():
    # Normally gtk_init registers libgtk's linked resources. Registering the
    # *same read-only linked resource* explicitly lets the real GTK CSS parser
    # resolve imports without opening a display. This is parser QA, not pixels.
    path = elf_path('libgtk-3.so.0')
    gtk = C.CDLL(path)
    gio = C.CDLL('libgio-2.0.so.0')
    glib = C.CDLL('libglib-2.0.so.0')
    gobj = C.CDLL('libgobject-2.0.so.0')
    sections = subprocess.check_output(['readelf', '-SW', path], text=True)
    match = re.search(r'\.gresource\.gtk\s+PROGBITS\s+[0-9a-f]+\s+([0-9a-f]+)\s+([0-9a-f]+)', sections)
    assert match, 'GTK build has no known linked resource section'
    offset, length = (int(i, 16) for i in match.groups())
    assert length < 64*1024**2
    with open(path,'rb') as f:
        f.seek(offset)
        resource = f.read(length)
    glib.g_bytes_new.argtypes=[C.c_void_p,C.c_size_t]; glib.g_bytes_new.restype=C.c_void_p
    glib.g_bytes_unref.argtypes=[C.c_void_p]
    glib.g_error_free.argtypes=[C.c_void_p]
    gio.g_resource_new_from_data.argtypes=[C.c_void_p,C.POINTER(C.c_void_p)]
    gio.g_resource_new_from_data.restype=C.c_void_p
    gio.g_resources_register.argtypes=[C.c_void_p]
    gio.g_resources_unregister.argtypes=[C.c_void_p]
    gio.g_resource_unref.argtypes=[C.c_void_p]
    gobj.g_object_unref.argtypes=[C.c_void_p]
    error=C.c_void_p()
    data=glib.g_bytes_new(resource,len(resource))
    handle=gio.g_resource_new_from_data(data,C.byref(error))
    assert handle and not error
    glib.g_bytes_unref(data)
    gio.g_resources_register(handle)
    gtk.gtk_css_provider_new.restype=C.c_void_p
    gtk.gtk_css_provider_load_from_path.argtypes=[C.c_void_p,C.c_char_p,C.POINTER(C.c_void_p)]
    gtk.gtk_css_provider_load_from_path.restype=C.c_int
    class GError(C.Structure):
        _fields_=[('domain',C.c_uint),('code',C.c_int),('message',C.c_char_p)]
    for name in ('classic-gtk.css','classic-gtk-hc.css'):
        provider=gtk.gtk_css_provider_new()
        error=C.c_void_p()
        result=gtk.gtk_css_provider_load_from_path(provider,os.fsencode(INST/name),C.byref(error))
        message=C.cast(error,C.POINTER(GError)).contents.message if error else b''
        if error: glib.g_error_free(error)
        assert result and not error, f'{name}: {message!r}'
        gobj.g_object_unref(provider)
        print('PASS real GTK3 CSS parser + all resource imports:',name)
    gio.g_resources_unregister(handle)
    gio.g_resource_unref(handle)

def wire():
    # The exact header and pure encoder compiled as shipped.
    code=r'''
#include <stdio.h>
#include "classic_xsettings.h"
int main(void) {
    unsigned char b[64];
    const int modes[]={1,2,1,0,3};
    for(int i=0;i<5;i++) {
        unsigned n=classic_xsettings_packet(b,modes[i],0x11223344u+i);
        printf("%u ",n);
        for(unsigned k=0;k<n;k++)printf("%02x",b[k]);
        printf("\n");
    }
}
'''
    with tempfile.TemporaryDirectory(prefix='mayos-classic-css-') as tmp:
        exe=Path(tmp)/'wire'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(INST),'-x','c','-','-o',str(exe)],
                       input=code,text=True,check=True)
        output=subprocess.check_output([str(exe)],text=True)
    for i,line in enumerate(output.splitlines()):
        parts=line.split()
        n=int(parts[0])
        if i>2: assert n==0 and len(parts)==1; continue
        p=bytes.fromhex(parts[1]); assert len(p)==n==56
        marker,serial,count=struct.unpack_from('<B3xII',p)
        kind,keylen=struct.unpack_from('<BxH',p,12)
        assert (marker,serial,count,kind,keylen)==(0,0x11223344+i,1,1,13)
        assert p[16:29]==b'Net/ThemeName' and p[29:32]==bytes(3)
        change,strlen=struct.unpack_from('<II',p,32)
        expected=b'MayOS-Classic-HC' if i==1 else b'MayOS-Classic'
        assert change==serial and strlen==len(expected) and p[40:40+strlen]==expected
        assert p[40+strlen:]==bytes(16-strlen)
    print('PASS XSETTINGS normal→HC→normal, serials, padding and invalid modes')

def factory_rc(stock=None):
    spec=importlib.util.spec_from_file_location('factory_rc',INST/'openbox-thunar-config.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    raw = Path(stock).read_bytes() if stock else b'''<openbox_config xmlns="http://openbox.org/3.4/rc">
<theme><name>Clearlooks</name><font place="ActiveWindow"><name>sans</name></font></theme>
<applications>
</applications>
</openbox_config>
'''
    original=mod.ET.fromstring(raw)
    for thunar in (False, True):
        generated=mod.ET.fromstring(mod.factory_rc(raw,thunar))
        assert generated.find(mod.NS+'theme/'+mod.NS+'name').text=='MayOS-Classic'
        assert len(list(generated.find(mod.NS+'applications')))==thunar
        assert generated.find(mod.NS+'theme/'+mod.NS+'font/'+mod.NS+'name').text==original.find(mod.NS+'theme/'+mod.NS+'font/'+mod.NS+'name').text
    with tempfile.TemporaryDirectory(prefix='mayos-classic-factory-') as tmp:
        source=Path(tmp)/'stock';out=Path(tmp)/'output'
        source.write_bytes(raw); out.write_text('user config')
        try: mod.generate(source,out); raise AssertionError('overwrote pre-existing config')
        except FileExistsError: pass
        assert out.read_text()=='user config' and source.read_bytes()==raw
    print('PASS Openbox stock factory theme for native and Thunar; refuses existing output')

def install_paths():
    manifest=(INST/'package-root').read_text()
    for theme in ('MayOS-Classic','MayOS-Classic-HC'):
        for asset in ('gtk.css','gtk-dark.css','classic-controls.css'):
            assert f'/usr/share/themes/{theme}/gtk-3.0/{asset}' in manifest
    assert '/usr/share/themes/MayOS-Classic/openbox-3/themerc' in manifest
    assert 'gtk-theme-name=MayOS-Classic' in (INST/'classic-gtk-settings.ini').read_text()
    assert (INST/'desktop-session').read_text().count('XDG_CONFIG_DIRS="/usr/lib/mayos/openbox-config:')==1
    assert '[ -z "${XDG_CONFIG_DIRS:-}" ] || [ "$XDG_CONFIG_DIRS" = /etc/xdg ]' in (INST/'desktop-session').read_text()
    source=(INST/'x11.h').read_text()
    assert 'owner==None || (x_theme_owner && owner==x_theme_owner)' in source
    assert 'int toolkit=x_theme_contrast ? 2 : 1' in source
    print('PASS theme install manifest, system default, custom XDG and foreign owner guards (source checks)')

if __name__=='__main__':
    wire();factory_rc(sys.argv[1] if len(sys.argv)>1 else None);install_paths();parse_gtk()
