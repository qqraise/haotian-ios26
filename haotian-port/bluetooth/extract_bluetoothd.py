#!/usr/bin/env python3
"""从本机 23G90 系统盘提取 bluetoothd 并打 S3.2 的两条 NOP（仅本地用，不入库产物）。

用法（实机提取时）：
  python3 extract_bluetoothd.py --system-volume PATH --out .tmp/bluetooth

bluetoothd 的 stock 校验只比对 SHA256 前缀基线 a2a60653（下面只存前缀，不存完整值）；
偏移 0x581208 / 0x581210 各写一条 ARM64 NOP（1f 20 03 d5）。重签步骤见下方 TODO。
本脚本在本仓库的开发机上不得真跑提取（没有系统盘）：主机测试只用 --dry-run / --help
与对临时假文件做 patch_bytes 的字节级单测。
"""
import argparse
import hashlib
import plistlib
from pathlib import Path

# 23G90 stock bluetoothd 的 SHA256 前缀基线；只比对前缀打印，不硬编码完整值。
SHA256_PREFIX_BASELINE = "a2a60653"
NOP = bytes.fromhex("1f2003d5")          # ARM64 NOP: 1f 20 03 d5（小端字节序）
PATCH_OFFSETS = (0x581208, 0x581210)
BLUETOOTH_PATH = "usr/sbin/bluetoothd"


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def prefix_matches(data, prefix=SHA256_PREFIX_BASELINE):
    """只比对前缀，返回 (实际前缀, 是否命中基线)。"""
    actual = sha256_hex(data)[:len(prefix)]
    return actual, actual == prefix


def patch_bytes(data):
    """原地打两条 NOP，返回 [(偏移, 原始四字节)]；文件太短直接报错不部分写。"""
    if len(data) <= max(PATCH_OFFSETS) + 4:
        raise ValueError(f"bluetoothd too short: {len(data)} bytes, need past {max(PATCH_OFFSETS) + 4:#x}")
    patched = []
    for off in PATCH_OFFSETS:
        patched.append((off, bytes(data[off:off + 4])))
        data[off:off + 4] = NOP
    return patched


def bluetoothd_plist():
    """S3.2 配套 LaunchDaemon plist 模板（与 dada 的 POSIX H4 传输对齐）。"""
    return {
        "Label": "com.apple.bluetoothd",
        "ProgramArguments": ["/usr/sbin/bluetoothd"],
        "EnvironmentVariables": {
            "BT_HCI_TRANSPORT": "H4:POSIX",
            "BT_CHIP": "ACI BT",
        },
        "RunAtLoad": True,
        "KeepAlive": False,
        "StandardErrorPath": "/dev/console",
        "StandardOutPath": "/dev/console",
    }


# TODO(实机提取时): 保留原 entitlements 做 ad-hoc 重签，例如：
#   security cms -D -i bluetoothd-stock > bluetoothd.entitlements（导出 entitlements）
#   codesign --force --sign - --entitlements bluetoothd.entitlements -o runtime bluetoothd-patched
# 重签后蓝牙权限（Bluetooth-4 / _bluetoothd 用户等）仍以 stock plist 为准；本脚本不做重签，
# 避免在没拿到系统盘的开发机上假装完成。


def extract(system_volume, out, dry_run=False, allow_prefix_mismatch=False):
    source = Path(system_volume) / BLUETOOTH_PATH
    plan = [
        f"source: {source}",
        f"out: {out}/bluetoothd (+ com.apple.bluetoothd.plist)",
        f"sha256 prefix baseline: {SHA256_PREFIX_BASELINE} (compare-only, printed)",
        f"patch offsets: {', '.join(hex(o) for o in PATCH_OFFSETS)} <- NOP {NOP.hex()}",
        "codesign: TODO ad-hoc re-sign with stock entitlements (see comment in this file)",
    ]
    if dry_run:
        return plan
    data = bytearray(source.read_bytes())
    actual, matched = prefix_matches(data)
    plan.append(f"sha256 prefix: actual {actual}, baseline {SHA256_PREFIX_BASELINE}, match={matched}")
    if not matched and not allow_prefix_mismatch:
        raise ValueError(f"{source}: sha256 prefix {actual} != baseline {SHA256_PREFIX_BASELINE}; "
                         "refusing (use --allow-prefix-mismatch only on a known-different stock build)")
    patched = patch_bytes(data)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "bluetoothd"
    target.write_bytes(data)
    target.chmod(0o755)
    (out / "com.apple.bluetoothd.plist").write_bytes(
        plistlib.dumps(bluetoothd_plist(), fmt=plistlib.FMT_BINARY))
    plan.append(f"wrote {target} ({len(data)} bytes); patched: " +
                ", ".join(f"{off:#x} was {old.hex()}" for off, old in patched))
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--system-volume", type=Path, default=None,
                        help="extracted 23G90 system volume root (contains usr/sbin/bluetoothd)")
    parser.add_argument("--out", type=Path, default=Path(".tmp/bluetooth"),
                        help="output directory (.tmp only; never committed)")
    parser.add_argument("--dry-run", action="store_true",
                        help="only print the extraction plan; touch no files")
    parser.add_argument("--allow-prefix-mismatch", action="store_true",
                        help="proceed even if the sha256 prefix differs from the baseline (prints a warning)")
    args = parser.parse_args()
    if args.system_volume is None and not args.dry_run:
        parser.error("--system-volume is required (or use --dry-run)")
    if args.system_volume is None:
        args.system_volume = Path("<23G90-system-volume>")
    for line in extract(args.system_volume, args.out, dry_run=args.dry_run,
                        allow_prefix_mismatch=args.allow_prefix_mismatch):
        print(line)


if __name__ == "__main__":
    main()
