# B1 稳定性实机验收报告（2026-12-24）

状态：**`实机日志`（连续两轮各 900 秒通过；零掉线、零 UFS 逾时、零 APFS 写入错误、自动 PSCI 无损返回 Android `_a`）**。

## 测试条件与档案杂凑（全数脱敏）

| 项目 | 值 |
|---|---|
| 机型 / Android 槽位 | Xiaomi 15 Pro（`haotian` / `2410DPN6CC`，`OS4.0.5.0.XOBCNXM`，活动槽 `_a`） |
| 启动方式 | 仅 `fastboot boot` 暂时启动（无刷写、无改槽、无分区变更） |
| Loader 映像 | `Mu-haotian-dsu-batt-ab-03.img`（`2,373,632 B`，SHA-256 `30ee1db2f413c4319ee816b3abfa9836435dd5a1b749b3f9a2f3a3e43c48eecd`） |
| Loader EFI（CI Run `51484399042`） | `loader-phone.efi`（`dsu-batt-ab-03`，提交 `b097525`，SHA-256 `5958ad620be4f1ca56068576b2c6c934b5318fc998a66877742ea52490ff97d2`） |
| 内核 | `kernel-packed`（CI `51463775280` `wifi=yes` + CS35L43 打包，SHA-256 `f1ede8bd2a5479bf93624bb641907568ca326506544b546956c5051efdd5a8f1`） |
| Bootstrap / RAM 盘 | `bootstrap.apfs`（`4bf011b5…`）/ `ramdisk-combined.apfs`（`2a278fa9…`，含 `D27AP`/`V57` 保护 `init` `7bc3d385…`） |
| 载荷 | `payload-b1.bin`（`32,184,728 B`，SHA-256 `b67e015db3030ac3bb5dd858c2497598da58da9d37f9a68e11ea81979822d8f4`） |
| DSU 系统盘 / 指纹 | `23G90` `iPhone14,7`/`D27AP`（`system_gsi` 16 GiB + `userdata_gsi` 2 GiB）；demand 指纹 `f61fa44841707782` |
| 监控脚本参数 | `boot_autolock_monitor.py`（提交 `b09fa3f`）：`--initial-delay 30 --step 10 --keep-every 60 --max-timeouts 3 --seconds 900` |
| 关键启动参数 | `loader_return_after=0`、`battery=1 battery_readonly=1`、`torch_ma=100 cam=0`、`fb_haotian=1 fb_host_manual=1 fb_mode=120`、`haotiantouch=1`、`buttons=1 buttons_volup_pullup=1`（无 `dsu_ramvar`） |

## 两轮干净验收结果

| 轮次 | `survived_seconds` | `left_loader_at` | `result_after_stop` | `android_restored` | `PERSIST-MARKER` | `ufs: no answer` | `apfs: write failed` | `UEFI EXCEPTION` / `panic(` | `BQ27Z561` 采样数 |
|---|---:|---|---|---|---|---:|---:|---:|---:|
| `b1-clean-run1` | `900` | `None` | `returned 1441950 0` | `True` | `2` | `0` | `0` | `0` / `0` | `181`（`99% → 97%`，`35.65 → 36.15 C`） |
| `b1-clean-run2` | `900` | `None` | `returned 1441950 0` | `True` | `3` | `0` | `0` | `0` / `0` | `180`（`97% → 95%`，`37.05 → 36.65 C`） |

注：`PERSIST-MARKER` 序列为 `1`（试跑 `b1-run1`）→ `2`（`b1-clean-run1`）→ `3`（`b1-clean-run2`），确认 `userdata_gsi` 持久 APFS 跨重启正常递增。

## 试跑与修复记录

1. **试跑 `b1-run1`（`dsu-batt-ab-02` + 旧监控脚本，不计入干净验收）**：
   - 实际稳定运行 `528.6 s` 后由 `oem stop` 正常返回（`returned 639141 0`），零 panic／UEFI 例外。
   - 旧 `boot_autolock_monitor.py` 因睡眠上限误写为 `0.2 s`，在 0–8 s 以 ~3 次/秒密集轮询 USB，造成 t=28 s `ufs: no answer from the loader to request 17715 in 20 s` 及后续 5,222 条 `apfs: write failed: 5`。提交 `b09fa3f` 修正后，两轮干净验收均降为 **`0`**。
2. **`haotian` 干净 `reboot` 卡死 UEFI `ResetSystem`**：
   - `dsu-batt-ab-02` 在 `oem stop` 后 `kernel_resources_held` 归零时落入 `ST->rt->reset_system(EfiResetCold)` 而挂死。
   - 提交 `b097525` 将 `platform_is_sm8750()`（含 `platform_haotian`）改走直接 `PSCI_SYSTEM_RESET`（含 ASan/UBSan 主机测试），编成 `dsu-batt-ab-03` 后，两轮验收均于 `oem stop` 后**自动无损返回 Android `_a`**。
3. **Android 原厂 Wi-Fi BDF／REGDB 只读确认（2026-12-24 开机 `dmesg`）**：
   - `cnss: Downloading REGDB: peach/regdb_xiaomi.bin, size: 24278`
   - `cnss: Downloading BDF: peach/bd_o2.elf, size: 125288`

## 关键日志摘要（脱敏）

- `battery: loader policy kernel-owned, kernel battery=1, EFI queries allowed=0`
- `init: skipping V57 camera resource mount (not present on this system volume)`
- `DATA-VOLUME-MODE: PERSISTENT APFS`
- `PERSIST-MARKER: /private/var/db/.haotian-persist-boots = 2`（Run 1）/ `= 3`（Run 2）
- `MiniIOMobileFramebuffer: panel mode 120: DCS 6d00 sequence sent; INTF1 frames +6 in 101005 us`（Run 1）/ `101006 us`（Run 2）
- `haotian-syna: ready: S3910 1439x3199, max10; posting to annibale-touch`
- `HOST_MANUAL enabled ctl=0 intf=1 auto=00000001 vsync=00180031 posted_start_per_present=1`
- `buttons: haotian GPIO6 bias readback verified; level=released`
- `say 28 SpringBoard: sb26: loaded in SpringBoard uuid=50b4cf86-fb4c-330a-b26b-2e5cf7d4f73d`
- 记忆体稳定：Run 1 末期 `free 7792 MB / available 10233 MB`；Run 2 末期 `free 8409 MB / available 10296 MB`。

## 验收边界

- 本报告仅证明 **B1 稳定性**（含持久 APFS 与自动 PSCI 返回）在 `payload-b1.bin` 配置下连续 2 × 900 秒无掉线且无储存错误；不代表长期待机／Wi-Fi／音讯／系统服务已通过。
- B1 期间未启用 `wifi` 与 `haotian_audio_play`；`ramdisk-services.apfs`（B2）、双喇叭（B3）、Wi-Fi（B4）、蓝牙（B5）将依序单独验收。
- `b1-clean-run1` 的 `final.log` 有一条 `com.apple.purplebuddy` 的 `Provision violated` Watchdog 行（未开机精灵未完成之用户态超时，未影响核心运行或返回）。
