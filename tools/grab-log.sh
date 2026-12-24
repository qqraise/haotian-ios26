#!/bin/bash
# 从 loader 抓取上次运行的 result + 完整内核日志环。
# 适用场景：`oem run` 之后 USB 写入卡死（no link），但设备节点仍是 XNULOADER。
# 关键：只拔插数据线，不要关机/重启 —— loader 的 RAM 里还留着 result 和日志环。
set -u
FB=${FB:-"/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe"}
OUT=${OUT:-D:/haotian-uefi}

echo "--- 等设备可写（最多 5 分钟）---"
ok=0
for i in $(seq 1 60); do
	if timeout 15 "$FB" getvar ramdisk-state 2>&1 | grep -qE 'ramdisk-state|ready|idle|receiving'; then
		ok=1
		echo "  设备可写（${i}0s 内）"
		break
	fi
	sleep 5
done
[ "$ok" = 1 ] || { echo "设备仍不可写：需要关机重进 fastboot。" >&2; exit 1; }

echo "--- result ---"
timeout 20 "$FB" getvar result 2>&1 | head -1

echo "--- 导 loader 日志缓冲 ---"
timeout 20 "$FB" oem log >/dev/null 2>&1 || true
rm -f "$OUT/ramdisk-run.log"
timeout 60 "$FB" get_staged "$OUT/ramdisk-run.log" || true
if [ -f "$OUT/ramdisk-run.log" ]; then
	KPA=$(sed -n 's/.*kernel returned: log at \([0-9a-f]*\), \([0-9]*\) bytes.*/\1/p' "$OUT/ramdisk-run.log" | head -1)
	KLEN=$(sed -n 's/.*kernel returned: log at \([0-9a-f]*\), \([0-9]*\) bytes.*/\2/p' "$OUT/ramdisk-run.log" | head -1)
	echo "--- loader 日志末 15 行 ---"
	tail -n 15 "$OUT/ramdisk-run.log"
	if [ -n "${KPA:-}" ] && [ -n "${KLEN:-}" ] && [ "$KLEN" -gt 0 ]; then
		echo "--- 内核日志环 $KPA ($KLEN bytes) ---"
		if timeout 60 "$FB" oem stage "$KPA" "$(printf %x "$KLEN")" 2>&1 | grep -q OKAY; then
			timeout 60 "$FB" get_staged "$OUT/klog-unsec.bin" || true
			ls -la "$OUT/klog-unsec.bin"
		fi
	fi
fi
