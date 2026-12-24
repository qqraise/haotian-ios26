# annibale 对照与阶段 0（haotian iOS 26）

日期：2026-12-24。目标机型：小米 15 Pro（`haotian`，SM8750，iOS 26.6.2 23G90）；基线：`origin/main` `20b416d`。

对照对象：[`iola1999/hackios-redmi-k90-annibale`](https://github.com/iola1999/hackios-redmi-k90-annibale)
v0.3.4（REDMI K90／`annibale`／SM8750，本机唯读拷贝 `.tmp/ref-annibale`，commit `1cdd9218cedecc792df800f910fe6232630bcc00`）。
它目前是「真分区＋双系统＋Metal 加速＋相机＋影片硬解＋TrollStore」的成品路线，但硬件是 K90，
**只能当工程样板、架构蓝图和验收方法，不能照搬值、分区布局、loader、内存图、固件或校准**。

本目录是阶段 0 的纯主机产物：不改驱动、不上机、不碰手机分区。阶段 1 起的实机验收另开分支与载荷轮次。

## 1. 索引

| 文件 | 内容 |
|---|---|
| [GAP-MATRIX-20261224.md](GAP-MATRIX-20261224.md) | 按子系统对照 annibale v0.3.4 与 haotian 现状、可借用／不可照搬项、责任阶段 |
| [ENGINEERING-LOOP-20261224.md](ENGINEERING-LOOP-20261224.md) | 借 `k90auto` 的 manifest／日志快照／证据归档／安全收尾，列阶段 0 已落地与后续工程闭环 |
| [FEATURE-PLANS-20261224.md](FEATURE-PLANS-20261224.md) | 阶段 1 确认尾巴与蓝牙用户态、Wi-Fi、振动、相机、硬解、基带、TrollStore、分区固化的独立方案 |

现行总状态见仓库根 `STATUS.md`（以最新提交与 `evidence/` 为准）；改驱动前必读
`haotian-port/ANDROID-DRIVERS-20261217.md`；已走过的死路见 `DEAD-ENDS.md`。

## 2. 阶段 0 已完成的工程闭环

阶段 0 唯一的代码改动是让「本地 Apple Silicon clang 编出的内核会在真机 `minicrypto sha384 self-test` panic」
成为可复现、可测试、可由 CI 处理的正式步骤（此前只记录在 `.tmp/` 和 `STATUS.md`）：

- `haotian-port/unixnu-wifi/apply_minicrypto.py`
  - 保留 `mc_digests.c` 的标量 SHA-512 回退锚点；
  - 新增 `mc_ce_arm64.c` `mc_ce_sha512_compress()` 的 KERNEL 分支 clobber 锚点，把 `"memory"`
    替换为与 `#else` 相同的 `"v0", "v1", "v2", "v3", "v4", "memory"`；
  - 两处修补先全部做锚点校验、再统一写盘，锚点漂移不会留下半补丁；重复执行幂等；
  - 同时作用于上游生成的 `xnu/files/` 与 `xnu-src/xnu-12377.121.6/` 两份文件。
- `haotian-port/unixnu-wifi/test_apply_minicrypto.py`
  - fixture 覆盖标量回退与 CE clobber、双路径、幂等、锚点不存在／重复时失败；
  - 专门断言旧 KERNEL `#ifdef` 块与旧 `"memory"` clobber 已消失（改回旧值会失败）；
  - CE 锚点漂移时断言 `mc_digests.c` 未被提前写盘；
  - 真实内核树存在时附加校验。
- `.github/workflows/kernel.yml`：在 `xnu26/apply.sh` 之后先运行主机测试，再应用补丁；
  步骤名更新为 `haotian minicrypto SHA-512 fallback and CE clobber fix`。

主机验证：`python3 haotian-port/unixnu-wifi/test_apply_minicrypto.py` 通过
（`PASS minicrypto fixture and anchors (kernel tree not present)`）；另用真实上游
`mc_ce_arm64.c` 临时副本验证替换后无旧 KERNEL clobber 块，且
`clang -fsyntax-only -target arm64-apple-darwin -O2` 通过（`已编译` 级语法检查，不是完整内核构建）。

本轮不改写、不合并已有的两个 Open PR：

- PR #1 `cpufreq-boot-turbo`（提交 `5bf321c`）：可选 CPU 启动档位 `cpufreq_boot_turbo=1`（仅 `cpufreq=1`，默认关闭），主机测试通过，未上机。
- PR #2 `ktrace-bg`（提交 `bb3c650`）：默认拒绝 DEVELOPMENT 内核后台 `tailspind` ktrace，`ktrace-bg=1` 恢复；主机测试通过，未编译、未上机。

两者需单独审查／合并并在云端 `kernel.yml` 验证；本次阶段 0 分支不复用其文件。

## 3. 边界与安全规则（阶段 0 原样保留）

- 只用 `fastboot boot`；禁止 `fastboot flash`／`erase`／`set_active`、loader `oem flash_boot`／`oem logwrite`／`oem android`／`oem dsu patch`。
- `oem dsu varzero`／`varpatch`（及 `provision_var.py`、`run_boot.py --provision-dir`）会清 iOS 资料卷，需用户明确同意才能执行。
- 保留 `battery_readonly=1`；不开启 `touchscreen=`、`sensors_hw_i2c=`、`sensors_probe=`、`sensors_scan=`、`modem=`；不绕过功放保护、不调高增益。
- 不提交 Apple 档案、厂商固件、本机校准、手机序号、MAC、token、密码、载荷；私有输入只留 `.tmp/`。
- 结论只用四级：`主机测试` → `已编译` → `实机日志` → `用户确认`；没在手机上验证过的不得写成已修好。

## 4. 主机测试

```sh
export PATH=/opt/homebrew/bin:$PATH
python3 haotian-port/unixnu-wifi/test_apply_minicrypto.py
for t in launchd-jobs/test_restore_jobs wifi-peach-20261215/test_preflight \
         wifi-peach-20261215/test_read_firmware_fat sensor-wifi/test_apply_kernel \
         persist-var/loader/test_battery_policy persist-var/loader/test_fault_state \
         persist-var/loader/test_boot_safety persist-var/scripts/test_scripts \
         audio/test_audio_mount display-lock/test_preferences; do
  python3 haotian-port/$t.py || echo "失败：$t"
done
```

`build-preflight/test_gpu_inputs.py` 属于并行会话未提交内容，本分支不存在，待其进入主干后再纳入上述列表。
