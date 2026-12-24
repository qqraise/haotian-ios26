# 对齐 Mainline 与 iola1999/hackios-xnu-kernel 的 Wi-Fi 路线探索（2026-12-24）

状态：**只做上游对照与方案，不改内核、不改手机**。B4 仍为「未通过、根因已定位在自写 MHI／临时 ath12k 架构」，现行基线仍是 `b24f07fc`／kernel `f1ede8bd`。

## 1. 这次看了什么

| 对象 | 版本 | 用途 |
|---|---|---|
| `anfishes/XiaoMi15pro-Mainline` | `8e983efe`（2026-12-07） | 同机型的 Linux 主线移植（README 自述 Wi-Fi 7／WCN7860 `ath12k_wifi7` 于 2.4/5 GHz 可用；未独立重跑） |
| `yzddmr6/linux-sm8750-piano` `piano/dev` | `7f8d6bed`（Makefile 为 Linux 7.2.15；README 写 7.2.10-piano8） | Mainline 的 `ath12k`、MHI、QRTR、QMI 与 WCN7860 实际源码 |
| `iola1999/hackios-xnu-kernel` | 远端 `ce620f80`，本机 `3a77e8e` | 我们的内核上游；两者只差 1 个 graphics 提交，**Wi-Fi 路径没有更新** |
| `haotian-port/wifi-unixnu`／`unixnu-wifi` | 既有提交 `c49a530`、`aa67d0d` | 既有的 UniXNU 完整栈方案（阶段 0／1 只编译、未链入） |
| 本机失败日志 | `.tmp/local-inputs/work/b4-wifi-run1/t0180.log` | 轮次 A／B 的 step 7／8 实机证据（不提交） |

> 提醒：Mainline 是第三方仓库自述在真机可用；本轮没有第二台手机或 Linux 环境可重跑，只当上游依据与程式对照，不当成我们的验收证据。

## 2. 对照结果（谁负责哪一段）

| 层 | Mainline（Linux 7.2.15） | iola1999／K90 现况 | haotian 现行 |
|---|---|---|---|
| WCN7860 PCI 探测 | `ath12k/wifi7/pci.c`：`WCN7860_DEVICE_ID 0x110e`、`0x3278` window、HW ver 2 → `ATH12K_HW_WCN7860_HW20` | `lx_pci.c` 手工设定 `hw_rev`、window、`lx_os_radio_*` | 已用 `sensor-wifi` 适配（`fb_haotian=1`／0x110e） |
| WCN7860 HAL／hw 表 | `wifi7/hal.c` `[WCN7860]` 指向 `hal_qcc2072_ops`、`hal_desc_qcc2072`；`wifi7/hw.c` `wcn7860 hw2.0` 条目（`WCN7860/hw2.0`、aux ucode、QCC2072、CE 9、MHI wcn7850 等） | Linux 7.0.14 已有 QCC2072 HAL，但无 0x110e 条目 | 由 `0004-wcn7860-peach.patch` 回移相同的 HW entry、hal entry、QMI 路径 |
| MHI 主机 | Linux `drivers/bus/mhi/host`（`mhi_register_controller`／`mhi_prepare_for_power_up`／`mhi_sync_power_up`／`mhi_prepare_for_transfer`）；`boot.c` 自动在 `sbl_size` 偏移看到第二个 ELF 时略过前 512 KiB | `wifi/lx` **不编译 Linux MHI**；`bsd/dev/mhi/mhi_pcie_fw.c` 手写 BHI/BHIe、contexts、IPCR、step 8 | 手写 step 7 成功（574 ms 进 mission mode），step 8 失败 |
| MHI channel 设定 | `wifi7/mhi.c` `ath12k_wifi7_mhi_config_wcn7850`：IPCR 20/21 各 64、event_ring 1、`ee_mask=0x4`、doorbell burst disable；event ring 0/1 为 32/256；`buf_len=8192`、`timeout_ms=2000` | 手写 `contexts()` 用 32/256、`IPCR_BUFFER=0x8000`；PEACH IPCR 预设 16，只有 `pcie_ipcr64=1` 才 64 | 轮次 B `pcie_ipcr64=1` 与轮次 A 日志逐字相同，已排除「只改深度」 |
| QRTR／QMI transport | Linux `net/qrtr` + `mhi.c`，`qmi.c` 走 QRTR socket（`AF_QIPCRTR`） | `annibale_qrtr.c`／`annibale_qmi.c` 自写 QRTR/QMI，介面照 Linux `qmi_*` | 同上游；step 8 通过前 ath12k 的 QMI 根本还没开始跑 |
| 802.11 层／WPA | 正式 `mac80211`＋`cfg80211`＋用户态 `wpa_supplicant` | `wifi/lx/src/lx_80211.c`／`lx_join.c`／`lx_wpa.c`：内核小型 station，自行做扫描、WPA2 四次握手 | 同上游；K90 上已工作，haotian 尚未走到 |
| PCIe 供电／GPIO | DTS `wcn7860-pmu`、`wifi@0`（`pci17cb,110e`）、`pcie0`／`pcie0_phy`、`wlan_enable` GPIO16、`swctrl` 18、`bt_en` PM8550 GPIO3、PERST 102、wake 104、各 LDO | `mhi_pcie_power.c`／`mhi_pcie.c` | 已按 `haotian.dtb`／`dada-v-oss` 适配；step 1–6 正常 |
| 韧体档名 | `amss.bin`／`m3.bin`／`aux_ucode.bin`／`qdss.cfg`／`board-2.bin` 或 `board.bin`／`regdb.bin`；`WCN7860/hw2.0` | `mhi_pcie_radio_file()` 把 Android 档名映射到 Linux 请求名 | RAM 盘 `fw/` 已放 Android 原档名；由 kernel 映射（`bd_o2.elf`→`bdwlan.elf`、`regdb_xiaomi.bin`→`regdb.bin` 等） |

## 3. 关键发现

1. **Mainline 的优势不是再换一颗驱动版本，而是整条 Linux 标准传输链**：它用 Linux MHI host + Linux QRTR/QMI + mac80211/cfg80211 + wpa_supplicant。`iola1999/hackios-xnu-kernel` 从 K90 继承的是「手写 PCIe/MHI + 自写 QRTR/QMI + 精简 802.11」，K90（WCN7850 `0x1107`）能跑，但 PEACH（WCN7860 `0x110e`）在 step 8 就出事。
2. **实机失败点很集中**：`b4-wifi-run1/t0180.log` 显示 step 7 的 BHI/BHIe 上传与 mission mode 都正常（`amss20.bin` 6,930,496 B、BHIe offset `0x80000`、13 entries、`done after 574 ms`、EE=2/state=2）；接著 `mhi_pcie_ipcr()` 设定 channel 20/21 并送 `MHI_CMD_START_CHAN` 后，于 uptime `37337 ms` 收到 event ring 0 状态变更，`MHI status 0xff05`、EE=3 (RDDM)、`ERRDBG2/3=0xcafecace`、`channel 20: no answer`，ath12k 报 `failed to power up :-5`。PMIC PON 无异常，不是供电。
3. **我们的手写 step 8 与 Linux MHI 流程有明确差异，正好在失败点**：
   - Linux 在 mission mode transition 会 `mhi_create_devices()`，让 QRTR-MHI 驱动 probe，再由 `mhi_prepare_for_transfer()` → `mhi_prepare_channel()` → `mhi_init_chan_ctxt()` + `mhi_device_get_sync()`（会拉著 device wake／wake DB 127）→ `mhi_update_channel_state()` 送 `START_CHAN` 并等完成；我们的 `mhi_pcie_radio_boot()` 是 step 7 → 直接 `mhi_pcie_ipcr()` 手动填 channel context、送 `START_CHAN`、等 2 秒，**wake doorbell 127 还放在 `mhi_pcie_ipcr()` 成功之后**（`mhi_pcie.c` `mhi_pcie_radio_boot()`）。
   - Linux 在开机前 `mhi_init_dev_ctxt()` 就把所有 configured channel 的 context 写成 DISABLED（含 chtype/erindex），mission mode 后才在 `mhi_init_chan_ctxt()` 改成 ENABLED；我们是开机 contexts 全零，step 8 才写 channel 20/21。
   - Linux 用完整 MHI event/PM 状态机（M0/M1/M2/M3、SYS_ERR/RDDM、command completion、QRTR 的 skb 回收）；我们用 `events_ack()`／`events()` 轮询与固定 2 秒等待。
   - Linux MHI 版本差异（UniXNU 锁的 7.0.14 → Mainline 7.2.15）主要是记忆体配置整理、`mhi_soc_reset()` 加一次 read flush 等，**不是决定性差异**；重点是换成标准 MHI host 流程。
   - 原厂 Android/QCA MHI 日志（`haotian-port/wifi-peach-20261215/evidence/20261221/haotian-mhi-selected.log`）可作旁证：`mhi_fw_load_handler` 印 `tme_supported_image:True`，接著 `mhi_init_bw_scale`（事件环 2）与 `mhi_init_host_notification`，然后 `channel 20/21 state change to START successful`。原厂比我们多开一个带宽缩放事件环与 host notification DB；但 Mainline `ath12k_wifi7_mhi_config_wcn7850` 只有 2 个事件环也自述可用，且既有 `HAOTIAN-MHI-20261221.md` 已指出不能只盲目增加四事件环。此处只列为 M1 失败时的诊断线索，不先改。
4. **Mainline 7.2.15 的 `ath12k` WCN7860 并非可直接原样照抄**：它已含 `wifi7/pci.c`、`hw.c`、`hal.c`、QCC2072 HAL、aux ucode／QDSS／MHI 设定，但 `qmi.c` **没有** 我们 `0004` 补丁里的 TME-Lite `0x5B`（`tmel_peach_20.elf`）；本机 Android 原厂 `cnss2` 确实依赖它，且档名是 `qdss_trace_config_v2.cfg` 而不是 Mainline 的 `qdss.cfg`。所以对齐时要合并，不是盖掉。
5. **iola1999 上游本身没有新 Wi-Fi 解法**：`3a77e8e..ce620f8` 只有 1 个 graphics commit；不能靠升级上游直接修 B4。它的价值是保留已经在 haotian 验证过的板级层（PCIe／SMMU／lowdma／Apple80211／`en0`／`annibale_sta`）与 K90 的 LinuxKPI 框架。
6. **既有 UniXNU 路线仍是完整方案的另一端**：`Ath12kWifi@aa9a1b0` 已用 Linux 7.0.14 的 MHI host、`ath12k/mhi.c`、`wifi7/mhi.c`、mac80211/cfg80211、QMI 与 wpa_supplicant，只是还要补 `nw_board` 板级、iOS `en0`/Apple80211 桥接与 supplicant launchd；且它锁 7.0.14，还没有 WCN7860 条目（仍要套 `0004` 等）。阶段 1 只编译 128 物件、未链入。

## 4. 推荐路线：以「最小替换」把 MHI 对齐 Mainline/iola1999，不必先搬整条 UniXNU

目标：保留 iola1999 的 `wifi/lx` 外框、`annibale_lx`/Apple80211/`en0`、既有 `lx_80211`/`lx_wpa` 站点与 haotian 板级层；只把 **PCIe 之后的 MHI／IPCR 传输** 换成 Mainline／UniXNU 已验证的 Linux MHI host 流程，先让 PEACH firmware 不再在 step 8 进 RDDM。

### M0 — 来源锁定／骨架（主机；不碰手机）
1. 固定来源：Mainline 的 `ath12k` WCN7860 支援（`linux-sm8750-piano@7f8d6be` 的 `wifi7/{pci,hw,hal}.c`、`wifi7/hal_qcc2072.c`、`core.h`、`qmi.c/h`），MHI host 可用已存在 `Ath12kWifi` 锁定的 Linux 7.0.14（与 7.2.15 功能差异已核对）或直接用 Mainline 7.2.15 的 `drivers/bus/mhi/host`；两者取一并写进 lock（URL、commit、SHA256），源码只在 build/cache，不提交第三方源码／韧体。
2. 新增 `haotian-port/.../apply_mhi.py`／build 步骤（对固定上游做锚点替换）：在 `wifi/lx` 端编译 Linux `mhi/init.c`、`main.c`、`pm.c`、`boot.c` 及 `ath12k/mhi.c`、`wifi7/mhi.c`；以 `lx_os_*` 提供 DMA arena（现有 lowdma 128 MiB）、时间、执行绪／锁、log、中断轮询（沿用 `lx_irq_runs` 的轮询或假 IRQ，不先依赖 GIC SPI）。
3. 把 `lx_pci.c` 的 `power_up` 改成 `mhi_prepare_for_power_up()` → `mhi_sync_power_up()`；由 MHI 的 IPCR channel 回呼接上既有 `annibale_qrtr.c`（或直接用 Linux `net/qrtr/mhi.c` 的同样 endpoint 逻辑）喂给 `annibale_qmi.c`，不再呼叫手写 `mhi_pcie_fw.c` 的 step 7/8 与 `mhi_pcie_ipcr()`。保留 `mhi_pcie_power.c` 的 root complex／PHY／PERST／BAR0／SMMU bypass 与 `mhi_pcie_radio_memory()`。
4. 主机测试：新增 `test_align_mhi.py`（或扩充 `wifi-peach-20261215/test_mhi_layout.py`）——对 Linux MHI host 编译、检查 PEACH `wifi7/mhi` 设定（IPCR 20/21 64、event 32/256、buf 0x8000、门铃 disable）、输出 channel context/command 序列与 Mainline 对照；把新流程改回手写旧值时测试必须失败；CI `kernel.yml` `wifi=yes` 绿。
5. 不动：`sensor-wifi/apply_kernel.py` 的供电、PDC、窗口、热重置、BHIe 分段（PEACH 前 512 KiB SBL 略过由 Linux MHI 的 `boot.c` 第二 ELF 判断接手，旧测试仍保留作等价检查）；不改 loader／分区／`battery_readonly=1`。

### M1 — 单一变因实机轮（180 s；风险闸门）
- 同一 RAM 盘 `ramdisk-wifi-sb26.apfs`（`f30ea68c`）、同一 `pcie=10 pcie_power=1`、同 PEACH 固件、同 loader `dsu-batt-ab-03`；只换内核（新 MHI host）。
- 判读：step 7／8 日志不出现 `SYS_ERR`／`RDDM`；看得到 IPCR channel 20/21 启动完成、QRTR HELLO／WLFW 服务（69）、`FW_READY`、`ath12k` radio registered；手机存活 180 秒、`android_restored: true`。
- 若卡死或 Ctrl 无法回话：立即回退 `f1ede8bd`／`b24f07fc`；同一个失败点再现两次且无新证据就停下来交日志与两个候选。

### M2 — 驱动侧再对齐（只在 M1 仍需时才做，单一变因）
- 若 M1 已过 MHI 但卡在 ath12k／QMI／WMI，再把 `wifi/lx` 的 `ath12k` 从 7.0.14 升到 Mainline 7.2.15 的 WCN7860 路径，或只合并其 `wifi7/pci.c` 与 `hw.c` 差异；**保留** `0004` 的 TME-Lite 0x5B、`0005` 监管域与 `mhi_pcie_radio_file()`／新 platform 的韧体别名表（`tmel_peach_20.elf`、`qdss_trace_config_v2.cfg`、`phy_ucode20.elf`、`aux_ucode20.elf`、`bd_o2.elf`、`regdb_xiaomi.bin`）。

### M3 — 站点／联网与回归
- MHI＋driver 成功后先用现有 `lx_80211`／`lx_wpa` 做扫描／WPA2 加入（Settings 由用户在场提供网路），日志看 `THE NETWORK IS JOINED`、`en0` link up、DHCP；再跑 300 s＋`oem stop` 回 Android 与音乐／相簿回归。
- 若精简站点在 haotian 上失败，才启用既有的 UniXNU 完整 mac80211/cfg80211＋wpa_supplicant（`haotian-port/wifi-unixnu/PLAN-20261224.md` 阶段 2–4）作为备援；两者不同时改。

### M4 — 证据与文件
- 每轮记录内核／loader／payload／ramdisk SHA256、`oem log`、`getvar result`、监控 JSON、PMIC PON；更新 `STATUS.md` 与 `haotian-port/DRIVERS-20261217.md`；B4 只有经「实机日志＋用户确认」才改为通过。

## 5. 为什么不是直接套 Mainline 7.2.15 或等 iola1999 上游

- 直接套 Mainline 7.2.15：XNU 内核没有 Linux `device`/PM/IRQ/QRTR 子系统可用，`ath12k` 依赖的 LinuxKPI 缺口比 iola1999 `wifi/lx` 目前提供的多很多；等于重做 UniXNU 的阶段 2–3，成本更高。
- 只等 iola1999 上游：上游 Wi-Fi 没动，且它只验证 K90 WCN7850；haotian 的 PEACH 与 WCN7860 需要我们自己的板级 patch。
- 只移植 UniXNU 的 QMI patch（已做，`53ca821` → `aa67d0d` 回退）：两次上机卡 75%、无日志，已证实不可独立移植；本方案不重试。
- 只改 `pcie_ipcr64=1`（轮次 B）或 MHI 栏位（候选 2）：已实机排除，不重试。

## 6. 主要风险与待决策

| 风险 | 影响 | 对策 |
|---|---|---|
| Linux MHI host 需要的 LinuxKPI 比目前 `wifi/lx` 多（workqueue、completion、device/sysfs、DMA、timer） | 编译失败或行为不等价 | 以 `wifi/lx/include` 与 `wifi/lx/patches` 最小 shim；先以 host compile＋Mock DMA 测试；只编 `init/main/pm/boot`，不用 `pci_generic` |
| 128 MiB lowdma 的配置语意（对齐、coherent、释放） | DMA 失败或装置读到错位 | 用现有 `mhi_pcie_radio_memory` 对齐配置器；输出用量峰值；先不改 loader |
| PEACH 对 wake／channel context／QMIC 时序敏感 | 仍 SYS_ERR | 用 Linux MHI mission-mode→device probe→prepare 流程与 wake DB，不再手写 step 8；固定点失败两次即停 |
| 韧体名称／TME-Lite 差异 | FW_READY 卡住或 QMI 拒绝 | 保留 `0004` QMI 0x5B、`qdss_trace_config_v2.cfg` 与现有 `fw/` 别名；不动 RAM 盘参数 |
| 站点层改动太大 | 回归 K90／B2 | 第一版不动 `lx_80211`／`lx_wpa`；站点问题另案，不与 MHI 同轮 |
| 第三方源码／韧体误提交 | 违反仓库规范 | 只提交脚本／lock／测试／文件；源码在 build/cache；韧体只从手机取、放 `.tmp` |

### 开工前想请你确认的选择
1. 先走「M0–M1 最小 MHI 替换（保留 iola1999 外框与 `lx_80211`）」，还是直接延续既有 UniXNU Ath12kWifi 完整栈阶段 2？建议先走前者，变因小、可独立验证 step 8。
2. MHI host 来源要锁 Mainline 7.2.15 `drivers/bus/mhi/host`，还是用 UniXNU 已锁的 Linux 7.0.14（同功能）？建议锁一份并写入 lock；`ath12k` 第一轮先维持现有 7.0.14+0004，不同时升 7.2.15。
3. M1 需要一次手机时段（180 秒，B4 仍维持未通过；首次上机请你在场以便回报状态与必要时 `oem stop`）。
