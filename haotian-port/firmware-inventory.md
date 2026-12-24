# haotian 官方固件包清点

来源：`D:\ndm下载\haotian_images_OS4.0.4.0.XOBCNXM_20261112.0000.00_17.0_cn_24c87bcf80.tgz`
大小 12,472,747,487 B，111 个条目，与设备上的 `OS4.0.4.0.XOBCNXM` 同版。

已解到 `D:\ndm下载\fw\haotian_images_OS4.0.4.0.XOBCNXM_17.0\`（270 MB）。跳过的大件：
`super.img` 11.0 GB、`userdata.img` 2.9 GB、`NON-HLOS.bin` 195 MB、`MODEM-FW.bin` 137 MB、
`dspso.bin` 67 MB、`vm-persist.img` 102 MB、`persist.img` 33 MB、`recovery.img` 105 MB。
需要 modem/音频那一步再从同一个包补解即可。

## 1. 分区表（146 个有尺寸的 program，按 LUN 分组）

`rawprogramN.xml` 的 N 就是物理分区号，和设备上的 `by-name` 对得上：

- **LUN0 `/dev/sda`**：`super`（11.0 GiB）、`vm-bootsys_a/b`、`vm-persist`、`metadata`、`rawdump`、`blackbox`、`oops`、`rescue`
- **LUN1**：`xbl_a`、`xbl_config_a`、`multiimgoem_a`
- **LUN2**：`xbl_b`
- **LUN3**：`ddr`
- **LUN4 `/dev/sdd`（1.93 GiB，boot 盘）**：`uefi_a/b`、`boot_a/b`、`dtbo_a/b`、`imagefv_a/b`、`hyp_a/b`、`abl_a/b`、`tz`、`aop`、`devcfg`、`pvmfw`、`init_boot`、`vendor_boot`

设备上的实际容量（`blockdev --getsize64`，读的是 B 槽）：

| 分区 | 设备节点 | 容量 | 包内镜像 |
|---|---|---|---|
| `uefi_b` | sdd36 | 5 MiB | `uefi.elf` 2.8 MiB |
| `imagefv_b` | sdd55 | 48 MiB | `imagefv.elf` 6.0 MiB |
| `boot_b` | sdd49 | 96 MiB | `boot.img` 96 MiB |
| `dtbo_b` | sdd53 | 24 MiB | `dtbo.img` 18 MiB |
| `hyp_b` | sdd41 | 8 MiB | `hypvmperformance.mbn` 1.6 MB |
| `pvmfw_b` | sdd65 | 1 MiB | `pvmfw.img` 1 MiB |
| `vm-bootsys_b` | sda31 | 20 MiB | `vm-bootsys.img` 19 MB |
| `super` | sda33 | 11.0 GiB | `super.img`（sparse） |

`rawprogram*.xml` 里的 `num_partition_sectors` 是**镜像长度**，不是分区长度，拿它算分区大小会偏小。

## 2. 一个必须先记住的事实：设备在 B 槽

`ro.boot.slot_suffix=_b`。所以：

- `boot_a`、`uefi_a`、`imagefv_a` 全是零（首块 md5 = `620f0b67…`，即 4096 个 0），A 槽从没写过。
- 任何"先备份 A 槽当保险"的想法都不成立；要备份就备 `_b`。
- 写镜像时要么显式写 `_b`，要么 `fastboot boot`（RAM 启动、不落盘），要么先 `--set-active`。

`boot_b` 首块是 `ANDROID!` v4，且 `kernel_size` 与包内 `boot.img` 完全一致（0x02328A00 = 36,866,560），
说明设备仍在跑这套 stock 镜像，没有被动过。

## 3. 官方 UEFI 的加载地址（这条最有价值）

`uefi.elf` 是 aarch64 ELF，只有一个 PT_LOAD：

```
entry = 0xA7000000   p_paddr = 0xA7000000   filesz = 0x2B3000   align = 0x1000
```

即 **haotian 的 UEFI 窗口是 `0xA7000000` 起、4 MiB 到 `0xA7400000`**，和 K90 的
`FD_BASE=0xA7100000` / `FD_SIZE=0x300000` 落在同一个窗口里（K90 的 shim 占前 1 MiB，FD 从 1 MiB 处开始）。

结论：走 BootShim + `boot.img` 这条路时，`FD_BASE=0xA7100000` 是**有据可依的**，已写进 `haotian.conf`。
如果以后改成让 ABL 直接加载 `uefi_b`，那 FD 要按 `0xA7000000` 链接——两条路的链接地址不同，不能混用。

## 4. 打包口径（boot / vendor_boot 都是 v4）

| | boot.img | vendor_boot.img |
|---|---|---|
| magic | `ANDROID!` | `VNDRBOOT` |
| header_version | 4 | 4 |
| page_size | 4096 | 4096 |
| header_size | 1584 | — |
| kernel | 36,866,560 B | — |
| ramdisk | 0 | 37,357,344 B |

`boot.img` 的 cmdline 是空的：v4 把 cmdline 放在 vendor_boot 的 bootconfig 里。vendor_boot 的
cmdline 只有 `video=vfb:640x400… erofs.reserved_pages=64 swinfo.fingerprint=… bootconfig`，
**没有 `kvm-arm.mode=protected`** —— 那条是 ABL 侧追加或落在 bootconfig 段里的，不是 vendor_boot 头。

`mkxnuimg.py` 产出的 `boot-ios.img` 只要满足 v4 + 4096 页 + 96 MiB 以内，就能被这套 ABL 接受。

## 5. Gunyah / pKVM 的实物证据

包里有四件套，全部落在 ABL 控制的区域：

- `hypvmperformance.mbn` → `hyp_a/b`（8 MiB 分区）
- `pvmfw.img` → `pvmfw_a/b`（1 MiB）
- `vm-bootsys.img` → `vm-bootsys_a/b`（20 MiB，在 LUN0 上）
- `hypvm.mbn`、`sdi.mbn`、`dcd.mbn`（soccp 调试链）

也就是说这套 hypervisor 栈是**随 boot 链一起装进 EL2 的，不是 Android 起来之后再启的**（bootloader
自己压缩过，具体是 XBL 还是 ABL 拉起的没法从静态字符串确认，但火控顺序只有这一种解释）。
这坐实了之前的判断：XNU 移植前必须先定 EL 策略——在 UEFI 里把 Gunyah 关掉、还是让 XNU 自己上 EL2。

## 6. 面板

参数、时序、供电全在 `haotian-port/panel-o2_42_02_0a.md`（从 `dtbo.img` + 设备上的合并 DT 提取）：

- 1440×3200，DSI cmd mode + DSC，clockrate 1,286,000,000 Hz，bpp 10 / bpc 10 / bpp 8
- HFP/HBP/HPW = 16/16/16，VFP/VBP/VPW = 16/20/4，11 组刷新率模式（120/90/60/40/30/24/10/1 Hz 等）
- 供电：`vddio` 1.8 V、`vdd` 1.0–1.1 V、`vsp` 3.0 V、`tvdd` 1.8 V；`dsi_panel_pwr_supply_avdd` 变体是 `avdd` 4.6–6.0 V
- **init 序列不在 DT 里**：26 线把它搬进 `msm_drm.ko`（面板名 `xiaomi o2 42 02 0a cmd mode dsc dsi panel`）。取法写在那个文件的 §init 里

## 7. 这个包里还没榨出来的

- `uefi.elf` / `imagefv.elf` / `abl.elf` 都是 ELF 包一个 FV（`_FVH` 在 0x1028），里面的 FFS 是压缩的：
  UTF-16 驱动名一个都扫不出来，`abl.elf` 的 ASCII 字符串里也没有 `uefi`/`hyp`/`slot` 这些词。
  要看 DXE 列表得用 UEFIExtract 解压——现在不是阻塞点，等真需要抄 GOP/DSI 驱动时再做。
- 面板 init 序列（见 §6）。
- `NON-HLOS.bin` / `MODEM-FW.bin` 没解，基带那一步再补。

## 8. 下一步

1. 用 `FD_BASE=0xA7100000`、`FD_SIZE=0x300000` 去对 `uefi-haotian` 的 MemoryMapLib，看能不能直接套 `uefi-dada` 的板级配置。
2. 定 Gunyah 策略（关 hyp / EL2 接管）。这件事定了，UEFI 的内存图才有意义。
3. 从 `msm_drm.ko` 摘面板 init 序列，UEFI 侧点屏要用。
4. 备份 `_b` 槽（不是 `_a`）：`uefi_b`、`boot_b`、`dtbo_b`、`imagefv_b` 四个先 dd 到 D 盘。

工具：`tools/fw-analyze.py <包目录>` 会输出分区表、DTBO 条目、boot 头，写 `fw-report.json`。
