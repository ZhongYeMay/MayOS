#!/usr/bin/python3 -I
"""Prepare the owner's exact prior SEGA Miku personal-use image. Offline only.

No source image is bundled. This script does not choose, download, distribute,
or grant a license to any artwork and never changes a wallpaper preference.
"""
import argparse
import hashlib
import io
import os
from pathlib import Path
import secrets
import stat
import struct
import sys
import warnings
import zlib
from contextlib import contextmanager

ORIGINAL_BYTES = 1038995
ORIGINAL_SHA256 = "b3fc48f46ca7cae8f8dc36cbe437f657def20e4e58d586fd11f20ca927b18e51"
CACHE_BYTES = 3686412
CACHE_SHA256 = "8e981f62ebcbb5efad0583cf4840f26e48a03ee799dae6a5a61704cb592e590b"
PROFILE_MARKER = b"MayOS-Profile-v1\n"
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
FILENAME = "theme-7.mwb"


class Refused(ValueError):
    pass


@contextmanager
def opened(path, flags, *, directory=None):
    fd = os.open(path, flags, dir_fd=directory)
    try:
        yield fd
    finally:
        os.close(fd)


def ident(s):
    return s.st_dev, s.st_ino, s.st_uid, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def exact(fd, n, *, owner=None, read_only=False):
    before = os.fstat(fd)
    if (not stat.S_ISREG(before.st_mode) or before.st_size != n or
            (owner is not None and (before.st_uid != owner or before.st_nlink != 1 or before.st_mode & 0o077)) or
            (read_only and before.st_mode & 0o222)):
        raise Refused("File identity or permissions not accepted.")
    with os.fdopen(os.dup(fd), "rb") as stream:
        data = stream.read(n+1)
    if len(data) != n or ident(os.fstat(fd)) != ident(before):
        raise Refused("File changed during read.")
    return data


def approved_cache(source):
    with opened(source, READ) as fd:
        raw = exact(fd, ORIGINAL_BYTES)
    # Never even decode unapproved image bytes.
    if hashlib.sha256(raw).hexdigest() != ORIGINAL_SHA256:
        raise Refused("This is not the previously approved local image.")
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 32 << 20
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw), formats=("JPEG",)) as frame:
            if frame.format != "JPEG" or frame.size != (1920,1080) or getattr(frame, "n_frames",1) != 1:
                raise Refused("Unexpected image format or dimensions.")
            image = ImageOps.exif_transpose(frame).convert("RGB")
            if image.size != (1920,1080):
                raise Refused("Unexpected image orientation.")
            data = image.resize((1280,720), Image.Resampling.LANCZOS).tobytes("raw","BGRX")
    cache = b"MAYLOCAL" + struct.pack("<I",zlib.crc32(data)) + data
    if len(cache) != CACHE_BYTES or hashlib.sha256(cache).hexdigest() != CACHE_SHA256:
        raise Refused("Canonical bytes differ from prior verified theme. Nothing was installed; use the recorded decoder version.")
    return cache


def owned_dir(fd, uid, private=False):
    st = os.fstat(fd)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid or st.st_mode & (0o077 if private else 0o022):
        raise Refused("Not an owned MayOS profile directory.")


def confirmed_directory_link(fd, path, uid, *, directory=None):
    # A rename/replacement of the linked profile or theme directory must not
    # turn a successful write into a false 'ready' report. No path is reopened
    # for writes; this compares the final nofollow entry to the owned fd.
    owned_dir(fd, uid, private=True)
    opened_stat = os.fstat(fd)
    linked_stat = os.stat(path, dir_fd=directory, follow_symlinks=False)
    if ((opened_stat.st_dev, opened_stat.st_ino, opened_stat.st_uid, opened_stat.st_mode) !=
            (linked_stat.st_dev, linked_stat.st_ino, linked_stat.st_uid, linked_stat.st_mode)):
        raise Refused("The MayOS profile or theme library moved during preparation.")


def confirmed_profile(fd, uid):
    owned_dir(fd, uid, private=True)
    with opened(".mayos-profile-enabled",READ,directory=fd) as mark:
        if exact(mark,len(PROFILE_MARKER),owner=uid) != PROFILE_MARKER:
            raise Refused("The target is not a MayOS user profile.")


def put_once(parent, cache, uid):
    try:
        with opened(FILENAME, READ, directory=parent) as fd:
            old = exact(fd,CACHE_BYTES,owner=uid,read_only=True)
        if old != cache:
            raise Refused("Slot 7 already contains a different theme; no overwrite.")
        return "already ready"
    except FileNotFoundError:
        pass
    name = ".miku-incoming-" + secrets.token_hex(12)
    fd = os.open(name,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_CLOEXEC|os.O_NOFOLLOW,0o600,dir_fd=parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(cache)
            stream.flush()
            os.fchmod(stream.fileno(),0o400)
            os.fsync(stream.fileno())
        # Create final name without ever replacing an existing import.
        os.link(name,FILENAME,src_dir_fd=parent,dst_dir_fd=parent,follow_symlinks=False)
    finally:
        os.unlink(name,dir_fd=parent)
    os.fsync(parent)
    return "prepared"


def prepare(source, profile):
    uid = os.getuid()
    if (not uid or uid != os.geteuid() or not Path(profile).is_absolute() or
            len(os.fsencode(profile)) > 250):
        raise Refused("Run as the ordinary MayOS user with an absolute profile path up to 250 bytes.")
    # Refuse wrong file/decoder before creating even a new library directory.
    cache = approved_cache(source)
    with opened(profile, DIR) as pfd:
        confirmed_profile(pfd, uid)
        try:
            os.mkdir("theme-library",0o700,dir_fd=pfd)
            os.fsync(pfd)
        except FileExistsError:
            pass
        with opened("theme-library",DIR,directory=pfd) as tfd:
            owned_dir(tfd,uid,private=True)
            result = put_once(tfd,cache,uid)
            # Same private read-only, exact bytes and single hardlink as the
            # actual theme loader. Re-check both target directory identities
            # while the descriptors are still open, before reporting readiness.
            with opened(FILENAME,READ,directory=tfd) as final:
                if exact(final,CACHE_BYTES,owner=uid,read_only=True) != cache:
                    raise Refused("Prepared cache changed before final verification.")
            confirmed_directory_link(tfd,"theme-library",uid,directory=pfd)
            confirmed_profile(pfd,uid)
            confirmed_directory_link(pfd,profile,uid)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image",type=Path,help="Your previously obtained, authorized local original.")
    parser.add_argument("--profile",type=Path,required=True,help="Existing MayOS user profile directory.")
    parser.add_argument("--personal-use",action="store_true",
                        help="Confirm you have the right to use this artwork locally; not redistribution authority.")
    args = parser.parse_args()
    if not args.personal_use:
        parser.error("Explicitly confirm your authorized local personal use.")
    try:
        result = prepare(args.image,args.profile)
    except (OSError,ValueError,ImportError,Warning,MemoryError) as error:
        print("Preparation refused. Existing theme and preferences are not overwritten.",file=sys.stderr)
        if isinstance(error,Refused):
            print(str(error),file=sys.stderr)
        return 1
    print("Miku (slot 7):",result,". New-install preference applies when selected; no existing selection changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
