#!/usr/bin/env python3
"""主机测试 S1.4 VM/IOSurface OOM 防护：临时树副本结构断言 + 反向克隆。

用法：test_vm_oom_guard.py <kernel-tree>
MiniIOSurface.cpp 依赖完整 IOKit 构建环境，主机不伪造编译通过；
仅对变换后文本做结构断言，并验证改回 MiB(1)、删退避条件必败。
"""
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import PATCH_NAME, apply_tree  # noqa: E402


def check_patch(text):
    assert "+#define VMGO_MAX_KDATA_SIZE     0" in text, "patch 应为 0（对齐空格照原行）"
    assert "+#define VMGO_MAX_KDATA_SIZE     MiB(1)" not in text, "旧 MiB(1) 应消除"


def check_surface(text):
    assert "gSurfaceOomCount" in text, "缺 OOM 计数器"
    assert "evicted_count" in text and "evicted[i]->release();" in text, "缺锁外驱逐释放"
    assert text.count("inTaskWithOptions(kernel_task") == 2, "应有首次分配 + 驱逐后重试一次"
    assert "(gSurfaceOomCount & (gSurfaceOomCount - 1)) == 0" in text, "缺指数退避条件"
    evict = text.index("首次分配失败时驱逐")
    assert text.index("IOLockUnlock(gSurfaceKeptLock)", evict) < text.index("evicted[i]->release()"), "必须锁外释放"


def expect_fail(check, text, label):
    try:
        check(text)
    except AssertionError:
        return
    raise AssertionError("克隆应失败但通过了: " + label)


def main():
    root = Path(sys.argv[1])
    patch_src = root / "xnu26/patches" / PATCH_NAME
    surface_src = root / "xnu/files/iokit/Kernel/MiniIOSurface.cpp"
    assert patch_src.exists() and surface_src.exists(), f"missing inputs under {root}"
    with tempfile.TemporaryDirectory() as directory:
        tree = Path(directory) / "kernel"
        (tree / "xnu26/patches").mkdir(parents=True)
        (tree / "xnu/files/iokit/Kernel").mkdir(parents=True)
        shutil.copy2(patch_src, tree / "xnu26/patches" / PATCH_NAME)
        shutil.copy2(surface_src, tree / "xnu/files/iokit/Kernel/MiniIOSurface.cpp")
        apply_tree(tree)
        patch_text = (tree / "xnu26/patches" / PATCH_NAME).read_text(encoding="utf-8")
        surface_text = (tree / "xnu/files/iokit/Kernel/MiniIOSurface.cpp").read_text(encoding="utf-8")
        check_patch(patch_text)
        check_surface(surface_text)
        apply_tree(tree)  # 幂等：第二次不应改变内容
        assert (tree / "xnu26/patches" / PATCH_NAME).read_text(encoding="utf-8") == patch_text
        assert (tree / "xnu/files/iokit/Kernel/MiniIOSurface.cpp").read_text(encoding="utf-8") == surface_text
        expect_fail(check_patch, patch_text.replace("     0\n", "     MiB(1)\n"), "改回 MiB(1)")
        expect_fail(check_surface, surface_text.replace("(gSurfaceOomCount & (gSurfaceOomCount - 1)) == 0", "true"), "删退避")
        expect_fail(check_surface, surface_text.replace("evicted[i]->release();", "/* 不释放 */"), "删驱逐释放")
    print("PASS S1.4 VM OOM: MiB(1)->0、锁外驱逐重试、1/2/4/8 退避日志均在，改回旧值必败")


if __name__ == "__main__":
    main()
