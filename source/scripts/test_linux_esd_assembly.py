#!/usr/bin/env python3
"""Read-only CLI regression for early ESD dual-boot assembly checks."""
from contextlib import ExitStack, redirect_stderr
import io
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import linux_installed_iso as builder

VIRTUAL = Path('/__mayos_assembly_preflight_fixture__')
BOOTSTRAP = VIRTUAL / 'repo/linux/installed'
ROOT_IMG = VIRTUAL / 'fresh/root.img'
OUTPUT = VIRTUAL / 'out/owned-private.iso'
SDK = VIRTUAL / 'sdk'
BUSYBOX = VIRTUAL / 'busybox'
EFI = VIRTUAL / 'custom-grub/x86_64-efi'
BIOS = VIRTUAL / 'custom-grub/i386-pc'
TOOLS = ("grub-script-check", "grub-mkimage", "grub-file", "grub-mkrescue",
         "xorriso", "mformat", "mmd", "mcopy")
ABI = '6.12.122+deb13-amd64'


class ReadyForStaging(Exception):
    pass


class Inputs:
    def __init__(self):
        self.files = {
            ROOT_IMG: builder.esd_backend.ROOT_BYTES,
            BUSYBOX: 128, EFI/'moddep.lst': 25,
            BIOS/'moddep.lst': 25, BIOS/'boot.img': 512,
        }
        self.dirs = {OUTPUT.parent, EFI, BIOS}
        self.opaque_existing = set()
        self.unreadable = set()
        self.missing_tools = set()
        self.fuse_error = None
        self.called = []
        self.stderr = io.StringIO()

    def cwd_path(self, path):
        assert path.is_absolute() and path.is_relative_to(VIRTUAL), path
        return path

    def stat(self, path, **kw):
        self.cwd_path(path)
        assert path in self.files, path
        return SimpleNamespace(st_size=self.files[path])

    def read(self, path):
        assert path == BOOTSTRAP/'iso-init', path
        return b'fixture init, paired-byte validation is tested separately'

    def check_output(self, args, **kw):
        assert args[:2] == ['debugfs', '-R'] and args[3] == ROOT_IMG, args
        records = {
            'cat /boot/mayos-kernel-mode': 'debian',
            'stat /etc/machine-id': 'Inode: 8 Type: regular Mode: 0644\nUser: 0 Group: 0 Size: 0\n',
            'ls -p /usr/lib/modules': f'/12/040755/0/0/{ABI}//\n',
            f'cat /usr/lib/modules/{ABI}/modules.dep': 'kernel/lib/test.ko:\n'
        }
        self.called.append(args[2])
        return records[args[2]]

    def forbid(self, *a, **kw):
        raise AssertionError(f'host mutation or real subprocess requested: {a!r}')

    def stage(self, *a, **kw):
        assert kw.get('dir') == OUTPUT.parent, kw
        self.called.append('stage requested, not executed')
        raise ReadyForStaging()

    def which(self, tool, **kw):
        assert tool in TOOLS, tool
        self.called.append('tool:' + tool)
        return None if tool in self.missing_tools else '/fixture/tool/' + tool

    def read_fuse(self, image, module_tree, dependencies):
        assert image == ROOT_IMG and module_tree.endswith(ABI) and dependencies
        self.called.append('FUSE gate')
        if self.fuse_error:
            raise ValueError(self.fuse_error)
        return ()

    def call(self, *, payload='esd'):
        self.stderr.seek(0)
        self.stderr.truncate()
        self.called.clear()
        argv = ['builder', '--root-image', str(ROOT_IMG), '--busybox', str(BUSYBOX),
                '--output', str(OUTPUT), '--grub-efi-modules', str(EFI),
                '--grub-bios-modules', str(BIOS)]
        if payload is not None:
            argv += ['--payload-format', payload]
        if payload == 'esd':
            argv += ['--esd-sdk', str(SDK), '--esd-sdk-sha256', 'a'*64,
                     '--esd-root-sha256', 'b'*64]
        stub = builder.esd_backend
        with ExitStack() as s:
            replacements = (
                (sys, 'argv', argv), (builder, 'ROOT', VIRTUAL/'repo'),
                (Path, 'resolve', self.cwd_path), (Path, 'is_symlink', lambda _: False),
                (Path, 'is_dir', lambda p: self.cwd_path(p) in self.dirs),
                (Path, 'is_file', lambda p: self.cwd_path(p) in self.files),
                (Path, 'exists', lambda p: self.cwd_path(p) in self.files or p in self.opaque_existing),
                (Path, 'stat', self.stat), (Path, 'read_bytes', self.read),
                (Path, 'open', self.forbid), (Path, 'write_bytes', self.forbid),
                (Path, 'mkdir', self.forbid), (Path, 'hardlink_to', self.forbid),
                (os, 'access', lambda p, mode: self.cwd_path(p) in self.files and p not in self.unreadable),
                (shutil, 'disk_usage', lambda p: SimpleNamespace(free=6<<30)),
                (shutil, 'which', self.which), (subprocess, 'check_output', self.check_output),
                (subprocess, 'run', self.forbid), (subprocess, 'Popen', self.forbid),
                (tempfile, 'TemporaryDirectory', self.stage),
                (stub, 'sdk_preflight', lambda *a: self.called.append('SDK pin')),
                (stub, 'init_for_esd', lambda data: self.called.append('paired init')),
                (stub, 'root_pin', lambda *a: self.called.append('root pin')),
                (stub, 'verify_wimlib', lambda *a: self.called.append('codec version')),
                (stub, 'prepare', self.forbid),
                (builder, 'read_esd_fuse_modules', self.read_fuse),
            )
            for owner,key,replacement in replacements:
                # Methods are Python functions, not already-bound methods:
                # pathlib must pass the Path instance for each virtual call.
                if owner is Path and key in {'resolve','stat','read_bytes'}:
                    method = replacement
                    replacement = lambda path,*a,_method=method,**kw: _method(path,*a,**kw)
                s.enter_context(patch.object(owner,key,replacement))
            s.enter_context(redirect_stderr(self.stderr))
            builder.main()


class TestAssemblyPreflight(unittest.TestCase):
    def setUp(self):
        self.fx=Inputs()

    def refuse(self, message, *, after_pin=True):
        with self.assertRaises(SystemExit) as stopped:
            self.fx.call()
        self.assertEqual(stopped.exception.code,2)
        self.assertIn(message,self.fx.stderr.getvalue())
        self.assertNotIn('stage requested, not executed',self.fx.called)
        if after_pin:
            self.assertIn('FUSE gate',self.fx.called)
            self.assertIn('root pin',self.fx.called)

    def test_missing_optical_writer_stops_before_staging(self):
        self.fx.missing_tools={'xorriso'}
        self.refuse('ESD media assembly tools missing: xorriso')

    def test_all_missing_mtools_dependencies_reported(self):
        self.fx.missing_tools={'mcopy','mformat','mmd'}
        self.refuse('ESD media assembly tools missing: mformat, mmd, mcopy')

    def test_grub_checker_is_required(self):
        self.fx.missing_tools={'grub-script-check'}
        self.refuse('ESD media assembly tools missing: grub-script-check')

    def test_empty_efi_module_index(self):
        self.fx.files[EFI/'moddep.lst']=0
        self.refuse('readable GRUB UEFI x86-64 module directory and index')

    def test_nonexistent_bios_module_directory(self):
        self.fx.dirs.remove(BIOS)
        self.refuse('readable GRUB BIOS i386-pc module directory and index')

    def test_truncated_bios_does_not_progress(self):
        self.fx.files[BIOS/'boot.img']=439
        self.refuse('GRUB BIOS boot.img of at least 440 bytes')

    def test_missing_busybox_is_not_deferred(self):
        del self.fx.files[BUSYBOX]
        self.refuse('readable, nonempty BusyBox input')

    def test_unreadable_busybox_is_not_deferred(self):
        self.fx.unreadable.add(BUSYBOX)
        self.refuse('readable, nonempty BusyBox input')

    def test_all_present_custom_paths_reach_preexisting_stage_boundary(self):
        with self.assertRaises(ReadyForStaging):
            self.fx.call()
        self.assertEqual([x for x in self.fx.called if x.startswith('tool:')],
                         ['tool:'+tool for tool in TOOLS])
        self.assertTrue(self.fx.called[-1].startswith('stage requested'))

    def test_fuse_failure_still_fails_before_assembly_checks(self):
        self.fx.fuse_error='fixture rejected by existing FUSE gate'
        with self.assertRaisesRegex(ValueError,'existing FUSE gate'):
            self.fx.call()
        self.assertFalse(any(x.startswith('tool:') for x in self.fx.called))
        self.assertNotIn('stage requested, not executed',self.fx.called)

    def test_existing_output_stop_is_not_displaced(self):
        self.fx.opaque_existing.add(OUTPUT)
        self.refuse('choose a new output file',after_pin=False)
        self.assertEqual(self.fx.called,[])

    def test_implicit_and_explicit_squashfs_do_not_use_esd_check(self):
        self.fx.missing_tools=set(TOOLS)
        for mode in (None,'squashfs'):
            with self.subTest(mode=mode), self.assertRaises(ReadyForStaging):
                self.fx.call(payload=mode)
            self.assertEqual(self.fx.called,['stage requested, not executed'])


if __name__ == '__main__':
    unittest.main()
