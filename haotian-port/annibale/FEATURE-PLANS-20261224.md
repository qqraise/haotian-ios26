# 功能独立方案（阶段 1 起，2026-12-24）

依据 `GAP-MATRIX-20261224.md` 与 `STATUS.md`。每项都先只读盘点／方案，再主机测试与单变因实机；
严格遵守 `AGENTS.md` 与 `haotian-port/ANDROID-DRIVERS-20261217.md`：
只用 `fastboot boot`，保留 `battery_readonly=1`，不开启 `touchscreen=`／`sensors_hw_i2c=`／`sensors_probe=`／`sensors_scan=`／`modem=`，
不改分区、不用 `oem dsu patch`／`varzero`／`varpatch`，不绕功放保护，不把 K90 值或固件当 haotian 依据。

通用上机模板（以最新 `STATUS.md` 的正式 loader／内核／RAM 盘为准，替换 `<...>`）：

```sh
# 主机测试先行
export PATH=/opt/homebrew/bin:$PATH
python3 haotian-port/unixnu-wifi/test_apply_minicrypto.py
# 监控上机（必须显式指纹；用户在场；任何异响／发热立即 oem stop）
HAOTIAN_SERIAL=<adb 序号> python3 haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py \
  --image Mu-haotian-dsu-batt-ab-03.img --payload <payload.bin> --loader-version dsu-batt-ab-03 \
  --fingerprint f61fa44841707782 --seconds <时长> --out <WORK/runN>
```

每轮只改一个变因，记录全部输入 SHA256；结论只用四级证据。失败两次且无新证据就停下交日志与候选原因。

## 阶段 1：确认类尾巴（成本最低，先做）

### 1.1 系统铃声人工听感与「设定页试听无声」诊断

- 现状：`d27-identity-route.md` 记录 `route: 1 output`、`queue-start 0`、PCM `sent 957 done 957`，但用户最终听感未签收；
  并行会话报告设定页铃声试听无声，而自动 `sound_test` 媒体上下文路径有声。
- 步骤：
  1. 不先改音频身份或路由；先在用户在场、音量调至最低情况下复测铃声（锁屏通知／电话／设定页试听分别记录）。
  2. 记录日志中 `ringer`／`media` 会话、`route:`、PCM `sent/done`、功放待机／启动与保护状态；确认是会话创建、路由还是输出通道问题。
  3. 找到第一处异常后，一次只改一个参数或路径；有爆音／异响／发热立即 `oem stop`。
- 完成标准：`用户确认` 听到正常铃声，且不破坏 B2／B3 已确认路径。
- 不要做：调高增益、绕过功放保护、把 K90 音频寄存器或 `haotian-hakios` 补丁直接套入。

### 1.2 C1 身份 v57 目视截图

- 现状：`identity v57`／`V57AP`／`Darwin 25.6.0 iPhone18,3` 实机日志通过（180 s），`Misconfigured` 0 次；缺设定页／状态列目视截图。
- 步骤：载入既有 `payload-c1-v57.bin` 同一基线，停留 60 s，用 loader `oem screenshot` 或 `haotian_input_trace` 路径取图归档（脱敏），确认「关于本机」显示与状态列正常。
- 完成标准：`实机日志`＋截图证据；无需改代码。

### 1.3 C2 感测器外观确认

- 现状：accel／ALS／proximity 事件与 `input26` dispatch 实机日志通过；UI 自动旋转、亮度自动调节、遮挡息屏未人工确认。
- 步骤：同一 `payload-c2-sensors3.bin`／RAM 盘基线，分别转动屏幕、遮挡顶部、变化光照；记录 `count=1` 事件与显示行为；必要时先做只读事件日志，不改采样率或新增 `sensors_*=`。
- 完成标准：`用户确认`；残留 `apps_std` ext 33 ENOSYS 单列，不在本轮修。

### 1.4 Metal／GPU 加速验收

- 现状：显示 120 Hz 与触摸交互已确认；GPU 加速缺一次正式场景验收（帧率、合成路径与软件对照）。并行会话的 GPU preflight 改动待其进入主干后使用。
- 步骤：
  1. 固化场景（桌面翻页、控制中心下拉、照片／相簿滚动、Safari 或地图），写清采样窗口与通过阈值；
  2. 同载荷记录帧间隔与 GPU pass 时间；如需与回退路径对照，只改一个 boot-arg 变因；
  3. 结果归档到 `haotian-port/annibale/evidence/` 或对应显示目录，并更新矩阵。
- 完成标准：`实机日志`＋用户确认流畅度；不借用 annibale K90 的 GPU 档位表／DPU 参数。

## 阶段 2：延续现有栈的功能

### 2.1 蓝牙用户态（`bt=4`）

- 现状：内核 WCN7861 PERI 全流程＋LE scan 已实机日志通过；iOS `bluetoothd`（`bt=4`）未做，RAM 盘无 `BLUETOOTH=1` 用户态部件。annibale 的 `package.py`／`bluetooth-design` 可作为工程样板，但其配对／重连／A2DP 仍在迭代，HFP／SCO、LE Audio 未完成，不能假定有现成答案。
- 前置输入：haotian 自己的 `bluetoothd`／`bluetool` 等用户态部件来源与签名方式；本机 `bluetooth_a` 的 `brh*`／`tmel_peach_20.elf` 固件 SHA256（当前已有）；现有 `bt=3` 基线日志。
- 步骤：
  1. 主机侧盘点 annibale 用户态打包流程（`BLUETOOTH=1`、plist、权限），写 haotian 适配方案；不提交其二进制或 Apple 档案；
  2. 先让 `bt=4` 启动 `bluetoothd` 并连上内核 HCI（单变因），实机日志确认 HCI reset／LE scan 后的用户态会话；
  3. 再验证设置页蓝牙开关、扫描列表、配对经典蓝牙设备与重连；音频路由（A2DP）单独一轮；HFP／SCO 与 LE Audio 另立范围；
  4. 与 Wi-Fi 共存回归（共用电源轨，参考 `REVIEW-haotian-hakios` §2 的 BT_EN／睡眠时钟与安全边界；不改已工作参数）。
- 主机测试：打包脚本的 plist／权限／路径检查；HCI 模拟测试保持通过。
- 完成标准：`实机日志`（`bluetoothd` 就绪／HCI 事件）→`用户确认`（设置页可见、配对成功）。失败两次停下交日志。

### 2.2 Wi-Fi WPA3/SAE、5 GHz 与长稳

- 现状：B4 完整 UniXNU Ath12kWifi 栈，WPA2-PSK（CCMP）在设定连网＋Safari 开网页由用户确认；仅单次短时验证。
- 前置输入：核对 pinned `Ath12kWifi` 的 `cfg80211`／`mac80211`／`wpa_supplicant` 是否已含 SAE；`unixnu_wifi_sta.c` 当前仅 open／WPA2 auth+assoc。不重新引入旧 `wifi/lx`。
- 步骤：
  1. 主机盘点 cfg80211 命令与 `unixnu_wifi_sta.c` 支持的 AKM／加密；为 SAE 或更完整 supplicant 控制通道写方案与主机模拟测试；
  2. 上机仍先用 WPA2 基线回归（扫描、连接、网页、`oem stop` 回 Android）；
  3. 单变因切 5 GHz AP／WPA3-SAE（用户提供本地 AP，SSID／密码不入仓库），记录 auth／assoc／4-way handshake／DHCP；
  4. 长稳：连接后 300 s、息屏／唤醒、断线重连与开关 Wi-Fi；记录封包／丢包／重连计数。
- 完成标准：每一变因分别取得 `实机日志`；WPA3 与 5 GHz 各由 `用户确认` 能上网；长稳无 panic／无 `android_restored: false`。

### 2.3 振动：CS40L26A 独立方案

- 现状：haotian 无振动；`haptics/apply_kernel.py` 仅在 `fb_haotian=1` 时不碰 K90 PMIH 升压，无 CS40L26A 驱动。
- 可借依据：`haotian-port/REVIEW-haotian-hakios-20261224.md` §5 的 `haotian-hakios` 寄存器与流程实证（I2C `0x43`、PM8550 GPIO1 `SPMI 0x188`、`0x13020` mailbox、130 Hz／200 ms ROM buzz、结束前 20 ms 软关断）。**只借设计，重写到我们的驱动框架**。
- 步骤：
  1. 只读盘点：确认 I2C 总线／GPIO（`gpio64/65`）、IRQ（`gpio197`）、PM8550 GPIO1 owner／slave／type；核对本机 `vendor` 中 CS40L26A 固件／波形文件是否存在及 SHA256；不提交厂商文件；
  2. 设计独立 haptics 内核驱动与启动参数（如 `haptics_cs40l26=1` 分分级只读／短振），写 SPMI 前强制检查 owner／type、结束 restore 原 GPIO1／供电；主机模拟测试覆盖越界与失败路径；
  3. 实机先在用户在场、音量最低情况下做只读探测，再 130 Hz／200 ms 短振；有异响／发热立即 `oem stop`，结束确认 restore；
  4. 接入 iOS 触觉事件前的最后一步单列，不一次改完。
- 完成标准：只读探测 `实机日志`；短振＋restore `用户确认`；再评估系统触觉反馈对齐。

### 2.4 TrollStore／应用安装

- 现状：持久化证据出现 `com.annibale.trollstore` 缺 `/annibale/bin/trollstorehelper`；当前 RAM 盘无该 helper。
- 步骤：
  1. 确定 `trollstorehelper` 的合法来源、构建／签名／entitlements 与 license 边界；私有二进制只留 `.tmp/` 并在打包时由 RAM 盘／`bootstrap` 注入，不提交；
  2. 对照现有 `launchd-jobs` 的 plist／jobs 恢复机制，新增主机测试：helper 存在／权限可执行／plist 与 cache 对齐／缺文件时报错清晰；
  3. 实机确认 `trollstorehelper list` 与一个用户提供的已解密测试 IPA（不提交、不测盗版）安装／启动；
  4. 不把 Apple 系统托盘、`launchd.plist` 或第三方签名凭据提交到仓库。
- 完成标准：主机测试通过；实机日志 helper 可运行；用户确认可安装并打开测试应用。

### 2.5 基带／行动网路（高成本，独立评估）

- 现状：未做；禁止开启 `modem=`。annibale 的 MPSS／IPA／GLINK／QMI／CommCenter 是成品样板，但 K90 专属固件、分区与内存值不可照搬，且仍有 SSR backlog。
- 步骤：
  1. 先只读盘点 haotian 原厂 `modem` 分区、`vendor`／`odm` 中 RIL／QMI 配置、设备树 glink／MPSS 内存区域与 QMI 端点；记录 SHA256，不提交固件；
  2. 写独立方案与安全评估（内存隔离、modem 固件载入时序、只读诊断分级、任何启用 `modem=` 的旗标变更都需用户明确批准）；
  3. 顺序建议：只读数据 → 内核 glink／QRTR／PDM 诊断 → 用户态接管 → SIM 注册／数据 → 语音短信。每步均需实机日志与用户确认，失败两次停下。
- 说明：本项不在阶段 1／2 默认排期，只有前面功能稳定且用户明确选择时开始。

## 阶段 3：相机与影片硬解（各立独立方案）

### 3.1 相机（haotian 15 Pro）

- 可借架构：annibale `camera-plan.md` 的分级方法（`cam=1..5`：只读、上电读 ID、TPG 无 sensor、真 sensor 帧、iOS 用户态）和「内核裸寄存器 CAMSS／CSID／IFE＋用户态 `FigCaptureDevice` 替代＋软件 ISP」设计。**不可照搬** K90 的 sensor 序列、CAMSS／CPAS 地址、LDO／GPIO、tuning／VCM 参数、`camera_formats_ios26.inc` 固定值。
- 前置输入（需手机接线只读盘点）：haotian 自己的 `vendor`／`odm` 相机模组表（`com.qti.sensormodule.*.bin`）、tuning（`com.qti.tuned.*.bin`）、VCM／OIS、Android 设备树供电与时钟、模组实际 chip ID；多摄（主摄／超广／长焦／潜望／前摄）逐个列明，不假设 K90 配置。
- 步骤：
  1. 输出只读盘点报告＋独立设计（先只做一颗主摄的最小路径）；
  2. 主机验证寄存器配置表生成器（不把厂商表提交仓库）；
  3. 实机按分级逐级：`cam=1` 只读 → `cam=2` 上电读 ID 后下电 → `cam=3` TPG 通路 → 真 sensor 帧 → iOS 预览／拍照；
  4. 每步失败即下电并保留日志；两次无新证据停下交用户。
- 完成标准：每级 `实机日志`；最小验收为后摄预览与拍照保存，用户确认画质方向正确；其他镜头／闪光灯／AF 后续单项验收。

### 3.2 影片硬解／录像（Iris 路线评估）

- 可借架构：annibale 的 Iris HFI 解码与编码验收方法、Safari 带音频视频播放验收场景。**不可照搬** K90 的 VPU 固件（`vpu35_4v.mbn` 等）、IOMMU／时钟／寄存器地址与 `annibale_iris_hfi.c` 数值。
- 前置输入：haotian 原厂 `vendor`／`modem`／`odm` 中的 VPU 固件与配置、设备树 VPU 供电／时钟／IOMMU、Android 侧解码节点；确认与 K90 VPU 是否同代，如不同先评估工作量再决定。
- 步骤：
  1. 只读盘点＋方案（先做 H.264 硬解最小路径，再做 HEVC 10-bit，再评估编码／录屏）；
  2. 内核驱动分级（只读、固件载入、单帧解码、连续解码）与主机模拟测试；
  3. 实机先 `/annibale/bin/video_decode_test` 式工具逐帧校验，再接 iOS 用户态；与 Safari／相簿播放验收；
  4. 失败两次停下，记录 `RDDM`／固件错误码与日志；不把软件解码回退混入硬解验收。
- 完成标准：`实机日志` 逐帧输出校验通过；Safari 播放带音频视频由 `用户确认`；硬件加速程度如实记录。

## 阶段 4：分区固化与双系统（最后，需明确同意）

- 现状：仅 `fastboot boot`＋DSU 过渡；`/private/var` 已持久化；NVRAM 不落盘。分区操作不可逆，**当前禁止执行** `fastboot flash`／`erase`／`set_active`、`oem dsu patch`／`varzero`／`varpatch` 与任何 `/data` 缩容。
- 前置条件：
  1. 用户明确书面同意 `/data` 缩容与备份方案；完成 Android userdata 备份并验证可还原；
  2. 选定方案：annibale 式真 GPT 分区（`darwin`／`darwin_var`／`darwin_nvram`＋`boot_a` loader 菜单）或 dada 式 DSU=2＋`ufs=2` 不进内存路线；明确各自代价与回滚；
  3. loader 非阻塞日志／状态机与产物 manifest 工程闭环已完成（见 `ENGINEERING_LOOP` E1–E3），并有主机测试与模拟验证；
  4. 记录本机专属指纹／分区布局，不把 K90 分区表、`boot_a` 槽位或 `userdata-dual-carve.py` 参数照搬。
- 步骤（获同意后另立分支）：先在没有数据的测试条件下验证 loader 菜单与分区读写；再备份、缩容、写分区；每步可在 Android 恢复；最后验收跨重启保留设置、双系统切换和数据完整。
- 停止条件：任何备份未验证、分区写入读回不一致、或用户未确认时立即停止，不继续尝试。
