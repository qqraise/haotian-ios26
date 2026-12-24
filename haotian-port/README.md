# haotian 移植工作区（第一步产物）

2026-12-07。在本地 VMware 虚拟机（`192.168.X.62`，Ubuntu 26.04，12C/9G）上完成。

## 本目录内容

| 文件 | 来源 | 说明 |
|---|---|---|
| `haotian.conf` | `common/new-device.sh haotian haotian.dtb` | 设备 profile，`common/build.sh` / `common/run.sh` 读取 |
| `haotian.platform.c` | 同上 | `struct platform`，粘到 `xnuloader/platform_private.h` 并注册到 `platforms[]` |
| `../haotian.dtb` | `adb exec-out su -c 'cat /sys/firmware/fdt'` | 手机原生设备树，949,118 字节，magic `d0dfeed` |
| `firmware-inventory.md` | 官方 `images` 包 | 分区表、UEFI 加载地址、boot v4 口径、Gunyah 四件套 |
| `panel-o2_42_02_0a.md` | `dtbo.img` + 合并 DT | 面板时序、DSC、供电、亮度 |
| `panel-init-sequence.md` | 合并 DT 的 `qcom,mdss-dsi-on-command` | **完整 221 包 init 序列**、11 档刷新率对照、供电与复位；由 `tools/panel-dst.py` 生成 |
| `backup-manifest.md` | `adb exec-out su -c dd` | B 槽 7 个分区的备份清单与还原命令（文件在 `D:\haotian-backup`） |
| `MemoryMapLib.c` | `tools/gen-memmap.py` 生成 | haotian 的 UEFI 内存图，80 条、零重叠；直接放进 `haotianPkg/Library/MemoryMapLib/` |
| `MemoryMapLib.inf` | 照抄 dada，换了 `FILE_GUID` | 与上面配套 |
| `uefi-memory-map.md` | 同上生成 | 与 dada 的逐条差异、被切开/取消的条目、落地步骤 |
| `haotian.toml` | 参照 `Resources/Configs/dada.toml` | `build_uefi.py -d haotian` 读的构建配置 |
| `el2-gunyah-strategy.md` | 设备树 + uefi-dada + kxnu 交叉核对 | Gunyah/EL2 决策、验证方法、`fb_base` 撞车问题 |
| `uefi-haotian.md` | `tools/fork-haotian.py` + 实机构建 | **Mu-Silicium 已移植并构建出 `Mu-haotian.img`**：产物结构、逐条改动依据、风险、上机步骤 |
| `ufs-and-usb-findings.md` | UEFI 二进制/配置/实机交叉核对 | USB 死锁、UFS 驱动链、debug7 三项修正与上机判据 |

> 注：UEFI 调试轮次的实验目录（`debug7/`～`debug11/`、`DualSerialPortLib/`、`UefiTraceDxe/`、`UsbCdcAcmDxe/`）已从本基线仓库删除——USB CDC-ACM 串口路线已作废（见根目录 `DEAD-ENDS.md` 第 1 节）。原镜像、校验清单与可重复构建说明在档案仓库 `qqraise/haotian-ios26-port`。

仓库在虚拟机 `~/kxnu`（`iola1999/hackios-xnu-kernel`，分支 `k90-port`，depth 1，16 MB）
和 `~/udada`（`7Night-kqx/uefi-dada` + 全部 submodule，Mu-Silicium 树）。

## 自动读出的值（已核实）

- **GIC**：dist `0x16000000` / redist `0x16080000` —— 与 K90 完全相同
- **核心**：8 核，MPIDR `0x0,0x100,0x200,0x300,0x400,0x500,0x10000,0x10100`
- **大小核**：`small_cores = 0x3f`（前 6 核 `capacity-dmips-mhz=0x700`，2 个 prime 是 `0x766`）

## 仍是 TODO 的字段

| 字段 | 卡在哪 | 怎么拿 |
|---|---|---|
| `FD_BASE` / `FD_SIZE` | **已定**：`0xA7100000` / `0x300000` | 官方 `uefi.elf` 链接在 `0xA7000000`、长 `0x2B3000`，窗口是 `0xA7000000..0xA7400000`；K90 的 shim 占前 1 MiB，FD 从 1 MiB 处起。见 `firmware-inventory.md` §3 |
| `PAYLOAD_BASE` | 沿用 K90 的 `0xF0000000` | 同 SoC + 同 BootShim；真机第一轮若撞车再挪 |
| `fb_base` | **已定**：`0xFC800000` | haotian 的 `splash_region = <0xFC800000 0x2B00000>`，与 dada 的 `Display_Reserved` 逐字节相同。但和 annibale 同址，**不能只靠它区分机型**，见 `el2-gunyah-strategy.md` §5 |
| `io_base` / `io_size` | 沿用 `0x00400000` / `0x3FC00000` | 设备树 `soc.ranges = <0 0 0 0xffffffff>`；`MemoryMapLib.c` 里 UFS/QUP/USB/TLMM/AOSS 的窗口已逐条列出并核对 |
| `LOADER_CFLAGS` | 空 | 若 haotian 的 UEFI 不提供 GOP，就要加 `-DDIRECT_PHONE_PLAT`——但那个宏目前硬编码 `platform_annibale`，用之前要先改成可配置 |
| `FIRMWARE` | 空 | 逐项从 Android 侧取（GPU/Wi-Fi/BT/ADSP），见 PORTING §4 |

## 固件与系统盘（在虚拟机上，不在本目录）

`~/ipsw/dec/`：

| 文件 | 字节 | 用途 |
|---|---:|---|
| `094-96558-090.dmg` | 9,758,048,256 | OS 系统根卷（os.dmg） |
| `094-95851-092.dmg` | 5,261,754,368 | Cryptex1,SystemOS（systemos.dmg） |
| `094-96441-094.dmg` | 14,680,064 | Cryptex1,AppOS（appos.dmg） |
| `094-95494-093.dmg` | 180,355,072 | Ap,ExclaveOS（iOS 26 新增） |

尺寸与 K90 文档 §7 的记录逐字节一致，说明取的是同一套系统。

## 关键经验：AEA 怎么解

iOS 26 的 IPSW 里 `OS` / `Cryptex1,SystemOS` / `Ap,ExclaveOS` 都是 `.dmg.aea`，`7z` 解不开，`hdiutil` 也帮不上。可行路径（Linux 端全自动）：

```bash
# 1) 取容器（会原样吐出 .dmg.aea）
ipsw extract --dmg fs  <ipsw> -o out/      # OS
ipsw extract --dmg sys <ipsw> -o out/      # SystemOS
ipsw extract --dmg app <ipsw> -o out/      # AppOS（本来就是明文）
# 2) 每个文件单独解密钥（auth data 内嵌，不需要联网，也不需要 FCS）
ipsw fw aea -k file.dmg.aea                # → base64:xxxx
# 3) 解密
ipsw fw aea -b <base64key> file.dmg.aea -o out/
```

要点：**密钥是按文件走的，不是一把通用钥匙**；两个 9 GB 的文件各有自己的 key。

## 第二步：UEFI 内存图与 EL 策略

`uefi-dada`（`7Night-kqx/uefi-dada`，Mu-Silicium 的 fork，main 分支 2026-11-05）里的 `Platforms/Xiaomi/dadaPkg`
就是 haotian 的直接模板，`device-tree/sm8750-xiaomi-dada-mainline.dts` 是同款 SoC 的主线设备树。

三件事已经定下来：

1. **`FD_BASE=0xA7100000` / `FD_SIZE=0x300000` 成立。** dada 的内存图是 `FD_Reserved 0xA7000000 +1 MiB` +
   `UEFI_FD 0xA7100000 +3 MiB`，而 haotian 的官方 `uefi.elf` 恰好在 `0xA7000000` 起 `0x2B3000`，整个窗口装得下。
2. **内存图已按 haotian 自己的 `reserved-memory` 重算**，`MemoryMapLib.c` 80 条、校验过零重叠。几个关键差异：
   `gunyah_hyp_region` 18 MiB 必须保留；`ramoops` 在 `0xA3500000`（正好是 dada 的 demura 区起点）；
   `hwfence-shmem` 落在 dada 那个 1.9 GB `DXE_Heap` 里，所以堆被切成两段而不是删掉。
3. **Gunyah 不关、XNU 不上 EL2**，按 EL1 设计；`CurrentEL=` 那行日志本来就有，第一次上机照读即可。

顺带修掉一个会误事的字段：`new-device.sh` 生成的 `platform_haotian` 缺 `gic_redist_size`/`gic_redist_stride`/
`psci_hvc`（缺省全 0 → redist 会退到 1 MiB/128 KiB 的默认值），已按设备树补成 `0x200000`/`0x40000`/`0`。

## 第三步：`uefi-haotian` 已构建

`Mu-haotian.img` 2,183,168 字节，SHA256 `202e7408…`，在 `D:\haotian-uefi\`。详见 `uefi-haotian.md`。

从 `dadaPkg` fork 出 `haotianPkg`（`tools/fork-haotian.py`），板级项全部有实机依据；`PmicKeysDxe` 一行没改
（haotian 的 `key_vol_up` 确实在 PM8550 SID1 gpio6）；`Binaries/haotian` 是 `Binaries/dada` 的逐字节拷贝
（dada 本身又是 dodge 的拷贝，`diff -rq` 无差异）。

这台虚拟机连不上 `github.com`，所以 submodule 走 `api.github.com` 读 SHA + `codeload` 取内容，
发布资产走 `api.github.com/.../releases/assets/{id}` + `Accept: application/octet-stream`（sha256 对得上）。
Mu_Basecore 还有 9 个嵌套 submodule，edk2toolext 的三个外部依赖（`Mu-Basetools` / `mu_nasm` /
`onecrypto-bin`）手动落盘到 `<描述文件目录>/<name>_extdep/`。

两个坑记一下：

- **必须先 `mkdir Build`**，否则 `build_uefi.py` 会跑 `--setup`/`--update`，而这棵树没有 `.git`、github.com 也不通。
- **`verify()` 只看 `extdep_state.yaml` 里的 `version`**，校验好糊弄，但工具二进制必须真的在；
  `GenericShellWrapper` 根本不读 `EDK_TOOLS_BIN`，只找 `BaseTools/Source/C/bin/<cmd>`。
