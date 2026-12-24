# haotian iOS 26 移植：AI 工作指南

给在这个仓库里工作的 AI（Claude Code、Codex 等）。目标：让小米 15 Pro（haotian，SM8750）上的 iOS 26.6.2（23G90）稳定运行并逐步走向日常可用。

本仓库是 2026-12-24 整理出的**干净基线**：合并了最新进度、删除过时实验目录、全部文档与代码注释为简体中文。逐轮排障历史在旧档案仓库 `qqraise/haotian-ios26-port`（只读，不再更新）。和其他文件冲突时，先看仓库实际内容，再看日期较新的文件。

## 1. 现在的状态

**全部主线任务已通过**（详见 `STATUS.md`）：稳定性（连续 2 × 900 s）、音乐／相簿／电话／拖曳／绘图／截图（用户确认）、喇叭 T/B 两声道（用户确认）、系统铃声路由（实机日志通过，待人工听感）、Wi-Fi WPA2-PSK＋Safari 上网（用户确认）、蓝牙内核级 PERI＋LE scan、身份 `v57`（180 s）、感测器加速度计／环境光／接近（60 s）。未做：相机、振动、行动网路、影片硬解、蓝牙用户态、分区固化。

**改任何驱动前必读 `haotian-port/ANDROID-DRIVERS-20261217.md`**：内核来自 Redmi K90，很多硬件值不适用这台手机；原厂值去哪查、哪些已确认不同、哪些不能碰都在里面。

## 2. 不可违反

**手机**
- 只用 `fastboot boot` 暂时启动。不执行 `fastboot flash`、`erase`、`set_active`、分区修改，也不执行 loader 的 `oem flash_boot`、`oem logwrite`、`oem android`、`oem dsu patch`。
- `oem dsu varzero`、`oem dsu varpatch`（以及 `provision_var.py`、`run_boot.py --provision-dir`）会清掉 iOS 资料卷，用户明确同意后才能执行。
- Android 的 userdata 没有备份。任何可能动到它的步骤都停下来问用户。
- 同一时间只有一个 AI 操作手机；操作前确认无其他并行 session。
- 保留 `battery_readonly=1`，不开 `touchscreen=`、`sensors_hw_i2c=`、`sensors_probe=`、`sensors_scan=`、`modem=`。原因见 `ANDROID-DRIVERS-20261217.md` 第 3 节。
- 不绕过功放保护，不调高增益。第一次出声前请用户把音量调到最低并在场；有爆音、异响或发热立即 `oem stop`。

**仓库（公开）**
- 不提交：Apple 的档案（系统映像、`launchd.plist`、FeatureFlags、dyld cache）、厂商固件、本机校准、手机序号、MAC、token、密码、载荷。日志先脱敏。
- 不强制推送。涉及内核／载荷／上机验证的改动从 `main` 开分支、用 PR 合并；纯文档与小错可直推 `main`（须先过主机测试）。
- 不在对话里索取或接收 token、密码；需要登入时请用户自己登入。

**结论**
- 没在手机上验证过的，不写「已修好」。用这四级：`主机测试` → `已编译` → `实机日志` → `用户确认`。
- 「DMA 完成」不等于有声音，「驱动就绪」不等于能上网。

## 3. 做事方式

1. 开工先读：本档 → `STATUS.md` → 该任务对应的 README。动到驱动时，先走完 `ANDROID-DRIVERS-20261217.md` 第 8 节的检查表；查不到原厂依据就不改。
2. 每次上机只改一个变因；载荷、映像、RAM 盘都记录 SHA256。
3. 内核改动写在 `haotian-port/*/apply_kernel.py`（对固定的上游提交做锚点替换），不要提交改过的内核原始码。新改动要有能在主机上跑、而且改回旧值会失败的测试，并加进 `.github/workflows/kernel.yml`。
4. 同一个测试失败两次又没有新证据，就停下来，把日志和两个候选原因交给用户，不要继续猜。
5. 缺档案时先查第 5 节；查不到就问用户，不要用别的机型的档案代替。
6. 做完一项：证据放 `haotian-port/<主题>/evidence/<日期>/`，更新 `STATUS.md` 和 `haotian-port/DRIVERS-20261217.md` 的表格，再提交。
7. 用简体中文回复用户，先说结果，再说用户要做什么。
8. 走进死路的路线不要重试，见 `DEAD-ENDS.md`。

## 4. 任务状态

A1–A6（基础工程）、B1–B5（稳定性／服务／音频／Wi-Fi／蓝牙）、C1（身份）、C2（感测器）全部达标，无需再按旧顺序执行。后续工作直接从 `STATUS.md` 第三节的建议顺序开始：

1. 补确认类尾巴：铃声听感、C1 目视截图、感测器外观、Metal 加速验收。
2. 蓝牙用户态（`bt=4`）、Wi-Fi WPA3/SAE。
3. 相机／硬解／振动各立独立方案（开工前先写方案给用户选）。
4. 分区固化＋双系统选单留到最后，必须先取得用户对 `/data` 缩容的明确同意与备份。

## 5. 不在仓库里的输入档

大产物都在本机工作目录（`.tmp/`，gitignored）。仓库里没有、也不该有的：

| 档案 | SHA256 | 来源 |
|---|---|---|
| `Mu-haotian-dsu-batt-ab-03.img` | `30ee1db2` | 本机重建 loader（直接 PSCI reboot，提交 `b097525`）；当前正式加载器 |
| DSU 系统盘指纹 | `f61fa44841707782` | 只适用这台手机；监控脚本必须 `--fingerprint` 传入 |
| `ramdisk-combined.apfs` | `b82c4d1b` | 旧构建机 `~/haotian-tests/20261215-combined/` |
| `ramdisk-services-sb26.apfs` | `bccf8b32` | 560 服务＋sb26 D27AP 修复 dylib `8e13a2d6` |
| `ramdisk-wifi-sb26.apfs` | `f30ea68c` | 同上＋PEACH 固件 17 项 |
| `ramdisk-wifi-peri.apfs` | `682aab77` | 560 服务＋sb26 dylib＋`brh*`/`tmel_peach_20.elf` 等 21 固件档 |
| `ramdisk-audio-d27.apfs` | `bbaa09e3` | 系统铃声路由（D27AP 身份）正式 RAM 盘 |
| `ramdisk-sensors-fw3.apfs` | `5dc5d059` | C2 实机 RAM 盘（508 sensor＋21 firmware＋14 persist 种子）；本机专有不提交 |
| packed kernel（本地 CI，B3/B5/C1/C2） | `a7ffe6e4`（源 `7041f81b`） | 本地工作树须补 `mc_ce_arm64.c` 的 `v0..v4` clobber，否则 panic |
| `kernel-packed-unixnu33`（B4） | `95da499c` | 完整 UniXNU 栈最终核心；只留 `.tmp`，换机器即丢（见 STATUS 工程差距 3） |
| `payload-b3-inputpoll-fixed.bin` | `6f357758` | B3 诊断轮 |
| `payload-b4-unixnu-user2.bin` | `131f94ee` | B4 最终通过轮 |
| `payload-b5-final.bin` | `6dd1620f` | B5 最终轮 |
| `payload-c1-v57.bin` | `2f034c88` | C1（`--identity v57`） |
| `payload-c2-sensors3.bin` | `10193f0b` | C2 |
| `payload-audio-d27-final.bin` | `0f43c130` | 系统铃声路由正式载荷 |
| `bootstrap.apfs` | `4bf011b5` | payload 构建输入 |
| CS35L43 固件 5 个 | 见 `audio/pack_kernel.py` | 手机 `odm` 分区 `/firmware` |
| `crus_calr.bin`（本机校准） | `c800d365` | 手机 `persist` 分区 `/audio/`；本机专有不提交 |
| 感测器设定／校准树 `.tmp/local-inputs/sensors/tree` | 508 档，本机专有不提交 | Android `_a` 唯读取出 |
| 原厂 `launchd.plist`、`FeatureFlags/Domain/` | — | 手机上的 23G90 系统盘（A4 工具）或用户自己的 IPSW |
| `mkapfs.py` | — | `iola1999/hackios-xnu-userland` 的 `tools/apfs/` |
| PEACH Wi-Fi、蓝牙固件 | 取出时记录 | 手机 `modem_a`（当前 `_a` 槽）、`bluetooth_a` |
| iOS 系统盘 | demand 指纹 `f61fa44841707782` | 已作为 DSU 装在手机上；指纹只适用这台 |

`.tmp/` 里的东西换机器就丢。可复现的构建流程（尤其 B4 核心与 `mc_ce_arm64.c` 修补）要尽快正式化进 CI，见 `STATUS.md` 工程差距。

## 6. 环境与指令

- Mac（Apple Silicon）：`adb`、`fastboot` 在 PATH。脚本需要 Python 3.10 以上；本机用 Homebrew `/opt/homebrew/bin/python3`（3.14），系统 `/usr/bin/python3` 是 3.9.6，跑测试前先把 `/opt/homebrew/bin` 放到 PATH 前面。
- 本机没有 `gmake`、`nproc`、`xnu-deps/26` 快取，正式内核以云端 CI 为准；本地 CI 建出的核心若未补 `mc_ce_arm64.c` 的 `v0..v4` clobber 会 `minicrypto sha384 self-test` panic（此修补不在本仓库，见 STATUS 工程差距 4）。
- 内核 CI：`.github/workflows/kernel.yml`（`kernel-xnu12377`，`macos-26-intel` 交叉编 ARM64，`wifi=yes` 约 23 分钟）。历史轮次跑在临时仓库 `qqraise/haotian-ios26-ci-tmp` 的 `work/ios26-stabilize` 分支；新仓库的改动要在本仓库触发或按同样方式镜像。用户态 CI 在 `to-mid/haotian-kernel-ci`（指引副本在 `github-kernel-repo/`）。
- 手机目前 Android 活动槽 `_a`、已开 USB 侦错。进 iOS 后 adb 不通是正常的，改用 `fastboot -s <loader 序号>`。上机轮次用 `haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py`，必须带 `--fingerprint f61fa44841707782`（默认指纹已过时，漏传会报 `pinned, aligned DSU metadata not found`）。
- 内核运行中可用 `oem log`、`getvar result`、`oem screenshot`、`oem stop`，不能 `stage`。`oem sh` 曾经只被接受、没有输出，不要依赖它。

主机测试（不需要手机和固件，改动前后都要跑）：
```sh
export PATH=/opt/homebrew/bin:$PATH
for t in launchd-jobs/test_restore_jobs wifi-peach-20261215/test_preflight \
         wifi-peach-20261215/test_read_firmware_fat sensor-wifi/test_apply_kernel \
         persist-var/loader/test_battery_policy persist-var/loader/test_fault_state \
         persist-var/loader/test_boot_safety persist-var/scripts/test_scripts \
         audio/test_audio_mount display-lock/test_preferences \
         build-preflight/test_gpu_inputs; do
  python3 haotian-port/$t.py || echo "失败：$t"
done
```
需要内核树的测试由 `kernel.yml` 执行；`test_restore_jobs.py <mkapfs.py>` 另跑 7 项含感测器树验证与整盘打包测试。

## 7. 上机常用命令

B 系列已完成，以下保留为**回归验证模板**（改动音频／Wi-Fi／感测器后重跑）：

```sh
# 载荷（WORK 里要有 bootstrap.apfs；B 类长测 --return-after 0）
python3 haotian-port/persist-var/scripts/build_payload.py --workdir WORK --no-verify-inputs \
  --mkpayload haotian-port/persist-var/loader/mkpayload.py --loader-version dsu-batt-ab-03 \
  --kernel kernel-packed --ramdisk ramdisk-combined.apfs --return-after 0 --output WORK/payload.bin

# 监控上机（掉线时 run_boot.py 会因 fastboot 逾时直接退出，留不下记录）
HAOTIAN_SERIAL=<adb 看到的序号> python3 haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py \
  --image Mu-haotian-dsu-batt-ab-03.img --payload WORK/payload.bin --loader-version dsu-batt-ab-03 \
  --fingerprint f61fa44841707782 --seconds 900 --out WORK/run1
```

掉线后先取 PMIC 复位纪录（`ANDROID-DRIVERS-20261217.md` 第 5 节），再按 `haotian-port/autoreboot-fix-20261215/ROOTCAUSE-20261217.md` 第 4 节的表判断。崩溃报告用 `read_dsu_apfs.py --fingerprint f61fa44841707782` 从 `/private/var/mobile/Library/Logs/CrashReporter/` 取 `.ips`（参数十六进制、4 KiB 对齐、每次最多 4 MiB，先 `oem dsu demand`，loader 刚启动没跑过内核）。

## 8. 已经走过、不要重走的死路

全部负面知识集中在 **`DEAD-ENDS.md`**：作废的结论、试过无效的路线、不要碰的假设。开工前读一遍；命中死路时停下来把证据交给用户，不要换个参数再试一次。

## 9. 回报格式

```
任务：<主题>
结果：<结论＋证据级别>
改了什么：<档案、提交>
用的档案：映像／内核／RAM 盘／载荷的 SHA256 前 8 码
下一步：<建议>
需要你做：<用户动作，没有就写无>
```