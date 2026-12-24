"""S1.2：为 kern_minimac.c 补 SANDBOX_SYSCALL_CHECK (request 2) 应答。

背景：上游 minisandbox_policy_syscall() 未实现请求 2，直接返回 0（未沙盒化），
BlastDoor 服务因此反复崩溃（CrashReporter 第一大崩溃源）。本变换新增分支：
boot-arg sandbox_blastdoor 默认开（=0 时放行返回 0）；当进程名含 BlastDoo
或 arg==0（自查是否已沙盒化）时返回 1，并打一次性日志。

风格说明：该文件现有字符串用法只有 strncmp/strnlen（经 libkern），
没有 string.h/strstr，故用 strncmp 子串扫描与其保持一致，不臆造头文件；
PE_parse_boot_argn 经 pexpert/pexpert.h 引入（新增一行包含）。
幂等：已含 SANDBOX_SYSCALL_CHECK 标记则原样返回。
"""
from pathlib import Path
import sys


def transform(text):
    if "SANDBOX_SYSCALL_CHECK" in text:
        return text

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, "upstream anchor changed: " + old[:70]
        text = text.replace(old, new, 1)

    replace("#include <sys/param.h>\n",
            "#include <sys/param.h>\n#include <pexpert/pexpert.h> /* PE_parse_boot_argn: sandbox_blastdoor */\n")
    replace("#define SANDBOX_SYSCALL_CONTAINER_PATH  4\n",
            "#define SANDBOX_SYSCALL_CONTAINER_PATH  4\n"
            "#define SANDBOX_SYSCALL_CHECK             2 /* 自查是否已沙盒化（BlastDoor 需要） */\n")
    branch = (
        "\tif (call == SANDBOX_SYSCALL_CHECK) {\n"
        "\t\t/* S1.2：BlastDoor 无沙盒会无限崩溃；按进程名或自查（arg==0）回答已沙盒化。 */\n"
        "\t\tuint32_t blastdoor_on = 1;\n"
        "\t\tstatic bool blastdoor_logged;\n"
        "\t\tbool is_blastdoor = false;\n"
        "\n"
        "\t\t(void)PE_parse_boot_argn(\"sandbox_blastdoor\", &blastdoor_on, sizeof(blastdoor_on));\n"
        "\t\tfor (const char *s = p->p_comm; *s != '\\0'; s++) {\n"
        "\t\t\tif (strncmp(s, \"BlastDoo\", 8) == 0) { is_blastdoor = true; break; }\n"
        "\t\t}\n"
        "\t\tif (blastdoor_on != 0 && (is_blastdoor || arg == 0)) {\n"
        "\t\t\tif (!blastdoor_logged) {\n"
        "\t\t\t\tblastdoor_logged = true;\n"
        "\t\t\t\tprintf(\"minisandbox: request 2 (SANDBOX_SYSCALL_CHECK) answered for %s[%d]\\n\", p->p_comm, proc_getpid(p));\n"
        "\t\t\t}\n"
        "\t\t\treturn 1;\n"
        "\t\t}\n"
        "\t\treturn 0;\n"
        "\t}\n"
    )
    replace("\tif (call == SANDBOX_SYSCALL_EXTENSION_ISSUE) {\n",
            branch + "\tif (call == SANDBOX_SYSCALL_EXTENSION_ISSUE) {\n")
    return text


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # 裸基线树（未跑 xnu26/apply.sh）时只有 xnu/files
        path = root / tree / "bsd/kern/kern_minimac.c"
        changes.append((path, transform(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
