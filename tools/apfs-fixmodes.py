#!/usr/bin/env python3
"""Restore the execute bits that the rootfs extraction dropped, in place, in an APFS image.

The ios26 rootfs came out of the extractor with every mode 0664, so nothing in it can be
exec'd -- /sbin/launchd.ios included, which is what init hands process 1 over to.  Rebuilding
the 11 GB image is expensive, so this walks the catalog b-tree of the live volume and rewrites
the mode field of each inode record (j_inode_val_t.mode, u16 at offset 80), then recomputes the
node's Fletcher-64 checksum.

usage: apfs-fixmodes.py IMAGE [--apply] [--show PATH]
  (no --apply)  count what would change, write nothing
  --apply       write the patched nodes back
  --show PATH   print the mode of one path afterwards (needs the reader's lookup)
"""
import os
import struct
import sys

# apfs_super reads with os.pread/os.pwrite, which Windows lacks: single-threaded shims.
if not hasattr(os, "pread"):
    def _pread(fd, length, off):
        os.lseek(fd, off, os.SEEK_SET)
        return os.read(fd, length)

    def _pwrite(fd, data, off):
        os.lseek(fd, off, os.SEEK_SET)
        return os.write(fd, data)

    os.pread = _pread
    os.pwrite = _pwrite

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/apfs")

from apfs_super import (fletcher64, BTREE_NODE_DATA_OFF, BTREE_INFO_SIZE,   # noqa: E402
                        BTNODE_ROOT, BTNODE_LEAF, BTNODE_FIXED_KV_SIZE,
                        OBJ_ID_MASK, OBJ_TYPE_SHIFT, TYPE_INODE,
                        S_IFMT, S_IFREG, S_IFDIR)
from apfs_reader import Container, Node                                      # noqa: E402

MODE_OFF = 80          # j_inode_val_t.mode


def read_block(f, addr, bs):
    f.seek(addr * bs)
    b = f.read(bs)
    if len(b) != bs:
        raise SystemExit("short read at block %d" % addr)
    return bytearray(b)


def want(mode):
    """0664/0775 -> 0755 for files and directories; symlinks and the rest keep theirs."""
    ifmt = mode & S_IFMT
    if ifmt in (S_IFREG, S_IFDIR):
        return ifmt | 0o755
    return mode


class Patcher:
    def __init__(self, path, apply):
        self.path = path
        self.apply = apply
        self.f = open(path, "r+b" if apply else "rb")
        self.c = Container(path)
        self.bs = self.c.block_size
        self.nodes = 0
        self.leaves = 0
        self.inodes = 0
        self.changed = 0
        self.written = 0
        self.seen = set()

    def node_block(self, tree, oid):
        addr = oid if (tree.physical or tree.resolve is None) else tree.resolve(oid)
        if addr in self.seen:
            return None
        self.seen.add(addr)
        return addr, read_block(self.f, addr, self.bs)

    def walk(self, tree, oid):
        got = self.node_block(tree, oid)
        if got is None:
            return
        addr, blk = got
        self.nodes += 1
        node = Node(addr, bytes(blk), self.bs, tree.key_size, tree.val_size)
        dirty = False
        for i in range(node.nkeys):
            if node.fixed:
                koff, voff = struct.unpack_from("<HH", blk, node.toc_off + 4 * i)
                klen, vlen = node.key_size, (node.val_size if node.is_leaf else 8)
            else:
                koff, klen, voff, vlen = struct.unpack_from("<HHHH", blk, node.toc_off + 8 * i)
            if voff == 0xFFFF:
                continue
            vpos = node.val_end - voff
            if not node.is_leaf:
                child = struct.unpack_from("<Q", blk, vpos)[0]
                self.walk(tree, child)
                continue
            if klen < 8:
                continue
            key = blk[node.key_base + koff:node.key_base + koff + klen]
            if struct.unpack_from("<Q", key, 0)[0] >> OBJ_TYPE_SHIFT != TYPE_INODE:
                continue
            self.inodes += 1
            mode = struct.unpack_from("<H", blk, vpos + MODE_OFF)[0]
            new = want(mode)
            if new != mode:
                self.changed += 1
                dirty = True
                struct.pack_into("<H", blk, vpos + MODE_OFF, new)
        if node.is_leaf:
            self.leaves += 1
        if dirty and self.apply:
            struct.pack_into("<Q", blk, 0, fletcher64(bytes(blk[8:])))
            self.f.seek(addr * self.bs)
            self.f.write(blk)
            self.written += 1

    def run(self):
        vols = self.c.volumes()
        print("container: block_size=%d volumes=%d" % (self.bs, len(vols)))
        for v in vols:
            print("volume %s: sealed=%s files=%d dirs=%d" %
                  (getattr(v, "name", "?"), v.sealed, v.num_files, v.num_directories))
            self.walk(v.tree, v.root_tree_oid)
        self.f.close()
        print("nodes=%d leaves=%d inodes=%d changed=%d written=%d apply=%s" %
              (self.nodes, self.leaves, self.inodes, self.changed, self.written, self.apply))


def show(path, wanted):
    c = Container(path)
    v = c.volumes()[0]
    ino = v.lookup(wanted)
    if ino is None:
        print("%s: not found" % wanted)
        return
    print("%s: mode=%o" % (wanted, ino.mode))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    image = sys.argv[1]
    if "--show" in sys.argv:
        show(image, sys.argv[sys.argv.index("--show") + 1])
    else:
        Patcher(image, "--apply" in sys.argv).run()
