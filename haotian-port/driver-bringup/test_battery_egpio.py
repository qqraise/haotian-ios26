#!/usr/bin/env python3
"""主机测试 S1.6③ 电池 EGPIO 核查守卫：跳过结论可复现，上游变化先失败。

用法：test_battery_egpio.py <kernel-tree>
核查依据（固定上游 annibale_battery.c）：
- 全文无 EGPIO、无 (1u<<11) 模式（方案设想的 cfg 兜底行不存在）；
- saved_cfg/input_cfg 推导在 212/940/1067 行，样本结束已恢复 CFG/IO；
- 故 EGPIO 兜底与"每读一字恢复"均跳过（见 apply_kernel.py 注释），
  本测试只守卫该结论与既有 battery_readonly 隔离不回归。
"""
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import transform  # noqa: E402


def check_absent(text):
    assert "EGPIO" not in text, "上游出现 EGPIO 后应回头实现兜底，本守卫失败提示补做"
    assert "1u << 11" not in text and "1u<<11" not in text, "上游出现 bit11 模式后应回头实现"
    assert "wr(pin, 0, saved_cfg[pin]);" in text, "样本结束的 CFG 恢复应存在"


def expect_fail(text, label):
    try:
        check_absent(text)
    except AssertionError:
        return
    raise AssertionError("注入克隆应失败但通过了: " + label)


def main():
    root = Path(sys.argv[1])
    source = root / "xnu/files/bsd/dev/annibale/annibale_battery.c"
    original = source.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        copied = Path(directory) / "annibale_battery.c"
        shutil.copy2(source, copied)
        text = copied.read_text(encoding="utf-8")
        check_absent(text)
        # 既有隔离变换在临时副本上仍可应用（含已应用过的树则原样返回由 transform 自身保证的路径除外）。
        if "static bool haotian_battery_readonly;" not in text:
            transformed = transform(text)
            assert "haotian_battery_readonly" in transformed
            check_absent(transformed)
        else:
            # CI 中该文件可能已被 driver-bringup 步先行变换：断言隔离标记仍在。
            assert "battery_readonly" in text
        expect_fail(text + "\n/* (1u << 11) */\n", "注入 bit11 模式")
    print("PASS S1.6 battery egpio guard: 上游无 EGPIO/bit11 锚点、CFG 恢复与 readonly 隔离均在，注入克隆必败")


if __name__ == "__main__":
    main()
