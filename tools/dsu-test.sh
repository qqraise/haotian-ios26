#!/usr/bin/env bash
# Test the ported "oem dsu" in the haotian loader.
# No kernel, no 11 GB upload: boot the 2.4 MB loader image, ask it what it found in
# the DSU image, then have it read the image into the resident area once.
#
#   FB=.../fastboot.exe  IMG=D:/haotian-uefi/Mu-haotian-dsu.img  SIZE=11077218304
#   bash tools/dsu-test.sh
#
# The loader image must already be on the device's fastboot side; this script does
# everything through `fastboot boot` and oem commands.
set -u

FB=${FB:-/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe}
IMG=${IMG:-D:/haotian-uefi/Mu-haotian-dsu.img}
OUT=${OUT:-D:/haotian-uefi}
SIZE=${SIZE:-11077218304}          # bytes; the loader takes it in hex
HEX=$(printf %x "$SIZE")

say() { echo "[$(date +%H:%M:%S)] $*"; }

say "loader 镜像 $IMG ($(stat -c %s "$IMG" 2>/dev/null) B)"
say "镜像应为 $SIZE 字节 = 0x$HEX"

say "引导 loader"
timeout 90 "$FB" boot "$IMG" 2>&1 | tail -2
for i in $(seq 1 20); do
	sleep 3
	d=$("$FB" devices 2>/dev/null | tr '\n' ' ')
	case "$d" in *xnuloader*) say "loader 上线 (${i}x3s)"; break;; esac
done
timeout 20 "$FB" devices 2>&1

say "--- oem dsu（只报告，不读）---"
timeout 60 "$FB" oem dsu 2>&1 | tail -3

say "--- 取回报告日志 ---"
timeout 60 "$FB" oem log >/dev/null 2>&1 || say "oem log 未应答"
rm -f "$OUT/dsu-report.log"
timeout 90 "$FB" get_staged "$OUT/dsu-report.log" 2>&1 | tail -2
if [ -s "$OUT/dsu-report.log" ]; then
	echo "=== dsu-report.log ==="
	tr -d '\r' < "$OUT/dsu-report.log" | grep -i "dsu" | head -10
	echo "=== 尾部 ==="
	tr -d '\r' < "$OUT/dsu-report.log" | tail -6
else
	say "没有取到日志"
fi

say "--- oem dsu load 0x$HEX（读进常驻区）---"
t0=$(date +%s)
timeout 300 "$FB" oem dsu load "$HEX" 2>&1 | tail -3
say "耗时 $(( $(date +%s) - t0 ))s"

timeout 60 "$FB" oem log >/dev/null 2>&1 || true
rm -f "$OUT/dsu-load.log"
timeout 120 "$FB" get_staged "$OUT/dsu-load.log" 2>&1 | tail -2
if [ -s "$OUT/dsu-load.log" ]; then
	echo "=== dsu-load.log ==="
	tr -d '\r' < "$OUT/dsu-load.log" | grep -i "dsu" | head -10
fi
say "完成"
