#!/usr/bin/env python3
"""D69 source-only checks. Stop on the real pre-GRUB boundary; all storage tools are inert."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import gzip
import hashlib
import io
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import linux_installed_iso as builder
import linux_installed_esd as esd

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
STOCK_INIT = (PROJECT / 'linux/installed/iso-init').read_bytes()
ABI = '6.12.121+deb13-amd64'
FUSE = 'kernel/fs/fuse/fuse.ko'
DEP = 'kernel/lib/libcrc32c.ko'
REAL_TMP = tempfile.TemporaryDirectory
REAL_RUN = subprocess.run
FIXTURE_BYTES = 16384
FIXTURE_BLOCK = 4096
TEST_SHA = '0' * 64


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def fixture_esd(path, logical_size, chunk):
    """Layout stand-in for checking parser/dispatch only, not a decodable WIM."""
    header = bytearray(208)
    header[:8] = b'MSWIM\0\0\0'
    struct.pack_into('<II', header, 8, 208, 0xe00)
    struct.pack_into('<HHI', header, 40, 1, 1, 1)
    blocks = logical_size // chunk
    data = bytes(header) + struct.pack('<QII', logical_size, chunk, 3) + struct.pack('<I', 3)*blocks
    data += b'qat'*blocks + b'end'
    return write(path, data), len(data) - len(b'end') - 208


def decoder_fixture(interpreter=False):
    """Minimal program-header fixture, deliberately not an executable decoder."""
    raw = bytearray(64 + 56*(2 if interpreter else 1))
    raw[:7] = b'\x7fELF\x02\x01\x01'
    struct.pack_into('<HH', raw, 16, 2, 62)
    struct.pack_into('<Q', raw, 32, 64)
    struct.pack_into('<HH', raw, 54, 56, 2 if interpreter else 1)
    struct.pack_into('<I', raw, 64, 1)
    if interpreter:
        struct.pack_into('<I', raw, 120, 3)
    return bytes(raw)


def parse_initrd(blob):
    raw = gzip.decompress(blob)
    pos = 0
    out = {}
    while pos < len(raw):
        assert raw[pos:pos+6] == b'070701'
        fields = [int(raw[pos+6+8*i:pos+14+8*i], 16) for i in range(13)]
        mode, size, name_size = fields[1], fields[6], fields[11]
        start = pos + 110
        name = raw[start:start+name_size-1].decode('ascii')
        start = (start+name_size+3)&~3
        assert name not in out
        out[name] = (mode & 0o7777, raw[start:start+size])
        pos = (start+size+3)&~3
    assert 'TRAILER!!!' in out
    return out


class StopBeforeGRUB(Exception):
    pass


class Fixture:
    def __init__(self, area):
        self.area = area
        self.tree = area/'tree'
        overlay = self.tree/'linux/installed'
        write(self.tree/'VERSION', b'0.5.4\n')
        write(overlay/'iso-init', STOCK_INIT)
        for filename in ('disk.py', 'iso-install', 'installer.py'):
            write(overlay/filename, filename.encode())
        source = PROJECT/'linux/installed/esd'
        for name in esd.VENDORED:
            write(overlay/'esd'/name, (source/name).read_bytes())
        write(self.tree/'docs/third-party/dual-boot-licenses/busybox-static-packaging-copyright.txt', b'fixture notice')
        self.root = area/'input.img'
        root = bytearray(FIXTURE_BYTES)
        root[:9] = b'fixture A'; root[1080:1082] = b'\x53\xef'
        self.raw = bytes(root)
        write(self.root, self.raw)
        self.out = area/'not-created.iso'
        self.busybox = write(area/'busybox', b'fixture busybox; not executable')
        self.grub_efi = area/'grub-efi'
        self.grub_bios = area/'grub-bios'
        write(self.grub_efi/'moddep.lst', b'fixture efi index')
        write(self.grub_bios/'moddep.lst', b'fixture bios index')
        write(self.grub_bios/'boot.img', bytes(512))
        self.sdk = area/'sdk'
        lines = []
        for name in sorted(esd.SDK_FILES):
            member = write(self.sdk/name,name.encode())
            lines.append(f'{esd.digest(member)}  {name}\n')
        (self.sdk/'wimlib-imagex').chmod(0o500)
        self.sdk_lock = write(self.sdk/'manifest.sha256',''.join(lines).encode())
        self.mode = ''
        self.machine_id = '0'
        self.deps = f'{FUSE}: {DEP}\n{DEP}:\n'
        self.mix = False
        self.decoder_kind = 'good'
        self.stream_bad = ''
        self.copy_bad = False
        self.firefox = False
        self.edition = b''
        self.version = b'wimlib-imagex 1.14.4 (using wimlib 1.14.4)'
        self.commands = []
        self.staged = None
        self.creations = 0
        self.packed = 0

    def debug(self, operation):
        values = {
            'cat /boot/mayos-kernel-mode': self.mode,
            'stat /etc/machine-id': (f'Inode: 31   Type: regular    Mode:  0644\n'
                f'User:     0   Group:     0   Project:     0   Size: {self.machine_id}\n'
                 'Fragment:  Address: 0    Number: 0    Size: 0\n'),
            'ls -p /usr/lib/modules': f'/12/040755/0/0/{ABI}//\n',
            f'cat /usr/lib/modules/{ABI}/modules.dep': self.deps,
            'cat /etc/mayos/edition': self.edition,
        }
        return values[operation]

    def check_output(self, args, **kwargs):
        a = list(map(str,args)); self.commands.append(a)
        if a[0] == 'debugfs' and a[1] == '-R':
            val = self.debug(a[2])
            return val if kwargs.get('text') or isinstance(val,bytes) else val.encode()
        if a[0] == str(self.sdk/'wimlib-imagex'):
            if a[1:] == ['--version']:
                return self.version+b'\n'
            assert a[1:] == ['dir',a[2],'1','--detailed'], a
            return (f'Full Path = "/"\nFull Path = "/root.img"\nWIM_RESHDR_FLAG_SOLID\n'
                    f'{FIXTURE_BYTES} => {self.packed} bytes @ offset 208\nSolid offset = 0 bytes\n').encode()
        raise AssertionError(a)

    def run(self, args, **kwargs):
        a = list(map(str,args)); self.commands.append(a)
        kind = a[0]
        if kind == 'debugfs' and a[1:3] == ['-R','stat /usr/lib/firefox-esr']:
            return SimpleNamespace(stdout='Inode: 123' if self.firefox else 'File not found')
        if kind == 'debugfs' and a[1] == '-R':
            verb, source, dest = shlex.split(a[2])
            assert verb == 'dump' and not Path(a[3]).is_block_device()
            assert Path(dest).is_relative_to(self.area)
            values = {'/etc/mayos-linux-release': b'0.5.4\n', '/var/lib/dpkg/status': b'Package: nothing\n',
                      '/boot/mayos-linux': b'kernel input fixture',
                      f'/usr/lib/modules/{ABI}/modules.dep': self.deps.encode(),
                      f'/usr/lib/modules/{ABI}/{DEP}': b'dep bytes',
                      f'/usr/lib/modules/{ABI}/{FUSE}': b'fuse bytes'}
            write(Path(dest), values[source])
        elif kind == 'cp':
            assert a[1:4] == ['--sparse=always','--reflink=auto','--']
            assert Path(a[-2]) == self.root and Path(a[-1]).is_relative_to(self.area)
            write(Path(a[-1]),b'\xde'+self.raw[1:] if self.copy_bad else self.raw)
        elif kind == str(self.sdk/'wimlib-imagex') and a[1] == 'capture':
            assert a[4:] == ['MayOS','--solid','--solid-compress=LZMS','--solid-chunk-size=32MiB',
                             '--threads=2','--no-acls']
            assert {p.name for p in Path(a[2]).iterdir()} == {'root.img'}
            assert (Path(a[2])/'root.img').read_bytes() == self.raw
            _, self.packed = fixture_esd(Path(a[3]),FIXTURE_BYTES,FIXTURE_BLOCK)
        elif kind == 'sh' and a[1] == str(self.tree/'linux/installed/esd/compile.sh'):
            assert (Path(a[2])/'esd-map.h').is_file()
            assert set(kwargs['env']) == {'PATH','LC_ALL','TZ','WIMLIB_TREE','DEV_PREFIX'}
            if self.decoder_kind != 'missing':
                tool = write(Path(a[2])/'mayos-esd', decoder_fixture(self.decoder_kind == 'dynamic'))
                tool.chmod(0o500)
        elif kind == sys.executable and a[1].endswith('/scripts/linux_installer_renderer.py'):
            write(Path(a[3]), b'renderer fixture')
        elif kind == 'mksquashfs':
            assert a[3:] == ['-noappend','-one-file-system','-all-root','-comp','zstd','-processors','4',
                             '-b','256K','-no-progress']
            write(Path(a[2]), b'zstd stand-in, not compressed media')
        elif kind == 'grub-script-check':
            staged = Path(a[1]).parents[2]
            self.staged = {p.relative_to(staged).as_posix():p.read_bytes()
                           for p in staged.rglob('*') if p.is_file()}
            raise StopBeforeGRUB
        else:
            raise AssertionError(f'Never execute or simulate a storage/ISO command: {a}')
        return SimpleNamespace(returncode=0)

    def popen(self,args,**kwargs):
        a = list(map(str,args)); self.commands.append(a)
        if a[0] == str(self.sdk/'wimlib-imagex'):
            assert a[1:] == ['extract',a[2],'1','/root.img','--to-stdout']
            origin = 'wimlib'
        else:
            assert Path(a[0]).name == 'mayos-esd' and a[1:] == ['--verify-stdout',a[2]]
            origin = 'decoder'
        raw = self.raw
        if self.stream_bad == origin:
            raw = b'x'+raw[1:]
        return InertStream(raw)

    def stage_menu(self, grub):
        write(grub/'menu.cfg',b'set gfxmode=auto,existing\n')
        (grub.parents[1]/'licenses').mkdir()
        if self.mix:
            write(grub.parents[1]/'system.squashfs',b'never accept this')
 
    def tempdir(self,*args,**kwargs):
        self.creations += 1
        assert kwargs['dir'] == self.area
        return REAL_TMP(*args,**kwargs)

    def call(self,*args,valid_esd=True):
        options = ['builder', '--root-image', str(self.root), '--busybox', str(self.busybox),
                   '--output', str(self.out), '--grub-efi-modules', str(self.grub_efi),
                   '--grub-bios-modules', str(self.grub_bios), *args]
        if '--payload-format' in args and 'esd' in args and valid_esd:
            options.extend(['--esd-sdk',str(self.sdk),'--esd-root-sha256',sha(self.raw),
                            '--esd-sdk-sha256',esd.digest(self.sdk_lock)])
        try:
            with ExitStack() as st:
                for obj, name, val in [
                    (builder, 'ROOT', self.tree),(builder, 'stage_menu', self.stage_menu),
                    (esd, 'ROOT_BYTES', FIXTURE_BYTES),(esd, 'CHUNK', FIXTURE_BLOCK),
                    (sys,'argv', options),(esd.shutil,'which',lambda *x,**kw: '/fixture/gcc'),
                    (esd.shutil,'disk_usage',lambda _: SimpleNamespace(free=6<<30)),
                    (subprocess,'check_output',self.check_output),
                    (subprocess,'run',self.run),(subprocess,'Popen',self.popen),
                    (tempfile,'TemporaryDirectory',self.tempdir),
                ]:
                    st.enter_context(patch.object(obj,name,val))
                st.enter_context(redirect_stdout(io.StringIO()))
                st.enter_context(redirect_stderr(io.StringIO()))
                builder.main()
        finally:
            assert not self.out.exists() and not self.out.with_suffix('.iso.sha256').exists()


class InertStream:
    def __init__(self,raw):
        self.stdout = io.BytesIO(raw)
    def __enter__(self):
        return self
    def __exit__(self,*args):
        self.stdout.close()
    def wait(self):
        return 0
    def kill(self):
        return None


class StageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = REAL_TMP(prefix='d69-stage-')
        self.addCleanup(self.tmp.cleanup)
        self.area = Path(self.tmp.name)
        self.fx = Fixture(self.area)

    def esd(self,*args,**kwargs):
        return self.fx.call('--payload-format','esd',*args,**kwargs)

    def early(self, exc, pattern, *args, **kwargs):
        with self.assertRaisesRegex(exc, pattern):
            self.esd(*args,**kwargs)
        self.assertEqual(self.fx.creations,0)
        self.assertFalse(any('capture' in cmd or cmd[0] == 'mksquashfs' for cmd in self.fx.commands))

    def test_default_real_entry_retains_squashfs_and_original_init(self):
        with self.assertRaises(StopBeforeGRUB):
            self.fx.call()
        media = self.fx.staged
        init = parse_initrd(media['boot/mayos-installer-initrd'])
        self.assertEqual(init['init'][1], STOCK_INIT)
        self.assertNotIn('bin/mayos-esd', init)
        self.assertNotIn('pinned-root.sha256', init)
        self.assertNotIn('install.esd',media)
        self.assertIn('system.squashfs',media)
        self.assertEqual(init['modules/order'][1],b'')
        self.assertEqual(media['root.sha256'],(sha(self.fx.raw)+'\n').encode())
        self.assertFalse(any('capture' in cmd for cmd in self.fx.commands))

    def test_explicit_esd_real_entry_couples_container_initrd_root_and_fuse(self):
        with self.assertRaises(StopBeforeGRUB):
            self.esd()
        media = self.fx.staged
        init = parse_initrd(media['boot/mayos-installer-initrd'])
        self.assertIn('install.esd',media)
        self.assertNotIn('system.squashfs',media)
        self.assertEqual(init['bin/mayos-esd'],(0o500,decoder_fixture()))
        self.assertEqual(init['pinned-root.sha256'],(0o400,media['root.sha256']))
        self.assertEqual(media['root.sha256'],(sha(self.fx.raw)+'\n').encode())
        self.assertEqual(init['modules/order'][1],b'001.ko\n002.ko\n')
        self.assertEqual(init['modules/001.ko'][1],b'dep bytes')
        self.assertEqual(init['modules/002.ko'][1],b'fuse bytes')
        self.assertEqual(media['install'],b'iso-install')
        self.assertEqual(media['disk.py'],b'disk.py')
        self.assertEqual(media['installer.py'],b'installer.py')
        self.assertIn(b'Upgrade installed MayOS Linux64',media['boot/grub/grub.cfg'])
        self.assertIn(b'(graphical)',media['boot/grub/grub.cfg'])
        self.assertNotIn('drivers.sha256',media)
        self.assertIn('licenses/esd/LGPL-2.1',media)
        self.assertFalse(any(cmd[0]=='mksquashfs' for cmd in self.fx.commands))
        for check in ('extract','--verify-stdout'):
            self.assertTrue(any(check in cmd for cmd in self.fx.commands))
        self.assertEqual(self.fx.root.read_bytes(),self.fx.raw)

    def test_missing_explicit_sdk_or_hardware_blocks_before_staging(self):
        self.early(SystemExit,'2',valid_esd=False)
        self.early(SystemExit,'2','--hardware')
        with self.assertRaises(SystemExit):
            self.fx.call('--esd-root-sha256',TEST_SHA)
        self.assertEqual(self.fx.creations,0)

    def test_conflicting_format_argument_cannot_fall_back(self):
        self.early(SystemExit,'2','--payload-format','squashfs',valid_esd=False)
        with self.assertRaises(SystemExit):
            self.fx.call('--payload-format','squashfs','--payload-format','esd',valid_esd=False)
        self.assertEqual(self.fx.creations,0)

    def test_root_pin_guards_before_staging(self):
        write(self.fx.root, b'x'+self.fx.raw[1:])
        self.early(ValueError,'root SHA-256 mismatch')

    def test_stale_or_extra_sdk_member_guards_before_staging(self):
        mod = write(self.fx.sdk/'untracked.h',b'fixture')
        self.early(ValueError,'unlocked or changed ESD SDK member')
        mod.unlink()
        write(self.fx.sdk/'sysroot/include/sha2.h',b'not locked')
        self.early(ValueError,'unlocked or changed ESD SDK member')

    def test_stale_reviewed_init_rejected_before_staging(self):
        write(self.fx.tree/'linux/installed/iso-init',STOCK_INIT+b'# changed\n')
        self.early(ValueError,'unreviewed ESD base init')

    def test_builtin_rejects_without_mount_or_fallback(self):
        self.fx.mode='builtin\n'
        self.early(SystemExit,'2')

    def test_fresh_root_machine_id_not_empty(self):
        self.fx.machine_id='33'
        self.early(SystemExit,'2')

    def test_fuse_missing_or_cyclic_rejects_before_staging(self):
        self.fx.deps = f'{DEP}:\n'
        self.early(ValueError,'ESD requires one modular Debian FUSE')
        self.fx.deps = f'{FUSE}: {DEP}\n{DEP}: {FUSE}\n'
        self.early(ValueError,'dependency is missing or invalid')

    def test_stale_copy_refused_before_metadata_or_capture(self):
        self.fx.copy_bad=True
        with self.assertRaisesRegex(ValueError,'root SHA-256 mismatch'):
            self.esd()
        self.assertFalse(any('capture' in cmd or cmd[0]=='mksquashfs' for cmd in self.fx.commands))

    def test_existing_integrity_and_edition_gates_precede_capture(self):
        self.fx.firefox=True
        with self.assertRaisesRegex(ValueError,'contains Firefox'):
            self.esd()
        self.fx.firefox=False
        self.fx.edition=b'hardware-v1\n'
        with self.assertRaisesRegex(ValueError,'edition mismatch'):
            self.esd()
        self.assertFalse(any('capture' in cmd or cmd[0]=='mksquashfs' for cmd in self.fx.commands))

    def test_wrong_wimlib_never_captures_or_falls_back(self):
        self.fx.version=b'wimlib-imagex 1.14.40'
        self.early(ValueError,'wimlib 1.14.4')

    def test_decoder_absent_not_static_or_stream_mismatch_are_fatal(self):
        for how,result in [('missing','missing ESD decoder'),('dynamic','runtime linker')]:
            self.fx.decoder_kind=how
            with self.assertRaisesRegex(ValueError,result):
                self.esd()
        self.fx.decoder_kind='good'
        for which in ('wimlib','decoder'):
            self.fx.stream_bad=which
            with self.assertRaisesRegex(ValueError,'root stream does not match'):
                self.esd()
        self.assertFalse(any(cmd[0] in ('mksquashfs','grub-script-check') for cmd in self.fx.commands))

    def test_mixed_stage_does_not_reach_grub(self):
        self.fx.mix=True
        with self.assertRaisesRegex(ValueError,'mixed or duplicate payloads'):
            self.esd()
        self.assertFalse(any(cmd[0] in ('mksquashfs','grub-script-check') for cmd in self.fx.commands))

    def test_paired_init_only_accepts_esd_media_and_preserves_unmodified_installer_tail(self):
        modified = esd.init_for_esd(STOCK_INIT)
        self.assertEqual(REAL_RUN(['/bin/sh','-n'],input=modified).returncode,0)
        anchor = b"[ -f /payload/root.img ] || stop"
        self.assertEqual(modified[modified.index(anchor):], STOCK_INIT[STOCK_INIT.index(anchor):])
        self.assertIn(b'cmp -s /pinned-root.sha256 /media/root.sha256',modified)
        self.assertNotIn(b'mount -t squashfs',modified)
        media = self.area/'predicates'
        media.mkdir()
        start = modified.decode().index('if [ -f /media/MAYOS_LINUX64_INSTALLER ]')
        finish = modified.decode().index('; then',start)
        run = modified.decode()[start+3:finish].replace('/media/',str(media)+'/')
        def accepted():
            return REAL_RUN(['/bin/sh','-c',run]).returncode==0
        write(media/'install.esd',b'inert media predicate bytes')
        self.assertFalse(accepted())
        write(media/'MAYOS_LINUX64_INSTALLER',b'0.5.4\n')
        self.assertTrue(accepted())
        write(media/'system.squashfs',b'mixed media')
        self.assertFalse(accepted())
        (media/'system.squashfs').unlink()
        (media/'system.squashfs').symlink_to('no-file')
        self.assertFalse(accepted())
        (media/'system.squashfs').unlink()
        orig = (media/'install.esd').rename(media/'real')
        (media/'install.esd').symlink_to(orig)
        self.assertFalse(accepted())

    def test_historical_fixed_header_geometry_48_blocks(self):
        container, packed = fixture_esd(self.area/'profile.only',esd.ROOT_BYTES,esd.CHUNK)
        line = (f'Full Path = "/"\nFull Path = "/root.img"\nWIM_RESHDR_FLAG_SOLID\n'
                f'{esd.ROOT_BYTES} => {packed} bytes @ offset 208\nSolid offset = 0 bytes\n').encode()
        with patch.object(subprocess,'check_output',return_value=line):
            table = self.area/'map.h'
            self.assertEqual(esd.build_map(container,table,'inert',{}),esd.digest(container))
            data=table.read_text()
            self.assertIn('#define BLOCK_BYTES 33554432U',data)
            self.assertEqual(len(re.findall(r'^\{[0-9]+U,3U,',data,re.M)),48)
            raw=bytearray(container.read_bytes())
            struct.pack_into('<I',raw,208+16,0)
            container.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,'invalid ESD solid block'):
                esd.build_map(container,self.area/'invalid.h','inert',{})
            self.assertFalse((self.area/'invalid.h').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
