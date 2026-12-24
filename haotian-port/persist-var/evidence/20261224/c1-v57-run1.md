# C1 身份 v57 第一次单变因实机轮次（2026-12-24）

## 档案与单一变因
- 唯一变因：payload 增加 `identity` entry = `v57\0`（`build_payload.py --identity v57`）。
- 内核：本地 packed `a7ffe6e4428357e50c45ba80d7403f9582b493bd29803dfc5965398666131ca8`
  （本地 CI 源 `7041f81b…`，未改内核）
- RAM 盘：`ramdisk-services-sb26.apfs` `bccf8b326366eb4b11dfe30d0b3549e1986d9445261bdd1bf3f3a6f9a6f31be0`
- 载荷：`payload-c1-v57.bin`
  `2f034c885a3bdfe55feaae180ee58599bcd0d72247f5c4c64ae7f91fdbce4378`
  （`--audio --audio-tone --audio-diag --identity v57 --return-after 0`；
  entries：`cmdline identity kernel memsize ramdisk rdimage`）
- loader：`Mu-haotian-dsu-batt-ab-03.img` `30ee1db2…`；DSU 指纹 `f61fa44841707782`
- 监控：`boot_autolock_monitor.py --seconds 180 --initial-delay 30 --step 10 --keep-every 30`
  output `c1-v57-run1`（快照保留到 `t0120.log`）

## 实机日志结果
- loader/DeviceTree identity 已生效：
  - `payload entry 'identity' size 4`
  - `identity v57`
  - `GenericARMPE: platform "V57AP"`、`hardware target : v57ap`
  - `Darwin 25.6.0 iPhone18,3`（先前预设为 iPhone10,3/D22）
  - `init: skipping V57 camera resource mount (not present on this system volume)`
- 所有 t0030/t0060/t0090/t0120 快照均无 `Misconfigured` 字样、无 panic/corpse；SpringBoard 成功起桌面。
- B3 测试音在 v57 身份下仍正常送出 T/B 讯号：
  - `input poll #0 t_ms=49 T=18397/18397 B=0/0 ok=1`
  - `input poll #3 t_ms=502 T=0/18397 B=17515/17515 ok=1`
  - `input poll #4..#11` 后回到 0；双功放 play→standby，无保护停止。
- 音讯 shim 仍照旧注入 `iPhone16,2 / D84AP / MG 0xaf4ede83`（本轮未改 `audio_identity.c`）；
  系统 `sound_test` 仍是 `route: 0 outputs`、`QueueStart -66680`（与先前系统铃声路由缺口一致，非本轮新增）。
- 本轮在约 140 s 时 loader 被外部 `oem stop` 返回（`result: returned 1441823 0`，
  monitor 记为 `LEFT LOADER`，Android `_a` 已自动恢复）；非 kernel panic，另有并行 B4 实验占用同一手机。

## 尚未完成
- 180 s 完整窗口与 UI 人工确认（设定页机型/图示/状态列是否正确、是否完全没有 Misconfigured 对话框）尚未取得；
  本轮只能算「实机日志初步通过」，C1 不宣称完成。
