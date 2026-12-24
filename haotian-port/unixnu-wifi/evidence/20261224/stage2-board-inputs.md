# UniXNU 完整栈替换：阶段 2 haotian 板级输入（2026-12-24）

## 结果（已编译／主机测试；未上机）

按 `ANDROID-DRIVERS-20261217.md` 第 8 节检查表，用本机 `live.dts`、`dada-v-oss`／`hakios_dada_wifi.c` 与已实机验证的 `mhi_pcie_power.c`／`mhi_pcie_fw.c` 事实，写出 haotian（O2，PEACH `17cb:110e`）的 `lx_platform` 18 回调与 `nw_board`：

| 回调／栏位 | 本机依据 |
|---|---|
| `dma_alloc`／`dma_free`／`dma_map`／`msi_target` | `mhi_pcie_radio_memory`（低于 4 GB 的 128 MiB lowdma，总线位址＝pa）、`kvtophys` |
| `fw_get` | `mhi_pcie_radio_file`（依 Linux 固件名映射到 RAM 盘 `fw/`） |
| `alloc`／`free` | `kalloc_data`／`kfree_data`，返回指针前 16 B 存大小（同 UniXNU-sheng `hAlloc`／`hFree`），因 `lx_platform.free` 不带 size |
| `now_ms`／`now_ns`／`boottime_ns`／`busy_delay_us`／`sleep_ms` | `mach_absolute_time`／`mach_continuous_time`／`absolutetime_to_nanoseconds`／`delay_for_interval` |
| `preempt_disable`／`enable` | XNU C 符号 `_disable_preemption`／`_enable_preemption` |
| `cfg_read`／`cfg_write` | 新导出 `mhi_pcie_ep_conf_read`／`write`，复用 `mhi_pcie.c` 已验证的端点配置空间 `ep_conf`（bit 31 为 capability offset，同 sheng `pCfgRead`） |
| `device_id`／`msi_cap`／`irq_base`／`pci_mrrs` | `0x110e`、`ep_conf` 能力链扫描 MSI(0x05)、`1000`、`512` |
| 上电／固件 | `mhi_pcie_power_up(&windows)` + `mhi_pcie_firmware(&card)`（step 2–7 已实机 574 ms 进 AMSS）；`windows` 与 `card` 位址取自 `live.dts:27153-27182` 的 `pcie@1c00000` |

## 档案与接入

- `haotian-port/unixnu-wifi/board/unixnu_wifi_board.c`（新）、`board/nw_abi.h`（UniXNU/Ath12kWifi 开源接口头，BSD-2-Clause-Patent，未改动）
- `haotian-port/unixnu-wifi/apply_board.py`：对固定内核提交做锚点注入（同时写 `xnu/files` 与 `xnu-src`，避免重同步覆盖）；在 `bsd/conf/files` 加入 `bsd/dev/unixnu/unixnu_wifi_board.c standard`，在 `mhi_pcie.c` 的 `ep_conf` 后导出配置空间读写；幂等
- `haotian-port/unixnu-wifi/test_apply_board.py`：锚点唯一性、改回旧值／缺锚点会失败、真实内核树幂等 apply
- `kernel.yml`：新增「UniXNU haotian board inputs (stage 2a; no component link)」步骤

## 本地 CI 验证

`xnu26/build-macos.sh` 在本机干净克隆 `3a77e8eb` 上成功（本地基线 `e011a186`，Apple Silicon 与 Intel CI `babbc81b` 哈希不同，符合 `AGENTS.md` 第 8 节）；套用阶段 2 后再次成功编出 `3f480f01`，`nm` 确认 `unixnu_wifi_platform`／`unixnu_wifi_board`／`unixnu_wifi_board_start` 与 `mhi_pcie_ep_conf_read`／`write` 均在内核中，无未定义符号。

**本阶段未链接 128 个组件物件、未呼叫 `nw_wifi_start`**（保持单一变因）；链接与 iOS 26 OS 层（en0／Apple80211／supplicant）留待阶段 3。B4 仍标「未通过」，未上机。
