# audiomxd 崩溃根因：RPCTimeout（routediscoverer `.set DiscoveryMode` 30 s 无应答）＋ airplayd 启动崩溃环（2026-12-24）

## 目的

诊断轮 run1 已定铃声试听无声的方向（点击时刻零 PCM，缺口在「会话→功放」段，见 [ringer-diag-run1.md](ringer-diag-run1.md)），主要疑点为 audiomxd（每轮启动约 100 s 崩溃）。本轮取 DSU CrashReporter 崩溃报告定 audiomxd 崩溃原因，并核查同期 airplayd 崩溃环。

## 材料来源

- 提取：2026-12-24 23:56 CST（15:56 UTC），loader 会话内 `oem dsu demand` ＋ `dump_crashreports.py`（`--out`/`--match`）从 DSU `/private/var/mobile/Library/Logs/CrashReporter/` 取列表＋原件；`dsu_demand_command` 每 loader 会话只绑定一次，新提取须新启动 loader。
- 列表共 56 条：MessagesBlastDoorService 29、airplayd 19、ExcUserFault_MobileSafari 2、audiomxd 1、stacks+audiomxd 1、appstored/DiagnosticLogs/Retired/Assistant 各 1。
- 入库脱敏副本（`crash-reports/`，compact JSON，`incident_id`/`crashReporterKey`/`bootSessionUUID`/`incident` → `REDACTED`，保留 Apple 映像 UUID）：
  - `audiomxd-2026-12-24-025549.ips`，40627 B，SHA256 `3c73e0d4…`（原件同 SHA 记录于 `.tmp`）
  - `airplayd-2026-12-24-025518.ips`，10546 B，SHA256 `65a7971d…`
- 原件 SHA256（`.tmp/local-inputs/work/`，不入库）：stacks `442cfbfa…`、airplayd-025518 `24212a20…`、-025643 `f9d7a297…`、-073734 `2de95bd6…`。

## 时区核对（先决问题）

崩溃报告时间戳为 UTC；当日各轮日志时间戳亦为 UTC（run1 `manual-final.log` 15:37:58–15:40:19 与 timeline epoch `1798126678`＝15:37:58 UTC 吻合；目录 mtime 23:40 CST＝15:40 UTC 吻合）。故报告与日志可直接对齐，无偏移问题。

## audiomxd 崩溃机制（证据级别：实机日志／崩溃报告）

报告来自 **02:55 UTC 启动轮**（`b2-sb26-run1`，本机 10:54–10:56 CST；日志内 `audiomxd[70]` 02:54:14 与报告 pid 70、procLaunch 02:54:13.55 UTC 吻合）：

1. **死因字段**（`stacks+audiomxd-2026-12-24-025547.ips`，bug_type 288）：
   `audiomxd: RPCTimeout terminating 70 for 30 ((null)) with reason 'Server com.apple.coremedia.routediscoverer.xpc Opcode '.set' DiscoveryMode' stackshot taken`
2. **主动终止栈**（`audiomxd-2026-12-24-025549.ips`）：EXC_BREAKPOINT/SIGTRAP，触发线程 2 队列 `FigXPCServerCommonTimeoutQueue`：`FigUserCrashWithMessage` ← `__figXPC_CreateNewConnectionInfo_block_invoke`（CoreMedia XPC 超时看门狗）。**不是自陷**：audiomxd 是 `routediscoverer.xpc` 的服务宿主，`.set DiscoveryMode` 处理 30 s 未应答，被看门狗杀掉。
3. **阻塞点**（stackshot，pid 70）：
   - 线程 3853，队列 `com.apple.mediaexperience.DiscoveryManagerSerializationQueue`，`TH_WAIT`，`mach_msg receive`（port name `0x4bc3`），`lastRunTime` 30.1 s。
   - turnstile：`thread 3853: turnstile blocked on task pid 1, hops: 3, priority: 47 (com.apple.coremedia.endpointmanager.xpc (service throttled by launchd))`；portlabels 端口 3 同名标签；`timesDidThrottle: 6`。→ 线程 3853 在等 launchd 放行/启动 **`com.apple.coremedia.endpointmanager.xpc`，该服务被 launchd 限流**。
   - 两条 routediscoverer 客户端连接队列 `com.apple.coremedia.routediscoverer.xpc(29)-messages`（SpringBoard，frontmostPids [29]）与 `(337)-messages`（RemotePlayerService）都由线程 3853 处理（waitInfo：线程 3214/3855「queue processed by thread 3853」，turnstile 均 blocked on 3853）。stackshot 共 310 进程，含 pid 29（SpringBoard）、337（RemotePlayerService）。
4. **链条**：SpringBoard／RemotePlayerService 调 `.set DiscoveryMode` → audiomxd 线程 3853 处理时需 `endpointmanager.xpc` → 该服务被 launchd 限流、线程 3853 mach_msg 等待 >30 s → CoreMedia 看门狗 RPCTimeout 杀 audiomxd。

## run1（15:38–15:40 UTC）的同签名实况

run1 的 `audiomxd[69]` 于 15:40:17 UTC 终止、`[489]` 随即重启（启动约 110 s，同「~100 s 崩溃」模式）；但 CrashReporter 列表（已全枚举）**无该实例的 audiomxd `.ips`**（仅 02:55 UTC 两条）。run1 日志中有同失败签名的实时证据：

- 15:40:17.57 `SpringBoard[29] [XPCErrors] [S:5] Error received: Connection invalidated.`
- 15:40:17.80 `SpringBoard[29] -FigRouteDiscovererXPCRemote- signalled err=-17344` ×3（routediscoverer 客户端报错）
- 15:40:19.80 `SpringBoard [HCHearingAids] Media server died.`

→ run1 实例与 02:55 UTC 报告同签名（routediscoverer XPC 连接失效），但 run1 实例本身无 `.ips`，机制以 02:55 UTC 报告为准。

## airplayd 启动崩溃环（并发疑点）

- 已提取 16 份（`ringer-crashreports-airplayd/`，不入库）：02:55 UTC 启动轮 14 份（02:55:18–02:56:43）＋ 07:37 UTC 启动 2 份（07:37:34、07:37:39，pid 368/372）。列表另有 3 份未提取：04:28:48、06:49:29、07:19:00 UTC。07:37 UTC 启动对应 `c1-v57-run1`（目录 mtime 15:38 CST）。
- **全部同一启动崩溃栈**（队列 `com.apple.airplay.apendpointManager.notification`）：EXC_BAD_ACCESS `KERN_INVALID_ADDRESS at 0x18`（nil+0x18）：
  `APGetEndpointManager` → `APEndpointManagerCreate` → `manager_create` → `manager_Invalidate` → `manager_invalidateInternal` → `manager_startOrStopUGLRCServer` → `AirPlayReceiverServerGetDispatchQueue`（AirPlayReceiver/AirPlaySender 映像）。
- 每次启动后 **0.04–0.05 s** 崩溃，launchd 约每 5 s 重启一次；07:37 UTC 启动（数小时后、另一轮）仍崩 → **崩溃环跨启动持续，与当日各轮配置无关**（04:28/06:49/07:19 UTC 亦有零星报告）。
- 栈内含 `AirPlayStartEndpointManagerXPCServiceIfNeeded`：airplayd 启动时即尝试启动/连接 endpoint manager XPC 服务——机制上可能与 `endpointmanager.xpc` 被 launchd 限流相关。

## 时间相关性（仅时间相关，非因果证明）

- airplayd 首崩 02:55:17.47 UTC ≈ audiomxd 30 s 超时窗口起点（02:55:47.87 − 30 s ＝ 02:55:17.87），两者几乎同刻。
- 但 stackshot 310 进程中**无 airplayd（pid 334）**、无任何 airplay 命名进程或 AirPlay/AP 队列标签 → 无直接 XPC 关联证据。
- 候选解释（未定论）：airplayd 崩溃环（或 endpoint manager 服务本身崩溃）导致 launchd 限流 `endpointmanager.xpc`，进而 audiomxd 的 DiscoveryMode 处理阻塞 30 s 被杀。因果方向未证实。

## 结论（证据级别分级）

- audiomxd 崩溃机制（RPCTimeout ← `.set DiscoveryMode` 30 s 无应答 ← `endpointmanager.xpc` 被 launchd 限流）：**实机日志／崩溃报告**级（02:55 UTC 轮，证据链完整：reason 字段＋线程 3853 阻塞＋turnstile＋连接队列归属）。
- run1 试听无声与 audiomxd 挂起相关：run1 有同签名实况（FigRouteDiscovererXPCRemote err=-17344、Connection invalidated、Media server died），但该实例无 `.ips`，且用户点击（15:39:18–15:40:07）早于 [69] 终止（15:40:17）——点击时 [69] 尚存活但自 15:38:35 起零输出。**「点击时会话请求发给挂起的 audiomxd」仍是推断，非实证**。
- airplayd 崩溃环为**实机日志**级事实（19 份报告、跨启动持续）；其与 audiomxd 崩溃的因果**未定论**（仅时间相关）。
- 铃声试听无声本身：仍为**用户确认未通过**；根因候选＝会话→功放段缺口（run1 已证零 PCM）＋ audiomxd 不健康（本轮定机制）。

## 下一步（单变量）

1. 交互轮：audiomxd 重启后（启动约 100 s 后）点试听，验证健康 audiomxd 能否产生 PCM（区分「audiomxd 挂起致无声」与「会话路径本身坏」）。
2. 若需定 airplayd↔endpointmanager 因果：**已核对 stock launchd.plist（690 个 LaunchDaemon）：`com.apple.coremedia.endpointmanager.xpc` 的宿主就是 `com.apple.airplayd`**；`com.apple.coremedia.routediscoverer.xpc` 宿主是 `com.apple.audiomxd` 自己（另见 `ringer-diag-run1.md` 核对补记）。下一步做临时禁用 airplayd（launchd plist 移除）配置实验，观察 audiomxd 是否不再被 RPCTimeout——属配置实验，须先给用户方案。
3. 铃声侧长期修复方向待 1 的结果定：若健康 audiomxd 仍零 PCM，则缺口在更上层（Preferences→CoreAudio 会话建立）。

## 产物清单

| 档案 | 位置 | SHA256 前 8 码 |
|---|---|---|
| `audiomxd-2026-12-24-025549.ips`（脱敏） | `crash-reports/`（入库） | `3c73e0d4` |
| `airplayd-2026-12-24-025518.ips`（脱敏） | `crash-reports/`（入库） | `65a7971d` |
| `stacks+audiomxd-2026-12-24-025547.ips`（原件，863 KB） | `.tmp/local-inputs/work/ringer-crashreports/` | `442cfbfa` |
| airplayd 16 份原件＋listing | `.tmp/local-inputs/work/ringer-crashreports-airplayd/` | 见上 |