# Android 原厂驱动对照：改之前先看这里（2026-12-17）

移植的内核来自 Redmi K90（代号 annibale，小米内部 P11）。它和 haotian（小米 15 Pro，内部代号 **O2**）同是 SM8750，但外围硬体、电池、面板、板级档案都不同。
**没有在原厂资料里查到 haotian 的值之前，不要沿用 K90 的值，也不要猜。**

本文是读原始码和设备树的结果，没有在手机上验证。「推断」另外标明。

## 1. 去哪里查

依可信度排序：

| 顺序 | 来源 | 能回答什么 |
|---|---|---|
| 1 | 仓库的 `haotian.dtb`（从这台手机取出） | 脚位、电压、位址、电流上限、面板指令。`dtc -I dtb -O dts haotian.dtb` |
| 2 | 小米官方原始码，分支 `dada-v-oss`，提交说明写明适用小米 15 和 15 Pro | 驱动的实际流程、档名、顺序 |
| 3 | 同分支名 `annibale-w-oss` 的 K90 官方原始码 | 判断某个值是 K90 专用还是平台共用 |
| 4 | `anfishes/XiaoMi15pro-Mainline`（同一机型的主线 Linux） | 已在这个机型上跑通的做法 |
| 5 | 一加 SM8750 模组原始码 | 小米没公开的高通驱动（蓝牙供电、显示） |

```sh
git clone --depth 1 -b dada-v-oss https://github.com/MiCode/Xiaomi_Kernel_OpenSource          # afb5a488
git clone --depth 1 -b dada-v-oss https://github.com/MiCode/kernel_devicetree                 # 233bd52e，看 qcom/haotian-*.dtsi
git clone --depth 1 -b dada-v-oss https://github.com/MiCode/vendor_qcom_opensource_wlan       # 0e5909a0，Wi-Fi 在 platform/cnss2
git clone --depth 1 -b annibale-w-oss https://github.com/MiCode/kernel_devicetree k90-devicetree
```

小米没有公开 haotian 的触控、充电（MCA）、音讯和面板驱动。这些只能靠设备树、主线移植和手机日志。
官方分支是 Android 15 时期的，手机现在是更新的系统；两者不同时以手机上的 `haotian.dtb` 为准。

## 2. 已确认不同，程式还没改

| # | 项目 | 现在的程式 | 原厂 haotian | 后果 | 建议改法 |
|---|---|---|---|---|---|
| 1 | Wi-Fi 板级资料 | `bdwlan.elf`，找不到用 `bd_p81.elf` | **`bd_o2.elf`**（国行；国际版 `bd_o2gl.elf`） | `bdwlan.elf` 是高通参考板，`bd_p81.elf` 是别的机型；天线和功率参数不对 | 不改程式也行：把 `bd_o2.elf` 以 `bdwlan.elf` 的名字放进 `fw/` |
| 2 | Wi-Fi 监管资料库 | `regdb.bin` | **`regdb_xiaomi.bin`** | 频道和功率规则不同 | 以 `regdb.bin` 的名字放进 `fw/` |
| 3 | 萤幕亮度上限 | `0x1a5e`（6750），开机第一笔就写这个值 | 一般上限 **`0x1554`**（5460），再往上是高亮模式 | 一开机就在高亮范围：耗电、发热、加速老化 | `MiniFramebufferDCS.inc` 和 `MiniAppleARMBacklight.cpp` 的上限在 `fb_haotian=1` 时改为 `0x1554`，下限 5 改为 `0x0f` |
| 4 | 手电筒 | 最大 125 mA | `torch_0` 上限 **100 mA** | 超过原厂上限 | 启动参数加 `torch_ma=100` |
| 5 | 麦克风 | K90 的数位麦克风路径，会驱动 GPIO182、183 | 有 WCD939x codec；GPIO182 是卫星通讯天线切换 | App 一开麦克风就会动到无关脚位，也收不到声音（推断） | 先不测录音；要做时依 WCD939x 重写 |
| 6 | 相机 | K90 的感光元件与供电顺序 | 感光元件不同 | 打开相机 App 会用错的顺序上电 | 移植相机前加 `cam=0` |
| 7 | Wi-Fi MHI/IPCR（候选 2 核对，2026-12-24） | 手写 MHI 寄存器（`mhi_pcie_fw.c`） | MiCode `cnss2/pci.c` 的 `cnss_mhi_channels_no_diag`：IPCR 20/21 深度 64、`buf_len=0x8000`、`event_ring=1`、`MHI_DB_BRST_DISABLE`、`ee_mask=0x4`、`m2_no_db=true` | 固件在 37.264 s 固定点 `SYS_ERR`（EE=3 RDDM，`ERRDBG2/3=0xcafecace`），`channel 20: no answer` | **逐项核对已等价满足，不猜改内核**：`IPCR_BUFFER=0x8000`、`erindex=1`、`chcfg=1|2<<8`（burst off）、step 7 确认 EE=2 才启动（等价 `ee_mask=0x4`）、`pcie_ipcr64=1` 已实机验证 64 深度无效；`m2_no_db` 为 Linux `struct mhi_controller` 栏位，本手写实现无对应且设备未进 M2。待取 RDDM 转储／对比 K90 成功日志再定位固件端断言 |

第 1、2 项的依据：`cnss2/qmi.c` 的 `cnss_get_bdf_file_name()`。韧体回报板号 `0xff` 时，小米按机型代号选档；O2 就是 haotian（面板 `o2_42_02_0a`、设备树注解「O2 changed to use one cp」都对得上）。
手机上可以直接确认，见第 6 节。如果韧体回报的不是 `0xff`，档名是 `bdwlan.eXX`，以日志为准。

## 3. 高风险：不要这样做

- **不要拿掉 `battery_readonly=1`。** 拿掉后内核会开始向 ADSP 写充电限值，而那张表是照 K90 的电池写的：温度分区、充电电压、截止电流都和 haotian 不同，设计容量是 7040 对 5300。
- **电量计的 I2C 是共用汇流排。** QUP1 SE5（GPIO52/53）在设备树标为 `qcom,shared`，Android 用带 LOCK/UNLOCK 的 GSI 传输和另一个处理器轮流使用。移植版却是把脚位切成 GPIO 直接翻转，没有上锁。
  haotian 的这条线上除了电量计 `0x55`，还有电荷泵 `0x6e` 和升压晶片 HL7603 `0x77`；K90 的 HL7603 在另一条线（SE6）。所以同样的做法在 haotian 上风险更高。
  它可能和「开电池才重启」有关，这是推断，用第 5 节的方法确认。
- **不要超过 `0x1554` 的亮度。** 设备树给 HL7603 另设了高亮用的电压（`hbm_vout_threshold` 3850，一般 3400）。推断 Android 进高亮前会先升压，移植版没有这一步。
- **不碰保留脚位 GPIO36～39、48～51、74。** 设备树把它们保留给安全世界，从内核存取可能直接出错或重置。
- **不要开这些 K90 参数：** `touchscreen=`（会驱动 GPIO40～43，在 haotian 是 NFC）、`sensors_hw_i2c=`、`sensors_probe=`、`sensors_scan=`（会翻转 GPIO16，在 haotian 是 Wi-Fi 使能）、`modem=`。
- **关 Wi-Fi 供电前先想到蓝牙。** S5F、S4D、S3G、S7I、L2F、L3F、L6K 由两者共用；S5F 不能低于 876 mV。
- **充电与温度没有完整保护。** Android 的充电策略在 AP 端（MCA），移植版没有；内核只看 CPU/GPU 温度，不看电池、接头和机身。测试时人要在场，用电脑 USB 供电，烫手就停。

## 4. 同一脚位，两台机器用途不同

| GPIO | K90 | haotian |
|---|---|---|
| 32～35 | 34、35 是 NFC | 触控 SPI |
| 40～43 | 触控 SPI | 40、41 NFC I2C，42 NFC 重置 |
| 46 | 讯号晶片 | 安全元件重置 |
| 76 | — | 指纹 1.8 V 供电 |
| 111 | — | 指纹重置 |
| 164 | 指纹 1.8 V 供电 | 卫星天线 |
| 2、14、83、109、125、126、171、177、178、182、214 | — | 卫星通讯模组 |
| 69、81、94、196 | — | 无线充电 NU1652 |
| 124 / 122 | I2S 资料 1 / 0 | 喇叭输出 / 输入 |

两台相同：Wi-Fi 使能 16、PCIe 102～104、功放重置 107/108、听筒切换 67、触控重置 161／中断 162／供电 114、电荷泵 68/110、UFS 重置 215。
注意 GPIO114 是触控供电，高通预设的相机 CCI0 也用它；做相机时不要套用预设的 CCI0 脚位设定。

## 5. 自动重启：先读 PMIC 纪录

PMIC 会记下每次复位的来源，之前没有人用过这份证据。两个地方都读得到，互相核对：

- **Android（重启后马上，需要 root）：** `cat /sys/kernel/pmic_pon_log/pon_log_full`，或 `dmesg | grep "PMIC PON log"`。最后一组就是刚才那次。
- **iOS 内核日志：** 开机就有 `pmic-pon:` 行。掉线后回到 Android、再 `adb reboot bootloader` 进 loader 的话，`this boot` 是 `adb reboot` 造成的，**`boot -1` 才是掉线那次**。纪录只保留最近约 6 次，要马上取。

| 看到 | 代表 | 往哪查 |
|---|---|---|
| `fault … UVLO` | 电压掉太低 | 亮度、喇叭、充电、HL7603 |
| `…_OCP`、`…_BCL_ALARM` | 某路过流 | 供电设定 |
| `OVERTEMP_STAGE3` | PMIC 过热 | 充电、散热 |
| `PMIC_WATCHDOG` | PMIC 看门狗 | loader、内核停摆 |
| `PS_HOLD`，`fault none` | 由 SoC 端发起（PSCI、TZ、hypervisor、SoC 看门狗） | loader 的 `UEFI EXCEPTION` 纪录 |

仓库里现有的日志都没有 PMIC 故障（来源是 `PS_HOLD` 或长按电源键），但没有一份能确认是自动重启之后取的，所以还不能下结论。

## 6. 在手机上确认（Android、root、只读）

```sh
adb shell su -c 'dmesg | grep -i "Downloading"'                              # Wi-Fi 实际用的板级档、监管档名和大小
adb shell su -c 'ls -l /vendor/firmware_mnt/image/peach'                     # 韧体清单，是否有 cnss_softsku_peach.pfm
adb shell su -c 'cat /sys/kernel/pmic_pon_log/pon_log_full'                  # 复位来源
adb shell su -c 'cat /sys/kernel/debug/regulator/regulator_summary'          # 各路电压与使用者
adb shell su -c 'cat /sys/class/backlight/panel0-backlight/brightness'       # 目前亮度值
```

第一条没有输出时，重开机后马上再取（日志会被盖掉）。输出可能含 MAC 和序号，不要原样提交。

## 7. 已核对、和原厂一致，不用再改

- 记忆体：设备树的保留区全部在 `MemoryMapLib.c` 标为保留；内核使用的高位记忆体从 `0x8c0000000` 开始，避开了 `0x8b7500000` 之后的空洞。
- 喇叭功放：升压电流 4 A、电压保护（VPBR）门槛 4／衰减 6／速度 5、闲置高阻，与设备树相同。
- Wi-Fi：视窗暂存器 `0x3278`、韧体档名、下发顺序（TME → 监管 → 板级 → M3 → AUX → QDSS）、供电范围，与小米的 cnss2 相同。
  小米另外会下发 `cnss_softsku_peach.pfm`，档案不存在时略过；移植版没有这一步。
- 触控：脚位和供电相同，上电与重置等待时间不短于原厂。座标范围 1440×3200。
- CPU：内核在 70 °C 开始降频，比原厂的 95 °C 保守。

## 8. 改任何驱动前的检查表

1. 这段程式是 K90 专用还是 SM8750 共用？比对第 1 节的两份设备树。
2. haotian 的脚位、位址、电压、电流上限各是多少？写出设备树节点名称。
3. 同一条汇流排、同一路电源还有谁在用？
4. 原厂的上电和断电顺序、延迟是多少？
5. 值不对时最坏会怎样？涉及电池、供电、亮度、功放、分区的，先给用户看方案。
6. 条件限定在 `fb_haotian=1`，K90 行为不变；加上改回旧值会失败的测试。
7. 提交说明写明依据（档案、行或节点）。查不到依据就不改，记进第 2 节。
