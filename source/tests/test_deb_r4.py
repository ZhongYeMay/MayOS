"""Reproducible control.tar.zst + read-only Linux package inspector regressions."""
import io, hashlib, os, subprocess, tempfile, sys, tarfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from test_deb_preview import member, fixture, Problem, inspect
import deb_preview
from mayos_portable import deb_sections, deb_space

DATA=b"""Package: mayos-ink
Version: 2.7.1-1
Architecture: amd64
Maintainer: MayOS local QA <test@example.invalid>
Pre-Depends: dpkg (>= 1.14.0)
Depends: libc6 (>= 2.17),
 libgtk-3-0 | libgtk-4-1, libpng16-16
Recommends: fonts-noto-cjk
Installed-Size: 724
Description: MayOS Ink
 Read-only local preview sample.
"""

def zstd(raw):
    return subprocess.run(["zstd", "-q", "-c", "-"], input=raw, capture_output=True, check=True).stdout

def wrap(raw):
    return b"!<arch>\n" + member("debian-binary", b"2.0\n") + member("control.tar.zst",raw)

def make(directory, output):
    tree=directory/"fixture"
    meta=tree/"DEBIAN"
    meta.mkdir(parents=True)
    meta.chmod(0o755)
    (meta/"control").write_bytes(DATA)
    script=meta/"postinst"
    script.write_text("#!/bin/sh\necho 'test package: must never run' >&2\nexit 90\n")
    script.chmod(0o755)
    resource=tree/"usr/share/mayos-ink/readme"
    resource.parent.mkdir(parents=True)
    resource.write_text("Inert package; test metadata only.")
    subprocess.run(["dpkg-deb", "-Zzstd", "--root-owner-group", "--build", tree, output],
                   env=dict(os.environ,SOURCE_DATE_EPOCH="1735689600"), check=True, capture_output=True)
    assert b"control.tar.zst" in output.read_bytes()
    return output

def run():
    with tempfile.TemporaryDirectory() as tmp:
        home=Path(tmp)
        p=make(home,home/"实际包 空格.deb")
        before=p.read_bytes()
        with patch("subprocess.Popen",side_effect=AssertionError("no external process is permitted")):
            m=inspect(p)
        assert before==p.read_bytes() and m['compression']=='zstd'
        assert m['metadata_untrusted'] and m['scripts']==("postinst",)
        assert m['installed_bytes']==724*1024
        print("PASS actual dpkg-deb zstd, no child process, no package writes")
        assert m['dependencies']['depends']==('libc6 (>= 2.17)','libgtk-3-0 | libgtk-4-1','libpng16-16')
        assert m['dependencies']['pre-depends']==('dpkg (>= 1.14.0)',)
        assert m['dependencies']['recommends']==('fonts-noto-cjk',)
        print("PASS unfolded requirements retain alternatives, pre-dependencies and recommendations")
        assert dict(deb_sections(m))['运行依赖'].startswith('3 组')
        print("PASS grouped dependency count is declarative, not missing-package count")
        with patch.object(deb_preview,'ZSTD_LIB',str(home/'missing.so')):
            try:
                inspect(p)
            except Problem as exc:
                assert '缺少系统 zstd 解码库' in str(exc)
                print("PASS decoder unavailable fails closed")
            else:raise AssertionError('missing decoder accepted')
        # Stream with unknown content length. No preallocation from the frame header.
        archive=fixture(DATA)
        raw=archive[132:]
        assert raw.startswith(b'./control')
        frame=zstd(raw)
        p.write_bytes(wrap(frame))
        assert inspect(p)['compression']=='zstd'
        print("PASS single streaming zstd frame with no declared content size")
        bad=[
            ('zstd truncated stream',wrap(frame[:-1])),
            ('zstd damaged checksum',wrap(frame[:-1]+bytes([frame[-1]^1]))),
            ('zstd trailing garbage',wrap(frame+b'junk')),
            ('zstd second frame',wrap(frame+frame)),
            ('zstd untrusted size',wrap(zstd(b'A'*(1024**2+1)))),
            ('zstd compressed input cap',wrap(frame+b' '*1024**2)),
            ('zstd not a frame',wrap(raw)),
            ('zstd non-tar payload',wrap(zstd(b'foo'))),
            ('display control characters',fixture(DATA.replace(b'libpng16-16',b'libpng16\x00-16'))),
            ('bidi dependency text',fixture(DATA.replace(b'libpng16-16','libpng\u202e16'.encode()))),
            ('empty dependency group',fixture(DATA.replace(b'libpng16-16',b', '))),
            ('too many groups',fixture(DATA.replace(b'libpng16-16',b'pkg,' * 520 + b'end'))),
            ('excessive dependency length',fixture(DATA.replace(b'libpng16-16',b'x'*1025))),
            ('duplicate depends',fixture(DATA+b'DEPENDS: foo\n')),
        ]
        for case, value in bad:
            p.write_bytes(value)
            try:inspect(p)
            except Problem: print('PASS refused',case)
            else:raise AssertionError(case)
        with patch('os.statvfs',return_value=SimpleNamespace(f_bavail=1024,f_frsize=1024)):
            assert deb_space(None)[1]=='muted'
            assert deb_space(2**20)[1]=='muted'
            assert deb_space(2**20+1)[1]=='error'
            print("PASS root-space boundary and unknown requirement")
        with patch('os.statvfs',side_effect=OSError):
            assert deb_space(1)[1]=='muted' and "无法读取" in deb_space(1)[0]
            print("PASS missing storage data never treated as sufficient")
        if len(sys.argv)==2:
            chrome=Path(sys.argv[1]).resolve(strict=True)
            sha=hashlib.file_digest(chrome.open('rb'),'sha256').hexdigest()
            assert sha=='5ab9d93f3a84a2b1d9b5f40ef0561a5f67a242c073988054654f97ba2fa98e9a'
            m=inspect(chrome)
            assert m['name']=='google-chrome-stable' and m['version']=='159.0.8154.58-1'
            assert m['installed_bytes']==479024128 and m['package_bytes']==151925020
            assert m['compression']=='xz' and m['arch']=='amd64'
            assert m['scripts']==('postinst','prerm','postrm')
            print("PASS pinned Chrome 159.0.8154.58-1 (genuine original xz archive)",sha)
            for field,count in (('pre-depends',1),('depends',30),('recommends',0)):
                control=subprocess.run(['dpkg-deb','--field',chrome,field],text=True,capture_output=True,check=True).stdout.strip()
                assert len(m['dependencies'][field])==count
                assert ', '.join(m['dependencies'][field])==control
            print("PASS pre-depends=1, depends=30, recommends=0; all match dpkg-deb --field")

if __name__=='__main__':run()
