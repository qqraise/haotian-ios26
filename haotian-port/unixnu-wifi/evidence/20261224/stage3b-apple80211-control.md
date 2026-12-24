# UniXNU 完整栈替换：阶段 3b Apple80211 控制面（2026-12-24）

## 结果（已编译／主机测试；未上机）

复用内核已有的 iOS 26 Apple80211 桥接（`annibale_apple80211.c` + `annibale_sta.c`，均在 `bsd/conf/files` 中编译），补回阶段 3a 停用 `mk-ath12k.sh` 后失去的 `annibale_sta_attach()` 呼叫者，将 `annibale_sta_ops` 对接到 UniXNU `nw_wifi_*`：

| `annibale_sta_ops` | UniXNU 入口 |
|---|---|
| `power` / `leave` | `nw_wifi_power` / `nw_wifi_disconnect` |
| `scan` | `nw_wifi_scan_frequencies`＋泵动 `nw_wifi_step()` 等 `scan_done`（上限 15 s） |
| `heard` | `nw_wifi_bss_count`／`nw_wifi_bss_get` → 逐条填 `annibale_sta_bss` |
| `join` | `nw_wifi_connect`（WPA2 PMK 或 passphrase）＋泵动等 `connect_done`（上限 30 s） |
| `state` | `nw_wifi_status_get` → `annibale_sta_state` 相位／BSS／速率 |
| `channels` | 2.4／5 GHz 静态表（5 GHz 部分被动） |
| `powersave` | no-op（0） |

`nw_wifi_set_events(&u_events)` 注册 `scan_done`／`connect_done`／`link_lost`（→ `annibale_sta_lost`）；`mhi_pcie_radio_boot()` 在 `unixnu_wifi_board_start()` 成功后呼叫 `unixnu_wifi_sta_attach()`。

## 本地 CI

`xnu26/build-macos.sh` 成功编出 `6a0ac67f7795484cf74a29d863bfe69e59ca6f5857935da1d17584c0a58bed9f`；`nm` 确认 `_unixnu_wifi_sta_attach`、`_annibale_sta_attach`、`_nw_wifi_start` 皆在内核，无未定义／重复符号。`apply_link.py` 同步注册 `bsd/dev/unixnu/unixnu_wifi_sta.c` 并支援 3a→3b 升级；`test_apply_link.py` PASS。

## 边界（未上机）

`nw_wifi_events` 的 `rx`／`rx_flush`／`rx_packet`／`rx_packet_ex` 目前是空 implementations，en0 乙太网收发数据路径留阶段 3c；因此本阶段只覆盖「开关、扫描、连线、状态」，**不足以开网页**。B4 仍标「未通过」。`wpa_supplicant 2.12` 用户态控制通道亦留待 3c/3d。
