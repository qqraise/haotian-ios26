# 差距对照：annibale v0.3.4 ↔ haotian（2026-12-24）

对照来源：

- annibale：`iola1999/hackios-redmi-k90-annibale` v0.3.4，commit `1cdd9218cedecc792df800f910fe6232630bcc00`，本机唯读拷贝 `.tmp/ref-annibale`（README 支持状态、`docs/plan/architecture.md`、`docs/backlog/`、`docs/plan/2026-12-20-bluetooth-design.md`、`docs/plan/camera-plan.md`、`tools/k90auto/README.md`）。引用时以该版本实际内容为准；其自述「已验收」不等于本仓库独立重跑。
- haotian：本仓库 `origin/main` `20b416d` 的 `STATUS.md`、各主题 `evidence/` 与 `haotian-port/REVIEW-haotian-hakios-20261224.md`、`haotian-port/ANDROID-DRIVERS-20261217.md`。并行会话尚未提交的进度不写入本矩阵表，只作为阶段 1 待办提醒。

> 核心判断：haotian 已追平 annibale 的「能用」底线（桌面、音讯、Wi-Fi、蓝牙内核扫描、感测器日志级），
> 但 annibale 的「日常成品」能力（真分区双系统、Metal 硬件加速验收、相机、影片硬解、振动、蜂窝、TrollStore）
> 在 haotian 均未完成或未验收；它们的 K90 实现只能借架构与流程，值必须从 haotian 自己的设备树／原厂分区取得。

## 1. 引导、持久化与双系统

| 项 | annibale v0.3.4 | haotian 现状 | haotian 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 系统盘位置 | 真 GPT `darwin` 16 GiB，只读按需读取；`md0` 仅 4 MiB `flashboot.apfs` | `fastboot boot` 临时载荷；iOS 系统盘以 DSU 映像装在手机，运行期 RAM 盘／DSU 路线；仅 `/private/var` 有持久化 | 尚未做真分区固化与开机选单；NVRAM 不落盘 | 阶段 4（最后，需用户明确同意） |
| 日常启动 | 开机菜单倒计时可进 iOS 或 Android；loader 在 `boot_a` | 每次主机 `fastboot boot` loader + payload；Android 活动槽 `_a` | 无 `boot_a` 常驻 loader、无按键菜单、无跨重启自动进 iOS | 阶段 4 |
| 数据持久化 | APFS `darwin_var` + `darwin_nvram` 跨重启 | `/private/var` 持久化已实现；NVRAM 不落盘 | 系统设置与 NVRAM 跨重启持久化 | 阶段 4 |
| 路径选择 | 真分区（不可逆缩 `/data`） | 另有 dada 的 DSU=2 + `ufs=2` 不进内存路线可评估 | 先方案对比；任何 `/data` 缩容／备份／写分区都需用户明确同意，当前禁止 | 阶段 4 |

**不可照搬**：K90 分区表、`userdata-dual-carve.py` 参数、`boot_a`／`_b` 槽位假设、`set_active a`、K90 loader 镜像与内存图。
本机 loader 为 `Mu-haotian-dsu-batt-ab-03.img`（`30ee1db2`），DSU 指纹 `f61fa44841707782` 只适用本机。

## 2. loader 执行期日志与恢复

| 项 | annibale v0.3.4（`k90auto`） | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 运行期日志 | loader 内核运行期间保持 USB，`oem log`／`get_staged` 取 1 MiB ring；wedge 也留最后日志 | 旧 loader 语义：`getvar result` 阻塞到内核返回，wedge 即丢日志 | 改造 loader 为非阻塞状态机＋ring 快照；需单独实验与用户在场 | 阶段 1 工程项 |
| 差异上传 | `oem dsu patch` 每次只传变化的 1 MB 片 | 每次重打整 payload | 需要 loader 支持与主机工具；当前禁止执行 `oem dsu patch`，新实现前先方案 | 阶段 1 工程项 |
| 自动收尾 | `oem stop`／看门狗复位、状态机检查 `returned`／`hung` 等 | `boot_autolock_monitor.py --fingerprint ...` 已有采样、停止与恢复；但设备失联时 `run_boot.py` 会因 fastboot 超时退出 | 把 `k90auto` 的状态判定、日志快照与健康摘要按 haotian loader 语义重写，不照搬槽位与复位命令 | 阶段 1 |

## 3. 图形／显示／Metal

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 显示端口 | K90 面板 120 Hz、freedreno/Msg 相关内核与 Mesa/AIR | haotian 面板 120 Hz DDIC、触摸、拖曳／绘图／截图已确认（B2）；GPU preflight 等并行工作待入主干 | 需一次正式 Metal/GPU 验收：帧率、合成路径、与软件回退对照 | 阶段 1 确认 |
| GPU 加速 | 桌面翻页 103～112 fps、游戏 120 fps；部分场景长帧／显示异常仍有 backlog | 尚未做与 annibale 同级的 Metal 验收；GPU 档位／空闲策略另在并行评估 | 写清验收场景与判定阈值；只改单一变因；不把 K90 的 GPU 档位表／DPU 参数照搬 | 阶段 1 确认 |

## 4. 音频、麦克风与振感

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 双扬声器／音乐／相簿 | 双扬声器外放可用（AudioReach＋CS35L43 路线） | B2 音乐／相簿／电话／拖曳／绘图／截图用户确认；B3 双喇叭 T/B 用户确认「可以了」；900 s 综合回归通过 | 保持回归；注意 `EGPIO_APPS` bit12 等安全规则（见 `REVIEW-haotian-hakios` §3） | 已完成（回归） |
| 系统铃声路由 | 原生路由 | 音频身份改 `D27AP`／AcousticID 8008／MG 0x557f4651；实机日志 `route: 1 output`、PCM `sent 957 done 957`；**用户人工听感未确认**（并行会话另报设定页试听无声待诊断） | 人工听感与设定页试听路径诊断；不把「日志有路由」当「已听见」 | 阶段 1 |
| 麦克风 | 内置麦克风录音可用 | 未验证通话／录音上行 | 采集、电平、静音与权限验收；与相机录像一起考虑 | 阶段 2／3 |
| 触感／振动 | 系统触觉反馈可用（CS40L26A，130 Hz，200 ms ROM buzz） | K90 PMIH 升压已关闭（避免给无马达模块供电）；**无 CS40L26A 驱动**，当前无振动 | 写独立方案，从 `haotian-hakios` 借寄存器流程重写到 `annibale` API；先只读 probe，再短振动与 restore | 阶段 2 |

## 5. Wi-Fi

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 驱动栈 | 自研 ath12k／Apple80211；自动重连、AirDrop、投屏 | 完整 UniXNU Ath12kWifi（Linux 7.0.14 ath12k＋mac80211＋cfg80211＋MHI）＋板级 `unixnu_wifi_sta.c` 精简 WPA2-PSK；B4 用户确认设定连 WPA2-PSK 后 Safari 可开网页 | 保留该栈；不要切换回旧 `wifi/lx` 或照搬 annibale 的 K90 固件表 | — |
| WPA3/SAE、加密 | 已正常联网；未逐项列明 WPA3 | 仅 WPA2-PSK（CCMP）；未验证 WPA3/SAE、TKIP group key | 先盘点 pinned supplicant／cfg80211 支持，再实作并主机模拟；上机单一变因 | 阶段 2 |
| 5 GHz、漫游、蓝牙共存 | AirDrop／投屏通过；多台 K90 backlog | B4 仅验证单次 WPA2-PSK 上网 | 5 GHz、断线重连、休眠唤醒、长稳、与蓝牙共用电源轨 | 阶段 2 |
| 调试能力 | `k90auto` 丰富诊断 | `wifi_debug`／`net_trace`／`net_names`／`link` 等已有 | 将 Wi-Fi 健康摘要纳入统一证据格式 | 阶段 1／2 |

## 6. 蓝牙

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 内核冷启动 | WCN7850（K90）H4 路径；`bt_baud=3000000` 做过实验 | WCN7861／Peach v2 走 WCN7861 PERI 路径：8 Mbps、`brhperifw20.tlv`／`brhperinv20.bin`／`tmel_peach_20.elf`、`ACTIVATE BT`、`brhbtfw20.tlv`／`brhbtnv20.*`、HCI reset、LE scan；B5 实机日志通过 | 回归保持；不照搬 K90 固件档名／时钟或 `annibale_bt_hci.c` 原始值 | 已完成（回归） |
| `bluetoothd` 用户态 | 公开文档与 backlog 表明配对／重连／A2DP 仍在迭代，HFP/SCO、LE Audio 未完成；不能当成现成答案 | 目前只到 `bt=3` 内核 LE scan；`bt=4` 交 iOS `bluetoothd` 未做；RAM 盘缺 `BLUETOOTH=1` 用户态部件 | 建独立方案：用户态打包、`bluetoothd`／`bluetool`、HCI 对接、配对、音频路由与停止条件 | 阶段 2 |
| 名称／扫描／共存 | 名称与扫描有专门 backlog | LE scan 29 台／10 s；系统设置名称未验收 | 与 Wi-Fi 共存、重启自动重连、名称持久化 | 阶段 2 |

**不可照搬**：K90 的 `hmt*` 固件、BT_EN 时序与 GPIO 表、`bluetoothd` 补丁直接贴入；haotian 的实机依据已写入 `haotian-port/bluetooth/README.md` 与 `evidence/`。

## 7. 相机

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 相机栈 | 裸寄存器 `annibale_camera.c`（CAMSS/CPAS/CSIPHY/CSID/IFE-lite/RDI0）＋用户态 `FigCaptureDevice` 替代、软件 ISP；前后摄预览、拍照、闪光灯、后摄 AF、曝光；无录像／多摄部分能力 | 未做；haotian 15 Pro 多摄、潜望长焦、模组 ID／tuning／VCM／PMIC LDO 与 K90 不同 | 先只读盘点 haotian `vendor`／`odm` 相机模组表、tuning、VCM、设备树供电与时钟；再写独立方案；不可照搬 K90 sensor／CAMSS 地址／tuning | 阶段 3 |
| 相机硬件路径 | `cam=1..5` 分级（只读、上电、TPG、真流、iOS） | 无 | 沿用分级验收方法，所有值从 haotian 上游取得并记录 SHA256；先只读，失败两次停下交证据 | 阶段 3 |

## 8. 影片硬解／录像／编码

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| Iris 硬解 | Iris HFI 解码 H.264/HEVC（含 10-bit），Safari 带音频视频播放通过；录屏走 Iris 编码（882×1920，约 16～18 fps，仍在优化） | 未做 | 从 haotian 原厂 Android 提取 VPU 固件／时钟／IOMMU 证据，独立方案；不照搬 K90 `vpu35_4v.mbn`、寄存器或 `annibale_iris_hfi.c` 值 | 阶段 3 |
| 网页视频／录屏 | Safari 网页硬解播放通过；系统录屏可保存相册 | 未做 | 以 Safari 可播本地／在线 H.264、HEVC 10-bit 视频为验收；软件解码是否可用另列边界 | 阶段 3 |

## 9. 蜂窝／基带

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 基带启动 | MPSS／IPA／QMI／GLINK／CommCenter 整套已验收（5G SA、VoNR、短信、纯蜂窝双栈）；SSR 等 tail 仍在 backlog | 未做；当前保留 `battery_readonly=1`，禁止开启 `modem=` | 独立方案：只读盘点原厂 modem 分区、glink／QRTR／PDM 与用户态；SIM／运营商不写入仓库；任何启用 `modem=` 的新阶段都需用户明确批准与新安全检查 | 阶段 3（高成本，独立评估） |

## 10. 应用安装／TrollStore

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| TrollStore | 预装 `trollstorehelper`，可安装解密 `.ipa`／`.tipa` | 持久化证据日志已有 `Missing executable ... '/annibale/bin/trollstorehelper'`；RAM 盘无该 helper | 单独方案：确定 helper 来源／签名／权限、launchd job `com.annibale.trollstore`、用户态打包与主机校验；只测用户提供的解密 IPA，不提交 Apple 档案／载荷 | 阶段 2 |

## 11. 感测器、电源与待机

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 传感器 | README 标 🟡：接近传感器底部、部分传感器能力有限 | C2 已把本机 508 档设定／校准树打入 RAM 盘；accel／ALS／proximity `count=1` 并收到事件，`input26` dispatch，`android_restored: true`（实机日志） | UI 外观确认（自动旋转、亮度调节、遮挡）；`apps_std` ext 33 ENOSYS 非阻塞残留；更多传感器按需独立方案 | 阶段 1 确认 |
| 电量／温控／待机功耗 | 有原生温控、CLPC、充电与休眠 backlog | 仅只读电池策略与保守充电；未做 annibale 同级温控／休眠／待机功耗验收 | 用小白测或电池电流计做基线；先方案后改；保持 `battery_readonly=1` 直到明确变更 | 阶段 2＋ |

## 12. 工程流程

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 可复现构建与补丁 | 内核从固定上游构建，工具记录 manifest；补丁有测试 | 内核改动写锚点脚本；本轮已把 `mc_ce_arm64.c` clobber＋标量回退正式化进 `apply_minicrypto.py`、主机测试和 `kernel.yml` | 云端 CI 尚无新运行记录；要触发并确认产物 SHA；其余只在本地的构建步骤逐步正式化 | 阶段 0（本轮）＋阶段 1 |
| 产物保存 | `k90auto` 每轮 manifest 记内核／载荷／辅助盘 SHA256 | 已验证内核与载荷多在 `.tmp`，换机即丢；仅在文档与 evidence 记 SHA256 | 把可重建流程写进 CI／仓库脚本；私有产物不进 git | 阶段 1 |
| 证据格式 | `manifest.json`＋日志快照＋`summary.py` 指标＋截图 | 各主题 `evidence/日期/` 文档有 SHA256 与日志摘录，但格式分散 | 统一模板：输入件、单变因、四级证据、停止条件；不把自述升级为已确认 | 阶段 1 |
| 测试覆盖 | 主机测试＋真机队列 | 主机测试列表见 `AGENTS.md` §6；本轮新增 minicrypto 测试 | 本次 `build-preflight/test_gpu_inputs.py` 属并行会话未提交文件，待其入主干后并入 | 持续 |

## 13. 输入／发布／安装流程

| 项 | annibale v0.3.4 | haotian 现状 | 缺口／下一步 | 责任阶段 |
|---|---|---|---|---|
| 安装路径 | 用户侧 `assemble.py`、缩容 `/data`、写 GPT `darwin`／`darwin_var`／`darwin_nvram`、刷 `boot_a` | 只用 `fastboot boot`＋DSU 临时载荷；正式 loader 与 RAM 盘在 `.tmp` | 固化与双系统选单留到最后；在此之前先完成可玩功能与确认尾巴 | 阶段 4 |
| 发布 / 许可 | MIT；自述实验阶段，首次安装缩容需备份 | 公开仓库不提交 Apple 档案／固件／校准／载荷；只推文档与脚本 | 保持私有输入管理；发布前检查无私有数据；不强制推送 | 持续 |
