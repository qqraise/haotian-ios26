"""S1.6②：psci_smp.c 补 15 秒 CL5 启动宽限。

CL5 使能后记录 psci_cl5_ready_abs（ticks）；psci_smp_cpu_idle() 仅当
now >= 该时刻时才尝试 CL5，杜绝从核拉起早期竞态误入 CL5。
沿用本文件 nanoseconds_to_absolutetime + mach_absolute_time() 既有风格，
不改 PSCI 状态 ID、期望掩码与 C4 路径。
幂等：已含 psci_cl5_ready_abs 标记则原样返回。
"""
from pathlib import Path
import sys


def transform(text):
    if "psci_cl5_ready_abs" in text:
        return text

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, "upstream anchor changed: " + old[:80]
        text = text.replace(old, new, 1)

    replace("static uint64_t psci_cl5_min_ticks;",
            "static uint64_t psci_cl5_min_ticks;\n"
            "static uint64_t psci_cl5_ready_abs; /* S1.6：CL5 宽限截止时刻（ticks），使能后 15 秒内不入 CL5 */")
    replace("\t\t\t\t\t\tos_atomic_store(&psci_cl5_enabled, true, release);\n",
            "\t\t\t\t\t\tos_atomic_store(&psci_cl5_enabled, true, release);\n"
            "\t\t\t\t\t\tnanoseconds_to_absolutetime(15ULL * NSEC_PER_SEC, &psci_cl5_ready_abs);\n"
            "\t\t\t\t\t\tpsci_cl5_ready_abs += mach_absolute_time(); /* 从核启动宽限，防早期竞态误入 CL5 */\n")
    replace("\tif (cluster == 1u &&\n"
            "\t    os_atomic_load(&psci_cl5_enabled, acquire) &&\n",
            "\tif (cluster == 1u && now >= psci_cl5_ready_abs && /* S1.6：宽限期内跳过 CL5，走 C4 */\n"
            "\t    os_atomic_load(&psci_cl5_enabled, acquire) &&\n")
    return text


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # 裸基线树（未跑 xnu26/apply.sh）时只有 xnu/files
        path = root / tree / "osfmk/arm64/psci_smp.c"
        changes.append((path, transform(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
