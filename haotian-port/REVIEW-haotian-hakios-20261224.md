# 对照 soundmidsummer-cloud/haotian-hakios（2026-12-24 检视）

来源：`https://github.com/soundmidsummer-cloud/haotian-hakios`，本机唯读 clone 于 `.tmp/local-inputs/haotian-hakios-ref`，HEAD `4a961bac`（2026-12-15）。`PORT_STATUS.md` 最后更新 2026-12-07（H-145）；12-15 另有未写入验收表的 `patches/kernel-0067-sm8750-scmi-fastchannel-and-adreno8-1100mhz.patch` 与 `tools/mkxpc.c`。

**性质提醒**：以下「他们已验收」均为该仓库自述的实机日志／照片，本次没有独立重跑；只能当作对照与可重现的硬体依据。该专案是 **OpenDuet/OpenCore + `hakios-xnu-kernel@d07af09`（common）的内核／Shell bring-up**，**尚无 iOS 26 SpringBoard、无 Wi-Fi、无实际扬声器播放**；与本仓库 K90/HackiOS + iOS 26.6.2 使用者态的路线不同，不能直接 cherry-pick 补丁。

对照基准：`haotian-port/ANDROID-DRIVERS-20261217.md`、`haotian-port/DRIVERS-20261217.md`、`haotian-port/bluetooth/README.md`、`haotian-port/audio/*`、`haotian-port/synaptics/*` 与现有 K90 内核码。

## 1. 可借用／不可照搬总表

| 部件 | 对方真机依据 | 对我们的价值 | 判定 |
|---|---|---|---|
| **蓝牙 WCN7861（B5）** | `patches/kernel-0031..0036`、H-138..H-141：8 Mbps、PERI 协议、`brh*`/`tmel_peach_20.elf` 韧体、AOSS `wlan_pdc s5f`、`PMK8550 GPIO3 0x0ba` 睡眠时钟、`wcn_sw gpio18/19 func1`、8 路 HPM mode=7 | 补齐我们 B5 目前缺的硬体前置与 WCN7861 冷启动流程；解释为何只改 `gngbt*` 档名可能不会成功 | **可借用**（依我们 K90 驱动 API 重写；不可直接贴 patch） |
| **功放 CS35L43（B3）** | `patch 0028`、H-133：GPIO-I2C `gpio64/65`，B@`0x40`/T@`0x42`，reset `gpio107/108`，IRQ `84/66`，`DEVID=0x35a42 REVID=0xa1`，GPIO107/108 有 EGPIO bit11 要设 APPS bit12 | 提供 T/B 分开确认与硬体读值旁证；提醒 reset 脚 EGPIO ownership | **可借用（仅诊断／旁证）**；对方只有 ID，无播放，不可取代我们的 ADSP/TDM |
| **振动 CS40L26A（未来 C）** | `patches/kernel-0029..0030`、H-134..H-137：I2C `0x43`，PM8550 GPIO1 `SPMI 0x188 ch608`，`0x13020` mailbox，130 Hz / 200 ms ROM buzz，软关断 HIBERNATION | 我们目前只有关掉 K90 PMIH 升压、没有 CS40L26 驱动；对方寄存器与流程可作移植参考 | **可借用设计**，需移植到 `annibale` API；不可直接套用 |
| **触控 S3910** | `patch 0008`、H-115..H-117：`S3910VA0A0-15.20`、`build 4432581`、GPIO32–35（EGPIO bit12）、reset161/irq162/AVDD114、IOVDD、3 指 559 帧 0 错 | 交叉确认我们的脚位／EGPIO 做法；我们的触控已在 iOS 26 实机可用 | **只作旁证、不替换** |
| **Wi-Fi / B4** | `DRIVER_AUDIT`：Wi-Fi「未实现」；只有 `pcie@1c00000`、`0000:01:00.0`、`0x110e`、`wlan_en=gpio16` | 确认晶片命名 WCN7861/Peach v2 与 `0x0ba`/AOSS 等供电背景；没有任何 ath12k/MHI 代码可借 | **无可用代码**；不影响我们完整 UniXNU Ath12kWifi 计划 |
| **TZ / GPIO / 记忆体安全** | `DRIVER_AUDIT`、`HARDWARE_MATRIX`、`board.dts`：保留脚位 `36..39,48..51,74`；`trust_ui_vm_region` 0xF3800000；主 TLMM `0x0f100000`；`lpi_pinctrl 0x07760000` | 保留脚位与我们文件完全一致；EGPIO_APPS bit12 规则值得加入检查；记忆体布局是他们 OpenCore loader 特有 | **安全规则可借用**；**记忆体／loader 设定不可照搬** |
| **整体基底** | `upstream.lock`：`hakios-xnu-kernel@d07af09`、`xnu-opencore@4a434f8`；OpenLaunchd Shell；无 iOS 26 使用者态 | 硬体实证与寄存器参考价值高；无 Apple80211／ath12k／Wi-Fi | **不可当成我们 B4 的解法** |

## 2. 蓝牙（B5）：最值得借用，且暴露我们现有路径缺口

### 2.1 对方真机结论（H-138..H-141）

- 硬体：Qualcomm FastConnect 7900 / **WCN7861 / Peach v2**，`soc_id=0x40210200`、`product=0x21`、`rom=0x200`、`patch 0x6d50→0x80ab`、`hci=14/lmp=14`、`mfr=0x1d`，PCI ID `0x110e`。
- 供电与时钟前提：
  - `BT_EN = PM8550VE_F GPIO3`（SPMI `0x58a`），需切 `VIN-1`（`DIG_VIN_CTL 0x41=1`）、`DIG_PULL_CTL 0x42=5`。
  - `PMK8550 GPIO3`（SPMI `0x0ba`, ch 601, owner=0）提供 **32.768 kHz `alt_sleep_clk`**；不打开它，WCN7861 AON 第一次 idle 就卡死。
  - `wcn_sw_ctrl/wcn_sw`：TLMM GPIO18/19 切 `func 1`。
  - AOSS QMP（`0x0c300000`）+ IPCC（`0x00406000`）送 4 条 `wlan_pdc s5f`（`s5f.m`/`s5f.v` enable、`upval/dwnval 876`），8 路 RPMh 供电设 `HPM mode=7`。
  - 时序：`WLAN_EN(gpio16)=0` 时 `BT_EN low 150 ms`，`WLAN_EN=1` 时 `low 55 ms`；拉高后等待 `sw-ctrl` 再 settle 150 ms（对照他们 patch 0033/0034）。
- 冷启动协议：WCN7861 冷复位后 UART 在 **PERI（Peripheral Controller）**，不是标准 H4：
  1. `0xFD` → 等 `0xFC`；
  2. PERI 命令（TX `0x31` / RX `0x34`）`GET_VERSION`、`ARBITRATE`；
  3. 切 8 Mbps（`128 MHz GPLL0_MAIN * 16/75`, div 1；`SE_UART_MANUAL_RFR = SE(0x2ac) = 0x80000002` 再切速、之后归 0）；
  4. 下载 `brhperifw20.tlv`（19,884 B）、`brhperinv20.bin`（741 B）→ PERI reset → `tmel_peach_20.elf`（56,752 B）→ `ACTIVATE BT`；
  5. 标准 EDL/H4：`brhbtfw20.tlv`（227,932 B）、`brhbtnv20.bin`（13,439 B，动态 patch tag 2/17/27）→ `HCI_Reset` → 读版本／BD_ADDR。
- 最后只是在他们自己的 `hakios` 核心注册 `BoardBluetooth`，**没有验证 iOS 26 `bluetoothd` 实际扫描／音讯**。

### 2.2 对照我们目前的 B5

已具备且与对方一致：

- `mhi_pcie_power.c` 已有 `sleep_clock_pin`（`0x0ba`，`0x41=0,0x42=5,0x45=1,0x40=1,0x44=2,0x46=0x80`）、`bt_en_pin`（`0x58a`, `0x41=1`, `0x42=5`, `0x44=0x80`）与 `bt_en_pin_low`；PDC `s5f 876` 4 条讯息也已按 haotian 加入；`pcie_smps_hpm` 控制切换型 HPM。
- `annibale_bt_uart.c` 的 `SE_UART_MANUAL_RFR` 已是 `0x2ac`；`packing()` 算出的 `TX_PACK0 = 0x0004380e`、`TX_PACK1 = 0x000c3e0e` 与对方修正值一致。
- `bluetooth/apply_kernel.py` 目前只改：`gngbtfw`/`gngbtnv` 档名、ELF rampatch、切速前给 peripheral 一封 `0xfd + 0x31...` 包；**只是 WCN7860/既有 K90 H4 流程的小改，没有 PERI 启动、没有 8 Mbps、没有 `brhperifw/inv`、没有 `tmel_peach_20.elf`、没有 `ACTIVATE BT`**。

明确缺口／待验证（不可直接说 B5 已万事俱备）：

1. **韧体档名可能拿错槽**：我们的 `bluetooth/README.md` 写从 `bluetooth_b` 取 `gngbtfw20.mbn`／`gngbtnv20.*`；但 AGENTS §6 说手机目前活动槽是 `_a`，对方 Android 实机看到的是 `brhbtfw20.{tlv,mbn}`／`brhbtnv20.*` + `brhperifw20.tlv`／`brhperinv20.bin` + `tmel_peach_20.elf`。**下一次接手机先只读列出 `bluetooth_a` 与 `bluetooth_b` 的 `/image` 实际档名**，确认我们手上是哪一套；不要沿用旧文件的 `_b` 假设。
2. **PERI 冷启动路径**：若实机是 `brh*`/PERI，目前的 `gng*` + H4 路径几乎肯定不会成功；需要把 PERI wake/GET_VERSION/ARBITRATE/8 Mbps/PERI fw/TME-L/ACTIVATE BT 流程移植进 `annibale_bt_hci.c`/`annibale_bt_uart.c`（可借对方流程与封包，但由我们重写，并加主机模拟测试），或先确认 `gng*` 是否真的是 `_a` 的另一套可用韧体。
3. **开机参数没打开前置**：`build_payload.py --wifi --bt 3` 目前只加 `pcie=10 pcie_power=1 ... pcie_bt_en=1 bt=3`，**没有 `pcie_sleep_clock=board`、`pcie_smps_hpm=1`、`pcie_aop_pdc=1`**。所以现有 `mhi_pcie_power.c` 的睡眠时钟、HPM、haotian PDC 在 B5 轮次都不会启用。建议在 B5 轮次的 cmdline 加上这三个（且把它们列入 `preflight` 的 haotian BT 必备检查／主机测试），先单一变因上机；不要一次同时改驱动与时序。
4. **BT_EN 时序与 WLAN_EN 关系**：我们的 `mhi_pcie_power.c` 是 `BT_EN low 20 ms → high`，之后才把 `WLAN_EN` 拉高；对方实机是依 `WLAN_EN` 状态 `low 150/55 ms` → high → 等 `sw-ctrl` → settle 150 ms。两者可能因 K90 流程不同，但 haotian WCN7861 的 AON 时序应以对方 log 为准，先核对再改；不要把我们的 `pcie=10` 共用流程直接当无条件等价。
5. **GPIO18/19 功能**：我们 `mhi_pcie_power.c` 只在结尾读 `PIN_IO(18/19)`，**没有像对方在 PERI 前把 GPIO18/19 切 `func 1`**；若 B5 开启后 `sw-ctrl` 不起来，这是下一个明确候选。
6. **8 Mbps 能力**：我们 `annibale_bt_uart_set_baud` 只支援 `115200`/`3000000`；对方 WCN7861 路径固定用 8 Mbps（`128 MHz GPLL0_MAIN*16/75`, div 1）。若要跟对方一致，需要扩充时钟与 divider 设定与 `rx_depth`/watermark（对方 0036 把 PERI `RFR watermark gap=4`, `STALE=220`，且手动 RFR 用 `0x2ac` 不是 `0x254`）。
7. **抽取方式**：对方有 `bt_host`/IBS/Skywalk 的 IOKit 注册；我们已有 `annibale_bt_ios.c` + iOS `bluetoothd` 路径，不能把对方 `BoardBluetooth` 搬过来，只需借硬体／韧体／协议层。

## 3. 功放 CS35L43（B3）

- 对方硬体探测（H-133）：
  - I2C `i2c@980000`，GPIO64 SDA / GPIO65 SCL，100 kHz GPIO bit-bang open-drain。
  - Bottom `0x40`（reset GPIO107，IRQ GPIO84）；Top `0x42`（reset GPIO108，IRQ GPIO66）；haptic `0x43`（IRQ GPIO197）。
  - GPIO107/108 有 `EGPIO_PRESENT BIT(11)`，要设 `EGPIO_APPS BIT(12)` 才由 APSS 控制；读出两颗 `DEVID=0x35a42`、`REVID=0xa1`、`FABID=0x69`（他们的注释写 `0x35a43`，实际 log 是 `0x35a42`）。
  - 他们的 driver 只做到功放 ID 探测与干净 restore；**没有 ADSP/TDM/实际播放**，也没有证实 T/B 有声。
- 我们的现状：`ROOTCAUSE-LANE-20261217.md` 已指出 TDM 应走 lane 1 / GPIO124，且 B3 已有测试音可闻；我们在声音路径上远比对方完整。
- 可借用：
  1. 把 GPIO64/65、107/108、84/66 的 **EGPIO_APPS ownership** 列入我们音讯驱动的检查；如果目前 reset/GPIO 只写一般 CFG，可能在某些状态被 TZ/其他 owner 挡下。我们的 `ANDROID-DRIVERS` 第 3、4 节只记录 reset 107/108、lane1 122/124，没有 EGPIO_APPS 提醒，值得补入安全注意事项。
  2. 对方唯读 I2C probe 可作为「T/B 分开确认」前的硬体诊断：若某一颗读不到或 reset 不生效，就不要先怀疑 TDM 路径。
  3. 不可照搬：对方 bit-bang I2C 与 `cs35l43.c` 只做 ID；不可把他们的 GPIO I2C 换进我们已验证的 ADSP/HALO/TDM 播放链。

## 4. 触控 S3910

- 对方（H-115..H-117）：`S3910VA0A0-15.20`、`build 4432581`、`1439×3199`、GPIO32–35 需 `EGPIO_APPS BIT(12)`、reset 161 / irq 162 / AVDD 114、3 指并发 559 帧 0 错；quiesce 完整恢复供电、投票与脚位。
- 我们：`synaptics/README.md` 与 `PROGRESS.md` 已用相同 GPIO32–35、EGPIO_APPS、RESET161/IRQ162/AVDD114，且 B2 已由用户确认 iOS 26 上拖曳／绘图正常。
- 两点差异：
  - IOVDD：我们用 `ldob12 = 0x40b00`（设备已工作）；对方 patch 测试写 `LDOB12_ADDR 0x00040c00`（cmd-db 对照）。**保留我们实机验证过的 `0x40b00`，不要照抄 `0x40c00`**；若未来要查，先只读 `/sys/.../cmd_db` 对照。
  - 对方有 Mode-0 GPIO SPI fallback（GENI FIFO 被停用时）；我们的 loader/driver 已用自己方式解掉；不需要换。
- 结论：只借「多人验证同一组脚位/时钟与 EGPIO 规则」；不搬 `drivers/board/synaptics.c`。

## 5. 振动 CS40L26A（后续 C 任务）

对方是目前所见唯一在 haotian 真机打通的 CS40L26A 参考：

- I2C `0x43`（与功放同 bus `gpio64/65`），`irq=gpio197`，reset `PM8550 GPIO1`（SPMI `0x188`, ch 608, owner=0）；`f0-default=0x208000`（130 Hz）。
- 流程：SPMI v7 写通道拉高 PM8550 GPIO1 → `0x40a260/0xa1` 应答 → `HALO_STATE 0x02800fa8`、`F0_OTP 0x02802128` 写 `0x00208000`、`BUZZ_FREQ 0x02807008=130`、`BUZZ_LEVEL 0x0280700c=0x48`、`BUZZ_DUR 0x02807010=50`（×4 ms=200 ms）、ROM mailbox `0x13020`：`PREVENT_HIBERNATION 0x02000003`、`BUZZ_PLAY 0x01800080`、`PAUSE 0x05000000`、`ALLOW_HIBERNATION 0x02000004`；结束前 `delay 20 ms` 软关断避免啪声；最后 restore PM8550 GPIO1。
- 可借用：寄存器／流程／电气前置；**不可照搬**：对方 `cs35l43.c` 依赖他们 `hakios` 的 `spmi.h`、`tlmm.h`、GPIO-I2C 与单一 `drivers/board` 框架。要在我们 `annibale` 驱动模型另写（先做方案再上机，先只读探测 owner/type 与 DEVID，再短振动）。
- 安全：写 SPMI 前检查 owner/slave/type；结束 restore 原 GPIO1/供电；我们的 `haptics/apply_kernel.py` 目前只负责 haotian 不启用 K90 PMIH boost，不能把此参考当成已移植。

## 6. Wi-Fi（B4）与其他硬体对照

- 对方 `DRIVER_AUDIT.md` 明写 Wi‑Fi 未实现，只有 `pcie@1c00000`、`0000:01:00.0`、PCI ID `0x110e`、`wlan_en=gpio16`。
- 有帮助的旁证：
  - 他们把同一颗晶片叫 **WCN7861 / Peach v2 / FastConnect 7900**；我们叫 WCN7860/PEACH；PCI ID 都是 `0x110e`，且共享 `tmel_peach_20.elf`。文件与新 `Ath12kWifi` 测试可同时写两个名字避免混淆。
  - 他们 BT 侧使用的 AOSS QMP/IPCC `wlan_pdc s5f` 4 条讯息、`s5f` 876 mV、`PMK8550 GPIO3 0x0ba` 32 kHz、`wcn_sw gpio18/19 func1` 与我们 `mhi_pcie_power.c` / `sensor-wifi` 的 haotian 电源表一致；可视为第二次独立确认，不是新解法。
- 他们没有 MHI/QRTR/QMI/ath12k 实作；因此 **B4 仍照 `haotian-port/wifi-unixnu/PLAN-20261224.md` 走完整 UniXNU Ath12kWifi**，不需要因这个 repo 改变方案。

## 7. TZ / GPIO / 记忆体安全

- 双方一致：`gpios-reserved = <36..39, 48..51, 74>` 不可由 AP 触碰；我们 `ANDROID-DRIVERS` 第 3 节已列。任何新驱动（包括从对方概念移植的触控／蓝牙／音讯／振动）都要先避开。
- 对方新增且我们文件缺乏的规则：**SM8750 部分脚位有 `EGPIO_PRESENT BIT(11)`，需要 `EGPIO_APPS BIT(12)` 才会由 APSS TLMM 接管**（他们已验证 GPIO32–35、107/108）。我们触控已实作，音讯 reset 107/108 及未来震动 PM8550 GPIO 需比照；若不确定，先只读 pinmux 并保留高位，不要清掉。
- 主 TLMM `0x0f100000`、GCC `0x00100000`、`lpi_pinctrl 0x07760000` 是音讯岛不是主 TLMM：我们已有 `ANDROID-DRIVERS`/`synaptics` 实机依据；可交叉引用，不要因此改已工作的 loader 位址。
- `trust_ui_vm_region` 0xF3800000／payload 移到 `0xB9000000` 是他们 **OpenDuet/OpenCore loader** 的配置；我们 DSU loader 的内存图已由 `MemoryMapLib.c` 与 B1 2×900 s 实机验证，**不可照搬位址**。
- 效能/相容：对方没有 iOS 26 使用者态，不能借用其 `BoardBluetooth`/`BoardGPU`/`OpenLaunchd` 设计来改我们的 RAM 盘；我们的 B1/B2 已通过，保持不动。

## 8. 建议下一步（不先改手机）

1. **B5 上机前先做只读盘点**（需手机接线，唯读）：
   - `read_firmware_fat.py --partition bluetooth_a --serial xnuloader --loader-version dsu-batt-ab-03 --list /image` 与 `bluetooth_b` 对照，确认 `gng*` vs `brh*/peri*` 实际存在哪一套。
   - 目前 `build_payload.py --wifi --bt` 的 cmdline 先加 `pcie_sleep_clock=board pcie_smps_hpm=1 pcie_aop_pdc=1`（并补 `preflight`／主机测试的 haotian BT 必备旗标），再跑一轮 `bt=3`；不要和驱动改动绑在同一轮。
2. **B5 驱动计划修正**：
   - 若盘点确认是 `brh*`/PERI：把 PERI 启动、8 Mbps、`brhperifw/inv`、`tmel_peach_20.elf`、`ACTIVATE BT`、`brhbtfw/NVM` 移植列入 `bluetooth/README.md` 与补丁/主机模拟测试，取代目前只有 `gng*`+H4 的假设。
   - 若确认 `gng*` 可用：仍应先开睡眠时钟／HPM／PDC、`wcn_sw gpio18/19 func1`、BT_EN 时序（25→150/55 ms 等）逐项验证，不要一次全改。
3. **B3 收尾**：把 EGPIO_APPS bit12 是否已在音讯 reset 107/108 路径保留列入检查；用对方 GPIO64/65→0x40/0x42 probe 作 T/B 分开确认的旁证；不改已出声的播放入口。
4. **C 震动**：先写 CS40L26A 移植方案（SPMI owner/type 检查、唯读 probe、短振动、restore、安全停止），采对方寄存器与流程，不直接贴 `cs35l34.c`。
5. **B4**：此仓库不提供 Wi‑Fi 解法，维持 `PLAN-20261224.md`（UniXNU Ath12kWifi），不引入 OpenCore/loader 变更。
