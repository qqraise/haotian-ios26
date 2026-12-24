# haotian-ios26：小米 15 Pro 上的 iOS 26.6.2

在**小米 15 Pro（代号 haotian / 2410DPN6CC，SM8750 骁龙 8 Elite）**上通过 `fastboot boot` 临时引导 **iOS 26.6.2（23G90）** 的 XNU 内核与用户态。不刷写、不改分区，重启即回 Android。

本仓库是 2026-12-24 整理出的**干净基线**：合并了最新进度、删除了过时的实验目录与文档、全部文档与代码注释改为简体中文。历史交接仓库 `qqraise/haotian-ios26-port` 保留为档案，不再更新；后续优化以本仓库为基础。

## 当前状态（2026-12-24）

| 项目 | 状态 | 证据级别 |
|---|---|---|
| 稳定性（B1） | 连续 2 × 900 s 不掉线 | 实机日志 |
| 系统服务（B2）：音乐／相簿／电话／拖曳／绘图／截图 | 全部可用 | 用户确认 |
| 喇叭（B3）：T/B 两声道测试音 | 可用 | 实机日志＋用户确认 |
| 系统铃声路由（D27 音频身份） | 路由已打通，待人工听感确认 | 实机日志 |
| Wi-Fi（B4）：WPA2-PSK 连线＋Safari 上网 | 可用（WPA3/SAE、TKIP 未实作） | 实机日志＋用户确认 |
| 蓝牙扫描（B5）：PERI 固件加载＋LE scan（29 设备） | 内核级可用；iOS `bluetoothd` 用户态未做 | 实机日志 |
| 身份 `v57`（C1） | 180 s 实机通过；UI 目视截图可补 | 实机日志 |
| 感测器（C2）：加速度计／环境光／接近 | 60 s 实机通过 | 实机日志 |
| 相机／振动／行动网路／影片硬解 | 未做 | — |

详细状态、验证产物 SHA256 与差距盘点见 **[STATUS.md](STATUS.md)**；AI 工作守则见 **[AGENTS.md](AGENTS.md)**；已作废的路线与负面知识见 **[DEAD-ENDS.md](DEAD-ENDS.md)**。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `AGENTS.md` / `STATUS.md` / `DEAD-ENDS.md` | 工作守则、当前状态、负面知识 |
| `haotian-port/` | 主工作区：自研驱动源码、构建与上机工具、各主题证据 |
| `haotian-port/persist-var/` | 加载器源码（`loader/`）、payload 构建脚本、`/private/var` 持久化 |
| `haotian-port/launchd-jobs/` | RAM 盘构建（`build_ramdisk.py`）与 560 个按需服务恢复 |
| `haotian-port/build-preflight/` | annibale GPU 输入硬检查（zap／AIR 架构）与构建前置测试 |
| `haotian-port/acceptance/` | 上机验收判据模板与 P0.4 待用户确认清单 |
| `haotian-port/audio/` | CS35L43 喇叭（TDM lane 1／GPIO124）、音频身份、测试音 |
| `haotian-port/unixnu-wifi/` | 完整 UniXNU Ath12kWifi 栈（当前正式 Wi-Fi 路线） |
| `haotian-port/wifi-peach-20261215/`、`wifi-mainline/`、`sensor-wifi/` | 内核补丁链的中间步骤（CI 线性链引用，保留） |
| `haotian-port/bluetooth/` | WCN7861 Peach v2 PERI 固件加载与 LE scan |
| `haotian-port/sensors/` | ADSP SSC 感测器（加速度计／环境光／接近） |
| `haotian-port/display*/`、`synaptics/`、`buttons-*/`、`haptics/` | 显示（120 Hz）、触控、按键、振动驱动（CI 补丁链引用，保留） |
| `haotian-port/ANDROID-DRIVERS-20261217.md` | 原厂依据与已确认差异，**改驱动前必读** |
| `haotian-port/DRIVERS-20261217.md` | 各驱动细节与状态表 |
| `tools/` | 镜像构建、APFS 工具、DSU 读写、上机与取日志脚本 |
| `github-kernel-repo/` | 用户态 CI 仓库 `to-mid/haotian-kernel-ci` 的指引副本 |
| `haotian.dtb` | 手机原生设备树（949,118 B），一切板级参数的源头 |
| `.github/workflows/` | `kernel.yml`（内核 CI 线性补丁链）、`loader-battery.yml`（加载器 CI） |

## 关键文档导读

| 想了解 | 看这里 |
|---|---|
| 为什么这么改、每个字段哪来的 | `haotian-port/uefi-haotian.md`、`haotian-port/ANDROID-DRIVERS-20261217.md` |
| 内核怎么编、CI 怎么跑 | `haotian-port/kernel-build.md`＋`.github/workflows/kernel.yml` |
| 启动链改了哪几处 | `haotian-port/xnu-boot-chain.md`、`haotian-port/uefi-boot-stages.md` |
| 根盘／用户态方案与风险 | `haotian-port/stage2-plan.md` |
| UFS 与 USB 的坑 | `haotian-port/ufs-and-usb-findings.md` |
| 内存图怎么来的 | `haotian-port/uefi-memory-map.md` |
| 面板 init 序列 | `haotian-port/panel-init-sequence.md` |
| 与最成熟移植专案（annibale）的差距 | `STATUS.md` 差距盘点、`haotian-port/upstream-flows.md`、`haotian-port/REVIEW-haotian-hakios-20261224.md` |
| 参考 haotian-hakios 的后续优化建议 | `haotian-port/OPTIMIZATION-haotian-hakios-20261224.md` |
| 基于 `haotian/dada-network@3a1cf60` 的代码级优化方案与步骤 | `haotian-port/DADA-NETWORK-OPTIMIZATION-PLAN-20261225.md` |
| 整机普查与开工清单 | `haotian-hw-inventory.md`、`haotian-iOS26-移植准备清单.md`、`haotian-整合调研报告.md` |

## 不在仓库里的东西

大文件产物一律不进仓库（`.gitignore` 排除 `*.apfs`、`.tmp/` 等）：加载器镜像、packed 内核、payload、RAM 盘、本机型校准与感测器设定树都在本机工作目录（`.tmp/`），清单与 SHA256 见 **AGENTS.md 第 5 节**。苹果文件（系统映像、dyld cache、IPSW）、厂商固件、本机型序号／MAC／token 一律不入库。

## 风险提示

- **这台机器的 userdata 没有备份**。目前只走 `fastboot boot` 内存路线，没动过 `/data`；任何分区固化步骤不可逆，必须用户明确同意并完成备份后才能做。
- 仓库为 **public**：提交前必须脱敏（token、密码、序号、MAC 均不入库；日志先脱敏）。
- 本仓库不含任何苹果二进制；`haotian-port/` 下的 `.img` 是我们自己编的 UEFI 加载器。
- 同一时间只允许一个 AI／人操作手机；操作前确认无并行 session。