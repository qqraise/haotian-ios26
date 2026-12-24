#!/bin/bash
# DSU 安装的自动驱动：推 gz → 发起系统安装器 → 轮询到 installed。
# 系统安装器只接受 gzip（ERROR_INVALID_URL / Unsupported file format 就是不认裸 .img）。
# 它作为前台服务在设备上跑，主机侧断开会话也不会中断。
# 唯一需要人工的是屏幕上「确认锁屏密码」那一次。
set -u
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL="*"
ADB=${ADB:-"/c/Users/28130/Downloads/OPPOFirmwareTool-Windows-x64/tools/adb.exe"}
GZ=${GZ:-D:/haotian-uefi/dsu-system.gz}
SLOT=${DSU_SIZE:-17179869184}
LOG=${LOG:-D:/haotian-uefi/dsu-ui.log}

exec > "$LOG" 2>&1
echo "[$(date +%H:%M:%S)] 清理旧的裸 img（安装器不认）"
"$ADB" shell "su -c 'rm -f /data/media/0/Download/dsu-system.img'" || true
"$ADB" shell "su -c 'gsi_tool wipe'" | tail -1

echo "[$(date +%H:%M:%S)] 推 gz ($(stat -c %s "$GZ") 字节)"
"$ADB" push "$GZ" /sdcard/Download/dsu-system.gz || { echo "推送失败"; exit 1; }

echo "[$(date +%H:%M:%S)] 发起系统安装器"
"$ADB" shell "am start -n com.android.dynsystem/com.android.dynsystem.VerificationActivity \
  -a android.os.image.action.START_INSTALL \
  -d file:///storage/emulated/0/Download/dsu-system.gz \
  --el KEY_SYSTEM_SIZE $SLOT --el KEY_USERDATA_SIZE 2147483648"

echo "[$(date +%H:%M:%S)] 轮询（需要你在手机上确认一次密码）"
for i in $(seq 1 240); do
	st=$("$ADB" shell "gsi_tool status" 2>/dev/null | tr -d '\r' | tail -1)
	case "$st" in
	*installed*) echo "[$(date +%H:%M:%S)] installed"; break ;;
	esac
	[ $((i % 6)) -eq 0 ] && echo "  [$(date +%H:%M:%S)] $((i*10))s  gsi=$st"
	sleep 10
done
"$ADB" shell "gsi_tool status" | tail -3
echo "[$(date +%H:%M:%S)] done"
