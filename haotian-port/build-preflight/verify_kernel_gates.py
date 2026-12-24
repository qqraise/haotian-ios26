#!/usr/bin/env python3
"""Stage 2 工程门禁静态校验（方案 S2.1/S2.2 的轻量部分）。只读仓库文本，不碰内核树、不碰手机。

校验三项：
1. kernel.yml 关键步序存在且顺序正确（checkout -> apply.sh -> minicrypto -> 音频 -> 触觉护栏 -> 构建 -> 上传）；
2. 每个 haotian-port/*/apply_kernel.py 在同目录有配对测试（test_*.py；或同目录 test_*.c/.cpp 且被 kernel.yml 引用）；
   历史遗留目录（建仓时即无测试，见 KNOWN_LEGACY_MISSING）只报告、不默认失败，加 --strict 才失败，
   这样新目录漏配测试立刻红、旧债有清单可追；
3. persist-var/scripts/build_payload.py 含 GPU 预检调用（check_gpu 定义 + gpu_inputs.check_ramdisk + 默认执行）。

输出 JSON 到 stdout，人读摘要到 stderr；任一新门禁失败退出码为 1。
用法：verify_kernel_gates.py [--root 仓库根] [--strict]
"""
import argparse
import json
from pathlib import Path
import sys

# kernel.yml 中必须按此顺序出现的子串（用功能路径不用步骤名，并行改动插步骤不影响子序）。
EXPECTED_STEP_SEQUENCE = [
    "actions/checkout@v4",
    "xnu26/apply.sh",
    "apply_minicrypto.py",
    "haotian-port/audio/apply_kernel.py",
    "haotian-port/haptics/apply_kernel.py",
    "xnu26/build-macos.sh",
    "actions/upload-artifact@v4",
]

# 建仓基线即缺配对测试的历史目录（2026-12-25 Stage 2 盘点）。新增目录不在此列，缺测试即失败。
# display-host-ab / display-host-manual / synaptics 用同目录 C/C++ 测试且被 kernel.yml 引用，不算缺失。
KNOWN_LEGACY_MISSING = {
    "buttons-path-trace",
    "buttons-pullup",
    "display",
    "display-clocks",
    "display-mafr",
    "display-pixel",
    "display-rearm",
    "display-transfer",
    "display120",
    "paniclog",
}

GPU_PREFLIGHT_MARKERS = [
    "def check_gpu",
    "gpu_inputs.check_ramdisk",
    "else check_gpu()",
]


def check_kernel_steps(root):
    path = root / ".github/workflows/kernel.yml"
    if not path.is_file():
        return {"ok": False, "path": str(path), "errors": ["kernel.yml 不存在"]}
    text = path.read_text(encoding="utf-8", errors="replace")
    positions, errors = [], []
    cursor = 0
    for marker in EXPECTED_STEP_SEQUENCE:
        idx = text.find(marker, cursor)
        if idx < 0:
            errors.append(f"步序缺失或乱序：{marker!r}（在前序之后找不到）")
            positions.append(None)
        else:
            positions.append(idx)
            cursor = idx + len(marker)
    return {
        "ok": not errors,
        "path": str(path),
        "sequence": EXPECTED_STEP_SEQUENCE,
        "positions": positions,
        "errors": errors,
    }


def paired_test(topic_dir, kernel_yml_text):
    """同目录 test_*.py，或被 kernel.yml 引用的同目录 C/C++ 测试，均算配对。"""
    if list(topic_dir.glob("test_*.py")):
        return "python"
    for candidate in sorted(topic_dir.glob("test_*.c")) + sorted(topic_dir.glob("test_*.cpp")):
        if candidate.name in kernel_yml_text:
            return "cpp:" + candidate.name
    return None


def check_apply_kernel_tests(root):
    portal = root / "haotian-port"
    kernel_yml = root / ".github/workflows/kernel.yml"
    kernel_text = kernel_yml.read_text(encoding="utf-8", errors="replace") if kernel_yml.is_file() else ""
    paired, known, new_missing = {}, [], []
    if portal.is_dir():
        for apply_path in sorted(portal.glob("*/apply_kernel.py")):
            topic = apply_path.parent.name
            kind = paired_test(apply_path.parent, kernel_text)
            if kind:
                paired[topic] = kind
            elif topic in KNOWN_LEGACY_MISSING:
                known.append(topic)
            else:
                new_missing.append(topic)
    return {
        "ok": not new_missing,
        "paired": paired,
        "known_legacy_missing": sorted(known),
        "missing": sorted(new_missing),
        "errors": [f"apply_kernel.py 缺配对测试：{name}" for name in sorted(new_missing)],
    }


def check_gpu_preflight(root):
    path = root / "haotian-port/persist-var/scripts/build_payload.py"
    if not path.is_file():
        return {"ok": False, "path": str(path), "errors": ["build_payload.py 不存在"]}
    text = path.read_text(encoding="utf-8", errors="replace")
    missing = [m for m in GPU_PREFLIGHT_MARKERS if m not in text]
    return {
        "ok": not missing,
        "path": str(path),
        "markers": GPU_PREFLIGHT_MARKERS,
        "errors": [f"build_payload.py 缺 GPU 预检标记：{m!r}" for m in missing],
    }


def verify(root, strict=False):
    gates = {
        "kernel_yml_steps": check_kernel_steps(root),
        "apply_kernel_tests": check_apply_kernel_tests(root),
        "build_payload_gpu_preflight": check_gpu_preflight(root),
    }
    if strict and gates["apply_kernel_tests"]["known_legacy_missing"]:
        gates["apply_kernel_tests"]["ok"] = False
        gates["apply_kernel_tests"]["errors"].append(
            "--strict：仍有历史遗留缺测试目录 "
            + ", ".join(gates["apply_kernel_tests"]["known_legacy_missing"])
        )
    errors = []
    for name, gate in gates.items():
        errors.extend(f"{name}: {e}" for e in gate["errors"])
    return {"ok": not errors, "root": str(root), "strict": strict, "gates": gates, "errors": errors}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Stage 2 工程门禁静态校验（只读）")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="仓库根目录（默认由本脚本位置推导）")
    parser.add_argument("--strict", action="store_true",
                        help="历史遗留缺测试目录也算失败（用于清债验收）")
    args = parser.parse_args(argv)
    report = verify(args.root.resolve(), strict=args.strict)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    tests = report["gates"]["apply_kernel_tests"]
    print(
        f"[verify_kernel_gates] ok={report['ok']} 配对={len(tests['paired'])} "
        f"历史遗留缺测试={tests['known_legacy_missing']} 新增缺失={tests['missing']}",
        file=sys.stderr,
    )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
