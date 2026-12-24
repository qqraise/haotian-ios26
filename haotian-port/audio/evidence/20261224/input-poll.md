# B3 `AUDIO_IN_MAX` 快速轮询（2026-12-24，主机测试）

## 问题
`b3-diag-run1` 的完整 diagnostic snapshot 太慢，0.6 s 测试音可能在两次 snapshot 之间结束，导致只看到
T 的一次 `AUDIO_IN_MAX=0xc`、B 全程 `0`，无法建立 T/B 两声道的 100 ms 时间线，也无法判断 0.6 s
测试音（T 0.2 s、B 0.2 s、双声道 0.2 s）在保护输入端的实际峰值。

## 改动
- `haotian-port/audio/haotian_cs35l43_play.inc`：
  - 新增 `haotian_play_input_poll()`：从已验证 WMFW metadata 与 live algorithm table 解析一次
    `AUDIO_IN_MAX` 位址，之后每次 health poll 只读 T/B 两个 `AUDIO_IN_MAX`；最多 12 次（约 1.2 s）。
    不改任何可写控制、不改保护或增益。
  - 每次印出 `haudio: input poll #N t_ms=... T=<current>/<peak> B=<current>/<peak> ok=...`。
  - 全量 snapshot 加 `#count t_ms=...` 标题。
  - power-on 时重设轮询状态与 start time。
- `haotian-port/audio/test_play_host.c`：更新 `diagnostic-window`/`diagnostic-off` 期望，检查 poll 次数与
  `AUDIO_IN_MAX` 读取次数（含失败路径不读）。
- `haotian-port/wifi-peach-20261215/preflight.py`：B5 前检加入 `pcie_sleep_clock=board pcie_smps_hpm=1
  pcie_aop_pdc=1` 与 `brh*`/`gng*` 模拟韧体集检查；`haotian-port/persist-var/scripts/build_payload.py --bt`
  自动追加这些开机参数。

## 验证
### 主机测试
- `python3 haotian-port/audio/test_play.py <local cs35-local.bundle>`：14 个模式全部通过（含 ASan/UBSan、
  `diagnostic-window` 与 `diagnostic-off`；用本机生成的 `.tmp/local-inputs/audio-fw/cs35-local.bundle`）。
- `test_tdm.py`、`test_serial.py` 通过。

### 实机日志（2026-12-24，本地 CI 内核）
- 本地 CI 修正 minicrypto clobber 后内核 `7041f81b…`，`pack_kernel.py` 打入本地音频固件 →
  `a7ffe6e4…`；RAM 盘 `ramdisk-services-sb26.apfs` `bccf8b32…`；B3 载荷
  `payload-b3-inputpoll-fixed.bin` `6f357758…`（`--audio --audio-tone --audio-diag --return-after 0`）。
- 监控 output `b3-inputpoll-run2`：`survived_seconds=45`、`result_after_stop=returned 21706…`、
  `android_restored: true`；无 protection stop。
- 关键输入端时间线（`b3-inputpoll-run2/final.log`）：
  ```
  haudio: dual protected amplifiers playing
  daudio: haotian test tone queued 28800 frames (T, B, both; normal PCM guard)
  haudio: input poll #0 t_ms=50 T=18397/18397 B=0/0 ok=1
  haudio: input poll #1 t_ms=237 T=18397/18397 B=0/0 ok=1
  haudio: input poll #2 t_ms=340 T=1/18397 B=17515/17515 ok=1
  haudio: input poll #3 t_ms=445 T=0/18397 B=17515/17515 ok=1
  haudio: input poll #4 t_ms=636 T=13051/18397 B=17555/17555 ok=1
  haudio: input poll #5 t_ms=738 T=18397/18397 B=17515/17555 ok=1
  haudio: input poll #6 t_ms=839 T=15/18397 B=18/17555 ok=1
  haudio: input poll #7 t_ms=1026 T=0/18397 B=0/17555 ok=1
  ...（至 #11，t_ms=1535）
  ```
  T 峰值 18397、B 峰值 17555，序列符合测试音 `T 0.2 s → B 0.2 s → both 0.2 s`；两颗功放保护后
  `AUDIO_IN_MAX` 都收到非零输入。
- **完成**：2026-12-24 再播 `b3-tone-listen2`（同样 T→B→both，T 峰值 18407、B 峰值 17515），用户在听完后确认「可以了」，B3 完成标准（用户确认两颗喇叭有声）达成。
  先前 `b3-tone-run1` 已由用户确认测试音有声；`b3-tone-listen2` 为独立重播轮次。
