# C1 身份 v57 目视截图确认（2026-12-25）

## 目的与单一变因

补齐 C1 身份 `v57` 的 UI 目视确认：在 `payload-c1-v57.bin`（与 `c1-v57-run2` 相同）下进入 iOS，分别截取「设置 → 通用 → 关于本机」与主屏幕，核对机型/版本/状态栏/图标以及是否出现 `Misconfigured` 弹窗。

- 唯一变因仍为 loader `identity=v57`；本轮未改载荷、音讯 shim、感测器、cmdline 或分区。
- 只使用临时 `fastboot boot`、loader DSU demand、`oem run`、`oem screenshot`/`oem log` 与 `oem stop`；未执行 `fastboot flash`、`erase`、`set_active` 或任何分区写入/擦除。

## 输入档案（本机 `.tmp`）

| 输入 | SHA256 | 说明 |
|---|---|---|
| loader `Mu-haotian-dsu-batt-ab-03.img` | `30ee1db2f413c4319ee816b3abfa9836435dd5a1b749b3f9a2f3a3e43c48eecd` | 同上轮 |
| 载荷 `payload-c1-v57.bin` | `2f034c885a3bdfe55feaae180ee58599bcd0d72247f5c4c64ae7f91fdbce4378` | `--identity v57`，与 `c1-v57-run2` 同档 |
| packed kernel | `a7ffe6e4428357e50c45ba80d7403f9582b493bd29803dfc5965398666131ca8` | 本地 CI 源 `7041f81b…` |
| RAM 盘 `ramdisk-services-sb26.apfs` | `bccf8b326366eb4b11dfe30d0b3549e1986d9445261bdd1bf3f3a6f9a6f31be0` | `sb26` 服务盘 |
| DSU 指纹 | `f61fa44841707782` | 仅本机 |

监控脚本：`boot_autolock_monitor.py --stay --seconds 180 --initial-delay 30 --step 10 --keep-every 30 --fingerprint f61fa44841707782`。在两页截图完成后手动终止监控并直接取图；因此本轮没有 `state.json`，但 `commands.jsonl`、`timeline.jsonl`、`running-about.log`、`running-home.log` 及 `t0030.log`–`t0120.log` 均完整留在本机目录 `.tmp/local-inputs/work/c1-v57-screenshot-run1/`。

## 截图与目视结果

`fastboot getvar screen` 返回 `screen: 1440 3200 5760 bgra`；每张 raw 为 18,432,000 B（BGRA，每行 5760 B）。仓库预览统一缩至 720×1600 JPEG，原始 raw/日志只留本机 `.tmp`。

### 关于本机

![关于本机：iOS 26.6.2、iPhone 17、MQAC2LL/A，序列号值已遮蔽](c1-v57-about.jpg)

- 标题「关于本机」；「名称」`iPhone`；「iOS版本」`26.6.2`；「型号名称」`iPhone 17`；「型号」`MQAC2LL/A`。
- 「序列号」右侧值在仓库预览中已整块遮蔽（原始截图仅存 `.tmp`，不入库）；原始值疑似身份占位串，仍按不提交序号处理。
- 状态栏时间 `21:47`、电量 `84%`（充电图标）正常；页面未见 `Misconfigured` 提示或异常弹窗。
- 「Wi-Fi地址」「蓝牙」显示「不适用」，属本轮载荷未启 Wi-Fi/蓝牙，非 C1 判据。

### 主屏幕

![主屏幕与状态栏正常，天气组件因未启 Wi-Fi 显示不可用](c1-v57-home.jpg)

- 状态栏时间 `21:50`、电量 `83%`（充电图标）正常；壁纸、Dock、应用图标与日历组件显示正常。
- 天气组件显示「天气不可用」，本轮载荷未启用 Wi-Fi，属预期；未见 `Misconfigured` 弹窗。
- 用户在场分别在「关于本机」与主屏幕停留查看后回复「好了」，完成目视确认。

## 日志计数

`running-about.log` 与 `running-home.log` 为 loader 1.3 MB ring 快照，计数一致：

| 判据 | running-about.log | running-home.log |
|---|---:|---:|
| `identity v57` | 1 | 1 |
| `V57AP` | 1 | 1 |
| `Darwin 25.6.0 iPhone18,3` | 2 | 2 |
| `Misconfigured` | 0 | 0 |
| `THE KERNEL HUNG` | 0 | 0 |
| `EXC_CORPSE` | 0 | 0 |
| `panic` 字串（均为 NVRAM 说明行） | 1 | 1 |

唯一含 `panic` 的行为 `ufs: darwin_var is an APFS container; no darwin_nvram: NVRAM and panic logs are not kept`，不是内核 panic。

## 收尾

- `fastboot -s xnuloader oem stop` 后 `getvar result` 返回 `result: returned 1441823 0`。
- `fastboot -s xnuloader reboot` 后等待恢复 Android，确认 `sys.boot_completed=1`、`ro.product.device=haotian`、`ro.boot.slot_suffix=_a`。

## 边界与本机原始产物

本机目录 `.tmp/local-inputs/work/c1-v57-screenshot-run1/` 保留以下原始文件（不入库）：

| 档案 | SHA256 |
|---|---|
| `screen-shot1.raw`（关于本机） | `9e52ec52fc5b9f5a97a079ab068c2b66fbccf61306b4ec186a1e61f02fcaaa28` |
| `screen-shot1.png`（未遮蔽，勿入库） | `55a12d0d8843bbb44bac0190893fcf97fb849e3f649e5628ce196a363c591c5c` |
| `screen-home.raw` | `6e8493898dbd4f74b8027f60a524119adf91538abfa5cb11d77774f30193b756` |
| `screen-home.png` | `5d79e4d4f50a7869451e04940a1e16691221cea262d923e006c169532684b419` |
| `running-about.log` | `a2d2994d5ac42ffcd1ce6059ad0411073a9434bc6de5b92c783ecdf3dffa0373` |
| `running-home.log` | `a10c43fa4942dfbf459e88db45883948b13847fb88157da8b20d4bec5c657353` |
| 仓库预览 `c1-v57-about.jpg` | `8b4406bc2f678d4dc2c745b6474e8270cc782ac9a94926c11ca253e895042e37` |
| 仓库预览 `c1-v57-home.jpg` | `75a73417f1c4d33b58e314c54bc9fcfab9014dfcbfb128740ae7b801ca36c56e` |

## 结论

**C1 身份 `v57` 通过（实机日志＋用户目视截图）**：身份行、机型/版本、状态栏与主屏幕正常，无 `Misconfigured`／hung／kernel panic，Android `_a` 已恢复。
