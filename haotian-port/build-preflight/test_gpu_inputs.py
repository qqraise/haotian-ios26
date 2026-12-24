#!/usr/bin/env python3
"""Host tests for the annibale GPU input gate (no Apple/vendor files required)."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gpu_inputs  # noqa: E402


def make_zap(extra=b"\x00" * 16):
    ident = b"\x7fELF" + bytes((1, 1, 1, 0)) + bytes(8)
    header = struct.pack("<HHIIIIIHHHHHH", 2, 183, 1, 0, 52, 0, 0, 52, 32, 0, 40, 0, 0)
    return ident + header + extra


def make_air(name="/annibale/lib/libannibaleair.dylib",
             cputype=0x0100000C, cpusubtype=0x80000002, filetype=6):
    raw = name.encode() + b"\0"
    cmdsize = 24 + len(raw)
    cmdsize += (-cmdsize) % 8
    command = struct.pack("<IIIIII", 0x0D, cmdsize, 24, 0, 0x00010000, 0x00010000)
    command += raw + bytes(cmdsize - 24 - len(raw))
    header = b"\xcf\xfa\xed\xfe" + struct.pack(
        "<IIIIIII", cputype, cpusubtype, filetype, 1, len(command), 0, 0)
    return header + command + bytes(32)


class GpuInputsTest(unittest.TestCase):
    def test_valid_zap_and_air_pass(self):
        zap = gpu_inputs.parse_zap(make_zap(), "zap")
        air = gpu_inputs.parse_air(make_air(), "air")
        self.assertEqual(zap["bytes"], 68)
        self.assertEqual(air["install_name"], "/annibale/lib/libannibaleair.dylib")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fw").mkdir()
            (root / "lib").mkdir()
            (root / "fw/gen80000_zap.mbn").write_bytes(make_zap())
            (root / "lib/libannibaleair.dylib").write_bytes(make_air())
            report = gpu_inputs.check_directory(root)
            self.assertTrue(report["ok"], report)
            self.assertTrue(gpu_inputs.validate_air_file(root / "lib/libannibaleair.dylib"))

    def test_missing_zap_or_air_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fw").mkdir()
            (root / "lib").mkdir()
            (root / "lib/libannibaleair.dylib").write_bytes(make_air())
            report = gpu_inputs.check_directory(root)
            self.assertFalse(report["ok"])
            self.assertIn("gen80000_zap.mbn", " ".join(report["errors"]))
            (root / "fw/gen80000_zap.mbn").write_bytes(make_zap())
            (root / "lib/libannibaleair.dylib").unlink()
            report = gpu_inputs.check_directory(root)
            self.assertFalse(report["ok"])
            self.assertIn("libannibaleair.dylib", " ".join(report["errors"]))

    def test_wrong_zap_architecture_or_magic_fails(self):
        for bad, text in [
            (b"", "empty"),
            (b"MZ" + bytes(80), "not an ELF"),
            (make_zap()[:3], "too short"),
            (b"\x7fELF" + bytes([2, 1]) + bytes(60), "expected ELF32"),
            (make_zap()[:5] + bytes([2]) + make_zap()[6:], "little-endian"),
        ]:
            with self.subTest(text=text):
                with self.assertRaisesRegex(gpu_inputs.GpuInputError, text):
                    gpu_inputs.parse_zap(bad)

    def test_wrong_air_arch_name_or_filetype_fails(self):
        cases = [
            (make_air(cpusubtype=0), "arm64e"),
            (make_air(cputype=0x01000007), "CPU_TYPE_ARM64"),
            (make_air(filetype=2), "MH_DYLIB"),
            (make_air(name="/usr/lib/libSystem.B.dylib"), "install name"),
            (b"\xca\xfe\xba\xbe" + bytes(32), "fat Mach-O"),
            (b"\x00" * 32, "not a 64-bit Mach-O"),
            (make_air()[:20], "truncated"),
        ]
        for bad, text in cases:
            with self.subTest(text=text):
                with self.assertRaisesRegex(gpu_inputs.GpuInputError, text):
                    gpu_inputs.parse_air(bad)

    def test_cli_and_ramdisk_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fw").mkdir()
            (root / "lib").mkdir()
            (root / "fw/gen80000_zap.mbn").write_bytes(make_zap())
            (root / "lib/libannibaleair.dylib").write_bytes(make_air())
            result = subprocess.run(
                [sys.executable, str(HERE / "gpu_inputs.py"), "--dir", str(root)],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(json.loads(result.stdout)["ok"])
            # A non-APFS RAM disk must fail closed, not silently pass.
            fake = root / "fake.apfs"
            fake.write_bytes(b"ramdisk fixture")
            result = subprocess.run(
                [sys.executable, str(HERE / "gpu_inputs.py"), "--ramdisk", str(fake)],
                capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            report = json.loads(result.stdout)
            self.assertFalse(report["ok"])
            self.assertIn("not a readable APFS RAM disk", " ".join(report["errors"]))
            # Missing ramdisk fails too.
            result = subprocess.run(
                [sys.executable, str(HERE / "gpu_inputs.py"), "--ramdisk", str(root / "absent.apfs")],
                capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(json.loads(result.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
