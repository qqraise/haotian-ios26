#!/bin/bash
# Build the two APFS images of the RAM route from CI's obj/ + root/ and the complete ios26/,
# on the Linux VM: what build.sh does on a Mac after COMPILE_ONLY=1 (its lines 493 and 552-634).
#
#   root26.apfs     the helper disk (~20 MB): our programs, drivers and firmware, mounted on /annibale
#                   -> the payload's ramdisk= entry, /dev/md1
#   system26.apfs   the system image (~5.9 GB): the whole root file system with the Cryptexes inside
#                   -> uploaded with `fastboot oem ramdisk`, the resident image, /dev/md0
#
# usage: make-images.sh [V=26]
set -e
cd "$HOME/userland/userland"
V=${1:-26}
IOS=../ios26
CACHE=$IOS/23G90__iPhone18,3
# codesign / install / plutil for Linux (xnu-deps/host/bin), as build.sh puts them on PATH
export PATH="$HOME/kxnu/xnu-deps/host/bin:$PATH"

[ -f obj/stage0 ] || { echo "obj/stage0 missing: unpack CI's userland-obj-root into $PWD" >&2; exit 1; }
[ -d root ] || { echo "root/ missing: unpack CI's userland-obj-root into $PWD" >&2; exit 1; }
python3 "$IOS/full-system.py" check "$IOS"

echo "== helper disk: root$V.apfs =="
python3 ../tools/apfs/mkapfs.py -z --plain fw -o "root$V.apfs" annibale=root | tail -1

echo "== system image: system$V.apfs =="
rm -rf sysroot
cp -al "$IOS/rootfs" sysroot
# launchd.plist stays: Apple's own launchd (sbin/launchd.ios) reads it as its ignite input and
# verifies it against launchd.plist.sig before running any boot task.  Without the file the
# loader aborts with "Failed to verify codedirectory [-67062|errSecCSUnsigned]" and pid 24 exits
# -> panic.  (The .sig was never removed, which is what made this look like a signing problem.)
rm -rf sysroot/System/Library/LaunchDaemons sysroot/System/Library/NanoLaunchDaemons \
       sysroot/System/Library/LaunchAngels
mkdir sysroot/System/Library/LaunchDaemons
mkdir -p sysroot/annibale sysroot/sbin sysroot/System/Volumes/iOS
if [ -d sysroot/private/var/staged_system_apps ]; then
	mv sysroot/private/var/staged_system_apps/* sysroot/Applications/
	rm -rf sysroot/private/var
fi
# stage0 takes the place of launchd; Apple's own stays as launchd.ios
mv sysroot/sbin/launchd sysroot/sbin/launchd.ios
cp obj/stage0 sysroot/sbin/launchd
codesign --force --sign - sysroot/sbin/launchd

if [ -d obj/AnnibaleTriangle.app ]; then
	cp -a obj/AnnibaleTriangle.app sysroot/Applications/
fi
if [ -d obj/PhotoImport.app ] && [ "${PHOTOIMPORT_IN_APPLICATIONS-1}" != 0 ]; then
	cp -a obj/PhotoImport.app sysroot/Applications/
fi
for app in ../apps/*.app; do
	[ -d "$app" ] || continue
	cp -aL "$app" sysroot/Applications/
done

# the helper disk's drivers, where the iOS side looks for them
mkdir -p sysroot/System/Library/Audio/Plug-Ins/HAL
ln -sf /annibale/lib/AnnibaleAudio.driver sysroot/System/Library/Audio/Plug-Ins/HAL/AnnibaleAudio.driver
mkdir -p sysroot/System/Library/Extensions
ln -sf /annibale/lib/AnnibaleMetal.bundle sysroot/System/Library/Extensions/AnnibaleMetal.bundle

# the Cryptexes, and the complete dyld shared cache the kernel maps from the OS cryptex
mkdir -p sysroot/System/Cryptexes
rm -rf sysroot/System/Cryptexes/OS sysroot/System/Cryptexes/App
cp -al "$IOS/cryptex" sysroot/System/Cryptexes/OS
cp -al "$IOS/cryptex-app" sysroot/System/Cryptexes/App
D=sysroot/System/Cryptexes/OS/System/Library/Caches/com.apple.dyld
mkdir -p "$D"
for f in "$CACHE"/dyld_shared_cache_arm64*; do
	case "$f" in *.symbols) continue ;; esac
	ln -f "$f" "$D"/
done

# what the debugger would want and the image does not carry
find sysroot -type f \( -name '*.i64' -o -name '*.idb' -o -name '*.id[0-2]' -o -name '*.nam' -o -name '*.til' \) \
	-print -delete | sed 's|^sysroot/|make-images.sh: left out of the system image: /|'

python3 ../tools/apfs/mkapfs.py -z -o "system$V.apfs" System=sysroot,manifest="$IOS/system.manifest" | tail -1
rm -rf sysroot
ls -la "root$V.apfs" "system$V.apfs"
df -h / | tail -1
