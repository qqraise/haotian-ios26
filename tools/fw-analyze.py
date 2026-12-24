#!/usr/bin/env python3
"""Parse a Xiaomi fastboot package's images/ directory.

Reports: partition table from rawprogram*.xml, DTBO entries + panel nodes,
Android boot image header. Read-only; prints JSON or a human summary.
"""
import sys, os, json, struct, glob
import xml.etree.ElementTree as ET

FDT_MAGIC = 0xd00dfeed
DTBO_MAGIC = 0xd7b7ab1e
ANDROID_MAGIC = b"ANDROID!"


def parse_rawprogram(path):
    root = ET.parse(path).getroot()

    def num(v):
        if v is None:
            return 0
        try:
            return int(v)
        except ValueError:
            return -1  # formulas like NUM_DISK_SECTORS-5.

    parts = []
    for p in root.iter("program"):
        parts.append({
            "label": p.get("label"),
            "file": p.get("filename"),
            "start": num(p.get("start_sector")),
            "sectors": num(p.get("num_partition_sectors")),
        })
    return parts


def fdt_walk(buf):
    """Return list of (path, props) for a DTB blob."""
    if len(buf) < 40 or struct.unpack(">I", buf[:4])[0] != FDT_MAGIC:
        return []
    total, off_struct, off_strings = struct.unpack(">III", buf[4:16])
    out, stack, path = [], [], ""
    pos = off_struct
    while pos < total:
        tok = struct.unpack(">I", buf[pos:pos + 4])[0]
        pos += 4
        if tok == 1:  # BEGIN_NODE
            end = buf.index(b"\0", pos)
            name = buf[pos:end].decode("ascii", "replace")
            pos = (end + 4) & ~3
            stack.append(name)
            path = "/" + "/".join([n for n in stack if n])
        elif tok == 2:  # END_NODE
            if stack:
                stack.pop()
            path = "/" + "/".join([n for n in stack if n])
        elif tok == 3:  # PROP
            plen, nameoff = struct.unpack(">II", buf[pos:pos + 8])
            pos += 8
            val = buf[pos:pos + plen]
            pos = (pos + plen + 3) & ~3
            end = buf.index(b"\0", off_strings + nameoff)
            name = buf[off_strings + nameoff:end].decode("ascii", "replace")
            out.append((path, name, val))
        elif tok == 9:  # END
            break
        elif tok == 4:  # NOP
            continue
        else:
            break
    return out


def props_to_dict(items):
    d = {}
    for path, name, val in items:
        d.setdefault(path, {})[name] = val
    return d


def hexdump_bytes(b, limit=64):
    return " ".join(f"{x:02x}" for x in b[:limit])


def parse_dtbo(path):
    data = open(path, "rb").read()
    endian = "<"
    magic = struct.unpack("<I", data[:4])[0]
    if magic != DTBO_MAGIC:
        magic = struct.unpack(">I", data[:4])[0]
        endian = ">"
    if magic != DTBO_MAGIC:
        return {"error": f"bad magic {magic:#x}"}
    hdr = struct.unpack(endian + "8I", data[:32])
    _, total, hsize, esize, ecount, eoff, page, ver = hdr
    entries = []
    for i in range(ecount):
        off = eoff + i * esize
        dsize, doff, did, rev = struct.unpack(endian + "4I", data[off:off + 16])
        custom = struct.unpack(endian + "4I", data[off + 16:off + 32])
        cand = []
        for base in (doff, page + doff):
            if struct.unpack(">I", data[base:base + 4])[0] == FDT_MAGIC:
                cand = data[base: base + dsize]
                break
        blob = cand
        props = props_to_dict(fdt_walk(blob))
        entries.append({
            "id": did, "rev": rev, "size": dsize,
            "custom": list(custom),
            "model": props.get("/", {}).get("model", b"").rstrip(b"\0").decode("ascii", "replace"),
            "compatible": [c.decode("ascii", "replace") for c in props.get("/", {}).get("compatible", b"").split(b"\0") if c],
            "nodes": sorted(props.keys()),
            "_props": props,
        })
    return {"header": {"total": total, "hsize": hsize, "esize": esize, "count": ecount,
                       "page": page, "version": ver, "endian": endian}, "entries": entries}


def parse_boot(path):
    data = open(path, "rb").read(4096)
    if data[:8] != ANDROID_MAGIC:
        return {"error": "not an Android boot image"}
    (ksize, rsize, osver, hsize, _, _, _, _, hver) = struct.unpack("<9I", data[8:44])
    info = {"header_version": hver, "kernel_size": ksize, "ramdisk_size": rsize,
            "header_size": hsize, "os_version_raw": osver}
    info["cmdline"] = data[44:44 + 512].split(b"\0")[0].decode("ascii", "replace")
    if hver >= 3:
        info["page_size"] = 4096
        try:
            info["cmdline"] = data[44:44 + 1536].split(b"\0")[0].decode("ascii", "replace")
        except Exception:
            pass
    else:
        info["page_size"] = struct.unpack("<I", data[36:40])[0]
    return info


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    img = os.path.join(root, "images") if os.path.isdir(os.path.join(root, "images")) else root
    report = {"dir": img}

    parts = []
    for f in sorted(glob.glob(os.path.join(img, "rawprogram*.xml"))):
        try:
            for p in parse_rawprogram(f):
                p["from"] = os.path.basename(f)
                parts.append(p)
        except Exception as e:
            report.setdefault("errors", []).append(f"{os.path.basename(f)}: {e}")
    report["partitions"] = parts

    dtbo = os.path.join(img, "dtbo.img")
    if os.path.exists(dtbo):
        d = parse_dtbo(dtbo)
        for e in d.get("entries", []):
            e.pop("_props", None)
        report["dtbo"] = d

    boot = os.path.join(img, "boot.img")
    if os.path.exists(boot):
        report["boot"] = parse_boot(boot)

    json.dump(report, open(os.path.join(root, "fw-report.json"), "w"), indent=1, default=str)
    print(json.dumps({k: (v if k != "partitions" else len(v)) for k, v in report.items()}, indent=1, default=str))


if __name__ == "__main__":
    main()
