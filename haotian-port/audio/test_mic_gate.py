#!/usr/bin/env python3
"""主机测试 S1.1 麦克风门控：haotian 下绝不触 GPIO182/183。

用法：test_mic_gate.py [kernel-tree]
- 内核树可选：传入时读取真实 annibale_mic.c 副本做结构断言；
- 行为断言始终用临时目录里的最小片段编译运行（不改 .tmp 源文件）：
  片段含真实锚点文本与 PIN_DMIC23_EN/PIN_DMIC01_EN 桩调用，克隆回无门控版本必败。
"""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import transform_mic  # noqa: E402

FRAGMENT = (
    "#include <stdbool.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <string.h>\n#include <stdlib.h>\n"
    "#define PIN_DMIC23_EN 182u\n#define PIN_DMIC01_EN 183u\n"
    "#define say(...) printf(\"dmic: \" __VA_ARGS__)\n"
    "static bool mic_hw_prepared;\nstatic int pin_calls;\n"
    "static int args; static char **arg;\n"
    "int PE_parse_boot_argn(const char *name, void *out, unsigned size) {\n"
    "\tsize_t n = strlen(name); (void)size;\n"
    "\tfor (int i = 1; i < args; i++) {\n"
    "\t\tif (strncmp(arg[i], name, n) == 0 && arg[i][n] == '=') { int v = atoi(arg[i] + n + 1); memcpy(out, &v, 4); return 1; }\n"
    "\t}\n\treturn 0;\n}\n"
    "static void pin_write(unsigned p) { (void)p; pin_calls++; }\n"
    "static bool\nmic_hw_prepare(void)\n{\n\tif (mic_hw_prepared) {\n\t\treturn true;\n\t}\n"
    "\tpin_write(PIN_DMIC23_EN);\n\tpin_write(PIN_DMIC01_EN);\n\tmic_hw_prepared = true;\n\treturn true;\n}\n"
    "int main(int c, char **v) { args = c; arg = v; bool ok = mic_hw_prepare(); "
    "fprintf(stderr, \"%d %d\\n\", ok ? 1 : 0, pin_calls); return 0; }\n"
)


def compile_fragment(text, directory, name):
    source = Path(directory) / (name + ".c")
    binary = Path(directory) / name
    source.write_text(text, encoding="utf-8")
    subprocess.run(["clang", "-std=gnu17", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=address,undefined", str(source), "-o", str(binary)], check=True)
    return binary


def run(binary, *arguments):
    result = subprocess.run([str(binary), *arguments], check=True, capture_output=True, text=True)
    return result.stderr.strip()


def main():
    # 真实文件结构断言（临时副本，不写回源树）。
    if len(sys.argv) > 1:
        real = Path(sys.argv[1]) / "xnu/files/bsd/dev/annibale/annibale_mic.c"
        if real.exists():
            original = real.read_text(encoding="utf-8")
            transformed = transform_mic(original)
            assert transformed == transform_mic(transformed), "门控变换应幂等"
            func = transformed.index("mic_hw_prepare(void)")
            gate = transformed.index("haotian_mic", func)
            pins_call = transformed.index("mic_configure_dmic_pins()", func)
            assert gate < pins_call, "门控必须位于 KMIC 引脚配置调用之前"
            assert "GPIO182/183 untouched" in transformed
            # K90 路径回归：原入口与 prepared 短路仍在。
            assert "\tif (mic_hw_prepared) {\n\t\treturn true;\n\t}\n" in transformed
    with tempfile.TemporaryDirectory() as directory:
        # 最小源片段落到临时树后再变换、编译、运行。
        tree = Path(directory) / "xnu/files/bsd/dev/annibale"
        tree.mkdir(parents=True)
        (tree / "annibale_mic.c").write_text(FRAGMENT, encoding="utf-8")
        fragment = (tree / "annibale_mic.c").read_text(encoding="utf-8")
        transformed = transform_mic(fragment)
        assert transformed == transform_mic(transformed), "片段变换应幂等"
        assert transformed.index("haotian_mic") < transformed.index("PIN_DMIC23_EN", transformed.index("mic_hw_prepare"))
        binary = compile_fragment(transformed, directory, "mic_gate")
        cases = {
            (("fb_haotian=1",), "0 0"),
            (("fb_haotian=1", "haotian_mic=1"), "1 2"),
            ((), "1 2"),
            (("fb_haotian=0",), "1 2"),
        }
        for arguments, expected in cases:
            got = run(binary, *arguments)
            assert got == expected, (arguments, got, expected)
        # 反向断言：无门控克隆在 haotian 下会误拉引脚，必须被测试拒绝。
        plain = compile_fragment(fragment, directory, "mic_plain")
        assert run(plain, "fb_haotian=1") == "1 2", "无门控克隆应误触引脚（证明门控必要）"
        assert run(plain, "fb_haotian=1") != "0 0"
    print("PASS S1.1 mic gate: fb_haotian=1 默认不触 182/183，haotian_mic=1 与 K90 路径不变，无门控克隆必败")


if __name__ == "__main__":
    main()
