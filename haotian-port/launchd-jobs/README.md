# 音乐、相册打不开：系统服务没有登记（2026-12-17）

## 结论

两个 App 的文件都在，也能被启动，是**启动后立刻崩溃**，不是“没装好”。

| 证据（仓库内日志） | 说明 |
|---|---|
| `installed application manifest present … /flash/Applications/Music.app`、`Photos.app` | App 已安装 |
| `[182.646] Music[70] triggered unnest …` → `[182.872] Music[70] Corpse allowed 1 of 5`（`display-host-manual/evidence/2026-12-14/recorded/kernel-full.log`） | Music 进程起来约 0.23 秒后崩溃 |
| `Failed to send exception EXC_CORPSE_NOTIFY. error code: 5 for pid 70` | 没有人接收崩溃通知，所以没有崩溃报告。负责接收的 `com.apple.ReportCrash` 没有登记 |
| 同一目录里 `MobilePhone[71]`～`[74]` 连续四次 Corpse | “电话”也是同一种死法 |
| `Snapshot generation resulted in an error with code: 9 for app bundleID: com.apple.mobileslideshow / com.apple.Music` | SpringBoard 拿不到这两个 App 的画面 |
| `NSCocoaErrorDomain Code=4099`：`appprotectiond.read`、`biome.access.system`、`commcenter.coretelephony.xpc`、`coreduetd.context`、`profiled.public` … | 客户端查找服务，launchd 说没有这个服务 |
| `audio/STATUS.md`：RAM 盘 `LaunchDaemons 仅 29 个` | 23G90 自带的缓存有 691 条 |

iOS 的 launchd 只认启动缓存 `/System/Library/xpc/launchd.plist`，移植用自己的 RAM 盘版本替换了它，里面只有约 30 条。
音乐、相册要向媒体库、照片库、账户等后台服务发 XPC 请求，这些服务都没有登记，连接立即失效。

**哪些是确定的、哪些是推断**：Music 启动即崩溃、服务大面积缺失、没有崩溃报告，这三点有日志；“崩溃就是因为缺这些服务”是推断，
因为崩溃报告从来没有生成过。相册在仓库日志里只有快照错误，没有 Corpse 行。推断的依据是 K90 上出现过同样的问题：
它的“提醒事项”因后台 `remindd` 不在而退出，后来改为登记其余全部按需服务（约 390～535 条）。
本目录的脚本同时登记 `ReportCrash`，如果登记后仍然打不开，下一次就会有 `.ips` 崩溃报告可以直接定位。

图标不能拖动、备忘录不能画图、不能截图（`synaptics/REVIEW-DEVICE-20261216.md`）也可能是同一原因：
内核的 MOVE 事件已经确认送达用户态，而拖放、手写、截图在 iOS 里各有独立的后台服务。登记后应先复测这三项，再继续改触控驱动。

## 修复

`restore_jobs.py` 从**你自己的** 23G90 系统盘缓存里取回其余任务，规则与上游 K90 一致：

- 每个带 Mach 服务的 LaunchDaemon / LaunchAngel 都登记，去掉 `RunAtLoad`、`KeepAlive` 等启动条件，有人查找时才启动；
- 已登记的任务一字不改，标签或服务重名的不再加入（`sleepd` stub、`audiomxd`、`mediaremoted` 保留现状）；
- 会驱动不存在的硬件、改动系统或反复重启的按上游 `DENY` 名单排除；
- `installd` 以 root 运行（数据卷模板里没有 `_installd` 用户）。

`build_ramdisk.py` 在现有 RAM 盘上完成这件事并重新打包，读回逐项核对：原有文件的内容、权限、属主全部不变，只多出新任务。

需要从 23G90 系统盘拷出的两样东西（都是 Apple 的文件，只留在本机，不要提交）：

- `/System/Library/xpc/launchd.plist`
- `/System/Library/FeatureFlags/Domain/` 整个目录

```sh
python3 haotian-port/launchd-jobs/build_ramdisk.py \
  --ramdisk ramdisk-combined.apfs \
  --stock-cache stock/launchd.plist --features stock/Domain \
  --mkapfs /path/to/hackios-xnu-userland/tools/apfs/mkapfs.py \
  --output ramdisk-services.apfs
```

要同时放入 Wi-Fi / 蓝牙固件，加 `--fw-dir 固件目录 --cmdline "最终内核参数"`，见 [Wi-Fi 说明](../wifi-peach-20261215/README.md)。

### GPU 输入硬检查（P0.1）

每次打包后、写输出前，`build_ramdisk.py` 会用 `haotian-port/build-preflight/gpu_inputs.py`
读回输出盘并硬检查 annibale 栈必需的两份输入：`/fw/gen80000_zap.mbn`（ELF32、非空）与
`/lib/libannibaleair.dylib`（thin arm64e Mach-O，install name `/annibale/lib/libannibaleair.dylib`）。
缺失或架构不符直接失败且不产生输出；若基础 RAM 盘中没有，可用 `--gpu-fw FILE`、`--air-lib FILE`
把本机文件拷入 staging（同样先校验）。详见 [build-preflight](../build-preflight/README.md)。

### 感测器设定档（`--sensors-dir`）

从本机 Android 取出的感测器树（相对路径为 `vendor/etc/sensors/`、`odm/etc/sensors/`、
`mnt/vendor/persist/sensors/`；**含本机校准，只放本机 `.tmp/local-inputs/`，不可提交**）可用
`--sensors-dir` 一起打包：

```sh
python3 haotian-port/launchd-jobs/build_ramdisk.py \
  --ramdisk ramdisk-services-sb26.apfs \
  --stock-cache stock/launchd.plist --features stock/Domain \
  --mkapfs .../mkapfs.py \
  --sensors-dir .tmp/local-inputs/sensors/tree \
  --output ramdisk-sensors.apfs
```

它会：

- 只接受上述三个根目录，拒绝 symlink、路径逃逸、超大档案（单档 16 MiB／总 64 MiB），并要求
  `vendor/etc/sensors/sns_reg_config`、`odm/etc/sensors/config/json.lst` 存在且非空；
- 把档案放到 RAM 盘 `/fw/<Android 相对路径>`（由 kernel `annibale_tftp.inc` 既有的
  `tftp_try_adsp_readonly()` fallback 服务只读请求，**不改内核**）；
- 在资料卷 `etc/var.skel` 建立 `/private/var/annibale` 与可写的 `persist/...` 目录，并以 symlink
  `/private/var/annibale/vendor`→`/annibale/fw/vendor`、`/private/var/annibale/odm`→`/annibale/fw/odm` 让
  FastRPC `apps_std` 的 `/vendor/`、`/odm/` 路径读到设定档；`mnt/vendor/persist/sensors/` 顶层校准档
  以 `f` 行从 `/fw` 种子复制到可写目录（registry 解析输出由感测器 registry 自行产生）；
- `test_restore_jobs.py` 另含感测器树验证与整盘测试（传入 `mkapfs.py` 时 7 项全跑）。
- 已知完整方案与实机证据见 [sensors/README.md](../sensors/README.md)；实机已于 `c2-sensor-run3` 60 s 通过（三感测器 SUID count=1 且资料流正常），见 [c2-sensor-success.md](../sensors/evidence/20261224/c2-sensor-success.md)。


然后用 `persist-var/scripts/build_payload.py --ramdisk ramdisk-services.apfs …` 组装载荷，其余启动步骤不变。

## 验收

1. 开机后等两分钟，依次打开音乐、相册、电话；再试图标拖动、备忘录绘图、截图。
2. 日志里 `Code=4099` 的服务名应大幅减少；`ps` 的进程数会增加（K90 从 129 个增加到约 240 个）。
3. 若仍崩溃：数据卷 `/private/var/mobile/Library/Logs/CrashReporter/` 下的 `Music-*.ips`、`MobileSlideShow-*.ips` 是下一步的依据。

## 验证范围

`python3 haotian-port/launchd-jobs/test_restore_jobs.py [mkapfs.py]`：5 项，使用虚构任务，含整盘打包、读回和逐项比较。
**没有上机**，也没有用真实的 23G90 缓存跑过（它不在仓库里）。
