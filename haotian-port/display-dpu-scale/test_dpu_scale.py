#!/usr/bin/env python3
"""主机测试 S1.3 DPU 上采样：结构断言 + 真实 dpu_scale_plan() 抽取编译运行。

用法：test_dpu_scale.py <kernel-tree>
从变换后的真实文本中抽取 FLIP_* 定义、struct 与 dpu_scale_plan() 函数体
编译运行（不是伪造的副本）；回退到旧结构（标量 preload）时编译必败，
K90 下采样拒绝条件字符串必须逐字保留。不改源树文件。
"""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import transform  # noqa: E402

HARNESS_MAIN = r'''
static int fails;
static void expect(bool cond, const char *what) { if (!cond) { fprintf(stderr, "FAIL %s\n", what); fails++; } }
int main(void) {
	struct dpu_scale_plan_t plan;
	/* K90 下采样回归：1206x2622 -> 578+578 x 2510，两路 preload 均为 QSEED4。 */
	gDpuHaotian = 0; gDpuSeam = 1;
	expect(dpu_scale_plan(1206, 2622, 578, 578, 2510, 5312, FLIP_FOURCC_BGRA, 0x8000u, 0, &plan), "k90 downscale");
	expect(plan.preload[0] == FLIP_QSEED3_PRELOAD_QSEED4 && plan.preload[1] == FLIP_QSEED3_PRELOAD_QSEED4, "k90 preload");
	expect(plan.src_w[0] + plan.src_w[1] == 1206 && plan.scale_enable, "k90 split");
	/* haotian 上采样中缝重叠：1320x2868 -> 720+720 x 3200。 */
	gDpuHaotian = 1; gDpuSeam = 1;
	expect(dpu_scale_plan(1320, 2868, 720, 720, 3200, 5312, FLIP_FOURCC_BGRA, 0x8000u, 0, &plan), "haotian upscale seam");
	/* split_x 由下取整的 phase step 决定：720*floor((1320<<21)/1440)>>21 = 659，故重叠后 661/657。 */
	expect(plan.src_w[0] == 661 && plan.src_x[1] == 657 && plan.src_w[1] == 663, "seam split 661/657");
	expect(plan.preload[0] == 0x02040204u && plan.preload[1] == 0x02060206u, "seam preload");
	expect(plan.init_phase_x[0] == 0 && plan.init_phase_y == 0, "upscale init 0");
	/* haotian 上采样关中缝：无重叠、preload 回到 QSEED4。 */
	gDpuSeam = 0;
	expect(dpu_scale_plan(1320, 2868, 720, 720, 3200, 5312, FLIP_FOURCC_BGRA, 0x8000u, 0, &plan), "haotian upscale noseam");
	expect(plan.src_w[0] == 659 && plan.src_x[1] == 659 && plan.src_w[1] == 661, "noseam split 659");
	expect(plan.preload[0] == FLIP_QSEED3_PRELOAD_QSEED4 && plan.preload[1] == FLIP_QSEED3_PRELOAD_QSEED4, "noseam preload");
	/* 较小源上采样到同一面板仍合法且重叠成立。 */
	gDpuSeam = 1;
	expect(dpu_scale_plan(1206, 2622, 720, 720, 3200, 5312, FLIP_FOURCC_BGRA, 0x8000u, 0, &plan), "1206 upscale");
	expect(plan.src_x[1] + plan.src_w[1] == 1206 && plan.src_w[0] == plan.src_x[1] + 4, "1206 seam overlap");
	/* K90 上采样仍拒绝；超过 4 倍上采样拒绝。 */
	gDpuHaotian = 0;
	expect(!dpu_scale_plan(1320, 2868, 720, 720, 3200, 5312, FLIP_FOURCC_BGRA, 0x8000u, 0, &plan), "k90 upscale rejected");
	gDpuHaotian = 1;
	expect(!dpu_scale_plan(300, 2868, 720, 720, 3200, 5312, FLIP_FOURCC_BGRA, 0x8000u, 0, &plan), "4x upscale rejected");
	fprintf(stderr, "%d\n", fails);
	return fails != 0;
}
'''


def extract(text):
    defines_start = text.index("#define FLIP_SSPP_SRC_UNPACK_PATTERN")
    defines_end = text.index("#define FLIP_FOURCC_L10R")
    defines_end = text.index("\n", defines_end) + 1
    defines = text[defines_start:defines_end]
    struct_start = text.index("struct dpu_scale_plan_t {")
    struct_end = text.index("};", struct_start) + 2
    struct = text[struct_start:struct_end] + "\n"
    func_start = text.index("static bool\ndpu_scale_plan(")
    brace = text.index("{", func_start)
    depth = 1
    pos = brace + 1
    while depth:
        depth += (text[pos] == "{") - (text[pos] == "}")
        pos += 1
    function = text[func_start:pos] + "\n"
    return defines + struct + function


def check_structure(text):
    assert "uint32_t preload[2]" in text, "缺 preload[2]"
    assert "gDpuSeam" in text and '"dpu_seam"' in text, "缺 dpu_seam TUNABLE"
    assert "src_w < dst_w || src_h < dst_h || src_w > dst_w * 4u" in text, "K90 拒绝条件应逐字保留"
    assert "src_w * 4u < dst_w" in text, "缺 haotian 放宽拒绝条件"
    assert "0x02040204" in text and "0x02060206" in text, "缺中缝 preload"
    assert "plan.preload[p]" in text, "flip 应按管道取 preload[p]"
    assert "out->preload =" not in text, "标量 preload 赋值应已消除"


def expect_fail(text, label):
    try:
        check_structure(text)
    except AssertionError:
        return
    raise AssertionError("克隆应失败但通过了: " + label)


def build(text, directory, name):
    source = Path(directory) / (name + ".c")
    binary = Path(directory) / name
    prelude = ("#include <stdbool.h>\n#include <stdint.h>\n#include <stdio.h>\n"
               "static uint32_t gDpuSeam = 1, gDpuHaotian;\n")
    source.write_text(prelude + extract(text) + HARNESS_MAIN, encoding="utf-8")
    subprocess.run(["clang", "-std=gnu17", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=address,undefined", str(source), "-o", str(binary)],
                   check=True, capture_output=True, text=True)
    return binary


def main():
    root = Path(sys.argv[1])
    real_path = root / "xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc"
    original = real_path.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        copied = Path(directory) / "MiniFramebufferDpuScale.inc"
        copied.write_text(original, encoding="utf-8")
        transformed = transform(copied.read_text(encoding="utf-8"))
        check_structure(transformed)
        assert transformed == transform(transformed), "变换应幂等"
        binary = build(transformed, directory, "dpu_ok")
        result = subprocess.run([str(binary)], capture_output=True, text=True)
        assert result.returncode == 0 and result.stderr.strip() == "0", (result.returncode, result.stderr)
        # 反向断言：回退旧结构（标量 preload）编译必败；删中缝字面量结构必败。
        # 用"把数组改回标量"的克隆构造旧结构，与输入树是否已被先行变换无关。
        scalar_back = transformed.replace("uint32_t preload[2], qseed_op_mode;", "uint32_t preload, qseed_op_mode;")
        assert scalar_back != transformed
        try:
            build(scalar_back, directory, "dpu_old")
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("旧结构编译应失败")
        expect_fail(transformed.replace("0x02060206", "0x02040204"), "中缝 preload 被改")
    print("PASS S1.3 DPU: K90 下采样回归、haotian 上采样中缝 661/657、无缝 659 与 4 倍上限均对，旧结构必败")


if __name__ == "__main__":
    main()
