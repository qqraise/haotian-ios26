# haotian 的 UEFI 内存图（对照 dada）

由 `tools/gen-memmap.py` 生成，输入是 `haotian.dtb` 的 `reserved-memory` 与本机 `uefi.elf` 的链接地址。

## 一、结论先说

`FD_BASE=0xA7100000` / `FD_SIZE=0x300000` **在 haotian 上成立**：官方 `uefi.elf` 是 aarch64 ELF，
唯一 PT_LOAD 的 `p_paddr = 0xA7000000`、`p_filesz = 0x2B3000`，正好落在 dada 的
`FD_Reserved(0xA7000000,1MiB) + UEFI_FD(0xA7100000,3MiB)` 这个 4 MiB 窗口里。
也就是说 BootShim 放在 0xA7000000、FD 从 0xA7100000 开始这套布局，haotian 照抄即可。

## 二、逐条差异

| 项目 | dada | haotian | 处理 |
|---|---|---|---|
| FD 窗口 | 0xA7000000 + 4 MiB | 官方 UEFI 0xA7000000 + 0x2B3000 | 不变 |
| splash / 显示保留 | `Display_Reserved` 0xFC800000 + 0x2B00000 | `splash_region` 0xFC800000 + 0x2B00000 | 地址长度不变；**名字必须改成 `Display_Reserved`**，否则 FrameBufferSerialPortLib 找不到（`AsciiStriCmp` 区分大小写）→ 黑屏无日志 |
| Display_Demura | 0xA3500000 + 0x2C80000 固定 | `demura_region_0/1` 的 `reg` 为全零 | **删除**；haotian 的 demura 是运行期动态分配 |
| ramoops | 无 | 0xA3500000 + 4 MiB | **新增**（正好占用 dada demura 的起始处） |
| Gunyah hyp | 未保留 | `gunyah_hyp_region@80000000` 18 MiB | **新增**，见 `el2-gunyah-strategy.md` |
| PvmFw | 0x824A0000 + 1 MiB | `pvm_fw_region@824a0000` 1 MiB | 一致 |
| AOP | 0x81C00000 + 0xA0000 | AOP 三段 + `aop_tme_uefi_merged` 到 0x81CF4000 | 按 DT 展开，范围变长 |
| UEFI_Log | 0x81CE4000 + 64 KiB | 该地址在 `aop_tme_uefi_merged` 内部 | **删除**，否则与 AOP 固件区重叠 |
| PIL 保留 | 0x89E00000 起 407 MiB 一整块 | 5G/计算/相机/视频/音频各自独立 | 按 DT 拆成独立条目，更准 |
| GIC / Timer / UART / QUP / UFS / USB | 见下方 IO 段 | 同 SoC，地址一致 | 不变 |

### 有意排除的 dada 条目

- `Display_Demura` @ 0xA3500000 + 0x2C80000：dada 在 0xA3500000 固定留 43 MiB 给面板 demura 标定数据；haotian 的 0xA3500000 是 ramoops，demura_region_0/1 的 reg 全零（运行期分配）。照搬会白占 40 MiB，先去掉——bring-up 时把 0xA3500000 附近两个 4 KiB 页 dump 出来，若确有结构化的标定数据再加回。

### 被 haotian carve-out 完全覆盖而取消的 dada 条目

- `XBL_DT` @ 0x81A00000 + 0x40000（DT 里已有同名/同址的保留区，重复登记会冲突）
- `AOP` @ 0x81C00000 + 0xA0000（DT 里已有同名/同址的保留区，重复登记会冲突）
- `UEFI_Log` @ 0x81CE4000 + 0x10000（DT 里已有同名/同址的保留区，重复登记会冲突）
- `SMEM` @ 0x81D00000 + 0x200000（DT 里已有同名/同址的保留区，重复登记会冲突）
- `PDP_NS` @ 0x81F00000 + 0x100000（DT 里已有同名/同址的保留区，重复登记会冲突）
- `PvmFw` @ 0x824A0000 + 0x100000（DT 里已有同名/同址的保留区，重复登记会冲突）
- `XBL_Ramdump` @ 0xB8000000 + 0x1C0000（DT 里已有同名/同址的保留区，重复登记会冲突）
- `Display_Reserved` @ 0xFC800000 + 0x2B00000（DT 里已有同名/同址的保留区，重复登记会冲突）

### 被 carve-out 切开的大块

- `PIL_Reserved` @ 0x89E00000 + 0x19700000 切成 2 段：0x89E00000+0x1C00000、0xA3380000+0x180000
- `DBI_Dump` @ 0xB81C0000 + 0xF00000 切成 1 段：0xB8200000+0xEC0000
- `DXE_Heap` @ 0xB90C0000 + 0x1D500000 切成 2 段：0xB90C0000+0x1BD63000、0xD5100000+0x14C0000

## 三、haotian 的 DDR 区（生成结果）

| 地址 | 大小 | 名称 | 处置 |
|---|---|---|---|
| 0x80000000 |     18.0 MiB | `gunyah_hyp_region` | Reserv |
| 0x81200000 |      2.0 MiB | `cpucp_pdp_region` | Reserv |
| 0x81960000 |      0.6 MiB | `RSRV0` | Reserv |
| 0x81A00000 |      0.2 MiB | `xbl_dtlog_region` | Reserv |
| 0x81C00000 |      0.4 MiB | `aop_image_region` | Reserv |
| 0x81C60000 |      0.1 MiB | `aop_cmd_db_region` | Reserv |
| 0x81C80000 |      0.5 MiB | `aop_tme_uefi_merged_re` | Reserv |
| 0x81CF4000 |      0.0 MiB | `dump_display_region` | Reserv |
| 0x81D00000 |      2.0 MiB | `smem_region` | Reserv |
| 0x81F00000 |      1.0 MiB | `pdp_ns_shared_region` | Reserv |
| 0x82000000 |      3.5 MiB | `cpucp_scandump_region` | Reserv |
| 0x82380000 |      0.1 MiB | `adsp_mhi_region` | Reserv |
| 0x823A0000 |      0.2 MiB | `soccp_sdi_region` | Reserv |
| 0x823E0000 |      0.5 MiB | `pmic_minii_dump_region` | Reserv |
| 0x824A0000 |      1.0 MiB | `pvm_fw_region` | Reserv |
| 0x82600000 |      1.0 MiB | `global_sync_region` | Reserv |
| 0x82700000 |      1.0 MiB | `tz_stat_region` | Reserv |
| 0x82800000 |     32.0 MiB | `qdss_apps_region` | Reserv |
| 0x84A00000 |     73.0 MiB | `dsm_partition_1_region` | Reserv |
| 0x89300000 |     10.5 MiB | `dsm_partition_2_region` | Reserv |
| 0x89E00000 |     28.0 MiB | `PIL_Reserved` | Reserv |
| 0x8BA00000 |    246.0 MiB | `mpss_region` | Reserv |
| 0x9B000000 |      0.5 MiB | `q6_mpss_dtb_region` | Reserv |
| 0x9B080000 |      0.1 MiB | `ipa_fw_region` | Reserv |
| 0x9B090000 |      0.0 MiB | `ipa_gsi_region` | Reserv |
| 0x9B09A000 |      0.0 MiB | `gpu_microcode_region` | Reserv |
| 0x9B09C000 |      0.0 MiB | `lost_reg_mem` | Reserv |
| 0x9B0A0000 |      1.9 MiB | `spss_region_region` | Reserv |
| 0x9B280000 |      0.2 MiB | `spu_secure_shared_memo` | Reserv |
| 0x9B2C0000 |      0.2 MiB | `spu_secure_shared_memo` | Reserv |
| 0x9B300000 |      8.0 MiB | `camera_region` | Reserv |
| 0x9BB00000 |      8.0 MiB | `camera_2_region` | Reserv |
| 0x9C300000 |      8.0 MiB | `video_region` | Reserv |
| 0x9CB00000 |      7.0 MiB | `cvp_region` | Reserv |
| 0x9D200000 |     25.0 MiB | `cdsp_region` | Reserv |
| 0x9EB00000 |      0.5 MiB | `q6_cdsp_dtb_region` | Reserv |
| 0x9EB80000 |      0.5 MiB | `lost_reg_mem2` | Reserv |
| 0x9EC00000 |      1.5 MiB | `soccp_region` | Reserv |
| 0x9ED80000 |      0.5 MiB | `q6_adsp_dtb_region` | Reserv |
| 0x9EE00000 |     69.5 MiB | `adspslpi_region` | Reserv |
| 0xA3380000 |      1.5 MiB | `PIL_Reserved_Tail` | Reserv |
| 0xA3500000 |      4.0 MiB | `ramoops-region` | Reserv |
| 0xA7000000 |      1.0 MiB | `FD_Reserved` | BsData |
| 0xA7100000 |      3.0 MiB | `UEFI_FD` | BsData |
| 0xA7400000 |      2.0 MiB | `UEFI_FD_Reserved` | BsData |
| 0xA7601000 |      0.0 MiB | `Info_Blk` | RtData |
| 0xA7602000 |      0.0 MiB | `MMU_PageTables` | BsData |
| 0xA7605000 |      0.0 MiB | `Log_Buffer` | RtData |
| 0xA760D000 |      0.2 MiB | `UEFI_Stack` | BsData |
| 0xA764D000 |      0.5 MiB | `SEC_Heap` | BsData |
| 0xA76D9000 |      4.0 MiB | `Sched_Heap` | BsData |
| 0xA7AD9000 |      4.0 MiB | `FV_Region` | BsData |
| 0xA7ED9000 |      1.2 MiB | `UEFI_RESV` | BsData |
| 0xA8000000 |    256.0 MiB | `Kernel` | Reserv |
| 0xB8000000 |      2.0 MiB | `xbl_ramdump_region` | Reserv |
| 0xB8200000 |     14.8 MiB | `DBI_Dump` | Conv |
| 0xB90C0000 |    445.4 MiB | `DXE_Heap` | Conv |

## 四、SoC 寄存器区（沿用 dada）

| 地址 | 大小 | 名称 |
|---|---|---|
| 0x00400000 |    1.00 MiB | `IPC_ROUTER_TOP` |
| 0x00780000 |    0.03 MiB | `SECURITY_CONTROL` |
| 0x00800000 |    3.00 MiB | `QUP` |
| 0x010C0000 |    0.05 MiB | `PRNG_CFG_PRNG` |
| 0x01D80000 |    0.16 MiB | `UFS_REGS` |
| 0x01DC0000 |    0.25 MiB | `CRYPTO0_CRYPTO` |
| 0x01F00000 |    1.00 MiB | `CLK_TCSR_TCSR_REGS` |
| 0x08800000 |    1.00 MiB | `PERIPH_SS` |
| 0x0A600000 |    2.00 MiB | `USB` |
| 0x0B000000 |   64.00 MiB | `AOSS` |
| 0x0F000000 |   16.00 MiB | `TLMM` |
| 0x14680000 |    0.16 MiB | `IMEM_Base` |
| 0x146AA000 |    0.09 MiB | `IMEM_Cookie_Base` |
| 0x15000000 |    2.00 MiB | `SMMU` |
| 0x16000000 |   96.00 MiB | `APSS_HM` |
| 0xA3900000 |    0.25 MiB | `Log_Ring` |
| 0xD4E23000 |    2.86 MiB | `hwfence-shmem` |
| 0xD5100000 |   20.75 MiB | `DXE_Heap_Tail` |
| 0xD8000000 |    6.00 MiB | `tz_merged_region` |
| 0xF0000000 |   56.00 MiB | `XNU_Payload` |
| 0xF3800000 |   80.00 MiB | `trust_ui_vm_region` |
| 0xF8800000 |   56.00 MiB | `oem_vm_region` |
| 0xFC000000 |    4.00 MiB | `shm` |
| 0xFC800000 |   43.00 MiB | `Display_Reserved` |
| 0xFF800000 |    8.00 MiB | `llcc_lpi_region` |

## 五、落地方式

1. `mkdir -p Platforms/Xiaomi/haotianPkg/Library/MemoryMapLib`
2. 把 `MemoryMapLib.c` 放进去，`.inf` 照抄 dada 的（只改 `MODULE_NAME`）
3. `haotian.dsc` 的 `[LibraryClasses]` 里 `MemoryMapLib|haotianPkg/Library/MemoryMapLib/MemoryMapLib.inf`
4. 第一版先只改内存图，其它（GOP/UFS/按键）全部沿用 dada 的二进制驱动，确认能进 BDS 再逐个替换
