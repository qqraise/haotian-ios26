#!/usr/bin/env python3
"""M0 只读取样骨架：从 _a 槽只读导出 modemfirmware_a / modem_a / persist 到本机 .tmp。

Stage 5 M0 红线：只读、绝不写设备、绝不启动基带、绝不解禁 modem=。
导出方式是设备端 `dd` 读分区、stdout 流回本机落文件，设备端不产生任何文件。
默认 --dry-run：只打印将执行的命令并退出，不执行 adb、不写本机文件。
分区白名单之外的名字直接拒绝；拼好的命令会过一遍禁用词断言，混入写命令即中止。
TA / 固件本体只许落本机 --out 目录（默认 .tmp/modem-audit，属本机 .tmp 不进仓），禁止进仓。

用法（由人确认 --dry-run 输出无误后，去掉 --no-dry-run 才真导出）：
  extract_jsn_readonly.py --dry-run
  extract_jsn_readonly.py --no-dry-run --serial <adb 序列号> [--partition modemfirmware_a]
"""
import argparse
import hashlib
import shlex
import subprocess
import sys
from pathlib import Path

# 允许只读导出的分区（by-name 名）。persist 是 LUN5 里的 /data/pfm、/secnvm 所在分区。
ALLOWED_PARTITIONS = ("modemfirmware_a", "modem_a", "persist")
BLOCK_SIZE = "4M"

# 命令里绝不允许出现的词（写闪存 / 解禁基带类）。断言失败即拒绝执行本轮全部命令。
FORBIDDEN_SUBSTRINGS = (
    " flash", " erase", " set_active", " fastboot", " oem ",
    " of=/", " of=/dev", "mkfs", "dd if=",  # dd if= 只允许出现在 exec-out 读取模板里，拼装后单独放行
)


def build_commands(serial, partition, out_path):
    """构造只读命令列表（每项是要执行的 argv 列表；导出项带本机落盘路径）。"""
    adb = ["adb"]
    if serial:
        adb += ["-s", serial]
    by_name = f"/dev/block/by-name/{partition}"
    commands = [
        adb + ["devices"],
        adb + ["shell", f"ls -l {by_name}"],
    ]
    # exec-out 把 dd 的 stdout 原样流回，本机重定向落文件；设备端绝不写文件。
    export = adb + ["exec-out", "dd", f"if={by_name}", f"bs={BLOCK_SIZE}", "status=none"]
    return commands, export, out_path


def assert_readonly(export_argv):
    """白名单外的写操作词出现即抛错。`dd if=` 是读取模板的固定开头，不算违规。"""
    joined = " " + " ".join(export_argv) + " "
    for bad in FORBIDDEN_SUBSTRINGS:
        if bad == "dd if=":
            continue  # 读取模板自身的 if=，其余 of=/闪存类一律拦截
        if bad in joined:
            raise ValueError(f"命令含禁用词 {bad!r}，拒绝执行：{export_argv}")
    if "of=" in joined:
        raise ValueError(f"导出命令不得包含 of=（设备端写）: {export_argv}")


def print_plan(serial, partition, out_path):
    commands, export, _ = build_commands(serial, partition, out_path)
    lines = []
    for cmd in commands:
        lines.append(shlex.join(cmd))
    lines.append(f"{shlex.join(export)} > {out_path}   # 只读流式导出，落本机")
    return lines


def run_export(serial, partition, out_path):
    commands, export, _ = build_commands(serial, partition, out_path)
    assert_readonly(export)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for cmd in commands:
        print("+", shlex.join(cmd), flush=True)
        result = subprocess.run(cmd, capture_output=True, text=True)
        print(result.stdout, end="")
        if result.returncode != 0:
            raise SystemExit(f"只读探查命令失败（停止，不重试写方向）：{shlex.join(cmd)}\n{result.stderr}")
    print("+", shlex.join(export), ">", out_path, flush=True)
    digest = hashlib.sha256()
    with out_path.open("wb") as handle:
        proc = subprocess.Popen(export, stdout=subprocess.PIPE)
        assert proc.stdout is not None
        for chunk in iter(lambda: proc.stdout.read(1 << 20), b""):
            handle.write(chunk)
            digest.update(chunk)
        if proc.wait() != 0:
            raise SystemExit("dd 只读导出失败，已落文件不完整，禁止拿半成品当证据")
    print(f"sha256={digest.hexdigest()} bytes={out_path.stat().st_size} -> {out_path}")
    print("下一步（离线）：在本机解析 .jsn 三元组并与 K90 表对比，镜像本体留在 .tmp 不进仓。")


def main(argv=None):
    parser = argparse.ArgumentParser(description="M0 只读导出 modem 分区骨架（默认干跑）")
    parser.add_argument("--serial", default="", help="adb 设备序列号（干跑时可省）")
    parser.add_argument("--partition", choices=ALLOWED_PARTITIONS, default="modemfirmware_a",
                        help="只读导出分区（白名单三选一）")
    parser.add_argument("--out", type=Path, default=Path(".tmp/modem-audit/modemfirmware_a.img"),
                        help="本机落点（默认 .tmp/ 下，禁止指向仓库跟踪目录）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True, help="只打印命令（默认）")
    group.add_argument("--no-dry-run", dest="dry_run", action="store_false",
                       help="真执行只读导出（须人工先看过干跑输出）")
    args = parser.parse_args(argv)
    if args.partition not in ALLOWED_PARTITIONS:
        parser.error(f"分区不在白名单：{args.partition}")
    if "haotian-port" in args.out.parts:
        parser.error("--out 不得指向仓库跟踪目录，固件本体禁止进仓；请用 .tmp/ 下路径")
    for line in print_plan(args.serial, args.partition, args.out):
        print(line)
    if args.dry_run:
        print("[dry-run] 未执行任何 adb 命令。确认模板无误且已获授权后去掉 --no-dry-run 才会真导出。")
        return 0
    run_export(args.serial, args.partition, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
