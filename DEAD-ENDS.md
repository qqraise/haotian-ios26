# 死路与负面知识

这些是花了实机轮次试出来的**负面知识**：试过无效、已排除、或已作废的路线。写下来就是为了让接手的人不再试。命中死路时停下来，把日志和候选原因交给用户，不要换个参数再猜一次。

逐轮排障历史在旧档案仓库 `qqraise/haotian-ios26-port`。

## 1. 早期 UEFI／启动阶段的作废结论

1. **USB CDC-ACM 串口这条路放弃。** `UsbfnDwc3Dxe` 是闭源二进制，外部依赖全部满足（debug10 实测 PLATINFO/MEMCARD/CHIPINFO 全 Success）却仍不装 `USBFN-IO` 协议，失败在内部、无法加日志。真正能用的日志通道是 FAT 卷落盘＋loader 的 `fastboot oem log`。相关驱动（`DualSerialPortLib/`、`UefiTraceDxe/`、`UsbCdcAcmDxe/`）已从本基线仓库删除，源码与构建细节见档案仓库。
2. **「UFS 认不到 LUN」是错的。** `Fat.efi` 早已成功挂载，OcdtDxe 的 `efi no media` 只是 CDT 分区不可见。loader 自带 Native UFS 驱动，`135 partitions and 6 units`。
3. **`gEfiKernelProtocolGuid` 不是 XNU 交接协议。** 它是 Qualcomm LK 调度器服务的封装，全树只有声明、无安装者，与 XNU 引导无关。
4. **UniXNU 启动链不是我们的目标。** 走 K90 轻量链（BootShim＋XnuLoader）后，haotian 的三个痛点（无 ESP、FV 只剩 1488 B、闭源 USB 链死）全部绕开。UniXNU 仅作驱动参考。**注意区分**：被否定的是 UniXNU **启动链**；UniXNU **Ath12kWifi 驱动栈**已被采纳为 Wi-Fi 正式路线（B4 通过），两者不是一回事。
5. **`strings -a` 搜不到新加的中文字符串** —— UEFI 里是 `CHAR16`，必须 `strings -a -e l`。曾据此误判「改动没编进镜像」。
6. **`oem ramdisk` 必须带 `begin`**：`oem ramdisk begin <total> <window>` 才是 streaming 协议；不带就落到一次性旧分支，11 GB 只剩第一块。
7. **`fastboot.exe` 单块不能超过 32 MiB**（主机内存不够，64/128/256 MiB 全部 `cannot load`）。

## 2. 稳定性与系统服务：已排除／无效

- **「387 秒那次重启是看门狗咬狗」**：证据不足，那份记录来自另一次启动。
- **`sleepd` 缺失、自动锁屏、电量不足、loader 超时**：都已排除，不是重启原因。
- **用常亮或防休眠来避免重启**：不是修复，不采用。真正的修复是直接 PSCI reboot（loader `dsu-batt-ab-03`）。
- **B2 白屏靠 DENY 排除 `mobileactivationd` 或削减按需服务**：错。根因是 sb26 只校验 V57AP 地址，D27AP 激活 hook 未安装；正解是 `libannibale-sb26.dylib` `8e13a2d6` 双地址回退＋补回 560 个服务。

## 3. Wi-Fi：死路（正式路线是完整 UniXNU 栈）

- **旧手写 MHI＋临时 ath12k 相容层**（基线 `b24f07fc`）：架构缺陷，step 8 固定 `SYS_ERR`／RDDM（`ERRDBG2/3=0xcafecace`）。不要回到这条基线。
- **把 PEACH 当成 WCN7850**：错。haotian 是 WCN7861/Peach v2（0x110e）；Wi-Fi 板级档必须 `bd_o2.elf`＋`regdb_xiaomi.bin`（dada 用 `bd_o1*`，不可照抄）。
- **把 TDM lane 0 当成喇叭输出**：错。功放接在 lane 1（GPIO124）。
- **`pcie_ipcr64=1`**：无效。
- **盲补 MHI `buf_len`／`m2_no_db`**：无效／已等价，勿重试。
- **单独移植 UniXNU QMI MLO／按需 DDR TLV 补丁（`53ca821`）**：两次上机卡 Apple logo／75%、无内核日志、连 `loader_return_after=60` 都没触发，已回退。缺少完整 `mac80211`／`cfg80211` 与 `wmi.c`／`mac.c`／`dp_rx.c`／`boot.c` 时不可独立套用。
- **Wi-Fi 开关点不动归因 `configd` 缺失或 `firmware-2.bin` 缺失**：都已排除（`configd` 在跑；本机 `/image/peach` 无 `firmware-2.bin`，step 7 正常进 AMSS；问题是 step 8 固件 EE=3 RDDM）。

## 4. 音频

- **把系统铃声无声归因 B3 功放**：错。B3 两声道测试音已由用户确认；铃声问题曾是独立的 `AVAudioSession` route 0 outputs／`QueueStart -66680` 路由缺口。
  - **更新（2026-12-24）**：该缺口**已修复**（实机日志级，待人工听感）。根因是当前 23G90 系统盘为 `iPhone14,7`／`D27AP`（只含 AID8008 tuning），而音频身份 shim 还报 `D84AP`／AID8023；改为 `D27AP`／`AcousticID 8008`／`MG 0x557f4651` 后 `audio-d27-final-run1`：`route: 1 output`、`queue-start 0`、PCM `sent 957 done 957`。见 `haotian-port/audio/evidence/20261224/d27-identity-route.md`。
- 不绕过功放保护、不调高增益（安全规则，见 AGENTS.md 第 2 节）。

## 5. 感测器

- **以为 FastRPC `apps_std` 可直接读 `/fw` 或把 symlink 指向 `/fw`**：flash-root 启动时 VFS 没有 `/fw`。必须指到 `/annibale/fw/vendor`、`/annibale/fw/odm`，persist 目录保持可写并以 `etc/var.skel` 的 `f` 行种子复制顶层校准档；只建空目录或指 `/fw` 会让 `apps_std` 全回 ENOENT（三轮证据见 `haotian-port/sensors/evidence/20261224/`）。
- **把感测器设定／校准档提交进仓库**：禁止。本机 `persist` 含校准，只留 `.tmp/local-inputs/`，以 `build_ramdisk.py --sensors-dir` 打入暂存 RAM 盘。

## 6. 构建与环境

- **本机交叉编译内核**：正式版仍以云端 CI 为准（本机缺 `gmake`、`nproc`、`xnu-deps/26` 快取，冷启动哈希与已验证产物不一致）。若用本地 CI，本地工作树必须补 `xnu/files/osfmk/minicrypto/mc_ce_arm64.c` 的 `v0..v4` clobber（未提交本仓库），否则上机 panic `minicrypto: sha384 self-test failed`；勿把未补的本地核心上机。
- **放宽 `apply_kernel.py` 的锚点检查**：不要。改锚点必须同步改能在主机上跑、改回旧值会失败的测试。
- **DSU 指纹**：本机实际是 `f61fa44841707782`（2026-12-25 起监控／启动脚本默认值已更新为此值）；该指纹只适用这台手机，换机必须重新获取并传入，指纹不符会在 `oem dsu demand` 直接报 `pinned, aligned DSU metadata not found`。
- **缺档案时用别的机型代替**：禁止。先查 AGENTS.md 第 5 节，查不到就问用户。

## 7. 流程教训

- 同一个测试失败两次又没有新证据：停下来，把日志和两个候选原因交给用户。
- 每次上机只改一个变因；多个变因一起改，出问题时无法归因。
- 结论分四级：`主机测试` → `已编译` → `实机日志` → `用户确认`。没到级的不写「已修好」。