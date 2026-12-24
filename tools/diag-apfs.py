#!/usr/bin/env python3
"""Locate where apfs_reader stops on a sealed iOS cryptex volume (checksum failure).

usage: diag-apfs.py IMAGE
"""
import sys

sys.path.insert(0, "/home/tomid/userland/tools/apfs")
from apfs_reader import (Container, Volume, checksum_ok, obj_hdr,  # noqa: E402
                         OBJECT_TYPE_MASK, APFS_MAGIC)
from apfs_super import ApfsError  # noqa: E402

path = sys.argv[1]
c = Container(path)
print("container: xid=%d checkpoints_seen=%d block_size=%d" %
      (c.xid, c.checkpoints_seen, c.block_size))
print("nx fs_oid:", c.nx["fs_oid"])

for i, oid in enumerate(c.nx["fs_oid"]):
    if not oid:
        continue
    try:
        addr = c.omap.lookup(oid, c.xid)
    except Exception as e:                                   # noqa: BLE001
        print("fs_oid %d: omap lookup failed: %s" % (oid, e))
        continue
    blk = c.blocks.raw(addr)
    print("fs_oid %d -> addr %d  checksum_ok=%s  magic=%r  objtype=%s" %
          (oid, addr, checksum_ok(blk), blk[32:36], obj_hdr(blk)[2] & OBJECT_TYPE_MASK))
    if blk[32:36] != APFS_MAGIC:
        continue
    v = Volume(c, i, oid, addr, blk)
    print("  volume %d: sealed=%s incompat=0x%x num_files=%d dirs=%d symlinks=%d snapshots=%d" %
          (i, v.sealed, v.incompat, v.num_files, v.num_directories, v.num_symlinks,
           v.num_snapshots))
    print("  omap_oid=%d root_tree_oid=%d snap_meta_tree_oid=%d extentref=%d" %
          (v.omap_oid, v.root_tree_oid, v.snap_meta_tree_oid, v.extentref_tree_oid))
    for label, toid in (("root_tree", v.root_tree_oid), ("snap_meta", v.snap_meta_tree_oid),
                        ("extentref", v.extentref_tree_oid)):
        if not toid:
            continue
        try:
            taddr = v.omap.lookup(toid, c.xid)
            tb = c.blocks.raw(taddr)
            print("  %-9s oid %d -> addr %d checksum_ok=%s objtype=%s" %
                  (label, toid, taddr, checksum_ok(tb), obj_hdr(tb)[2] & OBJECT_TYPE_MASK))
        except Exception as e:                               # noqa: BLE001
            print("  %-9s oid %d -> ERR %s" % (label, toid, e))
        # A sealed volume keeps its trees at physical object identifiers: the oid IS the
        # block address and the object map has no entry for it.
        try:
            pb = c.blocks.raw(toid)
            print("  %-9s oid %d as PHYSICAL addr: checksum_ok=%s objtype=%s" %
                  (label, toid, checksum_ok(pb), obj_hdr(pb)[2] & OBJECT_TYPE_MASK))
        except Exception as e:                               # noqa: BLE001
            print("  %-9s oid %d as PHYSICAL addr: ERR %s" % (label, toid, e))
