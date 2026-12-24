#!/usr/bin/env python3
"""主机测试 S1.6① GPU DCVS 小改：临时副本结构断言 + 反向克隆。

用法：test_apply_kernel.py <kernel-tree>
完整编译由 kernel CI 覆盖；本测试断言默认值 7、"<=0 不封顶" 语义、
HFI 30 一次性降频与故障分支调用点，并确认 dcvs_drain 未被改动。
"""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import transform  # noqa: E402


def check(text, original):
    assert "uint32_t adreno8_boost_lvl = 7;" in text, "默认档位应为 7"
    assert 'PE_parse_boot_argn("adreno8_boost_lvl"' in text, "缺 boot-arg 解析"
    assert "adreno8_boost_lvl == 0 ? adreno8_speed_asked : adreno8_boost_lvl" in text, "缺 0=不封顶语义"
    assert 'adreno8_hfi_send(30, msg, 3, "fault cool down")' in text, "缺 HFI 30 降频"
    assert "static bool cooled_down;" in text, "缺一次性守卫"
    assert text.count("adreno8_fault_cool_down();\n") == 2, "两处故障分支都应调用降频"
    assert text.count("dcvs_drain") == original.count("dcvs_drain"), "dcvs_drain 不应被改动"


def expect_fail(text, original, label):
    try:
        check(text, original)
    except AssertionError:
        return
    raise AssertionError("克隆应失败但通过了: " + label)


def main():
    root = Path(sys.argv[1])
    source = root / "xnu/files/bsd/dev/adreno8/adreno8_hfi.c"
    original = source.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        copied = Path(directory) / "adreno8_hfi.c"
        copied.write_text(original, encoding="utf-8")
        transformed = transform(copied.read_text(encoding="utf-8"))
        check(transformed, original)
        assert transformed == transform(transformed), "变换应幂等"
        expect_fail(transformed.replace("adreno8_boost_lvl = 7", "adreno8_boost_lvl = 3"), original, "默认档位被改")
        expect_fail(transformed.replace("\t\tadreno8_fault_cool_down();\n", "", 1), original, "删一处降频调用")
    print("PASS S1.6 gpu-dcvs: boost 默认 7/0 不封顶、HFI30 一次性降频、dcvs_drain 不动，克隆必败")


if __name__ == "__main__":
    main()
