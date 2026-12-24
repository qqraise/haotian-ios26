#!/usr/bin/env python3
"""Host test for the minicrypto CE SHA-512 workaround."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_minicrypto  # noqa: E402

ROOT = HERE.parents[1]


def main():
    assert "mc_ce_has_sha512()" in apply_minicrypto.ANCHOR
    assert "if (0 && mc_ce_has_sha512()" in apply_minicrypto.REPLACEMENT
    assert "sha512_compress_scalar" in (HERE / "apply_minicrypto.py").read_text()
    # Reverting the anchor or duplicating it must fail.
    for bad in ("nothing here\n", apply_minicrypto.ANCHOR * 2):
        try:
            apply_minicrypto.replace_once(bad, apply_minicrypto.ANCHOR, "x")
            raise AssertionError("invalid anchor was accepted")
        except ValueError:
            pass
    # mcce clobber alignment: 9 sites fixed once, idempotent afterwards,
    # and a text with a missing site must be rejected.
    sample = (
        '#ifdef KERNEL\n\t\t: "cc", "memory"\n#else\n\t\t: "v0", "v1", "cc", "memory"\n#endif\n'
        '#ifdef KERNEL\n\t\t: "memory"\n#else\n\t\t: "v0", "v1", "v2", "memory"\n#endif\n'
    )
    saved = apply_minicrypto.EXPECTED_CLOBBER_SITES
    try:
        apply_minicrypto.EXPECTED_CLOBBER_SITES = 2
        fixed_text, n = apply_minicrypto.fix_mcce_clobbers(sample)
        assert n == 2, n
        again, n2 = apply_minicrypto.fix_mcce_clobbers(fixed_text)
        assert n2 == 0 and again == fixed_text, "clobber fix must be idempotent"
        assert '#ifdef KERNEL\n\t\t: "v0", "v1", "cc", "memory"\n' in fixed_text
        try:
            apply_minicrypto.fix_mcce_clobbers(sample + sample)
            raise AssertionError("wrong site count was accepted")
        except ValueError:
            pass
    finally:
        apply_minicrypto.EXPECTED_CLOBBER_SITES = saved
    tree = ROOT / ".tmp/local-inputs/hackios-xnu-kernel-local"
    if (tree / "xnu/files/osfmk/minicrypto/mc_digests.c").is_file():
        apply_minicrypto.apply_tree(tree)
        assert apply_minicrypto.apply_tree(tree)
        print("PASS minicrypto anchor and idempotent apply on real tree")
    else:
        print("PASS minicrypto anchor (kernel tree not present)")


if __name__ == "__main__":
    main()
