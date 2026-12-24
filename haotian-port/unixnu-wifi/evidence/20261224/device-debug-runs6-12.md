# UniXNU 完整栈：全新 loader 除错轮（run6–run12，2026-12-24）

状态：B4 仍「未通过」。方向 1／2 查证见 `direction1-2-verification.md`（run5 是同一 loader
会话重用造成的无效轮）。之后全部用标准流程从 Android 全新 boot loader，逐层修掉板级／组件
整合问题；目前进度已到标准 Linux MHI host 成功注册 PEACH、`Wi-Fi 7 Hardware name: wcn7860 hw2.0`、
MHI `Power on setup success`、实际尝试下载 `amss.bin`。

## 各轮与修复

| 轮次 | 载荷／内核 | 结果（实机日志） | 原因／修复 |
|---|---|---|---|
| run6／run7 | `68710f90`／`585fd19d` | 全新 loader 正常进内核；run7 在 `mhi_pcie_power_up +0xac` panic，`far=0x100000`（gcc 物理位址） | 板级把**物理位址**当已映射视窗传给旧 `mhi_pcie_power_up()`；step 10 之前的 survey 已上电，且 UniXNU 自己用标准 MHI host 启动。修 `board/unixnu_wifi_board.c`：移除旧 power-up／firmware 呼叫，只用已映射 BAR0/config/MSI |
| run8 | `3ef8f899`／`761baf3c` | `unixnu-wifi: board ready device=0x110e bar=0x40400000+0x200000 msi=0x50 msi_pa=0xc6832000`；`wifi: driver start failed: -16` | `nl80211_init()` → `nw_wifi_control_bind()` 需要 control transport（UniXNU-sheng 的 `WifiProbe.cpp` 会先 `nw_wifi_control_transport_set`）。板级先安装 stub transport（送 closed；控制面现走 annibale_sta 直接 API） |
| run9 | `1ef7c87f`／`996219e7` | `pci: device control 0000 -> 2000`；`Failed to register ath12k Wi-Fi 7 driver: -19` | 组件缺 PEACH `0x110e`／WCN7860。新增 `apply_peach.py`：在 prepare 后对 `out/ath12k-src` 套用已审阅的 `0004-wcn7860-peach.patch`，并补 `wifi7/pci.c` 的 WCN7860 PCI id 与 probe case；`build_component.py` 以 `ATH12K_PEACH_HOOK` 接入每次 prepare；`test_apply_peach.py`／`test_build_component.py` PASS |
| run10 | `8de89669`／`a7867e4d` | `Wi-Fi 7 Hardware name: wcn7860 hw2.0`、`MSI vectors: 16`、`Power on setup success`；随后 `Invalid kernel stack pointer (probable overflow)` | 栈回溯 `nw_wifi_step +0x158` ↔ `lx_pump +0x120` 无限互呼：板级 `u_poll()` 呼叫 `nw_wifi_step()`，而 `nw_wifi_step()` 内部呼叫 `lx_pump()` 再回呼 `poll`。依 UniXNU-sheng `pPoll` 改 `u_poll()` 只呼叫 `nw_wifi_poll()` |
| run11 | `c34f6996`／`9bd2bc4a`（+`amss.bin` 映射） | 点 `oem run` 后约 1 秒 loader USB 无回应，约 30 秒后由 hypervisor watchdog 重启回 Android；无日志 | 先做单一变因诊断（见 run12）；未能取得日志，不猜测，作为后续观察 |
| run12 | `6d6ebde2`／`25679c01`（暂移 `amss.bin` 映射） | MHI `Initializing MHI registers`、`mhi: contexts programmed before the image: 0`、`pcie: the driver asks for amss.bin: not there`、`Error loading firmware: -2`、`failed to start mhi: -110`；清理路径 `kfree: addr ... size 0 not found in any zone` panic @`ath12k_ce_free_pipes` | 板级 `u_dma_free()` 把 `mhi_pcie_radio_memory()` 的 lowdma 映射 VA 当 `u_alloc` 物件呼叫 `u_free()`（再 `kfree_data`），在 CE ring 清理时爆炸。修为 no-op（lowdma 是 loader 共享 bump arena，不能 kfree）并恢复 `amss.bin`→`amss20.bin` 映射 |

## 主机测试

- `test_apply_board.py`：PASS（板级 anchor；禁止旧 power-up／firmware 呼叫、禁止 `u_poll` 回呼
  `nw_wifi_step`、禁止 `u_dma_free` 呼叫 `u_free`、control transport 在 `nw_wifi_start` 前）
- `test_apply_link.py`：PASS（stage 3a link anchors、板级 `nw_wifi_poll()` 呼叫）
- `test_apply_peach.py`：PASS（PEACH patch anchor、scratch apply、已套用拒绝、反转 anchor 拒绝）
- `test_build_component.py`：PASS（固定提交／镜像／`ATH12K_PEACH_HOOK` prepare hook，缺 anchor 拒绝）
- `test_apply_minicrypto.py`：PASS

## 产物 SHA256（前 8 码）

| 载荷 | 内核（本地） | packed 内核 | 说明 |
|---|---|---|---|
| `68710f90` | `585fd19d` | `fa4c2a0a` | step 10 刚接上 |
| `3ef8f899` | `761baf3c` | `9a27668f` | 板级 mapped BAR/card 修复 |
| `1ef7c87f` | `996219e7` | `efefb2d4` | control transport stub |
| `8de89669` | `a7867e4d` | `0a42307d` | WCN7860／PEACH 组件 |
| `c34f6996` | `9bd2bc4a` | `9ce0d207` | `u_poll` 递回修复 + amss 映射 |
| `6d6ebde2` | `25679c01` | `bc0f1c56` | 诊断：暂移 amss 映射 |
| `b079fe16` | `807fc8d5` | `5a479ff2` | `u_dma_free` 修复 + 恢复 amss（run13；首次被并行 audio monitor 抢手机，未完成） |

`ramdisk-wifi-sb26.apfs` `f30ea68c`、`bootstrap.apfs` `4bf011b5`、loader `dsu-batt-ab-03` 全程不变。

## 后续轮次（run13–run17）

| 轮次 | 载荷／内核 | 结果 |
|---|---|---|
| run13 | 首次上机 `payload-b4-unixnu10`（`807fc8d5`／`b079fe16`） | 被并行 audio monitor 抢手机，`fastboot boot` 失败，未进内核 |
| run14 | `b079fe16`／`807fc8d5`（`u_dma_free` 修复 + 恢复 amss） | `oem run` 后约 1 秒 loader USB 无应答、watchdog 重启回 Android；无日志。与 run11 相同，定位为实际 MHI 韧体下载后 SoC 停摆 |
| run15 | `e2768ac4`／`14a191ee`（补上 PEACH prelude：PARF BDF-to-SID、apps SMMU streams 0x1400/0x1401 pass-through） | **通过**：`pcie: step 10: apps SMMU streams 0x1400/0x1401 pass-through: ready`；BHI SBL→READY→BHIe AMSS→`MISSION MODE`；`pcie: step 10: the driver starts (UniXNU Ath12kWifi): 0`；`en0 attached on UniXNU Ath12kWifi (PEACH) (a radio), link down`；系统跑到桌面无 panic。但 MHI mission 后没有 QRTR/QMI 进展（`wifi: attach` 后无 pump） |
| run16 | `d0b51429`／`84cc8bd0`（加入常驻 `u_pump_thread`，移除 sta ops 内 `nw_wifi_step`） | QRTR/QMI 起来：韧体 node 7 port 1 向 QMI socket 0x4000 送了 4 个封包（18/25/14/38 B），随后韧体进 `MHI SYS_ERR`（`unixnu-wifi: System error detected` 风暴、`ath12k: ignore reset dev flags 0x12`）；系统仍正常跑到桌面 |
| run17 | `dfde4dad`／`74297b68`（`wifi_debug=0x60` 打开 `nwk_ath12k_debug_mask` QMI+BOOT debug） | 待上机结果 |

### 已定位的架构修正
- SID/SMMU prelude（`mhi_pcie_radio_prepare`）是 PEACH 必要前置；缺它时标准 MHI 下载会令 SoC 停摆（run11/14）。
- `nw_wifi_start()` 返回后仍须由一个 kernel pump thread 持续呼叫 `nw_wifi_step()`（`lx_pump` 内跑 MHI 事件、QRTR、QMI event workqueue）；否则进度停在 mission mode。
