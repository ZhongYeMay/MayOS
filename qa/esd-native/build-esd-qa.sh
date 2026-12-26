#!/usr/bin/env bash
# D86: exact source → signed fresh MayOS Linux64 C-ESD QA ISO. No VM/upload.
set -euo pipefail
umask 077
export LC_ALL=C TZ=UTC
die() { printf '%s\n' "MayOS QA build rejected: $*" >&2; exit 2; }
if [[ ${1-} == --check-contract && $# == 1 ]]; then
  printf '%s\n' 'canonical Linux64 installed desktop and apps' \
    'fresh signed Debian trixie; pinned SDK, mmdebstrap, kernel and Fastfetch' \
    'locked new 1536 MiB ext4 → actual ESD/LZMS, stock release display policy and BIOS/UEFI catalogs' \
    'no VM, HP5, distribution, or artifact upload in the build helper'
  exit 0
fi
[[ $# == 1 && ${GITHUB_ACTIONS-} == true && ${GITHUB_REPOSITORY-} == ZhongYeMay/MayOS &&
   ${GITHUB_REF-} == refs/heads/ci/mayos-esd-native-qa && ${GITHUB_EVENT_NAME-} == push &&
   ${GITHUB_RUN_ATTEMPT-} == 1 && ${RUNNER_ENVIRONMENT-} == github-hosted &&
   ${RUNNER_OS-} == Linux && ${RUNNER_ARCH-} == X64 &&
   ${MAYOS_PUBLIC_QA_NO_EASTER_ART-} == 1 ]] || die 'reviewed CI entry point only'
[[ $(id -u) != 0 && $(uname -m) == x86_64 ]] || die 'ordinary x86-64 runner required'
[[ -n ${RUNNER_TEMP-} && -n ${GITHUB_WORKSPACE-} ]] || die 'missing runner owned paths'
temp=$(realpath -e -- "$RUNNER_TEMP")
work=$1
repo=$(realpath -e -- "$GITHUB_WORKSPACE")
src=$repo/source
qa=$repo/qa/esd-native
[[ $work == "$temp/mayos-native-qa" && ! -e $work && ! -L $work &&
   $src != / && -d $src && ! -L $src && -d $qa && ! -L $qa ]] || die 'only a fresh owned run directory'
grep -qx 'VERSION_ID="24.04"' /etc/os-release || die 'standard Ubuntu 24.04 runner expected'
[[ $(df -PB1 "$temp" | awk 'NR==2 {print $4}') -ge 12000000000 ]] || die 'insufficient scratch for the 32 GiB sparse test'
[[ ${MAYOS_QA_SOURCE_LOCK_SHA256-} == 944ebedf4fb0a65f12d0fe79c531587eeac02b80b0d281be31643389beca89e9 ]] || die 'wrong QA source lock'
/usr/bin/python3 -I -B "$qa/verify-source.py" "$repo" "$MAYOS_QA_SOURCE_LOCK_SHA256"

# Standard signed Noble tooling in this job's disposable VM only.
mkdir -m 0700 -- "$work"
mkdir -m 0700 -- "$work/records"
cat > "$work/ubuntu.list" <<'EOF'
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu noble main universe
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu noble-updates main universe
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://security.ubuntu.com/ubuntu noble-security main universe
EOF
apt_args=(-o "Dir::Etc::sourcelist=$work/ubuntu.list" -o Dir::Etc::sourceparts=- -o APT::Get::AllowUnauthenticated=false)
host_tools=(build-essential pkg-config rustc python3-pil fonts-noto-cjk fonts-dejavu-core ca-certificates
  curl gnupg gpgv xz-utils cpio zstd kmod e2fsprogs grub-common grub-pc-bin grub-efi-amd64-bin
  dosfstools mtools xorriso libx11-dev libxext-dev libxrandr-dev libxft-dev libcurl4-openssl-dev
  libjpeg-dev libjson-c-dev libpng-dev libwebp-dev libarchive-dev libxml2-dev libssl-dev
  qemu-system-x86 qemu-utils ovmf tesseract-ocr tesseract-ocr-eng tesseract-ocr-chi-sim
  perl libdpkg-perl distro-info-data python3-pyte
  xvfb xauth python3-gi gir1.2-gtk-3.0 libnotify-bin dbus-daemon x11-utils openbox xdotool thunar)
sudo -n apt-get "${apt_args[@]}" update
sudo -n env DEBIAN_FRONTEND=noninteractive apt-get "${apt_args[@]}" install -y --no-install-recommends "${host_tools[@]}"
for p in gcc rustc pkg-config gpg gpgv curl cpio zstd depmod mkfs.fat mcopy grub-mkstandalone grub-file grub-script-check xorriso e2fsck mke2fs debugfs qemu-system-x86_64 qemu-img tesseract Xvfb xvfb-run xauth dbus-run-session notify-send xwininfo xprop openbox xdotool thunar; do
  command -v "$p" >/dev/null || die "missing signed host input $p"
done
dpkg-query -W -f='${Package}\t${Version}\t${Architecture}\n' "${host_tools[@]}" > "$work/records/ubuntu-tools.tsv"
pkg-config --exists x11 xext xrandr xft libcurl libjpeg json-c libpng libwebp libarchive

# Real user-bus, real GTK, synthetic QA content. This blocks the build on failure.
# Use fresh disposable HOME/XDG/TMP, Xvfb without TCP, and a dedicated D-Bus
# session; do not touch a runner account's desktop, service names or settings.
notice_qa=$work/notification-preflight
mkdir -m 0700 -- "$notice_qa" "$notice_qa/home" "$notice_qa/runtime" "$notice_qa/temp"
/usr/bin/env -i HOME="$notice_qa/home" XDG_RUNTIME_DIR="$notice_qa/runtime" TMPDIR="$notice_qa/temp" \
    PATH=/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory \
    /usr/bin/timeout --kill-after=3 105 /usr/bin/xvfb-run -a -n 88 -s '-screen 0 1920x1080x24 -nolisten tcp' \
    /usr/bin/dbus-run-session -- /usr/bin/python3 -I -B "$qa/real-notification-session.py" "$src/linux/installed/notifications.py"

d=$work/debian
/usr/bin/python3 -I -B "$qa/signed-inputs.py" prepare "$d"

# Rebuild D74 from its authenticated package/source locks; newly built ELF/archives
# are independently locked, not falsely identified as the previous GCC 14 bytes.
sdk=$work/sdk
mkdir -p -- "$sdk"/{licenses,sysroot/include,sysroot/lib/x86_64-linux-gnu,wimlib/.libs} "$work/vendor" "$work/sdk-input"
for p in libfuse3-dev libmd-dev libwim-dev mmdebstrap; do
  mkdir -- "$work/sdk-input/$p"
  dpkg-deb -x "$d/$p.deb" "$work/sdk-input/$p"
done
mm=$work/sdk-input/mmdebstrap/usr/bin/mmdebstrap
mmtar=$work/sdk-input/mmdebstrap/usr/bin/mmtarfilter
# D87: the previously pinned mmdebstrap package includes its Python companion.
# Verify both exact extracted members before any execution; add only the
# companion to a private command-search directory, never the system PATH.
[[ -f $mm && ! -L $mm && -x $mm && -f $mmtar && ! -L $mmtar && -x $mmtar ]] || die 'missing exact mmdebstrap members'
[[ $(stat -c %s -- "$mm") == 403838 && $(stat -c %s -- "$mmtar") == 11453 ]] || die 'wrong mmdebstrap member length'
printf '%s  %s\n' \
  c8a55d9731e81c00a78db8824854a099adbdb516f83f88b6d546d4d17b03ea1a "$mm" \
  442b056aeb414aef0e33d59b6235623ca4d6072c62272508281d126cb3f3d957 "$mmtar" | sha256sum -c -
[[ -x /usr/bin/perl && -x /usr/bin/python3 ]] || die 'missing mmdebstrap interpreter'
/usr/bin/python3 -I -B -c 'import sys; raise SystemExit(sys.version_info < (3, 10))'
mm_bin=$work/mmdebstrap-companion
mkdir -m 0700 -- "$mm_bin"
install -m 0700 -- "$mmtar" "$mm_bin/mmtarfilter"
mm_path="$mm_bin:/usr/sbin:/usr/bin:/sbin:/bin"
verify_mm_companion() (
  # Include hidden entries so this isolated PATH directory has exactly one file.
  shopt -s nullglob dotglob
  [[ -d $mm_bin && ! -L $mm_bin && -O $mm_bin && $(stat -c %a -- "$mm_bin") == 700 ]] || die 'unsafe companion directory'
  entries=("$mm_bin"/*)
  [[ ${#entries[@]} == 1 && ${entries[0]} == "$mm_bin/mmtarfilter" ]] || die 'unexpected companion directory contents'
  [[ -f $mm_bin/mmtarfilter && ! -L $mm_bin/mmtarfilter && -O $mm_bin/mmtarfilter &&
     -x $mm_bin/mmtarfilter && $(stat -c %a -- "$mm_bin/mmtarfilter") == 700 &&
     $(stat -c %s -- "$mm_bin/mmtarfilter") == 11453 ]] || die 'unsafe companion copy'
  [[ -f $mm && ! -L $mm && -x $mm && $(stat -c %s -- "$mm") == 403838 ]] || die 'unexpected mmdebstrap executable'
  printf '%s  %s\n' \
    c8a55d9731e81c00a78db8824854a099adbdb516f83f88b6d546d4d17b03ea1a "$mm" \
    442b056aeb414aef0e33d59b6235623ca4d6072c62272508281d126cb3f3d957 "$mm_bin/mmtarfilter" | sha256sum -c -
  [[ $mm_path == "$mm_bin:/usr/sbin:/usr/bin:/sbin:/bin" &&
     $(/usr/bin/env -i PATH="$mm_path" /bin/sh -c 'command -v mmtarfilter') == "$mm_bin/mmtarfilter" &&
     $(/usr/bin/env -i PATH="$mm_path" /bin/sh -c 'command -v python3') == /usr/bin/python3 ]] || die 'wrong companion or interpreter resolution'
  [[ -x /usr/bin/perl && -x /usr/bin/python3 ]] || die 'missing mmdebstrap interpreter'
  /usr/bin/python3 -I -B -c 'import sys; raise SystemExit(sys.version_info < (3, 10))'
)
verify_mm_companion
/usr/bin/env -i PATH="$mm_path" LC_ALL=C "$mm_bin/mmtarfilter" --help >/dev/null
perl -c "$mm"
"$mm" --version | grep -F '1.5.7'
/usr/bin/python3 -I -B - "$d/wimlib_1.14.4.orig.tar.gz" "$work/vendor" <<'PY'
import hashlib, pathlib, sys, tarfile
src,dest=map(pathlib.Path,sys.argv[1:])
if hashlib.sha256(src.read_bytes()).hexdigest()!="3633db2b6c8b255eb86d3bf3df3059796bd1f08e50b8c9728c7eb66662e51300":
    raise SystemExit("signed source input changed")
with tarfile.open(src, "r:gz") as t:
    members=t.getmembers()
    if not members or any(m.name.split("/")[0]!="wimlib-1.14.4" for m in members):
        raise SystemExit("unexpected authenticated source tree")
    t.extractall(dest,members=members,filter="data")
PY
wim=$work/vendor/wimlib-1.14.4
(
  cd -- "$wim"
  env -u CFLAGS -u CXXFLAGS -u LDFLAGS ./configure --disable-shared --enable-static --without-ntfs-3g --without-fuse
  make -j2
)
install -m 0755 -- "$wim/wimlib-imagex" "$sdk/wimlib-imagex"
install -m 0644 -- "$wim/.libs/libwim.a" "$sdk/wimlib/.libs/libwim.a"
cp -R -- "$wim/include" "$sdk/wimlib/include"
fuse=$work/sdk-input/libfuse3-dev/usr
md=$work/sdk-input/libmd-dev/usr
cp -R -- "$fuse/include/fuse3" "$sdk/sysroot/include/fuse3"
for n in md2 md4 md5 ripemd rmd160 sha sha1 sha2 sha256 sha512; do
  install -m 0644 "$md/include/$n.h" "$sdk/sysroot/include/$n.h"
done
install -m 0644 "$fuse/lib/x86_64-linux-gnu/libfuse3.a" "$sdk/sysroot/lib/x86_64-linux-gnu/libfuse3.a"
install -m 0644 "$md/lib/x86_64-linux-gnu/libmd.a" "$sdk/sysroot/lib/x86_64-linux-gnu/libmd.a"
for p in libfuse3-dev libmd-dev libwim-dev; do
  install -m 0644 "$work/sdk-input/$p/usr/share/doc/$p/copyright" "$sdk/licenses/$p.txt"
done
for p in GPL-3 LGPL-3 LGPL-2.1; do
  install -m 0644 "/usr/share/common-licenses/$p" "$sdk/licenses/$p"
done
(
  cd -- "$sdk"
  test "$(find . -type l -print | wc -l)" = 0
  printf '%s  %s\n' \
    fdc0d8a2ae2b245d068ddcf84aa71c3513c28d64592166b508927da22467ff66 sysroot/lib/x86_64-linux-gnu/libfuse3.a \
    9e0c246d530c60b537f760b932dbcfa3d96f6f3108c8f7e4b275e85e62dac07f sysroot/lib/x86_64-linux-gnu/libmd.a | sha256sum -c -
  find . -type f ! -name manifest.sha256 -printf '%P\0' | sort -z | xargs -0 sha256sum -- > manifest.sha256
  sha256sum -c manifest.sha256 >/dev/null
  ./wimlib-imagex --version | grep -F 'wimlib-imagex 1.14.4'
)
sdk_sha=$(sha256sum "$sdk/manifest.sha256" | cut -d' ' -f1)

make -C "$src" -j2 PYTHON=/usr/bin/python3 MAYOS_PUBLIC_QA_NO_EASTER_ART=1 \
  linux-installed-desktop linux-installed-apps
desktop=$src/build/linux/mayos-desktop-installed
[[ -x $desktop && ! -e $src/build/cat_image.h ]] || die 'incorrect no-Easter build'
# Exercise the newly built unmodified ELF with an actual standalone GTK center
# and Openbox. An ordinary user and a new private bus/display/home are required.
# Isolate the stacking variable only. Compile the same source with the parent's
# exact, hash-checked x11.h, in a disposable copy. This ELF is never installed
# or part of any image. Its standalone result is an observation, not acceptance.
baseline_scope=$work/notification-stack-baseline
mkdir -m 0700 -- "$baseline_scope"
cp -a -- "$src" "$baseline_scope/source"
baseline_header="$baseline_scope/source/linux/installed/x11.h"
git -C "$repo" show 'bd7616bf772efb389ed3eb560977c275eb0fccd5:source/linux/installed/x11.h' > "$baseline_header"
printf '%s  %s\n' 93c8c951295278cba624e3bb5fb8ba871a9fe46957cbef6e28dcd7c2959ae8f1 "$baseline_header" | sha256sum -c --status -
make -C "$baseline_scope/source" -j2 PYTHON=/usr/bin/python3 MAYOS_PUBLIC_QA_NO_EASTER_ART=1 linux-installed-desktop
baseline_desktop=$baseline_scope/source/build/linux/mayos-desktop-installed
[[ -x "$baseline_desktop" && ! -L "$baseline_desktop" && ! -e "$baseline_scope/source/build/cat_image.h" ]] || die 'incorrect isolated baseline ELF'
if cmp -s -- "$baseline_desktop" "$desktop"; then die 'unchanged old and new desktop binary'; fi
notice_qa=$baseline_scope/session
mkdir -m 0700 -- "$notice_qa" "$notice_qa/home" "$notice_qa/runtime" "$notice_qa/temp"
/usr/bin/env -i HOME="$notice_qa/home" XDG_RUNTIME_DIR="$notice_qa/runtime" TMPDIR="$notice_qa/temp" \
    PATH=/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory \
    /usr/bin/timeout --kill-after=3 105 /usr/bin/xvfb-run -a -n 90 -s '-screen 0 1920x1080x24 -nolisten tcp' \
    /usr/bin/dbus-run-session -- /usr/bin/python3 -I -B "$qa/real-center-stack.py" --baseline "$baseline_desktop" "$src/linux/installed/notifications.py"

notice_qa=$work/notification-stack-preflight
mkdir -m 0700 -- "$notice_qa" "$notice_qa/home" "$notice_qa/runtime" "$notice_qa/temp"
/usr/bin/env -i HOME="$notice_qa/home" XDG_RUNTIME_DIR="$notice_qa/runtime" TMPDIR="$notice_qa/temp" \
    PATH=/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory \
    /usr/bin/timeout --kill-after=3 105 /usr/bin/xvfb-run -a -n 89 -s '-screen 0 1920x1080x24 -nolisten tcp' \
    /usr/bin/dbus-run-session -- /usr/bin/python3 -I -B "$qa/real-center-stack.py" "$desktop" "$src/linux/installed/notifications.py"

# Isolate the Files frame change from the previous production source (the
# separate historic notification comparison above is deliberately not reused).
# Both programs control a new disposable user bus/display and real Openbox /
# Thunar. The host Thunar is the signed Ubuntu package, not the Debian guest.
files_ab=$work/thunar-window-baseline
mkdir -m 0700 -- "$files_ab"
cp -a -- "$src" "$files_ab/source"
for header in focus_menu.h x11.h; do
  git -C "$repo" show "dc7f091ba2097eac8c947b389917edce138806c2:source/linux/installed/$header" > "$files_ab/source/linux/installed/$header"
done
printf '%s  %s\n' \
  6f5b852dca0073f9ead56cbedcb01491057f24d95925fa0da9386db9ca052b30 "$files_ab/source/linux/installed/focus_menu.h" \
  d77a5a55a133619cc2de55bc9a94e5cee9ed4b3b7ea4ad58a933b74514088ed6 "$files_ab/source/linux/installed/x11.h" | sha256sum -c --status -
make -C "$files_ab/source" -j2 PYTHON=/usr/bin/python3 MAYOS_PUBLIC_QA_NO_EASTER_ART=1 linux-installed-desktop
files_old=$files_ab/source/build/linux/mayos-desktop-installed
[[ -x "$files_old" && ! -L "$files_old" && ! -e "$files_ab/source/build/cat_image.h" ]] || die 'incorrect Files baseline ELF'
if cmp -s -- "$files_old" "$desktop"; then die 'no compiled Files frame change'; fi
# Refuse a different stock executable: signed Noble 4.18.8 uses a GObject
# role property (not gtk_window_set_role). Actual runtime role and PID are
# separately required. Its result is not evidence of installed trixie 4.20.2.
[[ $(dpkg-query -W -f='${Status} ${Version} ${Architecture}' thunar) == 'install ok installed 4.18.8-1build3 amd64' ]] || die 'unexpected Noble stock Thunar version'
printf '%s  %s\n' '1ddbb6dc8455c86a8f25a242f894cd708fed763093fe546ae4ed3b5744ba377b' /usr/bin/thunar | sha256sum -c --status -
files_rc=/etc/xdg/openbox/rc.xml
[[ -f "$files_rc" && ! -L "$files_rc" && "$(stat -c '%u:%g:%a:%h' -- "$files_rc")" == 0:0:644:1 ]] || die 'missing packaged stock Openbox rc'
# No separate desktop or test display is started in the user's installed guest; the
# two servers below are ephemeral private Xvfb instances in this disposable CI VM.
for variant in baseline revised; do
  if [[ $variant == baseline ]]; then
    flags=(--baseline); elf=$files_old; number=91
  else
    flags=(); elf=$desktop; number=92
  fi
  private=$work/thunar-window-session-$variant
  mkdir -m 0700 -- "$private" "$private/home" "$private/runtime" "$private/temp"
  /usr/bin/env -i HOME="$private/home" XDG_RUNTIME_DIR="$private/runtime" TMPDIR="$private/temp" \
    PATH=/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory \
    /usr/bin/timeout --kill-after=3 105 /usr/bin/xvfb-run -a -n "$number" -s '-screen 0 1920x1080x24 -nolisten tcp' \
    /usr/bin/dbus-run-session -- /usr/bin/python3 -I -B "$qa/real-thunar-window.py" "${flags[@]}" \
    "$elf" "$files_rc" "$src/linux/installed/openbox-thunar-config.py" "$src/linux/installed/thunar-place"
done

release=$(cat "$src/VERSION")
[[ $release == 0.5.4 ]] || die 'unreviewed source version'
root=$work/debian-root
rootimg=$work/native-root.img
bootcopy=$work/bootstrap-qa.sh
/usr/bin/python3 -I -B - "$src/linux/installed/bootstrap-root" "$bootcopy" <<'PY'
from pathlib import Path
import hashlib,sys
source,dest=map(Path,sys.argv[1:])
raw=source.read_bytes()
if hashlib.sha256(raw).hexdigest()!="4c753d9955088e7ddc620f7ccc46071335288bb6e1b8511433c5f43fa05ba1f5":
    raise SystemExit("canonical bootstrap contract changed")
before=b'exec mmdebstrap --mode=root --variant=minbase --architectures=amd64'
after=(b'packages+=,fastfetch=2.40.4+dfsg-1,linux-image-6.12.122+deb13-amd64=6.12.122-1\n'
       b'exec "$MAYOS_QA_MMDEBSTRAP" --keyring="$MAYOS_QA_TRIXIE_KEYRING" --mode=root --variant=minbase --architectures=amd64')
if raw.count(before)!=1: raise SystemExit("unexpected bootstrap invocation")
with dest.open("xb") as out: out.write(raw.replace(before,after))
PY
[[ ! -e $root && ! -L $root && ! -e $rootimg && ! -L $rootimg ]] || die 'fresh Debian root and image required'
# mmdebstrap prefers ./tarfilter if present, then looks up mmtarfilter.
# Start in the fresh companion-only directory and use the fixed search path
# just for the existing isolated bootstrap; do not change any host config.
(
  verify_mm_companion
  cd -- "$mm_bin"
  [[ ! -e ./tarfilter && ! -L ./tarfilter ]] || die 'unexpected local tarfilter override'
  sudo -n /usr/bin/env PATH="$mm_path" MAYOS_QA_MMDEBSTRAP="$mm" MAYOS_QA_TRIXIE_KEYRING="$d/trixie-all.gpg" \
    MAYOS_KERNEL=debian MAYOS_PINYIN=1 MAYOS_APT_MIRROR=https://deb.debian.org/debian \
    MAYOS_APT_SECURITY=https://security.debian.org/debian-security \
    /bin/bash -- "$bootcopy" "$root"
)
sudo -n /usr/bin/python3 -I -B "$qa/signed-inputs.py" prove-root "$d" "$root/var/lib/dpkg/status" "$root/usr/bin/fastfetch"
sudo -n env -u MAYOS_PORTABLE_PUBLIC_KEY -u MAYOS_FEATURE_PATCH_PUBLIC_KEY -- "$src/linux/installed/package-root" "$root" "$release" "$desktop" "$rootimg"
[[ -f $rootimg && ! -L $rootimg && $(stat -c '%s' "$rootimg") == 1610612736 ]] || die 'wrong fresh ext4 source'
sudo -n chown -- "$(id -u):$(id -g)" "$rootimg"
chmod 0400 "$rootimg"
root_sha=$(sha256sum "$rootimg" | cut -d' ' -f1)
/usr/bin/python3 -I -B "$qa/signed-inputs.py" prove-seat "$d" "$rootimg" "$root_sha"
/usr/bin/python3 -I -B "$qa/b6-release-gate.py" root "$src" "$rootimg"
for mod in mayos_devices.py mayos_portable.py portable_store.py deb_portable.py; do
  want=$(sha256sum "$src/linux/apps/$mod" | cut -d' ' -f1)
  got=$(debugfs -R "cat /usr/lib/mayos/apps/$mod" "$rootimg" | sha256sum | cut -d' ' -f1)
  [[ $got == "$want" ]] || die "staged source drift: $mod"
done
factory=$(debugfs -R 'cat /usr/share/mayos/wallpapers/mayos-factory-4k.png' "$rootimg" | sha256sum | cut -d' ' -f1)
[[ $factory == 149f9189cedb3ab8464f9121e5d9db65b2f21885b73f4d9e947ddd5e77ea119d ]] || die 'factory wallpaper drift'
busy=$work/busybox.static
sudo -n install -m 0755 "$root/usr/bin/busybox" "$busy"
iso=$work/MayOS-B6.iso
/usr/bin/python3 -B "$src/scripts/linux_installed_iso.py" \
  --root-image "$rootimg" --busybox "$busy" --output "$iso" \
  --payload-format esd --esd-sdk "$sdk" --esd-sdk-sha256 "$sdk_sha" \
  --esd-root-sha256 "$root_sha"
[[ $(sha256sum "$rootimg" | cut -d' ' -f1) == "$root_sha" && $(sha256sum "$sdk/manifest.sha256" | cut -d' ' -f1) == "$sdk_sha" ]] || die 'input changed during ESD build'
[[ ! -e $src/build/cat_image.h ]] || die 'installer rebuilt an excluded asset'
# D88: the reviewed ESD backend writes /install.esd, not /system.esd.
# Inspect the resulting medium, without reading host xorriso startup scripts.
xorriso -no_rc -indev "$iso" -report_el_torito plain > "$work/records/boot-catalog.txt" || die 'cannot read actual El Torito catalog'
xorriso -no_rc -sh_style_result off -indev "$iso" -find / -type f -exec echo -- > "$work/records/media-files.txt" || die 'cannot enumerate regular files on actual ISO'
cat "$work/records/boot-catalog.txt"
grep -Eq '^El Torito boot img[[:space:]]*:[[:space:]]+[0-9]+[[:space:]]+BIOS[[:space:]]+y[[:space:]]+' "$work/records/boot-catalog.txt" || die 'missing bootable BIOS El Torito image'
grep -Eq '^El Torito boot img[[:space:]]*:[[:space:]]+[0-9]+[[:space:]]+UEFI[[:space:]]+y[[:space:]]+' "$work/records/boot-catalog.txt" || die 'missing bootable UEFI El Torito image'
printf '%s\n' 'Verified bootable BIOS and UEFI El Torito catalog entries.'
/usr/bin/python3 -I -B - "$work/records/media-files.txt" <<'PY'
from pathlib import Path, PurePosixPath
import re, shlex, sys

def reject(message):
    raise SystemExit("ISO media rejected: " + message)

paths=set()
for line in Path(sys.argv[1]).read_text(encoding="utf-8",errors="strict").splitlines():
    # xorriso echo produces quoted ISO paths. Parse only words, never evaluate text.
    try:
        words=shlex.split(line,comments=False,posix=True)
    except ValueError:
        reject("malformed regular-file listing")
    if len(words)!=1:
        reject("ambiguous regular-file listing")
    path=words[0]
    p=PurePosixPath(path)
    if (not path.startswith("/") or p.as_posix()!=path or any(x==".." for x in p.parts)
            or path=="/" or any(ord(c)<32 or ord(c)==127 for c in path)):
        reject("invalid ISO regular-file path")
    if path in paths:
        reject("duplicate regular-file path: "+repr(path))
    paths.add(path)
for required in ("/install.esd","/MAYOS_LINUX64_INSTALLER","/root.sha256"):
    if required not in paths:
        reject("missing exact regular file "+required)
if {p for p in paths if p.lower().endswith(".esd")}!={"/install.esd"}:
    reject("unexpected or mixed ESD payloads")
for path in sorted(paths):
    if re.search(r"system\.squashfs|HP5|easter-(cat|tenshi)",path,re.I) or path.lower().endswith(".iso"):
        reject("mixed or forbidden media file: "+repr(path))
print("Verified exact /install.esd and installer marker, root checksum record, no forbidden regular files.")
PY
xorriso -no_rc -osirrox on -indev "$iso" -extract /root.sha256 "$work/records/media-root.sha256" || die 'cannot read root checksum from actual ISO'
[[ -f $work/records/media-root.sha256 && ! -L $work/records/media-root.sha256 &&
   $(stat -c %s -- "$work/records/media-root.sha256") == 65 &&
   $(cat "$work/records/media-root.sha256") == "$root_sha" ]] || die 'readback ESD root mismatch'
printf '%s\n' 'Verified actual ISO root checksum readback.'
/usr/bin/python3 -I -B "$qa/b6-release-gate.py" medium "$src" "$iso"
chmod 0400 "$iso"
iso_sha=$(sha256sum "$iso" | cut -d' ' -f1)
/usr/bin/python3 -I -B - "$work" "$iso_sha" "$root_sha" "$sdk_sha" "$release" "$MAYOS_QA_SOURCE_LOCK_SHA256" <<'PY'
from pathlib import Path
import json,sys
work=Path(sys.argv[1])
iso=work/"MayOS-B6.iso"
with (work/"records"/"build.json").open("x") as f:
    json.dump(dict(zip(("iso_sha256","root_sha256","sdk_sha256","release","source_lock_sha256"),sys.argv[2:])) |
              {"schema":1,"variant":"B6-stock-linux-esd","iso_size":iso.stat().st_size,
               "payload":"esd","bios_catalog":True,"uefi_catalog":True,"hp5":False,
               "fastfetch_receipt": "debian/fastfetch-closure.json", "seat_receipt": "debian/local-seat.json"},f,sort_keys=True)
PY
printf 'B6 stock release candidate inspected, not published: %s\n' "$iso_sha"
