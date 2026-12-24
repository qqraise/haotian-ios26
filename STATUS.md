# 状态总览（2026-12-24 基线）

本文件只保留当前状态与差距盘点；逐轮排障历史在各主题目录的 `evidence/` 与旧档案仓库 `qqraise/haotian-ios26-port`。

## 一、任务状态

| 任务 | 现况 | 证据／备注 |
|---|---|---|
| B1 稳定性 | **已通过** | 连续 2 × 900 s 不掉线；loader `dsu-batt-ab-03`（直接 PSCI reboot，提交 `b097525`），镜像 `30ee1db2…`。2026-12-24 又用正式 `payload-audio-d27-final.bin`（`0f43c130`）再跑 1 × 900 s 通过：91 采样点全 `running`、`android_restored: true`、音频 PCM `sent 991 done 991`。见 [regression-900s.md](haotian-port/audio/evidence/20261224/regression-900s.md) |
| B2 音乐／相簿／电话／拖曳／绘图／截图 | **已通过** | 用户确认；560 按需服务＋sb26 D27AP 双地址回退 `8e13a2d6` |
| B3 喇叭 | **已通过（实机日志＋用户确认）** | TDM lane 1／GPIO124；`b3-inputpoll-run2` T 峰值 18397、B 峰值 17555，T→B→both、无保护停止；重播 `b3-tone-listen2` 后用户确认「可以了」。见 [input-poll.md](haotian-port/audio/evidence/20261224/input-poll.md) |
| 系统铃声路由 | **实机日志通过；用户实测设定页铃声试听无声（未通过）** | 23G90 系统盘为 `iPhone14,7`／`D27AP`，音频身份 shim 改为 `D27AP`／`AcousticID 8008`／`MG 0x557f4651`；`audio-d27-final-run1` 110 s：`route: 1 output`（Speaker）、`queue-start 0`、PCM `sent 957 done 957`、双功放待机——但该 PCM 来自 rc.jobs 自动 `sound_test`（系统音 1100，媒体上下文）。2026-12-24 用户实测：设定→声音与触感→铃声→试听，音量最大仍无声；铃声预览是 ringer 会话，与自动测试不同路径。诊断轮 run1（实机日志）：点击试听时刻**零 PCM 写入**→缺口在「会话→功放」段；疑点 audiomxd 崩溃机制已定（崩溃报告）：RPCTimeout——`.set DiscoveryMode` 处理 30 s 无应答，阻塞于被 launchd 限流的 `endpointmanager.xpc`；并发 airplayd 启动崩溃环（跨启动持续）。见 [d27-identity-route.md](haotian-port/audio/evidence/20261224/d27-identity-route.md)、[ringer-diag-run1.md](haotian-port/audio/evidence/20261224/ringer-diag-run1.md)、[audiomxd-rpctimeout-rootcause.md](haotian-port/audio/evidence/20261224/audiomxd-rpctimeout-rootcause.md) 与 [audio/STATUS.md](haotian-port/audio/STATUS.md) |
| B4 Wi-Fi | **已通过（实机日志＋用户确认）** | 完整 UniXNU Ath12kWifi 栈；用户在设定页连上 WPA2-PSK 后确认 Safari 可开网页；22,112 封包送出／41,338 收到（约 52.6 MB）、dropped 0、无 panic、Android `_a` 恢复。仅验证 WPA2-PSK（CCMP）。见 [device-run-b4-pass.md](haotian-port/unixnu-wifi/evidence/20261224/device-run-b4-pass.md) |
| B5 蓝牙 | **已通过（实机日志）** | `bluetooth_a` 为 `brh*`（WCN7861 Peach v2）；PERI 全流程→`tmel_peach_20.elf`→ACTIVATE BT→HCI reset→LE scan，`bt: done: … 29 LE devices in 10 s`、`android_restored: true`。iOS `bluetoothd`（`bt=4`）用户态未做。见 [b5-device-run.md](haotian-port/bluetooth/evidence/20261224/b5-device-run.md) |
| C1 身份 `v57` | **实机日志通过（180 s）** | `identity v57`／`V57AP`／`Darwin 25.6.0 iPhone18,3`、`Misconfigured` 0 次、B3 测试音正常；UI 目视截图可补。见 [c1-v57-run2.md](haotian-port/persist-var/evidence/20261224/c1-v57-run2.md) |
| C2 感测器 | **实机日志通过（60 s）** | 本机 508 档设定／校准树经 `build_ramdisk.py --sensors-dir` 打入 RAM 盘；SUID `registry`/`accel`/`ambient_light`/`proximity` 均 `count=1`，收到 accel／ALS／proximity 事件，`input26` dispatch；`android_restored: true`。残留 `apps_std` ext 33（ftrunc/frename）ENOSYS 非阻塞。见 [c2-sensor-success.md](haotian-port/sensors/evidence/20261224/c2-sensor-success.md) |
| 触控拖曳／绘图／截图 | **已确认**（B2 内） | 回归时再开 `haotian_input_trace=1` |
| 振动／相机／行动网路／影片硬解 | **未做** | 各为独立移植工作，开工前先写方案 |

## 二、关键验证产物（SHA256 前 8 码）

全部在本机工作目录（`.tmp/`，gitignored），**不进仓库**：

| 产物 | SHA256 | 用途 |
|---|---|---|
| loader `Mu-haotian-dsu-batt-ab-03.img` | `30ee1db2` | 当前正式加载器（直接 PSCI reboot） |
| DSU 系统盘指纹 | `f61fa44841707782` | 只适用这台手机；监控脚本必须 `--fingerprint` 传入 |
| packed kernel（本地 CI，B3/B5/C1/C2） | `a7ffe6e4`（源 `7041f81b`） | 需在本地工作树补 `mc_ce_arm64.c` 的 `v0..v4` clobber，否则 `minicrypto: sha384 self-test failed` panic |
| packed kernel `kernel-packed-unixnu33`（B4） | `95da499c` | 完整 UniXNU 栈最终核心，只留 `.tmp` |
| `ramdisk-services-sb26.apfs` | `bccf8b32` | B2/B3/C1（560 服务＋sb26 修复 dylib） |
| `ramdisk-wifi-sb26.apfs` | `f30ea68c` | B4（＋PEACH 固件 17 项） |
| `ramdisk-wifi-peri.apfs` | `682aab77` | B5（＋`brh*`/`tmel_peach_20.elf` 等 21 固件档） |
| `ramdisk-sensors-fw3.apfs` | `5dc5d059` | C2（508 sensor＋21 firmware＋14 persist 种子；本机专有不提交） |
| `payload-b1.bin` 系列 | — | B1（`--return-after 0`） |
| `payload-b3-inputpoll-fixed.bin` | `6f357758` | B3 诊断轮 |
| `payload-b4-unixnu-user2.bin` | `131f94ee` | B4 最终通过轮 |
| `payload-b5-final.bin` | `6dd1620f` | B5 最终轮 |
| `payload-c1-v57.bin` | `2f034c88` | C1 |
| `payload-c2-sensors3.bin` | `10193f0b` | C2 |
| `payload-audio-d27-final.bin`／`ramdisk-audio-d27.apfs` | `0f43c130`／`bbaa09e3` | 系统铃声路由正式产物 |
| `bootstrap.apfs` | `4bf011b5` | payload 构建输入 |
| CS35L43 固件 5 个 | 见 `audio/pack_kernel.py` | 手机 `odm` 分区 `/firmware` |
| `crus_calr.bin`（本机型校准） | `c800d365` | 本机专有不提交 |
| 感测器设定／校准树 | 508 档，本机专有不提交 | Android `_a` 唯读取出 |
| PEACH Wi-Fi／蓝牙固件 | 取出时记录 | 手机 `modem_a`（当前 `_a` 槽）、`bluetooth_a` |

完整清单与来源见 AGENTS.md 第 5 节。

## 三、差距盘点（对照最成熟移植专案 annibale v0.2.8）

> 参照对象：`iola1999/hackios-redmi-k90-annibale`（K90／SM8750，可日常使用：双系统＋真分区固化、Metal 硬体加速、相机、Wi-Fi、影片硬解、TrollStore 全通）。本仓库已追平其「能用」底线（桌面＋音讯＋Wi-Fi＋蓝牙扫描＋感测器），距「可日常用」尚有：

### 功能缺口（未做）

| # | 缺口 | 说明 |
|---|---|---|
| 1 | 固化与双系统开机选单 | 只有 `fastboot boot` RAM 路线＋DSU 过渡；`/private/var` 已持久化但 NVRAM 不落盘。**分区操作不可逆，需用户明确同意＋完整备份后才能动** |
| 2 | 相机 | 需从 haotian 自己的 `vendor`/`odm` 提取模组 ID、tuning、VCM 参数（15 Pro 多潜望长焦，不可照抄） |
| 3 | 影片硬解 | Adreno 830／VPU 路线 |
| 4 | 行动网路（基带） | 需 glink/RIL 用户态，独立工作量 |
| 5 | 振动（CS40L26A） | `haotian-hakios` 已有寄存器位址与 130 Hz 实证（[REVIEW §5](haotian-port/REVIEW-haotian-hakios-20261224.md)），可借设计、重写到 annibale API |
| 6 | 蓝牙用户态 | 只到内核 LE scan（`bt=3`）；iOS `bluetoothd`（`bt=4`）未做，配对耳机／手把尚不可用 |
| 7 | TrollStore／App 安装生态 | 日常使用需要它装 App |

### 已通过项目的收尾确认

- **Wi-Fi**：只验证 WPA2-PSK（CCMP）；WPA3/SAE、TKIP group key 未实作；断线重连、休眠唤醒等长期稳定性未验证。
- **音讯**：系统铃声路由实机日志级，但 2026-12-24 用户实测设定页铃声试听无声（音量最大）；诊断轮 run1 已定方向——点击时刻零 PCM，缺口在「会话→功放」段；崩溃报告定因：audiomxd 被 RPCTimeout 杀（`.set DiscoveryMode` 30 s 无应答，阻塞于被 launchd 限流的 `endpointmanager.xpc`），并发 airplayd 启动崩溃环（跨启动持续）。见 [ringer-diag-run1.md](haotian-port/audio/evidence/20261224/ringer-diag-run1.md)、[audiomxd-rpctimeout-rootcause.md](haotian-port/audio/evidence/20261224/audiomxd-rpctimeout-rootcause.md)；通话上行（mic）未验证。
- **C1 身份 v57**：日志级通过；设定页／状态列目视截图未补。
- **C2 感测器**：UI 自动旋转、环境光调亮度的实际外观未人工确认；`apps_std` ext 33 ENOSYS 残留可补。
- **Metal/GPU**：需做一次明确验收（帧率／合成路径），确认是否达到 annibale 的 Metal 硬体加速（freedreno 路线）同等程度。

### 工程流程差距（`upstream-flows.md` 结论仍适用）

1. **loader 执行期日志**：dada 的 loader 在内核运行期间持续服务 USB（每 4 s 抓 1 MB ring）；我们旧 loader `result` 阻塞，wedge 即丢日志——迭代速度最大瓶颈。
2. **差异上传**：dada `oem dsu patch` 每次只传变化的 1 MB 片；我们每次重打整 payload。
3. **构建产物固化**：B4 最终核心 `95da499c…` 只留 `.tmp`、换机器即丢；应把构建流程（含 `mc_ce_arm64.c` clobber 修补）正式化进 CI，让验证过的核心可复现。
4. **测试覆盖**：`minicrypto` clobber 这类「本地编译才炸」的问题，应有能拦住的 CI 检查。

### 建议顺序

1. 先补确认类尾巴（铃声听感、C1 截图、感测器外观、Metal 加速验收）——成本最低。
2. 再做蓝牙用户态（`bt=4`）与 Wi-Fi WPA3——延续现有栈。
3. 相机／硬解／振动各立独立方案（开工前写方案给用户选）。
4. 固化分区＋双系统选单留到最后，且必须先取得用户对 `/data` 缩容的明确同意与备份。

## 四、待实机验证的优化

- **开发版后台 ktrace 门控（`ktrace-bg`）**：参考 `Chiron525/ios-27.2-on-xiaomi15ultra`（Boot 444 / Wave 85）的 `native-ktrace-bg-policy` 与 direct-config 补丁，在 `xnu-12377.121.6/bsd/kern/kern_ktrace.c` 默认拒绝 `tailspind` 后台 ktrace（约 100 MiB kdebug 缓冲＋10 ms 全系统 kperf 采样），仅 `ktrace-bg=1` 恢复；前台 ktrace／Instruments／sample／spindump 不受影响。主机测试通过，**尚未编译、未上机**。见 [README](haotian-port/ktrace-bg/README.md) 与 [证据](haotian-port/ktrace-bg/evidence/20261224/host-test.md)。