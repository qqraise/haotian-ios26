# 铃声试听诊断轮 run1：点击时刻零 PCM（2026-12-24）

## 目的

用户实测「设定→声音与触感→铃声→试听」无声。二分法：点击时刻无 PCM → 会话/路由缺口；有 PCM 无声 → 铃声侧衰减/会话音量。本轮上机采日志定方向。

## 用的产物（本机，SHA256 前 8 码已核）

| 输入 | SHA256 |
|---|---|
| loader 映像 `Mu-haotian-dsu-batt-ab-03.img` | `30ee1db2` |
| 载荷 `payload-audio-d27-final.bin` | `0f43c130` |
| RAM 盘 `ramdisk-audio-d27.apfs` | `bbaa09e3` |

监控：`boot_autolock_monitor.py --fingerprint f61fa44841707782 --seconds 900 --out …/audio-ringer-diag-run1`。用户操作完成后提前收尾：`kill` 监控 → `fastboot get_staged` 抓环形缓冲全量日志（`manual-final.log`，15:38:27–15:40:19 UTC）→ `oem stop` → 重启回 Android（`d9d6087f` 在线）。

## 用户交互（日志实测）

- `Preferences[362]` 于 15:39:19 启动，sb26 dylib 正常加载（`sb26: loaded in Preferences`）。
- 触摸事件 15:39:18–15:40:07（解锁、进设定、点试听、拨音量滑块、按音量键）。
- 音量全程 `1.000`（`0.0 dB under the loudest`）；按音量下键两次音量读数不变（读数疑似不反映 ringer 音量，未深究）。

## 关键发现

1. **点击试听期间零 PCM 写入**：最后一条 PCM 是 rc.jobs 自动 `sound_test`（15:39:20 结束，峰值 26%）。用户 15:39:18 起的每次点击后 `/dev/annibale-audio` 无任何 `PCM periods`／`written` 行。→ **二分法定论：缺口在「会话→功放」段，铃声预览会话根本没到达功放。**
2. `sound_test` 是独立二进制（`/annibale/bin/sound_test`），直接写 `/dev/annibale-audio`，**不经过 audiomxd 会话路径**。它可听不能证明会话路径可用。
3. **audiomxd[69] 自 15:38:35 起零输出，约 100 s 后崩溃**：`wifid` 15:40:17 报 `Client audiomxd terminated`，`osanalyticshelper` 随即解析崩溃报告（KCDATA 风暴），audiomxd 以 `[489]` 重启且启动日志正常。与 `audio-d27-user-run1` 的 `[66]→[426]`（熄屏时段崩溃）同一模式：**audiomxd 每次启动约 100 s 后崩溃，可复现**。
4. 点击窗口内无 CoreAudio／AudioToolbox 报错、无 mediaserverd 日志——Preferences 侧看不到任何失败输出。（补记：此句仅指内核环形日志；审计 CrashReporter 的 stackshot 后确认 audiomxd 存在 30 s RPCTimeout，见下方「崩溃报告与守护进程归属核对」一节。）

## 结论（证据级别：实机日志）

- 铃声试听无声的直接原因锁定为：预览会话未产生任何 PCM（会话→功放段缺口）。
- 主要疑点：audiomxd 不健康（静默＋周期性崩溃）。若 Preferences 的会话请求发给已挂起的 audiomxd，会静默无输出。
- 未定论：audiomxd 崩溃原因（需取 `.ips` 崩溃报告）；audiomxd 重启后（`[489]`）点试听是否有 PCM——用户操作在重启前结束，本轮无数据。

## 后续（2026-12-24 深夜更新）

1. ~~取 audiomxd 崩溃报告~~ **已完成**：报告定为 RPCTimeout（`.set DiscoveryMode` 30 s 无应答，阻塞于被 launchd 限流的 `endpointmanager.xpc`），另有 airplayd 启动崩溃环并发；详见 [audiomxd-rpctimeout-rootcause.md](audiomxd-rpctimeout-rootcause.md)。注意：run1 的 `[69]` 实例本身无 `.ips`，机制证据来自 02:55 UTC 轮（`b2-sb26-run1`）；run1 日志有同签名实况（`FigRouteDiscovererXPCRemote err=-17344`、`Connection invalidated`、`Media server died`）。
2. 交互轮（待做）：用户在 audiomxd 重启后（启动约 100 s 后）再点试听，验证健康 audiomxd 能否产生 PCM——区分「audiomxd 挂起致无声」与「会话路径本身坏」。

## 核对补记：MachService 归属、RPCTimeout 归属与 run1 无 `.ips`（2026-12-25 00:15）

- **stock launchd.plist（690 个 LaunchDaemon）实测**：
  - `com.apple.coremedia.routediscoverer.xpc` 是 `com.apple.audiomxd` **自己**注册的 MachService，不是独立宿主。run1 的 `-FigRouteDiscovererXPCRemote- signalled err=-17344` ×3（15:40:17.799）是 SpringBoard 侧在 audiomxd 终止/重启瞬间的连接断开结果，不是原因。
  - `com.apple.coremedia.endpointmanager.xpc` 的宿主是 `com.apple.airplayd`（`/usr/libexec/airplayd`）。
  - stock 中**没有** `mediaserverd` / `coreaudiod` 定义；bootdiag 605 个进程中 `mediaplaybackd[253]`、`mediaparserd[254]`、`mediaremoted[30]`、`audioanalyticsd[89]`、`audioaccessoryd[204]`、`AudioConverterService` 均在运行。mediaserverd 未运行属 iOS 26 正常结构，不是漏拉守护进程。
- **30 s RPCTimeout 已证实（但属 02:55 UTC 的 b2-sb26 轮，非 run1）**：`stacks+audiomxd-2026-12-24-025547.ips`（bug_type 288，SHA256 `442cfbfa…`）`reason` = `audiomxd: RPCTimeout terminating 70 for 30 ... 'Server com.apple.coremedia.routediscoverer.xpc Opcode '.set' DiscoveryMode'`；`audiomxd-2026-12-24-025549.ips`（SHA256 `998fb3be…`）`EXC_BREAKPOINT/SIGTRAP`，队列 `FigXPCServerCommonTimeoutQueue`：`FigUserCrashWithMessage ← __figXPC_CreateNewConnectionInfo_block_invoke`（CoreMedia 看门狗主动杀）。该轮身份为旧配置 `D84AP / AID 8023`，run1 为 `D27AP / AID 8008`。
- **run1（15:40:17 UTC）无 audiomxd `.ips` 落盘（三次 loader 读取确认）**：CrashReporter 顶层 52 个 `.ips` 最新停在 07:37 UTC；`Retired`、`DiagnosticLogs`、`Assistant` 为空；`/logs/CrashReporter` 只有 `Panics`/`Baseband`。run1 与 02:55 报告为强模式匹配（启动 ~100 s 后死亡＋同签名 XPC 断开），不能写成 run1 实例实证。
- **run1 时间线精确化**：`audiomxd[69]` 15:38:34.936 启动，15:40:17.571 终止（存活 102.6 s）；30 s 超时反推 `.set DiscoveryMode` 挂起起点约 **15:39:47.5**，落在 touch 间隙（touch 15:39:18–15:39:40、15:39:55–15:40:07）内，**不是点击瞬间**。b2-sb26 轮挂起起点 02:55:17.87 也处于交互中。→ 后台 DiscoveryMode 请求挂起，与点击无直接因果。
- **airplayd 崩溃环**：20 余份 `.ips` 同为 `EXC_BAD_ACCESS / KERN_INVALID_ADDRESS at 0x18`，栈 `AirPlayReceiverServerGetDispatchQueue ← manager_startOrStopUGLRCServer ← manager_invalidateInternal ← manager_create`；run1 日志内 pid 478→481→483→485→487→488→492→495（8 次重启）。它与 audiomxd RPCTimeout 的因果仍为候选（endpointmanager.xpc 宿主=airplayd、被 launchd 限流），未定论。
- **单变量对照（进行中）**：`audio-ringer-noclick-run1`——同载荷启动后不触碰手机等 150 s，看 audiomxd 是否仍在 ~100 s 被杀（区分启动期后台触发 vs 交互触发）。
