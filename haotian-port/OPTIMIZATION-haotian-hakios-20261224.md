# 参考 soundmidsummer-cloud/haotian-hakios 的后续优化建议（2026-12-24，含分支复核）

复核对象：`https://github.com/soundmidsummer-cloud/haotian-hakios` 全部分支（本机 `.tmp/haotian-hakios-dada-network`，`git ls-remote` 6 个 head）。除注明外，对方结论均为**该仓库自述／代码现状，本机未独立重跑**。

> 上一版只看了 `main`（`4a961bac`，2026-12-15 的网页上传快照，停在 H-145），因此把对方写成「只有内核 bring-up、无 iOS 用户态、无 Wi-Fi、无扬声器」。**该结论只对 `main` 成立，对活跃分支不成立**，本文已按分支更正。

---

## 0. 分支现状（2026-12-24）

| 分支 | HEAD | 日期 | 内容 | 与主线关系 |
|---|---|---|---|---|
| `main` | `4a961bac` | 12-15 | 旧快照：Phase 1–7C Step 2B（H-145） | 与活跃线不同源（非祖先） |
| **`haotian/dada-network`** | **`3a1cf60`** | **12-24 20:26** | **当前最活跃主线**（394 commits）：Phase 8 iOS 26.6.2 `arm64e` 桌面、`metal=2` 60 FPS、双扬声器、震动、触控、Wi-Fi、基带/双卡、短信/电话 UI、麦克风、电池、自动亮度；补丁到 `kernel-0126` | 真正的开发线 |
| `haotian/dada-network-uim-als` | `b4e3233` | 12-23 12:48 | 在 `944f6a0` 上加 1 个 commit：per-slot UIM、SSC/ALS 测试脚本 `scripts/haotian_sensors.py`、Windows 设备测试包、`docs/HAOTIAN_UIM_ALS_TEST.md`；另有 `patches/kernel-0106-haotian-uim-frpc.patch` | 侧分支，**未合入** `dada-network`（两边 0106 补丁不同号） |
| `haotian/phase1-shell-bringup` | `e889a39` | 12-22 11:12 | 同一开发线的较旧指针（比 `dada-network` 少 63 commits） | 活跃线的祖先 |
| `haotian/evidence-h83-h85`、`haotian/legacy-patches` | — | 12-02 | 旧证据/补丁归档 | 历史 |

`dada-network` 相对 `main` 已经远远超前：有 iOS 26 用户态、桌面 60 FPS（`metal=2`）、双扬声器与 Level C 震动真机验收（H-162/H-164，EVIDENCE_LEDGER）、基带 Phase 1–2 真机验收（H-158/H-165：SIM READY、460-1 联通 NR 注册）等。

---

## 1. 作者声称的三项：自动亮度 / Wi-Fi / 双卡，仓库能证实到什么程度

**总前提**：`EVIDENCE_LEDGER.md`、`PORT_STATUS.md`、`docs/` 最后更新停在 **2026-12-22（H-166 / A-32）**；`kernel-0097..0126` 与 `b4e3233` 只有代码/工具 commit，**没有对应的 H/A 台账条目、没有入库真机日志或截图**。新增的 Windows 设备测试包（`scripts/device-test/README.txt`）也明说「日志事件不能代替实际出声、触感、画面和联网测试」。因此三项都只能按「有完整实现 + 主机/CI 测试，真机证据未公开」处理。

### 1.1 自动亮度（ALS）：实现很多，但仓库内仍是「待真机复核」

- **已有实现**（`dada-network`）：`kernel-0103`（ADSP SSC/FastRPC ALS 自动亮度）、`0110`（SM8750 ADSP FastRPC sensors/ALS）、`0112`（TCS3720 raw fallback）、`0114–0126` 连续修复（后置 TCS3408 绑定、`bl_auto`、`CC brightness slider`、`inject_brightness.c` 对 `DisplayBrightness/DisplayBrightnessAuto` 读写、`bl_auto=2` 首个有效光照样本才进自动模式）；`scripts/pack-darwin26-boot.sh` 会改写 TCS3720 的 `display_brightness=0, residuals_enabled=0`。
- **反证/边界**：
  - `docs/ALS_BRINGUP.md` 仍是 12-16 的审计（「haotian 上没有任何一项自动亮度验证通过」），之后未更新。
  - 唯一较新的 `docs/HAOTIAN_UIM_ALS_TEST.md`（只存在于 `uim-als` 分支，12-23）是**测试步骤**，要求依次核对 FastRPC attach → listener → `ambient_light` 发现 → 第一条 ALS 样本 → 遮挡/照亮后的亮度变化；并写明「本次只重试尚未提交的 EAGAIN…**若仍无应答，保留 transport 和 DSP 返回值**」——说明当时仍在排障阶段。
  - 12-24 仍有 `restore SSC ALS`、`fix rear TCS3408 ALS binding`、`ALS boot offset + front raw probe` 等修复 commit（都只有一行标题，没有测试结果）。
- **判定**：自动亮度代码路径已成形，但**仓库没有可复核的「真机通过」记录**；最多到「已实现/已编译，待真机确认」，不能直接写「已正常」。

### 1.2 Wi-Fi：代码最完整，有作者自述 5 GHz 硬件验证，但公开证据缺最后一环

- **已有实现**（`dada-network`）：`0089`（PCIe/MHI/ath12k/`en0`/Apple80211）、`0092`（iOS 26 join 请求解析）、`0093`+`ath12k-station`、`0108`（iOS 26 P21 EVENT_ASSOC_DONE/2272B scan）、`0114/0121/0123/0124/0126`（5 GHz、U-NII-2E regd、VHT160/DFS、DBS/CBC 回退、RSSI/cooldown、Peach v2 scan/dwell 等）；`--wifi-stage 0/1/2/4` 分步开关；固件用 `bd_o2.elf`/`regdb_xiaomi.bin` 方向。
- **已公开的观察记录**（`docs/WIFI_BRINGUP.md`，12-22 更新）：记录了实机轮次「固件加载后首扫 WMI credits 归零、扫描失败并 12 次固件重启」「另一轮能扫描但连接转圈」；随后保留两份 credits、关闭 coex、增加首扫延迟重试等，并给出验证清单（`--wifi-stage 4`：en0 首扫、WPA2 关联、DHCP、网关/DNS/HTTPS、关闭重开再重连）。`docs/DADA_NETWORK.md` 同样只列「真机通过条件」与测试档位（WiFi/Register/Data/Full）。
- **作者自述**：`kernel-0126` 补丁头写「matching our hardware-verified -24 dBm 5745 MHz boot」，即自称 5 GHz 已硬件验证并回退 DBS/CBC 改动；但仓库没有该轮日志、SHA256 或 EVIDENCE 编号。
- **判定**：比我们（目前只验证 WPA2-PSK、2.4/5G 与 WPA3 未验收）走得更深，**5 GHz/Apple80211 iOS 26 路径值得借**；但「Wi-Fi 已正常」在公开仓里只到「代码 + 作者口头/commit 自述 + 待复核」，没有台账级真机证据。

### 1.3 双卡：最容易被夸大，作者自己的文档明确否认「双卡双待」

- **已有实现**：`kernel-0111` 增加 QMI Voice/IMSA/IMSS/GNSS 与 **双槽 UIM 报告**（`cellular_sim2`、`cellular_sim_count`、per-slot `sim_slot_state[2]`）；`0119/0120/0125` 做 Settings/控制中心 UI 与「未就绪 SIM2 状态栏隐藏」；`inject_cellular.m` 里 `isDualSimCapable` 返回 `cellular_sim2 > 0`，状态栏/蜂窝页按 `sim2 == 2` 增加显示。
- **明确边界**：`uim-als` 分支 `docs/HAOTIAN_UIM_ALS_TEST.md` 原文——
  > 「每槽 0 未确认有卡、1 检测到、2 SIM/USIM 已就绪……两张卡的样例是 `0x1206`……**当前只有一条 NAS 信号和数据链路，不能据此显示第二套信号或断言双卡双待**。」
  历史台账 H-165 也只记录到：SLOT 1 READY、SLOT 2 detected、SIM STATE 2、NAS 460-1 注册、`data=0`；VoLTE/VoNR 未实现，`/dev/hakios-voice` 缺失时拨号明确失败。
- **判定**：目前是「双槽 UIM 检测/上报 + 双卡能力 UI」，**不是双卡双待可用**；如果作者说「双卡已正常」，要么指「双槽都能识别/设置页显示」，要么是未入库的最新实机结果，需补日志（两槽 UIM snapshot、是否各有注册/数据、`cellular_sim2/count` sysctl、截图）。

---

## 2. 对上一版「优化建议」的更正

上一版把参考项目当「只有 Shell 的硬件探索」，据此提出的 P1 振动、P2 GPU、P3 蓝牙用户态建议已被该分支甩开/覆盖：

- 振动、双扬声器、`metal=2` 桌面、触控、蓝牙、基带 Phase1–2、短信/电话 UI、麦克风、电池充电、自动亮度、Wi-Fi 5G 他们都已有代码与（部分）真机记录；**不再是我们单向「借对方硬体常量」的局面**，而是可以从其活跃分支借鉴**已落地的实现思路与踩坑结论**。
- 仍成立的部分：对方仍是 `hakios-xnu-kernel@f6255b62` + OpenCore/OpenDuet/XNULoader 体系，**不能迁移基底、不能 cherry-pick 补丁、不能借用其内存图/loader 配置**；我们没有的相机/硬解/TrollStore 对方也没有。

## 3. 更新后的后续建议（按对我们价值排序）

1. **优先研究 `haotian/dada-network` 的 Wi-Fi/Apple80211 5 GHz 结论**：`kernel-0108/0114/0121/0123/0124/0126`、`docs/WIFI_BRINGUP.md` 里的 iOS 26 P21 事件长度（460B/2272B）、VHT160/DFS/regd、DBS/CBC 回退、首扫延迟重试、credits 保留与扫描 dwell；对照我们 `wifi-unixnu` 的 WPA2-only 现状，挑可独立验证的项做单变因轮次。注意把「作者自述已 5 GHz 验证」当作假设，自己重跑取证。
2. **借自动亮度/ALS 的板级落点与语义**：`bl_auto=2`（首个有效样本再进自动）、`inject_brightness.c` 与 `backlight`/CC 联动、`TCS3408/TCS3720` 前后置 ALS 配置与 `scripts/haotian_sensors.py` 的只读抽取方法；用他们的验收清单当我们的测试模板，不照抄补丁。
3. **行动网路缺口可参考 QMI 分层实现**：`modem_sm8750` 的 RMTFS/TFTP/QMI DMS/UIM/NAS/WDS + `kernel-0111` 双槽 UIM/IMS/GNSS 结构、短信 WMS 与 CallKit/SMS 注入；同时牢记他们文档的边界（双卡双待、VoLTE/VoNR、数据实测均未闭环）。若我们短期不碰基带，至少把「双卡」定义写清，避免把「双槽可读」当「双卡可用」。
4. **音频/麦克风/电池尾巴**：他们的 `kernel-0088`（ADSP/AudioReach/CS35L43）、`0113` WCD9395 麦克风、`0104` BQ27Z561 电池、`0107` QTEE/RPMB；我们对应缺口（通话上行、电池/充电）可直接对照其寄存器顺序与踩坑，仍按本仓规则重写并加主机测试。
5. **证据纪律**：`dada-network` 12-23～12-24 的 20 多个 commit 只有一行标题，没有 EVIDENCE/H 编号与产物 SHA，导致「已正常」无法复核。我们的建议正好相反：每个上机结论写清证据级别（主机测试/已编译/实机日志/用户确认）＋产物 SHA256 前 8 码＋日志位置；对作者声称的三项，若要用其结论，先索取/复现对应日志（Wi-Fi：en0 lease/HTTPS；ALS：FastRPC attach→样本→遮挡亮度变化；双卡：两槽 UIM snapshot + 注册/数据证据）。
6. **验收工具借用**：`scripts/device-test` 的 Desktop/WiFi/Register/Data/Full 分档 + 180 s 日志采集 + 温度红线 + 防泄漏提示，可作为我们上机回归模板；其 `HAOTIAN_UIM_ALS_TEST.md` 也是很好的「先写判据再上机」范本。

## 4. Wi-Fi 对比结论（2026-12-24）

| 维度 | 本仓库（B4，`unixnu-wifi/evidence/20261224/device-run-b4-pass.md`） | 对方 `haotian/dada-network`（`kernel-0126`） |
|---|---|---|
| 实机端到端证据 | **实机日志＋用户确认**：WPA2-PSK/CCMP 关联、DHCP、DNS、HTTPS；`22,112 sent / 41,338 received`（约 52.6 MB），`dropped 0`，无 panic，用户确认 Safari 可开网页 | 公开仓**无入库真机日志/证据编号**；`docs/WIFI_BRINGUP.md`（12-22）记录过首扫 credits 归零、12 次固件重开、能扫但连接转圈；最新仅「真机通过条件」；`kernel-0126` 注释自称 5 GHz 5745 MHz「hardware-verified」，无原始日志 |
| 驱动栈 | 完整 UniXNU `Ath12kWifi`（ath12k＋mac80211/cfg80211＋MHI/QRTR/QMI）＋精简核内 WPA2-PSK supplicant；通道表含 5 GHz，ch37 扫描验证 | 自写 `wifi_sm8750.c`＋Linux ath12k（`mk-ath12k-haotian.sh`）＋Apple80211 桥；`--wifi-stage 0/1/2/4` 分步 |
| 5 GHz/高阶特性 | 5 GHz 频道在表中、指定频道扫描通过；**尚未单独验收 5 GHz 关联/联网/VHT/DFS** | 代码更积极：5 GHz U-NII-2E regd、VHT160/DFS、DBS→native hw_mode 回退、P21 2272B scan、RSSI/LQM/cooldown；自称 5745 MHz 已验，缺公开证据 |
| 共同限制 | WPA2-PSK/CCMP 以外（WPA3/SAE、TKIP）未实作；重连/休眠/长时间稳定性未验收 | 同样只面向 WPA2-Personal/CCMP（不支持仅 WPA3）；长稳/重连验收未入库 |

判定：**可验证的「能上网」我们领先**（有完整实机统计与用户确认，对方没有可复核日志）；对方只在 5 GHz/VHT160/DFS/regulatory 等深水区的代码探索上可能领先，但须先补日志才能算「超过」。

## 5. 仍需守住的红线（两仓相同）

- 仅 `fastboot boot` RAM 运行，零分区写入；不写 EFS/NV/`modemst`/`fsg`；不公开身份/密钥/网络地址。
- 不在对方分支与本仓之间搬运内核补丁/loader 地址；本仓仍是 annibale 用户态主线。
- 结论未到「实机日志」或「用户确认」前，不写「已修好/已正常」；对「作者声称」同样只按证据级别引用。
