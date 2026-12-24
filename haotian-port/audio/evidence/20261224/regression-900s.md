# 综合回归一轮：正式 audio-d27 载荷 900 s（2026-12-24）

## 目的
不改任何代码，用当前正式产物集合重跑 B1 标准的 900 s 稳定性回归，
确认最新官方载荷（系统铃声路由身份 `d22`／`iPhone10,3`→实际 shim 输出
`iPhone14,7`／`D27AP`）在长时间运行下保持稳定，且音频路径在真实服务负载下正常。

## 产物（本机 `.tmp/`，不进仓库；SHA256 已复核）
| 产物 | SHA256 |
|---|---|
| loader `Mu-haotian-dsu-batt-ab-03.img` | `30ee1db2f413c4319ee816b3abfa9836435dd5a1b749b3f9a2f3a3e43c48eecd` |
| payload `payload-audio-d27-final.bin` | `0f43c130cc7e540f3cd10760078d928bbf1f7378352221be60a534d4ea88c31d` |
| packed kernel（内含于载荷，源 `7041f81b`） | `a7ffe6e4428357e50c45ba80d7403f9582b493bd29803dfc5965398666131ca8` |
| ramdisk `ramdisk-audio-d27.apfs` | `bbaa09e39634d9f9e5fcd7667cd058887d54261d857ae21d30f385e726ba7dd7` |
| DSU 系统盘指纹（`--fingerprint` 传入） | `f61fa44841707782` |

## 运行方式
```sh
HAOTIAN_SERIAL=d9d6087f python3 haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py \
  --image Mu-haotian-dsu-batt-ab-03.img --payload payload-audio-d27-final.bin \
  --loader-version dsu-batt-ab-03 --fingerprint f61fa44841707782 \
  --seconds 900 --out .tmp/regression-20261224-215746
```
`fastboot boot` 暂时启动，无分区写入。

## 结果（`state.json`）
- `survived_seconds: 900`，91 个采样点全部 `result: running 0 0`。
- `result_after_stop: returned 1441953 0`；`android_restored: true`（Android `_a` 恢复）。
- 无 panic／watchdog 恢复（`watchdog_recovery: 0`）；日志中 `panic` 字样仅命中
  NVRAM 说明与 `userspace reboot: 0x0` 计数，均为良性。
- 内存稳定：free 最低 1375 MiB，programs 峰值 3197，compressor 0；
  电池 BQ27Z561 SOC 85%→84%，温度峰值 36.25 °C，放电约 -370 mA。
- `locked=2`（锁屏）、`bl0=3` 为 loader 侧计数，非重启。

## 音频证据（`final.log`）
- 双功放识别并加载保护固件：`T/B CS35L43 identity=0x35a42/0xa1`；
  `T/B HALO ready, calibration verified`。
- 音频身份 shim：`annibale: audio identity: iPhone14,7 / D27AP / MG 0x557f4651 ready`（多处）。
- `sound_test` 计划（`wait/activate/route/tone/system 1100`）执行，
  `haudio: dual protected amplifiers playing`，
  `annibale-audio: 5.16 s written at 48020 frames a second, 0.87 s of it sound, peak 26% of full scale`，
  `daudio: PCM drained: sent 991 done 991 backlog 0 inflight 0 completion_error 0`，
  之后 `haudio: dual protected amplifiers standby`。
- 铃声系统相位（`system 1100`）后再次出现 speaker HAL 打开与音量日志（行 7366 起），
  PCM 播放完成无错误。

## 服务负载观察
- 560 服务＋sb26 dylib 正常：SpringBoard、iconservicesagent、WidgetRenderer 等
  Metal 渲染持续提交（cnt 至 93 万+），无渲染错误。
- `wifid` 启动（本轮无 Wi-Fi 栈，仅用户态启动，符合预期）。
- `lsd` CPU monitor 拒绝逃逸提示为已知良性输出。

## 结论级别
- `实机日志`：900 s 稳定＋`android_restored: true`＋音频路由/PCM 完整。
- 用户听感确认不在本轮范围（铃声预览听感仍待用户，见 `d27-identity-route.md`）。