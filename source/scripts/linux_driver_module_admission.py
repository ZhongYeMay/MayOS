#!/usr/bin/python3 -I
"""Private release preflight: authenticate a co-supplied .ko, never load it.

Policy inputs MUST be out-of-band release records from the chosen authenticated
kernel build, not files obtained from the module or its removable medium.
"""
import argparse
import ctypes
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tempfile
import zlib

MAX = 96 << 20
TRAILER = b"~Module signature appended~\n"
HASH = re.compile(r"[0-9a-f]{64}\Z")
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


class Rejected(ValueError):
    pass


def read(path, limit):
    with os.fdopen(os.open(path, READ), "rb") as f:
        a = os.fstat(f.fileno())
        if not stat.S_ISREG(a.st_mode) or not 0 < a.st_size <= limit:
            raise Rejected("expected bounded regular file")
        raw = f.read(limit + 1)
        b = os.fstat(f.fileno())
        if len(raw) != a.st_size or (a.st_size, a.st_mtime_ns, a.st_ctime_ns) != (b.st_size, b.st_mtime_ns, b.st_ctime_ns):
            raise Rejected("changed input")
        return raw


def unpack(name, raw):
    if name.endswith(".ko"):
        return raw
    if name.endswith(".ko.xz"):
        d = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 << 20)
        data = d.decompress(raw, max_length=MAX+1)
    elif name.endswith(".ko.gz"):
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        data = d.decompress(raw, MAX+1)
    elif name.endswith(".ko.zst"):
        # Accept one bounded canonical frame; no helpers or threads from media.
        lib = ctypes.CDLL("/usr/lib/x86_64-linux-gnu/libzstd.so.1")
        size = ctypes.c_size_t
        for sym, ret, args in (
            ("ZSTD_findFrameCompressedSize", size, [ctypes.c_void_p, size]),
            ("ZSTD_getFrameContentSize", ctypes.c_ulonglong, [ctypes.c_void_p, size]),
            ("ZSTD_decompress", size, [ctypes.c_void_p, size, ctypes.c_void_p, size]),
            ("ZSTD_isError", ctypes.c_uint, [size]),
        ):
            fn = getattr(lib, sym)
            fn.restype, fn.argtypes = ret, args
        if lib.ZSTD_findFrameCompressedSize(raw, len(raw)) != len(raw):
            raise Rejected("invalid or concatenated zstd frame")
        expected = lib.ZSTD_getFrameContentSize(raw, len(raw))
        if not 0 < expected <= MAX:
            raise Rejected("unbounded/unknown zstd size")
        buf = ctypes.create_string_buffer(expected)
        n = lib.ZSTD_decompress(buf, expected, raw, len(raw))
        if lib.ZSTD_isError(n) or n != expected:
            raise Rejected("zstd decode")
        return buf.raw
    else:
        raise Rejected("unsupported module container")
    if len(data) > MAX or not d.eof or d.unused_data:
        raise Rejected("overlong, incomplete or concatenated module stream")
    return data


def split_signed(raw):
    if not raw.endswith(TRAILER) or len(raw) < 12+len(TRAILER):
        raise Rejected("no kernel module signature")
    end = len(raw)-len(TRAILER)-12
    header = raw[end:end+12]
    if header[:8] != b"\0\0\x02\0\0\0\0\0":
        raise Rejected("unsupported Linux signature trailer")
    size = int.from_bytes(header[8:], "big")
    if not 0 < size < min(1 << 20, end):
        raise Rejected("invalid detached signature length")
    return raw[:end-size], raw[end-size:end]


def vermagic(elf):
    # Extract fixed ELF64 section table only. No code, loader or symbol resolution.
    if (len(elf) < 64 or elf[:7] != b"\x7fELF\x02\x01\x01" or
            struct.unpack_from("<HHI", elf, 16) != (1, 62, 1)):
        raise Rejected("not a little-endian ELF64 x86-64 relocatable Linux module")
    table = struct.unpack_from("<Q", elf, 40)[0]
    ent, qty, strings = struct.unpack_from("<HHH", elf, 58)
    if ent != 64 or not 1 <= strings < qty <= 8192 or table < 64 or table + qty*ent > len(elf):
        raise Rejected("invalid/unsupported section table")
    def sh(i):
        return struct.unpack_from("<IIQQQQIIQQ", elf, table+i*ent)
    def content(section, maximum):
        off, n = section[4:6]
        if n == 0 or n > maximum or off+n > len(elf):
            raise Rejected("section out of range")
        return elf[off:off+n]
    strings_hdr = sh(strings)
    if strings_hdr[1] != 3:
        raise Rejected("invalid section string table")
    names = content(strings_hdr, 2 << 20)
    infos = []
    for i in range(qty):
        sec = sh(i)
        if sec[0] >= len(names):
            raise Rejected("invalid section name")
        if names.startswith(b".modinfo\0", sec[0]):
            if sec[1] != 1:
                raise Rejected("invalid module metadata")
            infos.append(content(sec, 2 << 20))
    if len(infos) != 1:
        raise Rejected("expected one .modinfo")
    if not infos[0].endswith(b"\0"):
        raise Rejected("unterminated module metadata")
    vals = [entry[9:] for entry in infos[0].split(b"\0") if entry.startswith(b"vermagic=")]
    if len(vals) != 1:
        raise Rejected("missing/duplicate vermagic")
    return vals[0].decode("ascii")


def verify(module, policy_path, certificate):
    policy = json.loads(read(policy_path, 4096))
    if type(policy) is not dict or set(policy) != {"format", "machine", "release", "vermagic", "cert_pem_sha256"}:
        raise Rejected("invalid policy schema")
    release, magic = policy["release"], policy["vermagic"]
    if (policy["format"] != "MayOS/module-admission/1" or policy["machine"] != "x86_64" or
            not isinstance(release, str) or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.+-]{0,79}", release) or
            not isinstance(magic, str) or not re.fullmatch("[ -~]{1,240}", magic) or
            not magic.startswith(release + " ") or not isinstance(policy["cert_pem_sha256"], str) or
            not HASH.fullmatch(policy["cert_pem_sha256"])):
        raise Rejected("unsupported ABI/policy")
    cert = read(certificate, 1 << 20)
    chash = hashlib.sha256(cert).hexdigest()
    if chash != policy["cert_pem_sha256"] or cert.count(b"-----BEGIN CERTIFICATE-----") != 1 or b"PRIVATE KEY" in cert:
        raise Rejected("unexpected signer certificate")
    raw = read(module, MAX)
    binary = unpack(Path(module).name, raw)
    payload, sig = split_signed(binary)
    with tempfile.TemporaryDirectory(prefix="mayos-module-check-") as tmp:
        temp = Path(tmp)
        pem, body, signature = temp/"signer.pem", temp/"payload.ko", temp/"signature.der"
        for dest, data in ((pem, cert), (body, payload), (signature, sig)):
            dest.write_bytes(data)
        # -nointern forces the signer to the one supplied/pinned certificate;
        # do not trust the CMS's certificate(s) or the host's CA store.
        cmd = ["/usr/bin/openssl", "cms", "-verify", "-binary", "-inform", "DER",
               "-in", str(signature), "-content", str(body), "-nointern", "-certfile", str(pem),
               "-CAfile", str(pem), "-no-CApath", "-no-CAstore", "-partial_chain", "-purpose", "any",
               "-out", str(temp/"verified.ko")]
        p = subprocess.run(cmd, check=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=20, cwd=temp,
                           env={"LC_ALL": "C", "OPENSSL_CONF": "/dev/null"})
        if p.returncode or read(temp/"verified.ko", MAX) != payload:
            raise Rejected("untrusted signature or authenticated bytes do not match the module")
    if vermagic(payload) != magic:  # Preserve terminal spaces present in Linux vermagic.
        raise Rejected("full kernel vermagic mismatch")
    return {"format":"MayOS/module-admission-result/1", "machine":"x86_64", "release":release,
            "module_bytes_sha256":hashlib.sha256(raw).hexdigest(),
            "uncompressed_module_sha256":hashlib.sha256(binary).hexdigest(),
            "signer_pem_sha256":chash, "full_vermagic_match":True,
            "kernel_load":"NOT_TESTED", "symbol_crcs_dependencies":"NOT_TESTED", "device":"NOT_TESTED"}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("module", type=Path)
    p.add_argument("--trusted-policy", type=Path, required=True, dest="policy")
    p.add_argument("--trusted-kernel-certificate", type=Path, required=True, dest="certificate")
    args = p.parse_args()
    try:
        receipt = verify(args.module, args.policy, args.certificate)
    except (ValueError, KeyError, AttributeError, OSError, struct.error, subprocess.TimeoutExpired,
            zlib.error, lzma.LZMAError, RecursionError, TypeError):
        raise SystemExit("REFUSED: module, trusted policy, signer or environment did not validate")
    print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
