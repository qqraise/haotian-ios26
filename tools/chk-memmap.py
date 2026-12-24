import re

PATH = "/home/tomid/udada/Platforms/Xiaomi/haotianPkg/Library/MemoryMapLib/MemoryMapLib.c"
s = open(PATH).read()
rows = re.findall(r'\{\"([^\"]*)\",\s*(0x[0-9A-Fa-f]+),\s*(0x[0-9A-Fa-f]+)', s)

bad = [(n, int(a, 16), int(l, 16)) for n, a, l in rows
       if int(a, 16) % 0x1000 or int(l, 16) % 0x1000]
print("total", len(rows), "unaligned", len(bad))
for n, a, l in bad:
    print("  BAD", n, hex(a), hex(l))

print()
for n, a, l in rows:
    if n in ("Log_Ring", "Log_Buffer", "DXE_Heap", "DXE_Heap_Tail", "Display_Reserved"):
        print("  %-18s 0x%08X + 0x%08X" % (n, int(a, 16), int(l, 16)))

# Log_Ring must not overlap any neighbour.
ring = [(int(a, 16), int(l, 16)) for n, a, l in rows if n == "Log_Ring"][0]
for n, a, l in rows:
    if n == "Log_Ring":
        continue
    a, l = int(a, 16), int(l, 16)
    if a < ring[0] + ring[1] and ring[0] < a + l:
        print("  OVERLAP with", n)
print("\noverlap check done")
