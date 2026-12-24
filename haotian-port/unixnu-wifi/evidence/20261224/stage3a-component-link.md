# UniXNU 完整栈替换：阶段 3a 组件连结（2026-12-24）

## 结果（已编译／主机测试；未上机）

128 个 UniXNU Ath12kWifi 内核物件合并为单一可重定位物件并连结进 XNU 内核，本地 CI 全流程编译成功，无未定义／重复符号。

| 项目 | 结果 |
|---|---|
| 合并物件 | `ld -r -arch arm64` → `unixnu-ath12k.o`（1.6 MB，2108 个已定义符号） |
| 与现有内核符号冲突 | **0**（2108 vs 25277，`nwk_` 前缀隔离生效） |
| 未定义符号 | 13 个，全部由现有内核提供（0 缺失） |
| 内核入口 | `_nw_wifi_set_platform`、`_nw_wifi_start`、`_nw_wifi_step` 与 `_unixnu_wifi_board_start`、`_mhi_pcie_radio_boot` 均在内核中 |
| 本地内核 SHA256 | `1d207922a69e02a6e81eed2b74efe61c4420449295c9159e6e864790bf115813`（基线 `e011a186`、阶段 2 `3f480f01`） |

## 档案与接入

- `haotian-port/unixnu-wifi/merge_component.py`：合并 128 个 `.o`（要求 ≥100，避免空目录）
- `haotian-port/unixnu-wifi/apply_link.py`：锚点替换 `xnu26/build-macos.sh`（`LX` 指向合并物件、停用 `mk-ath12k.sh`）与 `mhi_pcie.c` 的 step 10 `mhi_pcie_radio_boot()`（改呼叫 `unixnu_wifi_board_start()`，带 extern 宣告）；同时写 `xnu/files` 与 `xnu-src`，复制合并物件到 `xnu-deps/build/unixnu-wifi/out/`
- `haotian-port/unixnu-wifi/test_apply_link.py`：锚点唯一性、改回旧值／缺锚点会失败、板级呼叫检查
- `board/unixnu_wifi_board.c`：启用 `u_poll()`→`nw_wifi_step()`、`unixnu_wifi_board_start()`→`nw_wifi_set_platform()`＋`nw_wifi_start()`
- `kernel.yml`：新增「UniXNU Ath12kWifi link into kernel (stage 3a)」步骤

## 边界

本阶段只完成内核侧连结与本地编译，**未上机**；iOS 26 OS 层（en0／Apple80211／`configd`）与 `wpa_supplicant 2.12` 用户态控制通道留阶段 3b。B4 仍标「未通过」。
