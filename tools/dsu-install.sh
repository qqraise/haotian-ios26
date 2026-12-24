#!/bin/bash
# 把 iOS 系统镜像装成 Android DSU（Dynamic System Updates）。
# 移植自 hakios-arm64e-dada 的 base/tools/dada-dsu.sh，只改了取文件大小的方式与工具路径。
#
#   tools/dsu-install.sh status            看当前 DSU 状态
#   tools/dsu-install.sh install [image]   装（一次，约 5~6 GB 走 adb）；槽默认 24 GiB
#   tools/dsu-install.sh sums [image]      重算 logs/dsu-image.sums（增量 patch 的基准）
#
# 撤销：设置 → 开发者选项 → DSU → 丢弃（不分区、不动 /data）。
set -u
# Git Bash 会把 /sdcard/... 这类设备端路径改写成 C:/Program Files/...（实测 10.8 GB 白传一次）
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL="*"
ADB=${ADB:-"/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/adb.exe"}
IMG=${2:-D:/haotian-uefi/system26.apfs}
SLOT=${DSU_SIZE:-25769803776}          # 24 GiB
SZ() { stat -c %s "$1"; }

case "${1:-status}" in
status)
	"$ADB" shell gsi_tool status 2>&1 | head -20
	;;
install)
	size=$(SZ "$IMG")
	[ "$size" -le "$SLOT" ] || { echo "dsu: $IMG ($size) 大于槽 ($SLOT)：用 DSU_SIZE= 指定更大的槽" >&2; exit 1; }
	"$ADB" devices | grep -q 'device$' || { echo "dsu: 手机不在 Android（adb 看不到设备）" >&2; exit 1; }
	gz=$(printf 'D:/haotian-uefi/dsu-system.gz')
	if [ -f "$gz" ] && [ "$(SZ "$gz")" -gt $((size / 2)) ]; then
		echo "dsu: 复用已压好的 $gz ($(SZ "$gz") 字节)"
	else
		echo "dsu: $IMG → 补零到 $SLOT 字节，gzip -1"
		{ cat "$IMG"; head -c $((SLOT - size)) /dev/zero; } | gzip -1 > "$gz" || exit 1
	fi
	ls -la "$gz"
	# HyperOS 的 DSU 开关默认关着；persist.* 需要 root（本机有 KernelSU）
	"$ADB" shell "su -c 'setprop persist.sys.fflag.override.settings_dynamic_system true'" 2>&1 | head -2
	"$ADB" shell gsi_tool status 2>&1 | head -5
	echo "dsu: 推送 gz 到 /sdcard/Download（这一步最久）"
	"$ADB" push "$gz" /sdcard/Download/dsu-system.gz || exit 1
	echo "dsu: 交给 Android 自己的 DSU 安装器"
	"$ADB" shell am start-activity -W -n com.android.dynsystem/com.android.dynsystem.VerificationActivity \
	    -a android.os.image.action.START_INSTALL -d file:///storage/emulated/0/Download/dsu-system.gz \
	    --el KEY_SYSTEM_SIZE "$SLOT" --el KEY_USERDATA_SIZE 2147483648 >/dev/null 2>&1
	note() { "$ADB" shell "dumpsys notification --noredact 2>/dev/null | grep -A30 'pkg=com.android.dynsystem' | grep -m1 'android.text='" 2>/dev/null; }
	# 完成判定以 gsi_tool 为准（通知文案随系统语言变，不可靠）；通知只用来打印进度
	for i in $(seq 1 360); do
		st=$("$ADB" shell gsi_tool status 2>&1 | tr -d '\r')
		case "$st" in
		*installed*) echo "dsu: installed（约 $((i * 5)) 秒）"; break ;;
		esac
		[ $((i % 12)) -eq 0 ] && echo "  [$((i * 5))s] gsi=$st  note=$(note | head -c 80)"
		sleep 5
	done
	"$ADB" shell rm -f /sdcard/Download/dsu-system.gz 2>/dev/null
	rm -f "$gz"
	"$ADB" shell gsi_tool status 2>&1 | head -10
	echo "dsu: 完成。接下来：fastboot boot Mu-haotian-dsu.img → oem dsu"
	;;
sums)
	size=$(SZ "$IMG")
	python - "$IMG" "$SLOT" > /d/haotian-uefi/dsu-image.sums <<'EOF'
import hashlib, sys
path, slot = sys.argv[1], int(sys.argv[2])
piece = 1 << 20
zero = hashlib.sha1(bytes(piece)).hexdigest()
with open(path, 'rb') as f:
    n = 0
    while n * piece < slot:
        b = f.read(piece)
        print(hashlib.sha1(b.ljust(piece, b'\0')).hexdigest() if b else zero)
        n += 1
EOF
	wc -l /d/haotian-uefi/dsu-image.sums
	;;
*)
	echo "usage: tools/dsu-install.sh status|install|sums [image]" >&2; exit 1 ;;
esac
