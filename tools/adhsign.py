#!/usr/bin/env python3
"""Rewrite the embedded code signature of a Mach-O: change the CodeDirectory page size.

The extracted iOS binaries carry ad hoc CodeDirectories hashed with 4 KB pages, while this
kernel runs with 16 KB pages and refuses them ("Failed to verify codedirectory
[-67062|errSecCSUnsigned]").  This keeps everything else -- identifier, team, requirements,
entitlements, execSeg, flags -- and only re-lays the code-slot hashes for another page size.

usage: adhsign.py FILE [--page 16384] [--out OUT]
  --page  the page size the hashes are computed over (default 16384)
  --out   write here instead of in place
"""
import hashlib
import struct
import sys

MH_MAGIC_64 = 0xFEEDFACF
LC_CODE_SIGNATURE = 0x1D
CSMAGIC_EMBEDDED_SIGNATURE = 0xFADE0CC0
CSMAGIC_CODEDIRECTORY = 0xFADE0C02
CSSLOT_CODEDIRECTORY = 0
HASH_SHA256 = 2


def be32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def find_signature(d):
    """(lc_offset, dataoff, datasize) of LC_CODE_SIGNATURE, or None."""
    if struct.unpack_from("<I", d, 0)[0] != MH_MAGIC_64:
        raise SystemExit("not a 64-bit Mach-O")
    ncmds = struct.unpack_from("<I", d, 16)[0]
    off = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", d, off)
        if cmd == LC_CODE_SIGNATURE:
            dataoff, datasize = struct.unpack_from("<II", d, off + 8)
            return off, dataoff, datasize
        off += cmdsize
    return None


def rewrite(d, page, drop=(), no_special=False):
    d = bytearray(d)
    found = find_signature(d)
    if found is None:
        raise SystemExit("no LC_CODE_SIGNATURE")
    lc_off, dataoff, datasize = found
    blob = bytes(d[dataoff:dataoff + datasize])
    if be32(blob, 0) != CSMAGIC_EMBEDDED_SIGNATURE:
        raise SystemExit("signature is not an embedded SuperBlob")

    count = be32(blob, 8)
    slots = [(be32(blob, 12 + 8 * i), be32(blob, 16 + 8 * i)) for i in range(count)]
    cd_off = next((o for t, o in slots if t == CSSLOT_CODEDIRECTORY), None)
    if cd_off is None:
        raise SystemExit("no CodeDirectory slot")
    cd = blob[cd_off:]
    if be32(cd, 0) != CSMAGIC_CODEDIRECTORY:
        raise SystemExit("bad CodeDirectory magic")

    hash_off = be32(cd, 16)
    n_special = be32(cd, 24)
    n_code = be32(cd, 28)
    code_limit = be32(cd, 32)
    hash_size = cd[36]
    hash_type = cd[37]
    if hash_type != HASH_SHA256 or hash_size != 32:
        raise SystemExit("only SHA-256 CodeDirectories are handled (hashType=%d size=%d)"
                         % (hash_type, hash_size))
    if code_limit != dataoff:
        raise SystemExit("codeLimit %d is not the signature offset %d" % (code_limit, dataoff))

    page_bits = page.bit_length() - 1
    if 1 << page_bits != page:
        raise SystemExit("page size must be a power of two")
    new_n_code = (code_limit + page - 1) // page
    if no_special:
        # no special slots at all: the header, the identifier and the team stay, the
        # special-slot hashes (and the blobs they cover) go
        prefix = bytearray(cd[:hash_off - hash_size * n_special])
        struct.pack_into(">I", prefix, 24, 0)              # nSpecialSlots
        new_hash_off = len(prefix)
        struct.pack_into(">I", prefix, 16, new_hash_off)   # hashOffset
        n_special = 0
    else:
        # everything before the code hashes stays: header, identifier, team, special-slot hashes
        prefix = bytearray(cd[:hash_off])
        new_hash_off = hash_off
    struct.pack_into(">I", prefix, 28, new_n_code)          # nCodeSlots
    prefix[39] = page_bits                                 # pageSize
    new_length = new_hash_off + hash_size * new_n_code
    struct.pack_into(">I", prefix, 4, new_length)           # length

    # The load command lives inside the hashed code, so its datasize must be final before
    # the pages are hashed: the new SuperBlob length is known once the slot sizes are.
    blobs = {}
    for t, o in slots:
        if t == CSSLOT_CODEDIRECTORY:
            continue
        # a blob's length is the next slot's offset, or the SuperBlob length for the last
        end = min([oo for _t, oo in slots if oo > o] + [be32(blob, 4)])
        blobs[t] = blob[o:end]

    keep = [t for t, _ in slots if t not in drop]
    if no_special:
        keep = [CSSLOT_CODEDIRECTORY]
    count = len(keep)
    new_cd_len = new_length
    # lay the SuperBlob out exactly as it was: the index, then the blobs back to back.
    # (padding a blob to 4 bytes changes its length and breaks the special-slot hash that
    #  covers it -- the entitlements blob of launchd_cache_loader is 390 bytes, not 392.)
    index_len = 12 + 8 * count
    order = keep
    offsets, at = {}, index_len
    for t in order:
        offsets[t] = at
        at += new_cd_len if t == CSSLOT_CODEDIRECTORY else len(blobs[t])
    super_len = at

    # patch the load command, then hash the code
    struct.pack_into("<I", d, lc_off + 12, super_len)       # datasize
    if dataoff + super_len > len(d):
        d.extend(b"\0" * (dataoff + super_len - len(d)))

    hashes = b"".join(hashlib.sha256(bytes(d[i * page:min((i + 1) * page, code_limit)])).digest()
                     for i in range(new_n_code))
    new_cd = bytes(prefix) + hashes

    out = bytearray()
    out += struct.pack(">III", CSMAGIC_EMBEDDED_SIGNATURE, super_len, count)
    for t in order:
        out += struct.pack(">II", t, offsets[t])
    for t in order:
        out += new_cd if t == CSSLOT_CODEDIRECTORY else blobs[t]
    d[dataoff:dataoff + super_len] = out
    return bytes(d), {"old_page": 1 << cd[39], "new_page": page,
                      "old_n_code": n_code, "new_n_code": new_n_code,
                      "super_len": super_len, "old_datasize": datasize}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    src = sys.argv[1]
    page = int(sys.argv[sys.argv.index("--page") + 1]) if "--page" in sys.argv else 16384
    dst = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else src
    drop = ()
    if "--drop" in sys.argv:
        drop = tuple(int(x, 0) for x in sys.argv[sys.argv.index("--drop") + 1].split(","))
    data = open(src, "rb").read()
    new, info = rewrite(data, page, drop, "--no-special" in sys.argv)
    open(dst, "wb").write(new)
    print("%s -> %s  %s" % (src, dst, " ".join("%s=%s" % kv for kv in info.items())))
