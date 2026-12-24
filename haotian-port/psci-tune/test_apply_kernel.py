#!/usr/bin/env python3
"""主机测试 S1.6② PSCI CL5 宽限：临时副本结构断言 + 反向克隆。

用法：test_apply_kernel.py <kernel-tree>
完整编译由 kernel CI 覆盖；本测试断言 15 秒宽限的设置点与闲置门控，
并确认 C4 状态 ID 路径未被改动字面量。
"""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import transform  # noqa: E402


def check(text):
    assert "static uint64_t psci_cl5_ready_abs;" in text, "缺宽限截止时刻声明"
    assert "15ULL * NSEC_PER_SEC" in text, "缺 15 秒宽限设置"
    assert "now >= psci_cl5_ready_abs" in text, "缺 CL5 宽限门控"
    assert "PSCI_CL5_STATE_ID" in text and "PSCI_C4_STATE_ID" in text, "C4/CL5 状态 ID 应保留"
    enable = text.index("os_atomic_store(&psci_cl5_enabled, true, release);")
    ready = text.index("psci_cl5_ready_abs +=", enable)
    assert enable < ready, "宽限时刻必须在 CL5 使能后设置"


def expect_fail(text, label):
    try:
        check(text)
    except AssertionError:
        return
    raise AssertionError("克隆应失败但通过了: " + label)


def main():
    root = Path(sys.argv[1])
    source = root / "xnu/files/osfmk/arm64/psci_smp.c"
    original = source.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        copied = Path(directory) / "psci_smp.c"
        copied.write_text(original, encoding="utf-8")
        transformed = transform(copied.read_text(encoding="utf-8"))
        check(transformed)
        assert transformed == transform(transformed), "变换应幂等"
        expect_fail(transformed.replace("15ULL", "0ULL"), "宽限被改零")
        expect_fail(transformed.replace("now >= psci_cl5_ready_abs", "true"), "门控被删")
    print("PASS S1.6 psci-tune: CL5 使能后 15 秒宽限、闲置门控与 C4 路径均在，克隆必败")


if __name__ == "__main__":
    main()
