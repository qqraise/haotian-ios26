#!/usr/bin/env python3
"""Hard preflight for the two GPU inputs the annibale stack cannot boot without.

Borrowed fact from haotian-hakios H-84/H-85: a missing `gen80000_zap.mbn` leaves
`adreno8` at step 18 and Metal only sees `no AnnibaleGPU service`; a missing
`libannibaleair.dylib` leaves `no compiler library`.  Both are build inputs, not
repo files, so every RAM disk / payload build rejects a missing, empty or
wrong-architecture input instead of silently booting a degraded desktop.

Requirements:
  * `/fw/gen80000_zap.mbn` (or `/fw-gpu/gen80000_zap.mbn`): nonempty ELF32
    little-endian firmware, as found at Android `/odm/firmware/gen80000_zap.mbn`.
  * `/lib/libannibaleair.dylib`: thin arm64e Mach-O dylib (cpusubtype 2 with
    the PAC capability bit) whose LC_ID_DYLIB install name is
    `/annibale/lib/libannibaleair.dylib`.  `lipo -archs` and `otool -D` are
    cross-checked when present on the host.

usage:
  gpu_inputs.py --ramdisk FILE.apfs
  gpu_inputs.py --dir STAGING_ROOT        (expects fw/... and lib/... below it)
  gpu_inputs.py --gpu-fw FILE --air-lib FILE
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

PORT = Path(__file__).resolve().parents[2]

ZAP_RELATIVE = ("fw/gen80000_zap.mbn", "fw-gpu/gen80000_zap.mbn")
ZAP_NAME = "gen80000_zap.mbn"
AIR_RELATIVE = ("lib/libannibaleair.dylib",)
AIR_NAME = "libannibaleair.dylib"
AIR_INSTALL_NAME = "/annibale/lib/libannibaleair.dylib"

ELF32_CLASS = 1
ELF_LITTLE_ENDIAN = 1
ELF_MAGIC = b"\x7fELF"
ZAP_MAX_BYTES = 4 * 1024 * 1024

MH_MAGIC_64 = b"\xcf\xfa\xed\xfe"
FMAGIC = (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca", b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca")
CPU_TYPE_ARM64 = 0x0100000C
CPU_SUBTYPE_ARM64E = 0x80000002
MH_DYLIB = 6
LC_ID_DYLIB = 0x0D


class GpuInputError(ValueError):
    """A required GPU input is absent or not the artifact the stack needs."""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def parse_zap(data, label=ZAP_NAME):
    """Validate the phone's GPU zap firmware as an ELF32 little-endian image."""
    if len(data) == 0:
        raise GpuInputError(f"{label}: empty GPU zap firmware")
    if len(data) < 52:
        raise GpuInputError(f"{label}: too short to be an ELF32 GPU zap firmware ({len(data)} B)")
    if data[:4] != ELF_MAGIC:
        raise GpuInputError(f"{label}: not an ELF GPU zap firmware (magic {data[:4].hex()})")
    if data[4] != ELF32_CLASS:
        raise GpuInputError(f"{label}: expected ELF32, EI_CLASS={data[4]}")
    if data[5] != ELF_LITTLE_ENDIAN:
        raise GpuInputError(f"{label}: expected little-endian ELF, EI_DATA={data[5]}")
    if len(data) > ZAP_MAX_BYTES:
        raise GpuInputError(f"{label}: implausibly large GPU zap firmware ({len(data)} B)")
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    if e_type not in (2, 3):
        raise GpuInputError(f"{label}: unexpected ELF type {e_type}")
    return {
        "path": label,
        "kind": "elf32",
        "bytes": len(data),
        "sha256": sha256(data),
        "machine": e_machine,
    }


def parse_air(data, label=AIR_NAME):
    """Validate libannibaleair.dylib identity from its Mach-O load commands."""
    if len(data) == 0:
        raise GpuInputError(f"{label}: empty AIR compiler library")
    if data[:4] in FMAGIC:
        raise GpuInputError(f"{label}: fat Mach-O is not expected; build the thin arm64e library")
    if data[:4] != MH_MAGIC_64:
        raise GpuInputError(f"{label}: not a 64-bit Mach-O image (magic {data[:4].hex()})")
    if len(data) < 32:
        raise GpuInputError(f"{label}: truncated Mach-O header")
    cputype, cpusubtype, filetype, ncmds, sizeofcmds = struct.unpack_from("<IIIII", data, 4)
    if cputype != CPU_TYPE_ARM64:
        raise GpuInputError(f"{label}: expected CPU_TYPE_ARM64, got 0x{cputype:08x}")
    if cpusubtype != CPU_SUBTYPE_ARM64E:
        raise GpuInputError(
            f"{label}: expected arm64e (cpusubtype 0x{CPU_SUBTYPE_ARM64E:08x}), "
            f"got 0x{cpusubtype:08x}; dyld refuses an arm64 thin slice without a log")
    if filetype != MH_DYLIB:
        raise GpuInputError(f"{label}: expected MH_DYLIB, got filetype {filetype}")
    if ncmds == 0 or ncmds > 4096 or sizeofcmds > len(data) - 32:
        raise GpuInputError(f"{label}: invalid Mach-O load command table")
    offset = 32
    end = 32 + sizeofcmds
    install_names = []
    for index in range(ncmds):
        if offset + 8 > end:
            raise GpuInputError(f"{label}: load command {index} runs past the command table")
        cmd, cmdsize = struct.unpack_from("<II", data, offset)
        if cmdsize < 8 or offset + cmdsize > end:
            raise GpuInputError(f"{label}: load command {index} has invalid size {cmdsize}")
        if cmd == LC_ID_DYLIB:
            if cmdsize < 24:
                raise GpuInputError(f"{label}: LC_ID_DYLIB is too short")
            name_offset = struct.unpack_from("<I", data, offset + 8)[0]
            if name_offset < 24 or name_offset >= cmdsize:
                raise GpuInputError(f"{label}: LC_ID_DYLIB name offset is out of range")
            raw = data[offset + name_offset:offset + cmdsize].split(b"\0", 1)[0]
            install_names.append(raw.decode("utf-8", "replace"))
        offset += cmdsize
    if install_names != [AIR_INSTALL_NAME]:
        raise GpuInputError(
            f"{label}: otool -D install name must be {AIR_INSTALL_NAME}, got {install_names or 'none'}")
    return {
        "path": label,
        "kind": "macho64-arm64e",
        "bytes": len(data),
        "sha256": sha256(data),
        "install_name": install_names[0],
    }


def check_tools(path, label, report):
    """Cross-check with lipo -archs / otool -D on hosts that have Apple's tools."""
    lipo = shutil.which("lipo")
    if lipo:
        result = subprocess.run([lipo, "-archs", str(path)], capture_output=True, text=True)
        if result.returncode != 0:
            raise GpuInputError(f"{label}: lipo -archs failed: {result.stderr.strip()}")
        archs = result.stdout.split()
        if archs != ["arm64e"]:
            raise GpuInputError(f"{label}: lipo -archs must be exactly arm64e, got {archs or 'none'}")
        report["lipo_archs"] = archs
    otool = shutil.which("otool")
    if otool:
        result = subprocess.run([otool, "-D", str(path)], capture_output=True, text=True)
        if result.returncode != 0:
            raise GpuInputError(f"{label}: otool -D failed: {result.stderr.strip()}")
        names = [line.strip() for line in result.stdout.splitlines()[1:] if line.strip()]
        if AIR_INSTALL_NAME not in names:
            raise GpuInputError(f"{label}: otool -D lacks {AIR_INSTALL_NAME} (got {names})")
        report["otool_D"] = names


def validate_zap_file(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise GpuInputError(f"{path}: GPU zap firmware is missing")
    return parse_zap(path.read_bytes(), str(path))


def validate_air_file(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise GpuInputError(f"{path}: AIR compiler library is missing")
    data = path.read_bytes()
    report = parse_air(data, str(path))
    check_tools(path, str(path), report)
    return report


def _first(volume, rels):
    for rel in rels:
        hit = volume.lookup("/" + rel)
        if hit:
            oid, dtype = hit
            if dtype != 8:
                raise GpuInputError(f"/{rel}: not a regular file (d_type {dtype})")
            inode = volume.inode(oid)
            if inode is None:
                raise GpuInputError(f"/{rel}: inode is unreadable")
            return rel, inode.contents()
    return None, None


def check_ramdisk(image):
    """Return {'ok', 'errors', 'zap', 'air'} for an APFS RAM disk image."""
    image = Path(image)
    errors = []
    report = {"ramdisk": str(image), "ok": False, "errors": errors, "zap": None, "air": None}
    if image.is_symlink() or not image.is_file():
        errors.append(f"{image}: RAM disk image is missing")
        return report
    sys.path.insert(0, str(PORT / "tools"))
    try:
        from apfs_reader import Container
        volume = Container(str(image)).volumes()[0]
    except Exception as exc:  # noqa: BLE001 - any unreadable image must fail closed
        errors.append(f"{image}: not a readable APFS RAM disk: {exc}")
        return report
    zap_rel, zap_data = _first(volume, ZAP_RELATIVE)
    if zap_rel is None:
        errors.append("RAM disk lacks /fw/gen80000_zap.mbn (or /fw-gpu/gen80000_zap.mbn): "
                      "adreno8 stops at step 18 and Metal has no AnnibaleGPU")
    else:
        try:
            report["zap"] = parse_zap(zap_data, "/" + zap_rel)
        except GpuInputError as exc:
            errors.append(str(exc))
    air_rel, air_data = _first(volume, AIR_RELATIVE)
    if air_rel is None:
        errors.append(f"RAM disk lacks /{AIR_RELATIVE[0]}: Metal only reports no compiler library")
    else:
        try:
            report["air"] = parse_air(air_data, "/" + air_rel)
        except GpuInputError as exc:
            errors.append(str(exc))
    report["ok"] = not errors
    return report


def check_directory(root):
    """Check an extracted staging tree (paths relative to the mounted root)."""
    root = Path(root)
    errors = []
    report = {"root": str(root), "ok": False, "errors": errors, "zap": None, "air": None}
    if root.is_symlink() or not root.is_dir():
        errors.append(f"{root}: staging directory is missing")
        return report
    zap_rel = None
    for rel in ZAP_RELATIVE:
        path = root / rel
        if path.is_file() or path.is_symlink():
            zap_rel = rel
            break
    if zap_rel is None:
        errors.append(f"{root}: lacks {' or '.join(ZAP_RELATIVE)}")
    else:
        path = root / zap_rel
        try:
            report["zap"] = parse_zap(path.read_bytes() if not path.is_symlink() else b"", str(path))
        except GpuInputError as exc:
            errors.append(str(exc))
    air_rel = None
    for rel in AIR_RELATIVE:
        path = root / rel
        if path.is_file() or path.is_symlink():
            air_rel = rel
            break
    if air_rel is None:
        errors.append(f"{root}: lacks {AIR_RELATIVE[0]}")
    else:
        path = root / air_rel
        try:
            if path.is_symlink() or not path.is_file():
                raise GpuInputError(f"{path}: AIR compiler library is missing")
            report["air"] = parse_air(path.read_bytes(), str(path))
            check_tools(path, str(path), report["air"])
        except GpuInputError as exc:
            errors.append(str(exc))
    report["ok"] = not errors
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--ramdisk", type=Path, help="APFS RAM disk to inspect")
    where.add_argument("--dir", type=Path, help="extracted staging root containing fw/ and lib/")
    where.add_argument("--gpu-fw", type=Path, help="check this zap firmware with --air-lib")
    parser.add_argument("--air-lib", type=Path, help="check this libannibaleair.dylib")
    args = parser.parse_args()
    if args.gpu_fw is not None or args.air_lib is not None:
        if not (args.gpu_fw is not None and args.air_lib is not None):
            parser.error("give both --gpu-fw and --air-lib")
        report = {"ok": False, "errors": [], "zap": None, "air": None}
        try:
            report["zap"] = validate_zap_file(args.gpu_fw)
            report["air"] = validate_air_file(args.air_lib)
        except GpuInputError as exc:
            report["errors"].append(str(exc))
        report["ok"] = not report["errors"]
    elif args.ramdisk is not None:
        report = check_ramdisk(args.ramdisk)
    else:
        report = check_directory(args.dir)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
