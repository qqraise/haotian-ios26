# Gunyah / EL2 策略：haotian 上 XNU 该站在哪一级

> 结论先行：**不试图"关掉"Gunyah，也不让 XNU 上 EL2。按 EL1 设计，把 hyp 窗口当不可碰的保留区，
> 用 loader 已有的 `CurrentEL=` 日志一次性确认。** 下面是依据和两种分支的具体动作。

## 一、事实（都可复核，不是推测）

| 事实 | 证据 |
|---|---|
| haotian 的系统是 Gunyah 上的 primary VM | 设备树 `/hypervisor/qcom,gunyah-vm`，`compatible = "qcom,gunyah-vm-id-1.0","qcom,gunyah-vm"`，`qcom,vmid = 3`，`qcom,vendor = "Qualcomm"` |
| hyp 代码在 0x80000000 起 18 MiB | `/reserved-memory/gunyah_hyp_region@80000000`，`reg = <0 0x80000000 0 0x1200000>`，带 `no-map` |
| pvmfw 固件占 1 MiB | `/reserved-memory/pvm_fw_region@824a0000`，与 dada 的 `PvmFw` 逐字节同址 |
| boot 链上有完整的一套 hyp 镜像 | `hypvmperformance.mbn`→`hyp_a/b`(8 MiB)、`pvmfw.img`(1 MiB)、`vm-bootsys.img`(20 MiB, 在 LUN0)、`hypvm.mbn`+`sdi`/`dcd` |
| PSCI 走 SMC，不走 HVC | 设备树 `psci { compatible = "arm,psci-1.0"; method = "smc"; }` → `platform.psci_hvc = 0`（与 annibale 一致） |
| BootShim 完全不碰异常等级 | `BootShim/BootShim.S` 全文 42 行，只做 `ldp/stp` 拷 FD 再 `br x5` |
| loader 已经在打印当前 EL | `xnuloader/loader_06_usb_entry.inc:1108`：`print("CurrentEL=%x ...", READ_SYSREG(CurrentEL) >> 2, ...)` |
| **K90（同 SoC、同 HyperOS）的内存图里没有 hyp 区** | `Platforms/Xiaomi/dadaPkg/Library/MemoryMapLib/MemoryMapLib.c` 只有 `PvmFw`，没有 `gunyah_hyp`；而它跑通了 iOS 26 |

最后一条是关键：**如果 Gunyah 真的在 EL2 上活着、且 XNU 把 0x80000000 当普通 RAM 用，K90 不可能进桌面。**
所以两种情况之一成立：

- **A：`fastboot boot` 一个非 Android 的 boot 镜像时，ABL 根本不启动 hyp。** 这时 payload 直接跑在 EL2（或 EL3 降下来的 EL2），XNU 在 EL1，hyp 区就是普通 RAM。
- **B：hyp 起来了，但 stage-2 对 primary VM 是全域放行的 identity map，写 hyp 区只是"允许但无意义"。**

两种情况对代码的要求完全相同，只有一处代价不同（那 18 MiB 能不能当 RAM 用），所以不需要现在就赌。

## 二、决策

1. **XNU 侧不做任何 EL2 相关改动**：不写 `HCR_EL2`、不读 `VBAR_EL2`、不假设能拿到 EL2 的 sysreg。仓库里现有代码本来就是这样（全仓库搜 `el2`/`CurrentEL`，内核侧只命中注释）。
2. **把 0x80000000 + 18 MiB 登记为保留区**。已做：`haotian-port/MemoryMapLib.c` 第 19 行 `gunyah_hyp_region`。代价是 18 MiB RAM，收益是无论 A 还是 B 都不会踩坏 hyp。
3. **不尝试在 UEFI 里关 hyp**。原因不是"做不到"，而是"没有入口"：hyp 是 ABL/XBL 在跳 payload 之前装进 EL2 的，UEFI 运行时 hyp 已经在下面了；要关它得改 `abl`，而我们没有源码也没有签名。真想要 EL2，正确做法是让 payload 自己从 EL1 回到 EL2——那需要 hyp 主动 `eret`，不可能。
4. **PSCI 保持 `smc`**。method 是设备树写的，hyp 在 EL2 时 SMC 会透传到 EL3 由 PSCI 固件处理。

## 三、第一次上机怎么确认（不用改一行代码）

loader 启动第一屏日志里就有这一行：

```
CurrentEL=1 MIDR=... MMFR0=... CNTFRQ=19200000 image=...
```

- `CurrentEL=2` → 情况 A，没有 hyp 在跑。那 18 MiB 可以在后续构建里从保留区去掉，白赚 18 MiB。
- `CurrentEL=1` → 情况 B 或 hyp 已接管。保留区必须留着。

同一屏还会打出 `platform %s`，用来确认平台识别对了（见下一节）。

## 四、如果 `CurrentEL=1` 且卡在早期（备用方案）

按现象对号：

| 现象 | 判断 | 动作 |
|---|---|---|
| 卡在 `PSCI_CPU_ON`（多核起不来，日志停在起第二个核） | Gunyah 拦了 SMC，要求 HVC | `platform_haotian.psci_hvc = 1` 再试 |
| 数据异常终止（data abort）落在 0x80000000–0x81200000 | stage-2 对 hyp 区只读/拒绝 | 保留区已覆盖，说明是别处映射到它 → 查 XNU 的 `PE_state` 与 pmap 初始化 |
| 单核能跑、多核挂 | hyp 对 `CPU_ON` 的 entry 地址有对齐/权限要求 | 先用 `cores = 1` 跑通再放开 |

这三条都不需要动 Gunyah，只调 platform 描述或先把核数压到 1。

## 五、顺带发现的一个坑：平台是靠 fb_base 区分的，haotian 会和 annibale 撞车

`xnuloader/platform_private.h` 的选择逻辑是：

```c
for (unsigned i = 0; i < sizeof(platforms) / sizeof(platforms[0]); i++)
    if (platforms[i]->fb_base == SCREEN.base)
        PLAT = platforms[i];
```

而 `platform_annibale.fb_base = 0xFC800000`，haotian 的 `splash_region` 也是 `0xFC800000 + 0x2B00000`
（逐字节相同）——**两个机型用同一个 splash 基址，靠 fb_base 分不开**。

三个可选改法，推荐第 2 个：

1. `-DDIRECT_PHONE_PLAT` + 把 `platform_annibale` 换成宏 `PHONE_PLATFORM`：单机型构建，最简单，但一个 loader 只能带一个机型。
2. **匹配条件改成三元组 `(fb_base, width, height)`**：annibale 是 1156×2510，haotian 是 1440×3200，GOP 报的分辨率天然不同。改动在 `efi_main` 那一处循环，加两个比较即可，一个 loader 还能同时认两个机型。
3. 用设备树 `model` 字符串区分：最可靠，但要给 loader 加读 FDT 的路径，改动最大。

## 六、这件事的收尾标准

- [x] 内存图里 hyp / pvmfw 已保留（`MemoryMapLib.c`）
- [x] PSCI 方法已确认为 `smc`（`haotian.conf` / `platform_haotian.psci_hvc = 0`）
- [ ] 首次上机读到 `CurrentEL=`，把值记进 `haotian-port/README.md`
- [ ] 首次上机读到 `platform=`，确认走的是 haotian 分支
