# UniXNU 官方移植文档对照：发现根本性缺失

对照 https://unixnu.com/zh/porting/steps 及其关联的 `uefi-firmware`、`log-capture` 两篇
（2026-12-08）。**结论：项目缺的不是驱动，是整条 UniXNU 启动链。**

---

## 一、最重要的发现：UniXNU 启动链完全缺失

`uefi-firmware#required-integration` 要求 DSC `[Components]` 与 FDF 固件卷**都**包含以下 6 个模块：

| 模块 | 用途 | haotian 现状 |
|---|---|---|
| `UniXNUPkg/Application/UniXNU/UniXNU.inf` | 启动菜单 + 配置读取 | ❌ **缺失** |
| `UniXNUPkg/Driver/UniXNUDxe/UniXNUDxe.inf` | 注册固件启动项 | ❌ **缺失** |
| `DarwinBootPkg/Driver/DarwinBoot.inf` | XNU 加载器 | ❌ **缺失** |
| `UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf` | 把 FDT initrd 发布为只读块设备 | ❌ **缺失** |
| `MdeModulePkg/Universal/Disk/DiskIoDxe/DiskIoDxe.inf` | 磁盘访问 | ✅ `DXE.inc:38` |
| `FatPkg/EnhancedFatDxe/Fat.inf` | payload FAT | ✅ `DXE.inc:40` |

全树搜索 `UniXNUPkg` / `DarwinBootPkg` / `unixnu*` / `DarwinBoot*` → **零结果**。

本地 `dada-efi-scm-handoff.md` 明确提到「dada 平台包含 UniXNU/DarwinBoot 组件并需要其 package 路径」——
**haotian 从未加入过这些组件**。这解释了为什么屏幕从未出现 `UNIXNU:` 行、菜单里没有启动项。

> 这意味着：即使 USB 串口修好、即使 UFS 完全正常，**当前镜像也进不了 XNU**，因为没有加载器。

---

## 二、ramdisk 是空的，initrd 地址已失效

- boot 镜像 `ramdisk_size = 5` 字节，内容全零（`\x00` × 5）。
- 但 DTB **确实有** initrd 节点：

  ```
  /chosen/linux,initrd-start = 0xb59e6000
  /chosen/linux,initrd-end   = 0xb7ffee9c
  ```

  跨度 **38.1 MiB**，落在 `Kernel` 区（`0xA8000000..0xB7FFFFFF`）末尾。

- 即：**A/B 槽位曾放过约 38 MiB payload，但当前 boot 镜像没带它。**

文档要求 `boot/boot.json` 的 `ramdisk_bytes > 0`。payload 发现链是：

```
Android bootloader 把 FAT payload 放入 RAM
  → 地址写入固件 FDT 的 /chosen/linux,initrd-start / -end（32/64 位大端）
    → Mu-Silicium SEC 把 FDT 地址存为入口参数 HOB DAEE82E6-8090-4E72-BFB9-78C13CD4E359
      → UniXNURamDiskDxe 读该交接，发布 Block I/O
        → DiskIo + FAT 提供 EFI_SIMPLE_FILE_SYSTEM_PROTOCOL
          → UniXNU 读 \EFI\UniXNU\unixnu.toml，列出启动项
```

**该 HOB GUID 在 haotian 全树零引用** —— SEC 侧交接未实现或未接上。

---

## 三、官方日志方案：二维码导出（比 debug11 的 FAT 落盘更早可用）

`log-capture#firmware-setup` 给出方案，**四个依赖库实例已全部在树里**：

| 依赖 | 路径 | 状态 |
|---|---|---|
| `AdvLoggerPkg` | `Common/Mu/AdvLoggerPkg` | ✅ |
| `MsGraphicsPkg` | `Common/Mu/MsGraphicsPkg` | ✅ |
| `AdvancedLoggerAccessLib` | `Common/Mu/AdvLoggerPkg/Library/AdvancedLoggerAccessLib` | ✅ |
| `QrEncoderLib` | `Common/Mu/MsGraphicsPkg/Library/QrEncoderLib` | ✅ |

**无需初始化子模块。** 但导出器本体 `UniXNUPkg/Driver/AdvancedLogDxe/AdvancedLogDxe.inf`
属于 UniXNU 包（同样缺失）。

接入步骤：

1. DSC `[Components]` 加 `UniXNUPkg/Driver/AdvancedLogDxe/AdvancedLogDxe.inf`；FDF DXE 卷加 `INF <同路径>`。
2. 启用平台的 Advanced Logger 日志收集模块；DSC `[LibraryClasses]` 映射日志访问库与二维码库；
   把对应包根目录加入 `board.toml` 的 `[firmware] packages`。
3. DSC `[PcdsFixedAtBuild]` 设 `gUniXNUPkgTokenSpaceGuid.PcdUniXNUDeviceModel` 为板型 ASCII 名（导出文件名用该值）。
4. `board.toml` 的 `[payload]` 加 `tools = true`。
5. 重新 `./unixnu firmware` → `payload` → `bootimg`。

用法：菜单 **Tools → Advanced Logger**，用 OneSend App 扫连续二维码帧导出 `<model>-<date>-<time>.log`。
**下键/j 降速，上键/k 提速**，五档间隔 5s~250ms，默认 1 帧/秒。

**关键优势**：不依赖 USB、不依赖存储适配，**固件阶段即可用** —— 正是我们当前所处阶段。

> 注意：`gAdvancedLoggerProtocolGuid = 434f695c-ef26-4a12-9eba-ddef0097497c`，导出器在它安装后加载。
> haotian 的 DSC 目前**完全没接 AdvLogger**（grep 零结果），需先启用平台日志收集模块。

---

## 四、关于 `gEfiKernelProtocolGuid`：此前的定位需要修正

- GUID `B5062BE7-170B-4A32-BE21-689262FF4399`，头文件 `QcomPkg/Include/Protocol/EFIKernelInterface.h`。
- 语义：Qualcomm **LK (Little Kernel) 调度器服务的 UEFI 封装** —— 中断 / 定时器 / 线程 /
  事件 / 互斥量 / 信号量 / 自旋锁 / MP CPU / 看门狗。**不是 XNU 交接协议。**
- **全树只有声明，无任何安装者**：

  ```
  grep -rn gEfiKernelProtocolGuid --include=*.c --include=*.h
  → 仅命中 EFIKernelInterface.h:50 的 extern 声明
  ```

  `Binaries/haotian` 里 30+ 个 `.efi` 含该 GUID 字节，但那是**引用（查找）**而非安装 ——
  之前用 GUID 扫描误以为「有生产者」，实际上都是消费方。

**结论**：`UFSDxe` 报 `Error getting gEfiKernelProtocolGuid handle, Status = 0xE`，
是因为**根本没人装这个协议**，属于 Qualcomm LK 移植层缺失，**与 XNU 交接无直接关系**。

> 此前把它当作「XNU 交接断点」的定位需修正。

---

## 五、其它有价值的对照点

### 必需服务清单

| 服务 | 使用方 | haotian 现状 |
|---|---|---|
| `EFI_GRAPHICS_OUTPUT_PROTOCOL` | 菜单、DarwinBoot framebuffer 交接、XNU 控制台 | ✅ |
| `EFI_SIMPLE_TEXT_IN_PROTOCOL` | 菜单输入 | ✅ |
| `EFI_SIMPLE_FILE_SYSTEM_PROTOCOL` | 配置、payload、内核文件 | ✅（FAT 已挂载） |
| `EFI_BLOCK_IO_PROTOCOL` | userdata 分区与块设备切片 | ✅ |
| `EFI_SERIAL_IO_PROTOCOL` | 有 UART 的板级日志 | ❌（我们改用 CDC-ACM） |
| `EFI_FIRMWARE_VOLUME2_PROTOCOL` | UniXNUDxe 注册启动选项 | 依赖 UniXNUDxe |

FAT 驱动需要平台提供 Unicode collation 服务 —— `Binaries/haotian/.../UnicodeCollation/EnglishDxe` 已在树里。

### ramdisk 编码

板级设 `bootimg.image.ramdisk_compression = "uefi-chunks"` 时，FAT 按 1 MiB 块独立编码为 UEFI 流
（`UNXNFAT1`），`UniXNURamDiskDxe` 用 1 MiB 读缓存读取。逻辑 FAT 容量 256 MiB，
**编码后须 ≤190 MiB 板级上限**。

### sheng 看门狗交接（可用于无人值守测试）

`SHENG_BOOT_GUARD=1` 时：SEC 验证 PMIC 重启原因并起 30s Gunyah 看门狗；DXE 每 2s ping，
固件阶段预算 180s；ExitBootServices 发最后一次。内核配 `uefi-watchdog=1` 在 `EARLY_BOOT` 接续，
每 10s ping。`autoreset=<秒>` 限定运行时间。

### 调试心法（log-capture 现象表）

| 现象 | 操作 |
|---|---|
| 固件在菜单前停止 | 抓平台 UART，或拍摄最后可见输出 |
| 没有 Tools | 检查 `[payload] tools`，重建 payload 和启动镜像 |
| 没有 Advanced Logger | 检查 DSC/FDF 中的 INF、依赖和平台日志协议 |
| 显示 `Advanced Logger: no log` | 检查日志收集模块、调试输出接入和缓冲区配置 |
| 扫描进度停止 | 降低轮播速度，继续扫描循环播放的帧 |

---

## 六、结论：优先级需要重排

此前把 USB CDC-ACM 与 `gEfiKernelProtocolGuid` 当作主攻方向，**方向偏了**。正确顺序：

1. **接入 UniXNU 启动链**（`UniXNU.inf` / `UniXNUDxe` / `DarwinBoot` / `UniXNURamDiskDxe`）
   —— 这是能进 XNU 的**前提**，当前完全缺失。
2. **让 boot 镜像带上真实 payload**（当前 ramdisk 仅 5 字节），并接上 SEC 的 `DAEE82E6` HOB 交接。
3. **接入 AdvLogger + `AdvancedLogDxe` 二维码导出** —— 固件阶段即可拿日志，不必等存储适配。
4. **USB CDC-ACM 降为最低优先级** —— 官方方案里它只是「有 UART 的板级日志」的可选通道。
5. **`gEfiKernelProtocolGuid` 暂不动** —— 属 Qualcomm LK 移植层，与 XNU 交接无关。

### debug11 的定位随之调整

`UefiTraceDxe` 的 FAT 落盘**仍有价值**（不依赖 USB、已验证可用），但它不是官方路径，
且在 payload 链打通前只能拿到固件阶段日志。官方二维码方案覆盖面更广、且不占 FV 空间
（当前 FV 只剩 1488 字节，而 `AdvancedLogDxe` 需要新增 INF —— 需先腾退空间或调整压缩策略）。
