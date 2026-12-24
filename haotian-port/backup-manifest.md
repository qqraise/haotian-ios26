# haotian 原厂分区备份（B 槽）

2026-12-07 备份。设备 `ro.boot.slot_suffix=_b`，A 槽从未写过（全零），所以要还原的是这一套。

目录：`D:\haotian-backup\`

| 分区 | 字节 | MD5 |
|---|---:|---|
| `uefi_b.img` | 5,242,880 | `3b1c5981178026991bec6814f9cbb49b` |
| `boot_b.img` | 100,663,296 | `097a95513f0f7672b643014b513f6487` |
| `dtbo_b.img` | 25,165,824 | `138677339504766d15ac4b5174ae257c` |
| `imagefv_b.img` | 50,331,648 | `0634c225c508d8fc79ad5e3c18a2ce11` |
| `hyp_b.img` | 8,388,608 | `f7b0f9a265c62756b3b0e7cffe620df9` |
| `abl_b.img` | 8,388,608 | `0af41b5c596e171099e2ffa62f2a7de6` |
| `xbl_b.img` | 8,388,608 | `059b277a4d25a2896884c3c8f7afa392` |

合计 197 MiB。每个文件都由 `adb exec-out su -c 'dd if=/dev/block/by-name/<分区>'` 取出，
并与设备侧 `md5sum /dev/block/by-name/<分区>` **逐个比对一致**。

内容确认：

- `boot_b.img` 头是 `ANDROID!`（boot image v4），仍是原厂内核
- `uefi_b.img` 头是 `\x7fELF`，即小米原厂 UEFI
- `dtbo_b.img` 头是 `d7b7ab1e`（DTBO magic，小端 `0x1eb7b7ab`）

## 怎么还原

**首选：`fastboot`（BL 已解锁，`verifiedbootstate=orange`）**

```bash
fastboot flash uefi_b    uefi_b.img
fastboot flash boot_b    boot_b.img
fastboot flash dtbo_b    dtbo_b.img
fastboot flash imagefv_b imagefv_b.img
fastboot flash hyp_b     hyp_b.img
fastboot flash abl_b     abl_b.img      # 危险：只在 abl 被改坏、且 fastboot 还能进时做
fastboot flash xbl_b     xbl_b.img      # 更危险：xbl 坏了就只能 EDL
fastboot reboot
```

只改 UEFI 而不动内核时，最小还原集是 `uefi_b` + `imagefv_b` 两个。

**兜底：EDL（9008）**。`abl`/`xbl` 一旦写坏，fastboot 就进不去了，只能靠 9008 + 官方 firehose
（`prog_firehose_ddr.elf` + `rawprogram*.xml`）重刷。本目录不含 firehose 程序，需要时从
`D:\ndm下载\fw\haotian_images_OS4.0.4.0.XOBCNXM_17.0\images\` 取（`rawprogram0..5.xml` 齐全）。

**在设备上用 root 直接写回**（速度最快，但要确认分区没在用时）：

```bash
adb push boot_b.img /data/local/tmp/
adb shell su -c 'dd if=/data/local/tmp/boot_b.img of=/dev/block/by-name/boot_b bs=1M'
adb shell su -c 'sync'
```

## 一条要记住的规矩

试 UEFI 阶段**只用 `fastboot boot Mu-haotian.img`**（RAM 启动，不落盘），确认能进 BDS 之后再考虑
`fastboot flash uefi_b`。前者的失败代价是重启，后者是掏 EDL。
