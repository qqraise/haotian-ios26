# B5 WCN7861 PERI 路径实作（2026-12-24，主机测试）

## 背景
本机为 WCN7861 / Peach v2（PCI `0x110e`）。既有 `annibale_bt_hci.c` 只处理 K90 WCN7850 与
`gngbtfw20.mbn`/`gngbtnv20.*` H4 流程；`haotian-hakios` 同机硬体日志显示冷启动在 PERI（TX `0x31`/RX `0x34`）、
需 8 Mbps、`brhperifw20.tlv`/`brhperinv20.bin`/`tmel_peach_20.elf`/`brhbtfw20.tlv`/`brhbtnv20.*`，以及
`pcie_sleep_clock=board`/`pcie_smps_hpm=1`/`pcie_aop_pdc=1`、`wcn_sw` GPIO18/19 func1、BT_EN 150 ms
放电/150 ms settle。

## 改动（全部在 `haotian-port/bluetooth/`）
- `annibale_bt_peri.inc`：PERI wake/GET_VERSION/8 Mbps/ARBITRATE/PERI fw+NVM/reset/TME-L/ACTIVATE BT、
  H4 EDL 版本与 board id、`brhbtfw20.tlv`/`brhbtnv20.*` 分段下载（动态改 tag 2/17/27）、HCI Reset、
  Local Version、BD_ADDR、IBS sleep/wake，最后做 10 s LE scan 或交 `bluetoothd`。
- `annibale_bt_uart_peri.inc`：SE14 128 MHz GPLL0_MAIN×16/75 div1 切 8 Mbps。
- `apply_kernel.py`：新增 `bt_hci_peri`、`bt_uart`、`bt_private`、`mhi_power_bt` 变换，写入
  `xnu/files` 与 `xnu-src/...`（idempotent）；PERI 由 `bt_peri=1` 或 fw 目录存在 `brhperifw20.tlv` 自动选中，
  否则保留 `gng*` 旧路径；K90 行为不变。
- `test_peri.py`：主机 PERI 晶片模拟器，验证命令顺序、8 Mbps、TME-L、H4/EDL、NVM tag 改写与 LE scan；
  同时检查 UART/pin/clock 与 `mhi_pcie_power.c` 变换标记与 idempotency。
- `persist-var/scripts/build_payload.py --bt`：追加 `pcie_sleep_clock=board pcie_smps_hpm=1 pcie_aop_pdc=1`。
- `wifi-peach-20261215/preflight.py` + `test_preflight.py`：`bt=` 必须带上述三个旗标与完整固件集
  （`brh*` 或 `gng*`；`tmel_peach_20.elf` 只由 Wi-Fi 需求触发，不再单独当成 PERI 侦测）。

## 验证（主机测试，无实机）
- 在 temp tree 依序套 `sensor-wifi` → `wifi-peach` → `bluetooth`（套两次确认 idempotent）：
  `test_apply_kernel.py` PASS、`test_peri.py` PASS（两行 PASS）。
- `wifi-peach-20261215/test_preflight.py` 5/5 PASS。
- `wifi-peach-20261215/test_boot_split.py`、`test_mhi_layout.py`、`sensor-wifi/test_peach_window.py`、
  `test_peach_power.py`、`sensor-wifi/test_apply_kernel.py`（使用 Python 3.14）全部 PASS。
- 后续实机（`b5-final-run1`）已用本地 CI packed 内核 `a7ffe6e4…` 通过，见 `b5-device-run.md`。
  活动槽 `_a` 的 `bluetooth_a` 确认为 `brh*` 套件；首次 8 Mbps 失败后在 PERI 路径改用
  `annibale_bt_uart_rfr_hold()` 与 S-only stop，详见 `b5-device-run.md`。
