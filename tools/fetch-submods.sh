#!/bin/bash
# Fetch the pinned submodules of 7Night-kqx/uefi-dada without git.
#
# Why not `git submodule update`: github.com does not resolve from this VM
# (DNS returns a bogus IP), only api.github.com and codeload.github.com do.
# The pinned commits were resolved with tools/gh-submods.py.
#
# usage: fetch-submods.sh [repo_root]   (default: ~/udada)
set -u

ROOT="${1:-$HOME/udada}"
DL="$HOME/submod-dl"
mkdir -p "$DL"

# path <TAB> sha <TAB> owner/repo
SUBS="
Binaries	ce3d72176a463aa18f26a200ff05f21ec8f69d6e	7Night-kqx/Device-Binaries
Common/Mu	b8d46c71610318e36a661819e1e3c0b8bdda413a	microsoft/mu_plus
Common/Mu_OEM_Sample	b70b4b7bb02c43bf9db2172dfb3ed0457e2361d6	microsoft/mu_oem_sample
Mu_Basecore	62e591a80018ce69c0c704eeb87ee6c7ad767b86	7Night-kqx/mu_basecore
Silicium-ACPI	2d465ad77c25de908f0ec7bdfcb57f865b61233c	Project-Silicium/Silicium-ACPI
Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl	67b5686b4419b4cb8caa502711c41815f5279751	openssl/openssl
"

fail=0
while IFS=$'\t' read -r path sha repo; do
    [ -z "${path:-}" ] && continue
    dest="$ROOT/$path"
    if [ -n "$(find "$dest" -type f -print -quit 2>/dev/null)" ]; then
        echo "SKIP  $path (already populated)"
        continue
    fi
    tgz="$DL/$(echo "$path" | tr '/' '_').tar.gz"
    url="https://codeload.github.com/$repo/tar.gz/$sha"
    printf '%-52s ' "$path"
    if ! curl -sfL --retry 3 --retry-delay 2 -o "$tgz" "$url"; then
        echo "DOWNLOAD FAILED ($url)"
        fail=1
        continue
    fi
    mkdir -p "$dest"
    if ! tar xzf "$tgz" -C "$dest" --strip-components=1; then
        echo "EXTRACT FAILED"
        fail=1
        continue
    fi
    n=$(find "$dest" -type f | wc -l)
    sz=$(du -sh "$dest" | cut -f1)
    echo "ok  $n files, $sz"
    rm -f "$tgz"
done <<< "$SUBS"

echo "---"
df -h "$HOME" | tail -1
[ "$fail" = 0 ] && touch "$HOME/SUBMODS_DONE" || echo "SOME SUBMODULES FAILED"
