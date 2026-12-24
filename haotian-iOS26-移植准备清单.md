# haotian（小米 15 Pro）移植 iOS 26 —— 基底选择与准备清单

> 目标机：`haotian` / model 2410DPN6CC / SM8750 / 骁龙 8 Elite / HyperOS 4.0 (Android 17)
> 目标系统：iOS 26.6.2 (23G90，取自 iPhone 17 V57AP) + xnu-12377.121.6
> 结论先说：**技术上不再是"不可能"，但也不是"准备一下就能做"**。这是一条 3–6 个月全职、且必然报废一台机器的路。

---

## 0. 三条结论

1. **iOS 26 已经有真机案例**，不是猜测：REDMI K90（`annibale`，SM8750）跑到 v0.2.6，小米 15（`dada`，SM8750）也已进桌面。两者与你**同 SoC**。
2. **基底这么选**：代码基底用 `hakios-arm64e-dada`（同小米平台、UEFI 可直接改板），工程规范/工具/发版流程用 `hackios-redmi-k90-annibale`（393 次提交的全过程记录就是教科书）。
3. **不要从 haotian 开始**。先用一台已在名单上的机型把工具链跑通，再动 haotian 的板级。

---

## 1. 基底项目对比

| 项目 | 定位 | 覆盖到哪 | 对 haotian 的价值 | 直接可用度 |
|---|---|---|---|---|
| `superboyyy/hakios-arm64e-dada` | 机型级 | 小米 15 / SM8750 / arm64e / iOS 26 进桌面；GPU、音频、蓝牙可用；相机、基带、HDR 未开始 | **首选代码基底**：同厂同 SoC，UEFI 是 `uefi-dada`，改板最省 | 高 |
| `iola1999/hackios-redmi-k90-annibale` | 机型级 | K90 / SM8750；双系统、Metal 硬件加速、相机、Wi-Fi、视频硬解、TrollStore 都通 | **首选工程基底**：`docs/plan`、`docs/analysis`、`docs/progress` 三套文档 + `tools/` 自动化 + 发版流程 | 高（但板子不同） |
| `UniXNU`（unixnu.com） | 框架级 | 通用 UEFI + 驱动加载 + XNU patch，角色等同黑苹果的 OpenCore | 想做得"通用"而不是"单机型硬改"时用；有设备移植指南 | 中（早期） |
| `oosexgang/hakios-xnu-kernel` | 上游 | HackiOS 内核与用户态的源头 | 所有分支的共同祖先，必须读懂 | 中 |

选择逻辑：**dada 给你"板子怎么改"，annibale 给你"工程怎么跑"**。两个都 clone，互为参照。

---

## 2. 硬前置条件

### 2.1 机器（已核实：不用再等解锁）

实机读取结果（见 `haotian-hw-inventory.md`）：

- `ro.boot.verifiedbootstate=orange`、`flash.locked=0`、`vbmeta.device_state=unlocked` → **BL 已经解锁**，不用等社区等级。
- 已有 KernelSU root（`su` 直接 uid=0，`u:r:ksu:s0`）→ 板级普查随时可做。

**没有对照机的替代方案**（这是本项目的最大变量，必须正面处理）：

1. **QEMU 先行**：kernel 线的仓库本身带 QEMU 用例（K90 保留了 `rdfile` 入口专供离线兼容测试）。先在 QEMU 上把"内核 + 用户态 + 启动卷"跑通，再上真机，能把"环境问题"和"板级问题"彻底分开——这正是对照机的价值。
2. **只做 RAM 启动**：`fastboot boot` / UEFI 从内存拉起，**不写 `boot_a`**。`boot_a`/`boot_b`、`abl_a`/`abl_b`、`xbl_a`/`xbl_b` 全程保持原样，随时能回 Android。
3. **双系统而不是覆盖**：从 `userdata`（478 GiB）划 iOS 系统盘与数据盘，Android 原封不动。
4. **保留一条母版**：动手前用 `dd` 备份主备 GPT、`boot_a`、`uefi_a` 与 `abl_a`（各 8 MiB / 5 MiB / 96 MiB，成本很低），文件放在 D 盘。
5. **日志落盘**：把 16 MiB 的 `oops` 分区当 XNU 早期日志环，panic 后重启回 Android 读回。没有串口时，这是唯一能拿到"死在哪一行"的手段。
6. **兜底**：确认 EDL/9008 能进（`fastboot oem edl` 或测试点），并有小米官方救砖包在手。

一根好线，必要时一个 USB 2.0 hub（早期引导对链路稳定性很敏感）。

### 2.2 主机环境（走云端，但要知道边界）

- **本地不需要 Xcode**：内核与用户态都交给 GitHub Actions 的 `macos-14` runner（预装 Xcode 与 Apple clang，arm64e 的 ptrauth 才有）。UEFI/EDK2 用 `ubuntu-22.04`。
- **本地仍然需要一台 Linux**：WSL2 或 Docker。用于 IPSW 解包、镜像合成、`adb`/`fastboot` 刷写与日志回读。Windows 原生解不了 APFS 容器。
- **磁盘**：C 盘只剩 16 GB（实测），**所有大文件放 D 盘（97 GB 可用）**。IPSW 11.48 GB + 三个容器 15.0 GB + 临时空间，留 45 GB 最稳。
- **CI 的硬限制**：`ubuntu-latest` 与 `macos-14` 都只有约 14 GB 可用盘。XNU + Mesa 构建必须 `free-disk-space` + ccache 才勉强；**15 GB 的根盘不要走 CI**，一定在本机做。反复失败就开 self-hosted runner（你的 PC 本身就是）。
- 工作流模板：`.github/workflows/build.yml`。

### 2.3 资料与镜像（已定位）

- **固件**：iPhone 17（`iPhone18,3` / V57AP）iOS 26.6.2（`23G90`）
  - URL：`https://updates.cdn-apple.com/2026SummerFCS/c2f9fa07-0acc-4038-99f4-d7a4b1ac9c06/iPhone18,3_26.6.2_23G90_Restore.ipsw`
  - 11,481,186,987 字节，SHA256 `df5557bbfb2461e77b85dc7bef660af40e431d27e9750087850852d6890e8a3a`
  - 已 `signed=false`：只能取文件，不能用来恢复设备。
  - 一键脚本：`tools/fetch-ipsw.sh`（断点续传 + 校验 + 解出 `os.dmg` / `systemos.dmg` / `appos.dmg`）。
- Apple 开源 XNU `xnu-12377.121.6`（iOS 26 线；注意 12377 走 Mac 构建，Linux 容器那条只覆盖 8796）。
- 高通参考：Linux `msm`/`ath12k`/`qcom` 驱动（这批项目的驱动基本是"照 Linux 的公开寄存器描述重写一遍 IOKit"）。
- UEFI 参考：`Project-Silicium/Mu-Silicium` + `7Night-kqx/uefi-dada`。

### 2.4 串口（可选，但强烈建议）

- GENI UART SE：**基址 `0x00A9C000`**，16 KiB，IRQ 为 GICv3 611（hwirq 579），115200 8N1。
- Android 侧 `console=ttynull`，且中断计数为 0 → 这个 SE 大概率没对外引出，**先找测试点**。
- 驱动实现直接照 Linux `qcom-geni-se.c` + `qcom_geni_serial.c` 的寄存器序列重写成 IOKit：先做**轮询 TX**（不依赖 GIC），能打印就算通。
- 找不到测试点就退回 `oops` 分区日志环，信息量接近串口，代价是多一次重启。

### 2.5 工具链

Python 3、7-Zip、`adb`/`fastboot`、`dtc`、img4 解包工具、apfs-tool、LLVM/aarch64 交叉工具链、Docker。

---

## 3. 技能自检（不会的话先补，别硬上）

| 能力 | 为什么必须有 |
|---|---|
| 读 XNU arm64 启动路径（`start.s` → `arm_init` → `pe_init_platform` → 平台匹配） | 90% 的时间在早期引导里 |
| 写 IOKit 驱动 | 显示、触控、PMIC、音频、Wi-Fi 全是自己写的 kext |
| 看 panic backtrace、看懂 `pstore`/NVRAM 落盘日志 | 没串口时这是唯一真相来源 |
| EDK2/UEFI 基本功 | ABL → UEFI → xnuloader → XNU 的交接全在这 |
| Mesa/NIR 或至少能跟 metal2vulkan 的 issue | GPU 走的是 Metal → Vulkan → Turnip 翻译层 |
| AI 辅助逆向的用法 | 这批项目能在两个月内推进几十批迭代，靠的就是这个 |

**没有 UART 怎么办**：零售机没串口，社区的做法是往 framebuffer 打**彩色状态带**（蓝带/青带/黄带）标记走到哪一步，再用只读 adb 回读校验值确认——UniXNU-shennong 的进度记录就是这套。要学会这个"土办法"，它是真机早期 bring-up 的主力手段。

---

## 4. Bring-up 顺序与验收标准

| # | 阶段 | 做到什么算过 |
|---|---|---|
| 1 | 环境复现 | 在参照机上，用你**自己构建**的 `boot-ios.img` 进 iOS 桌面 |
| 2 | UEFI 板级化（`uefi-haotian`） | ABL 之后 UEFI 跑起来、能读分区、能跳 `xnuloader` |
| 3 | XNU 最小引导 | 单核起来、`arm_init` 与 BootCpuData 回读一致、时钟 19.2 MHz、中断能进 |
| 4 | 存储与根盘 | UFS 读写、DSU/独立分区就位、挂上 iOS 系统盘、`launchd` 起 |
| 5 | 显示 | DPU/DSI 出图、120 Hz、亮度走 DCS |
| 6 | 输入与电源 | 触控（含 500 Hz 轮询）、按键、充电与电量上报 |
| 7 | 用户态到 SpringBoard | arm64e 用户态起、`inject` 生效、Metal 经 metal2vulkan 合成 |
| 8 | 外设 | 音频 codec、Wi-Fi/BT、相机、基带 —— 这一段没有终点，只有优先级 |

前 3 步是"能不能活"，第 4–6 步是"能不能看"，第 7 步才是"像不像 iPhone"。

---

## 5. haotian 相对 dada 的板级差异（这才是你的真实工作量）

同 SM8750 不等于同板子。下面每一项都要按 haotian 的实际器件重做/重核，**不要照抄 K90 或小米 15 的参数**：

- **面板**：15 Pro 是 2K LTPO，分辨率/时序/初始化序列与 15 的 1.5K 不同 → DSI 时序、DPU 配置、亮度表全部要重算。
- **相机**：15 Pro 多了潜望长焦，主摄与模组 ID、PDAF 通路、VCM 参数都不同。
- **充电与电量计**：K90 用的是 `BQ27Z561`，haotian 要按实际器件核对（PMIC glink 的充电属性 ID 也要对）。
- **音频**：功放型号与 `AudioReach` 拓扑要重核（K90 是 TFA9866 + CS35L43 那套）。
- **触控 IC / 振动马达**：消抖参数、采样率、CoreHaptics 波形幅值都要重新标定。
- **Wi-Fi/BT 模组与固件**：同代平台大概率同族，但固件路径与 MAC 来源要重新导。
- **UFS / 分区布局**：HyperOS 4.0 的 `userdata` 要在线划出 16 GiB 系统盘 + 数据盘。

粗略量级：上面这些"照抄改参数"能过的部分大概占 30%，剩下 70% 是逐个器件的 bring-up 与调优。

---

## 6. 风险

- **变砖**：UEFI/loader 写坏 `boot_a` 是最常见的死法，需要 EDL/9008 兜底能力。
- **数据**：解锁 BL 即清空；分区操作前必须备份。
- **安全**：这类系统的文件加密基本是关的，**不要放任何真实账号与隐私数据**。
- **法律**：仓库本身不含 Apple 二进制，但 iOS 用户态在非 Apple 硬件上运行与 Apple EULA 冲突，个人研究属灰区，别商用、别分发镜像。
- **维护**：苹果每次 iOS 大版本都会动内核 ABI（这批项目就专门有一篇 `ios26-27-kernel-abi` 差异分析），你的补丁要跟着重打。

---

## 7. 第一周可执行清单（按"没有对照机"重排）

**第 0 天：先摘掉最大的未知**

1. 确认 Gunyah/pKVM 的影响：`kvm-arm.mode=protected` + `hyp_a`/`vm-bootsys_a` 存在。查 `uefi-dada` 是怎么处理 hyp 的，判断 haotian 要"关 hyp"还是"让 XNU 上 EL2"。**这个不确定，后面所有工作都不确定。**
2. 备份：`dd` 出主备 GPT、`boot_a`、`uefi_a`、`abl_a`，存 D 盘；确认 `fastboot oem edl` 可用。

**第 1–2 天：把工具链在 QEMU 上跑通（替代对照机）**

3. 读 `annibale` 的这几份（路径已核对存在）：`docs/analysis/annibale-hw-map.md`（板级清单模板）、`docs/analysis/kernel-build-linux.md`、`docs/analysis/arm64e-userland-build-path.md`、`docs/analysis/rootfs-strategy.md`、`docs/plan/dual-boot-setup.md`、`docs/analysis/2026-10-25-usb-recovery-lessons.md`。
4. 在 QEMU 用例上跑通"内核 + 用户态 + 4 MiB 启动卷"，确认自己产出的镜像结构正确。这一步过了，真机上的失败才可能是板级原因。

**第 3–5 天：云端构建闭环**

5. Fork `hackios-xnu-kernel` 与 `hackios-xnu-userland`，套用 `.github/workflows/build.yml`，确认 macOS runner 能产出内核与用户态（先不追求与发布包 hash 一致，先求"能出产物"）。
6. 本机 WSL2 跑 `tools/fetch-ipsw.sh` 取三个容器，按 `rootfs-strategy.md` §7 的顺序准备写盘方案。

**第 6–7 天：板级落点**

7. 从 `uefi-dada` fork 出 `uefi-haotian`：先只改"能跑起来 + 能读分区"，不碰显示。`uefi_a` 有 5 MiB 现成落点。
8. 用 `haotian-hw-inventory.md` 逐项填你自己的 `haotian-hw-map.md`，把"复用/重写"两栏标清楚。

> 顺序原则：**先证明"我的东西是对的"，再证明"板子能跑"**。没有对照机时，QEMU 就是那台对照机。

---

_参考：`superboyyy/hakios-arm64e-dada`、`iola1999/hackios-redmi-k90-annibale`、`oosexgang/hakios-xnu-kernel`、`UniXNU/UniXNU`、`Project-Silicium/Mu-Silicium`、`7Night-kqx/uefi-dada`。_
