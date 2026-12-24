#!/bin/bash
# 解密 AEA 容器（key 从 auth data 自助解出，不需要联网）
cd "$HOME" || exit 1
IPSW="ipsw/iPhone18,3_26.6.2_23G90_Restore.ipsw"
DEC="ipsw/dec"
rm -f DONE3

echo "=== 取 OS 文件系统 $(date +%H:%M:%S) ==="
timeout 3600 ./bin/ipsw extract --dmg fs "$IPSW" -o "$DEC" 2>&1 | tail -8
df -h "$HOME" | tail -1

echo "=== 解密 AEA $(date +%H:%M:%S) ==="
for f in "$DEC"/*/*.dmg.aea; do
    [ -f "$f" ] || continue
    K=$(timeout 120 ./bin/ipsw fw aea -k "$f" 2>/dev/null | tail -1 | sed 's/^base64://')
    if [ -z "$K" ]; then echo "no key: $f"; continue; fi
    echo "--- $(basename "$f") key=${K:0:16}..."
    timeout 3600 ./bin/ipsw fw aea -b "$K" "$f" -o "$DEC" 2>&1 | tail -3
    df -h "$HOME" | tail -1
done

echo "=== 结果 $(date +%H:%M:%S) ==="
find "$DEC" -maxdepth 2 -type f -printf '%s %p\n' | sort -n
echo DONE > DONE3
