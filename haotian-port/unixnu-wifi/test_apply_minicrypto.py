#!/usr/bin/env python3
"""Host tests for the anchored minicrypto fixes (no phone or firmware needed)."""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_minicrypto  # noqa: E402

ROOT = HERE.parents[1]

DIGEST_FIXTURE = """\
static void
sha512_compress(ccdigest_state_t state, size_t nblocks, const void *in)
{
#if defined(KERNEL)
\tif (mc_ce_has_sha512() && !ml_at_interrupt_context() && nblocks >= 1) {
\t\tmc_ce_sha512_compress(ccdigest_u64(state), nblocks, in);
\t\treturn;
\t}
#else
\tif (mc_ce_has_sha512() && nblocks >= 1) {
\t\tmc_ce_sha512_compress(ccdigest_u64(state), nblocks, in);
\t\treturn;
\t}
#endif
\tsha512_compress_scalar(state, nblocks, in);
}
"""

CE_FIXTURE = """\
static void
mc_ce_sha512_round(void)
{
\t__asm__ volatile(
\t\t"sha512h q2, q0, v1.2d\\n\\t"
\t\t"sha512h2 q2, q3, v4.2d\\n\\t"
\t\t\t\t:: "r"(w_in), "r"(xy), "r"(t1), "r"(a_new)
#ifdef KERNEL
\t\t\t\t: "memory"
#else
\t\t\t\t: "v0", "v1", "v2", "v3", "v4", "memory"
#endif
\t);
}
"""


def make_fixture(root):
	for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
		minicrypto = root / tree / "osfmk/minicrypto"
		minicrypto.mkdir(parents=True, exist_ok=True)
		(minicrypto / "mc_digests.c").write_text(DIGEST_FIXTURE)
		(minicrypto / "mc_ce_arm64.c").write_text(CE_FIXTURE)


def assert_invalid_anchor_fails():
	for bad in ("nothing here\n", apply_minicrypto.ANCHOR * 2):
		try:
			apply_minicrypto.replace_once(bad, apply_minicrypto.ANCHOR, "x")
			raise AssertionError("invalid digest anchor was accepted")
		except ValueError:
			pass
	for bad in ("nothing here\n", apply_minicrypto.CE_ANCHOR * 2):
		try:
			apply_minicrypto.replace_once(bad, apply_minicrypto.CE_ANCHOR, "x")
			raise AssertionError("invalid CE anchor was accepted")
		except ValueError:
			pass


def assert_constants():
	assert "mc_ce_has_sha512()" in apply_minicrypto.ANCHOR
	assert "if (0 && mc_ce_has_sha512()" in apply_minicrypto.REPLACEMENT
	assert "portable scalar compress" in apply_minicrypto.REPLACEMENT
	assert "#ifdef KERNEL" in apply_minicrypto.CE_ANCHOR
	assert ': "memory"' in apply_minicrypto.CE_ANCHOR
	assert ': "v0", "v1", "v2", "v3", "v4", "memory"' in apply_minicrypto.CE_REPLACEMENT
	assert "#ifdef KERNEL" not in apply_minicrypto.CE_REPLACEMENT


def assert_fixture_apply():
	with tempfile.TemporaryDirectory() as tmp:
		root = Path(tmp)
		make_fixture(root)
		paths = apply_minicrypto.apply_tree(root)
		assert len(paths) == 4
		for path in paths:
			text = path.read_text()
			if path.name == "mc_digests.c":
				assert apply_minicrypto.DIGEST_MARKER in text
				assert "if (0 && mc_ce_has_sha512()" in text
				# The non-KERNEL branch must remain untouched.
				assert "#else\n\tif (mc_ce_has_sha512() && nblocks >= 1)" in text
			else:
				assert apply_minicrypto.CE_MARKER in text
				# Reverting the KERNEL branch to the old clobber (or leaving the
				# #ifdef block in place) must fail these checks.
				assert '#ifdef KERNEL\n\t\t\t\t: "memory"' not in text
				assert text.count(': "v0", "v1", "v2", "v3", "v4", "memory"') == 1
				assert "sha512h q2, q0, v1.2d" in text
		before = {p: p.read_text() for p in paths}
		apply_minicrypto.apply_tree(root)
		assert {p: p.read_text() for p in paths} == before, "second apply is not idempotent"


def assert_drifted_tree_not_half_patched():
	with tempfile.TemporaryDirectory() as tmp:
		root = Path(tmp)
		make_fixture(root)
		ce = root / "xnu/files/osfmk/minicrypto/mc_ce_arm64.c"
		ce.write_text(CE_FIXTURE.replace('"r"(a_new)', '"r"(other)'))
		digest = root / "xnu/files/osfmk/minicrypto/mc_digests.c"
		original_digest = digest.read_text()
		try:
			apply_minicrypto.apply_tree(root)
			raise AssertionError("drifted CE anchor was accepted")
		except ValueError:
			pass
		assert digest.read_text() == original_digest, "digest file was written before CE anchor failed"


def main():
	assert_constants()
	assert_invalid_anchor_fails()
	assert_fixture_apply()
	assert_drifted_tree_not_half_patched()
	real = ROOT / ".tmp/local-inputs/hackios-xnu-kernel-local"
	minicrypto_files = [
		real / "xnu/files/osfmk/minicrypto/mc_digests.c",
		real / "xnu/files/osfmk/minicrypto/mc_ce_arm64.c",
		real / "xnu-src/xnu-12377.121.6/osfmk/minicrypto/mc_digests.c",
		real / "xnu-src/xnu-12377.121.6/osfmk/minicrypto/mc_ce_arm64.c",
	]
	if all(path.is_file() for path in minicrypto_files):
		apply_minicrypto.apply_tree(real)
		before = {path: path.read_text() for path in minicrypto_files}
		apply_minicrypto.apply_tree(real)
		assert {path: path.read_text() for path in minicrypto_files} == before
		print("PASS minicrypto fixture, anchors and idempotent apply on real tree")
	else:
		print("PASS minicrypto fixture and anchors (kernel tree not present)")


if __name__ == "__main__":
	main()
