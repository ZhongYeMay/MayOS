#!/usr/bin/env python3
"""Classic boot art / standard recovery package smoke, never boot or touch disks."""
from pathlib import Path
import tempfile
import subprocess
from hashlib import sha256
import re
import sys
from zipfile import ZipFile
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from boot_art import make_theme_colors, menu_background, menu_selection
from linux_installed_iso import installer_menu
from pack_offline_recovery import stage_offline_recovery


def main():
    with tempfile.TemporaryDirectory(prefix="mayos-pre-session-") as td:
        out=Path(td)
        colors=make_theme_colors()
        menu_background(out/'mayos-brand.png',colors)
        menu_selection(out,colors)
        s=(ROOT/'boot/grub/themes/mayos/theme.txt').read_text()
        for k,v in colors.items():
            s=s.replace('@'+k+'@',v)
        assert not re.findall(r'@MAY_(?:CLASSIC|DARK)_[A-Z_]+@',s)
        assert 'selected_item_color = "#ffffff"' in s
        with Image.open(out/'mayos-brand.png') as background:
            for w,h in [(640,480),(800,600),(1280,720),(1920,1080)]:
                b=background.resize((w,h))
                assert b.getpixel((1,1))==(58,110,165)
                assert b.getpixel((int(w*.08)+1,int(h*.28)))==(255,255,255)
                assert b.getpixel((int(w*.91),int(h*.755)))==(255,255,255)
                assert int(h*.49)>=6*32
        assert len(list(out.glob("selection_*.png")))==9
        for f in out.glob("selection_*.png"):
            with Image.open(f) as selected:
                assert selected.getpixel((0,0))==(10,36,106,255)
        assert re.findall(r"^menuentry '([^']+)'",installer_menu(),re.M)==[
            "Install MayOS Linux64 (graphical)",
            "Install MayOS Linux64 (serial console)",
            "Upgrade installed MayOS Linux64",
            "Upgrade installed MayOS Linux64 (serial console)",
            "Boot installed MayOS Linux64",
            "Install MayOS Linux64 (text console)"]
        assert "mayos.iso=upgrade" in installer_menu()
        assert "mayos.iso=upgrade" not in installer_menu(hardware=True)
        print("PASS GRUB theme assets, substitutions, 4 resolution geometry, all 6 entries and hardware guards (not booted)")
        p=stage_offline_recovery(ROOT/'linux/installed',td)
        with ZipFile(p) as z:
            assert z.testzip() is None and set(z.namelist())=={"__main__.py","offline_recovery.py","user_backup.py"}
        assert (p.parent/'SHA256SUMS').read_text().split()[0]==sha256(p.read_bytes()).hexdigest()
        result=subprocess.run([sys.executable,'-I','-B',str(p),'--help'],check=True,capture_output=True,text=True)
        assert 'export' in result.stdout and 'verify' in result.stdout
        print("PASS recovery ZIP checksum and CLI help; recovery IO not exercised")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
