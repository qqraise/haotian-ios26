#!/usr/bin/env python3
"""Extract an iOS APFS volume's file tree on Linux -- what ios26/fetch.sh does with hdiutil.

7-Zip 26's APFS extractor is not usable here (it stopped halfway through os.dmg and errored on
systemos.dmg), so this drives K90's own reader instead: tools/apfs/apfs_reader.py already
parses the container, the file-system tree, extents and xattrs, and decompresses decmpfs
(zlib / lzfse; in the attribute or in the resource fork).  Run it with a python that has
`lzfse` importable (~/uefi-venv/bin/python).

usage: extract-ios26.py IMAGE DEST [--apfs-tools DIR] [--volume N]

Owners, modes and the links 7-Zip refused ("dangerous link path") are not reproduced here:
system.manifest carries all of it and mkapfs.py rebuilds the image from the manifest.
"""
import argparse
import os
import stat
import sys

ap = argparse.ArgumentParser()
ap.add_argument("image")
ap.add_argument("dest")
ap.add_argument("--apfs-tools", default=os.path.expanduser("~/userland/tools/apfs"))
ap.add_argument("--volume", type=int, default=0)
ap.add_argument("--stream-threshold", type=int, default=256 * 1024 * 1024,
                help="uncompressed files above this are read extent by extent")
ap.add_argument("--lzbitmap", default="~/liblzbitmap.so",
                help="liblzbitmap.so built from tools/lzbitmap.c (decmpfs type 13/14)")
a = ap.parse_args()

sys.path.insert(0, a.apfs_tools)
from apfs_reader import (Container, Volume, ROOT_DIR_INO_NUM, DECMPFS_MAGIC,  # noqa: E402
                         checksum_ok, obj_hdr, RSRC_FORK_XATTR_NAME)
from apfs_super import ApfsError  # noqa: E402
import ctypes  # noqa: E402
import struct  # noqa: E402

# decmpfs type 13/14 (LZBITMAP): K90's reader knows zlib / raw / lzfse only, so the pieces
# go through tools/lzbitmap.c (ported from apfs-fuse).
LIB = ctypes.CDLL(os.path.expanduser(a.lzbitmap))
LIB.decmpfs_type14_piece.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                     ctypes.c_size_t, ctypes.c_size_t]
LIB.decmpfs_type14_piece.restype = ctypes.c_size_t


def decmpfs_type(inode):
    hdr = inode.decmpfs
    if hdr is None or len(hdr) < 16:
        return None, 0
    magic, ctype, usize = struct.unpack_from("<IIQ", hdr, 0)
    return (ctype if magic == DECMPFS_MAGIC else None), usize


def write_type14(inode, path):
    """LZBITMAP pieces out of the resource fork, one 64 KB piece at a time."""
    ctype, usize = decmpfs_type(inode)
    rsrc = vol.xattr_bytes(inode.obj_id, RSRC_FORK_XATTR_NAME, inode.xattrs)
    if rsrc is None:
        raise ApfsError("inode %d: type %d without a resource fork" % (inode.obj_id, ctype))
    with open(path, "wb") as f:
        for k in range((usize + 0xFFFF) >> 16):
            expected = min(0x10000, usize - (k << 16))
            buf = ctypes.create_string_buffer(expected)
            n = LIB.decmpfs_type14_piece(buf, expected, rsrc, len(rsrc), k)
            if n != expected:
                raise ApfsError("inode %d piece %d: %d of %d bytes"
                                % (inode.obj_id, k, n, expected))
            f.write(buf.raw[:n])

container = Container(a.image)


def scan_apsb():
    """Every volume superblock in the image, newest transaction first."""
    import struct
    img, bs = container.image, container.block_size
    nblocks = struct.unpack_from("<Q", container.blocks.get(0, verify=False), 40)[0]
    out = []
    step = 256
    for start in range(0, nblocks, step):
        try:
            chunk = img.read(start * bs, step * bs)
        except Exception:                                   # noqa: BLE001
            continue
        for i in range(0, len(chunk) - 39, bs):
            blk = chunk[i:i + bs]
            if blk[32:36] == b"APSB" and checksum_ok(blk):
                out.append((start + i // bs, obj_hdr(blk)[1], blk))
    out.sort(key=lambda t: -t[1])
    return out


def open_volume():
    """
    A sealed volume's live superblock points at a tree that is gone (its root_tree_oid
    resolves to an unallocated block); the frozen contents live in an older superblock.
    Try the live one first, then every superblock in the image, newest first.
    """
    vol = list(container.volumes())[a.volume]
    try:
        vol.tree
        return vol, "live superblock"
    except Exception as e:                                   # noqa: BLE001
        print("live superblock unusable (%s); looking for the frozen one" % e, flush=True)
    for addr, xid, blk in scan_apsb():
        v = Volume(container, a.volume, obj_hdr(blk)[0], addr, blk)
        try:
            v.tree
            return v, "superblock at block %d (xid %d)" % (addr, xid)
        except Exception:                                   # noqa: BLE001
            continue
    raise SystemExit("no readable file-system tree in %s" % a.image)


vol, where = open_volume()
print("volume %d via %s: %d files, %d directories, %d symlinks" %
      (a.volume, where, vol.num_files, vol.num_directories, vol.num_symlinks), flush=True)

stats = {"dirs": 0, "files": 0, "symlinks": 0, "hardlinks": 0, "skipped": 0, "errors": []}
first_path = {}          # obj_id -> the path its bytes were written to (hard links)


def is_compressed(inode):
    hdr = inode.decmpfs
    return hdr is not None and len(hdr) >= 16 and \
        int.from_bytes(hdr[:4], "little") == DECMPFS_MAGIC


def write_uncompressed(inode, path):
    """Extent by extent, so a multi-GB file never becomes one bytearray."""
    size = inode._dstream[0]
    bs = container.block_size
    with open(path, "wb") as f:
        for logical, length, phys in vol.extents(inode.private_id):
            if logical >= size:
                continue
            n = min(length, size - logical)
            f.seek(logical)
            if phys == 0:                       # a hole
                f.write(b"\0" * n)
                continue
            data = container.blocks.raw(phys, (length + bs - 1) // bs)
            f.write(data[:n])


def walk(obj_id, dest):
    os.makedirs(dest, exist_ok=True)
    for name, file_id, _dtype in vol.dir_entries(obj_id):
        path = os.path.join(dest, name)
        try:
            inode = vol.inode(file_id)
        except Exception as e:                   # noqa: BLE001
            stats["errors"].append((path, "inode: %s" % e))
            continue
        try:
            if inode.is_dir:
                stats["dirs"] += 1
                walk(file_id, path)
            elif inode.is_link:
                target = inode.symlink_target_bytes()
                if target is None:
                    stats["errors"].append((path, "symlink without target"))
                    continue
                if os.path.lexists(path):
                    os.remove(path)
                os.symlink(target.decode("utf-8", "surrogateescape"), path)
                stats["symlinks"] += 1
            elif inode.is_reg:
                if inode.nlink > 1 and file_id in first_path:
                    os.link(first_path[file_id], path)
                    stats["hardlinks"] += 1
                    continue
                ctype, usize = decmpfs_type(inode)
                if ctype in (13, 14):
                    write_type14(inode, path)
                elif (not is_compressed(inode) and inode._dstream is not None
                        and inode._dstream[0] > a.stream_threshold):
                    write_uncompressed(inode, path)
                else:
                    with open(path, "wb") as f:
                        f.write(inode.contents())
                if inode.nlink > 1:
                    first_path[file_id] = path
                stats["files"] += 1
            else:
                stats["skipped"] += 1
        except Exception as e:                   # noqa: BLE001
            stats["errors"].append((path, "%s: %s" % (type(e).__name__, e)))


walk(ROOT_DIR_INO_NUM, a.dest)
total = stats["dirs"] + stats["files"] + stats["symlinks"]
print("extracted: %d dirs, %d files, %d symlinks, %d hard links, %d skipped" %
      (stats["dirs"], stats["files"], stats["symlinks"], stats["hardlinks"], stats["skipped"]))
print("entries written: %d (the image declares %d)" %
      (total, vol.num_files + vol.num_directories + vol.num_symlinks))
if stats["errors"]:
    print("errors: %d" % len(stats["errors"]))
    with open(a.dest.rstrip("/") + ".errors.txt", "w") as f:
        for path, why in stats["errors"]:
            f.write("%s\t%s\n" % (path, why))
    print("full list: %s.errors.txt" % a.dest.rstrip("/"))
    for path, why in stats["errors"][:20]:
        print("  %s: %s" % (path, why))
