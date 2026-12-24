#!/usr/bin/env python3
"""Register platform_haotian in the K90 xnuloader (run on the VM, idempotent).

Adds a PHONE_PLAT_HAOTIAN switch on top of DIRECT_PHONE_PLAT so the annibale
build keeps its original behaviour.  haotian shares annibale's SoC values
(GIC, MPIDRs, small_cores, splash base 0xFC800000) but its panel is 1440x3200
and it must win the fb_base match, hence first place in platforms[].

Backups: <file>.pre-haotian next to each touched file (first run only).
"""
import os
import shutil
import sys

XLU = "/home/tomid/kxnu/xnuloader"

HAOTIAN_PLATFORM = """/*
 * haotian (Xiaomi 15 Pro, SM8750): same SoC as annibale -- GIC ranges, MPIDRs,
 * small_cores and the splash region base are identical (haotian.dtb).  The
 * redistributor size/stride (2 MiB / 256 KiB) match the annibale port and were
 * confirmed against haotian's DTB.  fb_base equals annibale's, and the loader's
 * match loop has no break ("if (platforms[i]->fb_base == SCREEN.base) PLAT =
 * platforms[i];"), so the LAST entry with that base wins: haotian therefore sits
 * AFTER annibale in platforms[].  PHONE_PLAT_HAOTIAN makes it the phone fallback.
 */
static const struct platform platform_haotian = {
	.name = "haotian", .io_base = 0x00400000, .io_size = 0x3FC00000,
	.gic_dist = 0x16000000, .gic_redist = 0x16080000,
	.gic_redist_size = 0x200000, .gic_redist_stride = 0x40000,
	.uart = 0, .log_other_cpu = 1,
	.cores = 8, .core_mpidr = {0, 0x100, 0x200, 0x300, 0x400, 0x500, 0x10000, 0x10100},
	.small_cores = 0x3f,
	.fb_base = 0xFC800000,
};

"""


def edit(path, replacements, marker):
    if marker in open(path).read():
        print(f"already ported: {path}")
        return
    if not os.path.exists(path + ".pre-haotian"):
        shutil.copy(path, path + ".pre-haotian")
    s = open(path).read()
    for old, new in replacements:
        if s.count(old) != 1:
            sys.exit(f"anchor not unique ({s.count(old)}x) in {path}: {old[:70]!r}")
        s = s.replace(old, new)
    open(path, "w").write(s)
    print(f"patched: {path}")


edit(
    os.path.join(XLU, "platform_private.h"),
    [(
        "static const struct platform *const platforms[] = {\n\t&platform_annibale,\n};",
        HAOTIAN_PLATFORM
        + "static const struct platform *const platforms[] = {\n"
        + "\t&platform_annibale,\n\t&platform_haotian,\n};",
    )],
    "platform_haotian",
)

# Already-ported trees from the first version listed haotian first.  The match loop has
# no break, so with both fb_base values equal annibale won and the log said
# "platform annibale" on a haotian.  Put haotian last so it wins.
pph = os.path.join(XLU, "platform_private.h")
s = open(pph).read()
wrong = "platforms[] = {\n\t&platform_haotian,\n\t&platform_annibale,\n};"
right = "platforms[] = {\n\t&platform_annibale,\n\t&platform_haotian,\n};"
if wrong in s:
    open(pph, "w").write(s.replace(wrong, right))
    print("reordered platforms[]: haotian after annibale (match loop has no break)")


edit(
    os.path.join(XLU, "loader_06_usb_entry.inc"),
    [
        (
            '#ifdef DIRECT_PHONE_PLAT\n'
            '\t\t/* A phone build selects annibale even without GOP (splash_region 0xfc800000+0x2b00000, P11 1156x2510). */\n'
            '\t\tPLAT = &platform_annibale;\n'
            '\t\tSCREEN.base = platform_annibale.fb_base;\n'
            '\t\tSCREEN.width = 1156;\n'
            '\t\tSCREEN.height = 2510;\n'
            '\t\tSCREEN.stride = 1156 * 4;\n'
            '\t\tprint("display assumed at %x: LK splash region\\n", SCREEN.base);\n'
            '#endif',
            '#ifdef DIRECT_PHONE_PLAT\n'
            '#ifdef PHONE_PLAT_HAOTIAN\n'
            '\t\t/* haotian phone build: same splash base as annibale, panel 1440x3200. */\n'
            '\t\tPLAT = &platform_haotian;\n'
            '\t\tSCREEN.base = platform_haotian.fb_base;\n'
            '\t\tSCREEN.width = 1440;\n'
            '\t\tSCREEN.height = 3200;\n'
            '\t\tSCREEN.stride = 1440 * 4;\n'
            '#else\n'
            '\t\t/* A phone build selects annibale even without GOP (splash_region 0xfc800000+0x2b00000, P11 1156x2510). */\n'
            '\t\tPLAT = &platform_annibale;\n'
            '\t\tSCREEN.base = platform_annibale.fb_base;\n'
            '\t\tSCREEN.width = 1156;\n'
            '\t\tSCREEN.height = 2510;\n'
            '\t\tSCREEN.stride = 1156 * 4;\n'
            '#endif\n'
            '\t\tprint("display assumed at %x: LK splash region\\n", SCREEN.base);\n'
            '#endif',
        ),
        (
            '\t\tif (PLAT == &platform_qemu_virt)\n'
            '\t\t\tPLAT = &platform_annibale;\n'
            '#else',
            '\t\tif (PLAT == &platform_qemu_virt)\n'
            '#ifdef PHONE_PLAT_HAOTIAN\n'
            '\t\t\tPLAT = &platform_haotian;\n'
            '#else\n'
            '\t\t\tPLAT = &platform_annibale;\n'
            '#endif\n'
            '#else',
        ),
        (
            "skip_ufs_arbitration = (PLAT == &platform_annibale); /* Native UFS driver owns controller setup on K90. */",
            "skip_ufs_arbitration = (PLAT == &platform_annibale || PLAT == &platform_haotian);"
            " /* Native UFS driver owns controller setup on K90; haotian starts with the same assumption. */",
        ),
    ],
    "PHONE_PLAT_HAOTIAN",
)

print("loader haotian port applied")
