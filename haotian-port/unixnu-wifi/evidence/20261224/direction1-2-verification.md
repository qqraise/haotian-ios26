# UniXNU 栈：方向 1／方向 2 查证与 run5 无效轮更正（2026-12-24）

状态：方向 1（板级位址／lowdma）**排除**；方向 2 原候选（PCIe0 视窗并发）**不成立**，
run5 的 `UEFI EXCEPTION` 是「同一 loader 会话在旧内核跑过后再次 `stage`／`oem run`」触发的
loader 前置 cache-clean fault，不是 UniXNU 板级或驱动程式。B4 仍「未通过」。

## 1. run5 的异常其实在 loader 进入内核之前

`b4-unixnu-run5/latest.log`：
```
UEFI EXCEPTION type=0 elr=cea39f50 esr=96000010 far=ccc00000 lr=cea39eb4 sp=a764b2a0 spsr=80000205
loader image base cea31000 (elr offset 8f50)
```

反组译 `loader-phone.efi`（`loader-dsu-batt-ab-03-...`，连结基底 `0xa1000000`，`.text` 在
`0xa1001000`）：
- 执行时 base `0xcea31000`、ELR `0xcea39f50` ⇒ offset `0x8f50` ⇒ 连结位址 `0xa1008f50`。
  `a1008f50: dc cvac, x13`——`clean_dcache()` 的 cache-line 回圈。
- LR `0xcea39eb4` ⇒ `a1008eb4`，正好在 `a1008eb0: blr x8`（呼叫 `BS->get_memory_map`）之后。
- 原始码对应 `haotian-port/persist-var/loader/loader_05_layout_run_kernel.inc:1039-1050`：
  `kernel_resources_held = 1` 之后、`jump_to_kernel()` 之前，逐一清理 UEFI 记忆体描述符的
  `clean_dcache(d->phys_start, d->phys_start + (d->pages << 12))`。
- `esr=0x96000010`：EC=0x25（同 EL 资料中止），DFSC=0x10（synchronous external abort，**不是**
  translation fault level 0；旧记录写错）。`far=0xccc00000` 落在 lowdma
  `0xc6831000..0xce831000`（offset `0x63cf000`）内，但存取者是 loader 自己的 `dc cvac`，
  不是内核、不是 PCIe、不是板级程式。

⇒ 这轮内核**根本还没被跳转进入**（`jump_to_kernel` 在 clean loop 之后）；`unixnu_wifi_board_start()`、
`nw_wifi_start()`、PCIe step 10 不可能执行。

## 2. run5 的启动方式（无效轮）

- run4（`payload-b4-unixnu2.bin`，内核 `dee2c199`，step 10 旧入口）由 monitor 从 Android 全新开机，
  正常跑到 iOS 桌面，15:43:04 仍在 `result: running 0 0`。
- 上一轮会话手动发 `oem stop`，run4 内核返回（`result: returned 1441956 0`），**没有重开 loader**。
- 15:43:26 在同一 loader 会话直接跑 `oem dsu demand`（因 `dsu_demand_on` 已是 1 而失败）、
  `stage payload-b4-unixnu3.bin`、`oem run`（`b4-unixnu-run5/commands.jsonl`）。
- `b4-unixnu-run5/latest.log` 没有 `largest free block`、`phys window`、`low DMA memory` 这几行，
  且 `dsu: demand view 141` 累计 `77477 reads`（run4 为 `0 reads`）⇒ 确认是同一个已跑过内核的
  loader 会话（`win_size`、`low_dma` 静态值沿用）。
- 这个「旧内核跑过后的同一 loader 再跑第二个 payload」路径不是正常启动流程；loader 自己的
  `kernel_resources_held`／UEFI 记忆体状态已不是干净启动前的状态，第二轮的 `run_kernel()`
  在跳转前的 `dc cvac` 清理就 fault。正常流程（`boot_autolock_monitor.py`）每次都是
  Android → bootloader → `fastboot boot loader` 的全新 loader。

## 3. 方向 1 查证（板级／lowdma）：排除

| 项目 | 依据 | 结论 |
|---|---|---|
| `mhi_pcie_radio_memory()` 与 `mhi_pcie_fw.c` 的 DMA 池 | `mhi_pcie_fw.c:219`：`return dma_alloc_aligned(bytes, 4096, pa)`；`dma_alloc_aligned()` 使用同一个 `static dma` 与单调 `dma.used` 游标（`mhi_pcie_fw.c:163-196`），`dma_open()` 只映射一次 `lowdma=`／`lowdma_mb=`；超出 `dma.size` 回 NULL、不越界 | 同一个池，不是两个重叠池；无越界 |
| `u_dma_alloc`／`u_msi_target` | `board/unixnu_wifi_board.c:131-137` 走 `mhi_pcie_radio_memory`；`:343` 的 `u_msi_pa` 也是同池 4 KiB；`:255-263` 回传 `u_msi_pa` 的 lo/hi | 位址在 128 MiB lowdma 内（< 4 GB），非 `0xccc00000` 的来源 |
| `u_cfg_read/write` | `:222-251` 走 `mhi_pcie_ep_conf_read/write`；`mhi_pcie.c:441-450` 是 `rd/wr(conf + (where & ~3u))`；`conf = ml_io_map(CONF_PHYS 0x40100000, CONF_SIZE 0x1000)`（`mhi_pcie.c:145-146,311`）；offset 只来自 PCI header／capability 链（< 0x1000） | 限于 4 KiB 配置窗口，无法碰 `0xccc00000` |
| 时序 | `unixnu_wifi_board_start()` 只在内核 step 10 执行；run5 在 `jump_to_kernel` 之前就 fault，无内核日志 | 板级程式未执行 |

⇒ 方向 1 排除，不需要修改 `board/unixnu_wifi_board.c`。

## 4. 方向 2 查证（loader／内核所有权）：不是 PCIe0 视窗

方向 2 原本候选（loader `config_window()` 与内核 step 10 `iATU` remap 并发）也不成立：
run5 根本没进内核，loader 在跑自己的 `clean_dcache`。真正命中的是所有权问题的另一种：
**loader 只能在全新启动的会话中跑一次 payload**；旧内核返回后（即使 `oem stop` 回
`returned ... 0`、画面已清空）不能原地 `stage`／`oem run` 第二个 payload。

修正做法：所有 UniXNU 上机轮次一律走 `boot_autolock_monitor.py`（Android → `reboot bootloader`
→ `fastboot boot loader` → demand → stage → oem run），不使用「同一 loader 会话第二轮」流程。
（loader 的 `oem run` 并未像 `oem hang` 一样以 `live`／已跑过状态挡下第二轮，列为可选加固，不在本轮改动。）

## 5. 更正后的首个有效轮（run6）

- 载荷 `payload-b4-unixnu3.bin` `68710f90`（打包 `fa4c2a0a`、本地内核 `585fd19d`；RAM 盘
  `ramdisk-wifi-sb26.apfs` `f30ea68c`、bootstrap `4bf011b5`、loader `dsu-batt-ab-03` 不变）。
- 以标准 monitor 从 Android 全新启动（`.tmp/local-inputs/work/b4-unixnu-run6`）：
  - 不再有 `UEFI EXCEPTION`／`firmware-fault`；载荷正常进入内核。
  - 内核日志可见 `minicrypto: registered`、PCIe0 供电／PHY／各 regulator 正常、`pcie: power: ...`。
  - 内核在 30 秒内即返回 loader：`result: returned 138884 0`（日志 138,884 B，属提早返回／
    需看完整内核日志判定；不是 loader fault）。monitor 先发 `oem log` 会把 loader 返回时
    `compose_logs(klog, len)` 的完整 `out_buf` 覆盖成 32 KiB loader log，故 run6 只留下 32,767 B；
    下一轮（run7）改为轮询 `result`、一返回立即 `get_staged`，不先发 `oem log`，以取得完整
    138,884 B 日志定位提早返回原因。

## 6. 产物 SHA256

- `payload-b4-unixnu3.bin`：`68710f90bc80c45ee8ad2d00d7e480b54d437d428508a09ffe09b780d26b0954`
- `kernel-packed-unixnu3`：`fa4c2a0a971716d6699c399cd1a5cf38fbea0c0ebc064cba98206826b39f88cb`
- run4 payload `b537ac20b896e3a8e4957d6e71796a586e0d0ddee518bd544a47200d2c6144e4`（对照）
