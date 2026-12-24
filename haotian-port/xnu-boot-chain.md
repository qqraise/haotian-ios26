# haotian XNU 启动链（K90 轻量链路线）

2026-12-08 定线：放弃 UniXNU 菜单链主线，改用 K90(annibale) 的 XNUP + XnuLoader 直启方案。
依据：K90 不用 UniXNU 也完整跑通 iOS 26；dada 才用 UniXNU（dada.dsc:82-99 / dada.fdf:112-116）。
此路线绕开 haotian 三个痛点：无 ESP、FVMAIN 仅剩 1488 B、闭源 UsbfnDwc3Dxe 静默失败。

## 启动链

```
fastboot boot Mu-haotian-xnu1.img
  → BootShim (368 B, K90 patch 版)
      FD 复制到 0xA7100000；XNUP 容器复制到 0xF0000000
  → UEFI (SEC→PEI→DXE→BDS，与 debug11 相同 + 新内存图)
  → BDS 找不到系统 → XnuLoaderMain（BootManagerLib 替换）
      有 loader.efi → 从内存直启；无/返回 → PSCI SYSTEM_RESET（约 34 s 自动重启）
  → loader-phone.efi（K90 xnuloader，haotian 平台）
      屏幕日志 + USB 日志（K90 主机侧工具 `./xl log`，自驱 USB，不依赖高通闭源链）
```

## 已落地的改动

| 位置 | 改动 |
|---|---|
| `~/udada/BootShim/BootShim.S` | K90 `mu-silicium.patch`（3 文件 patch，dry-run 全过） |
| `~/udada/.../BootManagerLib/` | 同 patch 改 BootManager.c/.inf + 新增 XnuLoader.c/h |
| `tools/gen-memmap.py` | 注入 `XNU_Payload 0xF0000000+0x03800000`（Reserv/WRITE_BACK_XN），重叠检查 + 终点必须等于 trust_ui_vm_region 起点（0xF3800000，haotian DTB 满足） |
| `haotian-port/MemoryMapLib.c` | 82 条（57 DDR + 25 SoC），VM overlap check 通过 |
| `~/kxnu/common/devices/haotian.conf` | FD_BASE=0xA7100000 / FD_SIZE=0x300000 / PAYLOAD_BASE=0xF0000000 / PAYLOAD_CAP=0x03700000 |
| `~/kxnu/xnuloader/platform_private.h` | `tools/port-loader-haotian.py`：插入 platform_haotian（gic_redist 2MiB/256KiB），platforms[] 首位 |
| `~/kxnu/xnuloader/loader_06_usb_entry.inc` | 新宏 `PHONE_PLAT_HAOTIAN`：无 GOP 时假定 1440x3200@0xFC800000、fallback 选 haotian、skip_ufs_arbitration 与 K90 同假设 |
| `~/kxnu/Mu-Silicium` | 符号链接 → `~/udada` |

备份：`~/.xnupatch-backup-20261208/`（UEFI 三文件原版）；
`~/kxnu/xnuloader/*.pre-haotian`（loader 两文件原版）。

## 产物

| 文件 | 大小 | SHA256 |
|---|---|---|
| `D:/haotian-uefi/Mu-haotian-xnu0.img`（无 payload 对照版） | 2301952 | 4c4c27372d77ff213271519311560fee512791815b707fc090ea28421e6ffebf |
| `D:/haotian-uefi/Mu-haotian-xnu1.img`（带 loader-phone.efi） | 2365440 | f3499a49c2d7ed229f0b375386e92522154363d5593b51ff4554e06e7593bbcc |
| payload（VM `~/haotian-payload.bin`） | 157240 | e9ea7688160ad2805d2194ca0f3ec5eca9f45a9a06c66927f875bdd9601229ed |

loader 构建：`EXTRA_CFLAGS='-DDIRECT_PHONE_PLAT -DPHONE_PLAT_HAOTIAN' ./build.sh`
（clang 21.1.8 + lld-link；BUILD_ID 未设 → getvar build-id 报 unknown；version 3a77e8eb653c-dirty）。
打包：`set -a; . ~/kxnu/common/devices/haotian.conf; set +a;
python3 ~/kxnu/mkxnuimg.py --mode DEBUG -p ~/haotian-payload.bin -o ~/Mu-haotian-xnu1.img`

## 首次上机预期（xnu1）

1. UEFI 屏幕日志与 debug11 相同；BDS 后不再停在 `Failed to find an Operating System!`。
2. loader 打印 `== XNULOADER v3 ==`、`CurrentEL=`（**Gunyah/EL1 假设首次实测**）、
   `display 1440 x 3200 at fc800000`（或无 GOP 时 `display assumed at ...`）、`platform haotian`。
3. 无内核 payload：loader 进菜单/等 USB；异常或 loader 返回 → 约 34 s PSCI 自动复位，可反复试。
4. USB 日志通道若通，主机侧用 K90 的 `xl` 工具抓（下一步接入）。

## 后续

- 接入 `xl log` 主机工具（~/kxnu/tools），验证 loader USB 自驱在 haotian 是否可用。
- loader 的 UFS survey 输出将回答 ICE/SMMU 真实状态（比 UEFI 阶段猜测可靠）。
- 内核 payload：xnu-12377 经 macos-26 GA 云编译，haotian 版平台文件已备（~/kxnu/common/devices/）。

## ★ xnu1 实测（12-08 15:51）—— 启动链全通

`fastboot boot Mu-haotian-xnu1.img` 后主机直接用 **fastboot.exe**（无需 xl：它是 Linux 脚本，VM 无 USB 直通）：

```sh
FB="/c/Users/28130/Downloads/Xiaomi-QC解锁BL工具v2.5Plus/tools/fastboot.exe"
"$FB" devices -l                       # xnuloader  fastboot
"$FB" getvar product                   # product: xnuloader
"$FB" getvar version-bootloader        # 3a77e8eb653c-dirty
"$FB" oem log && "$FB" get_staged D:/haotian-uefi/loader-xnu1.log
```

设备：`USB\VID_18D1&PID_D00D\XNULOADER`（WinUSB / AndroidUsbDeviceClass / Status OK）。
loader 的 VID/PID 与标准 fastboot 相同、接口 ff/42/03，所以主机驱动直接可用。

日志要点（`loader-xnu1.log`）：
- `CurrentEL=1` → Gunyah/EL1 假设实测确认；
- `display 1440 x 3200 at fc800000` → GOP 正常；
- `ufs: block service: 135 partitions and 6 units` → loader 自带 Native UFS 驱动（skip_ufs_arbitration），
  UEFI 侧 UFSDxe/ICE 的全部疑云作废；
- `probe boot_a/misc/metadata/logfs/sclogs read=0` → 块设备可读（boot_a 全零因 fastboot boot 不落盘）；
- `usb: started` → loader 用 `QCOM_USB_DEVICE_GUID.start_ex()` + 先 signal `QCOM_USB_INIT_EVENT_GUID`(1C0CFFCE)
  拉起控制器，绕开闭源 `UsbfnDwc3Dxe` 的坑（CDC-ACM 当时没做 signal 这一步）。

### 修复：platform 识别

xnu1 日志为 `platform annibale`。loader 的匹配循环**没有 break**，
haotian 与 annibale 的 `fb_base` 同为 `0xFC800000`，haotian 放数组首位会被后者覆盖。
`tools/port-loader-haotian.py` 已加 reorder（haotian 放末位），重新出镜像：

| 文件 | 大小 | SHA256 |
|---|---|---|
| `D:/haotian-uefi/Mu-haotian-xnu2.img` | 2365440 | fcfd9f8bc091df7db4fce20b76eedb448410b6e1eab36423566d320da63a367f |

payload sha256 `50d1211abc51b9cc223ce7581c579a536ef2413e3e41726a08a1dfc54717becb`。预期 `platform haotian`。

### loader 的 fastboot 命令面

`stage payload.bin`（换 payload，无需重刷固件）/ `oem run [N]` / `getvar result`（阻塞等内核返回）/
`get_staged log.txt` / `oem hang` / `reboot` / `oem ramdisk`（K90 用法，haotian 待验证）。

