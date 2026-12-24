# 上游三条路线的实际实现流程（2026-12-10 抓取）

来源均为各仓库 README / docs / tools 脚本原文，不是推测。

## 0. 三条路线一句话对比

| | 上游 HackiOS（redwood） | dada（小米 15） | annibale（K90） |
|---|---|---|---|
| 目标 | iOS 16.5 / xnu-8796 | iOS 26 / xnu-12377 | iOS 26.6.2 / xnu-12377 |
| 系统盘位置 | 全在 RAM（默认不落盘） | **Android DSU**（userdata 内，24 GiB slot） | **真 GPT 分区** `darwin` 16 GiB |
| 系统盘进内存 | 全部 | DSU=1 全量 5 GB（1.5 s）；**DSU=2 完全不进** | 完全不进（md0 仅 4 MiB） |
| /private/var | RAM（可选 `ufs_write=1`） | DSU 内 | `darwin_var` 可写 APFS |
| 持久化 | 默认没有 | 有 | 有 |
| 双系统 | 不刷机，重启回 Android | 切槽 + `dada-cycle.sh` | 开机菜单 + 切槽 |
| 定位 | 研究台（按时长会话） | 开发台（无人值守跑轮） | 已成品（v0.2.8，可日常用） |

## 1. 上游 HackiOS（oosexgang/hackios-xnu-kernel，redwood / POCO X5 Pro）

1. `ios165/fetch.sh` 从 Apple CDN 下 IPSW 并本地提取
2. `common/build.sh` 编内核与 loader
3. `common/run.sh` → `fastboot boot` Mu-Silicium UEFI → `loader.efi`(xnuloader)
4. loader 常驻：交出控制权后仍维护 USB 链路、watchdog、内核日志通道
5. 系统镜像与 /private/var 都在 RAM；`var_store=1 ufs_write=1` 时才写 flash
6. 会话按 budget 秒计，到点内核回 loader 交日志

要点：不刷任何分区，重启即回 Android；这是「研究台」模型。

## 2. dada（superboyyy/hakios-arm64e-dada）

镜像：`userland/system.apfs`（5 GB）。DSU slot 默认 24 GiB（`DSU_SIZE`）。

### 2.1 装（`tools/dada-dsu.sh install`，手机在 Android）

```
镜像 pad 到 24 GiB → gzip -1 → adb push /sdcard/Download/dsu-system.gz
adb shell setprop persist.sys.fflag.override.settings_dynamic_system true
adb shell am start-activity -W -n com.android.dynsystem/com.android.dynsystem.VerificationActivity \
  -a android.os.image.action.START_INSTALL \
  -d file:///storage/emulated/0/Download/dsu-system.gz \
  --el KEY_SYSTEM_SIZE <slot> --el KEY_USERDATA_SIZE 2147483648
# 轮询 dumpsys notification 等安装器从 "准备就绪" 走完
adb shell gsi_tool status      # 确认 installed；never enabled → Android 照常启动
```

关键：用 **Android 自己的 DSU 安装器**（不是 gsi_tool 直接灌），所以 extents / 元数据由系统正确建立；
`userdata` 下是 metadata 加密之外的明文，loader 才能直接按块读。

### 2.2 改（`dada-dsu.sh patch`，手机在 xnuloader）

```
每 1 MB 一片算 sha1（logs/dsu-image.sums），只取变化的连续段（≤32 MB）
fastboot oem dsu patch <hex 偏移>
fastboot stage <片段>
```

loader 只写镜像自己的 extents 内，且每片写完回读。改一次系统只传几十 MB。

### 2.3 跑（`tools/dada-run.sh`，无人值守一轮）

```
dada-cycle.sh                          # 拉起 loader（必要时从 Android 切槽 / 看门狗复位）
[DSU=1] fastboot oem dsu load <hex size>   # 5 GB 读入内核内存窗口，约 1.5 s（USB 要 130 s）
        dada-crc.sh <img> <log>.crc-dsu    # 校验读进来的就是那份镜像
mkpayload.py --kernel ... --ramdisk ... --cmdline "loader_return_after=<budget> cpus=1 bootcpu=2 debug=0x8 ..."
fastboot stage out/dada-run-auto.bin
fastboot oem run
# 之后每 4 s：getvar result 取 "running" + oem log + get_staged → 持续抓 live 日志
# 命中 STOP_ON 正则就 oem stop 提前收；连续无应答 ≥ FAILS 就判定 wedge
# 返回后：get_staged 取完整内核日志 + panic 缓冲 + 截屏（oem recording 可取录屏）
# 收工：oem stop / oem hang 让看门狗把机器送回 Android
```

要点：**内核运行期间 loader 的 USB 是在线的**，日志 ring 1 MB，所以 wedge 也留得下最后一版日志。

### 2.4 DSU=2：系统盘完全不进内存

- 启动参数加 `ufs=2`
- 内核从小的启动镜像起来，其 `/sbin/launchd`（`userland/src/stage0dsu.c`）从手机存储按需挂系统卷
- 读路径走 **loader 的 block service**，DSU 镜像就是它的分区 `dsu` → `/dev/ufs_dsu`
- 代价：loader 在这种运行后要 40 s 以上才应答，脚本为此把 `FAILS=40 SLACK=200`

### 2.5 磁盘工具（也支持真分区路线）

`userdata-carve.py`（缩容 userdata 划分区）、`darwin-write.py`（写 darwin 分区）、`ufs-super.py` / `ufs-survey.py`（UFS 结构勘察）、`dada-pull-lp.py`（拉 `lp_metadata`）。

## 3. annibale（iola1999/hackios-redmi-k90-annibale，v0.2.8）

### 3.1 用户侧安装（docs/user-guide.md）

```
1) assemble.py ipsw ipsw            # 下 iPhone 17 IPSW，解出 os/systemos/appos.dmg（约 15 GB）
2) assemble.py wifi-mac + adb pull  # gen80000_zap.mbn、vpu35_4v.mbn、camera tuning、modem_a、bluetooth_a
3) assemble.py build ... -o out     # → out/root.apfs、out/boot-ios.img（96 MiB，带 AVB 页脚）
4) fastboot boot payload/loader-shell.img   # 先验证屏幕能出开机菜单，不写盘
5) 同一 Android root 会话：userdata-dual-carve.py + f2fs-resize 缩 /data，写新 GPT
   darwin 16 GiB + darwin_var(自选) + 末尾 32 MiB darwin_nvram   ← 中途不能重启
6) dd 三个容器进 darwin；annfs-to-apfs.py --format 建 var 数据卷
7) fastboot flash boot_a out/boot-ios.img；fastboot set_active a
```

### 3.2 启动链（docs/plan/architecture.md §2）

```
高通 LK(ABL) 从 boot_a 起 Mu-Silicium UEFI → loader.efi
loader 识别自身槽位、5 s「HACKIOS K90 BOOT MENU」倒计时（可切 Android）
loader 发布 md0 = 启动卷（flashboot.apfs，4 MiB）、md1 = 辅助盘（root.apfs，~20 MB）
stage0 挂 md1 到 /annibale，执行 /annibale/sbin/init
init 以 root_apfs=ufs_darwin ufs=2 ufs_native=1 只读挂 /dev/ufs_darwin
kern.annibale_switch_root 切根；再挂 OS/App Cryptex
/private/var → darwin_var（/dev/disk1s2，可写 APFS）；darwin_nvram 存 NVRAM + panic
```

### 3.3 日常

- 开机默认 iOS；倒计时内选 [2] 进 Android（loader 切活动槽位后重启）
- 从 iOS 回 loader：五指按住 1.5 s（落盘 var 脏块 + 停 Wi-Fi）
- Android → iOS：`su -c 'bootctl set-active-boot-slot 0 && reboot'`
- 升级：只重刷 `boot-ios.img`；系统内 OTA 不动三个分区，完整包 OTA 会覆盖 loader 槽位

## 4. 与 haotian 现状的差距

| 维度 | haotian 现在 | dada | annibale |
|---|---|---|---|
| 系统盘 | 11 GB 全量进 RAM（`oem dsu load` 4 s） | DSU 5 GB 进 RAM 1.5 s，或 `ufs=2` 不进 | 分区按需，md0 仅 4 MiB |
| 日志 | 只在 `result` 返回后取 | **运行期每 4 s 抓 ring** | 运行期 |
| loader 语义 | `getvar result` 阻塞到内核返回 | 回 `running` + watchdog + `oem stop/hang` | 同 |
| 改系统 | 重打 payload | 只传 1 MB 差异片 | 重 dd 容器 |
| 固化 | 无 | DSU + 切槽 | 真分区 + 开机菜单 |

## 5. 结论（对 haotian 的三条可执行结论）

1. **一 wedge 就丢日志是 loader 能力问题，不是内核问题**。dada 的 loader 在内核运行期继续服务 USB（`result` 回 `running`、`oem log`/`get_staged` 每 4 s 抓 1 MB ring）；我们的 loader 是旧语义，`result` 阻塞，所以 15 分钟一无所有。要先补这一层，否则每次挂都得重来。
2. **「DSU 不能固化」这个结论要修正**：dada 的 `DSU=2` + `ufs=2` 把 DSU 镜像当块设备按需读（loader 的 block service → `/dev/ufs_dsu`），系统盘完全不进内存，也不需要真 GPT 分区。所以固化不必先付「缩 userdata + 写 GPT」那笔不可逆的账。
3. **`oem dsu patch` 的差异上传值得先抄**：改一次系统只传变化的 1 MB 片，比整盘 11 GB 或 25 MB payload 都快，也是我们迭代 GPU 参数时最缺的能力。
