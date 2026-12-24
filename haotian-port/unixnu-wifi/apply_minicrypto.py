#!/usr/bin/env python3
"""Apply haotian's anchored minicrypto source fixes to a kernel tree.

Both fixes are needed for kernels built with Apple Silicon clang on this host:

1. mc_ce_arm64.c: the KERNEL branch of the SHA-512 inline asm only lists
   "memory" and omits the vector register clobbers v0..v4. Apple Silicon clang
   then reuses vector registers across the asm, and minicrypto's sha384
   self-test fails on haotian (SM8750):
     panic: minicrypto: sha384 self-test failed @mc_provider.c:505
   Add the same v0..v4 clobbers that the non-KERNEL branch already has.
2. mc_digests.c: keep the portable scalar SHA-512/384 compress path as a
   defensive fallback instead of calling the CE path during the self-test.

Only anchored replacements are made on the fixed upstream xnu-12377.121.6
files; no modified kernel source is stored in this repository.

usage: apply_minicrypto.py <kernel-tree>
"""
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
DIGEST_MARKER = "haotian: the CE SHA-512 path"

CE_ANCHOR = (
	'\t\t\t\t:: "r"(w_in), "r"(xy), "r"(t1), "r"(a_new)\n'
	"#ifdef KERNEL\n"
	'\t\t\t\t: "memory"\n'
	"#else\n"
	'\t\t\t\t: "v0", "v1", "v2", "v3", "v4", "memory"\n'
	"#endif\n"
)
CE_REPLACEMENT = (
	'\t\t\t\t:: "r"(w_in), "r"(xy), "r"(t1), "r"(a_new)\n'
	"\t\t\t\t/* haotian: KERNEL branch must clobber v0..v4; Apple Silicon clang\n"
	"\t\t\t\t * otherwise reuses vector registers across this asm and the\n"
	"\t\t\t\t * sha384 self-test fails on SM8750. */\n"
	'\t\t\t\t: "v0", "v1", "v2", "v3", "v4", "memory"\n'
)
CE_MARKER = "haotian: KERNEL branch must clobber v0..v4"


def _paths(root, relative):
	root = Path(root)
	return [
		root / "xnu/files" / relative,
		root / "xnu-src/xnu-12377.121.6" / relative,
	]


def apply_digest_text(text):
	if DIGEST_MARKER in text:
		return text
	return replace_once(text, ANCHOR, REPLACEMENT)


def apply_ce_text(text):
	if CE_MARKER in text:
		return text
	return replace_once(text, CE_ANCHOR, CE_REPLACEMENT)


def apply_tree(root):
	root = Path(root)
	changes = []
	for path in _paths(root, "osfmk/minicrypto/mc_digests.c"):
		changes.append((path, apply_digest_text(path.read_text())))
	for path in _paths(root, "osfmk/minicrypto/mc_ce_arm64.c"):
		changes.append((path, apply_ce_text(path.read_text())))
	# Write only after every anchor matched, so a drifted tree is not half-patched.
	for path, text in changes:
		path.write_text(text)
	return [path for path, _ in changes]


if __name__ == "__main__":
	if len(sys.argv) != 2:
		raise SystemExit("usage: apply_minicrypto.py <kernel-tree>")
	for p in apply_tree(sys.argv[1]):
		print("wrote", p)
