#!/usr/bin/env python3
"""D77 regression: real D76 metadata, inert host tool calls, no root or media."""
import functools
import io
import os
from pathlib import Path
import re
import shlex
import struct
import tarfile
from types import SimpleNamespace
import unittest

import linux_installed_esd as esd
import test_linux_installed_esd as d69


@functools.lru_cache(maxsize=1)
def load_d76(directory):
    package = directory / 'linux-image-6.12.122+deb13-amd64_6.12.122-1_amd64.deb'
    assert package.stat().st_size == 108794644
    assert esd.digest(package) == '0a8bcdd2e6177a15a3226a1e0e51b9b2d1d7b8f7a4c803fbcf934534f94350f1'
    bundle = directory / 'selected-package-members'
    result = {}
    for key, name, digest in (
        ('vmlinuz', 'vmlinuz-6.12.122+deb13-amd64', '13ded5fca1b02fa7d147024193ada49840330bbd75383be2559ad0d68a49a04b'),
        ('config', 'config-6.12.122+deb13-amd64', '16df549cbe0ee7192599493a86ca7606994888e5c10f71285ad2def4d744c6f8'),
        ('builtin', 'modules.builtin', '5c745acb1c47f9e1813ec33ebfdec34518398b92dac249f4c8bb70df15cfcdcb'),
        ('modinfo', 'modules.builtin.modinfo', '3cade706e4d71972fbfd806b630fd0dbec2f5bb4a71bc292fb1c23a592bc2e3d'),
    ):
        result[key] = (bundle / name).read_bytes()
        assert d69.sha(result[key]) == digest
    # Passive archive metadata read in Python. Do not run dpkg or extract a root.
    with package.open('rb') as f:
        assert f.read(8) == b'!<arch>\n'
        payload = None
        while head := f.read(60):
            assert len(head) == 60 and head[-2:] == b'\x60\n'
            name = head[:16].decode('ascii').strip()
            size = int(head[48:58])
            if name == 'data.tar.xz':
                assert size == 108686664
                payload = f.read(size)
                assert len(payload) == size
                break
            f.seek(size + (size % 2), 1)
        assert payload is not None
    prefix = 'usr/lib/modules/6.12.122+deb13-amd64/'
    with tarfile.open(fileobj=io.BytesIO(payload), mode='r:xz') as f:
        paths = [m.name.removeprefix('./').removeprefix(prefix)
                 for m in f if m.isfile() and m.name.removeprefix('./').startswith(prefix + 'kernel/')
                 and re.search(r'\.ko(?:\.(?:xz|zst|gz))?$', m.name)]
    assert len(paths) == len(set(paths)) == 4230 and not any(esd.FUSE_RE.fullmatch(p) for p in paths)
    result['module_paths'] = tuple(paths)
    return result


def dummy_kernel(abi):
    raw = bytearray(2048)
    raw[0x1fe:0x200] = b'\x55\xaa'
    raw[0x202:0x206] = b'HdrS'
    struct.pack_into('<H', raw, 0x20e, 0x200)
    struct.pack_into('<H', raw, 0x236, 1)
    version = (abi + ' isolated fixture\0').encode()
    raw[0x400:0x400+len(version)] = version
    return bytes(raw)


class FuseAwareFixture(d69.Fixture):
    def __init__(self, area):
        super().__init__(area)
        self.abi = d69.ABI
        self.boot = self.package_boot = dummy_kernel(self.abi)
        self.config = b'# Linux/x86 6.12.121 Kernel Configuration\nCONFIG_FUSE_FS=m\nCONFIG_DEVTMPFS=y\n'
        self.builtin = b'kernel/lib/ordinary-fixture.ko\n'
        self.modinfo = b'fixture.name=ordinary\0'
        self.probed = {d69.FUSE}
        self.stat_unknown = False
        self.stat_kind = b'regular'
        self.staged_config = None

    def check_output(self, args, **kwargs):
        a = list(map(str, args))
        if a[0:2] == ['debugfs', '-R']:
            modules = f'/usr/lib/modules/{self.abi}'
            overrides = {
                'ls -p /usr/lib/modules': f'/12/040755/0/0/{self.abi}//\n',
                f'cat {modules}/modules.dep': self.deps,
                f'cat {modules}/modules.builtin': self.builtin,
                f'cat {modules}/modules.builtin.modinfo': self.modinfo,
                'cat /boot/mayos-linux': self.boot,
                f'cat /boot/vmlinuz-{self.abi}': self.package_boot,
                f'cat /boot/config-{self.abi}': (self.staged_config
                         if self.staged_config is not None and Path(a[3]) != self.root else self.config),
            }
            if a[2] in overrides:
                self.commands.append(a)
                value = overrides[a[2]]
                return value if kwargs.get('text') or isinstance(value, bytes) else value.encode()
        return super().check_output(args, **kwargs)

    def run(self, args, **kwargs):
        a = list(map(str, args))
        if a[0:2] == ['debugfs', '-R']:
            if a[2].startswith('stat /usr/lib/modules/'):
                self.commands.append(a)
                prefix = f'/usr/lib/modules/{self.abi}/'
                path = a[2].removeprefix('stat ')
                assert path.startswith(prefix)
                rel = path.removeprefix(prefix)
                assert rel in esd.FUSE_PROBE_PATHS
                if self.stat_unknown:
                    return SimpleNamespace(stdout=b'debugfs: indeterminate response\n')
                if rel in self.probed:
                    return SimpleNamespace(stdout=b'Inode: 46   Type: ' + self.stat_kind + b'    Mode:  0644\n')
                return SimpleNamespace(stdout=path.encode() + b': File not found by ext2_lookup \n')
            if a[2].startswith('dump '):
                _, source, dest = shlex.split(a[2])
                prefix = f'/usr/lib/modules/{self.abi}/'
                values = {'/boot/mayos-linux': self.boot, prefix + 'modules.dep': self.deps.encode(),
                          prefix + d69.FUSE: b'fuse bytes', prefix + d69.DEP: b'dep bytes'}
                if source in values:
                    self.commands.append(a)
                    assert Path(dest).is_relative_to(self.area)
                    d69.write(Path(dest), values[source])
                    return SimpleNamespace(returncode=0)
        return super().run(args, **kwargs)


class BuiltinTests(unittest.TestCase):
    def setUp(self):
        tmp = d69.REAL_TMP(prefix='d77-stage-')
        self.addCleanup(tmp.cleanup)
        self.fx = FuseAwareFixture(Path(tmp.name))

    def esd(self, *args):
        return self.fx.call('--payload-format', 'esd', *args)

    def early(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.esd()
        self.assertEqual(self.fx.creations, 0)
        self.assertFalse(any('capture' in c or c[0] == 'mksquashfs' for c in self.fx.commands))

    def use_d76(self):
        loc = os.environ.get('MAYOS_TEST_D76')
        if not loc:
            self.skipTest('D76 signed local package evidence not supplied')
        f = load_d76(Path(loc))
        self.fx.abi = '6.12.122+deb13-amd64'
        self.fx.boot = self.fx.package_boot = f['vmlinuz']
        self.fx.config,self.fx.builtin,self.fx.modinfo = f['config'],f['builtin'],f['modinfo']
        self.fx.probed = set()
        # Real .deb lacks a generated depmod index. Test the full CLI with a
        # small inert non-FUSE index; check the real inventory separately.
        self.fx.deps = 'kernel/lib/isolated-unused-fixture.ko:\n'
        return f

    def test_d76_genuine_presence_and_builtin_data(self):
        f = self.use_d76()
        self.assertEqual(esd.bzimage_abi(f['vmlinuz']), self.fx.abi)
        actual = dict.fromkeys(f['module_paths'],'')
        self.assertEqual(len(actual),4230)
        with self.assertRaisesRegex(ValueError,'ESD requires one modular Debian FUSE driver'):
            esd.fuse_closure(actual)
        self.assertEqual(esd.verified_fuse_modules(self.fx.abi,f['vmlinuz'],f['vmlinuz'],f['config'],
                                                   f['builtin'],f['modinfo'],actual,()),())

    def test_d76_genuine_builtin_passes_both_host_gates(self):
        self.use_d76()
        with self.assertRaises(d69.StopBeforeGRUB):
            self.esd()
        media = self.fx.staged
        init = d69.parse_initrd(media['boot/mayos-installer-initrd'])
        self.assertEqual(init['modules/order'][1],b'')
        self.assertFalse(any(n.endswith('.ko') for n in init))
        self.assertEqual(init['init'][1],esd.init_for_esd(d69.STOCK_INIT))
        self.assertIn(b'[ -c /dev/fuse ] && [ -x /bin/mayos-esd ]',init['init'][1])
        self.assertNotIn('system.squashfs',media)
        self.assertIn('install.esd',media)
        cmd='cat /boot/config-'+self.fx.abi
        calls=[a for a in self.fx.commands if len(a)>3 and a[2]==cmd]
        self.assertEqual(len(calls),2)
        self.assertEqual(Path(calls[0][3]),self.fx.root)
        self.assertEqual(Path(calls[1][3]).name,'root.img')

    def test_unknown_disabled_or_duplicate_config_never_eligible(self):
        good = self.fx.config
        for val,error in (
            (good.replace(b'CONFIG_FUSE_FS=m\n',b''),'missing or ambiguous'),
            (good.replace(b'CONFIG_FUSE_FS=m',b'# CONFIG_FUSE_FS is not set'),'explicit FUSE support'),
            (good+b'CONFIG_FUSE_FS=y\n','missing or ambiguous'),
            (good.replace(b'CONFIG_DEVTMPFS=y',b'CONFIG_DEVTMPFS=m'),'explicit FUSE support'),
        ):
            self.fx.config=val
            self.early(error)

    def test_builtin_requires_exact_entry_and_device_aliases(self):
        self.use_d76()
        paths,info=self.fx.builtin,self.fx.modinfo
        for builtin,modinfo,error in (
            (b'',info,'matching Debian modules.builtin'),
            (paths.replace(b'kernel/fs/fuse/fuse.ko\n',b''),info,'builtin entry and device aliases'),
            (paths,info.replace(b'fuse.alias=devname:fuse\0',b''),'builtin entry and device aliases'),
            (paths,info.replace(b'fuse.alias=char-major-10-229\0',b''),'builtin entry and device aliases'),
            (paths,info.rstrip(b'\0'),'matching Debian modules.builtin'),
        ):
            self.fx.builtin,self.fx.modinfo=builtin,modinfo
            self.early(error)

    def test_builtin_never_trusts_conflicting_indexed_or_unindexed_module(self):
        self.use_d76()
        prior=self.fx.deps
        self.fx.deps=''
        self.early('nonempty generated Debian modules.dep')
        for deps,probed in (
            (prior+f'{d69.FUSE}:\n',set()),
            (prior+'updates/vendor/fuse.ko.xz:\n',set()),
            (prior+f'kernel/lib/stale.ko: {d69.FUSE}\n',set()),
            (prior,{d69.FUSE+'.gz'}),
            (prior,{d69.FUSE+'.xz'}),
        ):
            self.fx.deps,self.fx.probed=deps,probed
            self.early('conflicting built-in and loadable')

    def test_module_mode_rejects_inconsistent_builtin_or_file_index(self):
        good=self.fx.builtin
        self.fx.builtin+=b'kernel/fs/fuse/fuse.ko\n'
        self.early('conflicting modular and built-in')
        self.fx.builtin=good
        self.fx.probed=set()
        self.early('module index disagree')
        self.fx.probed={d69.FUSE}
        prior=self.fx.deps
        self.fx.deps+='updates/vendor/fuse.ko:\n'
        self.early('module index disagree')
        self.fx.deps=prior+'kernel/lib/stale.ko: updates/vendor/fuse.ko\n'
        self.early('module index disagree')

    def test_unrecognized_stat_failure_does_not_mean_absent(self):
        self.use_d76()
        self.fx.stat_unknown=True
        self.early('cannot determine whether a Debian FUSE module')
        self.fx.stat_unknown=False
        self.fx.probed={d69.FUSE}
        self.fx.stat_kind=b'symlink'
        self.early('not a regular file')

    def test_boot_alias_and_ABI_and_config_release_must_match(self):
        self.use_d76()
        real=self.fx.boot
        self.fx.package_boot=real[:-1]+bytes([real[-1]^1])
        self.early('ABI/alias mismatch')
        self.fx.package_boot=real
        self.fx.config=self.fx.config.replace(b'# Linux/x86 6.12.122 Kernel Configuration',
                                              b'# Linux/x86 6.12.121 Kernel Configuration')
        self.early('config does not match')
        self.use_d76()
        self.fx.abi=d69.ABI
        self.early('ABI/alias mismatch')

    def test_stage_rechecks_instead_of_reusing_first_gate_result(self):
        self.use_d76()
        self.fx.staged_config=self.fx.config.replace(b'CONFIG_FUSE_FS=y\n',b'')
        with self.assertRaisesRegex(ValueError,'missing or ambiguous'):
            self.esd()
        self.assertTrue(any('capture' in c for c in self.fx.commands))
        self.assertFalse(any(c[0]=='grub-script-check' for c in self.fx.commands))

    def test_default_zstd_never_reads_esd_kernel_evidence(self):
        self.fx.config=b'untrusted placeholder'
        self.fx.probed=set()
        self.fx.stat_unknown=True
        with self.assertRaises(d69.StopBeforeGRUB):
            self.fx.call()
        self.assertTrue(any(c[0]=='mksquashfs' for c in self.fx.commands))
        self.assertFalse(any(len(c)>2 and ('modules.builtin' in c[2] or '/boot/config-' in c[2]
                                          or 'stat /usr/lib/modules' in c[2]) for c in self.fx.commands))
        self.assertEqual(d69.parse_initrd(self.fx.staged['boot/mayos-installer-initrd'])['init'][1],d69.STOCK_INIT)


def scoped_suite():
    d69.Fixture = FuseAwareFixture
    loader = unittest.defaultTestLoader
    # The old shell predicate test calls sh. This run deliberately keeps every
    # host tool inert; unchanged guest bytes are checked within the new tests.
    cases = [d69.StageTests(n) for n in loader.getTestCaseNames(d69.StageTests)
             if n != 'test_paired_init_only_accepts_esd_media_and_preserves_unmodified_installer_tail']
    return unittest.TestSuite(cases + list(loader.loadTestsFromTestCase(BuiltinTests)))


if __name__ == '__main__':
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(scoped_suite()).wasSuccessful())
