# 以本机原厂资料适配 PEACH MHI（2026-12-21）

状态：本机 Android root 唯读取证完成；本次 MHI 适配的主机 C/ASan/UBSan 测试通过，尚未实机验证。

## 直接来自本机的证据

重新启动 Android 后，采集这台 haotian 的 `/sys/firmware/fdt`、原厂开机 dmesg、MHI/CNSS IPC 记录、regulator summary 及 CNSS 状态。原始资料仅保存在本机，不公开；下列摘录不含 MAC、序号或凭证。

| 项目 | 本机已确认的值 |
|---|---|
| PCI | vendor 0x17cb、device 0x110e、revision 1 |
| 驱动 | `qca_cld3_peach_v2`；原厂拒绝为 0x1107 或晶片版本 1 构建的驱动 |
| 主固件 | `peach/amss20.bin`；MHI IPC 明确列印 `tme_supported_image:True` |
| 板级 / 监管档 | `peach/bd_o2.elf`（125288 bytes）、`peach/regdb_xiaomi.bin`（24278 bytes） |
| IPCR | 通道 20/21 均启动成功；RX buffer 0x8000 bytes，原厂 CNSS 配置 64 个元素 |
| MHI 扩充 | 原厂初始化带宽缩放事件环 2、host notification doorbell；时间同步设定失败后仍能完成 Wi-Fi 初始化 |
| 本机原厂状态 | `QMI_WLFW_CONNECTED`、`FW_MEM_READY`、`FW_READY`、`DRIVER_PROBED` |
| 装置树 | `/soc/qcom,cnss-peach@b0000000`、supported-ids=0x110e；WLAN_EN=GPIO16，host/dev SOL=GPIO202/203 |
| PDC | s5f 电压 upval/dwnval 均为 876 mV，与既有 haotian 电源适配一致 |

## 源码依据与修改

使用适用小米 15/15 Pro 的官方 `dada-v-oss`，而不是以 K90 的资料推定本机需求：

- [MiCode WLAN pci.c，0e5909a09a43e4d86f82d7ef9dbde2541b4b61c4](https://github.com/MiCode/vendor_qcom_opensource_wlan/blob/0e5909a09a43e4d86f82d7ef9dbde2541b4b61c4/platform/cnss2/pci.c)：`cnss_mhi_channels_no_diag` 的 IPCR20/21 深度均为 64，事件环 1，传输方向 TO/FROM_DEVICE，`buf_len=0x8000`。
- [MiCode MHI init.c，afb5a488a44e7e980b2ef7b4c145703cfcb7aac5](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/afb5a488a44e7e980b2ef7b4c145703cfcb7aac5/drivers/bus/mhi/host/init.c#L132)：注解明确说明 MHI 环须按环长度对齐；`mhi_alloc_aligned_ring()` 依 `len` 对齐 DMA 位址。

12-21 的移植版实机记录中，第二个事件环的 base 为 `0xcbf8a200`、长度 4096，未符合 4096-byte 对齐。本次对 PEACH 的每个事件环先依其长度对齐，再设定上下文与门铃。K90 的配置保持原状。

IPCR backing arrays 扩大到 64；`pcie_ipcr64=1` 仅对 PEACH 启用本机深度，K90 仍为 16。不带此开关时保持 16，便于将「修正环地址对齐」和「改用本机 IPCR 深度」分两轮验证，避免把两个变因混为同一结论。这是过渡测试安排；本机 64 元素配置尚未完成实机验收。

没有照搬原厂四个事件环：带宽缩放与卫星 offload 需要对应协定处理，不能只增加数量。也不能仅凭这些差异就断言它们造成先前的 `0x3086`。先验证已知环对齐缺陷，再依实机记录处理其余差异。

## 主机验证

`test_mhi_layout.py <kernel-tree>` 抽出实际变换的 `contexts()`、IPCR 选择函式及 backing array 宣告，以 clang C11、严格警告及 ASan/UBSan 编译执行。检查 PEACH 两个环的对齐、互不重叠、上下文与门铃一致、32 KiB 上下文区域界限、IPCR 开关值 0/1/2、K90 布局保留。移除对齐或把启用后深度改回 16，同一组测试均会失败。

既有 BHI/BHIe 分段测试仍通过。先前的 BHIe 修复已实机确认可在 575 ms 进入 AMSS；它不代表后续 MHI、QMI 或联网适配已完成。
