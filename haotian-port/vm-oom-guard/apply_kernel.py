"""S1.4：VM 碎片化与 MiniIOSurface OOM 防护（三处）。

1. xnu26/patches/75-osfmk%vm%vm_map_store.c.patch：VMGO_MAX_KDATA_SIZE 由
   MiB(1) 改为 0，消除小数据分配的 VMGO 碎片（对齐空格照原行保留）；
2. MiniIOSurface.cpp surfaceMemory()：首次 inTaskWithOptions() 失败时，
   在 gSurfaceKeptLock 下摘取空闲保留内存、锁外 release() 后重试一次分配
   （沿用本文件既有锁风格，不新增 API）；
3. MiniIOSurface.cpp 无内存日志：计数后仅在第 1、2、4、8... 次（2 的幂）
   打印，避免 OOM 时日志刷屏。页计数快照因本文件未包含 vm_page 头、
   API 未在本仓核对，不臆造外部符号，本轮仅做退避（见方案说明）。

幂等：patch 已为 0 / cpp 已含 gSurfaceOomCount 时原样返回。
"""
from pathlib import Path
import sys

PATCH_NAME = "75-osfmk%vm%vm_map_store.c.patch"


def transform_patch(text):
    if "VMGO_MAX_KDATA_SIZE     0" in text:
        return text
    old = "+#define VMGO_MAX_KDATA_SIZE     MiB(1)\n"
    assert text.count(old) == 1, "unexpected vm_map_store patch anchor"
    return text.replace(old, "+#define VMGO_MAX_KDATA_SIZE     0\n", 1)


def transform_surface(text):
    if "gSurfaceOomCount" in text:
        return text

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, "upstream anchor changed: " + old[:80]
        text = text.replace(old, new, 1)

    replace("static uint32_t         gSurfaceUnheld;",
            "static uint32_t         gSurfaceUnheld;\n"
            "static uint32_t         gSurfaceOomCount;        /* 无内存失败次数：日志只在 2 的幂次打印 */")
    replace("\tif (memory == NULL) {\n"
            "\t\tmemory = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, kIODirectionInOut | kIOMemoryKernelUserShared, bytes,\n"
            "\t\t    PAGE_SIZE);\n"
            "\t\tif (memory != NULL) {\n"
            "\t\t\tFlushPoC_DcacheRegion((vm_offset_t) memory->getBytesNoCopy(), bytes);\n"
            "\t\t}\n"
            "\t}\n"
            "\treturn memory;\n",
            "\tif (memory == NULL) {\n"
            "\t\tmemory = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, kIODirectionInOut | kIOMemoryKernelUserShared, bytes,\n"
            "\t\t    PAGE_SIZE);\n"
            "\t\tif (memory != NULL) {\n"
            "\t\t\tFlushPoC_DcacheRegion((vm_offset_t) memory->getBytesNoCopy(), bytes);\n"
            "\t\t}\n"
            "\t}\n"
            "\tif (memory == NULL && gSurfaceKeptLock != NULL) {\n"
            "\t\t/* S1.4：首次分配失败时驱逐空闲保留内存（锁下摘取、锁外释放）后重试一次。 */\n"
            "\t\tIOBufferMemoryDescriptor *evicted[SURFACE_KEPT];\n"
            "\t\tunsigned evicted_count = 0;\n"
            "\n"
            "\t\tIOLockLock(gSurfaceKeptLock);\n"
            "\t\tfor (unsigned i = 0; i < SURFACE_KEPT; i++) {\n"
            "\t\t\tif (gSurfaceKept[i].memory != NULL && !gSurfaceKept[i].busy) {\n"
            "\t\t\t\tevicted[evicted_count++] = gSurfaceKept[i].memory;\n"
            "\t\t\t\tgSurfaceKept[i].memory = NULL;\n"
            "\t\t\t\tgSurfaceKept[i].clear = false;\n"
            "\t\t\t\tgSurfaceKept[i].since = 0;\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t\tIOLockUnlock(gSurfaceKeptLock);\n"
            "\t\tfor (unsigned i = 0; i < evicted_count; i++) {\n"
            "\t\t\tevicted[i]->release();\n"
            "\t\t}\n"
            "\t\tif (evicted_count != 0) {\n"
            "\t\t\tmemory = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, kIODirectionInOut | kIOMemoryKernelUserShared, bytes,\n"
            "\t\t\t    PAGE_SIZE);\n"
            "\t\t\tif (memory != NULL) {\n"
            "\t\t\t\tFlushPoC_DcacheRegion((vm_offset_t) memory->getBytesNoCopy(), bytes);\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t}\n"
            "\treturn memory;\n")
    replace("\tif (s->memory == NULL) {\n"
            "\t\tIOLog(\"MiniIOSurface: no memory for %u bytes (%u surfaces, %llu MB in use)\\n\", alloc, gSurfaceCount,\n"
            "\t\t    gSurfaceBytes >> 20);\n",
            "\tif (s->memory == NULL) {\n"
            "\t\tgSurfaceOomCount++; /* S1.4 退避：仅第 1、2、4、8... 次打印，避免刷屏 */\n"
            "\t\tif (gSurfaceOomCount == 1 || (gSurfaceOomCount & (gSurfaceOomCount - 1)) == 0) {\n"
            "\t\t\tIOLog(\"MiniIOSurface: no memory for %u bytes (%u surfaces, %llu MB in use)\\n\", alloc, gSurfaceCount,\n"
            "\t\t\t    gSurfaceBytes >> 20);\n"
            "\t\t}\n")
    return text


def apply_tree(root):
    root = Path(root)
    changes = []
    patch = root / "xnu26/patches" / PATCH_NAME
    if patch.exists():
        changes.append((patch, transform_patch(patch.read_text(encoding="utf-8"))))
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # 裸基线树（未跑 xnu26/apply.sh）时只有 xnu/files
        path = root / tree / "iokit/Kernel/MiniIOSurface.cpp"
        changes.append((path, transform_surface(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
