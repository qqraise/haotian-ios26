"""S1.6①：adreno8_hfi.c 增加触控加速上限与故障降频（最小退化版）。

- 新增 adreno8_boost_lvl（默认 7 = 607 MHz 档）：触控加速时 load_want
  不再直冲 adreno8_speed_asked，以 MIN 封顶到该档；经 boot-arg
  "adreno8_boost_lvl" 覆盖（本文件无 TUNABLE 用法，照其现有
  PE_parse_boot_argn 风格在 speed_tick 首次进入时解析，默认 7）。
  设置为 0 表示不封顶（与 asked 取 MIN 前先还原为 asked）。
- 新增 adreno8_fault_cool_down()：GMU/地址空间故障未恢复时一次性
  发 HFI id 30、OPP 1（160 MHz，msg {1,1,2}）防干烧，重复调用直接返回；
  在 adreno8_hfi_health() 两个故障分支返回前调用。
- dcvs_drain：固定上游 adreno8 目录未检出该符号（grep 为 0），
  本变换不引入也不改动任何同名逻辑（保持不变，见测试断言）。

幂等：已含 adreno8_boost_lvl 标记则原样返回。
"""
from pathlib import Path
import sys


def transform(text):
    if "adreno8_boost_lvl" in text:
        return text

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, "upstream anchor changed: " + old[:80]
        text = text.replace(old, new, 1)

    replace("static bool\nadreno8_hfi_health(void)\n{\n",
            "bool adreno8_hfi_send(uint32_t id, const uint32_t *payload, uint32_t count, const char *what);\n"
            "\n"
            "/* S1.6：故障未恢复时一次性降回 OPP 1（160 MHz）防干烧，重复调用直接返回。 */\n"
            "static void\n"
            "adreno8_fault_cool_down(void)\n"
            "{\n"
            "\tstatic bool cooled_down;\n"
            "\tuint32_t msg[3] = {1, 1, 2}; /* Blocking ACK, 160 MHz, DDR index 2（同 step 15 最小 DCVS） */\n"
            "\n"
            "\tif (cooled_down) { return; }\n"
            "\tcooled_down = true;\n"
            "\t(void)adreno8_hfi_send(30, msg, 3, \"fault cool down\");\n"
            "}\n"
            "\n"
            "static bool\nadreno8_hfi_health(void)\n{\n")
    replace('\t\tprintf("adreno8: %u: GMU fault during HFI: interrupt %#x init %#x\\n", adreno8_step, irq, init);\n'
            "\t\treturn false;\n",
            '\t\tprintf("adreno8: %u: GMU fault during HFI: interrupt %#x init %#x\\n", adreno8_step, irq, init);\n'
            "\t\tadreno8_fault_cool_down();\n\t\treturn false;\n")
    replace('\t\tprintf("adreno8: HFI stopped after an address-space fault\\n");\n'
            "\t\treturn false;\n",
            '\t\tprintf("adreno8: HFI stopped after an address-space fault\\n");\n'
            "\t\tadreno8_fault_cool_down();\n\t\treturn false;\n")
    replace("uint32_t adreno8_speed_floor = 1, adreno8_touch_ms = 300;\n",
            "uint32_t adreno8_speed_floor = 1, adreno8_touch_ms = 300;\n"
            "uint32_t adreno8_boost_lvl = 7; /* S1.6：触控加速上限档位（默认 7 = 607 MHz），boot-arg 可覆盖 */\n"
            "static bool adreno8_boost_parsed;\n")
    replace("\tif (adreno8_speed_asked <= 1 || adreno8_speed_asked >= adreno8_gx_count || !adreno8_hfi_tables_sent) {\n"
            "\t\treturn;\n"
            "\t}\n",
            "\tif (adreno8_speed_asked <= 1 || adreno8_speed_asked >= adreno8_gx_count || !adreno8_hfi_tables_sent) {\n"
            "\t\treturn;\n"
            "\t}\n"
            "\tif (!adreno8_boost_parsed) {\n"
            "\t\tadreno8_boost_parsed = true;\n"
            "\t\t(void)PE_parse_boot_argn(\"adreno8_boost_lvl\", &adreno8_boost_lvl, sizeof(adreno8_boost_lvl));\n"
            "\t}\n")
    replace("\t\tload_want = touch_boost ? adreno8_speed_asked : step_floor;\n",
            "\t\tload_want = touch_boost ? MIN(adreno8_speed_asked, adreno8_boost_lvl == 0 ? adreno8_speed_asked : adreno8_boost_lvl) : step_floor;\n")
    return text


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # 裸基线树（未跑 xnu26/apply.sh）时只有 xnu/files
        path = root / tree / "bsd/dev/adreno8/adreno8_hfi.c"
        changes.append((path, transform(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
