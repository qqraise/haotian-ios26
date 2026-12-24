# UniXNU 完整栈替换：阶段 3c en0 数据路径（2026-12-24）

## 结果（已编译／主机测试；未上机）

补上 3a 停用 `mk-ath12k.sh` 后失去的 en0 乙太网收发路径，复用内核已有的 `annibale_net.c`（`annibale_net_attach`／`annibale_net_input`／`annibale_net_link_state`）：

| 路径 | 对接 |
|---|---|
| 收（rx） | `nw_wifi_events.rx`／`rx_packet`／`rx_packet_ex` → `annibale_net_input(frame, len)`（限长 ≤ `ANNIBALE_NET_FRAME_MAX`）；`link_update` → `annibale_net_link_state(st->state >= NW_STA_UP)`（configd 因此启动 DHCP） |
| 发（tx） | `annibale_net_link.transmit` → `mbuf_copydata` 复制到 `kalloc_data` 单一缓冲 → `nw_wifi_tx_packet_ex(frame, len, u_buf_reader, u_buf_release, 0, &wake)`；缓冲所有权由 `u_buf_release` 在模组 wireless worker 上释放，避免 mbuf 悬空 |
| MAC | 由 `nw_wifi_status_get().mac` 填入 `u_net_link.address` 与 `u_sta_ops.address`（固件为零时保留本地管理地址） |
| 时机 | `unixnu_wifi_sta_attach()` 在 `mhi_pcie_radio_boot()`（step 10，约 1 s）先 `annibale_net_attach` 再 `annibale_sta_attach`，早于 iOS `wifid` 查找 en0 |

## 本地 CI

`xnu26/build-macos.sh` 成功编出 `595cb23f9a9e20690bba28629455db9bbbf6265cabefa0119711f547071d742f`（3b `6a0ac67f`）；`nm` 确认 `_annibale_net_attach`／`_annibale_net_input`／`_annibale_net_link_state`／`_nw_wifi_tx_packet_ex`／`_nw_wifi_set_events`／`_unixnu_wifi_sta_attach` 皆在内核，无未定义／重复符号。`test_apply_link.py` PASS。

## 边界

未上机；`wpa_supplicant 2.12` 用户态控制通道尚未加入，但 WPA2 认证可由内核 `nw_wifi_connect(ssid, passphrase/PMK)` 完成。B4 仍标「未通过」，待实机验收（设定里连网＋开网页）。
