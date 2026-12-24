#!/usr/bin/env bash
# 等一个"真" fastboot（序列号是 8 位十六进制，不是 ???????????? 那种死人节点），
# 出现后立刻跑 gpu-bringup.sh。用法：
#   PAY=/d/haotian-uefi/run-payload-k0.bin bash tools/watch-run.sh
set -u
FB=${FB:-/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe}
say() { echo "[$(date +%H:%M:%S)] $*"; }

say "等 fastboot（最长 10 分钟）"
for i in $(seq 1 120); do
	d=$(timeout 12 "$FB" devices 2>/dev/null | tr -d '\r')
	if printf '%s\n' "$d" | grep -qE '^[0-9a-f]{6,16}[[:space:]]+fastboot'; then
		say "fastboot 就绪: $(printf '%s' "$d" | tr '\n' ' ')"
		sleep 3
		exec bash "$(dirname "$0")/gpu-bringup.sh"
	fi
	sleep 5
done
say "10 分钟内没等到 fastboot，退出"
exit 2
