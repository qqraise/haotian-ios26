#!/bin/bash
# 在虚拟机里用 ipsw CLI 解出 iOS 26.6.2 的四个容器（含 AEA 解密）
cd "$HOME" || exit 1
IPSW="ipsw/iPhone18,3_26.6.2_23G90_Restore.ipsw"
OUT="ipsw/dec"
mkdir -p "$OUT"
rm -f DONE2

for kind in sys app exc; do
    echo "=== $kind start $(date +%H:%M:%S) ==="
    timeout 3600 ./bin/ipsw extract --dmg "$kind" "$IPSW" -o "$OUT" 2>&1 | tail -20
    echo "=== $kind rc=$? $(date +%H:%M:%S) ==="
    ls -l "$OUT" | tail -6
    df -h "$HOME" | tail -1
done

echo "=== final ==="
find "$OUT" -maxdepth 2 -name '*.dmg' -printf '%s %p\n' | sort -n
echo DONE > DONE2
