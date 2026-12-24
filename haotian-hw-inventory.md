# haotian 板级硬件清单（实机读取，2026-12-07）

> 来源：`adb -s 192.168.X.210` + `su`（KernelSU，`u:r:ksu:s0`）
> 用途：作为 `annibale-hw-map.md` 的对位文档，移植时逐项替换/核对。

---

## 1. 平台与引导

| 项 | 值 |
|---|---|
| DTB model | `Qualcomm Technologies, Inc. Haotian based on SM8750` |
| compatible | `qcom,sun-mtp` / `qcom,sun` / `qcom,sunp-mtp` / `qcom,sunp` / `qcom,mtp` |
| SoC | SM8750，`machine=SUN`，`soc_id=618`，`revision=2.0`，`sku=SUN-2-AB`，`chip_family=0x96` |
| hw_platform | MTP，`hwid.hwid_value=589824`，`hwid.project=1`（`build_adc=39334`，`project_adc=13078`） |
| 序列号 | `（已隐去）` |
| 系统 | HyperOS 4.0（V816）/ Android 17 / SDK 37 / `OS4.0.4.0.XOBCNXM` |

**引导状态（重要）**

- `ro.boot.verifiedbootstate = orange`、`ro.boot.flash.locked = 0`、`ro.boot.vbmeta.device_state = unlocked`
  → **bootloader 已解锁**，不需要再等社区等级，可以直接 `fastboot flash/boot`。
- 已有 KernelSU root（`su -c` 直接拿 uid=0，context `u:r:ksu:s0`）→ 板级普查可以随时做。
- **`kvm-arm.mode=protected` + 存在 `hyp_a` / `hyp_b` / `vm-bootsys_a` / `vm-persist` 分区**
  → ABL 会拉起 Gunyah hypervisor，Android 以 pKVM 受保护 VM 运行。**XNU 移植必须先决定异常级别策略**：是在 UEFI 里关掉 hyp 让 XNU 跑 EL1，还是让 XNU 以 EL2 接管。这是 dada/K90 都没有的额外变量，建议第一优先确认。

## 2. 分区（关键项）

| 分区 | 大小 | 说明 |
|---|---:|---|
| `xbl_a` / `xbl_b` | 8 MiB | 引导链第一级 |
| `abl_a` / `abl_b` | 8 MiB | Qualcomm ABL（含 UEFI 环境） |
| `uefi_a` / `uefi_b` | 5 MiB | **独立的 UEFI 分区，`uefi-haotian` 有现成落点** |
| `boot_a` / `boot_b` | 96 MiB | Android 内核；XNU 载荷可临时从这里起，或另开分区 |
| `oops` | 16 MiB | mtdoops 用的 oops 落盘区 —— **可改造成 XNU 早期日志环** |
| `super` | 11.0 GiB | 动态分区（system/vendor/odm…） |
| `userdata` | 478 GiB | 双系统时从这里划 iOS 系统盘 + 数据盘 |
| `hyp_a` / `hyp_b` | — | Gunyah hypervisor |
| `vm-bootsys_a` / `vm-persist` | — | pKVM 的 VM 镜像，佐证 hyp 常开 |

> 对照 K90：K90 的 iOS 系统盘是 `darwin`（16 GiB）+ `darwin_var`（约 104 GiB）。haotian 的 `userdata` 有 478 GiB，空间不成问题，但要重做 GPT（主备两份都要改，CRC 会变）。

## 3. 显示

| 项 | 值 |
|---|---|
| 分辨率 / 密度 | 1440×3200 / 600 dpi |
| DSI 模式 | command mode + DSC：`msm_drm.dsi_display0=qcom,mdss_dsi_o2_42_02_0a_dsc_cmd` |
| 面板标识 | `panel_cell_id=（已隐去）`，`panel_build_id=Pc6`，`oled_wp=（已隐去）` |
| 背光节点 | `/sys/class/backlight/panel0-backlight`（`max_brightness` 受 SELinux 保护，root 可读） |
| DRM | `card0-DSI-1`、`sde-crtc-0..7`（8 个 LM）、`card0-DP-1` |

**与 K90 的差异**：K90 是 1206×2622 120 Hz；haotian 是 1440×3200。DSI 时序、DSC 参数、DPU 的 LM/混音配置、亮度曲线全部要重算，`o2_42_02_0a` 这套 panel 初始化序列必须从 Android 侧逆向或用面板厂 spec 重建。

## 4. 输入

| 项 | 值 |
|---|---|
| 触控 | **Synaptics TCM over SPI**（`spi2.0` → `synaptics,tcm-spi`），输入节点 `Xiaomi_Touch_Input_0` |
| 按键 | `gpio-keys`、`pmic_pwrkey`、`pmic_resin`（+ 各 bark 变体） |
| 触觉 | **CS40L26A**（I2C `0-0043`），输入节点 `cs40l26_input` |
| 其他 SPI | `spi0.0 = xiaomi_rsmc`、`spi1.0 = ir-spi`（红外） |

**与 K90 的差异**：K90 的触觉是 NXP TFA9866 那一路，haotian 是 Cirrus CS40L26A → CoreHaptics 波形驱动要重写，`ro-haptic-*` 那几篇分析不能直接套。Synaptics TCM 的 SPI 协议本身是公开且文档化的，这块比触控 IC 私有协议好办。

## 5. 音频

| 器件 | 位置 |
|---|---|
| Codec | **WCD939X**（I2C `6-000e`），电源域 `wcd939x-codec-cdc-vdd-*` |
| 扬声器功放 | **CS35L43 ×2**（I2C `0-0040` / `0-0042`） |
| 声卡 | `sun-mtp-snd-card`，Headset Jack / Button Jack 两个输入节点 |
| USB 耳机开关 | `fsa4480-i2c`（`6-0042`） |

**好消息**：`WCD939X + CS35L43` 与 K90/dada 是同一套组合，AudioReach 拓扑和功放驱动可以大比例复用——这是 haotian 上最容易"抄到手"的一块。

## 6. 电源与充电

| 器件 | 位置 | 说明 |
|---|---|---|
| 电量计 | **BQ27Z561**（`7-0055`） | 与 K90 **完全相同**，驱动可复用 |
| 充电 IC | **SC8585**（`7-006e`） | 与 K90 不同，需重写 |
| 其他 | `hl7603`（`7-0077`）、`wl2868c`（`1-002f`，相机 PMIC） | |
| PMIC 通道 | `glink-i2c` → `9-003b/68/69` | 走 pmic_glink，不是直连 SPMI |
| 电源类 | `battery`、`usb`、`wireless`（无线充）、`ucsi-source-psy`（USB-C PD） | |

`fuelgauge_ic` 的 dmesg 里有 `temperature out of range: -2730` 和 `cksum/t_len err` 的告警，说明电量计通信在本机偶发异常——移植时别把这类噪声当成自己的 bug。

## 7. 无线、相机、其他

| 项 | 值 |
|---|---|
| Wi-Fi/BT | `cnss-peach`（`b0000000.qcom,cnss-peach-*` 电源域）、`wlan0` / `p2p0` / `wifi-aware0` |
| NFC | `st21nfc`（`5-0008`） |
| 存储 | UFS `KLUFG4NHHB-F0G1`，固件 `1700` |
| 相机 | 两组 sensor（`2-003d`、`3-0010`）+ 双 EEPROM + `cam-i2c-actuator`，PMIC `wl2868c` |
| 无线充 | `wireless` power_supply 存在 |

**与 K90 的差异**：Cnss "peach" 代次与 K90 的 ath12k 路径不同，Wi-Fi 固件加载与 PCIe 枚举要重新走一遍；相机模组（主摄 + 潜望长焦）完全不同。

## 8. 串口（写驱动用）

| 项 | 值 |
|---|---|
| SE 物理基址 | **`0x00A9C000` – `0x00A9FFFF`**（`a9c000.qcom,qup_uart se_phys`，16 KiB） |
| 中断 | `/proc/interrupts`：`GICv3 611 Level`（即 hwirq 579），驱动名 `qcom_geni_serial_uart0` |
| 同族 QUP 基址 | `0x008C0000`（qupv3_2）、`0x009C0000`（qupv3_i2c）、`0x00AC0000`（qupv3_1 包装器） |
| 其他串口实例 | `msm_serial_geni0`（GIC 493）、`geni5`（GIC 395） |
| 参数 | 115200 8N1，无流控 |

**注意**：Android 侧 `console=ttynull`，说明这个 SE 虽然被 probe 了，但**没有接进日志系统**——大概率板子上没有对外引出。要真串口，先要找到测试点/焊盘；否则走下面的替代方案。

**推荐替代（比色带强得多）**：`oops` 分区有 16 MiB，且 `mtdoops` + `block2mtd` 已经在用它。可以让 loader / 早期 XNU 把 `cnputc` 同时写进这块 MTD 环，panic 后重启回 Android，用 `dd` 读出来——信息量等于串口，代价只是多一次重启。

**驱动写法**：GENI UART 是 QUPv3 的一个 SE 实例，寄存器手册在 Linux 的 `drivers/soc/qcom/qcom-geni-se.c`（GENI 通用初始化：FORCE_DEFAULT / CGC / 输出控制 / 时钟选择）和 `drivers/tty/serial/qcom_geni_serial.c`（UART 专用：串口控制、FIFO、中断）里就是全部答案。社区这批项目全部是"照 Linux 的公开寄存器描述重写成 IOKit"的路子，你照抄这条路径即可。先做轮询 TX（不依赖中断、不依赖 GIC），能打印就等于打通了 early boot 的观测能力。

## 9. 与 K90 / dada 的复用矩阵

| 部件 | 可复用度 | 说明 |
|---|---|---|
| 平台初始化（时钟、SCMI、PSCI、GPU 上电） | 高 | 同 SM8750 |
| 电量计 BQ27Z561 | **直接复用** | 同型号同地址 |
| Codec WCD939X + CS35L43×2 | 高 | 同组合 |
| UFS 控制器 / GPT 处理 | 高 | 同平台，只需换 LUN 与分区布局 |
| UART / console | 中 | 同 GENI 控制器，换基址与 IRQ |
| 触控 | 低 | Synaptics TCM ≠ K90 方案 |
| 显示面板 | **重写** | 1440×3200 + 不同 DSC 与初始化序列 |
| 充电 SC8585 | 低 | 与 K90 不同 |
| 触觉 CS40L26A | 低 | 需按 Cirrus 波形重标 |
| Wi-Fi/BT（cnss-peach） | 低-中 | 代次不同，固件与 PCIe 路径要重走 |
| 相机 | **重写** | 主摄 + 潜望长焦模组不同 |
| Gunyah / pKVM | **新增变量** | 需先定异常级别策略 |
