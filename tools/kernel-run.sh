#!/bin/bash
# 在主机（Git Bash）上跑一次内核：打包 XNUP payload -> stage -> oem run -> 取回日志。
#
# 用法：
#   tools/kernel-run.sh <mach.development.bcm2837> [秒数=15] [boot-args="-v"]
#
# 前置：手机已在 loader（fastboot devices 显示 xnuloader）。
#       不在就先刷引导镜像（不落盘）：
#         "/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe" \
#             boot D:/haotian-uefi/Mu-haotian-xnu2.img
#
# 第一阶段没有根盘：内核会在挂载 root 时 panic，但 loader_return_after 让它按时回到 loader，
# verbose 日志已经能判断「内核起没起、走到哪一步」。根盘/用户态是第二阶段。
set -e

KERNEL=${1:?用法: kernel-run.sh <内核文件> [秒数] [boot-args]}
SECS=${2:-15}
EXTRA=${3:--v}

FB=${FB:-"/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe"}
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-D:/haotian-uefi}
PAYLOAD="$OUT/run-payload.bin"
LOG="$OUT/kernel-run.log"

[ -f "$KERNEL" ] || { echo "找不到内核文件: $KERNEL" >&2; exit 1; }
"$FB" devices | grep -q xnuloader || {
  echo "loader 不在 USB 上。先 fastboot boot Mu-haotian-xnu2.img，等 xnuloader 出现。" >&2
  exit 1
}

# XNU_Payload 窗口 0xF0000000+0x03800000，容器上限 0x03700000（55 MiB，含 1 MiB panic 尾部）
SIZE=$(stat -c %s "$KERNEL")
if [ "$SIZE" -gt $((0x3700000)) ]; then
  echo "内核 $SIZE 字节超过 payload 上限 0x3700000：改用 NO_WIFI=1 重新构建，或裁剪。" >&2
  exit 1
fi

python "$HERE/mkpayload.py" -o "$PAYLOAD" "kernel=$KERNEL" \
  --cmdline "loader_return_after=$SECS epoch=$(date +%s) $EXTRA"

"$FB" stage "$PAYLOAD"
"$FB" oem run
echo "--- 等待内核返回（loader_return_after=$SECS）---"
timeout 240 "$FB" getvar result || echo "(getvar result 超时或失败：内核可能挂住，USB 仍在就再取一次日志)"

"$FB" oem log >/dev/null 2>&1 || true
"$FB" get_staged "$LOG" || true
[ -f "$LOG" ] && { echo "--- $LOG (末 80 行) ---"; tail -n 80 "$LOG"; }
