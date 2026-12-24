#!/usr/bin/env python3
"""Set every entry of an APFS manifest to 0755, keeping the type bits.

The ios26 system.manifest came out of the extractor with 0644/0664 for regular files, so the
built image has no execute bits anywhere -- /sbin/init and /sbin/launchd.ios included.  Rather
than patch the image afterwards (tools/apfs-fixmodes.py), give the builder the modes it needs:
dirs 040755, files 0100755, links 0120755.  usage: vm-patch-manifest.py MANIFEST
"""
import sys

path = sys.argv[1]
src = open(path, "rb").read().split(b"\n")
out = []
changed = 0
for line in src:
    f = line.split(b"\t")
    if len(f) >= 4:
        try:
            mode = int(f[0], 8)
        except ValueError:
            mode = -1
        if mode > 0:
            new = (mode & 0o170000) | 0o755
            if new != mode:
                changed += 1
            f[0] = ("%o" % new).encode()
            line = b"\t".join(f)
    out.append(line)
open(path + ".orig", "wb").write(b"\n".join(src))
open(path, "wb").write(b"\n".join(out))
print("%s: %d lines, %d modes rewritten to 0755 (backup %s.orig)"
      % (path, len(src), changed, path))
