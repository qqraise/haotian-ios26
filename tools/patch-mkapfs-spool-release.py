#!/usr/bin/env python3
"""Release each spool piece once mkapfs has written it out (run on the VM, idempotent).

mkapfs keeps every compressed resource fork in `<output>.spool` and, at the end, writes the
container by reading the pieces back in output order -- so the peak disk use is spool + output
(~20 GB for a 15 GB root file system, which this VM cannot hold).  The container itself is a
sparse file (`f.truncate(bc * BS)`), so punching a hole in the spool after each piece has been
copied keeps the peak at about max(spool, output).

The pieces are read exactly once each (one sid -> one ('spool', where, size) entry), so the hole
can never be read again.  If fallocate is unavailable the function is a no-op and the run behaves
as before.

usage: patch-mkapfs-spool-release.py [path-to-mkapfs.py]
"""
import io
import os
import sys

path = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
    "~/userland/tools/apfs/mkapfs.py")

RELEASE = '''

def _release_spool(fd, offset, length):
    """Give a written-out spool piece's space back: FALLOC_FL_PUNCH_HOLE | FALLOC_FL_KEEP_SIZE."""
    try:
        import ctypes
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.fallocate.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_longlong, ctypes.c_longlong]
        libc.fallocate(fd, 0x02 | 0x01, offset, length)
    except Exception:
        pass

'''

OLD = """                    else:
                        v.spool.seek(where)
                        f.write(v.spool.read(size))"""
NEW = """                    else:
                        v.spool.seek(where)
                        piece = v.spool.read(size)
                        f.write(piece)
                        _release_spool(v.spool.fileno(), where, size)"""

s = io.open(path, encoding="utf-8").read()
if "_release_spool" in s:
    print("already patched")
    sys.exit(0)
if OLD not in s:
    sys.exit("anchor not found in %s" % path)

anchor = "def main():"
if s.count(anchor) != 1:
    sys.exit("main() anchor not unique in %s" % path)
s = s.replace(anchor, RELEASE.lstrip("\n") + anchor)
s = s.replace(OLD, NEW)
if not os.path.exists(path + ".orig"):
    io.open(path + ".orig", "w", encoding="utf-8").write(io.open(path, encoding="utf-8").read())
io.open(path, "w", encoding="utf-8").write(s)
print("patched: spool pieces are released as they are written out")
