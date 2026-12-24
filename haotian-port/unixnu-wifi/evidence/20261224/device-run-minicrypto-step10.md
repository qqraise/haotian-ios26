# UniXNU 完整栈：实机除错记录（2026-12-24）

## 已修复的两个问题

1. **minicrypto sha384 self-test panic（本地 CI 产物）**
   - 首次载荷 `8f00bc09`（内核 `1396a7da`）在 `EARLY_BOOT` panic：`minicrypto: sha384 self-test failed @mc_provider.c:505`
   - 根因：本机 Apple Silicon clang 交叉编译的 `mc_ce_sha512_compress()` CE 路径在 SM8750 上自检失败；纯 C 标量 `sha512_compress_scalar()` 正确
   - 修复：`apply_minicrypto.py` 锚点替换 `mc_digests.c` 的 `sha512_compress()` 强制走标量路径，`test_apply_minicrypto.py` PASS；载荷 `b537ac20`（内核 `dee2c199`）上机确认 `minicrypto: registered`，不再 panic
2. **step 10 未进入 UniXNU 栈**
   - `b537ac20` 上机：PCIe0 上电与链路正常（`the link is up`），但 `annibale_lx.c` 因 `mk-ath12k.sh` 停用而 `lx: THE DRIVER IS NOT BUILT IN ...`，`pcie: step 10: the driver starts (annibale_lx.c): 6`，未呼叫 `mhi_pcie_radio_boot()`
   - 修复：`apply_link.py` 锚点替换 `mhi_pcie.c:1150` 的 `annibale_lx_start()` → `mhi_pcie_radio_boot()`（后者已改为 `unixnu_wifi_board_start()` + `unixnu_wifi_sta_attach()`），`test_apply_link.py` PASS；本地内核 `585fd19d`、打包 `fa4c2a0a`、载荷 `68710f90`

## 第三次上机：loader firmware-fault（未解决）

载荷 `68710f90`，loader 日志 `.tmp/local-inputs/work/b4-unixnu-run5/latest.log`：
```
UEFI EXCEPTION type=0 elr=cea39f50 esr=96000010 far=ccc00000 lr=cea39eb4 sp=a764b2a0 spsr=80000205
loader image base cea31000 (elr offset 8f50)
result: firmware-fault 0 cea39f50
```
- `esr=0x96000010` = 资料中止（translation fault level 0），`far=0xccc00000`
- 异常发生在 loader 自身（`elr offset 0x8f50`），`loader_04_fault_payload_nvram.inc:107-121` 记录 `firmware-fault` 并进入有界 USB 服务视窗
- 无内核日志；`oem dsu demand` 回 1（fault 状态），`stage`／`oem run` 仍回 0 但 10 秒内即 fault

## 两个候选原因（需用户决定，不继续猜改）

1. **板级 `nw_board` 存取的位址越界**：`unixnu_wifi_board_start()` 中 `mhi_pcie_ep_conf_read()`（新导出的 `ep_conf`，依赖 `mhi_pcie.c` 的 `conf` 映射）或 `u_msi_target` 的 `u_msi_pa` 在 step 10 期间读写了Loader 未映射的 `0xccc00000`，触发资料中止
2. **loader 与内核并发存取 PCIe0 视窗**：`dsu demand` 与 step 10 上电／配置空间 remap 时序重叠（loader 的 `config_window()` 与内核 `mhi_pcie_power.c` 同时操作 region 0／iATU）；需按 `ANDROID-DRIVERS-20261217.md` 第 8 节核对 loader 与内核的 PCIe 视窗所有权

手机目前停在 loader `firmware-fault` 状态，需用户强制断电重启（或 host 请求 reboot）才能恢复。B4 仍「未通过」。
