# 本机编译记录（2026-12-25，证据级：已编译）

- 方法：机械复现 `.github/workflows/kernel.yml` 全部步骤（生成脚本在 `.tmp/local-build/run.sh`，不入库），固定上游 `iola1999/hackios-xnu-kernel@3a77e8eb653c7dbd963e6906dda98da72abe9629`，`wifi=yes`（`NO_WIFI` 空）。
- 产物：`mach.development.bcm2837`，21 MB，Mach-O 64-bit arm64，**SHA256 `94a04504…`**（完整值在本机 `work/kernel/` 构建树，未入库）。
- 关键字符串门禁实测：`unixnu-wifi: board ready`、`battery_readonly`、`haotian_audio_play`、`BlastDoo`、`minisandbox: request 2` 均在产物中。
- 本机编译中发现并修复两处真实树问题（已同步回仓库并更新测试）：
  1. `apply_board.py` 的 hot-reset 锚点误写 `GCC_PCIE_HOT_RST`，真实源码为 `card_hot_reset_register()`，原锚点计数为 0 直接报错。
  2. `unixnu_wifi_sta.c` 引用了 `nw_abi.h` 声明但 `nw_wifi.o` 未实现的动态信道表 getter，链接报 Undefined symbols；改为静态表（保留补齐的 5720 MHz），`test_apply_link.py` 同步改为反向断言。

## mcce clobber 补齐与重编译（2026-12-25 晚）

- `apply_minicrypto.py` 新增结构化变换：`mc_ce_arm64.c` 9 处 `#ifdef KERNEL` 清单与各自 `#else` 清单对齐（审计见 `mcce-clobber-audit.md`），计数断言 9 且幂等；`test_apply_minicrypto.py` 增加反向用例。
- 在同一构建树重编译通过，产物 SHA256 更新为 **`cef51d39…`**（`mach.development.bcm2837`，21 MB，arm64，0 error）。
- SHA-512 标量短路仍保留（云端已验证路径，不在本轮冒险改动）；CE 路径的 AES/SHA-256/pmull clobber 已补。

## 上机验证（2026-12-25，实机日志）

- `16a6c312` 打包内核 + `ramdisk-audio-d27.apfs`（`bbaa09e3`）→ 载荷 `996a1366`，`--audio`、fingerprint `f61fa44841707782`，300 s 轮次：`survived=300 s`、无 panic、`FIPSPOST 24/24 PASSED (94 ms)`、`oem stop` 后 `android_restored=true`。详见 [ondevice-run1.md](ondevice-run1.md)。
- 结论：补齐 9 处 clobber 后本机编译内核实机可启动且加密自测全过，**已升级为「实机日志」**（未做交互与长测）。
- 本机为 Apple Silicon 原生构建，CI 为 `macos-26-intel` 交叉编译；产物仅在此机/此树有效，换机需按 `kernel.yml` 重建。
