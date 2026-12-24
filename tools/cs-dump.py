#!/usr/bin/env python3
"""Dump a CodeDirectory SuperBlob -- embedded in a Mach-O or a detached .sig file.

usage: cs-dump.py FILE [--hashes] [--cover-data]
  --hashes      print every code-slot hash (page N -> sha256)
  --cover-data  with a detached .sig next to DATA: verify the page hashes against DATA
"""
import sys
import struct
import hashlib

CSMAGIC_EMBEDDED_SIGNATURE = 0xFADE0CC0
CSMAGIC_CODEDIRECTORY = 0xFADE0C02
CSMAGIC_REQUIREMENTS = 0xFADE0C01
CSMAGIC_ENTITLEMENTS = 0xFADE7171
CSMAGIC_DER_ENTITLEMENTS = 0xFADE7172
CSMAGIC_BLOBWRAPPER = 0xFADE0B01
CSMAGIC_EMBEDDED_ENTITLEMENTS = 0xFADE7171

SLOT_NAMES = {
    0: "CodeDirectory", 1: "Info.plist", 2: "Requirements", 3: "ResourceDir",
    4: "Application", 5: "Entitlements", 7: "DER Entitlements",
    0x1000: "CMS Signature", 0x10000: "Team ID",
}
MAGIC_NAMES = {
    CSMAGIC_CODEDIRECTORY: "CodeDirectory",
    CSMAGIC_REQUIREMENTS: "Requirements",
    CSMAGIC_ENTITLEMENTS: "Entitlements",
    CSMAGIC_DER_ENTITLEMENTS: "DER Entitlements",
    CSMAGIC_BLOBWRAPPER: "CMS/BlobWrapper",
}


def be32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def find_superblob(d):
    """(offset, length) of a SuperBlob: at 0 for a .sig, or at LC_CODE_SIGNATURE."""
    if len(d) >= 12 and be32(d, 0) == CSMAGIC_EMBEDDED_SIGNATURE:
        return 0, be32(d, 4)
    if len(d) >= 32 and struct.unpack_from("<I", d, 0)[0] == 0xFEEDFACF:
        ncmds = struct.unpack_from("<I", d, 16)[0]
        off = 32
        for _ in range(ncmds):
            cmd, cmdsize = struct.unpack_from("<II", d, off)
            if cmd == 0x1D:
                do, ds = struct.unpack_from("<II", d, off + 8)
                return do, ds
            off += cmdsize
    raise SystemExit("no SuperBlob found")


def main(argv):
    path = argv[1]
    d = open(path, "rb").read()
    base, total = find_superblob(d)
    blob = d[base:base + total]
    count = be32(blob, 8)
    slots = [(be32(blob, 12 + 8 * i), be32(blob, 16 + 8 * i)) for i in range(count)]
    print("%s: SuperBlob %d bytes, %d slots" % (path, total, count))
    for t, o in slots:
        magic = be32(blob, o)
        end = min([oo for _t, oo in slots if oo > o] + [total])
        print("  slot 0x%04x (%-14s) off %-6d len %-6d magic 0x%08x (%s)"
              % (t, SLOT_NAMES.get(t, "?"), o, end - o, magic,
                 MAGIC_NAMES.get(magic, "?")))
        if magic == CSMAGIC_CODEDIRECTORY:
            (ver, flags, hash_off, ident_off, n_special, n_code, code_limit,
             hash_size, hash_type, platform, page) = struct.unpack_from(">IIIIIIIBBBB", blob, o + 8)
            print("    CD version 0x%08x flags 0x%08x" % (ver, flags))
            print("    hashType %d hashSize %d pageSize %d  nCode %d nSpecial %d"
                  % (hash_type, hash_size, page, n_code, n_special))
            print("    codeLimit %d  hashOffset %d (from slot start)" % (code_limit, hash_off))
            end_ident = blob.index(b"\0", o + ident_off)
            print("    ident %r" % blob[o + ident_off:end_ident].decode("latin-1"))
            if ver >= 0x20300:
                lim = struct.unpack_from(">Q", blob, o + 0x40)[0] if False else None
            if ver >= 0x20400:
                exec_base, exec_limit = struct.unpack_from(">QQ", blob, o + 0x40)
                print("    execSegBase 0x%x execSegLimit 0x%x (vers %08x)"
                      % (exec_base, exec_limit, struct.unpack_from(">I", blob, o + 0x60)[0]))
            if page:
                page = 1 << page
            if "--hashes" in argv:
                for i in range(n_code):
                    h = blob[o + hash_off + i * hash_size:o + hash_off + (i + 1) * hash_size]
                    print("    page %4d  %s" % (i, h.hex()))
            # verify against a data file if given
            if "--cover-data" in argv:
                k = argv.index("--cover-data") + 1
                data = open(argv[k], "rb").read()
                fn = {1: hashlib.sha1, 2: hashlib.sha256}.get(hash_type)
                if fn is None:
                    print("    cover: unsupported hashType %d" % hash_type)
                    continue
                bad = []
                for i in range(n_code):
                    chunk = data[i * page:min((i + 1) * page, code_limit)]
                    want = blob[o + hash_off + i * hash_size:o + hash_off + (i + 1) * hash_size]
                    if fn(chunk).digest() != want:
                        bad.append(i)
                print("    cover %s: %d bytes vs codeLimit %d, %d/%d pages mismatch %s"
                      % (argv[k], len(data), code_limit, len(bad), n_code, bad[:8]))
                if len(data) != code_limit:
                    print("    ** size differs from codeLimit **")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
