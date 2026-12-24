#!/usr/bin/env python3
"""Find what a Mach-O does around a symbol: stubs, calls and the code that tests the result.

usage: mo-find.py FILE --calls SYM [--context N]
       mo-find.py FILE --string TEXT
"""
import sys
import struct
import capstone


def parse(d):
    magic = struct.unpack_from("<I", d, 0)[0]
    if magic != 0xFEEDFACF:
        raise SystemExit("not a 64-bit Mach-O")
    ncmds = struct.unpack_from("<I", d, 16)[0]
    off = 32
    lcs = []
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", d, off)
        lcs.append((cmd, off, size))
        off += size
    return lcs


def sections(d, lcs):
    out = {}
    for cmd, off, size in lcs:
        if cmd == 0x19:                                  # LC_SEGMENT_64
            segname = d[off + 8:off + 24].rstrip(b"\0").decode()
            vmaddr = struct.unpack_from("<Q", d, off + 24)[0]
            nsects = struct.unpack_from("<I", d, off + 64)[0]
            so = off + 72
            for _ in range(nsects):
                sect = d[so:so + 16].rstrip(b"\0").decode()
                addr, sz, foff = struct.unpack_from("<QQI", d, so + 32)
                out[segname + "," + sect] = (addr, sz, foff, vmaddr)
                so += 80
    return out


def symbols(d, lcs):
    symtab = dysym = None
    for cmd, off, size in lcs:
        if cmd == 0x2:
            symtab = struct.unpack_from("<IIII", d, off + 8)
        elif cmd == 0xB:
            dysym = struct.unpack_from("<18I", d, off + 8)
    symoff, nsyms, stroff, strsize = symtab
    names = {}
    for i in range(nsyms):
        strx, typ, sect, desc, val = struct.unpack_from("<IBBHQ", d, symoff + 16 * i)
        end = d.index(b"\0", stroff + strx)
        names[i] = (d[stroff + strx:end].decode("latin-1"), val)
    return names, (dysym, symoff, nsyms)


def stubs(d, secs, names, syminfo):
    dysym, symoff, nsyms = syminfo
    indirectoff, nindirect = dysym[12], dysym[13]
    if "__TEXT,__auth_stubs" in secs:
        addr, size, foff, base = secs["__TEXT,__auth_stubs"]
        entsize = 16
    elif "__TEXT,__stubs" in secs:
        addr, size, foff, base = secs["__TEXT,__stubs"]
        entsize = 12
    else:
        return {}
    stubs_map = {}
    for i in range(nindirect):
        idx = struct.unpack_from("<I", d, indirectoff + 4 * i)[0]
        if idx & 0x80000000 or idx >= nsyms:
            continue
        nm = names.get(idx, ("?", 0))[0]
        stubs_map[addr + i * entsize] = nm
    return stubs_map


def main(argv):
    path = argv[1]
    d = open(path, "rb").read()
    lcs = parse(d)
    secs = sections(d, lcs)
    names, syminfo = symbols(d, lcs)
    stubs_map = stubs(d, secs, names, syminfo)
    text_addr, text_size, text_off, base = secs["__TEXT,__text"]
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
    md.detail = True
    code = d[text_off:text_off + text_size]

    if "--string" in argv:
        needle = argv[argv.index("--string") + 1].encode()
        # find in __cstring and report the vmaddr
        for k, (addr, size, foff, b) in secs.items():
            if "__cstring" not in k:
                continue
            blob = d[foff:foff + size]
            i = blob.find(needle)
            while i >= 0:
                print("%s: %r at 0x%x" % (k, needle.decode(), addr + i))
                i = blob.find(needle, i + 1)
        return 0

    want = argv[argv.index("--calls") + 1]
    ctx = int(argv[argv.index("--context") + 1]) if "--context" in argv else 8
    hits = []
    prev = []
    for ins in md.disasm(code, text_addr):
        if ins.mnemonic == "bl":
            target = ins.operands[0].imm if ins.operands else 0
            nm = stubs_map.get(target)
            if nm and want in nm:
                hits.append((ins.address, nm, list(prev)))
        prev.append(ins)
        if len(prev) > ctx:
            prev.pop(0)
    print("%s: %d call sites" % (want, len(hits)))
    for addr, nm, window in hits:
        print("--- 0x%x -> %s" % (addr, nm))
        for ins in window:
            print("    0x%x  %-8s %s" % (ins.address, ins.mnemonic, ins.op_str))
        print("    >>> call %s" % nm)
        # the few instructions after the call decide what happens to the result
        after = []
        for ins in md.disasm(code[addr - text_addr + 4:], addr + 4):
            after.append(ins)
            if len(after) >= ctx:
                break
        for ins in after:
            print("    0x%x  %-8s %s" % (ins.address, ins.mnemonic, ins.op_str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
