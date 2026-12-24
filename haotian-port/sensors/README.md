# C2：感测器（ADSP SSC）host 准备

## 目前盘点（本机 `.tmp/local-inputs/`，不提交）
- 来源：Android `_a` 的 `/vendor/etc/sensors`、`/odm/etc/sensors`、`/mnt/vendor/persist/sensors`
  （先前以唯读方式打包为 `.tmp/local-inputs/sensors/sensors-config.tar` / `tree/`）。
- 2026-12-24 已用 `adb exec-out su -c 'tar -C / -cf - vendor/etc/sensors odm/etc/sensors mnt/vendor/persist/sensors'`
  唯读重新提取活动槽 `_a` 并与 `.tmp/local-inputs/sensors/tree` 比对：508 档、仅 runtime 状态档
  `mnt/vendor/persist/sensors/collisionData.txt` 因此前使用更新一行（其余位元相同），已更新本地 tree；
  手机端未写入任何档案。
- 数量与大小（2026-12-24 盘点）：
  - `vendor/etc/sensors/`：5 档，约 545 KiB
  - `odm/etc/sensors/`：77 档，约 504 KiB（其中 `odm/etc/sensors/config/json.lst` 列出 90 项，
    实际目录有 77 档；其余由其他 root/尚未抓取项目参照）
  - `mnt/vendor/persist/sensors/`：426 档，约 516 KiB（含本机校准与 registry cache，**不可提交**）
  - 合计 508 档，约 1.6 MiB 档案内容（APFS 映像增加约 3.6 MiB）
- 内核已有 `annibale_sensors_ssc.inc` + `annibale_adsp_fastrpc.inc`；先前的限制是
  1. `pcie=10` 才有 `lowdma`（`aadsp: fastrpc: adsp_mem_heap` 需要）；
  2. `/private/var/annibale` 在资料卷不存在时，`fastrpc: sensors session waits for /private/var/annibale`；
  3. 没有感测器设定档，`sensors-ssc: SUID event ... count=0`。

## Host 实作（不碰手机）
- `haotian-port/launchd-jobs/build_ramdisk.py` 新增 `--sensors-dir DIR`：
  - 验证只含三个 Android 根目录、拒绝 symlink/路径逃逸、单档 ≤16 MiB、总量 ≤64 MiB，
    必须有非空 `vendor/etc/sensors/sns_reg_config` 与 `odm/etc/sensors/config/json.lst`；
  - 将全部档案以 `/fw/<relative>` 放进 RAM 盘（`/fw/vendor/etc/sensors/...`、
    `/fw/odm/etc/sensors/...`、`/fw/mnt/vendor/persist/sensors/...`）；kernel 既有的
    `annibale_tftp.inc::tftp_try_adsp_readonly()` 可直接服务 `/fw/<relative>`，不需改内核；
  - 在 `etc/var.skel` 建立 `/private/var/annibale` 与可写的 `/private/var/annibale/persist/sensors/registry/registry`
    目录，并以 symlink 把 `/private/var/annibale/vendor`、`/private/var/annibale/odm`
    指向 `/annibale/fw/vendor`、`/annibale/fw/odm`（RAM 映像在 flash-root 模式挂在 `/annibale`；
    VFS 没有 `/fw` 目录，kernel 的 `annibale_image_file("fw", …)` 则直接读该映像），
    让 FastRPC `apps_std` 的 `/vendor/`、`/odm/` 映射可读取实际设定档
    （第一次 45 s 上机只建空目录时，`apps_std` 对 `sns_reg_config`/`json.lst` 全回 ENOENT，见
    [run1 证据](evidence/20261224/device-run1-apps-std-missing.md)；第二次用 `/fw/...` symlink 仍 ENOENT，
    因 `/fw` 不是 VFS 路径，改用 `/annibale/fw/...`）；
  - 以 `etc/var.skel` 的 `f` 行把 `mnt/vendor/persist/sensors/` 顶层校准档（`acc_caldata.txt`、
    `lightSensorCali.json`、`gyro_caldata.txt` 等 15 档）从 `/fw` 复制到可写资料卷；`registry/`
    由感测器 registry 首次启动自行解析产生；
  - report JSON 记录 `sensors` 相对路径到 SHA256（只在本机 `.tmp` 产生，勿提交）。
- 已使用本机实际 508 档树建出 `ramdisk-sensors-host-test.apfs`（10,555,392 B，
  SHA256 `398bd67d17c222f53fcc1c40e17ffc475c38b26afc7c78829b5dfe3e79003909`）：
  508 档全部读回一致，`etc/var.skel` 10,269 B（<16 KiB），`/fw/vendor/etc/sensors/sns_reg_config`
  与 `/fw/odm/etc/sensors/config/json.lst` 均存在；本档案含本机校准，只留 `.tmp`。
- 加入 firmware 的修订版 `ramdisk-sensors-fw3.apfs`（续用 B5 的 `b5-fw`，508 sensor files＋21 firmware files）：
  18,489,344 B，SHA256 `5dc5d0595744d3714fa125a1133671c63dc1cc62cdc7bcced2850435fcf78c0d`；
  `etc/var.skel` 11,811 B（198 行，仍 <16 KiB）。

## 测试
- `python3.14 haotian-port/launchd-jobs/test_restore_jobs.py <mkapfs.py>`：7 tests OK
  （新增 sensor tree validation 与 whole-ramdisk-with-sensors）。
- `python3.14 haotian-port/launchd-jobs/test_restore_jobs.py`（无 mkapfs 路径）：4 OK / 2 skipped。

## 实机进度
- **第一轮（2026-12-24，`c2-sensor-run1`，45 s）**：`pcie=10 pcie_power=1`＋`ramdisk-sensors-fw.apfs`
  （`675da001…`）＋`payload-c2-sensors1.bin`（`f6b8b5da…`）成功让 FastRPC sensors session attach
  （`sensors PD up`、`INIT_ATTACH(sensors)`、`remotectl_open`、`accept` 全部 retval=0），
  `adsp_mem_heap pa=0xccc00000 sz=0xc00000` 成功；但 `apps_std` 对 `/vendor/etc/sensors/sns_reg_config`、
  `/odm/etc/sensors/config/json.lst` 全回 ENOENT（档案只在 `/fw`，apps_std 只读 `/private/var/annibale`），
  因此 SUID count=0、Android 正常恢复。证据：[device-run1-apps-std-missing.md](evidence/20261224/device-run1-apps-std-missing.md)。
- **第二轮（`c2-sensor-run2`，60 s）**：把 vendor/odm 以 symlink 指向 `/fw`（VFS 无此目录）仍 ENOENT；
  persist 14 个顶层校准档的 `f` 复制已生效。证据：[device-run2-symlink-fw.md](evidence/20261224/device-run2-symlink-fw.md)。
- **第三轮（`c2-sensor-run3`，60 s）：`实机日志` 通过**。改用 `/annibale/fw/vendor`、`/annibale/fw/odm`
  symlink 后，`apps_std` 成功读取 `sns_reg_config`、`json.lst` 与各感测器 JSON；SUID 事件
  `registry`/`accel`/`ambient_light`/`proximity` 均 `count=1`，三者订阅 err=0；收到
  `accel #1..#1800`（`z=-9777 mm/s²`）、`ambient_light lux=0`、`proximity near=0`，且
  `input26` 出现 `ALS service registered (source_flags=0x15)`、`dispatched initial ALS lux=0`、
  `dispatched proximity near=0`。存活 60 s、`android_restored: true`、无 panic。证据：
  [c2-sensor-success.md](evidence/20261224/c2-sensor-success.md)。
- **已知非阻塞残留**：registry 仍呼叫 `apps_std` ext 33（ftrunc/frename extension）回 ENOSYS，
  未阻挡本次三个感测器资料流；若要持久化完整 registry 输出，可另立后续。
