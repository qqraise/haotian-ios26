#!/usr/bin/env bash
# 取 iPhone 17 (iPhone18,3 / V57AP) 的 iOS 26.6.2 (23G90) 固件，解出三个系统容器。
#
# 为什么是 iPhone 17：K90 与 dada 的移植都用它的 iOS 26 用户态，haotian 也走同一条线，
# 这样三台机器共享同一套系统盘，出问题时能直接对比。
#
# 运行环境：WSL2 或任意 Linux（Windows 原生解不了里面的 APFS 容器）
# 用法：
#   bash fetch-ipsw.sh            # 下载到 /mnt/d/haotian-ipsw
#   OUT=/some/where bash fetch-ipsw.sh
#
# 依赖：curl、7z（sudo apt install p7zip-full）、sha256sum
#
# 体积提醒：固件 11.48 GB，解出的三个容器合计约 15.0 GB，另外解包临时空间约 16 GB。
#          留 45 GB 空闲最稳。

set -euo pipefail

OUT="${OUT:-/mnt/d/haotian-ipsw}"
URL="https://updates.cdn-apple.com/2026SummerFCS/c2f9fa07-0acc-4038-99f4-d7a4b1ac9c06/iPhone18,3_26.6.2_23G90_Restore.ipsw"
SIZE=11481186987
SHA256=df5557bbfb2461e77b85dc7bef660af40e431d27e9750087850852d6890e8a3a
IPSW="$OUT/iPhone18,3_26.6.2_23G90_Restore.ipsw"

command -v 7z >/dev/null || { echo "缺 7z：sudo apt install p7zip-full"; exit 1; }
command -v curl >/dev/null || { echo "缺 curl"; exit 1; }

mkdir -p "$OUT" "$OUT/extracted"

echo "== 剩余空间 =="
df -h "$OUT" | tail -1

if [ -f "$IPSW" ] && [ "$(stat -c%s "$IPSW")" -eq "$SIZE" ]; then
  echo "== 已有完整固件，跳过下载 =="
else
  echo "== 下载（支持断点续传） =="
  curl -L --fail --retry 5 --retry-delay 3 -C - -o "$IPSW" "$URL"
fi

echo "== 校验 =="
ACTUAL=$(sha256sum "$IPSW" | cut -d' ' -f1)
if [ "$ACTUAL" != "$SHA256" ]; then
  echo "SHA256 不匹配"
  echo "  期望 $SHA256"
  echo "  实际 $ACTUAL"
  exit 1
fi
echo "OK  $ACTUAL"
ls -lh "$IPSW"

echo "== 解出系统容器 =="
# 这三个就是 K90 文档里写进 darwin 分区的那三份原始容器
7z x -y -o"$OUT/extracted" "$IPSW" os.dmg systemos.dmg appos.dmg

echo "== 结果 =="
ls -l --block-size=M "$OUT/extracted"/*.dmg

cat <<'EOF'

下一步（在 hackios-xnu-kernel 检出里）：
  # 生成完整系统卷的文件元数据与提取清单
  python3 ios26/full-system.py --help
  # 再按 K90 文档 §7 的顺序把三个容器写进 darwin，并建 darwin_var

提醒：
  - 这个固件已不被 Apple 签名（signed=false），只能取文件，不能用来恢复设备。
  - 仓库与产物都不要分发 iOS 二进制，自己从自己的固件里取。
EOF
