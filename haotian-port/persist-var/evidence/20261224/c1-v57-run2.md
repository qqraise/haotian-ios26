# C1 身份 v57 第二次单变因实机轮次（2026-12-24，180 s 完整）

## 档案与单一变因
- 与第一轮相同载荷：`payload-c1-v57.bin`
  `2f034c885a3bdfe55feaae180ee58599bcd0d72247f5c4c64ae7f91fdbce4378`
  （entries 含 `identity=v57\0`；内核 packed `a7ffe6e4428357e50c45ba80d7403f9582b493bd29803dfc5965398666131ca8`
  源本地 CI `7041f81b…`；RAM 盘 `ramdisk-services-sb26.apfs` `bccf8b326366eb4b11dfe30d0b3549e1986d9445261bdd1bf3f3a6f9a6f31be0`；
  loader `Mu-haotian-dsu-batt-ab-03.img` `30ee1db2…`；指纹 `f61fa44841707782`）。
- 唯一变因仍是 loader `identity=v57`（本轮未改音讯 shim、未改感测器或其它 cmdline）。
- 输出：`c1-v57-run2`（`boot_autolock_monitor.py --seconds 180 --initial-delay 30 --step 10 --keep-every 30`）。

## 结果
- **180 s 完整存活**：`survived_seconds: 180`、`result_after_stop: returned 1441823 0`、`android_restored: true`。
- 身份生效：
  - `payload entry 'identity' size 4`
  - `identity v57`
  - `GenericARMPE: platform "V57AP"`、`hardware target : v57ap`
  - `Darwin 25.6.0 iPhone18,3`（`uname` 同样为 `iPhone18,3`）
- 安全/稳定：`Misconfigured` 0 次、`THE KERNEL HUNG` 0 次、`EXC_CORPSE` 0 次、无真正 panic（唯一含 `panic` 的字串是 `no darwin_nvram: NVRAM and panic logs are not kept`）。
- B3 测试音仍正常，保护输入有两声道峰值：
  - `input poll #0 t_ms=50 T=18397/18397 B=0/0`
  - `input poll #2 t_ms=351 T=0/18397 B=17515/17515`
  - `input poll #4 t_ms=738 T=18397/18397 B=17515/17515`
  - `input poll #6..#11` 衰减后回 0；双功放 play→standby，无保护停止。
- 音讯 shim 未改，仍注入 `iPhone16,2 / D84AP / MG 0xaf4ede83`；系统 `sound_test` 仍为
  `route: 0 outputs`、`QueueStart -66680`（既有系统铃声路由缺口，与本轮 v57 无关）。
- 第一轮 `c1-v57-run1` 的 140 s 中断原因为外部并行 B4 轮次 `oem stop`；第二轮无并行干扰，完整跑满 180 s。

## 备注
- 日志级 C1 已完成；设定页/图示/状态列的人工目视外观确认尚未另拍截图，若要逐项目视可在下一轮空档补。
