"""Apply the opt-in haotian 120 Hz DDIC mode switch to an XNU checkout."""
import pathlib
import shutil
import sys

overlay = pathlib.Path(__file__).resolve().parent
root = pathlib.Path(sys.argv[1]).resolve()
source = root / "xnu-src/xnu-12377.121.6"
assert source.is_dir(), "run xnu26/apply.sh first"

for tree in (root / "xnu/files", source):

	dest = tree / "iokit/Kernel"
	assert dest.is_dir()
	shutil.copy2(overlay / "haotian_panel_mode.inc", dest / "haotian_panel_mode.inc")
	p = dest / "MiniFramebufferDCS.inc"
	s = p.read_text()
	assert '#include "haotian_panel_mode.inc"' not in s, "display overlay already applied"
	anchor = "static void\ndcs_fail(const char * why)"
	assert s.count(anchor) == 1
	s = s.replace(anchor, '#include "haotian_panel_mode.inc"\n\n' + anchor)
	anchor = "\tdcs.canRead = true;\n"
	assert s.count(anchor) == 1
	s = s.replace(anchor, "\tif (!haotian_panel_mode_120()) {\n\t\tdcs_fail(\"120 Hz panel mode switch failed\");\n\t\treturn;\n\t}\n" + anchor)
	p.write_text(s)
print("haotian panel mode overlay applied: fb_mode=120 is opt-in")
