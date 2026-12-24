# 第二阶段：根盘与用户态（haotian）

第一阶段已完成：UEFI → XnuLoader → loader → XNU 12377 内核，8 核全上、显示驱动工作，
只卡在 `Waiting on IOMedia Content Apple_HFS`（无根盘）。

## 1. 目标架构（沿用 K90 现行方案）

K90 在 2026-11 之后**已不再把系统镜像整盘读进内存**，loader 明确拒绝 `rdfile` 载荷。架构是：

| 组件 | 位置 | 内容 |
|---|---|---|
| `md0` | RAM，4 MiB | `flashboot.apfs`：只有 `stage0` + 7 个挂载目录，`rootdev=md0` |
| `md1` | RAM，~20 MB | 辅助盘 `root.apfs`：本项目程序、驱动、固件，挂 `/annibale` |
| 系统卷 | **UFS `darwin` 分区** | 原版三容器 `os.dmg` 9.76G + `systemos.dmg` 5.26G + `appos.dmg` 14.7M（15.03 GB），只读按需读取 |
| `/private/var` | **UFS `darwin_var` 分区** | APFS 数据卷（内核 ANNFS001 直写层已由 APFS 取代） |
| NVRAM + panic 日志 | **UFS `darwin_nvram` 分区** | 32 MiB，16 MiB 处是 panic 日志 |

启动链：loader 发 md0/md1 → `stage0` 挂 `/dev/md1` 到 `/annibale` → `init` 以
`root_apfs=ufs_darwin ufs=2 ufs_native=1` 只读挂 `/dev/ufs_darwin` → `kern.annibale_switch_root` 切根 →
从 darwin 后续容器挂 OS/App Cryptex。

**结论：分区是绕不开的第一步**（除非改 loader 重新放开 rdfile，且那样还要 5.9 GB 合成镜像，更慢）。

## 2. 现有 vs 缺失

| 项 | 状态 |
|---|---|
| XNU 内核（含 ath12k） | ✅ `D:/haotian-uefi/mach.development.bcm2837`（21.4 MB） |
| loader / UEFI / 引导镜像 | ✅ `Mu-haotian-xnu2.img`（platform haotian 待刷验） |
| IPSW 三容器 | ✅ VM `~/ipsw/dec/`：094-96558-090.dmg(9.76G) / 094-95851-092.dmg(5.26G) / 094-95494-093.dmg(180M) |
| 工具链 | ✅ VM `~/kxnu/tools`（`userdata-dual-carve.py`、`android/build.sh`、`darwin-write.py`、`reseal-loader-img.py`）、`~/userland`（`tools/apfs/annfs-to-apfs.py`）、`~/k90top/tools/k90auto`（`package.py`、`build-air.py`…） |
| 辅助盘 `root.apfs` | ❌ 要 CI 构建（macOS + Xcode arm64e） |
| `flashboot.apfs` | ❌ 要 CI 构建 |
| Mesa AIR 库 `libannibaleair.dylib` | ❌ 要 CI 构建（最重的一环） |
| 三个分区 | ❌ 要在 Android root 会话里在线缩容 + 写 GPT |
| 系统卷内容 | ❌ dd 写原版三容器（无需构建） |
| Wi-Fi/蓝牙固件 | ❌ 从 haotian 的 Android 提取（`mk-fw-wifi.py` / `mk-fw-bt.py`） |
| 触控（Synaptics TCM-SPI） | ❌ 需新驱动，与根盘无关，可并行 |

## 3. 构建链（macOS + Xcode，走 Actions）

```sh
# 用户态（hackios-xnu-userland/userland/）
IOS=../ios26 COMPILE_ONLY=1 bash build.sh                        # 根盘基线 userland/root/
FLASHBOOT=1 FLASHBOOT_ONLY=1 CRYPTEXES=flash bash build.sh       # flashboot.apfs（4 MiB）
# 打包辅助盘（顶层仓库 tools/k90auto/，驱动源码在 kernel 仓库 tools/userland-driver/）
python3 tools/k90auto/package.py                                 # → out/ios26-resume/bbmetal-device/root.apfs
# Mesa arm64e（AIR 库，GPU 必需）
PREPARE=1 VERSION=26.2.5 SHA256=794b3d17… REBASE=26 tools/mk-mesa.sh   # 容器里准备源码
python3 tools/k90auto/setup-mesa-arm64e.py && python3 tools/k90auto/build-air.py
# 合成 payload（kernel + 辅助盘 + 启动卷）
python3 xnuloader/mkstandalone.py --no-lz4 --kernel <mach.development.bcm2837> \
  --ramdisk <root.apfs> --boot-image <flashboot.apfs> -o standalone-payload.bin
python3 tools/reseal-loader-img.py <参考 loader 镜像> standalone-payload.bin -o boot-a-ios.img
```

要点（来自 K90 的 arm64e 构建路径文档）：
- 所有动态库/程序必须 arm64e（`cpusubtype 0x80000002`），用 `xcrun -sdk iphoneos clang -arch arm64e -miphoneos-version-min=26.0`，并 adhoc 签名；arm64 分片不会被 dyld 加载且**不留任何日志**。
- Mesa 是交叉构建（meson + ninja + bison，Xcode toolchain，`PYTHONHASHSEED=0` 才可复现），是整条链里最重的一步。
- `ios26/` 目录要从我们解密出的 IPSW 派生（userland 仓库带的是占位/脚本）。

## 4. 部署（不可逆部分）

```sh
# 4.1 备份（docs/backup/README.md 的口径）+ 确认 /data 剩余空间
# 4.2 同一 Android root 会话内完成，中途不能重启（fs_mgr 每次开机会把 /data 扩回分区大小）
bash hackios-xnu-kernel/tools/android/build.sh                  # 编 f2fs-resize
adb push f2fs-resize /data/local/tmp/ && adb shell chmod 755 …
adb shell "dd if=/dev/block/sda bs=4096 count=8"  > gpt-head.bin   # 主 GPT
adb shell "dd if=/dev/block/sda bs=4096 skip=$((BLOCKS-8)) count=8" > gpt-tail.bin
python3 tools/userdata-dual-carve.py out/gpt-carve --root-gib 16 --var-gib <N>
adb shell "/data/local/tmp/f2fs-resize /data <脚本打印的块数>"
adb shell "dd if=gpt-head.new of=/dev/block/sda bs=4096 skip=2 seek=2 count=2 conv=notrunc,fsync"  # 主备各一次
# 4.3 写系统卷（darwin 起始 LBA 由脚本给出；偏移按 4096 块）
#     os.dmg @ +0 ；systemos.dmg @ +2382336 ；appos.dmg @ +3666944
# 4.4 数据卷：python3 hackios-xnu-userland/tools/apfs/annfs-to-apfs.py --serial … --format
# 4.5 刷 iOS 引导镜像到与 Android 相对的闲置槽（haotian 当前在 B 槽 → 刷 boot_a）
```

haotian 适配点：
- `userdata` = `/dev/block/sda34`，LUN0 只到 sda34（无 ESP），与 K90 的 sda34 一致；`/data` 的 dm 节点要现场查（`grep ' /data ' /proc/mounts`）。
- 512 GB 机型，userdata 478 GB → `--var-gib` 可给 100–300；`darwin` 固定 16 GiB（15.03 GB 三容器）。
- **备份空间不足**：D 盘只剩 97 GB，478 GB 的 userdata 无法全量备份。缩容本身只动尾部、理论上无损，但失败即丢数据。

## 5. 风险清单

1. **userdata 缩容不可逆**：失败或中断会导致 /data 损坏；必须同一 root 会话内完成，且 /data 剩余空间充足。
2. **无全量备份能力**（磁盘空间不够）——若 /data 里有不可丢的数据，先自行导出。
3. Mesa arm64e 构建可能多轮迭代（60+ 补丁、交叉编译、磁盘吃紧）。
4. 刷 `boot_a` 后若 iOS 起不来，仍可用 fastboot/原厂流程切回 Android（双槽），但要确认回退路径。
5. 触控、相机、基带是独立工作项，不阻塞根盘。

## 6. 待决策

- `darwin_var` 大小（K90 256 GB 机型给 104 GiB；haotian 建议 100–200 GiB）。
- 何时执行分区（需要手机在 Android root 状态 + 现场确认 `/data` 空间与 dm 节点）。
- 是否先做无风险的 CI 构建（辅助盘 + flashboot + AIR 库），分区等准备好再动 —— **推荐这个顺序**。

---

# 附：内存路线（用户选定，先不划分区）

K90 已把这条路径从"默认"降级为"可选"，但 **loader 代码完整保留**：

- `oem ramdisk` → `download_to_ramdisk = 1`，下一次 `fastboot stage` 的下载进**常驻区**；此时下载上限从
  `0x03700000`（55 MiB）放开到 `0xffffffff`（`loader_06_usb_entry.inc:694`）。
- 布局（`loader_05_layout_run_kernel.inc`）：常驻镜像 = `/dev/md0`（`rootdev=md0`），
  payload 里的 `ramdisk=` = `/dev/md1`（挂 `/annibale`）；DT 里写 `RAMDisk` / `RAMDisk1`。
- `oem ramdisk none` 丢弃常驻镜像。

## 需要的产物

| 产物 | 大小 | 用途 | 怎么来 |
|---|---|---|---|
| `system26.apfs` | ~5.9 GB | **md0，root**（完整系统，Cryptex 在卷内） | `mkapfs.py`（纯 Python）合成 |
| `root.apfs` | ~20 MB | md1 辅助盘（程序/驱动/固件，挂 `/annibale`） | `package.py`（要 arm64e 编译产物） |
| 内核 | 21.4 MB | 已有 | ✅ |

## ios26 目录（`build.sh` 的 `IOS=../ios26`）

```
rootfs/            os.dmg 全部文件（解压后）
system.manifest    从 7zz l -slt os.dmg 生成（属主/模式/符号链接）
var.skel           从同一列表生成的 /private/var 骨架
cryptex/           systemos.dmg 全部文件
cryptex-app.dmg + cryptex-app/   appos.dmg 原样与文件
23G90__iPhone18,3/ cryptex 里 dyld 共享缓存的硬链接（cp -al）
```

K90 的 `ios26/fetch.sh` 用 **hdiutil**（macOS）。**已验证 Linux 可替代**：
7-Zip 26 直接识别 APFS（`Type = APFS`，`ZLIB-rsrc COPY-attr`），提取时**自动解压**
（实测 `dyld_shared_cache_arm64e` magic = `dyld_v1  arm64e`、`SystemVersion.plist` 为可读 XML）。
K90 还自带 `tools/apfs/apfs_reader.py`（decmpfs + zlib）与 `dmg.py`（UDIF）作后备。

## 步骤

```sh
# A. 本地 VM（Linux）准备 ios26
7z l -slt os.dmg > rootfs.slt
python3 full-system.py manifest rootfs.slt system.manifest
python3 full-system.py skeleton rootfs.slt > var.skel
7z x -y -o rootfs os.dmg                      # 自动解压
7z x -y -o cryptex systemos.dmg && cp -al cryptex/System/Library/Caches/com.apple.dyld 23G90__iPhone18,3
cp appos.dmg cryptex-app.dmg && 7z x -y -o cryptex-app appos.dmg
python3 full-system.py check .

# B. CI（macOS）编译 arm64e 产物：root/ 基线（COMPILE_ONLY=1）
# C. 本地 VM 合成镜像：root.apfs（辅助盘）+ system26.apfs（md0，5.9 GB）
#    mkapfs.py -z -o system26.apfs System=sysroot,manifest=$IOS/system.manifest

# D. 上机（不落盘，可反复试）
fastboot boot D:/haotian-uefi/Mu-haotian-xnu2.img
fastboot oem ramdisk
fastboot stage system26.apfs            # 5.9 GB，走 USB，约数分钟
fastboot stage run-payload.bin         # kernel + ramdisk=root.apfs
fastboot oem run
fastboot getvar result ; fastboot oem log ; fastboot get_staged log.txt
```

## 内存路线的两个现实约束

1. **VM 磁盘只剩 19 GB**：rootfs（~10 GB）+ cryptex（~5 GB）+ 临时目录会超。要分步提取并清理，
   或先扩 VM 磁盘。
2. **CI 需要 ios26 的必要子集**：`build.sh` 多处读 `$IOS`（`full-system.py check`、rootfs 里的
   plist/xpc/`CMCapture.framework/V57`、`var.skel`、`system.manifest`），而 15 GB 的完整目录
   无法上传 GitHub（单文件 2 GB 限制）。需要分析 `build.sh` 的实际依赖，构造最小集上传；
   镜像合成仍放在本地。

