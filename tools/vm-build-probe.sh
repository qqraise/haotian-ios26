#!/bin/bash
# Build a userland arm64e iOS binary on the Linux VM with the same toolchain the userland repo
# uses (xnu-clang + the iOS 26 SDK), then ad-hoc sign it the way the port does.
#
# usage: vm-build-probe.sh SRC OUT
set -e
export PATH="$HOME/kxnu/xnu-deps/host/bin:$PATH"
SDK="$HOME/userland/xnu-deps/26/sdk/iPhoneOS.sdk"
SRC="$1"
OUT="$2"
[ -d "$SDK" ] || { echo "no SDK at $SDK" >&2; exit 1; }
xnu-clang -arch arm64e -isysroot "$SDK" -miphoneos-version-min=26.0 -O1 -g0 \
	-F"$SDK/System/Library/Frameworks" \
	"$SRC" -o "$OUT" \
	-framework Security -framework CoreFoundation
file "$OUT" 2>/dev/null || true
ls -la "$OUT"
