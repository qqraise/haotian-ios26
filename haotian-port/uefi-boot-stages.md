# haotian UEFI 引导层：已跑通的完整步骤

> 依据：`Mu-haotian-debug6.img`（SHA256 `66cdc0ba…`）上机屏幕日志 + 构建树实测核对。
> 屏幕终点是 `Failed to find an Operating System!` —— 这是 UEFI 引导层**成功**的标志，
> 含义是「固件完好、驱动调度完好、没有任何可引导介质」。
> 源码位置：`~/udada`，平台包 `Platforms/Xiaomi/haotianPkg`。

---

## 〇、总览：六个阶段

```
ABL (Qualcomm, 官方)
 └─ fastboot boot Mu-haotian-debug6.img        ← 不写分区，纯 RAM 启动
     └─ BootShim (112 B, 0xA7000000)            跳转，不碰异常级别
         └─ SEC     SiliciumPkg/Sec/Sec.c       内存/MMU/HOB/FV 解压      ✅
             └─ PEI  QcomPkg/Library/PlatformPeiLib  XBL HOB 交接         ✅
                 └─ DXE  DxeCore + APRIORI 链   ~90 个驱动按 depex 调度     ✅
                     └─ BDS  BdsDxe             枚举介质 → 无 OS → 报错     ✅
                         └─ （未到达）UFS LUN / XNU 载荷
```

---

## 一、镜像加载（ABL → BootShim）

| 步 | 动作 | 证据 |
|---|---|---|
| 1 | `fastboot boot` 把 2,297,856 字节镜像送进 RAM | `Sending 'boot.img' (2297 KB) OKAY` / `Booting OKAY` |
| 2 | ABL 解析 `ANDROID!` v4 头（header_size 1584，page 4096） | 与原厂 `boot.img` 逐字段一致（`kernel_size@8`、`header_size@20`、`header_version@40=4`） |
| 3 | 解 gzip，得 `BootShim.bin` 112 B + `SILICIUM_UEFI.fd` 0x300000 | `kernel_size = 2,168,892`；FD 内 `_FVH` 在偏移 40 |
| 4 | 追加 `haotian.dtb`（949,118 B，原厂 FDT） | `append_dtb = true`（`haotian.toml`） |
| 5 | BootShim 从 `0xA7000000` 跳到 FD `0xA7100000` | `FD_BASE=0xA7100000` / `FD_SIZE=0x300000`；官方 `uefi.elf` PT_LOAD `p_paddr=0xA7000000`、filesz `0x2B3000`，装得下 |
| 6 | BootShim **不触碰异常级别** | 42 行源码；Gunyah 留在 EL2，本项目按 EL1 设计（见 `el2-gunyah-strategy.md`） |

## 二、SEC 阶段（`Silicon/Silicium/SiliciumPkg/Sec/Sec.c`）

`SecMain()` 的实际执行顺序，逐条都有上机证据：

| 步 | 代码 | 结果 | 曾经卡在哪 |
|---|---|---|---|
| 1 | `PlatformInitialize()` | ✅ | — |
| 2 | `SerialPortInitialize()` → `DualSerialPortLib` | ✅ | debug5 断言于此（见下） |
| 3 | `PrintFirmwareVersion()` → `ClearFrameBuffer()` | ✅ 屏幕出字 | **debug1/2 黑屏**：`Display_Reserved` 名字不匹配，`SerialPortWrite` 静默 `return 0` |
| 4 | `InitializeDebugAgent()` + `SaveAndSetDebugTimerInterrupt()` | ✅ | — |
| 5 | `InitializeMemory()` → `LocateMemoryRegionByName("DXE_Heap")` | ✅ | **debug2 失败**：`Failed to Locate "DXE Heap"`（内存图里是 `DXE_Heap_0`） |
| 6 | `HobConstructor()` + `MemoryPeim()`（建 MMU 与内存 HOB） | ✅ | **debug3 失败**：`dump_display_region` 长度 `0x800` 非 4 KiB 对齐 → `failed to configure MMU! Status=Invalid parameter` |
| 7 | `BuildStackHob(PcdCPUCoresStackBase=0xA760D000, ...)` | ✅ | — |
| 8 | `BuildCpuHob()` / `SetBootMode(BOOT_WITH_DEFAULT_SETTINGS)` | ✅ | — |
| 9 | `PlatformPeim()`（见第三节） | ✅ | — |
| 10 | `ProcessLibraryConstructorList()` | ✅ | — |
| 11 | `DecompressFirstFv()` → 解出 `FVMAIN_COMPACT` | ✅ | — |

**debug5 的断言**：`ASSERT [DxeCore] CpuExceptionHandlerLib ... (BOOLEAN)(0==1)`，
根因是 `RingInitialize()` 里的 `AllocatePool(256 KiB)` —— SEC 用
`PrePiMemoryAllocationLib`，**没有 UEFI 堆**。同时 `gDualSerialRing` 作为库全局变量，
EDK2 里每个模块的数据段各有一份副本，驱动根本读不到生产者写的 ring。
两处都是同一个错误假设（以为库像进程一样共享状态）。改法：固定物理地址
`Log_Ring @ 0xA3900000`（256 KiB）+ `Magic` 发布屏障。

## 三、PEI 阶段（`QcomPkg/Library/PlatformPeiLib/PlatformPei.c`）

| 步 | 代码 | 结果 |
|---|---|---|
| 1 | `BuildFvHob(PcdFvBaseAddress, PcdFvSize)` | ✅ |
| 2 | `GetXblHobAddresses()` —— 从 XBL 留下的 HOB 取调度器接口与 DTB 扩展地址 | ✅ |
| 3 | `BuildXblHobs()`：`Info_Blk` 区域 → `gEfiInfoBlkHobGuid` | ✅（名字在 15 项核对清单内） |
| 4 | `gEfiShimLibraryHobGuid` / `gEfiProdmodeHobGuid`（`Prodmode = FALSE`） | ✅ |
| 5 | `gEfiSchedulerInterfaceHobGuid` + `CreateFvList()`（建 `FVLCK0..N` 锁） | ✅ |
| 6 | `gEfiDtbExtensionHobGuid` | ✅ |

## 四、DXE 阶段（`Include/APRIORI.inc` + `Include/DXE.inc`）

APRIORI 固定了头 60 余个驱动的调度顺序，之后按 depex 自由调度。已确认跑过的关键链条：

**基础设施**
```
DxeMain → PcdDxe → IortDtDxe → EnvDxeEnhanced
  → ReportStatusCodeRouter / StatusCodeHandler → RuntimeDxe
  → CpuDxe → ArmGicDxe → Metronome → TimerDxe
```

**Qualcomm SoC 服务**
```
SmemDxe → DALSYSDxe → HWIODxe → ChipInfoDxe → PlatformInfoDxe
  → HALIOMMUDxe → ULogDxe → IPCCDxe → CmdDbDxe → PwrUtilsDxe
  → NpaDxe → RpmhDxe → MailboxDxe → QcomScmiDxe → VcsDxe
  → ClockDxe → ICBDxe → ShmBridgeDxeLA → ScmDxeCompat → TLMMDxe
  → QupDxe → I2CDxe → SPMIDxe → ResetSystemRuntimeDxe → PmicDxeLa
```

**存储（本轮重点）**
```
DiskIoDxe → PartitionDxe → EnglishDxe
  → SdccDxe → UFSDxe          ← 排在 APRIORI 第 43 行，驱动已装
  → EnhancedFatDxe
```
> ⚠️ `UFSDxe` **已调度**，但屏幕没有任何 UFS LUN 被识别的迹象 —— 这是 UFS 侧的第一个待查点。

**其余**
```
TzDxeLA → VariableRuntimeDxe → DDRInfoDxe → FeatureEnablerDxe
  → PILProxyDxe → PILDxe → SPSSDxe → GLinkDxe
  → WatchdogTimer → SecurityStubDxe → EmbeddedMonotonicCounter
  → RealTimeClockRuntimeDxe → PrintDxe → DevicePathDxe → CapsuleRuntimeDxe
  → HiiDatabaseDxe → BdsDxe
  → SPIDxe → PmicGlinkDxe → UsbPwrCtrlDxe → QcomChargerDxeLa → ChargerExDxe
```

**USB（本轮修好顺序）**
```
UsbfnDwc3Dxe (装 UsbfnIo F4E5C7D0-…)
  → UsbDeviceDxe (装 UsbDevice D9D9CE48-…)
    → UsbConfigDxe (需 ChipInfo B0760469-… + UsbfnIo；装 QcomUsbConfig E722B03F-…)
      → UsbInitDxe (调 UsbInitStartController：时钟 / PHY / 控制器模式)
        → UsbCdcAcmDxe (depex: gEfiUsbDeviceProtocolGuid AND gQcomUsbConfigProtocolGuid)
```
> **USB 掉线的根因就在这里**：debug4 把 `UsbCdcAcmDxe` 放在 `UsbDeviceDxe` 之后，
> 它的 depex 只有 `gEfiUsbDeviceProtocolGuid`（`UsbDeviceDxe` 一装即满足），
> 于是在 `UsbInitDxe` 启动控制器**之前**就调 `Start()` 失败；DWC3 已被 `UsbfnDwc3Dxe`
> 声明占用却无人驱动 → **整机从 USB 消失**。这解释了此前每一次进 UEFI 手机都掉线。
> 修法是用依赖而非文件位置表达顺序（DXE dispatcher 不保证 FDF 顺序）。
> 编译产物 `UsbCdcAcmDxe.depex` 实测：`02`(TRUE) → `D9D9CE48…` → `E722B03F…` → `05`(AND) → `08`(END)。

**显示与控制台**
```
SimpleFbDxe          ← USE_CUSTOM_DISPLAY_DRIVER=0，直接用 ABL 留下的 splash framebuffer，不做 DSI 初始化
GpiDxe → UCDxe → RNGDxe
SimpleTextInOutSerial → ConPlatformDxe → ConSplitterDxe → GraphicsConsoleDxe
RscDxe
```

**FDF 末尾追加**
```
RamManagerDxe   遍历内存图把 Conv 区域交给 UEFI（与条目名无关，所以 DXE_Heap_Tail 照常可用）
SmBiosDxe / AcpiTables
```

## 五、BDS 阶段（`MdeModulePkg/Universal/BdsDxe`）

屏幕日志最后几行的含义：

| 屏幕输出 | 含义 |
|---|---|
| `USB Storage ...` | `UsbMassStorageDxe` / `UsbMsdDxe` 已装，USB 主机侧枚举流程在跑 |
| `USB boot desired, but no USB devices found` | BDS 尝试 USB 引导，但当前没有可引导 USB 介质（正常） |
| `No handles survived filtering!` | BDS 的 `BootOrder` 过滤后没有留下任何可引导 handle（正常） |
| `Failed to find an Operating System!` | **引导层成功的终点** |

## 六、本轮确认到的边界

**已确认跑通**：ABL 交接 → BootShim → SEC（内存/MMU/HOB/FV 解压）→ PEI（XBL HOB）→
DxeCore → ~90 个 DXE 驱动按 depex 调度 → BDS 枚举 → 干净报错。

**尚未确认**：
1. **USB CDC-ACM 未在 Windows 枚举**。设备管理器里没有 `haotian UEFI Log` / COM 口。
   屏幕日志里也**没有出现**任何 `haotian CDC-ACM:` 行 —— 既没有
   `no EFI_USB_DEVICE_PROTOCOL`、也没有 `Start failed`、也没有 `gadget up`。
   这意味着驱动可能根本没被调度到，或它的日志走的是 ring（而 ring 只能靠它自己排空，
   屏幕那路看不到）。**这是下一轮上机的第一个观测点。**
2. **UFS 未识别到任何 LUN**。`UFSDxe` 已在 APRIORI 里调度，但屏幕无相关成功迹象。
3. **无 ESP**。haotian 的 LUN0 只到 `sda34`，dada 的 `UefiTraceDxe` 挂 `sda35`，
   所以 UEFI 侧的落盘诊断这一轮写不出去。
4. `CurrentEL=` 那行没被读到（loader 才有，UEFI 阶段不打），Gunyah/EL1 假设仍未实测。

## 七、历次上机对照表

| 镜像 | SHA256 | 改动 | 屏幕结果 |
|---|---|---|---|
| `Mu-haotian.img` | `202e7408…` | RELEASE 首版 | 黑屏（Null 库，无日志） |
| `debug` | `2fb5c187…` | 改 DEBUG | 仍黑屏（`Display_Reserved` 名不对） |
| `debug2` | `2b91f1d7…` | 内存图改名 `Display_Reserved` | 出字：`Failed to Locate "DXE Heap"` |
| `debug3` | `ce2dbe26…` | `DXE_Heap_0/_1` → `DXE_Heap`/`_Tail` | 出字：MMU 非页对齐 |
| `debug4` | `e5b2ba9d…` | 对齐修复 + 加 CDC-ACM（顺序错） | 整机从 USB 消失 |
| `debug5` | `1de45226…` | depex 修顺序，ring 用堆+库全局 | `ASSERT [DxeCore] ... (0==1)` |
| **`debug6`** | **`66cdc0ba…`** | ring 改固定物理地址 `Log_Ring` | **`Failed to find an Operating System!`** ✅ |

## 八、三条反复踩到的教训

1. **`LocateMemoryRegionByName` 用 `AsciiStriCmp`** —— 区分大小写、无模糊匹配。
   内存图条目名必须与代码里查的名字**逐字符一致**。凡是从设备树标签或切分逻辑生成的名字，
   都要对照代码核一遍。已系统性核对 15 项：
   `FD_Reserved` · `Info_Blk` · `SMMU` · `Display_Reserved` · `DXE_Heap` · `UEFI_Stack` ·
   `SEC_Heap` · `Sched_Heap` · `FV_Region` · `MMU_PageTables` · `Log_Buffer` · `IMEM_Base` ·
   `IMEM_Cookie_Base` · `Kernel` · `DBI_Dump`
2. **EDK2 的库不能跨模块共享状态** —— 数据段每个模块一份副本。要共享只能靠固定物理地址。
3. **SEC 阶段禁用任何堆分配** —— 只有 `PrePiMemoryAllocationLib`。

## 九、下一步（UFS 侧并行推进）

1. 确认 `UFSDxe` 是否真的跑起来、是否报过错 —— 需要一条能拿到完整日志的通道（CDC-ACM 或落盘）。
2. 核对 `ConfigurationMapLib.c` 里 UFS 相关项（`EnableUfsIOC` 等）是否与 haotian 的 XBL config map 一致。
3. 核对内存图 `UFS_REGS @ 0x01D80000 + 0x28000` 是否与 haotian DT 的 UFS 控制器 `reg` 吻合。
4. 确认 ICE（内联加密）是否启用 —— 若启用，UEFI 侧不 bypass 会读到密文。
5. 划一个 ESP 或改用 `oops` 分区（16 MiB）做落盘诊断。
