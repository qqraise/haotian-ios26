# 基于 `haotian/dada-network` 的本项目优化方案（PLAN.md）

> 编制日期：2026-12-24。
> 参照对象：`soundmidsummer-cloud/haotian-hakios` 分支 `haotian/dada-network@3a1cf60`（2026-12-24 20:26，补丁到 `kernel-0126`）。本机分析副本在 `.tmp/haotian-hakios-dada-network`（gitignored，换机器即丢；重新 clone 即可）。
> 本文件是**纯文档产出**：未改任何代码、未编译、未上机。执行时仍受 AGENTS.md 全部红线约束。
> 与根目录 `plan_haotian.md`（完善移植总方案）的关系：那份讲「从基线到日常可用」的总体路线；本文件专讲「从对方网络分支借什么、怎么落到本仓库」。
> **2026-12-25 细化版**：精确到文件、符号、行号、寄存器/地址与分阶段主机测试/实机判据的代码级优化方案与实施步骤见 [haotian-port/DADA-NETWORK-OPTIMIZATION-PLAN-20261225.md](haotian-port/DADA-NETWORK-OPTIMIZATION-PLAN-20261225.md)（本文件章节编号保持不变）。

---

## 0. 结论先行

1. **「移植」要分三层看，不能一刀切。** ① **硬件事实**（寄存器／固件名／协议常量／踩坑结论）：同一台手机（haotian／SM8750／O2），全部可移植。② **内核驱动源码**：对方驱动多是**新增文件**落在他们自己的内核树（`oosexgang/hakios-xnu-kernel@common` 的 `drivers/board/`、`components/`）；本仓库内核树是 `iola1999/hackios-xnu-kernel@k90-port` 的 `xnu/files/bsd/dev/annibale/`——**布局不同，补丁不能直接套用**，但源码可以**搬进本仓库树里重新接线**（构建清单＋boot-args＋board feature），那是一个个独立的移植工程。③ **loader／用户态衔接**：对方是 OpenDuet/OpenCore/XNULoader＋`HakiosAudio`/`libhakios*.dylib`＋`/dev/hakios-*` 节点；本仓库是 Mu loader＋BootShim/XnuLoader＋annibale 用户态——**这一层不可移植**。红线（loader 地址、内存图、Apple／厂商二进制）仍见 `DEAD-ENDS.md` 与本文件 §5。
2. **因此可借的是三类东西**：硬件实证事实（全部）、内核驱动源码（搬入＋接线，逐项单变因上机）、验收分档与测试纪律。**已经走通的路线（Wi-Fi B4、音频 B3、感测器 C2）不替换，只把对方的增量发现拿来指导本仓库的测试轮。**
3. **现状对比要诚实**：本仓库「能上网」已领先（B4 实机日志＋用户确认，52.6 MB 收发）；对方在 5 GHz 深水区、基带注册、振动/HAL 链路分析上更深，但其 12-23～12-24 的 20 多个 commit 只有一行标题、无台账证据，**作者自述一律当假设，不当结论**。
4. 执行顺序沿用 `STATUS.md` 第三节建议，并把上述借鉴点插进对应任务：先做零风险的工程加固与确认尾巴，再蓝牙用户态、Wi-Fi 深水（5 GHz→WPA3），振动/基带各立独立方案，固化留最后。

---

### 0.1 各方向可移植性分级（2026-12-24 复核两边内核树后）

| 方向 | 硬件事实 | 内核驱动源码 | loader／用户态 | 结论 |
|---|---|---|---|---|
| 振动 CS40L26A | ✓ 寄存器级实证 | ◯ `haptic.c`／cs40l26 源码可搬入（新增文件＋接线） | ✗ 对方 Actuator→`/dev/hakios-haptic` 依赖其 `audio_plugin.c`，本 annibale 栈无 Actuator 路由，需重建 | **半移植**，中等工程量 |
| 音频（外放／铃声） | ✓ mic 语义（`'emic'`、`words[8]`、Actuator 属性隔离） | ✗ 对方 `audio_plugin.c` 是其 AudioHAL 集成的一部分 | ✗ 本仓库 B3 已用户确认，不替换 | 事实可移植（供 mic），代码不移 |
| Wi-Fi 5G | ✓ `bd_o2.elf` 只报 hw_mode 0/5、DBS 打断 5 GHz | ✗ 栈不同（对方 LinuxKPI ath12k／MHI，本仓库 UniXNU B4 已用户确认） | — | 事实供本仓库 P2a 测试轮 |
| 基带 | ✓✓ 硬件映射表就是 haotian 本机 | ✓ `modem_sm8750.c` 源码可搬入（对方已在这台手机真机验证 Phase1+2：RMTFS＋QRTR TFTP＋QMI DMS online＋SIM READY＋NAS 注册联通 −93 dBm NR） | ◯ 短信／CallKit 注入是其工具 | **最大头**，大工程，需用户同意 `modem_sm8750=1` |
| 自动亮度 | ✓ 曲线／滞回／步进逻辑＋host 测试 | ◯ 其 `backlight.c` 自动回路＋ssc/adsp 链依赖 `adsp=1`；本仓库感测器已走另一条路（C2） | ✗ `libhakios-brightness.dylib` 是其用户态 | 逻辑／设计可移植，链不直接 |
| 电池 | ✓ BQ27Z561@0x55、QUP1 SE5 GPIO52/53、5300 mAh | ◯ `battery_sm8750.c` **严格只读** SBS 寄存器、每次传输后恢复 TLMM mux（化解本仓库 §3 共用汇流排顾虑） | ✗ 依赖其 XNULoader 共享页，Mu loader 没有 | 事实＋只读驱动可借鉴，代码不直接 |

---

## 1. 可借鉴点清单（映射到本仓库缺口）

| # | 借鉴点 | 对方出处（`dada-network@3a1cf60`） | 本仓库对应任务 | 备注 |
|---|---|---|---|---|
| 1 | Peach v2 `bd_o2.elf` 只报 `hw_mode` 0/5，DBS(1) 会打断 5 GHz；`no_cbc=1`（跳过 CBC 断电重上电）匹配 -24 dBm 5745 MHz 实证启动 | `kernel-0126`（`wifi_sm8750.c` 回退 DBS→native、`no_cbc` 回 1） | P2a 5 GHz 验收 | 本仓库本地 peach 补丁（`.tmp/ref-xuanyuan27/package/ath12k-wifi/patch_ath12k_peach.py` 第 10 项）已 skip `WMI_PDEV_SET_HW_MODE(DBS)`，方向一致；先核对 B4 核心是否真的带上该补丁 |
| 2 | iOS 26 P21 事件长度（ASSOCIATE 460 B / scan 2272 B）、首扫 credits 保留（留 2 credits）、首扫 `-EAGAIN` 延迟 1.5 s 只重试一次、扫描 dwell、RSSI/LQM/cooldown | `kernel-0108/0114/0121/0123/0124`、`docs/WIFI_BRINGUP.md` | P2a 5 GHz 验收的判读参考 | 对方是 LinuxKPI 栈专用修复；只作判读与排障参考，不移植 |
| 3 | 日志判读表（「最后观察到的事件」→ 下一步动作） | `docs/WIFI_BRINGUP.md` | P2a 及所有上机轮次的判读模板 | 抄格式不抄内容 |
| 4 | 蓝牙 6.0 全链路事实：8 Mbps UART 切换（`SE_UART_MANUAL_RFR 0x2ac`）、`sleep_clk` GPIO3（`0x0ba`）32.768 kHz、gpio18/19 func 1、AOSS QMP `wlan_pdc`、8 路 HPM、固件 `brhperifw20.tlv`/`brhperinv20.bin`/`tmel_peach_20.elf`/`brhbtfw20.tlv`/`brhbtnv20.bin`、`ACTIVATE BT`→`HCI_Reset`→patch `0x6d50→0x80ab`（BT 6.0，mfr `0x1d`）；**注册 IOKit 服务＋`/dev/btwake`＋Skywalk `com.apple.uart.sk.bluetooth` 是 iOS `bluetoothd` 认 UART 的路径** | `PORT_STATUS.md` H-138..H-141（台账级，12-22 前） | P1 蓝牙用户态 `bt=4` | 对方是自家 `BoardBluetooth` C++ 服务，代码不移植；借「链路事实＋注册路径」设计。本仓库 B5 已到 LE scan（29 设备），固件档相同（`ramdisk-wifi-peri.apfs`） |
| 5 | 振动 CS40L26A 全链路：PM8550 GPIO1 SPMI `0x188` ch608 供电/复位、I2C `0x43` `DEVID=0x40a260`、ROM 控表 `0x02807008..7010`、`BUZZ_LEVEL=0x48`（`BST_IPK` 上限 `0x24`=2.6 A）、MBOX `0x01800080`（`CS40_MBOX_BUZ_PLAY`）、tap 32 ms／buzz 200 ms 130 Hz、循环续播 180 ms、单次上限 1000 ms、热预算 6 s、看门狗 1250 ms、I2C NACK/超时/fault 即 `give_up` 拉复位 | `docs/HAPTICS_BRINGUP.md`、H-134..H-137（寄存器级实证） | P3 振动独立方案 | **注意两处差异**：① 对方 `acoustic_id=8023`（AID8023 tuning），本仓库音频身份是 `D27AP`/AID8008，Actuator 路由判定要按本仓库身份重做；② 对方 `PORT_STATUS` 自称 Level C 验收（H-162/H-164），但 `HAPTICS_BRINGUP.md` 正文自述「桌面触觉链路尚未验收、H-147 未执行」——**台账自相矛盾，借设计不借结论** |
| 6 | 振动验收分档纪律：A 级（内核 ROM buzz）→ B 级（向设备节点写测试 PCM）→ C 级（iOS 桌面真实触觉事件）；只有 C 通过才宣布「系统震动完成」；`AHSFirmwareReadyNotifier` 是 `com.apple.audio.hapticd` 启动前提 | `docs/HAPTICS_BRINGUP.md` §2 | P3 验收标准 | 直接采用为 P3 的完成标准 |
| 7 | AudioHAL Codec 对齐 K90 的语义：`mic_sources` 含 `'emic'`（MicrophoneBuiltIn）、`value.u.words[4]→words[8]`、Actuator 专属属性（`clok`/`cstb`/`siso`/`exsm`/`drte`/`auto`/`accs`）只留在 actuator 分支、`get_zero_time_stamp` 每次 `StartIO` 递增 `seed` | `kernel-0126`（`audio_plugin.c`） | P4 通话上行（mic） | 本仓库音频栈不同，借「iOS 26 期望哪些 mic 源与属性完整性」语义重写 |
| 8 | 基带 bring-up 链路：RMTFS 单独不够（DMS offline、`SET online` 报 QMI error 60 `InvalidTransition`），**加 QRTR TFTP 让 modem 取到 mcfg 配置后 `SET online` 才成功**；PLMN TLV `0x12` 是 UTF-16LE 需转 UTF-8；双槽 UIM snapshot 语义（0 无卡/1 检测到/2 READY）；WDS 恢复闸门 `wds_rx_recover=1` 的测试纪律 | `docs/EVIDENCE.md` H-165/A-31（12-21 台账级）、`uim-als` 分支 `docs/HAOTIAN_UIM_ALS_TEST.md` | P5 行动网路（远期） | 对方边界：`data=0` 未实测、非双卡双待、无 VoLTE/VoNR。**本仓库 `modem=` 启动参数在禁用清单里，开工前须另立方案并获用户同意** |
| 9 | 短信/电话用户态结构：QMI WMS（service 5）→ `/dev/hakios-sms` → 注入 `imagent`/`MobileSMS`；CallKit provider 注入 `callservicesd`，`/dev/hakios-voice` 缺失时拨号**明确失败**而不挂 UI | `docs/DADA_NETWORK.md`（kernel-0096、`inject_sms.m`/`inject_calls.m`） | P5 行动网路（远期） | 借分层与「不伪造成功」纪律 |
| 10 | H-83：`/private/var` 写满时 panic 落在 `tzinit`（SIGTRAP→`proc_handle_critical_exit`），不是「桌面画不出来」；启动早停先 `df -k /private/var`；`/dirs_cleaner` 每次启动新增约 90 MB | `docs/EVIDENCE.md` H-83 | P0.2 判读规则入库 | 本仓库 `/private/var` 已持久化，长稳轮次尤其要防 |
| 11 | H-84/H-85：GPU zap 固件 `gen80000_zap.mbn`（12,088 B）与 AIR 库 `libannibaleair.dylib`（14,279,184 B）缺失只报一行日志，Metal 静默失效；修法是**构建前置硬检查**（存在性、`lipo -archs`、`otool -D`） | `docs/EVIDENCE.md` H-84/H-85 | P0.1 构建加固＋Metal 验收 | 本仓库用 annibale 用户态，直接相关 |
| 12 | APFS 写预留 64 MB→4 MB＋statfs 同步扣减 | `patches/legacy-haotian/kernel-0001`（已并入对方 `main`） | P6 分区固化备注 | 固化时 `/private/var` 容量紧张才用；现在不动 |
| 13 | 打包脚本对 stage 目录补 `chmod 755`（ramdisk 出现 040755 导致服务起不来） | `scripts/pack-darwin26-boot.sh` 相关 commit | P0.3 打包自查 | 自查本仓库 `build_ramdisk.py`/打包流程是否同样处理 |
| 14 | 分档回归模板：Desktop/WiFi/Register/Data/Full 五档＋180 s 日志采集＋温度红线＋日志脱敏提示；「先写判据再上机」的 `HAOTIAN_UIM_ALS_TEST.md` 范本 | `scripts/device-test/README.txt`、`docs/DADA_NETWORK.md` | P0.4 及各任务上机模板 | 借格式，判据按本仓库四级证据写 |

---

## 2. 任务计划（按执行顺序）

每个任务统一遵守：**主机测试先行 → 单变因上机 → 四级证据 → 证据目录＋文档更新**。通用命令见 §3。

### P0 工程加固与确认类尾巴（零上机风险，最先做）

**P0.1 构建前置硬检查（借 H-84/H-85）**
- 改什么：在 RAM 盘/payload 构建脚本（`haotian-port/persist-var/scripts/build_payload.py`、`build_ramdisk.py` 一线）加输入硬检查：annibale 栈所需 GPU zap 固件与 AIR 库存在且架构正确（`lipo -archs`/`otool -D`），缺失即构建失败，不允许「只报一行日志」的静默降级。
- 测试：新增能在主机上跑、缺档案时失败的检查测试，加进 `.github/workflows/kernel.yml` 或对应 workflow。
- 验收：主机测试级即可；顺带为 P0.4 的 Metal 验收排除「构建缺件」这一候选原因。

**P0.2 磁盘满判读规则入库（借 H-83）**
- 改什么：把「启动早停/panic 在 `tzinit` → 先查 `/private/var` 余量」写进 `haotian-port/autoreboot-fix-20261215/ROOTCAUSE-20261217.md` 判读表与监控脚本说明；注明 `/dirs_cleaner` 每次启动约 +90 MB 的累积效应，长稳轮次（900 s 以上、多次重启）前先看余量。
- 验收：文档级；下一次上机轮次按新规则判读。

**P0.3 打包流程自查（借对方 chmod 755 教训）**
- 改什么：检查本仓库 RAM 盘打包是否保证 stage 目录权限（对方踩过 ramdisk 040755 导致服务无法启动）；有问题就修打包脚本＋加测试。
- 验收：主机测试级。

**P0.4 确认类尾巴（`STATUS.md` 第三节顺序 1）**
- 铃声听感：**2026-12-24 用户实测未通过**（设定→声音与触感→铃声→试听，音量最大仍无声）。自动 `sound_test` 的 PCM 通过只覆盖媒体上下文，铃声预览走 ringer 会话。下一步：单变因诊断轮——上机采日志＋人工点铃声预览，先判「点击时刻有无 PCM」，再分方向（无 PCM→会话/路由缺口；有 PCM 无声→铃声侧衰减/会话音量）。详见 `haotian-port/audio/STATUS.md`。
- C1 目视截图：`oem screenshot` 取设定页/状态列，补 `haotian-port/persist-var/evidence/`。
- 感测器外观：自动旋转、环境光调亮度的实际观感人工确认。
- Metal 加速验收：帧率/合成路径明确验收，对照 annibale 的 Metal 硬体加速程度；**验收前先做 P0.1**，排除构建缺件。
- 模板：借对方 device-test 分档格式写判据（先写判据再上机），每轮记 SHA256 前 8 码。

### P1 蓝牙用户态 `bt=4`（`STATUS.md` 顺序 2）

- 目标：从内核 LE scan（B5，`bt=3`）走到 iOS `bluetoothd` 可用（配对耳机/手把）。
- 借鉴（清单 #4）：对方 H-138..H-141 的链路事实与「IOKit 注册＋`/dev/btwake`＋Skywalk `com.apple.uart.sk.bluetooth`」路径。本仓库 B5 已做到 `ACTIVATE BT`→`HCI reset`→LE scan，固件档相同；缺的是**用户态衔接**：让 iOS 的 `bluetoothd` 找到 UART 服务。
- 步骤：
  1. 先写方案文档（本任务独立方案，放 `haotian-port/bluetooth/`），列明：本仓库 annibale 栈里 `bluetoothd` 期望的服务形态（IOKit `"bluetooth"` 类/Skywalk 服务名）、B5 现有内核节点、差异清单。**方案给用户过目后再动内核**。
  2. 内核改动一律走 `haotian-port/bluetooth/apply_kernel.py` 锚点替换＋主机测试（改回旧值要失败）＋进 `kernel.yml`。
  3. 上机单变因：先只加服务注册（不动固件/扫描路径），用 `boot_autolock_monitor.py --fingerprint f61fa44841707782` 采日志；判读点：`bluetoothd` 是否 attach、配对流程是否出现。
  4. 证据放 `haotian-port/bluetooth/evidence/<日期>/`，更新 `STATUS.md` 与 `haotian-port/DRIVERS-20261217.md`。
- 验收：配对成功且用户确认才写「已修好」；只到日志级就写日志级。

### P2 Wi-Fi 深水（`STATUS.md` 顺序 2 的 Wi-Fi 部分）

**P2a 5 GHz 关联验收（纯测试轮，预期零代码改动）**
- 现状：通道表含 5 GHz、ch37（2.4 G）扫描通过；5 GHz 关联/联网/VHT/DFS 未单独验收。
- 借鉴（清单 #1/#2/#3）：先核对 B4 核心（`95da499c`）的构建是否带「skip DBS hw_mode」补丁；再按对方 `WIFI_BRINGUP.md` 判读表格式写本轮判据。
- 步骤：
  1. 主机核对：确认 B4 构建脚本/补丁链里 DBS-skip 与 `no_cbc` 语义（对方实证 DBS 打断 5 GHz、CBC 断电重上电与 5 GHz 实证启动不匹配）。若本仓库核心没带，补 `apply_kernel.py` 锚点＋测试＋CI。
  2. 上机单变因：只改「连接目标为 5 GHz 热点」这一项，其余全保持 B4 通过配置；监控脚本采日志。
  3. 判读：固件进 mission mode→扫描到 5 GHz 信道→ASSOCIATE→DHCP→HTTPS；失败时按判读表定位（credits 归零→首扫重试/dwell；关联转圈→P21 事件长度/SET_KEY 一类）。
  4. 若 5 GHz 通过：补 VHT/DFS 观察（不主动改 regd），证据入库。
- 注意：对方「5745 MHz 已硬件验证」只是 commit 自述，无台账日志；**本仓库以自己的轮次为准**。

**P2b WPA3/SAE（新代码，独立小项目）**
- 现状：只验证 WPA2-PSK（CCMP）；WPA3/SAE、TKIP group key 未实作。对方同样只面向 WPA2-Personal，**无可借实现**，属自研。
- 步骤：先写方案（supplicant 侧 SAE 认证＋ath12k 侧对应 WMI 能力），主机测试先行，再单变因上机（WPA3 热点一轮）。开工前与用户确认优先级（P2a 之后）。
- 顺带补：断线重连、休眠唤醒长期稳定性观察（`STATUS.md` 收尾确认项）。

### P3 振动 CS40L26A（`STATUS.md` 顺序 3；独立方案，先给用户选）

- 现状：`haotian-port/haptics/apply_kernel.py` 已让 K90 PMIC haptics 模块不再上电（`fb_haotian=1`）；CS40L26 驱动未做，本机无振动。
- 借鉴（清单 #5/#6）：对方寄存器级实证与全链路分析是最佳参考；验收采用对方 A/B/C 分档（A 内核 ROM buzz → B 设备节点写测试 PCM → C iOS 桌面触觉事件），**只有 C 通过才宣布完成**。
- **移植路径（半移植）**：对方 cs40l26 内核驱动（`haptic.c`、ROM buzz、MBOX `0x01800080`、供电/复位序列）是新增文件，**源码可搬入本仓库内核树＋接线**（构建清单＋`fb_haotian` 类 boot-arg＋board feature）；但用户态 Actuator 路由（对方 `audio_plugin.c`→`/dev/hakios-haptic`）本 annibale 栈没有，须按本仓库身份重建。即「内核半移植＋用户态重建」。
- 关键差异（必须重做，不能照抄）：
  1. 对方 `acoustic_id=8023`/AID8023；本仓库是 `D27AP`/AID8008（`audio_identity.c`），Actuator 在 VirtualAudio 路由里的判定要按本仓库身份重新取证。
  2. 对方台账自相矛盾（`PORT_STATUS` 称 Level C 已验收 vs `HAPTICS_BRINGUP.md` 称未验收）——只借设计与寄存器事实，不借「他们已做完」的结论。
  3. 安全：不绕过保护、不调高增益（`BST_IPK` 上限 2.6 A 一类常量只作上限参考）；第一次出声/振前请用户把音量最低并在场，异常即 `oem stop`。
- 步骤：先写独立方案文档（`haotian-port/haptics/` 下新增方案，含固件/波形文件来源——对方指出需要手机 vendor 分区的固件与波形，属 AGENTS §5 缺档流程：查不到就问用户）→ 用户选定 → `apply_kernel.py`＋主机测试＋CI → A/B/C 分档上机。

### P4 音频尾巴：通话上行（mic）

- 现状：B3 两声道外放用户确认；系统铃声路由实机日志级待听感；**通话上行（mic）未验证**。
- 借鉴（清单 #7）：对方 `kernel-0126` 的 Codec 语义（`'emic'` mic 源、`words[8]`、Actuator 属性隔离、`seed` 递增）与 `kernel-0113` WCD9395 麦克风方向。
- 步骤：先核对 haotian 的 mic 硬件位置（设备树/`odm` 只读取证，不动分区）→ 写小方案 → 按本仓库音频栈重写输入路径＋主机测试 → 上机单变因（录音/通话上行一轮）→ 证据入库。与 P0.4 铃声听感可同轮安排，但**分两个变因记录**。

### P5 行动网路（远期；开工前置条件多）

- 现状：未做；`STATUS.md` 缺口 4。**AGENTS §2 禁用 `modem=` 启动参数**，所以本任务开工前必须：另立完整方案＋用户明确同意解除该禁用（参照 `ANDROID-DRIVERS-20261217.md` 第 3 节理由）。
- **注意**：该禁用的理由是「会驱动 SM7325 `mpss.c` 的 K90 路径」，而 SM8750 的 `modem_sm8750.c` 是另一条独立路径、默认关闭（对方 boot-arg 同名但语义不同）。解除禁用时须在方案里写清这条区别，并按本仓库方式接线（boot-arg 名按本仓库惯例），不照搬对方参数。
- 借鉴（清单 #8/#9）：对方 H-165 台账链路（RMTFS→TFTP mcfg→DMS online→UIM→NAS 注册）、WMS 短信、CallKit 注入、双槽 UIM 语义、`wds_rx_recover=1` 测试纪律。
- 边界写死（防夸大）：对方 `data=0` 未实测、非双卡双待、无 VoLTE/VoNR；本仓库即使开工也不得把「双槽可读」写成「双卡可用」。
- 本阶段只做一件事：**把上述借鉴整理成方案草稿供用户评估**，不动代码不上机。

### P6 分区固化＋双系统选单（最后；不可逆）

- 前置：用户对 `/data` 缩容的明确同意＋完整备份（AGENTS §2/§4）。
- 借鉴（清单 #12）：固化时若 `/private/var` 容量紧张，参考对方 APFS 写预留 64 MB→4 MB＋statfs 同步扣减的做法（届时按本仓库规则重写）。
- 本阶段同样只维护参考资料，不动手。

### P7 电池只读电量计（新增；借 `kernel-0104`，风险中等）

- 现状：`battery_readonly=1` 保留中；Android 电量读取未接入 iOS。
- 借鉴：对方 `kernel-0104-battery-sm8750-bq27z561.patch` 是**新增文件** `drivers/board/battery_sm8750.c`，严格只读 TI BQ27Z561@0x55 SBS 寄存器，专门处理了本仓库 §3 的共用汇流排顾虑（每次传输后立即恢复 GPIO52/53 的 TLMM mux，不常驻翻转）；`docs/BATTERY_CHARGING_BRINGUP.md` 把「读取状态」与「充电控制」严格分开（充电控制未实现）。
- 风险分级：**中等**。共用汇流排上还有电荷泵 0x6e、HL7603 0x77，且「开电池才重启」的怀疑未排除——移植前必须先做第 5 节的复位纪录判读，且第一轮只读不写、人在场。
- 步骤：判读先行（排除「开电池才重启」与本驱动的关联）→ 写方案（含只读边界、mux 恢复时序、失败即放弃）→ 用户同意 → `apply_kernel.py`＋主机测试 → 单变因上机（只读一轮）。
- 验收：实机日志级起步（电量读数稳定、无重启）；不碰充电控制。

### P8 自动亮度（新增；逻辑可借，链路需重建，优先级最低）

- 现状：C2 感测器已通（环境光可读），但面板亮度未接自动回路。
- 借鉴：对方 ALS 曲线/滞回/步进逻辑与 host 测试值得抄；但其自动回路依赖 `adsp=1` 的 ssc 链与 `libhakios-brightness.dylib`，本仓库走的是另一条路。
- 风险分级：**低收益、中风险**——§3 明确「不要超过 0x1554 亮度」，自动回路若写错会烧面板/伤眼。**建议排在所有主线之后**，或干脆不做（手动亮度已可用）。
- 步骤：若立项，先只读取证 haotian 的 ALS 硬件位置与现有内核接口，写方案给用户，确认亮度上限保护后再动。

### 不在本方案范围

相机、影片硬解（对方也没有，各自独立方案）；TrollStore 生态（另立）；对方补丁/loader/内存图的**直接套用**（红线）——注意这不排除「新增文件源码搬入＋本仓库接线」的移植方式（见 §0 三层模型），排除的是补丁直接 apply、loader 配置、内存图。

---

## 3. 通用操作规范（每个上机任务都适用）

1. **主机测试**（改动前后都跑）：
   ```sh
   export PATH=/opt/homebrew/bin:$PATH
   for t in launchd-jobs/test_restore_jobs wifi-peach-20261215/test_preflight \
            wifi-peach-20261215/test_read_firmware_fat sensor-wifi/test_apply_kernel \
            persist-var/loader/test_battery_policy persist-var/loader/test_fault_state \
            persist-var/loader/test_boot_safety persist-var/scripts/test_scripts \
            audio/test_audio_mount display-lock/test_preferences; do
     python3 haotian-port/$t.py || echo "失败：$t"
   done
   ```
   内核锚点改动另需「改回旧值会失败」的新测试，并加进 `.github/workflows/kernel.yml`。
2. **载荷与上机**（B 类长测 `--return-after 0`）：
   ```sh
   python3 haotian-port/persist-var/scripts/build_payload.py --workdir WORK --no-verify-inputs \
     --mkpayload haotian-port/persist-var/loader/mkpayload.py --loader-version dsu-batt-ab-03 \
     --kernel kernel-packed --ramdisk ramdisk-combined.apfs --return-after 0 --output WORK/payload.bin

   HAOTIAN_SERIAL=<序号> python3 haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py \
     --image Mu-haotian-dsu-batt-ab-03.img --payload WORK/payload.bin --loader-version dsu-batt-ab-03 \
     --fingerprint f61fa44841707782 --seconds 900 --out WORK/run1
   ```
   漏传 `--fingerprint` 会报 `pinned, aligned DSU metadata not found`（默认值已过时）。
3. **单变因**：一轮只改一个变量；载荷/映像/RAM 盘都记 SHA256 前 8 码。
4. **证据**：`haotian-port/<主题>/evidence/<日期>/`；更新 `STATUS.md` 与 `haotian-port/DRIVERS-20261217.md` 表格后再提交。
5. **崩溃报告**：`read_dsu_apfs.py --fingerprint f61fa44841707782` 从 `/private/var/mobile/Library/Logs/CrashReporter/` 取 `.ips`（参数十六进制、4 KiB 对齐、每次最多 4 MiB，先 `oem dsu demand`）。
6. **结论分级**：`主机测试`→`已编译`→`实机日志`→`用户确认`；没到级不写「已修好」。「DMA 完成」≠ 有声音，「驱动就绪」≠ 能上网。
7. **同一测试失败两次又无新证据**：停下，把日志与两个候选原因交给用户。

---

## 4. 里程碑总表

| 阶段 | 内容 | 证据目标 | 前置 |
|---|---|---|---|
| P0 | 构建硬检查＋判读规则＋打包自查＋四项确认尾巴 | 主机测试／用户确认 | 无 |
| P1 | 蓝牙用户态 `bt=4` | 方案先行；目标用户确认（配对成功） | P0 完成 |
| P2a | 5 GHz 关联验收 | 实机日志→用户确认 | 核对 DBS-skip 补丁在位 |
| P2b | WPA3/SAE＋重连/休眠稳定性 | 方案先行；实机日志→用户确认 | P2a 完成 |
| P3 | 振动 CS40L26A | 方案先行；A/B/C 分档，C 级用户确认 | 用户选定方案；固件/波形缺档按 §5 流程问 |
| P4 | mic 通话上行 | 实机日志→用户确认 | 硬件取证完成 |
| P5 | 行动网路 | 仅方案草稿 | 用户同意解除 `modem=` 禁用（方案须写清 SM7325/SM8750 两条路径的区别） |
| P6 | 分区固化＋双系统选单 | 不可逆操作 | 用户同意 `/data` 缩容＋备份 |
| P7 | 电池只读电量计 | 方案先行；实机日志级（读数稳定无重启） | 复位判读排除关联；用户同意 |
| P8 | 自动亮度 | 优先级最低，可不立项 | ALS 取证；亮度上限保护确认 |

---

## 5. 红线与不做清单

- 只用 `fastboot boot`；不 `flash`/`erase`/`set_active`/分区修改；不 `oem flash_boot`/`logwrite`/`android`/`dsu patch`；`oem dsu varzero`/`varpatch` 须用户明确同意（会清 iOS 资料卷）。
- 保留 `battery_readonly=1`；不开 `touchscreen=`、`sensors_hw_i2c=`、`sensors_probe=`、`sensors_scan=`、`modem=`（P5 解除须另立方案＋用户同意）。P7 电池移植不违反 `battery_readonly=1`（对方驱动严格只读、不写充电限值），但同样须用户同意＋判读先行。
- 不搬运对方补丁、loader 配置、内存图、固件/校准二进制；对方作者自述（5 GHz 已验证、Level C 震动已验收、双卡）一律按「假设」处理，用本仓库轮次取证。**内核新增文件源码可以搬入本仓库树＋重新接线**（§0 三层模型②），这不违反红线；红线只挡补丁直接 apply 与 loader/内存图。
- 不绕过功放/马达保护、不调高增益；第一次出声/振前用户音量最低并在场，异常即 `oem stop`。
- 命中 `DEAD-ENDS.md` 的死路（旧手写 MHI 基线、把 PEACH 当 WCN7850、TDM lane 0、`pcie_ipcr64=1`、盲补 `buf_len`/`m2_no_db`、单独移植 UniXNU QMI MLO 补丁等）不重试，停下交证据。
- 不提交 Apple 档案、厂商固件、本机校准、序号/MAC/token；日志先脱敏。
- 同一时间只有一个 AI 操作手机。

---

## 6. 需要用户决策的事项

1. **P1/P2 的先后**：本方案按 `STATUS.md` 顺序把蓝牙用户态排在 Wi-Fi 深水之前；若更想先补 5 GHz（纯测试轮、成本最低），可先做 P2a。
2. **P3 振动方案**：开工前需用户从方案里选定（固件/波形可能缺档，届时按 AGENTS §5 询问）。
3. **P5 行动网路**：是否立项、是否同意解除 `modem=` 禁用（本方案只出草稿）。
4. **P6 固化**：`/data` 缩容同意与备份，留到最后。
5. **P7 电池**：是否立项（先做复位判读排除「开电池才重启」关联，再决定是否移植只读驱动）。
6. **P8 自动亮度**：是否立项（建议最后或不做；手动亮度已可用）。
7. 本文档与 `haotian-port/OPTIMIZATION-haotian-hakios-20261224.md` 并存：OPTIMIZATION 是「对比结论」，本文件是「执行方案」；是否把本文件提交进仓库（纯文档，可直推 `main`，须先过主机测试）由用户定。