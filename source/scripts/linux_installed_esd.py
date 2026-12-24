"""Private fresh-root ESD backend. Nothing is fetched or mounted by this module."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess

MIB = 1 << 20
ROOT_BYTES = 1536 * MIB
CHUNK = 32 * MIB
INIT_SHA = '00b071517e8e3e1bd2e59b7d146c25307b28997c5d36a7ac977e3b916e167296'
VENDORED = {
    'compile.sh': 'd149b49e78a270c49ba439619cb72fb3ddf5f37e1524b8c68698f53a3b0e135d',
    'esd-root.c': 'b23679c835ab020447026ef1b5292dc3efb43ef871212bca13c5737155df1c0d',
}
LICENSE_FILES = ('libmd-dev.txt', 'libfuse3-dev.txt', 'libwim-dev.txt', 'GPL-3', 'LGPL-3', 'LGPL-2.1')
SDK_FILES = {
    'wimlib-imagex', 'wimlib/include/wimlib.h', 'wimlib/.libs/libwim.a',
    'sysroot/include/fuse3/fuse.h', 'sysroot/include/sha2.h',
    'sysroot/lib/x86_64-linux-gnu/libfuse3.a', 'sysroot/lib/x86_64-linux-gnu/libmd.a',
    *(f'licenses/{name}' for name in LICENSE_FILES),
}
SHA_RE = re.compile(r'[0-9a-f]{64}')
MEMBER_RE = re.compile(r'[a-zA-Z0-9_.+-]+(?:/[a-zA-Z0-9_.+-]+)*')
MODULE_RE = re.compile(r'kernel/(?:[a-zA-Z0-9_+-]+/)*[a-zA-Z0-9_+-]+\.ko(?:\.(?:xz|zst))?')
FUSE_RE = re.compile(r'kernel/fs/fuse/fuse\.ko(?:\.(?:xz|zst))?')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def regular(path):
    return stat.S_ISREG(path.lstat().st_mode)


def root_pin(source, expected):
    require(SHA_RE.fullmatch(expected or '') is not None, 'ESD requires a trusted root SHA-256')
    require(source.is_file() and regular(source) and source.stat().st_size == ROOT_BYTES,
            'ESD requires a fresh regular 1.5 GiB ext4 root')
    with source.open('rb') as f:
        f.seek(1024 + 56)
        require(f.read(2) == b'\x53\xef', 'ESD requires an ext4-formatted root')
    require(digest(source) == expected, 'ESD root SHA-256 mismatch')


def sdk_preflight(sdk, expected, recipe):
    require(os.geteuid() != 0 and os.uname().machine == 'x86_64',
            'build the private ESD as an ordinary x86-64 user')
    require(SHA_RE.fullmatch(expected or '') is not None, 'ESD requires an independent SDK lock SHA-256')
    lock = sdk / 'manifest.sha256'
    require(sdk.is_dir() and not sdk.is_symlink() and lock.is_file() and regular(lock),
            'missing locked ESD SDK')
    require(lock.stat().st_size <= 1 << 20 and digest(lock) == expected, 'ESD SDK lock mismatch')
    manifest = {}
    for line in lock.read_text(encoding='ascii').splitlines():
        value, sep, name = line.partition('  ')
        require(sep and SHA_RE.fullmatch(value) and MEMBER_RE.fullmatch(name)
                and not {'.', '..'}.intersection(Path(name).parts)
                and name not in manifest and name != lock.name, 'invalid ESD SDK lock entry')
        manifest[name] = value
    require(SDK_FILES <= manifest.keys(), 'missing required ESD SDK member')
    # Lock the complete dedicated directory, not just the primary header and archives.
    def unreadable(error):
        raise ValueError('unreadable ESD SDK directory') from error

    files = set()
    for folder, directories, names in os.walk(sdk, onerror=unreadable):
        require(not any((Path(folder) / name).is_symlink() for name in directories),
                'ESD SDK cannot contain symlinks')
        for name in names:
            path = Path(folder) / name
            relative = path.relative_to(sdk).as_posix()
            if relative == lock.name:
                continue
            require(relative in manifest and regular(path) and path.stat().st_size > 0
                    and digest(path) == manifest[relative], 'unlocked or changed ESD SDK member')
            files.add(relative)
    require(files == manifest.keys(), 'ESD SDK lock names missing members')
    for name, expected in VENDORED.items():
        path = recipe / name
        require(path.is_file() and regular(path) and digest(path) == expected, 'reviewed ESD decoder source mismatch')
    require(os.access(sdk / 'wimlib-imagex', os.X_OK) and shutil.which('gcc', path=os.defpath),
            'missing executable wimlib or local compiler')


def sdk_environment(sdk):
    return {'PATH': os.defpath, 'LC_ALL': 'C', 'TZ': 'UTC',
            'WIMLIB_TREE': str(sdk / 'wimlib'), 'DEV_PREFIX': str(sdk / 'sysroot')}


def verify_wimlib(sdk):
    version = subprocess.check_output([sdk / 'wimlib-imagex', '--version'],
                                      env=sdk_environment(sdk)).splitlines()
    require(version and version[0].startswith(b'wimlib-imagex')
            and re.search(rb'(?<![0-9.])1\.14\.4(?![0-9.])', version[0]), 'require locked wimlib 1.14.4')


def fuse_closure(dependencies):
    candidates = [p for p in dependencies if FUSE_RE.fullmatch(p)]
    require(len(candidates) == 1, 'ESD requires one modular Debian FUSE driver')
    ordered = {}
    active = set()

    def visit(path):
        require(MODULE_RE.fullmatch(path) and path in dependencies and path not in active,
                'ESD FUSE module dependency is missing or invalid')
        if path in ordered:
            return
        active.add(path)
        for dep in dependencies[path].split():
            visit(dep)
        active.remove(path)
        ordered[path] = None

    visit(candidates[0])
    return tuple(ordered)


# Only an ordinary Debian boot kernel, its exact package alias and corresponding
# kernel metadata can establish that no loadable FUSE object is needed.
DEBIAN_ABI_RE = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+[a-zA-Z0-9.+_~-]*-amd64')
FUSE_BUILTIN = 'kernel/fs/fuse/fuse.ko'
FUSE_PROBE_PATHS = tuple(FUSE_BUILTIN + suffix for suffix in ('', '.xz', '.zst', '.gz'))
FUSE_BASENAME_RE = re.compile(r'fuse\.ko(?:\.[a-zA-Z0-9]+)?')


def bzimage_abi(kernel):
    require(0x240 <= len(kernel) <= 64 * MIB
            and kernel[0x1fe:0x200] == b'\x55\xaa' and kernel[0x202:0x206] == b'HdrS'
            and struct.unpack_from('<H', kernel, 0x236)[0] & 1,
            'ESD requires an actual Debian x86-64 boot kernel')
    start = 0x200 + struct.unpack_from('<H', kernel, 0x20e)[0]
    end = kernel.find(b'\0', start, min(len(kernel), start + 1024, 65536))
    require(0x240 <= start < end, 'missing ESD boot kernel ABI')
    version = kernel[start:end].split()
    require(version and re.fullmatch(DEBIAN_ABI_RE.pattern.encode('ascii'), version[0]),
            'unrecognized ESD boot kernel ABI')
    return version[0].decode('ascii')


def config_symbol(config, name):
    active = name + b'='
    inactive = b'# ' + name + b' is not set'
    found = [line for line in config.splitlines() if line.startswith(active) or line == inactive]
    require(len(found) == 1, 'missing or ambiguous Debian kernel config symbol: ' + name.decode('ascii'))
    return found[0][len(active):] if found[0].startswith(active) else b'n'


def verified_fuse_modules(abi, boot, package_kernel, config, builtin, modinfo, dependencies, present):
    """Resolve the root-pinned Debian kernel's actual FUSE implementation, never assume one."""
    require(DEBIAN_ABI_RE.fullmatch(abi) is not None and boot == package_kernel
            and bzimage_abi(boot) == abi, 'ESD boot kernel and Debian module tree ABI/alias mismatch')
    release = re.match(r'[0-9]+\.[0-9]+\.[0-9]+', abi)[0].encode('ascii')
    headers = re.findall(rb'^# Linux/x86 ([^ \r\n]+) Kernel Configuration$', config, re.MULTILINE)
    require(headers == [release], 'ESD kernel config does not match the packaged Debian release')
    fuse_mode = config_symbol(config, b'CONFIG_FUSE_FS')
    require(fuse_mode in (b'y', b'm') and config_symbol(config, b'CONFIG_DEVTMPFS') == b'y',
            'ESD requires explicit FUSE support and devtmpfs in the Debian kernel config')
    require(builtin and modinfo and modinfo.endswith(b'\0'),
            'ESD requires the matching Debian modules.builtin and builtin modinfo')
    builtin_fuse = [path for path in builtin.decode('ascii').splitlines()
                    if FUSE_BASENAME_RE.fullmatch(Path(path).name)]
    builtin_info = [entry for entry in modinfo.split(b'\0') if entry.startswith(b'fuse.')]
    require(dependencies, 'ESD requires a nonempty generated Debian modules.dep')
    indexed = [path for path in dependencies if FUSE_BASENAME_RE.fullmatch(Path(path).name)]
    referenced = {path for values in dependencies.values() for path in values.split()
                  if FUSE_BASENAME_RE.fullmatch(Path(path).name)}
    present = tuple(present)
    if fuse_mode == b'y':
        required_aliases = (b'fuse.alias=devname:fuse', b'fuse.alias=char-major-10-229')
        require(builtin_fuse == [FUSE_BUILTIN] and all(builtin_info.count(a) == 1 for a in required_aliases),
                'ESD built-in FUSE lacks the matching Debian builtin entry and device aliases')
        require(not indexed and not referenced and not present, 'conflicting built-in and loadable FUSE drivers')
        return ()
    require(not builtin_fuse and not builtin_info, 'conflicting modular and built-in FUSE metadata')
    paths = fuse_closure(dependencies)
    require(indexed == [paths[-1]] and referenced <= {paths[-1]} and present == (paths[-1],),
            'ESD modular FUSE file and module index disagree')
    return paths


def init_for_esd(original):
    """Adapt the exact reviewed base init without changing the default initrd."""
    require(hashlib.sha256(original).hexdigest() == INIT_SHA, 'unreviewed ESD base init')
    stock_match = b'[ -s /media/system.squashfs ]; then'
    esd_match = (b'[ -s /media/install.esd ] && [ ! -L /media/install.esd ] &&\n'
                 b'               [ ! -e /media/system.squashfs ] && [ ! -L /media/system.squashfs ]; then')
    require(original.count(stock_match) == 1, 'unrecognized installation media check')
    result = original.replace(stock_match, esd_match, 1)
    begin = result.index(b'mount -t squashfs ')
    finish = result.index(b'[ -f /payload/root.img ]', begin)
    read_only = b"""[ -c /dev/fuse ] && [ -x /bin/mayos-esd ] ||
    stop 'MayOS ESD: the verified decoder or FUSE is unavailable.'
[ -f /media/root.sha256 ] && [ ! -L /media/root.sha256 ] &&
    /bin/busybox cmp -s /pinned-root.sha256 /media/root.sha256 ||
    stop 'MayOS ESD: root checksum record mismatch. Installation refused.'
printf 'MayOS ESD: checking compressed system before mounting...\\n'
/bin/mayos-esd &
esd_pid=$!
for retry in $(seq 1 300); do
    if [ -f /payload/root.img ]; then break; fi
    kill -0 "$esd_pid" 2>/dev/null || stop 'MayOS ESD: cannot open verified payload. Installation refused.'
    sleep 1
done
"""
    return result[:begin] + read_only + result[finish:]


def c_bytes(raw):
    return '{' + ','.join(str(n) for n in raw) + '}'


def build_map(esd, header, wimlib, env):
    """The fixed 208-byte, single-file 32 MiB LZMS profile from the reviewed C-ESD recipe."""
    size = esd.stat().st_size
    require(regular(esd) and 224 < size < ROOT_BYTES, 'unexpected ESD size')
    count = ROOT_BYTES // CHUNK
    with esd.open('rb') as f:
        raw = f.read(208)
        require(raw[:8] == b'MSWIM\0\0\0' and struct.unpack_from('<II', raw, 8) == (208, 0xe00)
                and struct.unpack_from('<HHI', raw, 40) == (1, 1, 1), 'not a one-image ESD')
        require(struct.unpack('<QII', f.read(16)) == (ROOT_BYTES, CHUNK, 3), 'not the 1.5 GiB solid LZMS profile')
        lengths = struct.unpack(f'<{count}I', f.read(count * 4))
        parts = []
        for length in lengths:
            offset = f.tell()
            require(0 < length <= CHUNK and offset + length < size, 'invalid ESD solid block')
            block = f.read(length)
            require(len(block) == length, 'truncated ESD solid block')
            parts.append(f'{{{offset}U,{length}U,{c_bytes(hashlib.sha256(block).digest())}}}')
        packed = f.tell() - 208
    info = subprocess.check_output([wimlib, 'dir', esd, '1', '--detailed'], env=env)
    require(info.count(b'Full Path') == 2 and b'"/root.img"' in info
            and info.count(b'WIM_RESHDR_FLAG_SOLID') == 1
            and f'{ROOT_BYTES} => {packed} bytes @ offset 208'.encode() in info
            and re.search(rb'Solid offset\s*= 0 bytes', info), 'unexpected ESD solid image layout')
    lock = digest(esd)
    header.write_text(f'#define BLOCK_BYTES {CHUNK}U\n#define ESD_BYTES {size}U\n'
                      f'static const unsigned char image_hash[32]={c_bytes(bytes.fromhex(lock))};\n'
                      'static const struct {unsigned offset,size;unsigned char sha[32];} parts[]={\n'
                      + ',\n'.join(parts) + '\n};\n', encoding='ascii')
    return lock


def verify_stream(args, expected, env):
    checksum = hashlib.sha256()
    size = 0
    with subprocess.Popen(args, stdout=subprocess.PIPE, env=env) as proc:
        for block in iter(lambda: proc.stdout.read(MIB), b''):
            size += len(block)
            if size > ROOT_BYTES:
                proc.kill()
                raise ValueError('ESD root readback exceeds its fixed size')
            checksum.update(block)
        require(proc.wait() == 0 and size == ROOT_BYTES and checksum.hexdigest() == expected,
                'ESD root stream does not match the fresh root pin')


def static_amd64(tool):
    require(tool.is_file() and regular(tool) and 64 <= tool.stat().st_size < 2*MIB
            and os.access(tool, os.X_OK), 'missing ESD decoder')
    raw = tool.read_bytes()
    require(raw[:7] == b'\x7fELF\x02\x01\x01' and struct.unpack_from('<HH', raw, 16) == (2, 62),
            'ESD decoder must be static x86-64 ELF')
    table, = struct.unpack_from('<Q', raw, 32)
    length, count = struct.unpack_from('<HH', raw, 54)
    require(table >= 64 and length == 56 and 0 < count < 64 and table + length*count <= len(raw),
            'invalid ESD decoder program header')
    segments = {struct.unpack_from('<I', raw, table + i*length)[0] for i in range(count)}
    require(1 in segments and not segments.intersection((2, 3)), 'ESD decoder cannot use a runtime linker')
    return raw


@dataclass(frozen=True)
class VerifiedESD:
    container: Path
    container_sha256: str
    root_sha256: str
    decoder: bytes
    init: bytes


def prepare(root_dir, work, sdk, recipe, root_sha, original_init):
    # root_dir is newly created and the only file must be the independently pinned root.img.
    require(set(p.name for p in root_dir.iterdir()) == {'root.img'}, 'ESD capture must contain only root.img')
    root_pin(root_dir / 'root.img', root_sha)
    env = sdk_environment(sdk)
    wimlib = sdk / 'wimlib-imagex'
    esd = work / 'install.esd'
    # Exact one-file capture command from the verified private C-ESD workflow.
    subprocess.run([wimlib, 'capture', root_dir, esd, 'MayOS', '--solid', '--solid-compress=LZMS',
                    '--solid-chunk-size=32MiB', '--threads=2', '--no-acls'], env=env, check=True)
    esd_digest = build_map(esd, work / 'esd-map.h', wimlib, env)
    verify_stream([wimlib, 'extract', esd, '1', '/root.img', '--to-stdout'], root_sha, env)
    subprocess.run(['sh', recipe / 'compile.sh', work], env=env, check=True)
    tool = work / 'mayos-esd'
    decoder = static_amd64(tool)
    verify_stream([tool, '--verify-stdout', esd], root_sha, env)
    require(digest(esd) == esd_digest and tool.read_bytes() == decoder, 'ESD inputs changed after readback')
    return VerifiedESD(esd, esd_digest, root_sha, decoder, init_for_esd(original_init))


def add_payload(stage, verified, sdk):
    target = stage / 'install.esd'
    require(not any(os.path.lexists(stage / name) for name in ('install.esd', 'system.squashfs')),
            'ESD media cannot contain mixed or duplicate payloads')
    require(digest(verified.container) == verified.container_sha256, 'ESD container changed before staging')
    target.hardlink_to(verified.container)
    require(regular(target) and digest(target) == verified.container_sha256, 'ESD staging readback mismatch')
    licenses = stage / 'licenses' / 'esd'
    licenses.mkdir()
    for name in LICENSE_FILES:
        shutil.copyfile(sdk / 'licenses' / name, licenses / name)
