#!/usr/bin/env python3
"""Generate haotian's MemoryMapLib.c from haotian.dtb + dada's MemoryMapLib.c.

Rules
  DDR (0x80000000 <= addr < 0xC0000000)
    - every fixed, no-map / reg-bearing reserved-memory node of haotian.dtb becomes a Reserv entry
    - dada's UEFI-internal windows (FD_Reserved .. UEFI_RESV) are carried over verbatim:
      haotian's stock uefi.elf is linked at 0xA7000000, so the same 16 MiB window applies
    - dada's Kernel / DXE_Heap / XBL_Ramdump / DBI_Dump / Display_Reserved are carried over
    - a dada entry that overlaps a haotian carve-out is dropped (the carve-out already covers it)
  SoC (addr < 0x80000000 or >= 0xC0000000)
    - every dada entry is carried over unchanged (same SoC, same register windows)

Overlapping or touching regions are merged, so the emitted table is a flat, non-overlapping map.
"""
import importlib.util
import io
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DTS = os.path.join(ROOT, "haotian.dtb")
DADA = os.path.join(ROOT, "haotian-port", "_dada-MemoryMapLib.c")
OUT_C = os.path.join(ROOT, "haotian-port", "MemoryMapLib.c")
OUT_MD = os.path.join(ROOT, "haotian-port", "uefi-memory-map.md")

DDR_LO, DDR_HI = 0x80000000, 0xC0000000

# Device-tree node names that must be renamed to the UEFI-side name Mu-Silicium looks for.
#
# FrameBufferSerialPortLib (the DEBUG-build screen logger) resolves the framebuffer with
#   LocateMemoryRegionByName ("Display Reserved", ...)
#   LocateMemoryRegionByName ("Display_Reserved", ...)
# and LocateMemoryRegionByName compares with AsciiStriCmp -- case sensitive, no fuzzy match.
# haotian's DT calls the node "splash_region" (label cont_splash_region), so keeping the DT name
# made GetFrameBufferMemory() return EFI_NOT_FOUND and SerialPortWrite() silently return 0:
# the first on-device boot was black with no visible log even in a DEBUG build.
#
# Address/length are identical to dada's Display_Reserved (0xFC800000 + 0x2B00000), only the name
# differed.  Keep this alias in sync with FrameBufferSerialPortLib.c:GetFrameBufferMemory.
DT_NAME_OVERRIDE = {
    "splash_region": "Display_Reserved",
}

# dada entries that must not be carried over, with the reason kept for the report.
EXCLUDE = {
    "Display_Demura":
        "dada 在 0xA3500000 固定留 43 MiB 给面板 demura 标定数据；haotian 的 0xA3500000 是 ramoops，"
        "demura_region_0/1 的 reg 全零（运行期分配）。照搬会白占 40 MiB，先去掉——"
        "bring-up 时把 0xA3500000 附近两个 4 KiB 页 dump 出来，若确有结构化的标定数据再加回。",
}

spec = importlib.util.spec_from_file_location("fwa", os.path.join(HERE, "fw-analyze.py"))
fwa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fwa)

ENTRY_RE = re.compile(
    r'\{"(?P<name>[^"]+)",\s*(?P<addr>0x[0-9A-Fa-f]+),\s*(?P<size>0x[0-9A-Fa-f]+),\s*'
    r'(?P<hob>\w+),\s*(?P<restype>\w+),\s*(?P<attr>\w+),\s*(?P<memtype>\w+),\s*(?P<armattr>\w+)\}'
)


def dada_entries():
    text = io.open(DADA, encoding="utf-8").read()
    out = []
    for m in ENTRY_RE.finditer(text):
        out.append({
            "name": m.group("name"),
            "addr": int(m.group("addr"), 16),
            "size": int(m.group("size"), 16),
            "hob": m.group("hob"),
            "restype": m.group("restype"),
            "attr": m.group("attr"),
            "memtype": m.group("memtype"),
            "armattr": m.group("armattr"),
            "src": "dada",
        })
    if not out:
        sys.exit("no entries parsed from " + DADA)
    return out


def dt_carveouts():
    data = open(DTS, "rb").read()
    props = {}
    for path, name, val in fwa.fdt_walk(data):
        props.setdefault(path, {})[name] = val

    out = []
    for path, p in props.items():
        if not path.startswith("/reserved-memory/"):
            continue
        reg = p.get("reg")
        if not reg or len(reg) % 16:
            continue
        for i in range(0, len(reg), 16):
            addr, size = struct.unpack(">QQ", reg[i:i + 16])
            if not size:
                continue          # demura_region_0/1: reg = <0 0 0 0>, filled at runtime
            node = path.rsplit("/", 1)[-1]
            no_map = "no-map" in p
            out.append({
                "name": DT_NAME_OVERRIDE.get(node.split("@")[0], node.split("@")[0][:22]),
                "addr": addr,
                "size": size,
                "hob": "AddMem",
                "restype": "MEM_RES",
                "attr": "UNCACHEABLE" if no_map else "SYS_MEM_CAP",
                "memtype": "Reserv",
                "armattr": "UNCACHED_UNBUFFERED_XN" if no_map else "WRITE_BACK_XN",
                "src": "dtb",
            })
    return out


def overlap(a, b):
    return a["addr"] < b["addr"] + b["size"] and b["addr"] < a["addr"] + a["size"]


def subtract(entry, carveouts):
    """entry minus every carve-out it overlaps: the fragments that remain."""
    lo, hi = entry["addr"], entry["addr"] + entry["size"]
    cuts = sorted((c["addr"], c["addr"] + c["size"]) for c in carveouts if overlap(entry, c))
    pieces, cur = [], lo
    for c_lo, c_hi in cuts:
        if c_lo > cur:
            pieces.append((cur, min(c_lo, hi)))
        cur = max(cur, c_hi)
        if cur >= hi:
            break
    if cur < hi:
        pieces.append((cur, hi))
    return [(a, b - a) for a, b in pieces if b - a >= 0x1000]


def main():
    dada = dada_entries()
    dt = dt_carveouts()

    uefi_prefixes = ("FD_Reserved", "UEFI_FD", "UEFI_FD_Reserved", "Info_Blk", "MMU_PageTables",
                     "Log_Buffer", "UEFI_Stack", "SEC_Heap", "Sched_Heap", "FV_Region", "UEFI_RESV")

    kept, splits, absorbed, excluded = [], [], [], []
    for e in dada:
        if e["name"] in uefi_prefixes:
            kept.append(e)
            continue
        if e["name"] in EXCLUDE:
            excluded.append(e)
            continue
        pieces = subtract(e, dt)
        if not pieces:
            absorbed.append(e)
            continue
        if len(pieces) > 1 or pieces[0][1] != e["size"] or pieces[0][0] != e["addr"]:
            splits.append((e, pieces))
        for i, (addr, size) in enumerate(pieces):
            f = dict(e)
            f["addr"], f["size"] = addr, size
            if len(pieces) > 1:
                # The first fragment keeps the original name: consumers look regions up BY NAME
                # (LocateMemoryRegionByName -> AsciiStriCmp, case sensitive, no fuzzy match).
                # Sec.c:InitializeMemory() asks for "DXE Heap" / "DXE_Heap" and bails out with
                # EFI_NOT_FOUND when it is absent, which halts the whole firmware right after the
                # banner -- that is what "failed to locate DXE Heap Memory Region!" on screen was.
                # Suffixing every fragment (_0 / _1) silently broke that lookup.
                f["name"] = e["name"] if i == 0 else "%s_Tail" % e["name"]
            kept.append(f)

    entries = kept + dt
    entries.sort(key=lambda e: (e["addr"], -e["size"]))

    # drop entries fully covered by an earlier one, merge exact duplicates
    merged, merges = [], []
    for e in entries:
        last = merged[-1] if merged else None
        if last and overlap(last, e):
            last_hi = last["addr"] + last["size"]
            if e["addr"] + e["size"] <= last_hi:
                merges.append((last["name"], e["name"], last["size"], last["size"]))
                continue
            if last["memtype"] == e["memtype"] and last["restype"] == e["restype"]:
                merges.append((last["name"], e["name"], last["size"], e["addr"] + e["size"] - last["addr"]))
                last["size"] = e["addr"] + e["size"] - last["addr"]
                continue
        merged.append(dict(e))

    ddr = [e for e in merged if DDR_LO <= e["addr"] < DDR_HI]
    other = [e for e in merged if not (DDR_LO <= e["addr"] < DDR_HI)]

    # Page-align every region.  ArmMmuLib refuses anything else outright:
    #   ArmMmuLibCore.c:518  if (((RegionStart | RegionLength) & EFI_PAGE_MASK) != 0) return EFI_INVALID_PARAMETER;
    # which made MemoryPeim() fail on haotian's dump_display_region (0x81CF4000 + 0x800, a 2 KiB
    # xiaomi,dump_display no-map node taken verbatim from the device tree) and left the firmware
    # dead right after SEC with "failed to configure MMU! Status=Invalid parameter".
    # Growing a region is only safe when the slack behind it is unclaimed, so verify before
    # widening and fail loudly otherwise instead of silently overlapping a neighbour.
    aligned, grown = [], []
    occupied = sorted((e["addr"], e["addr"] + e["size"], e["name"]) for e in ddr + other)
    for e in ddr + other:
        f = dict(e)
        lo = f["addr"] & ~0xFFF
        hi = (f["addr"] + f["size"] + 0xFFF) & ~0xFFF
        if (lo, hi) != (f["addr"], f["addr"] + f["size"]):
            for o_lo, o_hi, o_name in occupied:
                if o_name == f["name"]:
                    continue
                if lo < o_hi and o_lo < hi and not (o_lo >= f["addr"] + f["size"] or o_hi <= f["addr"]):
                    sys.exit("cannot page-align %s (0x%X + 0x%X): would overlap %s (0x%X + 0x%X)"
                             % (f["name"], f["addr"], f["size"], o_name, o_lo, o_hi - o_lo))
            grown.append((f["name"], f["addr"], f["size"], lo, hi - lo))
            f["addr"], f["size"] = lo, hi - lo
        aligned.append(f)
    if grown:
        for name, addr, size, new_addr, new_size in grown:
            print("  page-aligned %-24s 0x%08X + 0x%08X -> 0x%08X + 0x%08X"
                  % (name, addr, size, new_addr, new_size))
    merged = aligned
    ddr = [e for e in merged if DDR_LO <= e["addr"] < DDR_HI]
    other = [e for e in merged if not (DDR_LO <= e["addr"] < DDR_HI)]

    # Log ring for DualSerialPortLib / UsbCdcAcmDxe.  It is injected rather than derived from
    # the device tree because nothing in the DT reserves it -- it is ours.
    #
    # The address has to be a fixed physical one: the library that fills the ring is linked into
    # every module (so a library global would exist once per module and the driver would drain a
    # buffer nobody wrote to), and it runs from SEC where AllocatePool has no heap to draw on.
    # On this platform asking SEC for a 256 KiB pool allocation surfaced as an assert inside
    # CpuExceptionHandlerLib, which calls SerialPortInitialize() at SecPeiCpuException.c:78.
    #
    # Placed in the unclaimed gap between ramoops-region (ends 0xA3900000) and FD_Reserved
    # (0xA7000000), which is already inside the window UEFI owns.  The overlap check below makes
    # this fail loudly rather than silently steal a neighbour's memory if the DT ever changes.
    LOG_RING = {
        "name": "Log_Ring",
        "addr": 0xA3900000,
        "size": 0x00040000,
        "hob": "AddMem",
        "restype": "SYS_MEM",
        "attr": "SYS_MEM_CAP",
        "memtype": "BsData",
        "armattr": "WRITE_BACK_XN",
        "src": "injected",
    }
    for e in ddr + other:
        lo, hi = e["addr"], e["addr"] + e["size"]
        if lo < LOG_RING["addr"] + LOG_RING["size"] and LOG_RING["addr"] < hi:
            sys.exit("Log_Ring (0x%X + 0x%X) overlaps %s (0x%X + 0x%X)"
                     % (LOG_RING["addr"], LOG_RING["size"], e["name"], lo, hi - lo))
    other.append(LOG_RING)

    # XNU payload window for the K90-style boot chain (uefi/mu-silicium.patch):
    # BootShim copies the XNUP container appended after the UEFI FD to 0xF0000000 and
    # XnuLoaderMain starts loader.efi from there.  Injected rather than DT-derived for the
    # same reason as Log_Ring: nothing in the DT reserves it -- the reservation exists so PEI
    # keeps DXE from allocating over the shim's copy.  The window must end exactly where the
    # DTB's trust_ui_vm_region static reservation begins (the annibale contract, which
    # haotian's DTB satisfies: trust_ui_vm_region@f3800000).  The last 1 MiB stays reserved
    # for the loader's panic log, hence PAYLOAD_CAP = 0x03700000 in common/devices/haotian.conf;
    # MemoryMapLib, the packer, the boot shim and the loader profile must carry the same numbers.
    XNU_PAYLOAD = {
        "name": "XNU_Payload",
        "addr": 0xF0000000,
        "size": 0x03800000,
        "hob": "AddMem",
        "restype": "SYS_MEM",
        "attr": "SYS_MEM_CAP",
        "memtype": "Reserv",
        "armattr": "WRITE_BACK_XN",
        "src": "injected",
    }
    for e in ddr + other:
        lo, hi = e["addr"], e["addr"] + e["size"]
        if lo < XNU_PAYLOAD["addr"] + XNU_PAYLOAD["size"] and XNU_PAYLOAD["addr"] < hi:
            sys.exit("XNU_Payload (0x%X + 0x%X) overlaps %s (0x%X + 0x%X)"
                     % (XNU_PAYLOAD["addr"], XNU_PAYLOAD["size"], e["name"], lo, hi - lo))
    trust = [e for e in ddr + other if e["name"] == "trust_ui_vm_region"]
    if trust and trust[0]["addr"] != XNU_PAYLOAD["addr"] + XNU_PAYLOAD["size"]:
        sys.exit("XNU_Payload end 0x%X != trust_ui_vm_region start 0x%X"
                 % (XNU_PAYLOAD["addr"] + XNU_PAYLOAD["size"], trust[0]["addr"]))
    other.append(XNU_PAYLOAD)
    other.sort(key=lambda e: e["addr"])

    lines = []
    w = lines.append
    w("/* SPDX-License-Identifier: BSD-2-Clause-Patent */")
    w("/*")
    w(" * haotian (Xiaomi 15 Pro, SM8750) memory map.")
    w(" *")
    w(" * Derived from the phone's own device tree (reserved-memory, no-map carve-outs) with the")
    w(" * UEFI-internal windows taken from uefi-dada.  haotian's stock uefi.elf is linked at")
    w(" * 0xA7000000 and is 0x2B3000 bytes, so the FD window below is the same one dada uses.")
    w(" *")
    w(" * Generated by tools/gen-memmap.py - edits belong in the generator, not here.")
    w(" */")
    w("#include <Library/MemoryMapLib.h>")
    w("")
    w("STATIC")
    w("EFI_MEMORY_REGION_DESCRIPTOR")
    w("gMemoryDescriptor[] = {")
    w("  // Name, Address, Length, HobOption, ResourceType, ResourceAttribute, MemoryType, ArmAttribute")
    w("")
    w("  // DDR Regions")
    for e in ddr:
        w('  {"%s", 0x%08X, 0x%08X, %s, %s, %s, %s, %s},'
          % (e["name"], e["addr"], e["size"], e["hob"], e["restype"], e["attr"], e["memtype"], e["armattr"]))
    w("")
    w("  // Other Memory Regions")
    for e in other:
        w('  {"%s", 0x%08X, 0x%08X, %s, %s, %s, %s, %s},'
          % (e["name"], e["addr"], e["size"], e["hob"], e["restype"], e["attr"], e["memtype"], e["armattr"]))
    w("};")
    w("")
    w("VOID")
    w("GetMemoryMap (")
    w("  OUT EFI_MEMORY_REGION_DESCRIPTOR **MemoryDescriptor,")
    w("  OUT UINT8                         *MemoryDescriptorCount")
    w("  )")
    w("{")
    w("  // Pass Data")
    w("  *MemoryDescriptor      = gMemoryDescriptor;")
    w("  *MemoryDescriptorCount = ARRAY_SIZE (gMemoryDescriptor);")
    w("}")
    io.open(OUT_C, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")

    # ---- markdown report ----
    md = []
    m = md.append
    m("# haotian 的 UEFI 内存图（对照 dada）")
    m("")
    m("由 `tools/gen-memmap.py` 生成，输入是 `haotian.dtb` 的 `reserved-memory` 与本机 `uefi.elf` 的链接地址。")
    m("")
    m("## 一、结论先说")
    m("")
    m("`FD_BASE=0xA7100000` / `FD_SIZE=0x300000` **在 haotian 上成立**：官方 `uefi.elf` 是 aarch64 ELF，")
    m("唯一 PT_LOAD 的 `p_paddr = 0xA7000000`、`p_filesz = 0x2B3000`，正好落在 dada 的")
    m("`FD_Reserved(0xA7000000,1MiB) + UEFI_FD(0xA7100000,3MiB)` 这个 4 MiB 窗口里。")
    m("也就是说 BootShim 放在 0xA7000000、FD 从 0xA7100000 开始这套布局，haotian 照抄即可。")
    m("")
    m("## 二、逐条差异")
    m("")
    m("| 项目 | dada | haotian | 处理 |")
    m("|---|---|---|---|")
    m("| FD 窗口 | 0xA7000000 + 4 MiB | 官方 UEFI 0xA7000000 + 0x2B3000 | 不变 |")
    m("| splash / 显示保留 | `Display_Reserved` 0xFC800000 + 0x2B00000 | `splash_region` 0xFC800000 + 0x2B00000 | 地址长度不变；**名字必须改成 `Display_Reserved`**，否则 FrameBufferSerialPortLib 找不到（`AsciiStriCmp` 区分大小写）→ 黑屏无日志 |")
    m("| Display_Demura | 0xA3500000 + 0x2C80000 固定 | `demura_region_0/1` 的 `reg` 为全零 | **删除**；haotian 的 demura 是运行期动态分配 |")
    m("| ramoops | 无 | 0xA3500000 + 4 MiB | **新增**（正好占用 dada demura 的起始处） |")
    m("| Gunyah hyp | 未保留 | `gunyah_hyp_region@80000000` 18 MiB | **新增**，见 `el2-gunyah-strategy.md` |")
    m("| PvmFw | 0x824A0000 + 1 MiB | `pvm_fw_region@824a0000` 1 MiB | 一致 |")
    m("| AOP | 0x81C00000 + 0xA0000 | AOP 三段 + `aop_tme_uefi_merged` 到 0x81CF4000 | 按 DT 展开，范围变长 |")
    m("| UEFI_Log | 0x81CE4000 + 64 KiB | 该地址在 `aop_tme_uefi_merged` 内部 | **删除**，否则与 AOP 固件区重叠 |")
    m("| PIL 保留 | 0x89E00000 起 407 MiB 一整块 | 5G/计算/相机/视频/音频各自独立 | 按 DT 拆成独立条目，更准 |")
    m("| GIC / Timer / UART / QUP / UFS / USB | 见下方 IO 段 | 同 SoC，地址一致 | 不变 |")
    m("")
    if excluded:
        m("### 有意排除的 dada 条目")
        m("")
        for e in excluded:
            m("- `%s` @ 0x%08X + 0x%X：%s" % (e["name"], e["addr"], e["size"], EXCLUDE[e["name"]]))
        m("")
    if absorbed:
        m("### 被 haotian carve-out 完全覆盖而取消的 dada 条目")
        m("")
        for e in absorbed:
            m("- `%s` @ 0x%08X + 0x%X（DT 里已有同名/同址的保留区，重复登记会冲突）" % (e["name"], e["addr"], e["size"]))
        m("")
    if splits:
        m("### 被 carve-out 切开的大块")
        m("")
        for e, pieces in splits:
            m("- `%s` @ 0x%08X + 0x%X 切成 %d 段：%s" % (
                e["name"], e["addr"], e["size"], len(pieces),
                "、".join("0x%08X+0x%X" % p for p in pieces)))
        m("")
    if merges:
        m("### 合并 / 去重的条目")
        m("")
        for name, other_name, before, after in merges:
            m("- `%s` 覆盖了 `%s`" % (name, other_name))
        m("")
    m("## 三、haotian 的 DDR 区（生成结果）")
    m("")
    m("| 地址 | 大小 | 名称 | 处置 |")
    m("|---|---|---|---|")
    for e in ddr:
        m("| 0x%08X | %8.1f MiB | `%s` | %s |" % (e["addr"], e["size"] / 1048576, e["name"], e["memtype"]))
    m("")
    m("## 四、SoC 寄存器区（沿用 dada）")
    m("")
    m("| 地址 | 大小 | 名称 |")
    m("|---|---|---|")
    for e in other:
        m("| 0x%08X | %7.2f MiB | `%s` |" % (e["addr"], e["size"] / 1048576, e["name"]))
    m("")
    m("## 五、落地方式")
    m("")
    m("1. `mkdir -p Platforms/Xiaomi/haotianPkg/Library/MemoryMapLib`")
    m("2. 把 `MemoryMapLib.c` 放进去，`.inf` 照抄 dada 的（只改 `MODULE_NAME`）")
    m("3. `haotian.dsc` 的 `[LibraryClasses]` 里 `MemoryMapLib|haotianPkg/Library/MemoryMapLib/MemoryMapLib.inf`")
    m("4. 第一版先只改内存图，其它（GOP/UFS/按键）全部沿用 dada 的二进制驱动，确认能进 BDS 再逐个替换")
    io.open(OUT_MD, "w", encoding="utf-8", newline="\n").write("\n".join(md) + "\n")

    print("wrote %s (%d DDR, %d SoC)" % (OUT_C, len(ddr), len(other)))
    print("wrote %s" % OUT_MD)
    if absorbed:
        print("absorbed by DT carve-outs:", ", ".join(e["name"] for e in absorbed))
    for e, pieces in splits:
        print("split %s into %d pieces" % (e["name"], len(pieces)))
    for name, other_name, before, after in merges:
        print("merged %s <- %s: 0x%X -> 0x%X" % (name, other_name, before, after))


if __name__ == "__main__":
    main()
