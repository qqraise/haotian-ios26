#!/usr/bin/env python3
"""Dump an APFS container's volumes: name, role, volume uuid, volume group uuid.

usage: apfs-vols.py IMAGE

apfs_vol_superblock up to apfs_role is a fixed layout (apfs_format.h):
  32 header | magic,fs_index 8 | features,ro_compat,incompat 24 | unmount 8 |
  reserve,quota,alloc 24 | meta_crypto 20 | tree types 12 | oids 32 | revert 16 |
  next_obj_id 8 | 5 counters 40 | blocks 16 | uuid 16 | last_mod 8 | fs_flags 8 |
  formatted_by + modified_by[8] 432 | name 256 | next_doc_id 4 | role 2 |
  reserved 2 | volume_group_id 16
"""
import os
import sys
import struct

if not hasattr(os, "pread"):
    def _pread(fd, length, off):
        os.lseek(fd, off, os.SEEK_SET)
        return os.read(fd, length)

    os.pread = _pread

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apfs_reader import Container      # noqa: E402

ROLES = {0x1: "System", 0x2: "User", 0x4: "Recovery", 0x8: "VM", 0x10: "Preboot",
         0x20: "Installer", 0x40: "Data", 0x80: "Baseband", 0x100: "Update"}
ROLE_OFF = 964
GROUP_OFF = 968


def guid(u):
    h = u.hex()
    return "%s-%s-%s-%s-%s" % (h[0:8], h[8:12], h[12:16], h[16:20], h[20:32])


def main(argv):
    c = Container(argv[1])
    print("container uuid  %s" % guid(c.nx["uuid"]))
    for v in c.volumes():
        raw = c.blocks.get(v.addr)
        role = struct.unpack_from("<H", raw, ROLE_OFF)[0]
        group = raw[GROUP_OFF:GROUP_OFF + 16]
        print("volume %d  %-8s role 0x%-3x %-8s uuid %s  group %s"
              % (v.index, getattr(v, "volname", "?"), role, ROLES.get(role, "-"),
                 guid(v.vol_uuid), guid(group)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
