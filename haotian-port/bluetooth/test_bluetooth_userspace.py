#!/usr/bin/env python3
"""S3.2 主机测试：帧过滤判定、--enable-bluetooth、bluetoothd 提取脚本、bluetool。

运行：python3 haotian-port/bluetooth/test_bluetooth_userspace.py
不需要手机、内核树或系统盘；上游 annibale_bt_ios.c 在 .tmp/kernel-ref 存在时额外核对真实锚点。
注：--enable-bluetooth 一节待合并进 launchd-jobs/test_restore_jobs.py
（该文件由主代理修改中，避免冲突先放这里）。
"""
import hashlib
import importlib.util
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import apply_kernel  # noqa: E402
import extract_bluetoothd  # noqa: E402


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- 0x34 / 0x0edc 过滤判定表（与 annibale_bt_ios.c 的两个纯函数逐字对应） ---
def is_peri_async(b):
    return b == 0x34


def acl_is_debug(handle):
    return handle == 0x0EDC


class FrameFilterTest(unittest.TestCase):
    def test_decision_table(self):
        self.assertTrue(is_peri_async(0x34))
        for b in (0x00, 0x02, 0x03, 0x04, 0x31, 0x05, 0xfc, 0xfd, 0xfe, 0xFF):
            self.assertFalse(is_peri_async(b), hex(b))
        self.assertTrue(acl_is_debug(0x0EDC))
        for h in (0x0000, 0x0001, 0x0EDB, 0x0EDD, 0x0FFF, 0xEDC0):
            self.assertFalse(acl_is_debug(h), hex(h))

    def test_pure_predicates_compile_and_match_table(self):
        cc = shutil.which("clang") or shutil.which("cc")
        if cc is None:
            self.skipTest("C compiler unavailable")
        # 从变换后的真实文本里抽两个纯函数编译执行，改回旧判定必败。
        text = HERE.joinpath("annibale_bt_peri.inc").read_text(encoding="utf-8")
        self.assertIn("{ 0x01, 0x17, 0xfc, 0x02, 0x14, 0x00 }", text)  # OP_QCA_LOGGING
        sample = bt_ios_sample()
        patched = apply_kernel.bt_ios(sample)
        funcs = []
        for name in ("bt_ios_is_peri_async", "bt_ios_acl_is_debug"):
            match = re.search(rf"static bool\n{name}\b[^}}]*\}}", patched, re.S)
            self.assertIsNotNone(match, name)
            funcs.append(match.group(0))
        harness = ("#include <stdbool.h>\n#include <stdint.h>\n#include <stdio.h>\n"
                   "#include <assert.h>\n" + "\n".join(funcs) + r"""
int main(void) {
    assert(bt_ios_is_peri_async(0x34));
    assert(!bt_ios_is_peri_async(0x04) && !bt_ios_is_peri_async(0x02));
    assert(bt_ios_acl_is_debug(0x0edc));
    assert(!bt_ios_acl_is_debug(0x0001) && !bt_ios_acl_is_debug(0x0edc - 1));
    puts("PASS predicates");
    return 0;
}
""")
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "pred.c"
            exe = Path(directory) / "pred"
            src.write_text(harness)
            subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", str(src), "-o", str(exe)], check=True)
            out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
            self.assertIn("PASS predicates", out)

    def test_bt_ios_transform_wiring_and_idempotence(self):
        patched = apply_kernel.bt_ios(bt_ios_sample())
        for marker in ("bt_ios_is_peri_async", "bt_ios_acl_is_debug", "h4_discard = true",
                       "bt_ring_staged = h4_frame_start", "attempt < 10", "ms(50)",
                       "QCA_BAUDRATE_8000000", "BT_BAUD_8M", "annibale_bt_peri_ibs_sleeping"):
            self.assertIn(marker, patched, marker)
        self.assertEqual(patched, apply_kernel.bt_ios(patched))

    def test_bt_ios_transform_on_real_upstream_if_present(self):
        upstream = ROOT / ".tmp/kernel-ref/xnu/files/bsd/dev/annibale/annibale_bt_ios.c"
        if not upstream.is_file():
            self.skipTest("upstream annibale_bt_ios.c not present")
        text = upstream.read_text(encoding="utf-8")
        for name, transform in (("bt_ios", apply_kernel.bt_ios),
                                ("bt_uart", apply_kernel.bt_uart),
                                ("bt_private", apply_kernel.bt_private)):
            source = {"bt_ios": text,
                      "bt_uart": (upstream.parent / "annibale_bt_uart.c").read_text(encoding="utf-8"),
                      "bt_private": (upstream.parent / "annibale_bt_private.h").read_text(encoding="utf-8")}[name]
            out = transform(source)
            self.assertEqual(out, transform(out), name)
        out = apply_kernel.bt_ios(text)
        for marker in ("bt_ios_is_peri_async(h4_type)", "h4_frame_start", "attempt < 10",
                       "packet[4] != QCA_BAUDRATE_8000000"):
            self.assertIn(marker, out, marker)


def bt_ios_sample():
    """bt_ios 全部锚点的最小样本：任一锚点改回旧值/缺失都会在 apply 时失败。"""
    return "".join((
        "/*\n * Move bytes from SE14's receive buffer into bt_ring under bt_ring_lock, tracking H4 packet boundaries\n",
        "\tstatic uint32_t ibs_said;\n",
        "\t\tif (h4_rem != 0) {\n\t\t\tbt_ring[bt_ring_staged++ % BT_RING] = b;\n"
        "\t\t\tif (--h4_rem == 0) {\n\t\t\t\tbt_finish_wire_frame();\n\t\t\t}\n\t\t\tcontinue;\n\t\t}\n",
        "\t\tif (h4_type != 0) {\n\t\t\tbt_ring[bt_ring_staged++ % BT_RING] = b;\n",
        "\t\t\tif (h4_type == 0x04 && h4_hdr_pos == 2) {\n\t\t\t\th4_rem = b;\n\t\t\t\th4_type = 0;\n"
        "\t\t\t} else if (h4_type == 0x02 && h4_hdr_pos == 3) {\n\t\t\t\th4_len_lo = b;\n"
        "\t\t\t} else if (h4_type == 0x02 && h4_hdr_pos == 4) {\n"
        "\t\t\t\th4_rem = h4_len_lo | ((uint32_t)b << 8);\n\t\t\t\th4_type = 0;\n"
        "\t\t\t} else if (h4_type == 0x03 && h4_hdr_pos == 3) {\n\t\t\t\th4_rem = b;\n\t\t\t\th4_type = 0;\n\t\t\t}\n"
        "\t\t\tif (h4_type == 0 && h4_rem == 0) {\n\t\t\t\tbt_finish_wire_frame();\n\t\t\t}\n",
        "\t\tif (b == 0x04 || b == 0x02 || b == 0x03) {\n\t\t\tbt_ring[bt_ring_staged++ % BT_RING] = b;\n"
        "\t\t\th4_type = b;\n\t\t\th4_hdr_pos = 0;\n\t\t\tcontinue;\n\t\t}\n",
        "bt_wake_locked(void)\n{\n\tif (bt_ibs_asleep) {\n\t\tuint8_t wake = IBS_WAKE_IND;\n\n"
        "\t\tbt_ibs_asleep = false;\n\t\t(void)annibale_bt_uart_write(&wake, 1);\n\t}\n}\n",
        "\t\tif (n != 5 || (packet[4] != QCA_BAUDRATE_115200 && packet[4] != QCA_BAUDRATE_3000000)) {\n"
        "\t\t\treturn -EINVAL;\n\t\t}\n"
        "\t\tuint32_t baud = packet[4] == QCA_BAUDRATE_3000000 ? BT_BAUD_HIGH : BT_BAUD;\n",
        "\tlck_mtx_lock(bt_ring_lock);\n\tbt_ring_fill();\n"
        "\t__atomic_store_n(&bt_serving, 1, __ATOMIC_RELEASE);\n",
    ))


class RestoreJobsBluetoothTest(unittest.TestCase):
    """待合并进 launchd-jobs/test_restore_jobs.py（该文件正由主代理修改）。"""

    def setUp(self):
        self.restore = load_module("restore_jobs_under_test",
                                   HERE.parent / "launchd-jobs/restore_jobs.py")

    def stock(self):
        def job(label, program, service, extra=None):
            data = {"Label": label, "Program": program, "MachServices": {service: True}}
            data.update(extra or {})
            return data
        return {
            "/System/Library/LaunchDaemons/com.apple.bluetoothd.plist": job(
                "com.apple.bluetoothd", "/usr/sbin/bluetoothd", "com.apple.bluetoothd",
                {"RunAtLoad": True, "_LimitLoadToDeviceTree": {"model": "x"}}),
            "/System/Library/LaunchDaemons/com.apple.BTServer.plist": job(
                "com.apple.BTServer", "/usr/sbin/BTServer", "com.apple.BTServer"),
            "/System/Library/LaunchDaemons/com.apple.aonsensed.plist": job(
                "com.apple.aonsensed", "/usr/sbin/aonsensed", "com.apple.aonsensed"),
        }

    def test_default_denies_bluetooth_but_not_aonsensed(self):
        chosen, _ = self.restore.select(self.stock(), {}, {}, bluetooth=False)
        labels = {job["Label"] for job in chosen.values()}
        self.assertNotIn("com.apple.bluetoothd", labels)
        self.assertNotIn("com.apple.BTServer", labels)
        self.assertIn("com.apple.aonsensed", labels)

    def test_enable_bluetooth_keeps_triggers_and_aonsensed_unchanged(self):
        chosen, _ = self.restore.select(self.stock(), {}, {}, bluetooth=True)
        labels = {job["Label"] for job in chosen.values()}
        self.assertIn("com.apple.bluetoothd", labels)
        self.assertIn("com.apple.BTServer", labels)
        self.assertIn("com.apple.aonsensed", labels)  # 本开关不碰 aonsensed
        bt = next(job for job in chosen.values() if job["Label"] == "com.apple.bluetoothd")
        self.assertTrue(bt.get("RunAtLoad"), "named bluetooth jobs keep their triggers")
        self.assertNotIn("_LimitLoadToDeviceTree", bt)


class ExtractBluetoothdTest(unittest.TestCase):
    def test_patch_bytes_on_fake_file(self):
        data = bytearray(b"\xaa" * 0x600000)
        patched = extract_bluetoothd.patch_bytes(data)
        self.assertEqual([off for off, _ in patched], list(extract_bluetoothd.PATCH_OFFSETS))
        for off, old in patched:
            self.assertEqual(old, b"\xaa" * 4)
            self.assertEqual(bytes(data[off:off + 4]), bytes.fromhex("1f2003d5"))
        with self.assertRaises(ValueError):
            extract_bluetoothd.patch_bytes(bytearray(16))

    def test_prefix_is_compare_only(self):
        data = b"fake bluetoothd" * 100
        actual, matched = extract_bluetoothd.prefix_matches(data)
        self.assertEqual(actual, hashlib.sha256(data).hexdigest()[:8])
        self.assertFalse(matched)
        self.assertEqual(len(extract_bluetoothd.SHA256_PREFIX_BASELINE), 8)

    def test_plist_template(self):
        plist = extract_bluetoothd.bluetoothd_plist()
        self.assertEqual(plist["EnvironmentVariables"]["BT_HCI_TRANSPORT"], "H4:POSIX")
        self.assertEqual(plist["EnvironmentVariables"]["BT_CHIP"], "ACI BT")
        self.assertIs(plist["RunAtLoad"], True)
        self.assertIs(plist["KeepAlive"], False)

    def test_help_and_dry_run_touch_nothing(self):
        script = str(HERE / "extract_bluetoothd.py")
        help_out = subprocess.run([sys.executable, script, "--help"], check=True,
                                  capture_output=True, text=True)
        self.assertIn("--system-volume", help_out.stdout)
        with tempfile.TemporaryDirectory() as directory:
            out_dir = Path(directory) / "out"
            run = subprocess.run([sys.executable, script, "--dry-run", "--out", str(out_dir)],
                                 cwd=directory, check=True, capture_output=True, text=True)
            self.assertIn("0x581208", run.stdout)
            self.assertFalse(out_dir.exists(), "dry-run must not create the output directory")

    def test_extract_on_fake_volume(self):
        with tempfile.TemporaryDirectory() as directory:
            volume = Path(directory) / "volume"
            binary = volume / "usr/sbin/bluetoothd"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"\xaa" * 0x600000)
            out_dir = Path(directory) / "out"
            script = str(HERE / "extract_bluetoothd.py")
            subprocess.run([sys.executable, script, "--system-volume", str(volume),
                            "--out", str(out_dir), "--allow-prefix-mismatch"],
                           check=True, capture_output=True, text=True)
            patched = (out_dir / "bluetoothd").read_bytes()
            for off in extract_bluetoothd.PATCH_OFFSETS:
                self.assertEqual(patched[off:off + 4], bytes.fromhex("1f2003d5"))
            plist = plistlib.loads((out_dir / "com.apple.bluetoothd.plist").read_bytes())
            self.assertEqual(plist["EnvironmentVariables"]["BT_HCI_TRANSPORT"], "H4:POSIX")


class BluetoolTest(unittest.TestCase):
    def test_compiles_and_times_out_without_sysctl(self):
        cc = shutil.which("clang") or shutil.which("cc")
        if cc is None:
            self.skipTest("C compiler unavailable")
        source = HERE / "bluetool.c"
        self.assertIn("kern.annibale.bt_ready", source.read_text(encoding="utf-8"))
        self.assertIn("manufacturer=15", source.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "bluetool"
            subprocess.run([cc, "-O2", "-Wall", "-Wextra", "-Werror", str(source), "-o", str(exe)],
                           check=True, capture_output=True, text=True)
            # 主机上没有该 sysctl：等 1 秒后应以失败退出（不等于真机就绪路径）。
            run = subprocess.run([str(exe), "1"], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 1)
            self.assertIn("result=1", run.stdout)


class PeriIncludeTest(unittest.TestCase):
    def test_logging_off_and_sleep_getter(self):
        text = (HERE / "annibale_bt_peri.inc").read_text(encoding="utf-8")
        self.assertIn("{ 0x01, 0x17, 0xfc, 0x02, 0x14, 0x00 }", text)
        self.assertIn("annibale_bt_peri_ibs_sleeping(void)", text)
        self.assertIn("return bt_peri_ibs_sleeping;", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
