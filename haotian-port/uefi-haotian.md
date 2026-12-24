# uefi-haotian：Mu-Silicium 移植到小米 15 Pro

**状态：已构建出可启动镜像，尚未上机。**

|        |                                                                            |
| ------ | -------------------------------------------------------------------------- |
| 产物     | `D:\haotian-uefi\Mu-haotian.img`（虚拟机 `~/udada/Mu-haotian.img`）             |
| 大小     | 2,183,168 字节                                                               |
| SHA256 | `202e740811e514a1b7e563d5cccc927a8d48267e564916e4383f105e10ccb155`         |
| 构建     | `python build_uefi.py -d haotian -r RELEASE`，28 秒，51 个镜像通过校验               |
| 工具链    | edk2-pytool-extensions 0.31.4 / edk2-pytool-library 0.23.18 / clang 21.1.8 |

## 〇、代码血缘：为什么会出现「一加 13」（dodge）

基底选型**没有变**：代码基底是 `hakios-arm64e-dada`（小米 15），工程方法参照 `hackios-redmi-k90-annibale`（K90）。一加 13 不是被选进来的，而是**上游 Mu-Silicium 的既有事实**：

```
Mu-Silicium / Platforms/OnePlus/dodgePkg   ← 一加 13，SM8750 首发板，Binaries 的真正源头
        │  Binaries/dodge 逐字节相同（diff -rq 无输出）
        ▼
Platforms/Xiaomi/dadaPkg                   ← 小米 15，7Night-kqx/uefi-dada
        │  fork，替换板级项
        ▼
Platforms/Xiaomi/haotianPkg                ← 本项目
```

2026-12-07 实测核对（虚拟机 `~/udada`）：

| 核对项                                     | 结果                                            |
| --------------------------------------- | --------------------------------------------- |
| `ConfigurationMapLib.c` haotian vs dada | md5 `5313d35f…` **完全相同**                      |
| `ConfigurationMapLib.c` dada vs dodge   | 只差一行：`EnableLogFsSyncInRetail` `0x1` vs `0x0` |
| `Binaries/haotian` vs `Binaries/dada`   | `diff -rq` 无输出                                |
| `Binaries/dada` vs `Binaries/dodge`     | `diff -rq` 无输出                                |

**K90 也是同一血统**：`iola1999/hackios-mu-silicium`（`k90-port` 分支）的 `annibalePkg` 里，`ConfigurationMapLib.c` 与 dodge **逐字节相同**，连 `annibale.dsc` 的 SMBIOS 都还写着一加 13 的型号（`13` / `CPH2653` / `23893`），`PcdSmbiosSystemManufacturer` 仍是 `"OnePlus"`——K90 作者也没改。所以一加 13 的痕迹在三条线上都在，不是 haotian 独有。

结论：**haotian 的 ConfigurationMapLib 不是「误用一加 13」**，而是与已跑通 iOS 26 的 K90 走完全相同的上游继承路径。要不要改板级项（`SecurityFlag`、`DRAM_CLK_PERIOD_ADDR` 等）取决于上机后 UFS 能不能起来，与机型选择无关。

顺带核到的 K90 侧事实（`k90-port` 分支，3139 条树）：

- `annibale.toml`：`FD_BASE=0xA7100000`、`FD_SIZE=0x300000` —— 与 haotian **完全一致**，第三次交叉印证。
- `annibale.dsc`：`USE_CUSTOM_DISPLAY_DRIVER = 0`、`PcdCPUCoresStackBase = 0xA760D000`、`SOC_TYPE = 0` —— 与 haotianPkg 逐项相同。
- `annibalePkg/RawFiles/` 只有 `Panel_xiaomi_p11_42_0d_0a_dsc_cmd.xml` 一份；`Include/RAW.inc` 却引用了 90+ 个 `Binaries/annibale/RawFiles/Panel_*.xml`。
- `annibale.fdf` 里 `AcpiTables` 同样是被注释掉的。

## 一、镜像结构（逐字节核过）

```
ANDROID!  header v4, header_size 1584, page 4096
  kernel_size = 2,168,892
  ramdisk_size = 5                    <- Resources/ramdisk，内容就是 "dummy"
  kernel = gzip(BootShim 112 B + SILICIUM_UEFI.fd 0x300000)  = 1,219,774 B
         + haotian.dtb                                     =   949,118 B
```

- `FD_BASE = 0xA7100000`、`FD_SIZE = 0x300000`，与 `uefi-dada` 的 `dada.toml` 完全一致。
- 官方 `uefi.elf` 的 PT_LOAD 是 `p_paddr = 0xA7000000`、长度 `0x2B3000`；BootShim 占 `0xA7000000` 起的 1 MiB，FD 从 `0xA7100000` 起 3 MiB，装得下。
- **头布局与原厂 `boot.img` 逐字段一致**（`kernel_size@8`、`header_size@20=1584`、`header_version@40=4`）。原厂那个肯定能被 ABL 接受，所以这个也能。

## 二、怎么做的

### 1. 取齐源码（这台虚拟机连不上 github.com）

`git clone` 走不通（DNS 把 github.com 解析成错误 IP），只有 `api.github.com` 和 `codeload.github.com` 可达。所以全部改成：

- submodule 的固定 SHA 从 `GET /repos/{repo}/git/trees/{ref}?recursive=1` 读（type=commit 的条目）。
- 内容从 `codeload.github.com/{repo}/tar.gz/{sha}` 取。
- 发布资产（basetools / OneCrypto）用 `api.github.com/.../releases/assets/{id}` + `Accept: application/octet-stream`，它会重定向到 `objects.githubusercontent.com`，**sha256 与描述文件里的值一致**。

工具：`tools/gh-submods.py`、`tools/fetch-submods.sh`、`tools/fetch-nested.py`、`tools/seed-extdeps.py`。

三层依赖都要处理：

| 层                | 内容                                                                                                                                                                                                        |
| ---------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| uefi-dada 自身     | 6 个 submodule：`Binaries`、`Common/Mu`、`Common/Mu_OEM_Sample`、`Mu_Basecore`、`Silicium-ACPI`、`openssl`                                                                                                       |
| Mu_Basecore 内部   | 9 个嵌套 submodule；构建需要 `MipiSysTLib/mipisyst`、`BaseFdtLib/libfdt`、`BrotliCustomDecompressLib/brotli`、`RegularExpressionDxe/oniguruma`、`SpdmLib/libspdm`；跳过 `BrotliCompress/brotli`（用预编译 basetools）和三个单元测试框架 |
| edk2toolext 外部依赖 | `Mu-Basetools`、`mu_nasm`、`onecrypto-bin`，手动落盘到 `<描述文件目录>/<name>_extdep/` 并写 `extdep_state.yaml`                                                                                                           |

外部依赖这一步值得记一笔：`verify()` 只检查 `extdep_state.yaml` 里的 `version`，所以**校验很好糊弄，但工具必须真的在**。`GenericShellWrapper` 根本不读 `EDK_TOOLS_BIN`，它只找 `BaseTools/Source/C/bin/<cmd>`——所以预编译包和源码构建两条路都走得通。

`pip` 需要先 `apt-get install python3-pip python3-venv`（Ubuntu 26.04 / Python 3.14 默认没 pip），依赖装在 `~/uefi-venv`。

### 2. fork dadaPkg → haotianPkg

`tools/fork-haotian.py` 做的。dada 是最近的参照：同厂、同 SoC（SM8750 / sun）、同 HyperOS 代。SoC 级的东西全部照抄，只有板级项替换，而且每一条都有实机或官方固件的依据：

| 项                            | dada                      | haotian                             | 依据                                                                                                                                    |
| ---------------------------- | ------------------------- | ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `FD_BASE` / `FD_SIZE`        | `0xA7100000` / `0x300000` | 不变                                  | 官方 `uefi.elf` 的 PT_LOAD                                                                                                               |
| 帧缓冲                          | 1200×2670                 | **1440×3200**                       | `wm size` = 1440x3200；DT 面板 width/height；编译产物 `_PCD_VALUE_PcdFrameBufferWidth 1440U`                                                  |
| SMBIOS                       | 15 / dada / 24129PN74C    | **15 Pro / haotian / 2410DPN6CC**   | `ro.product.model`                                                                                                                    |
| `PLATFORM_GUID`              | …2A5E                     | …2A5F                               | 避免与 dada 冲突                                                                                                                           |
| `MemoryMapLib`               | dada 的                    | **`tools/gen-memmap.py` 生成的 80 条**  | `haotian.dtb` 的 `reserved-memory` + dada 的 UEFI 内部窗口                                                                                  |
| `FdtBlob` / `Resources/DTBs` | dada 原厂 FDT 966 KB        | **haotian 原厂 FDT 949 KB**           | `adb exec-out su -c 'cat /sys/firmware/fdt'`                                                                                          |
| `Binaries`                   | `Binaries/dada`           | **`Binaries/haotian`**（dada 的逐字节拷贝） | `diff -rq dada dodge` 无输出，dada 本身又是 dodge 的拷贝                                                                                         |
| `PmicKeysDxe`                | —                         | **未改**                              | haotian DT 里 `pm8550@1/pinctrl@8800/key_vol_up` 的 `pins = "gpio6"`，`pmk8550@0/pon_hlos@1300` 的 pwrkey=bit7 / resin=bit6，与驱动里硬编码的值逐个吻合 |
| `SOC_TYPE`                   | 0（SM8750-AB）              | 不变                                  | `qcom,msm-id` 与 dada **完全相同**                                                                                                         |
| `PcdCPUCoresStackBase`       | `0xA760D000`              | 不变                                  | 生成的内存图里 `UEFI_Stack` 就在 `0xA760D000`                                                                                                  |
| DSDT OEM ID                  | `DADA    `                | **`HAOTIAN `**                      | `iasl -ve -tc DSDT.asl` 重编，353 字节，0 错误                                                                                                |
| `UefiTraceDxe` IMEM 宏        | `DADA_IMEM_*`             | `HAOTIAN_IMEM_*`（**值不变**）           | DT `qcom,msm-imem@14680000`，4 KiB；`0xA20+0x5E0` 正好到顶，且高于所有已有子节点（最高 `sys_dbg@af8`）                                                     |
| UniXNU / DarwinBoot          | 有                         | **移除**                              | `build_uefi.py` 只认 Mu-Silicium 自己的 PACKAGES_PATH，看不到那两个包；第一轮 bring-up 只需要 Mu-Silicium 本身                                              |

### 3. 构建

```bash
cd ~/udada
mkdir -p Build          # 关键：让 prepare_uefi_environment 跳过 --setup/--update
~/uefi-venv/bin/python build_uefi.py -d haotian -r RELEASE
```

`Build/` 预建这一步是必须的：`--setup`/`--update` 会跑 `git submodule update` 和 `git pull`，而这棵树没有 `.git`、github.com 也不通。

## 三、已验证

- FD 大小 `0x300000`；`BootShim.bin`（112 字节）确实拼在 FD 之前再 gzip；`_FVH` 在 FD 偏移 40。
- `FVMAIN.Fv` 里能搜到 `Haotian based on SM8750`（说明 FdtBlob 换成了 haotian 的），以及内存图条目 `DXE_Heap_0`、`hwfence`、`gunyah_hyp_region`、`UEFI_Stack`、`FD_Reserved`。
- `_PCD_VALUE_PcdFrameBufferWidth = 1440U`。
- boot 头布局与原厂 `boot.img` 一致。
- 本地 `D:\haotian-uefi\Mu-haotian.img` 的 SHA256 与虚拟机一致。

## 四、没验证 / 风险

1. **`ConfigurationMapLib` 板级项未核**（dada = dodge，且 K90 跑通 iOS 26 用的是同一份，见 §〇）。它给 QcomPkg 驱动提供 `MaxCoreCount`、`EnableUfsIOC`、`SecurityFlag`、`DRAM_CLK_PERIOD_ADDR` 之类。同 SoC 的项应该没问题，但板级项没逐条对着 haotian 的 ABL/XBL 核过。UFS 起不来最可能栽在这里。
2. **没有 ESP**。haotian 的 LUN0 只到 `sda34`，而 dada 的 `UefiTraceDxe` 挂的是 `sda35`。所以 UEFI 侧的落盘诊断（trace / memmap / IMEM dump）这一轮**写不出去**。要么之后缩 userdata 划一个 ESP，要么改用 `oops` 分区（`sda24`，16 MiB，mtdoops 已在用）。
3. **`USE_CUSTOM_DISPLAY_DRIVER = 0`** → 走 `SimpleFbDxe`，直接用 ABL 留下的 splash framebuffer，**不做 DSI 初始化**。好处是第一轮点亮不依赖面板；坏处是 `panel-init-sequence.md` 那 221 个包这一轮用不上。
4. **Gunyah 按 EL1 设计，未实测**。loader 第一屏会打 `CurrentEL=%x`，读到 1 就说明 `gunyah_hyp_region` 那 18 MiB 要不要还回去已经有答案。
5. **GOP / UFS 用的是 `Binaries/dodge` 的二进制驱动**（`Binaries/haotian` 是它的逐字节拷贝，见 §〇），不是 haotian 自己的。K90 同理。

## 五、第一次上机（2026-12-07 20:02）—— 黑屏

设备通过 USB 直连（无线调试 `192.168.X.210` 已不可达，本机在 `192.168.X.20`，跨网段）。

```
$ fastboot getvar product       → haotian
$ fastboot getvar unlocked      → yes
$ fastboot getvar current-slot  → b
$ fastboot boot Mu-haotian.img
  Sending 'boot.img' (2132 KB)  OKAY [  0.054s]
  Booting                       OKAY [  0.202s]
```

**结果：黑屏，USB 完全掉线。**

判断依据（这是"跑起来了"而非"没加载"的证据）：

- `Android Bootloader Interface`（`VID_18D1&PID_D00D`）在 `fastboot boot` 后从设备管理器消失，说明 ABL 确实把控制权交给了我们的镜像。
- 之后 60 秒轮询，`fastboot devices` / `adb devices` 都为空；USB 上只剩联想键鼠（`VID_17EF`）。设备没有回落到 fastboot，也没有进 Android。
- 所以是 UEFI 起来后卡在某个阶段，既没点亮屏，也没把 USB 枚举起来。

**根因（已定位）：RELEASE 构建把日志全丢了。**

`SiliciumPkg.dsc.inc:161-167` 按 TARGET 二选一：f

```
!if $(TARGET) == DEBUG
  SerialPortLib|SiliciumPkg/Library/FrameBufferSerialPortLib/FrameBufferSerialPortLib.inf
  DebugLib|MdePkg/Library/BaseDebugLibSerialPort/BaseDebugLibSerialPort.inf
!else
  SerialPortLib|MdePkg/Library/BaseSerialPortLibNull/BaseSerialPortLibNull.inf
  DebugLib|MdePkg/Library/BaseDebugLibNull/BaseDebugLibNull.inf
!endif
```

第一次构建用的是 `-r RELEASE`，于是 `SerialPortLib` = Null、`DebugLib` = Null。`FrameBufferSerialPortLib` 的作用是**把 DebugPrint 直接画到 framebuffer 上**——关掉它，黑屏时就没有任何可见输出，等于蒙眼启动。已实测确认：

|         | `Build/.../AARCH64/SiliciumPkg/Library/` 里的 SerialPortLib | `MdePkg/Library/` 里的 DebugLib |
| ------- | --------------------------------------------------------- | ----------------------------- |
| RELEASE | **（空）**                                                   | `BaseDebugLibNull`            |
| DEBUG   | **`FrameBufferSerialPortLib`**                            | **`BaseDebugLibSerialPort`**  |

### 补救：DEBUG 构建

```bash
cd ~/udada && ~/uefi-venv/bin/python build_uefi.py -d haotian -r DEBUG
```

28 秒，51 个镜像通过校验。产物：

|        |                                                                    |
| ------ | ------------------------------------------------------------------ |
| 虚拟机    | `~/udada/Mu-haotian.img`（已被 DEBUG 覆盖）                              |
| 本地     | `D:\haotian-uefi\Mu-haotian-debug.img`                             |
| 大小     | 2,293,760 字节（比 RELEASE 大 110 KB，多出的就是日志代码）                         |
| SHA256 | `2fb5c187121e7de0987837369deee6c6344d6b01b964e8c95b4eb7eeb965fb01` |

RELEASE 版 `Mu-haotian.img`（SHA256 `202e7408…`）保留在本地未动。

`tools/vmssh.py --get` 在 Git Bash 下必须加 `MSYS_NO_PATHCONV=1`，否则 `/home/tomid/...` 会被改写成 `C:/Program Files/WorkBuddy/.../home/tomid/...` 拉回 0 字节。

### 第二次上机（20:38）：仍然黑屏 —— 找到真正的根因

DEBUG 版 `Mu-haotian-debug.img`（SHA256 `2fb5c187…`）启动后**依旧黑屏**。这排除了"只是没日志"的可能，于是追到 `FrameBufferSerialPortLib` 内部：

```c
// FrameBufferSerialPortLib.c:220
GetFrameBufferMemory (OUT EFI_PHYSICAL_ADDRESS *Base, OUT UINT64 *Length)
{
  EFI_MEMORY_REGION_DESCRIPTOR FbRegion;
  LocateMemoryRegionByName ("Display Reserved", &FbRegion);   // 试 "Display Reserved"
  LocateMemoryRegionByName ("Display_Reserved", &FbRegion);   // 再试 "Display_Reserved"
  if (!FbRegion.Address && !FbRegion.Length) {
    return EFI_NOT_FOUND;
  }
  ...
}

// FrameBufferSerialPortLib.c:243
SerialPortWrite (...)
{
  Status = GetFrameBufferMemory (&FbBase, &FbLength);
  if (EFI_ERROR (Status)) {
    return 0;                       // ← 静默丢弃，一个字节都不写
  }
  ...
}
```

而 `LocateMemoryRegionByName`（`MemoryMapHelperLib/MemoryMapHelper.c:23`）用 `AsciiStriCmp` 比较，**区分大小写、无模糊匹配**。

问题出在我生成的内存图：haotian 的设备树把这个节点叫 `splash_region`，生成器照抄了设备树标签，于是内存图里是：

```c
{"splash_region", 0xFC800000, 0x02B00000, ...}   // 名字不对
```


而 dada 的原始条目叫 `Display_Reserved`。两者**地址和长度完全相同**，只有名字不同 —— 所以 `LocateMemoryRegionByName` 找不到，`GetFrameBufferMemory` 返回 `EFI_NOT_FOUND`，`SerialPortWrite` 直接 `return 0`。

**结论：即使换成 DEBUG 构建，日志也写不到屏幕上。** 这才是两次黑屏的共同根因；RELEASE 丢日志只是叠加在上面的第二层问题。

设备树实证（`dtc -I dtb -O dts Resources/DTBs/haotian.dtb`）：

```
splash_region {
    label = "cont_splash_region";
    reg = <0x00 0xfc800000 0x00 0x2b00000>;   // 与 dada 的 Display_Reserved 逐字节相同
};
```

### 修正

内存图条目改名（地址长度不动）：

```c
{"Display_Reserved", 0xFC800000, 0x02B00000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK_XN},
```

生成器 `tools/gen-memmap.py` 同步加了 `DT_NAME_OVERRIDE = {"splash_region": "Display_Reserved"}`，并把理由写进注释 —— 否则下次重新生成又会退回设备树标签。本地 `haotian-port/MemoryMapLib.c` 一并改好。

重新构建（`build_uefi.py -d haotian -r DEBUG`，29 秒，51 镜像通过），镜像内 `strings` 校验：`Display_Reserved` 出现 2 次，`splash_region` 已消失。

|        |                                                                    |
| ------ | ------------------------------------------------------------------ |
| 本地     | `D:\haotian-uefi\Mu-haotian-debug2.img`                            |
| 大小     | 2,293,760 字节                                                       |
| SHA256 | `2b91f1d7be385e3380b79bb915a44fbfd74b89be813d4e14556770e9a6f1b4d1` |

历史镜像保留：`Mu-haotian.img`（RELEASE，`202e7408…`）、`Mu-haotian-debug.img`（DEBUG 未修正名，`2fb5c187…`）、`Mu-haotian-debug2.img`（仅修 `Display_Reserved`，`2b91f1d7…`）、`Mu-haotian-debug3.img`（修 `DXE_Heap`，`ce2dbe26…`）、`Mu-haotian-debug4.img`（修 MMU 对齐 + 加 CDC-ACM，但驱动顺序错，`e5b2ba9d…`）、`Mu-haotian-debug5.img`（修顺序，但 ring 用堆+库全局，`1de45226…`）。

### 第三次上机（20:43）：屏幕日志出来了 —— 同一个 bug 的第二次犯

`Mu-haotian-debug2.img`（`Display_Reserved` 已修正）启动后，**屏幕终于有文字了**：

```
Failed to Locate "DXE Heap" Memory Region!
```

这是 `SiliciumPkg/Sec/Sec.c:71` 的报错。查 `Sec.c` 发现它和帧缓冲是**完全同一类问题**：

```c
// Sec.c:55 InitializeMemory()
LocateMemoryRegionByName ("DXE Heap", &UefiMemoryRegion);
LocateMemoryRegionByName ("DXE_Heap", &UefiMemoryRegion);
if (UefiMemoryBase == 0 && UefiMemorySize == 0) {
  DEBUG ((EFI_D_ERROR, "Failed to Locate \"DXE Heap\" Memory Region!\n"));
  return EFI_NOT_FOUND;          // ← SecMain 拿到错误直接 return，固件到此为止
}
```

而我生成的内存图里是 `DXE_Heap_0` / `DXE_Heap_1` —— 因为 `DXE_Heap` 被 haotian 的 `hwfence-shmem`（`no-map`，2.9 MiB @ `0xD4E23000`）从中间切开，`gen-memmap.py` 给每个碎片加了 `_%d` 后缀。`LocateMemoryRegionByName` 用 `AsciiStriCmp`（区分大小写、无模糊匹配），`DXE_Heap_0` 匹配不上 `DXE_Heap`。

`InitializeMemory()` 是 SEC 阶段最早的一步，失败即 `return` —— 这就是之前"黑屏但设备确实在跑"的原因：banner 之后的日志一条都出不来。

#### 修正

`DXE_Heap` 主段（`0xB90C0000` + 445 MiB，起点与 dada 逐字节一致）改名回 `DXE_Heap`；hwfence 之后的 20 MiB 尾巴改名 `DXE_Heap_Tail`（不能叫 `DXE_Heap`，否则 Sec.c 可能取错；也不能带 `_1`）。`RamManagerDxe` 是遍历内存图把 `Conv` 区域交给 UEFI，与名字无关，所以尾巴照常可用。

`tools/gen-memmap.py` 的碎片命名规则同步改掉：**第一个碎片保留原名**，其余用 `_Tail`，并把理由写进注释。

#### 系统性核对（避免第三次犯）

把 Qualcomm/Silicium 路径上所有 `LocateMemoryRegionByName` 需要的名字逐个核对，15 项全部就位：

`FD_Reserved` · `Info_Blk` · `SMMU` · `Display_Reserved` · `DXE_Heap` · `UEFI_Stack` · `SEC_Heap` · `Sched_Heap` · `FV_Region` · `MMU_PageTables` · `Log_Buffer` · `IMEM_Base` · `IMEM_Cookie_Base` · `Kernel` · `DBI_Dump`

镜像内 `strings` 校验：`DXE_Heap` / `DXE_Heap_Tail` / `Display_Reserved` 在，`DXE_Heap_0` / `DXE_Heap_1` / `splash_region` 已消失。

| | |
|---|---|
| 本地 | `D:\haotian-uefi\Mu-haotian-debug3.img` |
| 大小 | 2,293,760 字节 |
| SHA256 | `ce2dbe268c9ad298ff5d49a2eebee2fc9f6f77a2b578d739a0217fb7826df5b2` |

#### 关于「通过 USB 读日志」

查过了，现成组件走不通：

- `Binaries/dodge/QcomPkg/Drivers/SerialPortDxe` 是 **UART** 驱动（需要硬件串口线），不是 USB。
- 树里**没有** USB CDC-ACM 串口驱动，只有 `UsbCdcEcm` / `UsbCdcNcm`（网卡类）。
- `DXE.inc` 里 USB 侧驱动其实都编进去了（`UsbfnDwc3Dxe` / `UsbBusDxe` / `UsbDeviceDxe` / `UsbInitDxe` / `UsbConfigDxe` / `UsbPwrCtrlDxe`）—— 这也解释了为什么设备一进 UEFI 就从 USB 掉线：DWC3 被 `UsbfnDwc3Dxe` 接管了，但没有可用的输出通道。

要做 USB 日志得自己写一个 CDC-ACM gadget 驱动（你说可以写串口驱动，这条路可行），但那是后面的事。现在屏幕日志已经能用，是最快的反馈渠道。

### 第四次上机（20:54）：MMU 页对齐 —— `dump_display_region`

过了 `InitializeMemory()` 之后，屏幕报：

```
update region Mapping Region start: 0x81cf4000 or region length: 0x800 are not page aligned!
failed to configure MMU! Status=Invalid parameter
```

`ArmMmuLibCore.c:518` 硬性要求起始和长度都 4 KiB 对齐：

```c
if (((RegionStart | RegionLength) & EFI_PAGE_MASK) != 0) {
  DEBUG ((DEBUG_ERROR, "%a RegionStart: 0x%llx or RegionLength: 0x%llx are not page aligned!\n", ...));
  return EFI_INVALID_PARAMETER;
}
```

全表扫描后**只有一条**不合格：

```
dump_display_region  addr=0x81CF4000 len=0x800  addr%4K=0  len%4K=2048
```

设备树里它是 2 KiB 的 `no-map` 节点（`compatible = "xiaomi,dump_display"`，小米专有），dada 完全没有这一条——是生成器照抄设备树带进来的。

前一条 `aop_tme_uefi_merged_re` 正好结束在 `0x81CF4000`，后一条 `smem_region` 从 `0x81D00000` 起，中间 30 KiB 空隙，所以扩到 `0x1000` 不碰任何邻居。改后 80 条全部对齐。

`tools/gen-memmap.py` 加了通用对齐步骤（向上取整到页边界，**并在扩宽前校验不会压到邻居**，冲突就直接 `sys.exit` 报错而不是静默重叠）。

### USB CDC-ACM 日志通道（20:55）

屏幕日志能用了，但读屏有三个硬伤：文字会滚走、没法机器读、framebuffer 映射之前的输出直接丢。所以按你的要求做了 USB CDC-ACM。

**为什么是库不是驱动**：SEC/PEI 远早于 DXE，驱动抓不到那段——而那恰恰是解释启动失败的部分（这轮 `DXE Heap` 和 MMU 两个错都出在 SEC）。`SerialPortLib` 会被链进每个模块，所以做成包装库替换它：

```
DualSerialPortLib (SerialPortLib 类，SEC 起就生效)
   ├─→ FrameBufferSerialPortLibImpl  → 面板，行为与上游逐字节一致
   └─→ 共享 ring (256 KiB)           → UsbCdcAcmDxe 起来后经 CDC-ACM 排空
```

主机还没连上时输出先攒在 ring 里，gadget 一枚举就补发——这是关键：早期 SEC/PEI 日志不会因为主机晚连而丢。

新增文件：

| 文件 | 作用 |
|---|---|
| `haotian-port/DualSerialPortLib/DualSerialPortLib.c` | 包装库，双路输出 |
| `haotian-port/DualSerialPortLib/FrameBufferSerialPortLibImpl.c` | 用宏把上游入口改名后 `#include` 原文件，避免同名符号冲突 |
| `haotian-port/DualSerialPortLib/{DualSerialPortLib,FrameBufferSerialPortLibImpl}.inf` | 两个库类 |
| `haotian-port/UsbCdcAcmDxe/UsbCdcAcmDxe.c` | CDC-ACM gadget，排空 ring |

VID `0x18D1`（与 fastboot 同厂）/ PID `0xD00B`（避开 fastboot 的 `0xD00D`）。主机侧：Linux/macOS 认 `/dev/ttyACM0`，Windows 走 usbser.sys 的 `COMx`，115200 8N1。

三个实现要点：

- **端点索引不是硬件端点号**。`EFI_USB_DEVICE_PROTOCOL` 按端点在描述符表里的出现顺序寻址，所以 `HAOTIAN_EP_NOTIFY_IN=0` / `BULK_OUT=1` / `BULK_IN=2` 必须和描述符顺序绑定。
- **`EFI_USB_STRING_DESCRIPTOR.String[1]` 是柔性数组**，直接初始化多个字符会触发 `-Wexcess-initializers`。改用显式字节结构体构造，`bLength` 必须与字节数精确相等，否则主机会静默拒认。
- **上游头文件自相矛盾**：`EFIUsbDevice.h` 先引 `IndustryStandard/Usb.h` 再引 `Protocol/EFIUsbEx.h`，而后者重复定义了 `USB_BOS_DESCRIPTOR` / `USB_INTERFACE_ASSOCIATION_DESCRIPTOR` / `USB_DESC_TYPE_BOS` / `USB_DESC_TYPE_INTERFACE_ASSOCIATION`（结构不同、枚举同值）。改名宏无效（两边一起改还是冲突）。做法是预定义 `__USB_EX_H__` 屏蔽 `EFIUsbEx.h`，让 `Usb.h` 保持权威，并在本地补上 `EFIUsbDevice.h` 唯一需要的 `EFI_USB_DEVICE_QUALIFIER_DESCRIPTOR`。**没有改上游共享头**——那会影响所有 QcomPkg 使用者，而问题只有这个驱动有。

接线（`tools/patch-dsc-serial.py`，DSC 里要写字面量 `$(TARGET)`，所以用脚本而非 heredoc）：

```
haotian.dsc [LibraryClasses]
  !if $(TARGET) == DEBUG
    SerialPortLib|haotianPkg/Library/DualSerialPortLib/DualSerialPortLib.inf
    FrameBufferSerialPortLibImpl|haotianPkg/Library/DualSerialPortLib/FrameBufferSerialPortLibImpl.inf
  !endif

haotian.dsc [Components]
  haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf

Include/DXE.inc   （必须排在 UsbDeviceDxe 之后，depex 是 gEfiUsbDeviceProtocolGuid）
  INF haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf
```

RELEASE 保持 `BaseSerialPortLibNull`——出货镜像不该带调试 gadget。

构建：**52 个镜像通过校验**（比之前多 1 个，即 `UsbCdcAcmDxe.efi`）。`FVMAIN.Fv` 里能搜到驱动的四条日志串，`Ffs/` 下有 `B2E6F4A8…UsbCdcAcmDxe`。

| | |
|---|---|
| 本地 | `D:\haotian-uefi\Mu-haotian-debug4.img` |
| 大小 | 2,297,856 字节 |
| SHA256 | `e5b2ba9dceffc24cc8d907c506349f5a1aeb6aa83e43354923851364880d560f` |

镜像内校验：`DXE_Heap` ×2、`DXE_Heap_Tail` ×1、`Display_Reserved` ×2、`dump_display_region` ×1；`splash_region` / `DXE_Heap_0` 均为 0。

## 六、debug5：USB 掉线的根因（驱动顺序）

`debug4` 启动后手机**彻底从 USB 消失**——不是"没认出新串口"，是连设备都不在了。追到 Qualcomm 的 USB 初始化链：

```
UsbfnDwc3Dxe  →  UsbDeviceDxe  →  UsbConfigDxe  →  UsbInitDxe
   装 UsbfnIo      装 UsbDevice      装 QcomUsbConfig     调 UsbInitStartController
                                                        （时钟 / PHY / 控制器模式）
```

各驱动 depex 实测（`xxd` 逐字节解析）：

| 驱动 | depex |
|---|---|
| `UsbDeviceDxe` | `F4E5C7D0-D239-47CB-AACD-7F66EF763238`（UsbfnIo） |
| `UsbConfigDxe` | `B0760469-…`（**ChipInfo**）+ `F4E5C7D0-…`（UsbfnIo）+ 3 个 |
| `UsbInitDxe` | `E722B03F-B250-42CE-8EBD-5BD51812D037`（QcomUsbConfig） |

`ChipInfoDxe` 在 APRIORI 第 19 行，早于所有 USB 驱动，这条满足。

**问题**：我把 `UsbCdcAcmDxe` 放在 `UsbDeviceDxe` 之后。它的 depex 只有 `gEfiUsbDeviceProtocolGuid`，`UsbDeviceDxe` 一装就满足——于是它在 `UsbInitDxe` 启动控制器**之前**就调 `Start()`，失败后 DWC3 已被 `UsbfnDwc3Dxe` 声明占用却没有任何东西驱动它，USB 就整个掉了。这解释了为什么每次进 UEFI 手机都从 USB 消失。

**修法**：不靠文件位置（DXE dispatcher 不保证 FDF 顺序），改用依赖表达。

`haotian.dec` 原本是**空文件**（0 字节）。`gQcomUsbConfigProtocolGuid` 在 `QcomPkg.dec` 里没有声明——虽然 `UsbConfigDxe`/`UsbInitDxe` 都是 QcomPkg 二进制。放进 `haotianPkg.dec` 的 `[Guids]` 段，而不是污染共享包：

```
gQcomUsbConfigProtocolGuid = { 0xE722B03F, 0xB250, 0x42CE, { 0x8E, 0xBD, 0x5B, 0xD5, 0x18, 0x12, 0xD0, 0x37 } }
```

驱动 INF 里引用时必须放在 **`[Guids]` 而非 `[Protocols]`**——EDK2 要求 INF 引用的段与包声明的段一致（放错会报 `Value of Protocol [...] is not found under [Protocols] section`）。depex 两者都接受：

```
[Depex]
  gEfiUsbDeviceProtocolGuid AND gQcomUsbConfigProtocolGuid
```

编译产物验证（`OUTPUT/UsbCdcAcmDxe.depex`）：`02`(TRUE) → `D9D9CE48…` → `E722B03F…` → `05`(AND) → `08`(END)。顺序由依赖保证。

| | |
|---|---|
| 本地 | `D:\haotian-uefi\Mu-haotian-debug5.img` |
| 大小 | 2,297,856 字节 |
| SHA256 | `1de452265446473eac75eb6b841629c80887044a1e1aa4e38a58e5f3bafe9506` |

## 七、debug6：ring 的两个设计缺陷（自伤）

`debug5` 屏幕出现 `ASSERT [DxeCore] CpuExceptionHandlerLib ... (BOOLEAN)(0==1)` —— 说明**已经过了 SEC/PEI/MMU**，进到 DxeCore 了，这是目前最远的一次。

断言链：`SecPeiCpuException.c:78` 调 `SerialPortInitialize()` → 我的 `RingInitialize()` → `AllocatePool (256 KiB)`。

**SEC 阶段没有 UEFI 堆**。SEC 用的 `MemoryAllocationLib` 是 `EmbeddedPkg/Library/PrePiMemoryAllocationLib`（`SiliciumPkg.dsc.inc:346`），只能给临时 RAM 上的简单分配，要 256 KiB 必然失败。

同时还有第二个更隐蔽的缺陷：`gDualSerialRing` 是**库内的全局变量**。EDK2 里库被链进每个模块时**数据段各有一份副本**——DxeCore 里的 `gDualSerialRing` 和 `UsbCdcAcmDxe` 里的不是同一个对象。所以即使堆问题不存在，驱动也读不到生产者写的那个 ring。

两个缺陷都是同一个错误假设：以为库能像进程一样共享状态。

**修法**：改用固定物理地址。内存图新增 `Log_Ring`：

```
{"Log_Ring", 0xA3900000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN}
```

位置在 `ramoops-region`（结束于 `0xA3900000`）与 `FD_Reserved`（`0xA7000000`）之间——`0xA3900000` 起有 56 MiB 未认领空隙，且已在 UEFI 自己的管辖窗口内，不碰任何设备树 carve-out。

`Log_Buffer`（`0xA7605000`，仅 32 KiB）**没有**被占用：那是 Qualcomm 日志驱动自己在用的名字，抢它会破坏既有功能。

固定地址方案三个好处：SEC 就能访问、每个模块看到同一块物理内存、跨整个启动周期存在。

ring 头部加了 `Magic` 作为**发布屏障**——库先写完 `Size`/`Head`/`Tail`/`Fill`/`Dropped`，`MemoryFence()` 后才设 `Magic`。读侧（驱动和 `RingAppend`）都先验 `Magic`，所以热重启留下的旧数据不会被误当成本次启动的索引，`CopyMem` 不会踩到区域外。

`DualSerialPortLib.inf` 里 `MemoryAllocationLib` 已删除——无堆依赖也能编过，正好证明不再需要它。

校验（`tools/chk-memmap.py`）：**81 条全部页对齐**，非对齐 0；`Log_Ring` 与所有邻居无重叠。

| | |
|---|---|
| 本地 | `D:\haotian-uefi\Mu-haotian-debug6.img` |
| 大小 | 2,297,856 字节 |
| SHA256 | `66cdc0baa0bcfdf43743b0ce3abd30fad74c16085ce9994c368e81491b0b2ea1` |

`gen-memmap.py` 同步加了 `LOG_RING` 注入，并带重叠检查——DT 变化时直接 `sys.exit` 而不是静默抢邻居内存。

## 八、网络（2026-12-07 更新）

代理 `http://192.168.X.107:1082` 可用，`curl -x` 走它访问 `api.github.com` / `raw.githubusercontent.com` 均返回 200；直连此刻也恢复 200。之前「只有 api.github.com 和 codeload 可达」的约束已解除，后续拉仓库/子模块可以直接用这个代理，例如：

```bash
curl -x http://192.168.X.107:1082 https://api.github.com/repos/iola1999/hackios-mu-silicium/git/trees/k90-port?recursive=1
```

## 九、怎么启动（RAM 启动，不写分区）

设备用 USB 直连。`adb` 37.0.1 在 `OPPOFirmwareTool-Windows-x64/tools/`，`fastboot` 34.0.4 在 `Xiaomi-QC解锁BL工具v2.5Plus/tools/`（i4Tools9 自带的那套**没有 fastboot**）。

```bash
ADB="/c/Users/28130/Downloads/OPPOFirmwareTool-Windows-x64/tools/adb.exe"
FB="/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe"

# 无线调试已不可达（跨网段），先手动进 bootloader：长按电源+音量下，或
# "$ADB" reboot bootloader
"$FB" boot /d/haotian-uefi/Mu-haotian-debug6.img
```

预期画面：小米 logo → UEFI 日志刷屏 → **`Failed to find an Operating System!`**（这就是成功）。

若 USB CDC-ACM 枚举成功，主机侧会多出 `haotian UEFI Log`：Windows 设备管理器里是 `COMx`，Linux/macOS 是 `/dev/ttyACM0`（115200 8N1，VID `0x18D1` / PID `0xD00B`）。一旦认出来，就能直接抓完整日志，不用再靠读屏。

卡住就长按电源键重启，`fastboot boot` 不写任何分区。`D:\haotian-backup` 里有 B 槽 7 个分区的备份（`uefi_b`/`boot_b`/`dtbo_b`/`imagefv_b`/`hyp_b`/`abl_b`/`xbl_b`）。

**在真机上跑之前建议先确认**：这台机器现在开着无线调试，`reboot bootloader` 会断掉；而且没有串口，UEFI 卡住时唯一的信号就是屏幕。

## 六、下一步

1. 上机跑一次，读第一屏的 `CurrentEL=` 和内存图打印。
2. 如果 UFS 起不来，先把 `ConfigurationMapLib` 按 haotian 的 XBL configuration map 重做。
3. 划一个 ESP（或者改用 `oops` 分区），把 `UefiTraceDxe` 的落盘诊断打通——没有串口，这是唯一能拿到完整日志的路。
4. 之后才是 XNU：`haotian.conf` / `haotian.platform.c` 已经在等 `FD_BASE` 之外的那几个值（`PAYLOAD_BASE`、`fb_base`、`LOADER_CFLAGS`）。
