import struct, sys, gzip, hashlib

path = sys.argv[1]
d = open(path, 'rb').read()
print("size", len(d), "magic", d[:8])
print("first 96 bytes:")
for i in range(0, 96, 16):
    print(f"  {i:04x}  " + d[i:i + 16].hex(" "))
print("u32 @8..44:", [struct.unpack("<I", d[o:o + 4])[0] for o in range(8, 44, 4)])
print("u32 @2076..2112:", [struct.unpack("<I", d[o:o + 4])[0] for o in range(2076, 2112, 4)])
print("name@2080:", d[2080:2096])
print("cmdline@28:", d[28:28 + 200].split(b"\0")[0])
print("cmdline@48:", d[48:48 + 200].split(b"\0")[0])

# locate the gzip stream (the compressed UEFI FD) and the appended FDT
gi = d.find(b"\x1f\x8b\x08")
print("first gzip at", gi)
if gi >= 0:
    try:
        fd = gzip.decompress(d[gi:])
        print("decompressed FD:", len(fd), hex(len(fd)), "_FVH at", fd.find(b"_FVH"))
    except Exception as e:
        print("gzip decompress failed:", e)
for off in (0, 4096, 8192):
    pass
# FDT magic d00dfeed
fi = d.find(bytes.fromhex("d00dfeed"))
print("first FDT magic at", fi)
print("tail 8 bytes:", d[-8:].hex(" "))
