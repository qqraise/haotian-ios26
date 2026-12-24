# UFS 侧 + USB 死锁：调研结论（2026-12-07）

两条并行调研的结论。**USB 侧发现了比"驱动顺序"更根本的死锁**；UFS 侧给出了可落地的硬件参数。

---

## 一、USB：屏幕完全没有 `haotian CDC-ACM:` 的根因

### 现象

`debug6` 屏幕日志里**一行 `haotian CDC-ACM:` 都没有** —— 既没有
`no EFI_USB_DEVICE_PROTOCOL`、也没有 `Start failed`、也没有 `gadget up`。

这本身就是个强信号：`UsbCdcAcmDxe` 的 `DEBUG()` 走的是和所有其它模块**同一条**
`SerialPortLib` 链路（`DualSerialPortLib` → 屏幕 + ring）。所以只要驱动的
`UefiMain` 跑过一次，屏幕上必然留下一行。三种可能里只有一种成立：

- 驱动跑了但 `LocateProtocol` 失败 → 会打 `no EFI_USB_DEVICE_PROTOCOL`
- 驱动跑了但 `Start()` 失败 → 会打 `Start failed`
- **驱动从未被调度** → 一行都不打 ✅

### 根因：`UsbConfigDxe` 有一个永远无法满足的 depex

用**正确的** opcode 表（`Mu_Basecore/MdePkg/Include/Pi/PiDependency.h`）重新解析：

```
EFI_DEP_PUSH = 0x02   EFI_DEP_AND = 0x03   EFI_DEP_OR = 0x04
EFI_DEP_NOT  = 0x05   EFI_DEP_TRUE = 0x06  EFI_DEP_FALSE = 0x07
EFI_DEP_END  = 0x08   EFI_DEP_SOR = 0x09
```

> ⚠️ 上一轮把 `0x02` 读成 `TRUE`、`0x05` 读成 `AND`，是**错的**。真实含义是
> `0x02 = PUSH`、`0x05 = NOT`、`0x03 = AND`。所以之前记录的 depex 语义全部要重读。

`UsbConfigDxe.depex`（90 字节）正确解析：

```
PUSH B0760469-970C-487A-A4B5-28DB7B45CEF1   (ChipInfo)
PUSH 1C34F691-D33D-4E14-B8F8-32C6C029E95B
PUSH F4E5C7D0-D239-47CB-AACD-7F66EF763238   (UsbfnIo)
PUSH 157A5C45-21B2-43C5-BA7C-822FEE5FE599
PUSH EB97088E-CFDF-49C6-BE4B-D906A5B20E86   ← 没有任何生产者
AND AND AND AND END
```

**全树搜索 `EB97088E`（`Binaries/haotian` 全部 `.efi` + 整个 `~/udada`）：**

| 出现位置 | 说明 |
|---|---|
| `UsbConfigDxe.efi` / `.patched.efi` / `.depex` | **只有它自己** |
| 其它 195 处 | 全部是 `Binaries/<其它机型>/QcomPkg/Drivers/UsbConfigDxe/*` —— 同一个驱动的其它机型副本 |

`UsbPwrCtrlDxe` 看似是候选（`UsbConfigDxe` 里有 `Failed to open Power Control USB protocol`），
但实测 `UsbPwrCtrlDxe.efi` **不包含** `EB97088E` 字节。它的 depex 是 `TRUE`，装的是别的东西。

### 后果链

```
UsbConfigDxe 永远无法调度（depex 缺 EB97088E）
  → gQcomUsbConfigProtocolGuid 永不安装
    → UsbInitDxe 永远无法调度（depex = PUSH E722B03F）
      → UsbInitStartController 从未被调用（时钟 / PHY / 控制器模式都没配）
        → DWC3 已被 UsbfnDwc3Dxe 声明占用却无人驱动
          → 整机从 USB 消失  ← 这就是历次"进 UEFI 手机就掉线"的真因
            → UsbCdcAcmDxe 也永不调度（depex = UsbDevice AND QcomUsbConfig）
              → 屏幕一行 CDC 日志都没有
```

**这比上一轮"驱动顺序"的判断更根本。** 上一轮把 `UsbCdcAcmDxe` 移到 `UsbInitDxe` 之后、
加上 `gQcomUsbConfigProtocolGuid` 依赖，这个修法本身是对的（依赖表达优于文件位置），
但它上游的 `UsbConfigDxe` 压根起不来，所以怎么排都没用。

### 旁证：`UsbConfigDxe.inf` 与实际打包的 depex 不一致

```
[Depex]
  TRUE

[Binaries.AARCH64]
  DXE_DEPEX|UsbConfigDxe.depex|*     ← 这个文件覆盖了 [Depex] 段
  PE32|UsbConfigDxe.patched.efi|*
```

INF 声明 `TRUE`，实际进 FV 的是那个 5 依赖的二进制 depex。**这是上游打包的问题，
不是我们改的。**

另外 `Binaries/haotian/.../UsbConfigDxe/` 里同时有 `UsbConfigDxe.efi` 和
`UsbConfigDxe.patched.efi`，两者只差 **3 个字节**（偏移 `0x4BB0..0x4BB3`）：

```
orig : 28 01 00 34   →  CBZ w8, +0x24     （条件跳转）
patch: 09 00 00 14   →  B   +0x24         （无条件跳转）
```

一处条件跳转被改成无条件跳转 —— 上游有人为了让这个驱动能跑而打的补丁。
INF 用的是 `.patched.efi`，但 **depex 没一起改**，所以补丁没生效。

### `UsbfnDwc3Dxe` 的 15 个依赖全部有生产者

反过来说，`UsbfnDwc3Dxe`（链头）是能调度的，15 个依赖逐个在 `Binaries/haotian` 里
找到了生产者：

| GUID | 生产者 |
|---|---|
| `18A031AB-…` | DxeMain / ConSplitter / DiskIo / Fat … |
| `157A5C45-…` | PlatformInfoDxe / PmicDxeLa / DisplayDxe … |
| `665E3FF6-…` | DxeMain / QcomBds |
| `26BACCB1/2/3-…` | CpuDxe / Metronome / TimerDxe / ArmGicDxe |
| `1DA97072-…` | EmbeddedMonotonicCounter |
| `27CFAC87/88-…` | RealTimeClockRuntimeDxe / ResetRuntimeDxe |
| `B7DFB4E1-…` | RuntimeDxe |
| `A46423E3-…` | SecurityStubDxe |
| `6441F818-…` / `1E5668E2-…` | VariableDxe |
| `665E3FF5-…` | WatchdogTimer |
| `F4E5C7D0-…`（UsbfnIo） | DALSYSDxe / SmemDxe（安装方） |

所以 USB 链是**卡在第 3 环**（`UsbConfigDxe`），不是第 1 环。

### 修法选项（未实施，待定）

| 方案 | 做法 | 风险 |
|---|---|---|
| A | 重建 `UsbConfigDxe.depex`，去掉 `EB97088E` 那一项（改成 4 依赖或直接 `TRUE`） | 最快。但若 `UsbConfigDxe` 运行时真的 `LocateProtocol(EB97088E)` 并使用它，会在 `UsbConfigInit` 里失败 |
| B | 写一个 stub 驱动，安装一个空的 `EB97088E` 协议 | 若驱动要调用其函数指针会崩 |
| C | 完全绕开 Qualcomm 链，自己驱动 DWC3 | 工作量大，但可控 |
| D | 放弃 USB 日志，用 `oops` 分区（16 MiB）+ 落盘 | 依赖 UFS 先起来 |

> **推荐先试 A**，因为 `UsbConfigDxe` 里那句 `Failed to open Power Control USB protocol`
> 是**独立的一条** Locate 失败路径（可能对应另一个 GUID），而 `EB97088E` 未必在运行时被用到。
> 上机一次就能验证。

---

## 二、UFS 侧：硬件参数（实机 DT）

### UFS 主机控制器（实机 DT 逐字核实）

节点 `/soc/ufshc@1d84000`，`compatible = "qcom,ufshc"`。

**`reg` 是四段，不是一段：**

| # | 基址 | 长度 | `reg-names` |
|---|---|---|---|
| 1 | `0x01D84000` | `0x3000` | `ufs_mem`（UFS 主机控制器寄存器） |
| 2 | `0x01D88000` | `0x18000` | `ice`（内联加密引擎） |
| 3 | `0x01DA5000` | `0x2000` | `mcq_sqd`（MCQ 提交队列描述符） |
| 4 | `0x01DA4000` | `0x10` | `mcq_vs`（MCQ 供应商特定） |

其它关键属性：

| 项 | 值 |
|---|---|
| `interrupts` | `<0x00 0x109 0x04>` → GIC SPI **265** |
| `phys` / `phy-names` | `ufsphy`（`qcom,ufs-phy-qmp-v4-sun`） |
| `lanes-per-direction` | `2` |
| `dev-ref-clk-freq` | `0` |
| `clock-names` | `core_clk`, `bus_aggr_clk`, `iface_clk`, `core_clk_unipro`, `core_clk_ice`, `ref_clk`, `tx_lane0_sync_clk`, `rx_lane0_sync_clk`, `rx_lane1_sync_clk`（9 个） |
| `freq-table-hz` | `100 MHz` / `403.2 MHz`（`0x5F5E100` / `0x18054AC0`） |
| `resets` | `rst` |
| `reset-gpios` | `<0x27 0xd7 0x01>` |
| 供电 | `vdd-hba`, `vcc` (1.3 A), `vccq` (1.2 A), `vddp-ref-clk`, `vccq-parent` |

> ✅ **`UFS_REGS` 是正确的 —— 此前判断有误，已更正。**
> 当前 `haotian-port/MemoryMapLib.c` 第 96 行：
> ```c
> {"UFS_REGS", 0x01D80000, 0x00028000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
> ```
> 起点 `0x01D80000` **不是"偏了 `0x4000`"**，而是**故意从 PHY 基址起算**：
> `ufsphy_mem` 就在 `0x01D80000 + 0x2000`（`reg-names = "phy_mem"`），
> 控制器 `ufs_mem` 在其后的 `0x01D84000`。窗口 `0x01D80000..0x01DA8000` 覆盖全部 5 段：
>
> | 段 | 范围 | 覆盖 |
> |---|---|---|
> | `ufsphy_mem` | `0x01D80000..0x01D82000` | ✅ |
> | `ufs_mem` | `0x01D84000..0x01D87000` | ✅ |
> | `ice` | `0x01D88000..0x01DA0000` | ✅ |
> | `mcq_sqd` | `0x01DA5000..0x01DA7000` | ✅ |
> | `mcq_vs` | `0x01DA4000..0x01DA4010` | ✅ |
>
> 窗口末端 `0x01DA8000` 高于最高段末端 `0x01DA7000`，余量充足。
> 且 **K90 的内存图里根本没有 `UFS_REGS` 这一项也能跑通 iOS 26** —— 它属于"补全一致性"，
> 既不救 UFS 也不害 UFS。**不要动它。**

### 三个已确认的硬件策略（DT 实证）

1. **ICE 已启用，且用硬件密钥管理** —— `qcom,ice-use-hwkm`（hardware key manager）。
   另 `shared-ice-cfg = <0x82>` 表示 ICE 配置是共享的。
   → 若 UFS 处于 ICE 锁定且 UEFI 侧无法 bypass/program key，控制器能枚举但**读回的是密文**
   → 认不出分区表 → 表现为"没有 LUN"，与当前现象完全吻合。
   **但 K90 的 DTB 同样有 `qcom,ice-use-hwkm` 却能跑通**，所以要看 haotian 的 XBL
   是否把 ICE 留在了不同状态。这是 UFS 侧最大未知数。
2. **走 SMMU** —— `iommus = <0x7c 0x60 0x00>`、`qcom,iommu-dma = "fastmap"`、
   `qcom,iommu-msi-size = <0x1000>`、`msi-parent = <0x83 0x60>`。
   stream id `0x60`，映射在 `apps-smmu@15000000`，已被内存图 `SMMU 0x15000000 + 0x200000` 覆盖。
3. **MCQ（多命令队列）** —— 有 `mcq_sqd` / `mcq_vs` 两段寄存器。
   高端 UFS 特性，UEFI 驱动若只实现 legacy 单队列路径，需确认能降级工作。

### K90 的做法（最高置信参照）

- UEFI 侧**直接读 UFS LUN** 加载 XNU，不走 SDP/USB/内存
- 根盘是 `darwin`(16 GiB) + `darwin_var`(约 104 GiB)，从 `userdata` 缩出来，需要重做 GPT
- 文档里没有提到 ICE bypass 或 SMMU bypass 的特殊处理（说明同 SoC 上默认配置可用）

### haotian 的分区现状

- LUN0 只到 `sda34`，**没有 ESP**（dada 的 `UefiTraceDxe` 挂 `sda35`）
- `userdata` 478 GiB —— 空间充足，划 iOS 盘不缺地方
- `oops` 16 MiB（`mtdoops` + `block2mtd` 已在用）—— **可改造成早期日志环**，比改 GPT 安全

---

## 二之二、UFS 驱动链（第二个调研，已返回）

### `UFSDxe` 一定会被调度，且无任何门控

```
UFSDxe.depex = 06 08  →  EFI_DEP_TRUE + EFI_DEP_END
```

**没有任何协议依赖** —— 纯靠 APRIORI 位置（`APRIORI.inc:49`，在 `SdccDxe` 之后、`Fat` 之前）。
位置到了就跑，不会等任何前置。所以"屏幕上没有 UFS 迹象"**不等于驱动没跑**。

真正的依赖是**运行期 LocateProtocol**，从 `strings` 挖出的完整链条：

```
DALSYSDxe (APRIORI:17)  内含 SoC 的 HWIO 设备名→地址表（DALPROP）
    UFS_MEM_UFS / UFS_MEM_ICE / UFS_MEM_UFS_MCQ / UFS_MEM_ICE_KEYMANAGER_REGS
    / UFS_MEM_UFS_PHY_* / CRYPTO0_CRYPTO_* / QDSS_UFS_*
      ↓
HWIODxe (APRIORI:18)    装 HWIO Protocol（depex = DALSYS）
      ↓
UFSDxe (APRIORI:49)
  ├─ "ERROR: Failed to locate HWIO Protocol: 0x%08x"
  ├─ HwioMap("+UFS_MEM_UFS") → "ERROR: 0x%08x Failed to map UFS_MEM_UFS base address"
  ├─ HwioMap("+UFS_MEM_ICE") → "ERROR: 0x%08x Failed to map UFS_MEM_ICE base address"
  ├─ IOMMU（HALIOMMUDxe，APRIORI:21）→ "UFS IOMMU LocateProtocol / domain create / attach failed"
  ├─ Shared IMEM → "ERROR: Failed to Get Shared Imem Boot Device type"
  └─ DTB（可选）→ "UFSEyemonGetDTData - Locate DTBExtnProtocol failed"
```

> ⚠️ **`HwioMap` 用的是 DAL 设备名，不是内存图条目名。** 所以内存图里的 `UFS_REGS`
> 跟驱动实际怎么映射 MMIO **没有直接关系** —— 驱动走 DALSYS 的 name→addr 表。
> 这进一步说明改 `UFS_REGS` 不会影响 UFS。

### 已排除的假设（不用再查）

| 假设 | 排除依据 |
|---|---|
| `ConfigurationMapLib` 板级项错 | 与 K90 的 41 项中**只有 1 项不同**（`EnableLogFsSyncInRetail` 0x1 vs 0x0），且非 UFS 关键项 |
| `UFS_REGS` 地址/长度不对 | 5 段 reg 全覆盖；且 K90 根本没这一项也能跑 |
| DXE.inc/APRIORI 里 UFS 顺序错 | 与 K90 逐行一致，前置全在它之前 |
| `/soc/ufs0` DT 节点缺失 | 全仓库 80+ 个 DTB（含 K90 的）都没有，K90 能跑 → 是可选 fallback |
| DTB `ufshc` 节点属性不符 | 与 K90 **逐属性完全相同** |
| `UfsSmmuConfig` / `UfsIcDwellTime` 缺失 | K90 同样没有；`UfsIcDwellTime` 无任何驱动引用 |
| `patched.efi` 是 haotian 独有的坑 | dada/dodge/haotian 三份 md5 完全相同 |
| SMMU 窗口不对 | `apps-smmu@15000000` 被 `SMMU 0x15000000/0x200000` 覆盖 |

`UFSDxe.patched.efi` 相对原版只改 **28 字节** + 新增一个 `0x1000` 的 `.extra` PE 节
（内含一段蹦床），作用是（据 `Binaries/haotian/README.md:53`）：
1. UFS Sleep 调用换成 UFS Wakeup 调用
2. 强制 UFS Link Wake Up 在 Gear Check 之前执行

这是 OnePlus 13 / dodge 时代的补丁，K90 用的也是同一份。

### 🔴 真正的第一优先级：不是配置错，是**看不见**

`UFSDxe` 有 **6 条会致命的错误路径**（HWIO locate / `UFS_MEM_UFS` map / `UFS_MEM_ICE` map /
IOMMU attach / Shared IMEM boot device / PHY init），而现在：

- 它的 DebugLib 输出走 status code → `DualSerialPortLib` → 屏幕 + `Log_Ring`
- `Log_Ring` 只由 `UsbCdcAcmDxe` 排空 —— **而该驱动因 USB 死锁永不调度**（见第一节）
- `UefiTraceDxe` 又因为**没有 ESP** 写不出去

**三条输出通道全部堵死。** 所以"屏幕没有 UFS 迹象"这个观察本身没有信息量 ——
它既可能是驱动没跑，也可能是跑了但每条错误都写不出来。

> 这把第一节的 USB 死锁从"日志便利"提升为 **UFS 诊断的前置条件**。

### 顺带查出的三处不一致（与 UFS 无直接关系，但值得修）

| 项 | 问题 |
|---|---|
| `GpiDxe` / `GLinkDxe` | 出现在 `APRIORI.inc:99/62` 却**不在 `DXE.inc`** → 被静默丢弃、根本不在 FV 里（`dada-uefi-drivers.md` 记录过同一个坑） |
| `OcdtDxe/OplusProject.inf` | K90 有、haotian 无。二进制已在树里，加一行 INF 即可 |
| `FdtBlob/Source.txt` | K90 有（记录是 base DT + dtbo 用 `fdtoverlay` 合并），haotian **没有**，来源未记录 |

另：`Build/.../RELEASE_CLANGPDB/FV/` 是**陈旧产物**（11:36 构建，最后一次只跑了 DEBUG）。
**不要拿 RELEASE 镜像上机** —— 里面没有 `UsbCdcAcmDxe`。

---

## 三、下一步排序

| 优先级 | 事项 | 需要上机？ |
|---|---|---|
| **1** | **打通日志通道**：重建 `UsbConfigDxe.depex` 去掉 `EB97088E` —— 这是 UFS 诊断的前置 | 是 |
| 2 | `EnableLogFsSyncInRetail` `0x1` → `0x0`（与已知能跑通的 K90 完全对齐，零成本） | 否 |
| 3 | `DXE.inc` 补 `OcdtDxe/OplusProject.inf`；修 `GpiDxe`/`GLinkDxe` 悬空引用 | 否 |
| 4 | 确认 ICE/HWKM 状态（若日志通道通了，从 `UFSGetSharedIceAlgo` 相关输出直接能看出） | 是 |
| 5 | 补 `FdtBlob/Source.txt` 记录来源 | 否 |
| 6 | 划 ESP 或用 `oops` 做落盘诊断 | 改 GPT 有风险 |
| ~~7~~ | ~~修 `UFS_REGS`~~ | **已证伪，不要做** |

> **1 和 2 可以合成一次上机**：两个都是改完就构建、一次 `fastboot boot` 验证。

---

## 四、debug7 已实施的改动（2026-12-07）

三处一起做，构建 `Mu-haotian-debug7.img`
（2,301,952 字节，SHA256 `7b8098106c6ef512809deca0a5f2cb983edad0a8a58df01af8fdc18f47d61955`）。
构建 `Return Code: 0x0` / `PROGRESS - Success`，`0052 Images Verified`。

### ① 重建 `UsbConfigDxe.depex`，去掉 `EB97088E`

90 字节 → 72 字节。保留的 4 个依赖**逐个核实过在 DEBUG FV 内有生产者**：

| 依赖 | FV 内的生产者 |
|---|---|
| `B0760469-…` | ChipInfo、ClockDxe |
| `1C34F691-…` | ClockDxe、CmdDbDxe、ICBDxe、PmicDxe、PwrUtilsDxe、RpmhDxe、VcsDxe |
| `F4E5C7D0-…` | DALSys、SmemDxe |
| `157A5C45-…` | PlatformInfoDxe、PmicDxe、UFSDxe、UsbPwrCtrlDxe |

**已验证生效**：打包进 FV 的 `CD823A4D-…SEC1.1.dpx` 里 `8e0897eb…` 已消失，
末尾为 `03 03 03 08`。

> 注意 depex 在 FV 里是 `.dpx`（带 4 字节头 `4c00 0013`），不是裸 depex 文件。
> 验证要看 `Build/…/FV/Ffs/<GUID>UsbConfigDxe/*SEC1.1.dpx`，不是源目录的 `.depex`。

### ② `EnableLogFsSyncInRetail` `0x1` → `0x0`

对齐 K90（`annibalePkg` 实测 `0x0`）。这是与 K90 唯一的配置差异。

### ③ 加 `OcdtDxe/OplusProject.inf`（`GpiDxe`/`GLinkDxe` **不动**）

`OplusProject` 的 depex 是 `PUSH AE37B942-457F-4C91-A196-D9669FD347A3 | END`
—— 与已在工作的 `HWIODxe` / `TLMMDxe` **完全相同**（同一个 DALSYS 协议），所以安全。
落点对齐 K90：APRIORI 夹在 `DDRInfoDxe` 与 `FeatureEnablerDxe` 之间，
DXE.inc 放在 `IPCCDxe` 之后。已确认进 FV（`68A710AB-…OplusProject`）。

> **`GpiDxe` / `GLinkDxe` 保持"APRIORI 引用、DXE.inc 不收录"** —— 这不是悬空引用，
> **K90 就是这个状态**（K90 APRIORI:63/103 启用，DXE.inc:83/69 注释掉）。
> 上一轮曾误判为"应从 APRIORI 删除"，已证伪。
> 另 `GpiDxe` 有 4 个依赖在 FV 内无生产者（`665E3FF6`、`27CFAC87`、`6441F818`、`1E5668E2`），
> 就算加进 DXE.inc 也永不调度 —— 印证是有意禁用。

### debug7 上机要看什么

USB 链应能走通，屏幕**预期**出现 `haotian CDC-ACM:` 之一：

| 屏幕输出 | 含义 |
|---|---|
| `gadget up, VID 18d1 PID d00b, waiting for host` | 全链通，Windows 应枚举出 COM 口 |
| `no EFI_USB_DEVICE_PROTOCOL (…)` | `UsbDeviceDxe` 没装协议，回到链上查 |
| `Start failed (…)` | 协议在了但 `Start()` 失败 |
| 仍然**一行都没有** | `UsbConfigDxe` 还有别的依赖没满足 |

有了 COM 口之后，UFS 那 6 条致命路径（HWIO locate / `UFS_MEM_UFS` map /
`UFS_MEM_ICE` map / IOMMU attach / Shared IMEM / PHY init）才能逐条区分。

> ⚠️ FV 占用 **99%**（`FVMAIN` 剩 3040 字节）。再加驱动前先看这个数。

### 复核后固化与完整重建（22:53–23:03）

复核发现：debug7 三项修改原先只存在于 VM 生成目录，`tools/fork-haotian.py` 重跑会静默回退。
进一步核对后，确认此前的内存图、双路串口、CDC-ACM、`haotian.dec` 和 `UefiTraceDxe`
标识符修改也没有完整固化。现已全部纳入生成流程：

- `tools/fork-haotian.py`：恢复完整 debug7 源码状态，并生成 72 字节 depex。
- `tools/patch-dsc-serial.py`：接受仓库根目录，同时维护 DSC 与 DXE.inc；过时注释已改为
  “实际依赖 `gEfiUsbDeviceProtocolGuid AND gQcomUsbConfigProtocolGuid`”。
- `tools/chk-bootimg.py`：修正 boot v3/v4 字段偏移。旧脚本把 `header_version`/`page_size`
  读错，现按 `kernel_size@8`、`header_size@20`、`header_version@40` 解析。

在 VM 独立临时根目录验证后，又备份并实际执行完整重建：

| 镜像 | SHA256 | 结果 |
|---|---|---|
| 原 debug7 | `7b8098106c6ef512809deca0a5f2cb983edad0a8a58df01af8fdc18f47d61955` | 已留档 |
| 修正脚本后重建 | `c84a7202295d1adc70cca4b3347be11b10c0bef424791ae0f8769fdba75d9c5d` | 52 镜像验证通过 |

两个镜像的 BootShim、DTB、ramdisk 和 52 个模块 SHA1 完全一致；FV 内的 UsbConfig/Ocdt
`.dpx` 哈希也一致。重建后的 `FVMAIN_COMPACT` 少 8 字节、gzip payload 少 9 字节，
说明 GenFds 打包层仍非字节级确定性，来源尚未完全定位。

本地留档见 `haotian-port/debug7/README.md` 与 `haotian-port/debug7/SHA256SUMS`（该目录已移至档案仓库 `qqraise/haotian-ios26-port`，本基线仓库不再保留）。

---

## 五、待补

- `EB97088E` 的真实协议名（Qualcomm 内部 GUID，公开树里查不到）
- `qcom,ice-use-hwkm` 下 UEFI 侧 bypass ICE 的具体开关（`ConfigurationMapLib` 里没有，需从 blob 反推）
- SMMU stream id `0x60` 在 UEFI 侧的映射方式

## 六、修正记录

本文件初稿有三处判断失误，均已更正：

1. **「UFS MMIO = `0x01D84000`、长度 `0x10000`」** —— 错。实机是**四段 reg**
   （`ufs_mem` / `ice` / `mcq_sqd` / `mcq_vs`），已按 DT 逐字改正。
2. **「`UFS_REGS` 基址偏了 `0x4000`，应改成 `0x01D84000`」** —— 错。
   `0x01D80000` 是**故意从 PHY 基址起算**（`ufsphy_mem` 就在那儿），
   窗口 `0x01D80000..0x01DA8000` 覆盖全部 5 段；且 K90 没有这一项也能跑通。
   驱动实际走 DALSYS 的 `HwioMap("+UFS_MEM_UFS")` 设备名表，与内存图条目名无关。
   **结论：不要动 `UFS_REGS`。**
3. **「`GpiDxe`/`GLinkDxe` 是悬空引用，应从 APRIORI 删掉」** —— 错。
   K90 同样是「APRIORI 引用、DXE.inc 注释」，属上游有意状态。**不要动。**

教训：第 2、3 条都是"看到不一致就判定是 bug"，没有先查参照实现（K90）的实际状态。
**haotian 与 K90 同 SoC、驱动二进制逐字节相同，K90 的配置就是最高置信参照 ——
判定"这是 bug"之前，先确认 K90 是不是也这样。**


