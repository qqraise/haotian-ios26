"""Validate the Mu-Silicium Android boot v4 image layout.

The generated image uses mkbootimg's v3/v4 header, not the legacy v0-v2 layout:
kernel_size@8, ramdisk_size@12, header_size@20, header_version@40, cmdline@44,
and the v4 signature-size field immediately before the 1584-byte header ends.
"""
import hashlib
import struct
import sys
import zlib

BOOT_IMAGE_HEADER_V3_PAGESIZE = 4096
BOOT_ARGS_SIZE = 1536


def align(value, page):
    return (value + page - 1) // page * page


def main(path):
    data = open(path, "rb").read()
    if data[:8] != b"ANDROID!":
        raise SystemExit("not an Android boot image")

    kernel_size, ramdisk_size, os_version, header_size = struct.unpack("<4I", data[8:24])
    header_version = struct.unpack("<I", data[40:44])[0]
    cmdline = data[44:44 + BOOT_ARGS_SIZE].split(b"\0")[0].decode("ascii", "replace")
    signature_size = (
        struct.unpack("<I", data[44 + BOOT_ARGS_SIZE:48 + BOOT_ARGS_SIZE])[0]
        if header_version >= 4 else 0
    )
    page = BOOT_IMAGE_HEADER_V3_PAGESIZE
    kernel_offset = align(header_size, page)
    ramdisk_offset = align(kernel_offset + kernel_size, page)
    ramdisk = data[ramdisk_offset:ramdisk_offset + ramdisk_size]

    print("size", len(data), "magic", data[:8])
    print("header_version", header_version, "page_size", page)
    print("kernel_size", kernel_size, "ramdisk_size", ramdisk_size)
    print("header_size", header_size, "os_version_raw", hex(os_version))
    print("cmdline", repr(cmdline), "v4_signature_size", hex(signature_size))
    print("kernel_offset", kernel_offset, "ramdisk_offset", ramdisk_offset)
    print("ramdisk", repr(ramdisk))

    kernel = data[kernel_offset:kernel_offset + kernel_size]
    if not kernel.startswith(b"\x1f\x8b\x08"):
        raise SystemExit("kernel payload does not start with the expected gzip stream")
    inflater = zlib.decompressobj(31)
    payload = inflater.decompress(kernel)
    payload += inflater.flush()
    dtb = inflater.unused_data
    if not dtb:
        raise SystemExit("no DTB found after the gzip stream")

    boot_shim = payload[:112]
    uefi_fd = payload[112:]
    print("gzip payload", len(kernel) - len(dtb), "bytes")
    print("decompressed payload", len(payload), hex(len(payload)))
    print("BootShim", len(boot_shim), "bytes", hashlib.sha256(boot_shim).hexdigest()[:16])
    print("UEFI FD", len(uefi_fd), hex(len(uefi_fd)), "sha256",
          hashlib.sha256(uefi_fd).hexdigest())
    print("UEFI FD _FVH at", uefi_fd.find(b"_FVH"))
    print("DTB", len(dtb), "bytes", "magic", dtb[:4].hex(), "sha256",
          hashlib.sha256(dtb).hexdigest()[:16])

    if ramdisk != b"dummy":
        raise SystemExit("unexpected ramdisk payload")
    if dtb[:4] != bytes.fromhex("d00dfeed"):
        raise SystemExit("unexpected DTB magic")
    if len(uefi_fd) != 0x300000:
        raise SystemExit("unexpected UEFI FD size")


if __name__ == "__main__":
    main(sys.argv[1])
