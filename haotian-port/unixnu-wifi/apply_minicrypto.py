#!/usr/bin/env python3
"""Force portable scalar SHA-512/384 in minicrypto (local-CI built kernel).

The ARMv8 CE path mc_ce_sha512_compress() compiled by Apple Silicon clang for
this kernel fails minicrypto's sha384 self-test on haotian (SM8750):
  panic: minicrypto: sha384 self-test failed @mc_provider.c:505
The scalar C implementation sha512_compress_scalar() is algorithmically
identical and passes. Anchor-replaces the fixed upstream file only; no modified
kernel source is stored in this repository.

usage: apply_minicrypto.py <kernel-tree>
"""
import re
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from apply_board import replace_once  # noqa: E402

ANCHOR = "\tif (mc_ce_has_sha512() && !ml_at_interrupt_context() && nblocks >= 1) {\n"
REPLACEMENT = (
	"\t/* haotian: the CE SHA-512 path built by Apple Silicon clang fails the\n"
	"\t * sha384 self-test on SM8750; use the portable scalar compress. */\n"
	"\tif (0 && mc_ce_has_sha512() && !ml_at_interrupt_context() && nblocks >= 1) {\n"
)


# The #ifdef KERNEL clobber lists in mc_ce_arm64.c omit every NEON register the
# inline asm writes (audit: build-preflight/evidence/20261225/mcce-clobber-audit.md).
# Align each KERNEL list with its #else list. 9 sites; mc_ce_rndr has no #ifdef.
KERNEL_CLOBBER = re.compile(
    r"#ifdef KERNEL\n(?P<kernel>[^\n]*\n)#else\n(?P<user>[^\n]*\n)#endif\n")
EXPECTED_CLOBBER_SITES = 9


def fix_mcce_clobbers(text):
    """Return (new_text, sites_fixed). Idempotent: aligned sites are left alone."""
    fixed = 0
    aligned = 0

    def repl(m):
        nonlocal fixed, aligned
        if '"v' not in m.group("user"):
            return m.group(0)
        if m.group("kernel") == m.group("user"):
            aligned += 1
            return m.group(0)
        fixed += 1
        return "#ifdef KERNEL\n" + m.group("user") + "#else\n" + m.group("user") + "#endif\n"

    new = KERNEL_CLOBBER.sub(repl, text)
    if fixed + aligned != EXPECTED_CLOBBER_SITES:
        raise ValueError(f"mc_ce_arm64.c: {fixed + aligned} vector clobber sites, "
                         f"expected {EXPECTED_CLOBBER_SITES}")
    return new, fixed


def apply_tree(root):
    root = Path(root)
    paths = [root / "xnu/files/osfmk/minicrypto/mc_digests.c",
             root / "xnu-src/xnu-12377.121.6/osfmk/minicrypto/mc_digests.c"]
    changed = []
    for path in paths:
        text = path.read_text()
        if "haotian: the CE SHA-512 path" not in text:
            text = replace_once(text, ANCHOR, REPLACEMENT)
            path.write_text(text)
        changed.append(path)
    for path in (root / "xnu/files/osfmk/minicrypto/mc_ce_arm64.c",
                 root / "xnu-src/xnu-12377.121.6/osfmk/minicrypto/mc_ce_arm64.c"):
        if not path.is_file():
            continue
        text = path.read_text()
        new, fixed = fix_mcce_clobbers(text)
        if fixed:
            path.write_text(new)
        changed.append(path)
    return changed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_minicrypto.py <kernel-tree>")
    for p in apply_tree(sys.argv[1]):
        print("wrote", p)
