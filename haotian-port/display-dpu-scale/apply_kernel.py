"""S1.3：为 MiniFramebufferDpuScale.inc 增加 haotian QSEED3LITE 上采样路径。

四处精确改造（锚点见任务书，均为唯一锚点替换）：
1. struct dpu_scale_plan_t 的 preload 改为 preload[2]（vig0/vig1 各一份）；
2. 新增 TUNABLE：gDpuSeam（"dpu_seam"，默认 1，中缝重叠开关）与
   gDpuHaotian（"fb_haotian"，默认 0），沿用本文件既有 gDpuScale 的
   TUNABLE 风格；主机测试宏下改为普通变量以便单测赋值；
3. dpu_scale_plan()：haotian 时放宽拒绝条件为至多 4 倍上采样，上采样时
   init_x0/init_y 取 0；dpu_seam==1 时 vig0/vig1 在中缝各多读 2 列邻域像素
   （src_w[0]=split+2、src_x[1]=split-2），preload 取 0x02040204/0x02060206；
   K90 下采样路径逐字不变；
4. flip_config_scale() 按管道取 plan.preload[p]。

幂等：已含 gDpuSeam 标记则原样返回。
"""
from pathlib import Path
import sys


def transform(text):
    if "gDpuSeam" in text:
        return text

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, "upstream anchor changed: " + old[:80]
        text = text.replace(old, new, 1)

    replace('#ifndef FB_DPU_SCALE_HOST_TEST\nstatic TUNABLE(uint32_t, gDpuScale, "fb_dpu_scale", 0);\n#endif\n',
            '#ifndef FB_DPU_SCALE_HOST_TEST\n'
            'static TUNABLE(uint32_t, gDpuScale, "fb_dpu_scale", 0);\n'
            'static TUNABLE(uint32_t, gDpuSeam, "dpu_seam", 1);\n'
            'static TUNABLE(uint32_t, gDpuHaotian, "fb_haotian", 0);\n'
            '#else\n'
            'static uint32_t gDpuSeam = 1, gDpuHaotian; /* 主机单测：直接赋值两个新开关 */\n'
            '#endif\n')
    replace("\tuint32_t preload, qseed_op_mode;\n",
            "\tuint32_t preload[2], qseed_op_mode; /* [0]=vig0, [1]=vig1（S1.3 中缝像素可不同） */\n")
    replace("\tif (src_w < dst_w || src_h < dst_h || src_w > dst_w * 4u || src_h > dst_h * 4u) {\n"
            "\t\treturn false;\n\t}\n",
            "\t/* S1.3：haotian 允许至多 4 倍硬件上采样；K90 下采样拒绝条件逐字保留。 */\n"
            "\tif (gDpuHaotian == 1) {\n"
            "\t\tif (src_w * 4u < dst_w || src_h * 4u < dst_h || src_w > dst_w * 4u || src_h > dst_h * 4u) {\n"
            "\t\t\treturn false;\n"
            "\t\t}\n"
            "\t} else if (src_w < dst_w || src_h < dst_h || src_w > dst_w * 4u || src_h > dst_h * 4u) {\n"
            "\t\treturn false;\n"
            "\t}\n")
    replace("\tint64_t init_x0 = (int64_t) (step_h - FLIP_QSEED3_PHASE_UNIT) / 2;\n"
            "\tint64_t init_y = (int64_t) (step_v - FLIP_QSEED3_PHASE_UNIT) / 2;\n",
            "\tint64_t init_x0 = (int64_t) (step_h - FLIP_QSEED3_PHASE_UNIT) / 2;\n"
            "\tint64_t init_y = (int64_t) (step_v - FLIP_QSEED3_PHASE_UNIT) / 2;\n"
            "\n"
            "\tif (gDpuHaotian == 1 && (src_w < dst_w || src_h < dst_h)) {\n"
            "\t\tinit_x0 = 0; /* 上采样从源像素 0 起步，不沿用下采样居中相位 */\n"
            "\t\tinit_y = 0;\n"
            "\t}\n")
    replace("\tif (split_x == 0 || split_x >= src_w) {\n"
            "\t\treturn false;\n"
            "\t}\n",
            "\tif (split_x == 0 || split_x >= src_w) {\n"
            "\t\treturn false;\n"
            "\t}\n"
            "\t/* S1.3 中缝重叠：仅 haotian 上采样且 dpu_seam==1、且中缝两侧各有 2 列可用时启用。 */\n"
            "\tbool seam_overlap = gDpuHaotian == 1 && (src_w < dst_w || src_h < dst_h) &&\n"
            "\t    gDpuSeam == 1 && split_x >= 2u && src_w - split_x >= 2u;\n")
    replace("\tout->src_x[0] = 0;\n"
            "\tout->src_w[0] = split_x;\n"
            "\tout->src_x[1] = split_x;\n"
            "\tout->src_w[1] = src_w - split_x;\n",
            "\tout->src_x[0] = 0;\n"
            "\tout->src_w[0] = split_x;\n"
            "\tout->src_x[1] = split_x;\n"
            "\tout->src_w[1] = src_w - split_x;\n"
            "\tif (seam_overlap) {\n"
            "\t\tout->src_w[0] = split_x + 2u; /* vig0 多读中缝右侧 2 列 */\n"
            "\t\tout->src_x[1] = split_x - 2u; /* vig1 多读中缝左侧 2 列，双线性滤波有真实邻域 */\n"
            "\t\tout->src_w[1] = src_w - (split_x - 2u);\n"
            "\t}\n")
    replace("\tout->preload = FLIP_QSEED3_PRELOAD_QSEED4;\n",
            "\tout->preload[0] = FLIP_QSEED3_PRELOAD_QSEED4;\n"
            "\tout->preload[1] = FLIP_QSEED3_PRELOAD_QSEED4;\n"
            "\tif (seam_overlap) {\n"
            "\t\tout->preload[0] = 0x02040204u;\n"
            "\t\tout->preload[1] = 0x02060206u;\n"
            "\t}\n")
    replace("\t\t\tflip_wr(q + FLIP_QSEED3_PRELOAD, plan.preload);\n",
            "\t\t\tflip_wr(q + FLIP_QSEED3_PRELOAD, plan.preload[p]);\n")
    return text


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # 裸基线树（未跑 xnu26/apply.sh）时只有 xnu/files
        path = root / tree / "iokit/Kernel/MiniFramebufferDpuScale.inc"
        changes.append((path, transform(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
