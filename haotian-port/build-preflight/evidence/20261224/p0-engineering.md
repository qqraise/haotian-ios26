# P0 工程加固与确认尾巴：主机侧完成记录（2026-12-24）

本记录对应 [PLAN.md](../../../../PLAN.md) §2 P0。**全部主机测试级，未上机**；本机当前无连接手机
（`adb devices` 空），P0.4 的人工听感／目视／Metal 验收按判据留待有手机且用户在场时执行。
未执行 `fastboot flash`／`erase`／`set_active`，未改分区，未提交任何 Apple 档案、厂商固件或本机校准。

## P0.1 构建前置硬检查

- 新增 `haotian-port/build-preflight/gpu_inputs.py`：
  - `/fw/gen80000_zap.mbn`（兼容 `/fw-gpu/…`）：存在、非空、ELF32 小端；
  - `/lib/libannibaleair.dylib`：存在、非空、thin 64-bit Mach-O、`CPU_TYPE_ARM64`＋
    `cpusubtype 0x80000002`（arm64e）、`MH_DYLIB`、`LC_ID_DYLIB` install name 为
    `/annibale/lib/libannibaleair.dylib`；有 `lipo -archs`/`otool -D` 时交叉核对。
- `haotian-port/launchd-jobs/build_ramdisk.py`：打包后、写输出前调用 `check_ramdisk`，
  缺件即 `SystemExit` 且不产生输出；支持 `--gpu-fw FILE`、`--air-lib FILE` 将本机输入
  校验后写入 staging；report 记录 `gpu_inputs`。
- `haotian-port/persist-var/scripts/build_payload.py`：组装前调用 `check_ramdisk`，缺件即失败；
  manifest 增加 `gpu_inputs_verified`；仅合成主机夹具用显式 `--no-gpu-preflight`。
- `.github/workflows/kernel.yml`：新增步骤运行 `build-preflight/test_gpu_inputs.py`；
  `AGENTS.md` 主机测试清单加入该测试。
- 对应 H-84/H-85：缺 GPU zap 与缺 AIR 库不再静默降级为 CPU 合成／一行日志。

## P0.2 磁盘满判读规则

- `haotian-port/autoreboot-fix-20261215/ROOTCAUSE-20261217.md` 新增 §5：
  `/private/var` 写满时 panic 落在 `tzinit`（`SIGTRAP`→`proc_handle_critical_exit`），
  不是显示问题；`/dirs_cleaner` 每次启动约 +90 MB；长稳轮次（900 s 以上、多次重启）前先
  `df -k /private/var`，附症状→先查→判读表。
- `haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py` 模块说明与
  `autoreboot-fix-20261215/README.md` 同步写入该判读规则。

## P0.3 打包流程权限自查

- 审计 `build_ramdisk.py`、`restore_jobs.py`、`sb26-activation/apply_sb26.py`（复用
  `build_ramdisk.extract`）与 `audio/restore_audio_jobs.py`。
- 修复：`build_ramdisk.extract` 对解出的目录按原 mode 显式 `chmod`；新增
  `ensure_dir()` 把所有新建 staging 目录（`fw/`、sensor 子目录、`/lib` 等）显式设为 `0755`，
  不受构建 shell `umask` 影响；`restore_audio_jobs.py` 新建 destination 同样 `0755`。
- 新测试在 `umask 077` 下完整打包含感测器的 RAM 盘，断言 `/fw`、`/fw/vendor`、`/fw/odm`、
  `/fw/mnt/vendor/persist/sensors` 等新目录 mode 均为 `0755`。

## P0.4 确认类尾巴

- 未上机；已写 `haotian-port/acceptance/README.md`：
  - 统一每轮记录头模板（单变因、SHA256 前 8 码、先写判据、四级证据、脱敏、异常立即 `oem stop`）；
  - 分档（A-桌面/声、B-外观、C-无线、D-长期）；
  - 四项具体判据与步骤：系统铃声听感、C1 目视截图、C2 传感器外观、Metal 加速验收
    （含 P0.1 前置，排除构建缺件）。
- 铃声听感项：据 `haotian-port/audio/STATUS.md`（2026-12-24 用户反馈），设定页手动试听铃声
  **无声，未通过**；自动 `sound_test` 的媒体上下文 PCM 通过不覆盖 ringer 会话预览。已在判据中
  改为单变因诊断轮（先判点击时刻有无 PCM 流入，再分会话/路由与铃声衰减/会话音量两个方向）。
- 状态：C1 截图、C2 外观、Metal 验收**待用户在场 + 手机实机执行**；`STATUS.md` 未把任何一项
  升级为「用户确认」。

## 主机测试（2026-12-24）

```sh
export PATH=/opt/homebrew/bin:$PATH
python3 haotian-port/build-preflight/test_gpu_inputs.py
python3 haotian-port/launchd-jobs/test_restore_jobs.py \
  .tmp/haotian-hakios-dada-network/uefi/repo/tools/apfs/mkapfs.py
```

结果：

- `build-preflight/test_gpu_inputs.py`：5 tests OK（有效输入通过；缺 zap／缺 AIR／ELF 错／
  非 arm64e／错 install name／非 APFS 假 RAM 盘均失败）。
- `launchd-jobs/test_restore_jobs.py`（带 `mkapfs.py`）：8 tests OK（新增缺 GPU 输入失败、
  `--gpu-fw/--air-lib` 补入成功、错架构拒绝、`umask 077` 目录 0755；原 6 项通过）。
- `persist-var/loader/test_boot_safety.py`：16 tests OK（新增默认拒绝缺 GPU 输入的 RAM 盘；
  原身份/payload 测试显式 `--no-gpu-preflight` 保持）。
- 其余 AGENTS §6 主机测试全部通过：
  `launchd-jobs/test_restore_jobs`（无 mkapfs：8 项 3 skip）、
  `wifi-peach-20261215/test_preflight` 5 OK、`test_read_firmware_fat` 5 OK、
  `sensor-wifi/test_apply_kernel` 7 OK、`persist-var/loader/test_battery_policy` PASS、
  `test_fault_state` PASS、`persist-var/scripts/test_scripts` 6 脚本 `--help` PASS、
  `audio/test_audio_mount` PASS、`display-lock/test_preferences` 4 OK。

## 未做／下一步

- P0.4 四项需用户在手机在场时按 `acceptance/README.md` 执行并给出听感/目视确认；
  完成后更新 `STATUS.md`、`haotian-port/DRIVERS-20261217.md` 与对应主题 `evidence/`。
- 本记录的结论级别仅 `主机测试`；未编译新内核、未改变机载荷、无实机日志级新结论。
