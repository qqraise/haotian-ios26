# B4 Wi-Fi 完整栈实机通过（UniXNU Ath12kWifi，2026-12-24）

**结果：使用者确认在 iOS 26 设定连上 WPA2-PSK 网路后，Safari 可正常开启网页。**
手机已返回 Android `_a`；无 panic。本文件只记长度、频率、状态与计数，不记 SSID、BSSID、密码或区网 IP。

## 最终产物

| 项目 | SHA256 前 8 码 |
|---|---|
| loader `Mu-haotian-dsu-batt-ab-03.img` | `30ee1db2` |
| DSU fingerprint | `f61fa44841707782` |
| RAM disk `ramdisk-wifi-sb26.apfs` | `f30ea68c` |
| kernel packed `kernel-packed-unixnu33` | `95da499c` |
| 最终使用者 payload `payload-b4-unixnu-user2.bin` | `131f94ee` |

最终 payload 内核为本地内核树（`xnu26/build-macos.sh`）以 `wifi_debug=0x60 net_trace=80 net_names=1` 打包；未改预设的 `wifi_mac` 注入方式。

## 关键修正（依上机顺序）

1. **Host DDR 对齐与连续 pool（run24/run25）**：SMMU IOVA base 设 `0x97fff000`，让 MHI sink 后第一个 4 KiB 留在 lowdma 起点，`HOST_DDR` pool 从 IOVA `0x98000000`（128 MiB 对齐）开始；预留 `0x710000 + 0x3f4000 + 0x1000 = 0xb05000` 连续 pool 依序回复 QMI types 1/4/11。固件接受 QMI RESPOND_MEM，载入 `tmel_peach_20.elf`、BDF、board、PHY、QDSS，`qmi firmware ready`。
2. **内核控制客户端／精简 WPA2-PSK supplicant（`board/unixnu_wifi_sta.c`）**：attach 一条内部 control session，将 mainline 的 SCAN/JOIN 请求翻成 cfg80211 control request，实作 scan、open/WPA2 auth+assoc、四向握手、`SET_KEY`、`SET_PORT`；加密使用元件 `nw_crypto.c`（`build_component.py` 加入建置来源，共 129 个 objects），公开符号以 `nwk_nw_*` 前缀供 board 呼叫。
3. **en0 link up（run33）**：mainline 的 `link_update` 只在 signal 变更时触发，改在 `connect_done(0)` 直接 `annibale_net_link_state(true)`，失败／leave／link lost 放下。
4. **TX buffer free 修正（run31 panic → run32 起无 panic）**：`u_buf_release` 原本把 `frame`（`base+16`）交给 `kfree_data`，link up 后第一个 IPv6 TX 即 `zalloc.c:1166` panic；改 free `base = context - 16`。
5. **MAC 一致化（run32 → run33）**：board 解析 boot arg `wifi_mac`，同步透过 `u_fw_get("wlan_mac.bin")` 喂给 `nw_board_mac()`，并在 attach 前设定 en0/station address；之前 en0 用零/预设 MAC 而 wlan0 用随机 MAC，DHCP offer 被滤掉。
6. **SET_KEY 空 attr 修正（user run1 转圈 → user run2 成功）**：`SET_KEY` 原本附带长度 0 的 `KEY_SEQUENCE` attr；`nw_control_get()` 回传非 NULL，`cfg80211_validate_key_settings()` 对 CCMP 要求 `seq_len == 6`，两把 key 皆回 `INVALID`，所以 link 虽起来但无法收发加密资料、设定页一直转圈。移除该 attr 后金钥安装成功。此修正也加了反向 regression 测试。

## 实机验证摘要

- **连续 host pool run**：固件 `firmware memory ready`、`qmi firmware ready`、HTC/WMI 起来、en0 attach。
- **scan run**：`supp scan done`、`ops scan done (bss 9)`。
- **开放网路 run**：DHCP 取得 IPv4、DNS 往返、`net: 123 frames sent / 77 received / dropped 0`、iOS `NWPath satisfied (en0[802.11], ipv4, dns)`。
- **频道扫描／WPA2 dummy run**：指定 37 频道扫描成功（BSS 9）；WPA2 dummy 密码流程完成 auth/assoc、M2 送出 3 次且 `supp EAPOL status acked=1`（因 MIC 不正确 AP 重送 M1 后 timeout，符合预期）。
- **使用者 run1**（`payload-b4-unixnu-user.bin` `2d38e8c1`，kernel `5ec51d92`）：使用者在设定页选 WPA2-PSK 网路连线；日志见 auth/assoc、M2、M4、EAPOL ACK=1、`supp installing keys (gtk 16)`，但两个 `SET_KEY` 回 `status=1 (INVALID)`，link 起来后拿不到可用加密资料，设定页转圈。
- **使用者 run2**（`payload-b4-unixnu-user2.bin` `131f94ee`，kernel `95da499c`）：使用者确认浏览器可开网页；日志统计 `22,112 frames sent (3.0 MB), 41,338 received (52.6 MB), dropped: 0 out, 0 in`，有大量 DNS、Apple/网页 HTTPS 流量（例：`www.apple.com`、`sina.cn`、`www-cdn.icloud.com` 等），`android_restored: true`，无 panic。

## 测试

```sh
python3 haotian-port/unixnu-wifi/test_build_component.py
python3 haotian-port/unixnu-wifi/test_apply_board.py
python3 haotian-port/unixnu-wifi/test_apply_link.py
python3 haotian-port/unixnu-wifi/test_apply_peach.py
python3 haotian-port/unixnu-wifi/test_payload_radio.py
```

全部 PASS（2026-12-24）。`test_apply_link.py` 检查 supplicant 符号、link-up 呼叫、TX free 基底与禁止空的 `KEY_SEQUENCE` attr；`test_build_component.py` 检查 `src/nw_crypto.c` 注入与唯一锚点；`test_apply_board.py` 检查 `wifi_mac`/`wlan_mac.bin` handoff 与 host pool。

## 备注

- 目前 WPA2-PSK 支援 CCMP + PSK、非 MFP-required；SAE/WPA3、TKIP group key 未实作。此机使用者网路为 WPA2-PSK，已通过。
- 最终有效 kernel/payload 只在本地 `.tmp/local-inputs/work`，未提交任何映像或韧体；提交物只有原始码、脚本、测试与本证据。
