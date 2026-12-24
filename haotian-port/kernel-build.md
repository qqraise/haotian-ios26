# haotian 内核构建（xnu-12377.121.6）

## 目标分两阶段

| 阶段 | 内容 | 判据 |
|---|---|---|
| 1（现在） | **原样构建 K90 的 `k90-port` 内核**，不改一行 | 内核能起、verbose 日志上屏、`loader_return_after` 按时回到 loader |
| 2 | 按 haotian 硬件替换驱动；根盘 + 用户态 | 进 SpringBoard |

第一阶段不改代码的依据：haotian 与 annibale 同为 SM8750，CPU/GICv3/PSCI/显示（走 UEFI framebuffer，
不依赖面板驱动）/UFS 路径完全通用；K90 的设备专属驱动（`xnu/files/bsd/dev/annibale/*`）在 haotian
上探测失败只会报错，不应阻止启动。**已知会不工作的**：触控（K90 goodix，haotian 是 Synaptics TCM over SPI）、
相机/基带/HDR（K90 也没做完）。

## 构建链（只能在 macOS + Xcode）

```
xnu26/apply.sh          # clone apple-oss-distributions/xnu @ xnu-12377.121.6（BASE ac9718fb…）
                        # → 按 xnu26/patches/series 逐个 git apply → 拷 xnu/files + xnu26/files
xnu26/deps-macos.sh --stage1     # 依赖源码 + iPhoneOS SDK → xnu-deps/26/
xnu26/build-macos.sh exporthdrs installhdrs
xnu26/deps-macos.sh --stage2     # libfirehose_kernel.a / libpthread_kext.a
xnu26/build-macos.sh             # gmake … ARCH_CONFIGS=ARM64 MACHINE_CONFIGS=BCM2837 KERNEL_CONFIGS=DEVELOPMENT
```

产物：`xnu-src/xnu-12377.121.6/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837`
（thin Mach-O；脚本把 LC_UUID stamp 成固定值 `c71f02b3-…`、固定 `KERNEL_BUILD_DATE`，
所以同源码可复现）。Wi-Fi 对象 `xnu-deps/build/ath12k/out/ath12k.o` 由 `tools/mk-ath12k.sh`
生成并链入；`NO_WIFI=1` 可跳过（构建更快，payload 更小）。

依赖细节：`xnu26/env-macos.sh` 定义 `XNU26_SRC` / `XNU26_DEPS` / `XNU26_SDK`；KDK 26 非硬依赖，
缺 `KDKROOT` 时脚本回落到 github.com/theo-os/xnu 的头文件副本。

## 云编译：`.github/workflows/kernel.yml`

- runner `macos-26`（Xcode 26.4/26.5 + iOS 26.5 SDK）；公开仓库免费，私有仓库 macOS 按 10x 分钟计费。
- 步骤：释放磁盘（删旧 Xcode / 模拟器 runtime / DerivedData）→ `brew install make`（脚本要 `gmake`）
  → clone `iola1999/hackios-xnu-kernel` 的 `ref`（默认 `k90-port`）→ apply → deps stage1
  → exporthdrs → deps stage2 → build → 上传内核 + sha256。
- `workflow_dispatch` 输入：`ref`（第二阶段换成自己的 `haotian-port`）、`wifi`（yes/no → `NO_WIFI=1`）。
- **磁盘是主要风险**：macOS runner 可用约 14 GB，`xnu-src`(含 `BUILD/obj`) + `xnu-deps`(含 SDK)
  可超 20 GB。不够时改 self-hosted 或本地 Mac 跑同一套命令。
- 首次大概率要迭代（脚本细节/磁盘/SDK 版本），每次约 20–40 分钟。

## 主机侧跑一次内核：`tools/kernel-run.sh`

```sh
# 前置：手机已在 loader（fastboot devices 显示 xnuloader）
#   不在就先：fastboot boot D:/haotian-uefi/Mu-haotian-xnu2.img
tools/kernel-run.sh <mach.development.bcm2837> 15 "-v"
```

脚本做：`mkpayload.py` 打包（`kernel=` + `--cmdline "loader_return_after=15 epoch=… -v"`）
→ `fastboot stage` → `oem run` → `getvar result`（阻塞等内核返回）→ `oem log` + `get_staged` 取日志。
payload 上限 `0x3700000`（55 MiB），超了脚本会拒绝（改 `NO_WIFI=1` 重编）。

## 第二阶段待办

1. 触控：Synaptics TCM over SPI（`synaptics,tcm-spi`），K90 的 `annibale_goodix.c` 不适用。
2. 音频：WCD939X + CS35L43×2 —— 与 K90 同组合，`annibale_audio*.c` 大概率可复用。
3. Wi-Fi：WCN7850/ath12k 同；固件需从 haotian 的 Android 提取。
4. 根盘：K90 从 userdata 划 `darwin`(16 GiB) + `darwin_var`；haotian userdata 478 GiB 足够。
5. 用户态：arm64e 必须 Apple clang（`xcrun -sdk iphoneos clang -arch arm64e`），同样走 macOS runner。

## ★ 首次上机结果（12-08 17:15，run 48024575887 的产物）

`tools/kernel-run.sh D:/haotian-uefi/mach.development.bcm2837 15 "-v"` → 日志 `D:/haotian-uefi/kernel-run.log`

**loader**：`kernel` 0x14757b8 → pa `8c3004000..8c5a5c000`；cmdline
`debug=0x8 cpus=1 ufs_shared_pa=0xcecdb000 loader_return_after=15 epoch=… -v autounlock=1`；
`identity d22`（iPhone 17 Pro）；合成 DT 3898 B；`kernel returned: log 24596 bytes`。

**内核跑通的部分**：Darwin 25.6.0；pmap/vm/zones；GIC v3（distributor + redistributor）；
`GenericARMPE: platform "D22AP"`；Skywalk 自检全 PASSED；BSD 网络栈（lo0、feth/utun/ipsec）；
**显示**：`MiniIOMobileFramebuffer` 驱动 haotian 面板 —— `display 1125x2436 on a panel of 1440x3200`，
DSI0 DCS 读写成功，`MiniAppleARMBacklight` 亮度 5→6750（400 nits，11 档校准表）。

**唯一阻塞**：`Waiting on <dict>IOProviderClass IOMedia Content Apple_HFS` —— 没有根盘（预期）。
15 s 后 `--- loader_return_after expired ---` 正常回到 loader。

无害噪声：`failed to find the interrupt-controller` / `failed to find cpu-debug-interface`（Apple DT 无此节点）。

**待验证**：本次 `cpus=1`，K90 用 `cpus=8`；多核、触控（Synaptics）、音频、Wi-Fi 都还没验。

