# 基于 `haotian/dada-network` 的代码级优化方案与实施步骤（2026-12-25）

> **编制日期**：2026-12-25  
> **文档性质**：纯文档产出（**未修改任何驱动或脚本源码、未执行编译、未操作手机**）。  
> **基准对象**：[`soundmidsummer-cloud/haotian-hakios`](https://github.com/soundmidsummer-cloud/haotian-hakios) 活跃分支 `haotian/dada-network@3a1cf60`（补丁 `kernel-0001..0126`、`patches/annibale/0001..0002`、`patches/gpu2/0001..0004`、`tools/*`、`scripts/*`），兼对照侧分支 `haotian/dada-network-uim-als@b4e3233`。  
> **本仓库基线**：`qqraise/haotian-ios26`（当前工作分支 `ktrace-bg`，固定上游内核 `iola1999/hackios-xnu-kernel@3a77e8eb653c7dbd963e6906dda98da72abe9629`，iOS 26.6.2 `23G90` DSU 持久化 `/private/var`，加载器 `Mu-haotian-dsu-batt-ab-03.img` `30ee1db2`，DSU 系统盘指纹 `f61fa44841707782`）。  
> **交叉引用说明**：本文件升级并细化根目录 [PLAN.md](../PLAN.md)（完整保留其既有章节号，不破坏 `build-preflight/` 与 `acceptance/` 引用），同时补充并更正 [REVIEW-haotian-hakios-20261224.md](REVIEW-haotian-hakios-20261224.md)（该旧稿仅基于 `main@4a961bac` 快照）与 [OPTIMIZATION-haotian-hakios-20261224.md](OPTIMIZATION-haotian-hakios-20261224.md)（宏观对照）。  
> **注**：文中凡引用 `.tmp/...`（如 `.tmp/kernel-ref/...`、`.tmp/haotian.dts`、`.tmp/haotian-hakios-dada-network/...`、`.tmp/ref-annibale/...`）均为本机唯读参考副本，**不入库**，仅作行内代码标注，不使用相对链接。

### 证据级别声明

所有结论严格执行四级口径：**`主机测试` → `已编译` → `实机日志` → `用户确认`**。未达到对应级别前，不写「已修好」「已正常」。

- 对方 `EVIDENCE_LEDGER.md` 记录止于 **2026-12-22（`H-166`）**；2026-12-23~24 的 `kernel-0097..0126` 仅有代码补丁与一行提交标题，公开仓库**无对应台账编号、原始实机日志或产物 SHA256**。
- 因此，对方自述的「5 GHz 5745 MHz `-24 dBm` 硬件验证」「ALS 自动亮度」「双卡」「部分 Level C 触觉（其 `PORT_STATUS.md` 与 `HAPTICS_BRINGUP.md` 自相矛盾）」在本方案中一律视为**设计参考与待验证假设**，必须在我们自己的单变量实机轮次重新取证。

---

## §1 深度代码审计总览与 7 项核心纠偏

### 1.1 两仓架构对比矩阵

| 维度 | `haotian/dada-network@3a1cf60`（对方） | 本仓库 `ktrace-bg` + `k90-port@3a77e8eb`（我方） | 象限判定 |
|---|---|---|---|
| 内核血统与布局 | 较早分叉 `hakios-xnu-kernel@f6255b62`，单文件 `drivers/board/*`、`drivers/iokit/BoardGPU.cpp` | 直接基于 `iola1999/hackios-xnu-kernel@3a77e8eb` 模块化 `bsd/dev/annibale/*`、`bsd/dev/adreno8/*`、`AnnibaleGPU.cpp` | **栈不同**：补丁不可直接 apply；硬件事实全部可借，独立源码文件需按本仓接线 |
| 启动链与 `/private/var` | OpenDuet/OpenCore/XNULoader；只读 UFS + **RAM `/private/var`**（每次重启丢缓存） | Mu `dsu-batt-ab-03`（`30ee1db2`）+ BootShim/XnuLoader；**DSU 持久化 `/private/var`** | **本仓领先**（原生支持缓存与状态持久化，不需 `cache_dump.c`） |
| 显示刷新率与缩放 | 60 Hz；`kernel-0068` 已支持 DPU QSEED3LITE 上采样 + 中缝重叠 | **119.972 Hz** `display-host-manual`；但 `MiniFramebufferDpuScale.inc:185` 拦住了上采样，退回 `fb_threads=2` CPU 双线性缩放 | 刷新率本仓领先；**QSEED3LITE 上采样对方领先可借鉴**（见 S1.3） |
| Metal / GPU 栈 | 双栈：`metal=1`（Turnip/Vulkan + `patches/gpu2`）与 `metal=2`（回移 AnnibaleMetal）；`adreno8` 调频已到 1100 MHz | 原生 `AnnibaleMetal.bundle` + `libannibaleair.dylib` + `gpu_coherent=1` + `GPU_KEPT=256 MiB`；但 `build_payload.py` 写死 **`adreno8_speed=3`（342 MHz）** | 栈与缓冲池本仓领先；**boot-arg 限频属我方配置短板**（见 S0.2） |
| 背光与自动亮度 | 无原生 `AppleARMBacklight`，靠 `backlight.c` + 大量 ObjC swizzle `inject_brightness.c`；`board.dts` 上限 **`0x3fff`（超红线）**；已发现 TCS3720 四键覆写与后置 TCS3408 | 原生 `AppleARMBacklight` + `display-safety` 硬限 **`0x0f..0x1554`**；C2 `c2-sensor-run3` 已打通 SSC 但 `ambient_light lux=0 raw=0` | 控制链与安全性本仓领先；**TCS3720 覆写与 TCS3408 硬件事实对方领先**（见 S0.3 / S4.3） |
| 扬声器功放（CS35L43） | `kernel-0088` **DSP 旁路模式**（`DACPCM1_INPUT=0x08`），不加载 WMFW/WMDR/`crus_calr.bin`，高软件增益 `spk_gain_db=15` | 完整 **HALO WMFW/WMDR + `crus_calr.bin` 校准 + `DACPCM1=0x36` + 4×32-bit TDM lane 1/GPIO124 + 硬件保护**（B3 用户确认） | **本仓显著领先；对方 `kernel-0088` 旁路与高增益严禁搬运** |
| 系统铃声 / HAL 挂载 | 曾踩整目录 bind `/hal` 坑；`kernel-0071` / `mkxpc.c:1898-1945`（step `5d-1`）改为合并原厂插件（含 `AirPlayHalogen.driver`）统一挂载 | `audio/audio_hal_mount.c:25-39` 仍整目录覆盖 `/System/Library/Audio/Plug-Ins/HAL`，遮蔽 `AirPlayHalogen.driver` | **对方踩坑结论直接命中我方铃声无声根因**（见 S0.1） |
| 麦克风（WCD9395 + DMIC） | `kernel-0113..0117` 已定位 haotian `GPIO101` 复位、`MICBIAS1..4`、LPI DMIC `6/7/8/9`、TX DEC2 (`0x4`)、0 dB 增益 | 上游 `annibale_audio.c:407` 无条件调 `annibale_mic_init()`，存在误拉 **`GPIO182`（卫星天线开关）** 的紧急硬件隐患 | **紧急止血（S1.1）+ 借鉴拓扑重写（S4.2）** |
| Wi-Fi（WCN7861/Peach v2） | LinuxKPI ath12k（较旧组件 `f6bf561f`），公开仓无通网日志；但 5 GHz regd、DBS skip、`0x1e40304`、LTR/L1.2、P21 2272B 补丁较全 | UniXNU Ath12kWifi（较新组件 `aa9a1b02`），**WPA2-PSK + Safari 52.6 MB 实机日志 + 用户确认**；漏装 `0005` 且缺 6 处 P21 细节 | 通网证据本仓领先；**5 GHz 与 P21 补全可借鉴**（见 S3.1） |
| 蓝牙（WCN7861 PERI） | H-141 仅验收内核侧注册；`mkxpc.c:282` 与 H-162 **主动把 `bluetoothd`/`BTServer` 列入 DENY** | B5 已实机扫出 29 LE 设备；内核树已备完整 `annibale_bt_ios.c`（1138 行）+ `AnnibaleBT.cpp`（416 行）+ 统一 BD_ADDR，仅缺 4 小点与用户态装配 | **本仓内核显著领先**（见 S3.2） |
| 电池（BQ27Z561） | `kernel-0104` `battery_sm8750.c` 只读 SBS，但无总线空闲检查、不恢复 `GPIO_IO`、SCL 等 800 µs（<40.08 ms）、仅靠电流判插电 | `annibale_battery.c` + 五重 `battery_readonly=1` + 50 ms 可睡眠时钟拉伸 + `SDA && SCL` 空闲检查 + ADSP 只读 VBUS/CHG 状态 | **本仓明显更健壮**；仅借 `EGPIO_APPS` 与单字释放 mux（见 S1.6） |
| 振动（CS40L26A） | `kernel-0029/0030/0068/0069/0073..0076/0085` + `tools/haptic_check.c` 完整 ROM 驱动与状态机 | 仅在 `haptics/apply_kernel.py` 关闭 K90 PMIH010X 升压；共用 `amp_lock` 与 `/dev/annibale-haptic` 已备 | **对方领先，可按本仓锁机制半移植**（见 S4.1） |
| 基带 / QTEE / RPMB | `kernel-0090..0122` 含 `kernel-0107` QTEE/RPMB/`qteels 0x0423` + IPA v5.5 活数据面 + 轻量 dylib UI | 内核树有完整地址一致的 `annibale_modem*.c` 骨架，但缺 QTEE/RPMB、`annibale_ipa_data.inc:411-415` 锁死，且 `modem=` 在禁用表 | **对方领先（仅参考；须用户批准解禁）**（见 Stage 5） |
| 工程门禁与 CI | Ubuntu `check.yml` 自动 PR/push 门禁 + `build-manifest.json` + `--built`/`--pack` 符号门禁 + `pack_record.py` | `kernel.yml` 仅 `workflow_dispatch`，缺 manifest 与 post-build 门禁；但 `boot_autolock_monitor.py` 自动化监控更强 | **门禁与清单固化对方领先可借鉴**（见 Stage 2） |

**四象限速查**：
- **本仓已领先（保留不替换）**：119.972 Hz 刷新率、CS35L43 HALO 保护与本机校准、DSU 持久化 `/private/var`、原生 `AppleARMBacklight` 与 `0x1554` 保护、`annibale_battery.c` 健壮性、XNU `sched_perfcontrol` v7、UniXNU B4 通网实证、`annibale_bt_ios.c` 内核栈、`boot_autolock_monitor.py` 监控。
- **本仓已有只需开开关/小改（立即见效）**：`psci_idle=1 psci_cl5=1`、`adreno8_speed=7/10`、`fb_threads=3/4`、停用整目录 `audio_hal_mount`、补 `annibale-pipeharvest`/`annibale-nircache`、TCS3720 四键覆写、`0005-single-pdev-regulatory.patch`。
- **对方领先可借鉴（按本仓规则重写/接线）**：QSEED3LITE 上采样与 `dpu_seam`、`VMGO_MAX_KDATA_SIZE=0` + `MiniIOSurface` 驱逐重试、`adreno8_boost_lvl` + `adreno8_fault_cool_down()`、`SANDBOX_SYSCALL_CHECK (2)`、`patches/annibale/0001..0002` 后台 QoS、`backboardd` HID 非阻塞/自愈、Wi-Fi 5 GHz/P21 细修、CS40L26A 振动 ROM 状态机、WCD9395 + DMIC 拓扑、`kernel-0107` QTEE/RPMB、`check.yml` 与 `build-manifest.json`。
- **严禁搬运**：见 §3 共 11 项反模式与高危陷阱表。

### 1.2 逐行核对源码与 `haotian.dtb` 后的 7 项重大发现与纠偏

1. **当前头号实机故障（铃声试听无声）直接定因**  
   [audio_hal_mount.c](audio/audio_hal_mount.c)（第 25–39 行）在 `/etc/rc` 作为 PID 1 把仅含 `AnnibaleAudio.driver` 软链的 `/annibale/hal` 整目录只读 `bindfs` 覆盖到 `/System/Library/Audio/Plug-Ins/HAL`，覆盖掉了 [init_mount.inc](persist-var/helper/init_mount.inc)（第 768–776 行）已有的单点 `prepare_bundle`，**遮蔽了原厂 `AirPlayHalogen.driver` 等 10 个 HAL 插件**。这与崩溃报告 [audiomxd-rpctimeout-rootcause.md](audio/evidence/20261224/audiomxd-rpctimeout-rootcause.md) 完美吻合：`airplayd` 启动 0.04~0.05 s 内因加载不到 `AirPlayHalogen.driver` 在 `AirPlayReceiverServerGetDispatchQueue(NULL)` 触发 `EXC_BAD_ACCESS@0x18` 崩溃环 → launchd 限流其宿主服务 `com.apple.coremedia.endpointmanager.xpc`（`timesDidThrottle: 6`）→ `audiomxd` 线程 3853（`DiscoveryManagerSerializationQueue`）阻塞 30 s 被 CoreMedia `RPCTimeout` 击杀。对方 `kernel-0071` 与 `tools/mkxpc.c:1898-1945`（step `5d-1`）曾踩同坑，最终改为合并保留 `AirPlayHalogen.driver` + 自定义 HAL 插件的统一目录单次挂载。

2. **发现隐藏的紧急硬件安全红线（`GPIO182`）**  
   本仓固定上游基线 `.tmp/kernel-ref/xnu/files/bsd/dev/annibale/annibale_audio.c:407` **无条件调用 `annibale_mic_init()`**。一旦任意用户态进程尝试录音进入 `annibale_mic.c:366-390` 的 `mic_hw_prepare()`，就会直接拉高 K90 的 `PIN_DMIC23_EN = TLMM GPIO182` 和 `PIN_DMIC01_EN = GPIO183` 并改写 LPI `gpio12/13/17/18`。据 [ANDROID-DRIVERS-20261217.md](ANDROID-DRIVERS-20261217.md) §2/#5 与 §4，**haotian 的 `GPIO182` 是天通卫星通信天线切换开关**，严禁触碰！必须立即在 S1.1 门控止血。

3. **零内核改动即可释放的巨大性能/功耗短板**  
   [build_payload.py](persist-var/scripts/build_payload.py)（第 52–60 行）存在三处保守/遗漏配置：
   - ① 漏传 `psci_idle=1 psci_cl5=1`：内核 `.tmp/kernel-ref/xnu/files/osfmk/arm64/psci_smp.c` 的 ABI 与状态 ID（C4 `0x00000004` `560/686 us`、CL5 `0x01000054` `9144 us`）与 `.tmp/haotian.dts` L268–320 严格 1:1 一致，实机日志已证实 `cpu_suspend=0x3 (osi=1 ext_stateid=1) psci_idle=0 psci_cl5=0`；
   - ② 写死 `adreno8_speed=3`（342 MHz 封顶）：内核 `adreno8_cx.c` 已内置 14 档 bin-232 最高 1100 MHz 与 HFI 完成中断（`INTID = 32 + 0x130`），但实机 `display-host-manual` 日志证实 GPU 活跃 `4055 / 5004 ms`（**81% 饱和**）、499/973 次提交 >4 ms、平均等待 7.6 ms；
   - ③ `fb_threads=2` 低于内核默认 `3`。

4. **C2 感测器 `ambient_light lux=0 raw=0` 硬件根因破案**  
   小米 15 Pro 前置 ALS 为屏下 TCS3720（`odm/etc/sensors/config/sm8750_tcs3720_fb.json`），原厂默认 `display_brightness=255`、`residuals_enabled=1` 与约 1 ms 的 VSYNC 门控积分，依赖 Android `mi_disp` 实时喂送 OLED 亮度与 VSYNC 脉冲。无 `mi_disp` 反馈时既减去了虚构满亮度漏光又无积分门控脉冲，导致 `c2-sensor-run3` 虽 SUID 发现/订阅全成功却输出 `lux=0 raw=0`。借鉴对方 `scripts/pack-darwin26-boot.sh:678-718`，在打包阶段仅改写 RAM 盘副本的 4 个字段（`display_brightness="0"`、`residuals_enabled="0.0"`、`a_time_us="50000"`、`a_mode_cfg="0.0"`）即可零内核改动修复，无需动手机分区。

5. **蓝牙 `bt=4` 本仓内核显著领先对方**  
   对方 `tools/mkxpc.c:282` 与 `EVIDENCE_LEDGER.md` H-162 实际上将 `bluetoothd` / `BTServer` 列入了 `DENY`（因启动 32 次崩溃循环），仅验证了内核侧注册。而本仓 `.tmp/kernel-ref` 已具备完整的 `annibale_bt_ios.c`（1138 行）+ `AnnibaleBT.cpp`（416 行）+ Skywalk `com.apple.uart.sk.bluetooth` + `kern_ctl` + 本地 VSC 拦截 + 统一 `/chosen/mac-address-bluetooth0` BD_ADDR + [annibale_bt_peri.inc](bluetooth/annibale_bt_peri.inc)（第 805–812 行）直接调用 `annibale_bt_ios_serve(addr)`；距离跑通 `bluetoothd` 仅差 4 个 WCN7861 PERI 小补丁与 3 个用户态装配项。

6. **CrashReporter 第一大崩溃源破案（29/56 份崩溃）**  
   DSU `/private/var/mobile/Library/Logs/CrashReporter/` 共 56 份报告中 `MessagesBlastDoorService` 独占 **29 份**（见 [audiomxd-rpctimeout-rootcause.md](audio/evidence/20261224/audiomxd-rpctimeout-rootcause.md) 第 10 行）。核查 `.tmp/kernel-ref/xnu/files/bsd/kern/kern_minimac.c:390-417`：`minisandbox_policy_syscall()` 未实现 `SANDBOX_SYSCALL_CHECK (request 2)`，直接返回 `0`（未沙盒化），导致 `"BlastDoor cannot run unsandboxed."` 无限崩溃。

7. **纠正旧方案与 [STATUS.md](../STATUS.md) 中的 4 处误判**
   - ① 对方 `kernel-0001`（APFS `statfs` 写预留）：本仓 `.tmp/kernel-ref/xnu/files/bsd/miscfs/apfs/apfs_wops.inc:12,69` 已扣减 `WOP_RESERVE = 256`（1 MiB）并供 `statfs`/`getattr` 使用，**无需移植**；
   - ② 对方 `kernel-0104`（`battery_sm8750.c`）：虽严格只读，但在**无总线空闲检查、不恢复 `GPIO_IO`、SCL 拉伸仅等 800 µs（BQ27Z561 flash 更新可达 40.08 ms）、仅靠电流 >20 mA 判插电**等方面均弱于本仓 `annibale_battery.c`（仅借鉴 `EGPIO_APPS` 与单字释放 mux）；
   - ③ [STATUS.md](../STATUS.md) 工程差距 1（「loader 执行期日志」）已落后于代码现状：[loader_06_usb_entry.inc](persist-var/loader/loader_06_usb_entry.inc)（第 1316–1321 行）与 [boot_autolock_monitor.py](autoreboot-fix-20261215/scripts/boot_autolock_monitor.py) **已实现运行期持续 USB `oem log`**（`compose_live_log`），剩余缺口仅是 core 0/瞬时 PMIC 复位时无 NVRAM 持久化 panic ring，以及默认 `--fingerprint` 仍为过时值 `aefd51cae6dc43a4`；
   - ④ [STATUS.md](../STATUS.md) 工程差距 3（B4 核心 `95da499c` 与 `mc_ce_arm64.c`）：[.github/workflows/kernel.yml](../.github/workflows/kernel.yml)（第 77、187–223 行）**已接入 `apply_minicrypto.py` 与 UniXNU 3 阶段链接**；真实剩余缺口是 `test_apply_minicrypto.py` 未接入 CI、`mc_ce_arm64.c` 其余 4 处 `#ifdef KERNEL` NEON clobber 核查，以及缺少 `build-manifest.json` + post-build 二进制门禁。

---

## §2 分阶段具体优化方案与执行步骤（Stage 0 → Stage 5）

### 路线图总表

| 阶段 | 核心项目 | 主要改动文件 | 编内核 | 风险 | 预期收益 | 目标证据级别 |
|---|---|---|---|---|---|---|
| **Stage 0** | S0.1 铃声无声修复；S0.2 三项 boot-arg；S0.3 TCS3720 ALS 覆写；S0.4 缓存目录补全；S0.5 `restore_jobs` 加固与 P0.4 尾巴 | `audio/audio_hal_mount.c`、`build_ramdisk.py`、`init_mount.inc`、`restore_jobs.py`、`build_payload.py` | 否（仅 RAM 盘/载荷） | 低 | 铃声试听恢复、GPU 脱离 342 MHz 瓶颈、待机降温、ALS 非零、缓存持久化 | `用户确认` / `实机日志` |
| **Stage 1** | S1.1 禁触 `GPIO182/183`；S1.2 BlastDoor 沙盒应答；S1.3 QSEED3LITE 上采样；S1.4 VM/IOSurface OOM 防护；S1.5 ADSP 250 µs 与锁拆分 + `GPIO67` 核查；S1.6 GPU DCVS/CL5 宽限/电池小修/`var.skel` 32 KiB | 各新建/既有 `haotian-port/*/apply_kernel.py`、`kernel.yml` | 是 | 低–中 | 消除卫星天线误触与 29/56 崩溃风暴、120 Hz 省 ~2.1 GB/s CPU 缩放、消除 `KERN_NO_SPACE`、全双工音频基础 | `主机测试` → `已编译` → `实机日志` |
| **Stage 2** | S2.1 Ubuntu `check.yml`；S2.2 `build-manifest.json` + post-build 门禁 + 侧车校验；S2.3 用户态 CI 四项升级 | `.github/workflows/check.yml`、`kernel.yml`、`pack_kernel.py`、`build_payload.py`、`boot_autolock_monitor.py`、用户态 CI | 否/用户态 | 极低 | PR 自动拦截回归、可复现核心、防错包、去硬编码激活、防编译风暴 | `主机测试` → `实机日志` |
| **Stage 3** | S3.1 Wi-Fi 5 GHz + P21 补全（后续 WPA3）；S3.2 蓝牙用户态 `bt=4` 闭环 | `unixnu-wifi/*`、`bluetooth/*`、`restore_jobs.py`、本地提取 `bluetoothd` 脚本 | 是 | 中 | 5 GHz UNII-1/2E/3 与弱信号稳定、蓝牙设置开关与设备配对 | `实机日志` → `用户确认` |
| **Stage 4** | S4.1 振动 CS40L26A；S4.2 麦克风 WCD9395+DMIC；S4.3 后置 TCS3408（可选） | `audio/apply_kernel.py`、`haptics/haotian_cs40l26.inc`、`haotian-port/mic/`、`sensors` | 是 | 中 | 补齐马达触觉（A/B/C 分档）与通话上行/录音（独立方案先选） | `用户确认` |
| **Stage 5** | M0 `.jsn` 只读审计 → M1 `kernel-0107` QTEE/RPMB → M2 IPA v5.5 数据 → M3 短信/通话/IMS/双卡 UI | `annibale_ufshc_rw.inc`、`qtee_sm8750`、`annibale_ipa_*`、轻量 dylib | 是 | 高（须审批解禁 `modem=`） | 跨过基带 213 s 崩溃线，打通蜂窝控制面/数据面/UI | `实机日志` → `用户确认` |

> **明确不在本方案范围**：相机、影片硬解、TrollStore 生态、分区固化与双系统开机选单（分区操作不可逆，必须先取得 `/data` 备份与用户明确同意）。

---

### Stage 0：零内核改动 / 当日见效（优先突破铃声、性能功耗、ALS 与持久缓存）

#### S0.1 修复铃声试听无声（A6 / `audio_hal_mount.c`）

- **目标文件**：[audio/audio_hal_mount.c](audio/audio_hal_mount.c)、[audio/test_audio_mount.py](audio/test_audio_mount.py)、[launchd-jobs/build_ramdisk.py](launchd-jobs/build_ramdisk.py)（以及 RAM 盘 `/etc/rc` 生成处）。
- **步骤（严格按单变量顺序递增，命中即停）**：
  1. **方案 A1（最快单变量对照，优先试）**：在新建测试 RAM 盘中去掉 `/etc/rc` 对 `exec /annibale/bin/audio_hal_mount` 的调用，直接交由 [init_mount.inc](persist-var/helper/init_mount.inc)（第 768–776 行）既有的 `prepare_bundle` 单点挂载 `AnnibaleAudio.driver`，完整暴露 `/System/Library/Audio/Plug-Ins/HAL` 下的原厂 `AirPlayHalogen.driver` 等插件。
  2. **方案 A2（若 A1 遇到 `getattrlistbulk` 跳过子挂载点或 `BTAudio` 大量报错刷屏）**：借鉴对方 `kernel-0071` 与 `tools/mkxpc.c:1898-1945`（step `5d-1`），改写 `audio_hal_mount.c` 或在 `init` 阶段构造统一目录（如 `/private/var/annibale/AudioHAL`），合并复制/链接原厂 HAL 插件（**必须保留 `AirPlayHalogen.driver`**，仅按需排除 `BTAudio`）+ `AnnibaleAudio.driver`，再以**单一只读 `bindfs`** 挂载到 `/System/Library/Audio/Plug-Ins/HAL`（零子挂载点）。
  3. **备选 B（仅当 A1/A2 下 `airplayd` 因其他缺失依赖仍崩溃时）**：在 `restore_jobs.py` DENY 中移除 `com.apple.airplayd`；若同步等待客户端仍卡 30 s，再按需引入精简 `xpc-sink`（`RunAtLoad=false`）将 `com.apple.coremedia.endpointmanager.xpc` 列入 `ImmediateRejectServices`（0 ms `mach_msg_destroy` + 500 ms 内突发退避 50/200/500 ms）。
- **主机测试**：更新 [audio/test_audio_mount.py](audio/test_audio_mount.py)，若走 A2 则断言统一 HAL 目录同时包含 `AirPlayHalogen.driver` 与 `AnnibaleAudio.driver`（缺失必败）。
- **实机判据**（用户在场、初始音量调至最低，异常爆音/发热立即 `oem stop`）：
  - 启动 180 s+ 内 `airplayd` 崩溃次数 = **0**；
  - `audiomxd` PID 稳定、无 100 s `RPCTimeout` 重启；
  - 点击「设置 → 声音与触感 → 铃声 → 试听」，日志出现对应 ringer 会话 `route: 1 output` Speaker、`queue-start 0`、非零 PCM `sent == done` 且 `completion_error 0`，**用户确认听到清晰铃声**。

#### S0.2 `build_payload.py` 三项零内核改动性能与功耗单变量实验

- **目标文件**：[persist-var/scripts/build_payload.py](persist-var/scripts/build_payload.py)、[persist-var/loader/test_boot_safety.py](persist-var/loader/test_boot_safety.py)。
- **步骤**：先**不改默认值**，使用现有 `--cmdline-extra` 逐项单变量各跑 1 轮（180–300 s，`boot_autolock_monitor.py --fingerprint f61fa44841707782`）：
  1. **实验 0A（PSCI 空闲省电）**：`--cmdline-extra "psci_idle=1 psci_cl5=1"`  
     判据：`oem log` 确认 `psci_idle=1 psci_cl5=1` 生效；无异常重启或从核失联；待机稳态温度下降；读 `kern.annibale.cpus` 或 `annibale_cpufreq` 30 s 汇总确认 `c4 > 0`（记录 `cl5` / `cl5_denied` 作为是否需要外设退避的依据）。
  2. **实验 0B（释放 Adreno 830 频率）**：先试 `--cmdline-extra "adreno8_speed=7"`（607 MHz），稳定后再单变量试 `"adreno8_speed=10"`（832 MHz）  
     判据：`adreno8` 周期统计中 GPU 忙占比显著低于基线 81%、平均提交等待 `< 4 ms`；TSENS 维持 `< 70 °C`（或触达 70/60/75 °C 保护后平稳回落，无 `gpu_fault` / `stall`）。
  3. **实验 0C（CPU 缩放并发度）**：`--cmdline-extra "fb_threads=4"`（或 `3`，仅在 S1.3 QSEED3LITE 启用前的过渡期有益）  
     判据：维持 `119.97 Hz`、`0 flips not taken within 40 ms`，单帧缩放耗时下降。
- **收口**：三项分别通过后再更新 `build_payload.py` 默认 `cmdline`，同步更新 `test_boot_safety.py` 并留存对比证据到 `haotian-port/display-host-manual/evidence/<日期>/` 或对应目录。

#### S0.3 C2 感测器 `ambient_light lux=0` 零内核改动修复

- **目标文件**：[launchd-jobs/build_ramdisk.py](launchd-jobs/build_ramdisk.py)、[launchd-jobs/test_restore_jobs.py](launchd-jobs/test_restore_jobs.py)。
- **具体改动**：在 `build_ramdisk.py` 新增可选开关 `--patch-tcs3720-als`（默认关闭，保护基线回归）：
  - 仅修改 staging **RAM 副本**中的 `odm/etc/sensors/config/sm8750_tcs3720_fb.json`（键路径 `tcs3720_fb_platform..als..def_config`）以及若存在的 `mnt/vendor/persist/sensors/registry/registry/sm8750_tcs3720_fb.json.tcs3720_fb_platform.als.def_config`（键路径 `tcs3720_fb_platform.als.def_config`）；
  - 覆写 4 个字段：`display_brightness = "0"`、`residuals_enabled = "0.0"`、`a_time_us = "50000"`（50 ms 连续积分）、`a_mode_cfg = "0.0"`（free-running 模式 0）；
  - 在 report JSON 中记录改写前后 SHA256（仅存本机 `.tmp/`，不入库）。
- **主机测试**：在 `test_restore_jobs.py` 新增用例，断言源 `--sensors-dir` 目录文件未被修改（只读），而 staging 副本四键已准确改写（改回原值或漏改任一键必败）。
- **实机判据**：沿用 C2 其余配置单变量上机，`sensors-ssc: ambient_light` 输出非零 `lux` 与 `raw`，遮挡/照亮时数值单调变化；同时留意 `input26` 是否在首个有效样本到达前过早派发初始 `lux=0`。**红线**：严禁启用 `sensors_hw_i2c=` / `sensors_probe=` / `sensors_scan=`（误翻 `GPIO16`=`WLAN_EN`）。

#### S0.4 补全持久化着色器缓存目录

- **目标文件**：[launchd-jobs/build_ramdisk.py](launchd-jobs/build_ramdisk.py)（`SKELETON` 列表）、[persist-var/helper/init_mount.inc](persist-var/helper/init_mount.inc)（第 591–594 行 `restore_var()`）、[launchd-jobs/test_restore_jobs.py](launchd-jobs/test_restore_jobs.py)。
- **背景**：`init_mount.inc:591-594` 已创建 `annibale-aircache` 与 `annibale-ir3cache`（`0777`），但漏建了 `annibalemetal_prewarm.inc:45` 实际读写的 `annibale-pipeharvest` 与 `annibale-nircache`。因我方 `/private/var` 已持久化，无需移植对方的 `cache_dump.c` / `collect-annibale-cache.sh`。
- **具体改动**：补加两行 `d 777 0 0 /private/var/db/annibale-pipeharvest`、`d 777 0 0 /private/var/db/annibale-nircache`（同时在 `restore_var()` 中 `mkdir(..., 0777); chmod(..., 0777);`）。
- **主机测试**：在 `test_restore_jobs.py` 校验两条 `d 777 0 0` 行存在，且 `etc/var.skel` 总字节仍 `< 16384`（Stage 1 S1.6 会再扩至 32 KiB）。
- **实机判据**：二次启动后通过 `read_dsu_apfs.py --fingerprint f61fa44841707782` 确认 `/private/var/db/annibale-{aircache,ir3cache,pipeharvest}` 已生成持久化文件。

#### S0.5 `restore_jobs.py` 4 项离线治理 + P0.4 确认尾巴收口

- **目标文件**：[launchd-jobs/restore_jobs.py](launchd-jobs/restore_jobs.py)、[launchd-jobs/test_restore_jobs.py](launchd-jobs/test_restore_jobs.py)。
- **具体改动**（借鉴对方 `tools/mkxpc.c`，保持本仓离线可审计架构，不引入整张 `DENY` 表，**严禁碰 `aonsensed`**）：
  1. 剥离每个 job plist 的 `_Conclave` 键；
  2. 对 `com.apple.mobileactivationd` 强制 `KeepAlive=False`、`ThrottleInterval=600`（防 5 s 崩溃风暴吃 CPU）；
  3. 对 `com.apple.configd` 保留 `KeepAlive=True` 并移除 `EnablePressuredExit`（防 Wi-Fi 长稳被 jetsam 杀掉丢网络配置）；
  4. 新增可选 `--identity v57`：在 `backboardd` 与 `SpringBoard` 的 `EnvironmentVariables` 注入 `CA_DISABLE_SECURE_INDICATOR=1`。
- **主机测试**：扩展 `test_restore_jobs.py` 增加 4 条反向断言（任一项未生效必败）。
- **同步收口 P0.4**：按 [acceptance/README.md](acceptance/README.md) 完成 C1 `v57` 目视截图、C2 外观（待 S0.3 复测后）与 Metal 加速验收（前置已过 `build-preflight/test_gpu_inputs.py`）。

---

### Stage 1：高 ROI 内核安全止血、稳定性与性能跃升（合入下一轮 `.github/workflows/kernel.yml`）

> 所有内核改动均写在 `haotian-port/*/apply_kernel.py`（对固定上游提交做唯一锚点替换，不提交改过的内核源码），并配套改回旧值必败的主机测试且接入 [.github/workflows/kernel.yml](../.github/workflows/kernel.yml)。

#### S1.1 紧急安全止血：门控 K90 `annibale_mic.c` 禁触 `GPIO182/183`

- **目标文件**：[audio/apply_kernel.py](audio/apply_kernel.py)（作用对象 `.tmp/kernel-ref/xnu/files/bsd/dev/annibale/annibale_mic.c`）、新增对应主机测试。
- **具体改动**：在 `annibale_mic.c` 的 `mic_hw_prepare()` 入口增加门控：当 `fb_haotian == 1` 且显式 `haotian_mic == 0`（默认 `0`）时，打印一次性禁用日志并直接返回 `ENODEV`，绝不执行 `GPIO182`（天通卫星天线开关）、`GPIO183` 及 LPI `gpio12/13/17/18` 的配置；保留 K90（`fb_haotian == 0`）原行为不变。
- **主机测试**：校验锚点唯一性与幂等性；静态断言 `haotian` 路径在返回前不引用 `PIN_DMIC23_EN`/`182` 与 `PIN_DMIC01_EN`/`183`。
- **实机判据**：系统运行中无误动 `GPIO182/183` 日志，若有进程尝试打开录音设备则安全返回 `ENODEV`。

#### S1.2 消除 29/56 崩溃风暴：`kern_minimac.c` 补 `SANDBOX_SYSCALL_CHECK (2)`

- **目标文件**：新建 `haotian-port/sandbox-blastdoor/apply_kernel.py` 与 `test_apply_kernel.py`，接入 `kernel.yml`；作用对象 `.tmp/kernel-ref/xnu/files/bsd/kern/kern_minimac.c:390-417`。
- **具体改动**：在 `minisandbox_policy_syscall()` 中新增 `request == 2`（`SANDBOX_SYSCALL_CHECK`）分支：受 boot-arg `sandbox_blastdoor`（默认 `1`）控制，当 `p->p_comm` 含 `"BlastDoo"` 或 `filter == 0`（检查自身是否已沙盒化）时返回 `1`（已沙盒化），消除 `"BlastDoor cannot run unsandboxed."` 无限崩溃；同时打一次性诊断日志 `minisandbox: request 2 ... answered`。
- **主机测试**：编译抽取后的条件逻辑跑主机单测（覆盖 `BlastDoo`、`filter==0`、`sandbox_blastdoor=0` 及其他进程放行，改回 `return 0` 必败）。
- **实机判据**：开机 180 s+ 后用 `read_dsu_apfs.py` 检查 CrashReporter，`MessagesBlastDoorService` 新增崩溃 = **0**。

#### S1.3 DPU 12.0 QSEED3LITE 硬件上采样（120 Hz 省 ~2.1 GB/s CPU 缩放带宽）

- **目标文件**：新建 `haotian-port/display-dpu-scale/apply_kernel.py` 与 `test_dpu_scale.py`，接入 `kernel.yml`；作用对象 `.tmp/kernel-ref/xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc`（与既有 `haotian-port/display*/apply_kernel.py` 零冲突）。
- **四处精确锚点改造**：
  1. `struct dpu_scale_plan_t`：`uint32_t preload;` → `uint32_t preload[2];`
  2. 新增 `static TUNABLE(uint32_t, gDpuSeam, "dpu_seam", 1);` 与 `fb_haotian` 判定读取；
  3. `dpu_scale_plan()`（L185）：`fb_haotian != 0` 时将 `src_w < dst_w || src_h < dst_h` 放宽为 `src_w * 4u < dst_w || src_h * 4u < dst_h`；上采样分支使用 `init_x0 = 0, init_y = 0`，并在 `dpu_seam == 1` 时启用 `DPU_SEAM_OVERLAP = 2`（`vig0` 读 `0..split_x+2`、`pre_x = 4`；`vig1` 读 `split_x-2..src_w`、`pre_x = 6`；`pre_y = 2`），保证 `x=720` 中缝双线性滤波有真实邻域像素；K90 下采样路径保持逐字不变；
  4. `flip_config_scale()`（L311）：`flip_wr(q + FLIP_QSEED3_PRELOAD, plan.preload[p]);`
- **物理显存预算（`splash_region` = `0xfc800000`，共 43 MiB）**：
  - **首轮方案 A（推荐）**：保持当前 `1320×2868`（`stride=5312`，单帧 14.53 MiB），2 槽 × 16 MiB = **32 MiB ≤ 43 MiB**，直接复用现有双缓冲与 `fb_host_manual=1` 120 Hz，**不改三缓冲逻辑**。
  - 默认保持 `fb_dpu_scale=0`，仅在单变量实验时传 `--cmdline-extra "fb_dpu_scale=1"`。
- **主机测试**：`test_dpu_scale.py` 以 `-DFB_DPU_SCALE_HOST_TEST` 编译 `dpu_scale_plan()`，断言：
  - `1320×2868 -> 720+720×3200`（`stride=5312`）：`scale_enable=true`、`src_w[0]=662`、`src_x[1]=658`、`src_w[1]=662`、`preload[0]=0x02040204`、`preload[1]=0x02060206`、phase step 在合法掩码内；
  - `1206×2622 -> 720+720×3200` 合法；
  - K90 下采样 `1206×2622 -> 578+578×2510` 回归逐位不变；
  - 回退补丁后 `1320×2868 -> 720+720×3200` 必败。
- **实机判据**：`oem log` 出现 `DPU QSEED3LITE scaling ready` 且缩放帧计数递增；`oem screenshot` + **用户目视确认** 120 Hz 清晰、屏幕中央 `x=720` **无竖缝/错位**、锁屏/多层覆盖层 fallback 及关屏唤醒无花屏。

#### S1.4 VM 碎片化与 `MiniIOSurface` OOM 防护

- **目标文件**：新建 `haotian-port/vm-oom-guard/apply_kernel.py` 与 `test_vm_oom_guard.py`，接入 `kernel.yml`。
- **三处具体改动**（借鉴对方 `kernel-0086` / `kernel-0109`）：
  1. `xnu26/patches/75-osfmk%vm%vm_map_store.c.patch`：将 `#define VMGO_MAX_KDATA_SIZE MiB(1)` 改为 **`#define VMGO_MAX_KDATA_SIZE 0`**（消除 16 KiB–1 MiB `KMA_DATA_SHARED` 分配的 VMGO 碎片，根治 4 MB `IOSurface` `KERN_NO_SPACE`）；
  2. `.tmp/kernel-ref/xnu/files/iokit/Kernel/MiniIOSurface.cpp:200-206` `surfaceMemory()`：首次 `inTaskWithOptions()` 返回 `NULL` 时，在 `gSurfaceLock` 下摘取清空空闲 `gSurfaceKept[4]`（最多 60 MiB）、**锁外 `release()`** 后重试一次分配；
  3. `MiniIOSurface.cpp:693` OOM 日志：增加指数退避计数器（第 1、2、4、8… 次打印），并附带 `vm_page_free_count` 与 `vm_page_wire_count` 快照。
- **主机测试**：C++ stub 单测验证首次分配失败且 `gSurfaceKept` 非空时驱逐重试成功、连续 100 次 OOM 日志条数 `<= 8`；改回旧值必败。
- **实机判据**：连续切换音乐/相簿/Safari/设置 15 分钟，`oem log` 无 `MiniIOSurface` OOM 刷屏或异常强退。

#### S1.5 ADSP 250 µs 活跃窗轮询 + GPR 锁解耦 + `GPIO67` 原厂极性核查

- **目标文件**：新建/扩展 `haotian-port/audio/apply_kernel.py`（作用对象 `.tmp/kernel-ref/xnu/files/bsd/dev/annibale/annibale_adsp.c`），以及只读取证文档。
- **具体改动**（借鉴对方 `kernel-0106` / `kernel-0116`）：
  1. **250 µs 自适应轮询**（`annibale_adsp.c:1178-1186`）：新增 `aadsp_last_rx_ns`，在最近 1 s 内收到过 GLINK RX 或 `annibale_audio_reach_is_active() || annibale_mic_is_active()` 时，轮询周期降至 `250 µs`（否则保留 `5 ms`/`20 ms` 空闲退避），为 SSC 传感器与未来独立录音降低延迟；**暂不移植**对方 `SCM_PAS_SHUTDOWN (0x42000206)` 到退出链，以免破坏热重启回 Android。
  2. **GPR 同步/异步锁解耦**（`annibale_adsp.c:906-1014`）：拆为 `aadsp_sync_lock`（仅 `wait_ms > 0` 持有，保护 `aadsp_wait_*`）+ `aadsp_tx_lock`（仅保护写环与 `wait` 初始化，**在进入 `msleep` 前释放**），锁序固定 `aadsp_sync_lock -> aadsp_tx_lock`，防止全双工场景下同步 PRM/建图阻塞异步 PCM `OP_WRITE`。
  3. **`GPIO67` 原厂极性只读核查（先查证、不盲改）**：对方 `kernel-0088` 将 `GPIO67` 置 LOW 为扬声器模式，而本仓 [audio/haotian_cs35l43_play.inc](audio/haotian_cs35l43_play.inc)（第 432 行）播放时置 HIGH。按 [ANDROID-DRIVERS-20261217.md](ANDROID-DRIVERS-20261217.md) §8 检查表，**先从手机只读提取 `/odm/etc/audio/sku_sun/mixer_paths*.xml` 核对 `rcv_gpio_high`/`rcv_gpio_low` 映射**；未取得原厂依据前绝不修改第 432 行。
- **主机测试**：锚点替换与幂等测试 + 并发锁序桩测试（验证 `msleep` 期间异步 `OP_WRITE` 不阻塞）。
- **实机判据**：播放 `completion_error == 0`、`frames a second` 稳定 `48000±5`、900 s 回归通过。

#### S1.6 GPU DCVS 精细控温 + PSCI 启动宽限 + 电池总线小修 + `var.skel` 扩容

- **四项低风险小改动**（可拆为独立 `apply_kernel.py` 脚本与测试并接入 `kernel.yml`）：
  1. **`haotian-port/gpu-dcvs/apply_kernel.py`**（`adreno8_hfi.c` / `adreno8_hwsched.c`）：新增 `adreno8_boost_lvl`（默认 `7` = 607 MHz 触控上限，防止 `adreno8_speed=10..14` 时轻触直冲满频）、可选 `adreno8_tick_ms`（默认保留 `100`）/ `adreno8_frame_us`（默认 `0`）、以及 `adreno8_fault_cool_down()`（未恢复 fault 时一次性发 HFI 30 降回 OPP 1 = 160 MHz 防干烧）。**必须保持 `dcvs_drain=1`**（遵循对方 `kernel-0077` 稳定性教训）。
  2. **`haotian-port/psci-tune/apply_kernel.py`**（`psci_smp.c`）：补 15 s CL5 启动宽限 `psci_cl5_ready_abs` 并校验从核已达 `PSCI_SMP_CPU_RUNNING`，杜绝早期从核拉起阶段误入 CL5 的竞态。
  3. **[driver-bringup/apply_kernel.py](driver-bringup/apply_kernel.py)**（`annibale_battery.c:797`）：补 `if (cfg & (1u << 11)) cfg |= (1u << 12);`（`EGPIO_APPS` 兜底）；在 `haotian_battery_readonly` 路径改为**每读 1 个字即恢复 QUP1 SE5 `GPIO_IO + GPIO_CFG`**（保留现有总线空闲检测、50 ms 可睡眠时钟拉伸与 9-clock 死锁恢复），大幅缩短与 `0x6e` 电荷泵/`0x77` HL7603 的总线碰撞窗口。**保留 `battery_readonly=1` 五重隔离不动**。
  4. **`var.skel` 缓冲扩容**：[persist-var/helper/init_mount.inc](persist-var/helper/init_mount.inc) 将 `skeleton` 读取缓冲从 16 KiB 扩至 **32 KiB**（C2 感测器已用 11.8 KiB = 72%，防止后续叠加配置撞上限）。
- **可选实验警告**：若未来实机统计证实 `adreno8` map TLB 为热点并想试 `adreno8_map_tlb_sync=0`（跳过 map 时 TLBIVA），**强制前置条件**是先在 `adreno8_bo_release()` 中把清除尾部 `bo_guard_pte`（有效只读零页）时的范围 `size + SMMU_GRANULE` 同步做 TLB 失效；漏掉此步会导致复用 IOVA 读到脏零页引发花屏或 GPU fault！

---

### Stage 2：工程基建门禁固化与用户态 CI 升级

#### S2.1 新增 `.github/workflows/check.yml`（Ubuntu push/PR 自动门禁）

- 借鉴对方 `check.yml`：每次 `push` / `pull_request` 自动在 Ubuntu runner（约 2–5 min）执行：
  1. [AGENTS.md](../AGENTS.md) §6 规定的全部主机测试脚本；
  2. **补入现存但漏接的 `haotian-port/unixnu-wifi/test_apply_minicrypto.py`**；
  3. 新增轻量 `verify-kernel-gates.py` 静态校验（检查 `kernel.yml` 步序、每个新增 `apply_kernel.py` 均有配对主机测试、`shellcheck` 校验 shell 脚本）。

#### S2.2 `kernel.yml` 产物清单 + post-build 门禁 + 侧车 SHA 校验

- **目标文件**：[.github/workflows/kernel.yml](../.github/workflows/kernel.yml)、[audio/pack_kernel.py](audio/pack_kernel.py)、[persist-var/scripts/build_payload.py](persist-var/scripts/build_payload.py)、[autoreboot-fix-20261215/scripts/boot_autolock_monitor.py](autoreboot-fix-20261215/scripts/boot_autolock_monitor.py)、[STATUS.md](../STATUS.md)。
- **具体步骤**：
  1. 在 `kernel.yml` 编译完成后生成 schema-1 `build-manifest.json`（记录 git commit、upstream ref、全部 `apply_kernel.py` 脚本 SHA256、工具链版本与输出产物 SHA256）并上传。
  2. 新增 post-build 二进制门禁：校验 `mach.development.bcm2837` 的 Mach-O arm64e 魔数及关键字符串/符号（`unixnu-wifi: board ready`、`haotian: the CE SHA-512 path`、`0x1554`/亮度限幅、`battery_readonly`、`ktrace-bg`、`haotian_audio_play`、`BlastDoo`），任一缺失即构建失败，彻底摆脱 `.tmp/kernel-packed-unixnu33`（`95da499c`）孤本风险。
  3. **审查 `mc_ce_arm64.c` 剩余 NEON clobber**：核查 `.tmp/kernel-ref/xnu/files/osfmk/minicrypto/mc_ce_arm64.c:373,425,566,673` 四处 `#ifdef KERNEL` 下省略 `v0..v18` clobber 的函数（`aes_cbc_decrypt`、`pmull64`、`sha256_compress`、`sha512_compress`），视需要补齐 clobber 或在 `test_apply_minicrypto.py` 增加 SHA-384/512 自测向量编译验证。
  4. 在 `audio/pack_kernel.py` 输出轻量 provenance sidecar 绑定 CI 裸内核 SHA256；`build_payload.py` 原子写 `payload.bin` + `.sha256` + `payload-manifest.json`；`boot_autolock_monitor.py` 上机前强制核对 manifest SHA256 与 loader 版本，并将过时的默认 `--fingerprint aefd51cae6dc43a4` 改为必填（或从本地配置读）。
  5. 同步更正 [STATUS.md](../STATUS.md) 中关于工程差距 1/3 的过时表述。

#### S2.3 用户态 CI（`to-mid/haotian-kernel-ci`）四项关键升级

1. **着色器后台编译降优（`patches/annibale/0001..0002`）**：将 `.tmp/kernel-ref/tools/userland-driver/annibalemetal_prewarm.inc:622` 从 `QOS_CLASS_UTILITY` 改为 `QOS_CLASS_BACKGROUND`；将 Mesa `ir3-compile-steal.patch` 的后台编译队列从 `USER_INITIATED` 改为 `BACKGROUND`（保留 `ir3_get_shader()` 前台 draw steal 逻辑）。编完须过 `build-preflight/test_gpu_inputs.py`。
2. **`sb26-activation` 选择器化与 `v57` 安全防护（借鉴 `kernel-0057/0058/0062/0063`）**：
   - 以 ObjC selector hook `SBLockdownManager`（`isActivated` / `_setupActivationState`）替代 D27AP `0x224523dc0` / V57AP `0x22452fdc0` 硬编码偏移；
   - 增加 `CASecureIndicatorLayer` 4 方法向 `CALayer` 委托（`_copyRenderLayer:layerFlags:commitFlags:`、`_renderLayerDefinesProperty:`、`_renderLayerPropertyAnimationFlags:`、`didChangeValueForKey:`）；
   - `SiriPresentationViewController prewarmOrbViewShaders` 在 Metal=nil 时跳过；
   - 审计全部 `__attribute__((constructor))`，将 `CFPreferences`/XPC 等同步调用以 `dispatch_async` 移出 constructor，并统一 arm64e `ptrauth_strip` 地址比较宏（保留原指针 PAC 签名）。
3. **`backboardd` HID 非阻塞与触摸自愈（借鉴 `kernel-0078`）**：核查并移除 HID 属性回调（`service_copy_property`/`service_set_property`）内的同步 `/dev/console` 写（防 ~33 ms Mach RPC `10004003 MACH_RCV_TIMED_OUT`）；将 `input_thread` 与输入队列升至 `QOS_CLASS_USER_INTERACTIVE`；增加 12 s `touch_watchdog_thread`（仅走 HID 状态重同步，最多 3 次，**绝不触碰内核 `touchscreen=` 硬件复位**）。
4. **`AnnibaleAudio.driver` 三项小增强（借鉴 `kernel-0075/0125/0126`）**：核查并补齐每次 `StartIO` 递增 `d->seed` 并在 `get_zero_time_stamp()` 返回、`sink_open()` 失败后可重试（不永久锁死 `-2`）、`speaker_peak` 统计日志。**严守 §3 红线：绝不改变 K90 HAL 的 `TIMESTAMP_PERIOD=16384`、`ClockDomain=0`、`Latency=0`、`words[8]`。**

---

### Stage 3：无线双翼完善（Wi-Fi 5 GHz 深水 + 蓝牙用户态 `bt=4`）

#### S3.1 Wi-Fi 5 GHz 与 Apple80211 P21 补全（不回归已通过的 WPA2-PSK）

1. **[unixnu-wifi/apply_peach.py](unixnu-wifi/apply_peach.py)**（需先对照 `aa9a1b02` 锚点）：
   - 纳入仓库内已有但漏装的 `haotian-port/sensor-wifi/ath12k/0005-single-pdev-regulatory.patch`（修复 `reg.c` band 索引 bug 与 `single_pdev_only` 下 CN 空 6 GHz 丢 5 GHz）；
   - `core.c`：增加 DBS skip 门控（默认跳过 `WMI_HOST_HW_MODE_DBS`，提供 `wifi_hwmode` boot-arg；因 Peach v2 `bd_o2.elf` 仅宣告 hw_mode 0/5，原生 `preferred_hw_mode=5`）；注：本仓已设 `.download_calib=false` 等效 `no_cbc=1`，无需移植 `ath12k-cbc.py`；
   - `hal_qcc2072.c`：修正 `.gcc_gcc_pcie_hot_rst` 从 `0x1e65304` 改为 Peach v2 的 **`0x1e40304`**；
   - `wmi.c`：补 `MODE_11AC_VHT160` 与 `wifi_skip_staps=1`（跳过 `pdev_set_ps_mode` / `set_sta_ps_param` 防 WMI credit 超时）；
   - `mac.c`：补 5 GHz EHT→VHT 降级开关（`wifi_vdev_ac=1`）、清 STA `arg.passive=0; arg.chan_radar=0`、U-NII-2E（5470–5725 MHz）CN→US 国家码切换；
   - `qmi.c`：增加 `etb_lp` QDSS 内置回退（`sink:etb_lp,0x1,0x1000; sw_pwr_mask:0x35;`），防带宽切换 `WCSS_DBG` 挂死。
2. **[unixnu-wifi/apply_board.py](unixnu-wifi/apply_board.py) 与 `mhi_pcie.c`**：在 PCIe0 RC DBI `0x184` 与 EP `0x204` 编程 LTR（`0x98 bit 10`）及 haotian DTB L1.2 阈值 **`0x40960000`**（`l1-2-th-scale=2, value=0x96`），并在 `hot_rst` 后恢复配置空间（BAR0/CMD/MRRS/LTR/L1SS/MSI）。
3. **[unixnu-wifi/board/unixnu_wifi_sta.c](unixnu-wifi/board/unixnu_wifi_sta.c) 与 `annibale_apple80211.c` 锚点补丁**：
   - `u_ops_channels()` 改调 `nw_wifi_channels_get()` 动态生成并补齐 5720 MHz 开放 5 GHz 主动信道；
   - `give_network()` IE 上限由 `1024 B` 扩至 **`2048 B`**，并**保留 `0x88c` 处 `caller_tag[64]`**（不再清零）；
   - `EVENT_ASSOC_DONE` 填入 `attempts[0]` BSSID；
   - 补处理 `set 29 (DEAUTH)` 与 `set 90 (SCANCACHE_CLEAR)`；
   - `RSSI_BOUNDS(106)` 由 `-80` 放宽至 **`-95`**（支持 boot-arg 覆盖），改善弱 5 GHz 信号可见性；
   - 填 `bss.noise = -95`（计算 `snr`），扫描超时调至 `25 s`，增加 `12 s` 无定向后台扫描冷却降温；国家码动态读取 `nw_wifi_country_get()` 替换硬编码 `"CN"`。
4. **主机测试与实机判据**：扩展 `sensor-wifi/test_apply_kernel.py`、`unixnu-wifi/test_apply_peach.py`、`test_apply_board.py`、`test_apply_link.py`（改回旧值必败）；实机单变量测试 UNII-1（36–48）、UNII-2E（100–144）、UNII-3（149–165）80/160 MHz 扫描/关联/DHCP/HTTPS + 900 s 稳定性与温度对比。WPA3/SAE（双方均未实现，属自研）与休眠重连在 5 GHz 通过后另立小项。

#### S3.2 蓝牙用户态 `bt=4` 完整闭环

1. **内核 4 项小补丁**（[bluetooth/apply_kernel.py](bluetooth/apply_kernel.py) + [bluetooth/annibale_bt_peri.inc](bluetooth/annibale_bt_peri.inc) + `annibale_bt_ios.c`）：
   - ① `bt_peri_bringup()` 末尾发 `OP_QCA_LOGGING (0xfc17, {0x14, 0x00})` 关闭固件 ACL 调试日志；
   - ② `annibale_bt_ios.c:127-207` `bt_ring_fill()` 增加 **`0x34` PERI 异步帧丢弃**（4 B 头 + `phdr[2]` 载荷）及 **`0x0edc` 调试 ACL 过滤**；
   - ③ `bt_wake_locked()`（L218–226）补 **`0xfd → 0xfc` ACK 等待循环**（最多 10×50 ms），并将交接前的 `bt_peri_ibs_sleeping` 同步给 `bt_ibs_asleep`；
   - ④ `bt_change_baud()` / `annibale_bt_uart_set_baud()` 放行 **`8000000`**（QCA code `0x15`）保持 PERI 时钟分频不误降速；核查 `bt_kctl_getopt/setopt` 对 `0x800c5414` / `0x40487413` / `0x80487414`（termios）及 `AnnibaleBT.cpp` `transport-speed` 的处理。注：iOS 26.6.2 `BT_HCI_TRANSPORT=H4:POSIX` 不打开 `/dev/btwake`，无需移植。
2. **用户态 3 项装配（严守公开仓红线：不提交任何 Apple 二进制）**：
   - ① [launchd-jobs/restore_jobs.py](launchd-jobs/restore_jobs.py) 新增 `--enable-bluetooth`（默认关闭），放行必要蓝牙守护进程；
   - ② 新增独立开源 `bluetool.c`（占住 `com.apple.BlueTool` MachService，轮询 `kern.annibale.bt_ready`/`bt_ended` 最长 40 s 后返回 `result=0, manufacturer=15`）；
   - ③ 编写本地提取/修补脚本（参照 `.tmp/ref-annibale/tools/k90auto/package_bluetooth.py`）：从本机 23G90 系统盘提取 `/usr/sbin/bluetoothd`（校验基线 SHA256 `a2a60653…`），在偏移 `0x581208` 与 `0x581210` 打 2 条 ARM64 NOP（`1f 20 03 d5`），保留原 entitlements 做 ad-hoc 重签；配套 plist 设 `BT_HCI_TRANSPORT=H4:POSIX`、`BT_CHIP=ACI BT`、`RunAtLoad=true`、`KeepAlive=false` 打入 `.tmp/` RAM 盘。
3. **主机测试与实机判据**：单测 `0x34`/`0x0edc` 帧过滤、`--enable-bluetooth` plist 输出与 `bluetoothd` 补丁锚点；`build_payload.py --wifi --bt 4` 上机 → `kern.annibale.bt_ready=1`、`bluetool` 返回 `manufacturer=15`、`bluetoothd` 零崩溃 → 设置页可开蓝牙、显示正确 MAC、扫描并配对真实 BLE/经典设备（**用户确认**）。

---

### Stage 4：新外设独立专项（每项开工前须先提交独立方案给用户选择/确认）

#### S4.1 振动 CS40L26A（ROM 模式，无需外部 `.wmfw`）

- **硬件与总线拓扑**（已交叉确认 `.tmp/haotian.dts:26298-26332` 与 `12864-12872`）：与双 CS35L43 功放共用 `i2c@980000`（GPIO64/65、`ldob15` 1.8 V、`amp_lock` 互斥锁），从机地址 `0x43`（`DEVID=0x40a260, REVID=0xa1`），IRQ=GPIO197，复位=**PM8550 GPIO1（SPMI `0x188`, ch 608）**。
- **具体步骤**：
  1. 在 [audio/apply_kernel.py](audio/apply_kernel.py) 从 `annibale_audio_amp.c` 导出带锁共享函数 `haotian_amp_bus_i2c_be32_read/write(addr7, reg32, val)`（仅允许 `0x40/0x42/0x43`，共用 `amp_lock` + `EGPIO_APPS BIT(12)` + 恢复 `CFG/IO`；**绝不另起无锁 GPIO64/65 bit-bang**）。
  2. 新建 `haotian-port/haptics/haotian_cs40l26.inc` 并扩展 [haptics/apply_kernel.py](haptics/apply_kernel.py)，在 `fb_haotian=1` 下复用 `/dev/annibale-haptic` 与 `MiniAHSFirmwareReadyNotifierStart()` 实现分级 `hv_haptic`：
     - `=1`：只读核验 PM8550 GPIO1 `owner==0 && type==0x10 && subtype∈[0x10..0x13]` 与 `0x43`（不写）；
     - `=2`：释放 GPIO1 读 `DEVID/REVID/BST_IPK/HALO_STATE` 后立即恢复原寄存器（无振动）；
     - `=3`（Level A）：单次 130 Hz / 200 ms ROM buzz（`BST_IPK 0x3808` **只降不升钳制 `<=0x24` = 2.6 A**、`F0_OTP 0x02802128=0x00208000`、`BUZZ_FREQ 0x02807008=130`、`BUZZ_LEVEL 0x0280700c=0x48`、`BUZZ_DUR 0x02807010=50`、`MBOX 0x13020` `BUZ_PLAY=0x01800080`）+ `PAUSE (0x05000000)` + `HIBERN (0x02000004)` + 恢复；
     - `=4`（Level B/C）：4 ms `IDLE/TAP/LOOP/REST` 状态机（门限 `64`、tap `32 ms`/`8`、续播 `180 ms`、单次上限 `1000 ms`、热预算 `6000 ms`、`thread_call` 看门狗 `1250 ms`、`IRQ1_EINT1 0x10010` 50 ms 故障轮询、`ENXIO` 保护与 `quiesce` 复位恢复）。
  3. 新增 freestanding arm64e `haptic_check`（Level B 工具，限制 ≤5 脉冲 / ≤3 s）与 ASan/UBSan 主机测试（覆盖 `owner!=0` 拒写、`BST_IPK` 只降不升、1000 ms 截断、热预算、看门狗、`IRQ1` 锁死、`quiesce` 恢复），接入 `kernel.yml`。
  4. **严格按 A → B → C 分档验收**（首次起振须用户在场、异常立即 `oem stop`）：Level C 前须核对当前 D27AP 系统盘 `/Library/Audio/Tunings/<Board>/Haptics/hapticengineconfig.plist` 路径与 `audiomxd` 健康（依赖 S0.1），**只有 C 级通过才写「系统振动完成」**。

#### S4.2 麦克风 WCD9395 + LPI DMIC（通话上行 / 录音）

- **前置必做**：从手机只读核对 `/odm/etc/audio/sku_sun/mixer_paths_sun_mtp.xml`。
- **已与本机 `.tmp/haotian.dts` 交叉验证的硬件拓扑**：
  - `wcd939x-codec`：供电 `ldob15`（1.8 V）、`bobb1`（3.296 V）、`ldoi2`（1.2 V）；复位脚 = **TLMM `GPIO101`**（绝非对方旧文档 `PKR110_PORTING_AUDIT.md` 误写的 `GPIO152`）；`MICBIAS1..4 = 2750 mV`（`0xabe`）；
  - SoundWire：LPI TLMM `0x07760000` `gpio0`(CLK)/`1`(DATA0)/`2`(DATA1)/`14`(DATA2)，`va_swr_master` (`0x07630000`) slave `0x0223`；
  - **关键耦合**：主/副麦为 **LPI DMIC**——`dmic1`（DMIC0，`gpio6/7`）由 `MICBIAS3` 偏置、`dmic3`（DMIC2，`gpio8/9`）由 `MICBIAS1` 偏置；因此**即使采 DMIC 也必须先点亮 WCD9395 并开 `MICBIAS1..4`**；
  - AudioReach TX：VA DMIC `/16`（1.2 MHz）、TX 宏 **DEC2（`slot mask=0x4`）**、`RXTX LPAIF 1`、`TX_CDC_DMA_TX_3 (intf 4)`、**0 dB 数字增益**（消除 `kernel-0117` 前 +12 dB 削波）。
- **步骤**：新建 `haotian-port/mic/` 实现独立 haotian 路径（严禁触碰 `GPIO182/183` 与保留脚 `36..39, 48..51, 74`），接入 S1.5 的 `adsp_mic_active` 与拆锁；用户态同步 Codec `MCCs`（`MaxInputChannelCount=4`）、`DisableSpeechDetectionRoute=YES` 及 App 侧 `AVAudioApplication` 权限钩子（绝不注 `audiomxd`）。
- **实机判据**：WCD9395 `CHIP_ID` 与 SWR `0x0223` 枚举成功 → 静音/人声产生非零未削波 48 kHz PCM（核对 RMS/peak）→ VoiceMemos 录音经 HALO 扬声器回放，**用户确认**清晰可辨。

#### S4.3 后置 TCS3408 ALS 增强（可选，视 S0.3 实测决定）

- 若 S0.3 修复后屏下前置 TCS3720 仍受 OLED 自发光漏光严重干扰，再于 `annibale_sensors_ssc.inc`（`fb_haotian=1` 门控）扩展 `f32[6]` + `data[1]` raw 回退，并订阅 `"ambient_light_back"`（枚举时显式排除 `tcs3720`/`flicker`/`flight`/`cct`/`_strm`/`prox` 防误绑），同时核查 `input26` 初始 `lux=0` 派发时机。

---

### Stage 5：远期专项 — 蜂窝基带 + QTEE/RPMB + 短信/通话 UI（须先获用户明确同意解除 `modem=` 禁用）

> **当前红线**：[AGENTS.md](../AGENTS.md) §2 与 [ANDROID-DRIVERS-20261217.md](ANDROID-DRIVERS-20261217.md) §3 明确禁用 `modem=`，精确原因有四：① `annibale_modem_svc.inc:230` 的 SERVREG `.jsn` 保护域表来自 Redmi K90，未对照 haotian `modemfirmware_a` 审计；② 缺 QTEE/RPMB/`qteels 0x0423` 时 MPSS Smart Transmit（Feature `1118`）约 **213 s** 触发 `rtsar_framework.c:3546` 断言崩溃；③ haotian 独有天通卫星 GPIO（2, 14, 83, 109, 125, 126, 171, 177, 178, 182, 214）与射频链路未审计；④ `annibale_ipa_data.inc:411-415` 硬编码锁死且无用户态组件。**本阶段在获得用户明确批准前只做只读方案准备，绝不动代码或上机。**

- **物理地址核对事实**：`.tmp/kernel-ref` 的 `annibale_modem.c` / `annibale_ipa.c` 中 SMEM `0x81d00000`、DSM1 `0x84a00000`、DSM2 `0x89300000`、MPSS `0x8ba00000` (PAS 4)、DTB `0x9b000000` (PAS 38)、IPA `0x3e00000`/GSI `0x3e04000`/fw `0x9b080000`/gsi `0x9b090000` (PAS 15)、IPCC `0x406000`、TCSR `0x1f43000` 已与 `.tmp/haotian.dts` **1:1 完全一致**。
- **M0（只读审计）**：从手机 `_a` 槽 `modemfirmware_a` 只读提取 haotian `.jsn` 保护域表替换 K90 硬编码表；确认 LUN 5 `persist` 中 `/data/pfm`、`/secnvm` 目录及本机 `qwes` TA 来源（严禁提交任何厂商 TA 到公开仓库）。
- **M1（移植 `kernel-0107` QTEE + RPMB + `qteels 0x0423`）**：
  - `annibale_ufshc_rw.inc` 最小化白名单仅放行 **W-LUN `0xC4`**（`REQUEST SENSE 0x03`、`SECURITY PROTOCOL OUT 0xB5`/`IN 0xA2`）与 3 项只读 `QUERY READ DESCRIPTOR (0x00/0x07/0x02)`（**普通数据 LUN 严格维持禁写**，同步更新 `hc_whitelist_selftest` 反向断言）；
  - 复用 `annibale_ufs_rw.inc:837-932` 已有的 `persist` ext4 只读解析器（内存影本 VFS，零闪存写）；
  - 移植 `qtee_sm8750`：ShmBridge（`0x42000c1c/0x42000c1e`）、**先调 `QTEE_SMC_QSEOS_DEREG_LID (0x72000202)` 清理 UEFI 残留 `lid=0x2000`**、`QTEE_SMC_INVOKE (0x72000602/600)` + `CB_RSP (0x72000601)`、3 个 listener（RPMB `0x2000` / 内存 FS `0x000a` / TIME `0x000b`）、`qwes`/CPFM `CheckSecured`/`CheckFeatureIds`，在 `annibale_modem_svc.inc` 注册 QRTR **`0x0423`**；
  - 分步验证：`modem=1` 单测 CPFM Feature `1118` 通过 → `modem=3`（不开 IPA）连续运行 **> 600 s**（越过 213 s `rtsar_framework.c:3546` 崩溃线，无异常发热与复位）。
- **M2（IPA v5.5 / GSI 5.0 蜂窝数据面）**：解除 `annibale_ipa_data.inc:411-415` 占位锁死，参考对方 `kernel-0098/0099/0102/0105/0112` 补齐 GSI 5.0 `EV_CNTXT_0`/`CH_CNTXT_0`/64 位 MSB-first doorbell、IPA v5.5 `PIPE_REPLICATE_EN`/TX `AGGR_EN=BYPASS`/RX HOLB 双写 `0x011f`/`ENDP_STATUS(tx)` EP22/QMAP 流控应答、双向 SMP2P IPA 时钟与运行期 `ERR_FATAL` 安全停机、SMMU SID `0x4a0` 放行；验证 WDS 数据连通、运营商 MTU 与断链重连。
- **M3（短信 / 通话 / IMS / 双卡 UI）**：内核补 `IMSA (0x21)`/`IMSS (0x12)`、双卡槽 `sim_slot_state[2]`、7 B `call_info` 与 NAS TLV `0x12` UTF-16LE→UTF-8；用户态评估轻量注入路线（`libhakios-{cellular,sms,calls}.dylib` + `APSConnection` 5 变体绕过 `imagent`/`callservicesd` 死锁，`/dev/hakios-voice` 缺失时拨号明确失败不伪造成功）vs K90 `CommCenter`。**边界写死**：严禁将「双槽 UIM 可读」写成「双卡双待」，VoLTE/VoNR 另立专项。

---

## §3 明确拒绝引入的 11 项反模式与高危陷阱

| # | 对方出处 | 拒绝内容 | 技术 / 安全风险 | 本仓库正确做法 |
|---|---|---|---|---|
| 1 | `kernel-0088` | CS35L43 DSP 旁路模式（`DACPCM1=0x08`）与 `spk_gain_db=15` | 绕过 HALO 固件保护与本机校准，违背 `AGENTS.md` §2 红线 | 保留本仓 HALO WMFW/WMDR + `crus_calr.bin` + `DACPCM1=0x36` |
| 2 | `kernel-0081` | `th_boot_grace=180`（将温控抬至 100/102 °C） | 违背 [ANDROID-DRIVERS-20261217.md](ANDROID-DRIVERS-20261217.md) 70 °C 保守线（我方无电池/壳温联锁） | 维持 `annibale_cpufreq.c` 70/65/75 °C 与 `adreno8_hfi.c` 70/60/75 °C |
| 3 | `board.dts:31` | 面板背光上限 `<0x3fff>` | 超过 `0x1554` 未联动 HL7603 3850 mV 升压，存在 UVLO/过热/老化风险 | 保留 `display-safety` 硬限 `0x0f..0x1554` |
| 4 | `kernel-0068` | 非停顿 DCVS（`dcvs_drain=0`） | 破坏 HWSCHED 切频稳定性（对方 `kernel-0077` 已自行撤回为 `1`） | 保持 `dcvs_drain=1`（`SPEED_DRAIN_US=20000`） |
| 5 | `patches/gpu2/0001..0004` | Turnip/metal2vulkan 补丁，尤其 `0002` 空 `MTLBinaryArchive` | 栈不匹配；`0002` 实测引发 12 s miss 风暴导致 **+14.7 °C** 飙温，已被对方撤回 | 保留 `AnnibaleMetal` 现有 `annibalemetal_archive.inc` 返回错误，不加空回退 |
| 6 | `kernel-0121..0125` | 向 `audiomxd` 注 ObjC dylib、实验性 Exclaves MG GOT hook、改写 K90 HAL 参数（`Latency=960`/`ClockDomain=1`/`TIMESTAMP_PERIOD=1920`） | 对方 `0122/0125/0126` 证实导致 Speaker `WriteMix` 静音并卡死 VoiceMemos，已全面回退 | 保持本仓纯 C `__DATA,__interpose` 与 K90 HAL 基线 |
| 7 | `kernel-0122` 前方案 | 对 iOS 26.6.2 `MGCopyAnswer` 做 16 B ARM64 inline 覆盖 | 该函数仅 **8 字节**，会直接踩坏邻近 `MGGetBoolAnswer` | 继续使用 `__DATA,__interpose`；任何 inline hook 必加 `dladdr(p)!=dladdr(p+12)` |
| 8 | `d37ce64` / `944f6a00` | 将 `aonsensed` 加入 DENY 或 XPC sink（`RunAtLoad=true`） | 对方 `18d8f0b7` 证实直接导致扬声器与触觉全部失效 | 绝不把 `aonsensed` 列入 DENY 或 sink；若用 sink 必须 `RunAtLoad=false` |
| 9 | `pack-darwin26-boot.sh:893-895` | 向 `backboardd` 注入亮度 hook 或向 `mobileactivationd` 注未处理 arm64e PAC 的 dylib | 引发约 50% 偶发无触摸启动 / arm64e PAC 崩溃 | 绝不往 `backboardd` 注亮度 hook；全仓统一 `ptrauth_strip` 仅用于比较 |
| 10 | `kernel-0087` | 单独开启 `adreno8_map_tlb_sync=0` | 本仓 `adreno8_bo_release()` 依赖下一次 map 的 TLBIVA 冲掉尾部 `bo_guard_pte` 只读零页；漏改会导致花屏/fault | 若实验则**强制配套**在 `adreno8_bo_release()` 失效 `size + SMMU_GRANULE` |
| 11 | `kernel-0104` / 旧文档 / `cache_dump.c` / OpenCore | 整份照搬 `battery_sm8750.c`；抄 `PKR110` 误写的 `GPIO152`；引入 `cache_dump.c`；搬用 OpenCore 内存图 | 电池缺空闲检测/`GPIO_IO` 恢复/40 ms 拉伸；WCD 复位实为 `GPIO101`；本仓 DSU 持久化不需要导缓存；loader 内存图不同 | 保留 `annibale_battery.c`、用 `GPIO101`、补 `var.skel` 目录、保留 `MemoryMapLib.c` |

---

## §4 通用执行规范、主机测试与实机验收操作手册

### 4.1 主机测试（每次改动前后必跑，无需手机）

```sh
export PATH=/opt/homebrew/bin:$PATH
for t in launchd-jobs/test_restore_jobs wifi-peach-20261215/test_preflight \
         wifi-peach-20261215/test_read_firmware_fat sensor-wifi/test_apply_kernel \
         persist-var/loader/test_battery_policy persist-var/loader/test_fault_state \
         persist-var/loader/test_boot_safety persist-var/scripts/test_scripts \
         audio/test_audio_mount display-lock/test_preferences \
         build-preflight/test_gpu_inputs; do
  python3 haotian-port/$t.py || echo "失败：$t"
done
```

> S2.1 完成后，将 `unixnu-wifi/test_apply_minicrypto` 及 Stage 1/3/4 新增测试同步加入上述循环与 `.github/workflows/check.yml`；`test_restore_jobs.py <mkapfs.py>` 另跑含感测器树与整盘打包的完整测试。

### 4.2 单变量载荷打包与实机监控模板

```sh
# 载荷构建（B 类长测 --return-after 0；单变量实验通过 --cmdline-extra 传入）
python3 haotian-port/persist-var/scripts/build_payload.py --workdir WORK --no-verify-inputs \
  --mkpayload haotian-port/persist-var/loader/mkpayload.py --loader-version dsu-batt-ab-03 \
  --kernel kernel-packed --ramdisk ramdisk-target.apfs --return-after 0 \
  --cmdline-extra "<本轮唯一变因>" --output WORK/payload.bin

# 实机监控（必须传 --fingerprint f61fa44841707782；默认指纹已过时）
HAOTIAN_SERIAL=<HAOTIAN_SERIAL> python3 haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py \
  --image Mu-haotian-dsu-batt-ab-03.img --payload WORK/payload.bin --loader-version dsu-batt-ab-03 \
  --fingerprint f61fa44841707782 --seconds 300 --out WORK/run1
```

- **取崩溃报告**：`read_dsu_apfs.py --fingerprint f61fa44841707782` 从 `/private/var/mobile/Library/Logs/CrashReporter/` 读取 `.ips`（参数十六进制、4 KiB 对齐、每次 ≤4 MiB，先 `oem dsu demand`，且须新启动 loader）。
- **异常掉线排查**：先取 PMIC 复位记录（[ANDROID-DRIVERS-20261217.md](ANDROID-DRIVERS-20261217.md) §5，`boot -1` 才是掉线那次），再按 [ROOTCAUSE-20261217.md](autoreboot-fix-20261215/ROOTCAUSE-20261217.md) §4/§5（含 `/private/var` 写满查 `df -k /private/var`）判读。
- **证据归档**：每项完成后将脱敏证据放 `haotian-port/<主题>/evidence/<日期>/`，记录 loader/内核/RAM 盘/载荷 SHA256 前 8 码，更新 [STATUS.md](../STATUS.md) 与 [DRIVERS-20261217.md](DRIVERS-20261217.md) 表格后再提交。

### 4.3 不可违反的安全与公开仓库红线

- 只用 `fastboot boot` 临时启动；禁止 `fastboot flash`、`erase`、`set_active`、分区修改，禁止 `oem flash_boot` / `oem logwrite` / `oem android` / `oem dsu patch`；`oem dsu varzero`/`varpatch` 须用户明确同意；`userdata` 无备份。
- 保留 `battery_readonly=1`、`torch_ma=100`、`cam=0`、`0x1554` 亮度上限；不开 `touchscreen=`、`sensors_hw_i2c=`、`sensors_probe=`、`sensors_scan=`、`modem=`（解禁须另立方案并获用户明确同意）。
- 不绕过功放/马达保护、不调高增益；首次出声/起振请用户音量最低并在场，爆音/异响/发热立即 `oem stop`。
- 同一测试失败两次且无新证据时立即停下，把日志与两个候选原因交给用户，不盲猜。
- 公开仓库不提交 Apple 档案、厂商固件、本机校准、手机序号、MAC、SSID、密码、token 或载荷；日志先脱敏；同一时间只允许一个 AI 操作手机。

---

## §5 待用户确认的决策事项

1. **Stage 0 立即启动范围**：是否立即按序执行 **S0.1（修复铃声无声：停用整目录 `audio_hal_mount` 对照实验）**、**S0.2（三项 boot-arg 单变量实验：`psci_idle=1 psci_cl5=1`、`adreno8_speed=7/10`、`fb_threads=4`）** 以及 **S0.3/S0.4（TCS3720 覆写与 `annibale-pipeharvest`/`nircache` 目录）**？
2. **Stage 1 内核 CI 合入范围**：是否确认将 S1.1（禁触 `GPIO182/183`）、S1.2（BlastDoor 沙盒）、S1.3（QSEED3LITE 上采样）、S1.4（VM/IOSurface OOM）、S1.5（ADSP 250 µs 与锁拆分）、S1.6（DCVS/CL5 宽限/电池小修/`var.skel` 32 KiB）合并到下一轮 `kernel.yml` 云编译？
3. **Stage 4 优先级**：在无线（Stage 3）之外，**振动（S4.1 CS40L26A）**与**麦克风（S4.2 WCD9395+DMIC）**先立哪一个的独立实施与上机方案？
4. **Stage 5 基带立项**：是否同意先启动 **M0（完全只读、不启动基带）**——从本机 `_a` 槽 `modemfirmware_a` 提取 `.jsn` 保护域表并核对 `persist` 与 `qwes` 来源？解除 `modem=` 禁用将在 M0 审计完成后单独请示。
5. **工作区提交整理**：当前工作区另有未提交的 P0 工程加固改动与 [PLAN.md](../PLAN.md)、[OPTIMIZATION-haotian-hakios-20261224.md](OPTIMIZATION-haotian-hakios-20261224.md) 文档；是否按「纯文档先行、源码改动另开分支走 PR」规则分批整理提交？
