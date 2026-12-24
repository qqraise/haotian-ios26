#!/usr/bin/env python3
"""Make a Mach-O's entry point return 0 at once, then re-sign it for 16 KB pages.

launchd_cache_loader verifies /System/Library/xpc/launchd.plist against its .sig through
Security.framework and aborts (pid 24 exits -> panic) when that check says "unsigned".  This
replaces the first two instructions of the entry point with `mov w0,#0; ret`, so the boot task
becomes a no-op that exits cleanly, and re-signs the result (adhsign) so the kernel still lets
it exec on a 16 KB page.

usage: asm-ret0.py IN OUT [--page 16384]
"""
import struct
import sys

import adhsign

RET0 = bytes.fromhex("00008052" "c0035fd6")     # movz w0,#0 ; ret


def entry_offset(d):
    ncmds = struct.unpack_from("<I", d, 16)[0]
    off = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", d, off)
        if cmd == 0x80000028:                    # LC_MAIN
            entryoff, stacksize = struct.unpack_from("<QQ", d, off + 8)
            return entryoff
        off += size
    raise SystemExit("no LC_MAIN (this binary uses LC_UNIXTHREAD)")


def main(argv):
    src, dst = argv[1], argv[2]
    page = int(argv[argv.index("--page") + 1]) if "--page" in argv else 16384
    d = bytearray(open(src, "rb").read())
    ep = entry_offset(d)
    print("%s: entry offset 0x%x, first bytes %s" % (src, ep, bytes(d[ep:ep + 8]).hex()))
    d[ep:ep + 8] = RET0
    out, info = adhsign.rewrite(bytes(d), page)
    open(dst, "wb").write(out)
    print("%s -> %s (%d bytes) %s" % (src, dst, len(out),
                                      " ".join("%s=%s" % kv for kv in info.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
