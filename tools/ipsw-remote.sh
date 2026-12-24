#!/bin/bash
# 在虚拟机里跑的 IPSW 取包脚本（由 tools/vmssh.py 推送执行）
set -o pipefail
mkdir -p "$HOME/ipsw"
cd "$HOME/ipsw" || exit 1

URL="https://updates.cdn-apple.com/2026SummerFCS/c2f9fa07-0acc-4038-99f4-d7a4b1ac9c06/iPhone18,3_26.6.2_23G90_Restore.ipsw"
NAME="iPhone18,3_26.6.2_23G90_Restore.ipsw"
SIZE=11481186987
SHA256=df5557bbfb2461e77b85dc7bef660af40e431d27e9750087850852d6890e8a3a

rm -f DONE

echo "[$(date +%H:%M:%S)] start download"
if [ -f "$NAME" ] && [ "$(stat -c%s "$NAME")" -eq "$SIZE" ]; then
    echo "[$(date +%H:%M:%S)] already complete"
else
    curl -L --fail --retry 5 --retry-delay 3 -C - --no-progress-meter -o "$NAME" "$URL"
    echo "[$(date +%H:%M:%S)] curl rc=$?"
fi

ls -l "$NAME"
echo "[$(date +%H:%M:%S)] verifying sha256"
ACT=$(sha256sum "$NAME" | cut -d' ' -f1)
if [ "$ACT" != "$SHA256" ]; then
    echo "SHA_MISMATCH expected=$SHA256 actual=$ACT"
    echo "FAIL" > DONE
    exit 1
fi
echo "SHA_OK $ACT"

echo "[$(date +%H:%M:%S)] extracting dmgs"
rm -rf extracted
mkdir -p extracted
7z x -y -oextracted "$NAME" os.dmg systemos.dmg appos.dmg
echo "[$(date +%H:%M:%S)] 7z rc=$?"
ls -l extracted/*.dmg 2>/dev/null

echo "[$(date +%H:%M:%S)] done"
df -h "$HOME" | tail -1
echo "OK" > DONE
