# M0 标准 Linux MHI host 对齐（主机编译通过，未链入／未上机）

日期：2026-12-24
状态：**M0 完成（主机测试＋主机编译）**；M1 实机未做，B4 维持「未通过」。
依据：`haotian-port/wifi-mainline/EXPLORATION-20261224.md`；Linux MHI host 锁定版本同既有 `Ath12kWifi` 的 Linux `7.0.14`（`VERSION=7.0.14`，tarball SHA256 `de9999b784d2293f00d39c62d8f92a08ab8a54bc4e80ffd250a0c09cb07a0f98`）。

## 做了什么（全部由 `apply_kernel.py` 锚点替换／复制，不提交内核原始码）

| 档案 | 变更 |
|---|---|
| `haotian-port/wifi-mainline/lx_mhi.c` | 新增 `wifi/lx` 平台层：PEACH (`0x110e`) 以 Linux 标准 MHI host API 做 `mhi_register_controller` → `mhi_prepare_for_power_up` → `mhi_sync_power_up`；用 Mainline 同一个 `ath12k_wifi7_mhi_config_wcn7850`（IPCR 20/21、64 elements、event ring 32/256、`buf_len=8192`、`timeout_ms=2000`）；poll IRQ/tasklet 驱动 MHI 状态机；注册 `IPCR` MHI driver，`mhi_prepare_for_transfer` 后 queue 64 个 8 KiB DMA RX buffers，接到既有 `annibale_qrtr`（`lx_os_qrtr_attach/input`）。 |
| `haotian-port/wifi-mainline/lx_mhi.h` | `lx_mhi_power_up/power_down` 宣告。 |
| `haotian-port/wifi-mainline/lx_mhi_compat.h` | MHI 需要的 LinuxKPI 小介面（`struct bus_type`、`mhi_device_id`、`IRQF_NO_SUSPEND`、`read_lock_bh` 等）。 |
| `haotian-port/wifi-mainline/patches/include-linux-mhi-host.patch` | 对 FreeBSD 15.1 LinuxKPI 的 Wi-Fi overlay 补丁：无 class 装置的最小 device/driver 支援、log 改 `printf`、`kobject_uevent_env`/sysfs no-op、`__vmalloc` 走 `lkpi_kvmalloc`。 |
| `haotian-port/wifi-mainline/apply_kernel.py` | 套用上述档案并修改 kernel tree：`tools/mk-ath12k.sh` 从已锁 Linux tar 解出 `drivers/bus/mhi/host/{init,main,pm,boot}.c`＋`include/linux/mhi.h` 并编进 `ath12k.o`（trace.h 换成空 trace stub）；`wifi/lx/ath12k/lx_pci.c` 只在 PEACH 分支走 `lx_mhi_power_up/down`（K90 保留 `lx_os_rproc_boot()`）；`annibale_lx.c/.h` 加 QRTR bridge；`mhi_pcie.c` 的 `mhi_pcie_radio_file()` 加 `amss.bin`→`amss20.bin`/`amss.bin` 映射。 |
| `haotian-port/wifi-mainline/test_apply_kernel.py` | 主机测试：幂等性、完整套用结果、缺锚点／改回旧值拒绝、MHI 使用 `ath12k_wifi7_mhi_config_wcn7850` 且无旧手写 channel 设定。 |

## 主机验证（2026-12-24）

- `/opt/homebrew/bin/python3 haotian-port/wifi-mainline/test_apply_kernel.py`：3 tests OK。
- 以干净的 `hackios-xnu-kernel-local` 实际档案（含 sensor-wifi 状态，暂存目录 `.tmp/local-inputs/work/wifi-mainline-apply-test`）套用 `apply_kernel.py` 后，从 **全新解压** 的 Linux 7.0.14／FreeBSD 15.1 源码执行 `bash tools/mk-ath12k.sh` 成功：
  - `mk-ath12k.sh: out/ath12k.o: 643666 bytes of code and data from 33 of the driver's files; 1 functions of the others are stubs (out/stubs.txt); asks the kernel for 50 names`
  - stub 仅既有 `ath12k_wifi7_pci_init`；`nm` 确认 `_mhi_register_controller`、`_mhi_prepare_for_power_up`、`_mhi_sync_power_up`、`_mhi_prepare_for_transfer`、`_mhi_queue_buf`、`_lx_mhi_power_up`、`_lx_mhi_power_down`、`_lkpi_request_irq`、`_tasklet_schedule` 均在 object 中；字串含 `lx-mhi:`／`mhi_register_controller failed` 等。
  - 本机暂存 object：`xnu-deps/build/ath12k/out/ath12k.o` SHA256 `4bf7a9c4af63ab52f5218635486f626edc9eb74965f0074975a971d0bd44bb4b`（测试树路径不同，CI hash 会不同）。
- overlay SHA256：`lx_mhi.c` `d57ec19b7d9b2bd94b6f726fac94422672b67bf237f75f44f8895ead130c2a2c`；`lx_mhi.h` `728fbfde9456991666c9698eebd29e6fbf1c129a7a35ddf80a60a7c3fb9c390e`；`lx_mhi_compat.h` `310bed52754994682ca12de1c0a1f833fcfd881f7edc08d8f2297e74e1f84c8f`；patch `959b1ffffa644ed6b4046bbcc2464afcb1050901a2d5d181200521a3353b3a0b`。
- 旧栈回归检查（主机）：`test_boot_split.py`、`test_mhi_layout.py` 针对旧 `mhi_pcie_fw.c` 的测试仍保留；本次未改其内容。

## 限制／下一步

- 本次没有把新 object 链进最终内核映像，也没有上机；**M1 尚未执行**。
- 目前分支的 CI `kernel.yml` 在阶段 3a 会把 `build-macos.sh` 的 Wi-Fi object 换成 `unixnu-ath12k.o`（另一条完整栈路线）；本 M0 新增的 CI 步骤只做本 object 的主机编译验证，不会改变该最终映像。要做 M1 单一变因上机，需另外产出「套用本 overlay、仍链旧 `ath12k.o`」的 kernel／payload（或由用户决定是否切回此路线）。
