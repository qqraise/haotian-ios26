# 2026-12-11 haotian 触控接入记录

已在第16轮实机显示 SpringBoard。系统盘由只读 DSU demand 按需提供，临时 RAM var；不再全量预加载约11GB系统镜像。本批目标是物理触控可操作桌面，不将桌面显示等同于全部硬件适配完成。

第21轮在独立 loader 中打通 S3910 的 IDENTIFY/APP_INFO：S3910VA0A0-15.20、Packrat4432581、ConfigO2CT0034、1439×3199、最多10对象。GPIO32–35原有 eGPIO CFG bit11，须设置APPS bit12；保留高位后读回正确。供电采用AVDD114开关、ldob12固定1800mV/mode7/enable1、RESET161；不把RPMh全零读回当成电压测量或原投票。

第22轮成功关闭c0、读取128字节报告配置并开启11标准报告，收到128包、零坏包。前8帧真实手指坐标从(398,1951)连续移动至(411,1843)。受128包上限影响采集约1.35秒结束，未持续20秒。

第23轮扩展到1024包，优先保存接触状态变化及部分移动帧。1024包全部为标准触控，坏包0；统计26次DOWN、1850次MOVE、24次UP，最大报告3个接触点，末态mask3（2点），26−24=2。保存32个完整样本并用独立Python解码核对全部接触mask、按下/移动坐标、抬起类型与事件覆盖；部分移动帧未保存，所以不能从稀疏日志独立重建每个UP前的最后坐标。3接触点仅表示控制器观测。

各轮退出均保存日志，再将RESET/AVDD拉低、恢复SPI/IRQ；未知的原IOVDD请求没有伪恢复，之后重启。FASTBOOT重启后主机反复枚举成问号序列号，需要手动回安卓后再从ADB进入新的FASTBOOT；没有刷分区、改槽或写触控固件。Android保留B槽。

内核代码使用独立 `haotiantouch=1`，默认关闭；拒绝同时启用旧Goodix `touchscreen`。通过GIC寄存器描述和冷GPIO基线检查后，在公共RPMh锁下调用与loader一致的有界固定投票，再用已实测的SPI continued-read协议读取S3910。严格匹配报告配置并先校验整帧，才向现有 `/dev/annibale-touch` 输入桥投递事件。每根手指的UP使用最后坐标；重复损坏或控制器复位则停止并释放接触点。

验证层次：供电、SPI和报告在loader中已实机验证；解码/事件模块完成ASan/UBSan主机测试及AArch64 freestanding编译；接入脚本在基线输入源码的隔离副本验证注册和拒绝重复应用。本次提交还须经过macOS云编译、临时启动和SpringBoard实际点按/滑动，未通过前不得宣称iOS触控已成功。

云编译沿用仓库 `kernel.yml`，基线固定 `3a77e8eb653c7dbd963e6906dda98da72abe9629`。overlay在 `xnu26/apply.sh` 后、exporthdrs前应用。首次触控测试跳过可选Wi-Fi对象，不开启其他设备专属驱动。启动沿用已成功的DSU demand loader及显示配置，只替换内核并增加 `haotiantouch=1`；临时启动后以日志和真实桌面操作共同验收。

证据保存在本目录 `evidence/`。不提交SDK、系统根盘、触控固件、Android个人数据、SSH/GitHub凭据或大体积构建中间产物。

云编译记录：提交9f4cc80085ff5103476d2ab34aa34baadd666483，GitHub Actions run48734798769全部步骤成功，包括实际XNU编译与产物上传；下一步为第24轮临时启动和真实桌面触控验收。

第24轮使用上述云构建内核临时启动，launchd、input26 与 SpringBoard 已运行；触控初始化在 GIC 平台检查处拒绝，未改动 GPIO。loader 的 arm-io reg 是减去 0x00400000 后的相对地址，应为 0x15c00000/0x15c80000；原检查误用物理地址。修正为精确匹配相对描述，并同时要求 device_type=haotian。新增测试验证相对值通过、物理值/其他设备/截短描述拒绝；ASan/UBSan 及实际基线 overlay 测试通过。第24轮截图仍有灰色占位图标，尚不声明完整显示或 iOS 触控成功。

修正版 c2014c25b3303fb5bd773975634ff1f503e233d9 的云编译 run48736962731 全部通过。第25轮临时启动通过 DT 检查，但供电事务首个100us等待触发 panic。产物符号及反汇编确认调用链 touch_thread+0xba4 → delay_for_interval → assert_wait_deadline → ml_set_interrupts_enabled，DAIF.I=0x80。原因是复用 EFI helper 的直接 IRQ 屏蔽后调用可调度等待。XNU 回调改为保持调度器中断状态，提交/等待/恢复全程仍持有公共 annibale_rpmh_tcs_lock；现有内核 RPMh 客户端同样持此 mutex 并调用 delay_for_interval。完整 panic 已保存，此轮未到桌面、没有录帧，不宣称触控成功。

## 第26轮：iOS 真实触控通过

提交39757dfb71f30f94c44218cf8651ccd8b1e6db68，云构建48738509476全步骤成功。临时启动仍为B槽、只读DSU demand，元数据指纹aefd51cae6dc43a4；绑定后取样校验通过。IOVDD事务completed=1、retained=0、slot2；S3910身份与配置验证通过，ready后向输入桥投递事件。122秒采样累计768报告、坏包0、22 DOWN/725 MOVE/21 UP、mask1，这是中途计数而非最终总数。134秒截图显示翻页后的完整图标与Dock；240秒截图显示设置/关于本机。请求用户打开设置并滚动后，用户确认“正常了”。据此确认本轮物理触控操作SpringBoard与设置成功。

第61秒仍有占位图标，134秒完整图标已加载；不能把早期截图直接判成永久显示故障。设置显示26.6.2；机型、序列号与容量等为兼容层展示，不是本机硬件测量。本轮保持600秒自动返回的临时诊断启动，未安装持久启动方案；音频、Wi-Fi、相机、基带和长期稳定性未验收。单指UI验收与第23轮loader多点采集分别记录，不混为本轮iOS多点验收。

本轮到600秒后自动返回loader，返回日志1,441,978字节已完整取回，无panic buffer；16MB录帧缓存及最终原始画面已取回。返回后未刷写、改槽或开始新测试。日志摘要及SHA见 evidence/attempt26-return-summary.json。
