#!/bin/bash
# 内存路线上机：把 system26.apfs 分块上传为常驻镜像（/dev/md0，root），再跑 kernel + root26.apfs（/dev/md1）。
#
# 前置：手机已在 loader（fastboot devices 显示 xnuloader）。不在就先：
#   fastboot boot D:/haotian-uefi/Mu-haotian-xnu2.img
#
# loader 的 ramdisk 协议（xnuloader/loader_ramdisk.inc）：
#   oem ramdisk <total_hex> <window_hex>      声明镜像总长与内存窗口，loader 分配并进入接收态
#   stage <块>                                每次下载追加到常驻区（单次上限 0xffffffff = 4 GiB）
#   全部到齐后 resident_rd_size = total       -> /dev/md0
# window 必须 32 MB 对齐（BASE_ALIGN）、<= 14 GB（MAX_MEM_SIZE_LIMIT），
# 且 total <= window - 0x38000000（RESIDENT_RD_OFFSET 128 MB + RESERVE 768 MB）。
# 64 MB 的 MAX_RESIDENT_BOOT_SIZE 只约束 platform_annibale；haotian 走 platform_haotian，不受限。
set -e

FB=${FB:-"/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe"}
OUT=${OUT:-D:/haotian-uefi}
IMG="$OUT/system26.apfs"
PAYLOAD=${PAYLOAD:-"$OUT/run-payload.bin"}
CHUNK=${CHUNK:-33554432}               # 32 MiB per stage

[ -f "$IMG" ] || { echo "缺 $IMG" >&2; exit 1; }
[ -f "$PAYLOAD" ] || { echo "缺 $PAYLOAD（先跑 tools/mkpayload.py）" >&2; exit 1; }
"$FB" devices | grep -q xnuloader || {
  echo "loader 不在 USB 上。先 fastboot boot Mu-haotian-xnu2.img，等 xnuloader 出现。" >&2
  exit 1
}

TOTAL=$(stat -c %s "$IMG")
NEED=$((TOTAL + 0x38000000))
WINDOW=$(( (NEED + 0x1FFFFFF) / 0x2000000 * 0x2000000 ))
printf 'total  = %d (0x%x)\nwindow = %d (0x%x)\n' "$TOTAL" "$TOTAL" "$WINDOW" "$WINDOW"
# 必须带 "begin"：loader_ramdisk.inc:159 的 streaming 协议（每块累计、到齐才发布 md0）。
# 不带 begin 会落到 loader_06_usb_entry.inc:708 的旧一次性分支 —— 只有下一次下载算常驻镜像，
# 后续块全被当成 payload 覆盖，md0 最终只有第一块的大小。
timeout 90 "$FB" oem ramdisk begin "$(printf %x "$TOTAL")" "$(printf %x "$WINDOW")" 2>&1 | tail -2
# begin 之后必须确认 loader 真的进入接收态：上一次中断会留下未释放的窗口，
# 此时它会回 "failed <used> <total> <window>"，继续上传只会全部失败。
ST=$(timeout 30 "$FB" getvar ramdisk-state 2>&1 | head -1)
echo "  ramdisk-state: $ST"
case "$ST" in
*failed*) echo "loader 拒绝分配窗口（上一次中断没释放内存）。先 fastboot reboot-bootloader 再 boot loader 镜像。" >&2; exit 3;;
esac

# 分块落在镜像同一块盘（D 盘）并**保留**，便于中断后续传。
# 注意：CHUNK 不能太大 —— fastboot.exe 用 malloc 把整块读进内存，主机内存紧张时
# 超过 ~64 MiB 就会报 "cannot load '<file>'"（实测 32 MiB 稳过，64 MiB 起失败）。
TMP=${TMPDIR_CHUNKS:-"$OUT/chunks"}
mkdir -p "$TMP"
NCHUNK=$(( (TOTAL + CHUNK - 1) / CHUNK ))
MB=$((CHUNK / 1048576))
i=0
while [ "$i" -lt "$NCHUNK" ]; do
	f="$TMP/chunk-$(printf %04d "$i")"
	if [ ! -f "$f" ] || [ "$(stat -c %s "$f")" -ne "$CHUNK" ]; then
		# 末块自然截断到文件尾；已存在且大小正确的块直接复用
		dd if="$IMG" of="$f" bs=1M skip=$((i * MB)) count=$MB status=none
	fi
	i=$((i + 1))
	SZ=$(stat -c %s "$f")
	printf '[%d/%d] %s bytes  ' "$i" "$NCHUNK" "$SZ"
	# 单块必须有超时：设备掉线时 fastboot.exe 会无限等 "< waiting for any device >"，
	# 卡住的进程又会在 USB 恢复后抢到设备，把 loader 拖进半途接收态。
	ok=0
	for attempt in 1 2 3; do
		if timeout 120 "$FB" stage "$f" 2>&1 | grep -q OKAY; then
			ok=1
			break
		fi
		echo "  (重试 $attempt)"
		sleep 3
	done
	[ "$ok" = 1 ] || {
		echo "块 $((i + 1)) 上传失败。" >&2
		echo "注意：loader 此时处于半途接收态，窗口内存未释放，直接重跑会得到 ramdisk-state=failed。" >&2
		echo "恢复步骤：fastboot reboot-bootloader → fastboot boot Mu-haotian-xnu2.img → 再跑本脚本。" >&2
		exit 2
	}
	# 每 20 块查一次 loader 自己的累计，确认 streaming 真的在累加
	if [ $((i % 20)) -eq 0 ] || [ "$i" -eq "$NCHUNK" ]; then
		echo "  ramdisk-state: $("$FB" getvar ramdisk-state 2>&1 | grep -v '^Finished' | head -1)"
	fi
done

if ! timeout 120 "$FB" stage "$PAYLOAD" 2>&1 | grep -q OKAY; then
	echo "payload 上传失败（设备掉线？）" >&2; exit 4
fi
timeout 60 "$FB" oem run 2>&1 | tail -1

# 命令表（loader_06_usb_entry.inc:5）写明：getvar result 会"blocks until the kernel is back"，
# 运行期轮询它只会一直阻塞。正确的收工方式是 oem stop（内核每秒查 loader_live.stop，
# loader_return.c:946）：boot task 几秒就完，留 25 秒观察，然后喊停。
echo "--- 内核已启动；等 loader_return_after 触发后回来 ---"
result_now() { timeout 25 "$FB" getvar result 2>&1 | sed -n 's/^result: *//p' | head -1; }
# 注意：不要用 oem stop 收工。它和定时器的非 panic 分支一样会调
# annibale_var_save_on_return()/annibale_wifi_stop()/annibale_modem_stop()
# （loader_return.c:952-955），关掉 modem 电源轨后 loader 的 USB 再也起不来。
# 正确做法是让 payload 带 return_panic=1（loader_return.c:901 起跳过那三个调用）。
sleep 30

# 阻塞到内核回来；内核回来后 result 变成 returned/hung/...
RES=""
for i in $(seq 1 12); do
	R=$(result_now)
	if [ -n "$R" ]; then RES="$R"; break; fi
	sleep 5
done
if [ -z "$RES" ]; then
	echo "  result 仍无应答，试一次 oem stop（此时内核多半已不在，返回 FAIL 无害）"
	timeout 20 "$FB" oem stop 2>&1 | head -1
	for i in $(seq 1 12); do
		R=$(result_now)
		if [ -n "$R" ]; then RES="$R"; break; fi
		sleep 5
	done
fi
echo "  result: ${RES:-<无应答>}"

timeout 30 "$FB" oem log >/dev/null 2>&1 || true
timeout 60 "$FB" get_staged "$OUT/ramdisk-run.log" || true
[ -f "$OUT/ramdisk-run.log" ] && {
	echo "--- $OUT/ramdisk-run.log (末 40 行) ---"
	tail -n 40 "$OUT/ramdisk-run.log"
	# loader 的 log_buf 只有 32 KB，内核日志环更大时尾部会被截掉。
	# "kernel returned: log at <pa>, <len> bytes" 给出环的物理地址与长度，用 oem stage 整段取回。
	read -r KPA KLEN < <(sed -n 's/.*kernel returned: log at \([0-9a-f]*\), \([0-9]*\) bytes.*/\1 \2/p' "$OUT/ramdisk-run.log" | head -1)
	if [ -n "${KPA:-}" ] && [ -n "${KLEN:-}" ] && [ "$KLEN" -gt 0 ]; then
		echo "--- 完整内核日志：oem stage $KPA $(printf %x "$KLEN") ---"
		if "$FB" oem stage "$KPA" "$(printf %x "$KLEN")" 2>&1 | grep -q OKAY; then
			"$FB" get_staged "$OUT/klog-full.bin" || true
			echo "--- $OUT/klog-full.bin (末 60 行) ---"
			tail -n 60 "$OUT/klog-full.bin"
		fi
	else
		echo "(没有 kernel returned 行：内核没走正常返回。运行期快照在 $OUT/klog-live.bin)"
		[ -s "$OUT/klog-live.bin" ] && { echo "--- klog-live.bin (末 40 行) ---"; tail -n 40 "$OUT/klog-live.bin"; }
	fi
}
