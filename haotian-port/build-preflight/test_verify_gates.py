#!/usr/bin/env python3
"""verify_kernel_gates.py 的主机测试：真仓库须通过；临时构造的缺项必须失败。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "verify_kernel_gates.py"
REPO_ROOT = HERE.parent.parent  # build-preflight -> haotian-port -> 仓库根


def run_gates(root, strict=False):
    cmd = [sys.executable, str(SCRIPT), "--root", str(root)]
    if strict:
        cmd.append("--strict")
    result = subprocess.run(cmd, capture_output=True, text=True)
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"stdout 不是 JSON：{exc}\n{result.stdout}\n{result.stderr}") from exc
    return result.returncode, report


def make_fake_root(base):
    """最小合法仓库：kernel.yml 步序齐、一个带测试的 apply_kernel、新目录一个缺测试的。"""
    root = Path(base)
    workflows = root / ".github/workflows"
    workflows.mkdir(parents=True)
    sequence = [
        "actions/checkout@v4",
        "xnu26/apply.sh",
        "apply_minicrypto.py",
        "haotian-port/audio/apply_kernel.py",
        "haotian-port/haptics/apply_kernel.py",
        "xnu26/build-macos.sh",
        "actions/upload-artifact@v4",
    ]
    (workflows / "kernel.yml").write_text("\n".join(sequence) + "\n", encoding="utf-8")
    payload = root / "haotian-port/persist-var/scripts"
    payload.mkdir(parents=True)
    (payload / "build_payload.py").write_text(
        "def check_gpu():\n    return gpu_inputs.check_ramdisk(ramdisk)\n"
        "gpu_report = None if a.no_gpu_preflight else check_gpu()\n",
        encoding="utf-8",
    )
    for topic, with_test in (("audio", True), ("haptics", True), ("newtopic", False)):
        topic_dir = root / "haotian-port" / topic
        topic_dir.mkdir(parents=True)
        (topic_dir / "apply_kernel.py").write_text("# fixture\n", encoding="utf-8")
        if with_test:
            (topic_dir / "test_apply_kernel.py").write_text("# fixture\n", encoding="utf-8")
    return root


class VerifyGatesTest(unittest.TestCase):
    def test_real_repository_passes(self):
        code, report = run_gates(REPO_ROOT)
        self.assertEqual(code, 0, json.dumps(report, ensure_ascii=False))
        self.assertTrue(report["ok"])
        self.assertTrue(report["gates"]["kernel_yml_steps"]["ok"])
        self.assertTrue(report["gates"]["build_payload_gpu_preflight"]["ok"])
        self.assertEqual(report["gates"]["apply_kernel_tests"]["missing"], [])
    def test_strict_consistency_with_legacy_debt(self):
        code, report = run_gates(REPO_ROOT, strict=True)
        legacy = report["gates"]["apply_kernel_tests"]["known_legacy_missing"]
        # --strict 有债必红、无债必绿（与报告自洽，不写死当前债数量）。
        self.assertEqual(code, 1 if legacy else 0, json.dumps(report, ensure_ascii=False))
        self.assertEqual(report["ok"], code == 0)

    def test_new_topic_without_test_fails_then_fix_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = make_fake_root(directory)
            code, report = run_gates(root)
            self.assertNotEqual(code, 0)
            self.assertFalse(report["ok"])
            self.assertEqual(report["gates"]["apply_kernel_tests"]["missing"], ["newtopic"])
            (root / "haotian-port/newtopic/test_apply_kernel.py").write_text("# fixed\n", encoding="utf-8")
            code, report = run_gates(root)
            self.assertEqual(code, 0, json.dumps(report, ensure_ascii=False))
            self.assertTrue(report["ok"])

    def test_kernel_step_order_violation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = make_fake_root(directory)
            (root / "haotian-port/newtopic/test_apply_kernel.py").write_text("# fixed\n", encoding="utf-8")
            kernel_yml = root / ".github/workflows/kernel.yml"
            lines = kernel_yml.read_text(encoding="utf-8").splitlines()
            lines[2], lines[3] = lines[3], lines[2]  # minicrypto 与 audio 换位
            kernel_yml.write_text("\n".join(lines) + "\n", encoding="utf-8")
            code, report = run_gates(root)
            self.assertNotEqual(code, 0)
            self.assertFalse(report["gates"]["kernel_yml_steps"]["ok"])

    def test_missing_gpu_preflight_call_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = make_fake_root(directory)
            (root / "haotian-port/newtopic/test_apply_kernel.py").write_text("# fixed\n", encoding="utf-8")
            payload = root / "haotian-port/persist-var/scripts/build_payload.py"
            payload.write_text("def check_gpu():\n    pass\n", encoding="utf-8")  # 只剩定义，删掉调用
            code, report = run_gates(root)
            self.assertNotEqual(code, 0)
            self.assertFalse(report["gates"]["build_payload_gpu_preflight"]["ok"])


if __name__ == "__main__":
    unittest.main()
