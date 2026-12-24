# UniXNU Ath12kWifi 完整栈替换：阶段 0／1（2026-12-24）

## 阶段 0：组件构建链可行性（通过）

| 项目 | 结果 |
|---|---|
| 镜像 | `https://mirrors.tuna.tsinghua.edu.cn/git/linux-stable.git`（`git config --global url.<mirror>.insteadOf https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git`）；`v7.0.14^{}=458c6079fc1d41d564c37679c8ace02cd83ee817`，与 `tools/source-lock.json` 的 `linux.commit` 一致 |
| 耗时 | 原 `git.kernel.org` clone 15 分钟仍卡在 147 MB pack；镜像后 `fetch-sources.sh`＋`prepare.sh`＋正式编译合计 2m38s（首次） |
| `fetch-sources.sh` | 验证 Linux／FreeBSD／supplicant 锁定源码，写 `out/source-identity.json` |
| `prepare.sh` | 生成 include trees、打 ath12k／mac80211／cfg80211 补丁、staged 83 mac80211／32 cfg80211／crypto／cfg80211-native |
| host 检查脚本 | `tools/build-ath12k.sh` 硬编码 clang 21 include 路径，本机 clang 17 ⇒ `stdint.h` 找不到；它是 host 检查用，不是正式入口 |
| 正式入口 | `UniXNU-sheng/scripts/build-ath12k-wifi.py`（`xcrun -f clang`＋`-print-resource-dir`、`brew llvm` 的 `llvm-nm`／`llvm-objcopy`），13 秒（增量）编出 **128 个内核物件**、8.9 MB，`build-report.json` 的 `runtime=mainline` |

## 阶段 1：CI 接入（本机完整跑通，待 CI 验证）

- 新增 `haotian-port/unixnu-wifi/`：`build_component.py`（固定两仓库提交、镜像、`--cache` 同步、生成 `component-manifest.json`）、`kernel_target.py`（TRIPLE 预设 `arm64-apple-ios17.0`，同 UniXNU 主仓预设）、`test_build_component.py`。
- 固定提交：`UniXNU/Ath12kWifi@aa9a1b024ffb5ca782fda6a4f43c23e32f5383af`、`UniXNU/UniXNU-sheng@7ef60815836d540da312697b89712956094d2a77`。
- `kernel.yml` 新步骤：镜像 config、`actions/cache`（`work/unixnu-cache`）、`brew llvm`、主机测试、`build_component.py`。
- **物件未链接进 XNU 内核**（`linked_into_kernel: false`）；现有 `tools/mk-ath12k.sh` 与 `xnu26/build-macos.sh` 完全未动，CI 的内核产物不变。
- 本机验证：`test_build_component.py` PASS；`build_component.py --work … --out … --cache …` 产出 128 物件、`build_report_sha256=72db98e4692ca10c59c991975f3d0c1ad8b71814d31648a0f9ab1a0da85e2621`。
- 测试可证伪性：`ensure_checkout()` 会拒绝 HEAD 不是固定提交的 checkout（改回旧值／换提交会失败）。

## 后续阶段

2. 板级：依 `ANDROID-DRIVERS-20261217.md` 第 8 节检查表，用本机 `haotian.dtb` 与 `dada-v-oss`／`hakios_dada_wifi.c` 事实写 haotian 的 `lx_platform`／`nw_board`（PCIe0、WLAN_EN、供电、PDC、MSI、DMA）。
3. OS 层：iOS 26 的 en0／Apple80211／`configd` 与 `wpa_supplicant 2.12` 控制通道。
4. 逐层上机（每轮单一变因），直到设定里连网、开网页（用户确认）。

B4 在完成实机验收前仍标「未通过」。
