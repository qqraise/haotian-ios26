#!/usr/bin/env python3
"""主机测试 S1.2 BlastDoor 沙盒应答：真实锚点结构断言 + 最小片段编译运行。

用法：test_apply_kernel.py <kernel-tree>
真实文件经临时目录副本变换（不改源树）；行为用含真实锚点文本的最小
minisandbox_policy_syscall 片段验证，删掉插入分支的克隆必须失败。
完整 kern_minimac.c 的编译由 kernel CI 的内核构建覆盖。
"""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import transform  # noqa: E402

FRAGMENT = (
    "#include <sys/param.h>\n"
    "#include <stdbool.h>\n#include <stdint.h>\n#include <stdio.h>\n"
    "#include <string.h>\n#include <stdlib.h>\n"
    "struct proc { char p_comm[32]; };\n"
    "int proc_getpid(struct proc *p) { (void)p; return 42; }\n"
    "static int boot_value = -1;\n"
    "int PE_parse_boot_argn(const char *name, void *out, unsigned size) {\n"
    "\t(void)size;\n"
    "\tif (strcmp(name, \"sandbox_blastdoor\") == 0 && boot_value >= 0) { memcpy(out, &boot_value, 4); return 1; }\n"
    "\treturn 0;\n}\n"
    "#define SANDBOX_SYSCALL_EXTENSION_ISSUE 5\n"
    "#define SANDBOX_SYSCALL_CONTAINER_PATH  4\n"
    "static int minisandbox_extension_issue(struct proc *p, user_addr_t a) { (void)p; (void)a; return 1001; }\n"
    "static int\nminisandbox_policy_syscall(struct proc *p, int call, user_addr_t arg)\n{\n"
    "\tif (call == SANDBOX_SYSCALL_EXTENSION_ISSUE) {\n"
    "\t\treturn minisandbox_extension_issue(p, arg);\n"
    "\t}\n\treturn 0;\n}\n"
    "static struct proc proc_hit = { \"MessagesBlastDoo\" };\n"
    "static struct proc proc_other = { \"launchd\" };\n"
    "int main(void) {\n"
    "\tint fails = 0;\n"
    "\tboot_value = -1; fails += minisandbox_policy_syscall(&proc_hit, 2, 0x1000) != 1;\n"
    "\tfails += minisandbox_policy_syscall(&proc_other, 2, 0) != 1;\n"
    "\tboot_value = 0; fails += minisandbox_policy_syscall(&proc_hit, 2, 0x1000) != 0;\n"
    "\tboot_value = -1; fails += minisandbox_policy_syscall(&proc_other, 2, 0x1000) != 0;\n"
    "\tfails += minisandbox_policy_syscall(&proc_hit, 5, 0x1000) != 1001;\n"
    "\tfprintf(stderr, \"%d\\n\", fails); return fails != 0;\n}\n"
)


def check(text):
    assert "#define SANDBOX_SYSCALL_CHECK             2" in text, "缺 CHECK 定义行"
    assert "sandbox_blastdoor" in text
    assert "BlastDoo" in text
    assert "return 1;" in text
    branch = text.index("\tif (call == SANDBOX_SYSCALL_CHECK)")
    assert branch < text.index("\tif (call == SANDBOX_SYSCALL_EXTENSION_ISSUE) {"), "分支必须在 EXTENSION_ISSUE 之前"


def expect_fail(text, label):
    try:
        check(text)
    except AssertionError:
        return
    raise AssertionError("克隆应失败但通过了: " + label)


def compile_and_run(text, directory, name):
    source = Path(directory) / (name + ".c")
    binary = Path(directory) / name
    source.write_text(text, encoding="utf-8")
    subprocess.run(["clang", "-std=gnu17", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=address,undefined", str(source), "-o", str(binary)], check=True)
    return subprocess.run([str(binary)], capture_output=True, text=True)


def main():
    root = Path(sys.argv[1])
    real_path = root / "xnu/files/bsd/kern/kern_minimac.c"
    original = real_path.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        copied = Path(directory) / "kern_minimac.c"
        copied.write_text(original, encoding="utf-8")
        transformed = transform(copied.read_text(encoding="utf-8"))
        check(transformed)
        assert transformed == transform(transformed), "变换应幂等"
        # 反向断言：删掉插入分支与定义后结构检查必败。
        stripped = transformed.replace("#define SANDBOX_SYSCALL_CHECK", "#define SANDBOX_SYSCALL_CHECK_GONE")
        expect_fail(stripped, "CHECK 定义被删")
        # 行为：最小片段（真实锚点）变换后编译运行应全过。
        # 主机无 pexpert 头：编译副本删掉该包含行，PE_parse 用桩提供（内核编译含该头）。
        fragment = transform(FRAGMENT).replace(
            "#include <pexpert/pexpert.h> /* PE_parse_boot_argn: sandbox_blastdoor */\n", "")
        ok = compile_and_run(fragment, directory, "blastdoor_ok")
        assert ok.returncode == 0 and ok.stderr.strip() == "0", (ok.returncode, ok.stdout, ok.stderr)
        # 克隆回无分支片段：BlastDoor 用例必败（对照证明分支必要）。
        bad = compile_and_run(FRAGMENT, directory, "blastdoor_plain")
        assert bad.returncode != 0, "无分支克隆应失败"
    print("PASS S1.2 sandbox CHECK: 默认开启、BlastDoo/arg==0 返回 1、=0 放行、他请求不吞，删分支克隆必败")


if __name__ == "__main__":
    main()
