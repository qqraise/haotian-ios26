#!/usr/bin/env bash
# Read the DSU image into the kernel's memory window ("oem dsu load").
#
# The window comes from the staged payload's memsize entry: without it the loader caps the
# window at MAX_MEM_SIZE (6 GB) and a 10.3 GiB image is refused ("bad size or no memory window").
# So: reset the loader (to free any window an earlier test allotted), boot it, stage a payload
# that declares memsize, then load.
set -u

FB=${FB:-/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe}
OUT=${OUT:-D:/haotian-uefi}
IMG=${IMG:-$OUT/Mu-haotian-dsu.img}
PAY=${PAY:-$OUT/run-payload-dsu.bin}
SIZE=${SIZE:-11077218304}

say() { echo "[$(date +%H:%M:%S)] $*"; }
HEX=$(printf %x "$SIZE")

wait_loader() {
	for i in $(seq 1 25); do
		sleep 3
		d=$("$FB" devices 2>/dev/null | tr '\n' ' ')
		case "$d" in *xnuloader*) say "loader 上线 (${i}x3s)"; return 0;; esac
	done
	return 1
}

# The device must be in the bootloader: a loader that already tested "oem dsu load" holds a
# window it cannot resize, and "fastboot reboot-bootloader" while the loader's USB endpoint is
# wedged is what broke the link on 22:00 -- a cold start into the bootloader is the only safe reset.
d=$("$FB" devices 2>/dev/null | tr '\n' ' ')
case "$d" in
*xnuloader*) say "设备在 loader 里。窗口可能已被占用：先断电重启进 bootloader 再跑本脚本"; exit 2;;
*fastboot*) say "bootloader: $d";;
*) say "设备不在 fastboot：$(printf '%s' "$d")"; exit 2;;
esac
timeout 25 "$FB" getvar version 2>&1 | head -1

say "引导 loader"
timeout 90 "$FB" boot "$IMG" 2>&1 | tail -1
wait_loader || { say "loader 没上线"; exit 1; }

say "上传 payload（memsize=0x2ce000000，$(stat -c %s "$PAY") B）"
timeout 300 "$FB" stage "$PAY" 2>&1 | tail -2

say "--- oem dsu load 0x$HEX ---"
t0=$(date +%s)
timeout 600 "$FB" oem dsu load "$HEX" 2>&1 | tail -2
rc=$?
say "退出码 $rc，耗时 $(( $(date +%s) - t0 ))s"

say "--- 取日志 ---"
timeout 60 "$FB" oem log >/dev/null 2>&1 || true
rm -f "$OUT/dsu-load2.log"
timeout 120 "$FB" get_staged "$OUT/dsu-load2.log" >/dev/null 2>&1 || true
if [ -s "$OUT/dsu-load2.log" ]; then
	tr -d '\r' < "$OUT/dsu-load2.log" | tail -12
else
	say "没有取到日志"
fi
