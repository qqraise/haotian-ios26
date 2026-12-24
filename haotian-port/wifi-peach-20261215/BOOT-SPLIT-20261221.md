# PEACH 的 BHIe 必须跳过 SBL（2026-12-21）

状态：主机测试通过，尚未以本修复完成实机联网验收。

既有 session04：BHI 成功，BHIe 成功，EE 仍停在 SBL=1、MHI M0，约 20 秒后等候 mission mode 逾时。这代表传输成功，不能证明传输的内容及范围符合晶片协定。

## 原厂依据

- [cnss2/pci.c](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/wlan/platform/cnss2/pci.c)：`cnss_is_tme_supported()` 明确包含 `PEACH_DEVICE_ID`；`cnss_pci_register_mhi()` 设定 `sbl_size = SZ_512K`、`seg_len = SZ_512K`、`tme_supported_image`。
- [平台 MHI host/boot.c](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/bus/mhi/host/boot.c#L527)：`mhi_fw_load_handler()` 在 BHI 成功后，对 `tme_supported_image` 设定 `fw_data = firmware->data + sbl_size`、`fw_sz -= sbl_size`，再建立 BHIe 向量。
- 通用 GKI 的同名档案没有这个平台扩充，因此仅对照 common kernel 会漏掉此差异。

## 修改

先执行 `sensor-wifi/apply_kernel.py`，再执行本目录的 `apply_kernel.py`。两个内核来源目录均处理；先验证所有来源，才写入，重复执行不变。

- PEACH `0x110e`：BHI 仍传第一段；BHIe 使用 `seg_pa + 1`、`size - 512 KiB`。
- K90 `0x1107`：BHIe 仍传整个档案。
- PEACH 档案不超过 512 KiB 时拒绝启动；空向量同样拒绝。
- 额外列印 BHIe payload offset、大小及向量数。
- 不更改固件内容、验证机制、版本守卫或逾时设定。

本机 session04 的 amss20.bin 为 6,930,496 bytes，修正后 BHIe 应为 **6,406,208 bytes / 13 entries / offset 0x80000**；原先错误为 6,930,496 bytes / 14 entries / offset 0。

## 验证

`test_boot_split.py <kernel-tree>` 抽取实际变换后的 C 区块，与内核原有 `mhi_boot.c` 一起，以 clang C11、`-Wall -Wextra -Werror -fsanitize=address,undefined` 编译执行。

涵盖 PEACH/K90、SBL 边界前后、精确整段、尾段、两种实机固件长度、最大 32 段、非连续 DMA 位址、向量总长、BHI 仍使用第一段，以及 DMA 成功不会提前判定 mission mode 成功。把偏移改回 0 后，同一测试必须失败。CI 已加入此测试。

待实机确认：先看到上述 payload 记录，再检查 EE 进入 AMSS/WFW、QMI FW_READY、网卡注册、扫描、关联及网页流量。此协定差异有明确原厂依据，但目前仍不能宣称它是所有后续阻塞的唯一原因。
