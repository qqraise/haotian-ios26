#!/usr/bin/env bash
# GPU bring-up: boot the loader, stage a payload that asks for the 23rd adreno8 step
# and keeps the GPU up, load the DSU image, run the kernel.
#
#   bash tools/gpu-bringup.sh
#
# Expects the phone in the bootloader (fastboot) with a clean memory window.
# Watch for, in the kernel log afterwards:
#   adreno8: 1: completed ... adreno8: 23: completed
#   adreno8: AnnibaleGPU registered with A830 BOs and standard HWSCHED submission
# and for the disappearance of:
#   [WindowServer] Failed to initialize Metal or OpenGLES contexts!
set -u

FB=${FB:-/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe}
OUT=${OUT:-D:/haotian-uefi}
IMG=${IMG:-$OUT/Mu-haotian-dsu.img}
PAY=${PAY:-$OUT/run-payload-gpu.bin}
SIZE=29440f000            # hex: 11077218304 bytes, the DSU image

say() { echo "[$(date +%H:%M:%S)] $*"; }

d=$("$FB" devices 2>/dev/null | tr '\n' ' ')
case "$d" in
*xnuloader*) say "设备在 loader 里：需要先断电重启进 bootloader（窗口不可 resize）"; exit 2;;
*fastboot*) say "bootloader: $d";;
*) say "设备不在 fastboot（当前: ${d:-无}）"; exit 2;;
esac
timeout 25 "$FB" getvar version >/dev/null 2>&1 || { say "fastboot 通道不可写，先断电冷启"; exit 2; }

say "1/4 引导 loader"
timeout 90 "$FB" boot "$IMG" 2>&1 | tail -1
for i in $(seq 1 25); do
	sleep 3
	d=$("$FB" devices 2>/dev/null | tr '\n' ' ')
	case "$d" in *xnuloader*) say "  loader 上线 (${i}x3s)"; break;; esac
done

say "2/4 stage payload（含 adreno8=23 adreno8_keep=1）"
timeout 300 "$FB" stage "$PAY" 2>&1 | tail -2

say "3/4 oem dsu load 0x$SIZE"
timeout 600 "$FB" oem dsu load "$SIZE" 2>&1 | tail -2

say "4/4 oem run"
timeout 60 "$FB" oem run 2>&1 | tail -1
say "内核已启动，loader_return_after=300（实际约 7 分钟）"

say "等待内核返回"
# loader 的 return 计时器由它自己接管；内核一旦动过 GIC / 关中断，计时器就不再触发，
# 此时 USB 会停在 DWC TRB_SETUP_PENDING，报 "no link"。这种情况再等也不会好，直接收工。
RES=""
nolink=0
for i in $(seq 1 100); do
	sleep 5
	o=$(timeout 20 "$FB" getvar result 2>&1)
	R=$(printf '%s\n' "$o" | sed -n 's/^result: *//p' | head -1)
	if [ -n "$R" ]; then RES="$R"; say "  result: $R"; break; fi
	case "$o" in
	*"no link"*|*"Write to device failed"*)
		nolink=$((nolink + 1))
		if [ "$nolink" -ge 6 ]; then
			say "  USB 已死（no link，共 $nolink 次）——loader 没拿回控制权，本轮无日志"
			exit 4
		fi
		;;
	*) nolink=0;;
	esac
done
[ -n "$RES" ] || { say "未拿到 result（USB 可能随内核一起停顿）"; exit 3; }

say "取日志"
timeout 60 "$FB" oem log >/dev/null 2>&1 || true
rm -f "$OUT/klog-gpu.log"
timeout 180 "$FB" get_staged "$OUT/klog-gpu.log" >/dev/null 2>&1 || true
if [ -s "$OUT/klog-gpu.log" ]; then
	say "日志 $(stat -c %s "$OUT/klog-gpu.log") B -> $OUT/klog-gpu.log"
	echo "=== adreno8 / GPU 相关 ==="
	tr -d '\r' < "$OUT/klog-gpu.log" | grep -i "adreno8\|AnnibaleGPU\|Failed to initialize Metal" | head -20
else
	say "没有取到日志"
fi
