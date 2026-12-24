#!/usr/bin/env python3
"""Read one file out of an APFS image: apfs-get.py IMAGE PATH [OUT]

PATH is absolute inside the volume; with no OUT the bytes go to stdout (use --list for
a directory listing, --meta for size/mode only).
"""
import sys
import os

# apfs_super reads with os.pread, which Windows lacks (see apfs-fixmodes.py)
if not hasattr(os, "pread"):
    def _pread(fd, length, off):
        os.lseek(fd, off, os.SEEK_SET)
        return os.read(fd, length)

    def _pwrite(fd, data, off):
        os.lseek(fd, off, os.SEEK_SET)
        return os.write(fd, data)

    os.pread = _pread
    os.pwrite = _pwrite

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apfs_reader import Container, Inode          # noqa: E402


def main(argv):
    if len(argv) < 3:
        raise SystemExit(__doc__)
    img, path = argv[1], argv[2]
    c = Container(img)
    vols = c.volumes()
    for i, v in enumerate(vols):
        sys.stderr.write("volume %d: %s\n" % (i, getattr(v, "name", "?")))
    # first volume that has the path
    for v in vols:
        hit = v.lookup(path)
        if hit is None:
            continue
        oid, dtype = hit
        if dtype == 2 or dtype == 4:      # dir
            if "--list" in argv:
                for name, fid, t in sorted(v.dir_entries(oid)):
                    sys.stderr.write("%s\t%d\t%d\n" % (name, fid, t))
                print("directory %s: %d entries" % (path, len(list(v.dir_entries(oid)))))
                return 0
            print("directory %s" % path)
            return 0
        ino = v.inode(oid)
        if "--meta" in argv:
            print("oid=%d size=%d mode=%o" % (oid, ino.size, ino.mode))
            return 0
        data = ino.contents()
        out = argv[3] if len(argv) > 3 and not argv[3].startswith("--") else None
        if out:
            with open(out, "wb") as f:
                f.write(data)
            sys.stderr.write("%s -> %s (%d bytes)\n" % (path, out, len(data)))
        else:
            sys.stdout.buffer.write(data)
        return 0
    sys.stderr.write("not found: %s\n" % path)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
