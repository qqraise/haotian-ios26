#!/usr/bin/env python3
"""Make mkapfs.py's worker count configurable (run on the VM, idempotent).

K90's mkapfs.py builds its compression pool with
    concurrent.futures.ProcessPoolExecutor()
which on Python 3.14 means a forkserver plus one worker per CPU.  On this 12 vCPU / 9 GB VM
that is 26 processes for ~215,000 files: the workers idle at ~3 % CPU, the spool file stops
growing and the run never ends.  MKAPFS_WORKERS=1 (or 2) runs it without the pool deadlock.

usage: patch-mkapfs-workers.py [path-to-mkapfs.py]
"""
import io
import os
import sys

path = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
    "~/userland/tools/apfs/mkapfs.py")
old = "pool = concurrent.futures.ProcessPoolExecutor()"
new = ('pool = concurrent.futures.ProcessPoolExecutor('
       'max_workers=int(os.environ.get("MKAPFS_WORKERS", "4")))')

s = io.open(path, encoding="utf-8").read()
if new in s:
    print("already patched")
elif old in s:
    if not os.path.exists(path + ".orig"):
        io.open(path + ".orig", "w", encoding="utf-8").write(s)
    io.open(path, "w", encoding="utf-8").write(s.replace(old, new))
    print("patched: worker count now comes from MKAPFS_WORKERS (default 4)")
else:
    sys.exit("anchor not found in %s" % path)
