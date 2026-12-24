# 上机验收判据与 P0.4 确认尾巴（2026-12-24）

本文件先写判据再上机。格式借 `haotian/dada-network` 的 `scripts/device-test/README.txt`
分档法（同一配置、分模式勾选、默认采集 180 s、异常发热立即停），但判据按本仓库四级证据
（`主机测试` → `已编译` → `实机日志` → `用户确认`）填写，不借对方结论。

## 0. 每轮记录头（模板）

```text
任务：<P0.4 铃声听感 / C1 截图 / C2 外观 / Metal 验收>
本轮唯一变因：<只写一项；不改其它配置>
产物 SHA256 前 8 码：loader / boot image / kernel / ramdisk / payload / DSU fingerprint
判据（先写）：通过 = <日志行 + 外观/听感>；失败 = <反例>
安全：只用 fastboot boot；不 flash/erase/set_active；异常发热/爆音/异响立即 `oem stop`；
      首次出声用户音量最低并在场；不提交 Apple 档案、本机校准、序号/MAC/token
日志脱敏：去掉序号、MAC、SSID、密码、本机 IP 后再入库
证据：haotian-port/<主题>/evidence/<日期>/<本轮>.md + 必要截图/日志片段
```

每轮只改一个变量；同一判据失败两次且无新证据就停下，把日志和两个候选原因交给用户。
分档（沿用对方「同一底座、分模式」）：

| 档 | 本仓库对应检查 | 说明 |
|---|---|---|
| A-桌面/声 | P0.4 铃声听感、Metal 验收 | 关闭无关负载；确认 UI、出声明亮与合成都在这份配置 |
| B-外观 | P0.4 C1 目视截图、C2 感测器外观 | 以用户目视/手感确认补齐日志级缺口 |
| C-无线 | P2a 5 GHz、P2b WPA3、P1 蓝牙 `bt=4` | 各自独立方案后再执行 |
| D-长期 | 断线重连、休眠唤醒、900 s 回归 | 先看 `/private/var` 余量（`autoreboot-fix-20261215/ROOTCAUSE-20261217.md` §5） |

## 1. 系统铃声听感（`STATUS.md` 待确认项）

- **现有证据级别**：`实机日志` 通过，但 **2026-12-24 用户实测反馈：未通过**——设定→声音与触感→
  铃声→点铃声试听，音量最大仍**无声音**。自动 `sound_test`（`sent 957 done 957`）是 rc.jobs
  的媒体上下文（系统音 1100），**不覆盖**设定页手动铃声预览（ringer 会话）；日志级通过不能推断
  手动预览可听。详见 `haotian-port/audio/STATUS.md`。
- **输入**：loader `30ee1db2`、`ramdisk-audio-d27.apfs` `bbaa09e3`、
  `payload-audio-d27-final.bin` `0f43c130`、DSU 指纹 `f61fa44841707782`。
- **下一轮判据（单变因诊断，先判方向再改代码）**：
  1. 用同配置启动并让用户在设定页手动点铃声预览；采 `sound_test` / `haudio` / HAL 日志；
  2. 先判「点击时刻有无 PCM 流入」：
     - 无 PCM → 查会话/路由（ringer 会话是否被路由到 Speaker、`queue-start`/error、是否等输出上下文）；
     - 有 PCM 无声 → 查铃声侧衰减/会话音量/功放保护状态（不绕过保护、不调高增益）。
  3. 安全仍要求用户在场、异常爆音/异响/发热立即 `oem stop`。
- **通过判据（修复后复测）**：用户确认设定页每个预览都能从机身扬声器清楚听到、无爆音/破音/单边；
  日志见对应 ringer 会话 `route: 1 output` Speaker、`queue-start 0`、PCM `sent == done`、
  `completion_error 0`，且无保护停止；证据放 `audio/evidence/<日期>/ringtone-preview.md`。
- **结论级别目标**：`用户确认`。通过后才把 `STATUS.md`「系统铃声路由」与
  `DRIVERS-20261217.md` 对应行改为「用户确认」；修复前保持未通过。

## 2. C1 身份 v57 目视截图

- **现有证据级别**：`实机日志`（`c1-v57-run2` 180 s：`identity v57`、`V57AP`、`iPhone18,3`、
  `Misconfigured` 0 次；UI 目视未补）。
- **输入**：`payload-c1-v57.bin` `2f034c88`、`ramdisk-services-sb26.apfs` `bccf8b32`、
  kernel `a7ffe6e4`、loader `30ee1db2`、指纹 `f61fa44841707782`。
- **操作**：
  1. 启动 `payload-c1-v57.bin`（`boot_autolock_monitor.py --seconds 180 --initial-delay 30 --step 10 --keep-every 30`，可另加 `--stay` 留出目视时间；结束仍按脚本 `oem stop`）；
  2. 用户在 设置 → 通用 → 关于本机 停留，确认机型/名称显示；回到桌面看状态列/图标资源；
  3. 采集截图：`fastboot -s xnuloader oem screenshot` 后 `fastboot -s xnuloader get_staged <file.raw>`；
     按 `getvar screen` 返回的宽高/stride 解码为 PNG；同时取 `oem log`→`get_staged <file.log>`；
  4. 截图与日志片段放 `persist-var/evidence/<日期>/`，注明 SHA256 前 8 码。
- **通过判据**：截图可见 iPhone 14/对应机型设定的正常状态列与图标（无「Misconfigured」弹窗、
  无错误状态列内容），关于本机显示与 `v57` 身份一致；日志无 `Misconfigured`、无 Corpse/panic。
- **结论级别目标**：`实机日志`＋用户目视（截图）；补完后在 `STATUS.md` C1 行注明截图证据文件名。

## 3. C2 感测器外观（自动旋转 / 环境光亮度）

- **现有证据级别**：`实机日志`（`c2-sensor-run3` 60 s：SUID `accel`/`ambient_light`/`proximity`
  `count=1`，`input26` dispatch；UI 外观未人工确认）。
- **输入**：`ramdisk-sensors-fw3.apfs` `5dc5d059`、`payload-c2-sensors3.bin` `10193f0b`、
  kernel `a7ffe6e4`、loader `30ee1db2`、指纹 `f61fa44841707782`。
- **操作**：
  1. 启动 `payload-c2-sensors3.bin`（60 s 或按需延长留出操作时间）；
  2. 设置 → 显示与亮度：开启「自动亮度」，分别用手遮住听筒附近接近/光线感测器、再移开，
     观察屏幕亮度变化；在照片/备忘录或 Safari 中旋转手机，观察横竖屏切换；
  3. 日志核对已出现 `accel #`、`ambient_light`、`proximity` 与 `input26: dispatched` 行。
- **通过判据**：用户确认自动旋转实际生效、遮挡/移开感测器时自动亮度有可见变化；
  日志仍有 accel/ALS/proximity 事件与 dispatch，无 `sensors-ssc` 报错阻塞。
- **结论级别目标**：`用户确认`（外观）；通过后更新 `STATUS.md` C2 行与证据。

## 4. Metal 加速验收

- **前置**：P0.1 主机测试通过（`python3 haotian-port/build-preflight/test_gpu_inputs.py`，
  确认当前 RAM 盘/载荷的 `gen80000_zap.mbn` 与 arm64e `libannibaleair.dylib` 在位、架构正确）。
  这样可先排除「构建缺件」这一候选原因。
- **输入**：当前正式 `ramdisk-audio-d27.apfs` `bbaa09e3`＋`payload-audio-d27-final.bin` `0f43c130`
  （或 P0.1 重新验证过的同配置产物），loader `30ee1db2`，指纹 `f61fa44841707782`。
- **操作**：
  1. 启动后由用户连续做：桌面左右滑动、打开/关闭 App（设置、相册、音乐）、滚动列表 30 秒；
  2. 同时保留 `monitor` 日志并在结束取 `final.log`；另可 `oem screenshot` 取一张桌面/App 截图；
  3. 记录体感：是否明显卡顿、掉帧、转场黑屏；与 annibale（freedreno/Mesa 硬体加速）的
     已知水平对比，不照抄对方结论。
- **通过判据（全部满足才写 Metal 验收通过）**：
  - 日志出现 `adreno8: zap: PAS 13 authentication succeeded`、`AnnibaleGPU registered with A830 BOs and standard HWSCHED submission`；
  - 日志出现 `the compiler library Adreno (TM) 830` 与 `the compiler library is loaded in this process, and has rwa_texture_from_surface`；
  - `AnnibaleGPU: submission …` 计数增长（非零且随交互增加），无 `no AnnibaleGPU service`、`no compiler library`、无 GPU/CP 故障；
  - 用户确认滑动/转场流畅、无长时间卡顿或黑屏；截图内容与交互一致。
- **失败时**：先回查 P0.1 输出确认不是缺件；仍失败则按 `PLAN.md` §3.7 停下交日志与两个候选原因，
  不盲目改 GPU 参数。
- **当前状态**：判据与前置已写好；**待实机轮次与用户确认**。

---

以上四项中：铃声听感已有 2026-12-24 用户反馈**未通过**（手动铃声预览无声），先按 §1 做单变因诊断轮；
C1 截图、C2 外观、Metal 验收因当前没有连接手机且需用户在场，保持「**待用户实机确认**」；
未获通过前不得把 `STATUS.md` 对应项写成「用户确认」或「已修好」。
