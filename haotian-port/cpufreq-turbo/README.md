# CPU 启动加速（`cpufreq_boot_turbo`）

## 参考来源

- 项目：`Chiron525/ios-27.2-on-xiaomi15ultra`（小米 15 Ultra，SM8750），commit `2c940f80`
- 文件：`package/adreno830/XuanyuanCpuFreq.cpp`
  - 启动期：`bootStartMs` / `bootBoostUntil = bootStartMs + 75000` / `bootDone`（第 384–385、529–531 行）
  - 档位：domain 0 第 641–649 行，domain 1 第 691–699 行

参考项目的 `bootActive` 在 governor 启动后的前 75 秒（或首次触摸且已过 25 秒）把 Oryon 两簇拉到远高于常态的档位，用来缩短 SpringBoard 拉起与服务启动阶段；随后回到常态策略。

## 本仓库实现

补丁脚本：[`apply_kernel.py`](apply_kernel.py)，作用于固定上游 `iola1999/hackios-xnu-kernel@3a77e8eb` 的 `bsd/dev/annibale/annibale_cpufreq.c`（同时覆盖 `xnu/files` 与 `xnu-src/xnu-12377.121.6`）。

行为（仅在 **`cpufreq=1` 且 `cpufreq_boot_turbo=1`** 时启用）：

- 启动加速窗口：governor 线程启动后最多 `BOOT_BOOST_MS = 75000 ms`；
- 一旦有触摸且已过 `BOOT_TOUCH_MS = 25000 ms`，加速结束（与参考的 `touchBoosts > 0 && now >= bootStart + 25000` 一致）；
- 档位（按频率选“不超过目标”的最高 SCMI level，对应参考的 `idxAtMostKhz`）：

  | 域 | busy 阈值 | 温度正常（`t < 760/780` 十分之一度） | 偏热 |
  |---|---|---|---|
  | cluster 0（6×） | ≥450 | 3532.8 MHz | 2918.4 MHz |
  | | ≥220 | 2918.4 MHz | 2227.2 MHz |
  | | ≥80 | 2227.2 MHz | 2227.2 MHz |
  | | 其余 | 1555.2 MHz | 1555.2 MHz |
  | cluster 1（2×） | ≥350 | 4320 MHz | 3513.6 MHz |
  | | ≥150 | 3513.6 MHz | 3513.6 MHz |
  | | ≥40 | 2649.6 MHz | 2649.6 MHz |
  | | 其余 | 1689.6 MHz | 1689.6 MHz |

- 结果仍经过现有的 `pd->ceiling`（`cpufreq_mhz=N` 与 firmware sustained 的较小值）与 `pd->limit`（TSENS 70 °C 逐级降、75 °C 或无读数直接降到最低）裁剪，因此不会放宽现有安全边界；
- 未带 `cpufreq_boot_turbo=1`，或 `cpufreq=2/3` 时，行为与基线逐字节相同；
- 日志新增：
  - `cpufreq: boot turbo enabled for up to 75000 ms (a touch after 25000 ms ends it)`
  - `cpufreq: boot turbo on at <ms> ms` / `cpufreq: boot turbo off at <ms> ms`

### 与参考项目的差异

- 参考项目默认启用并在启动瞬间直接把两簇设到最高档；本补丁按仓库「单变因、未上机不写已修好」的要求，做成显式 boot-arg opt-in，默认保持已验证基线；
- 参考项目允许启动期最高 3532.8/4320 MHz；本补丁仍受 `annibale_cpufreq.c` 现有上限约束（默认 3100 MHz，`cpufreq_mhz=4320` 时仍被 firmware sustained 4089.6 MHz 截住）。若实机验证后要更高上限，应先单独评估 `cpufreq_mhz` 与温控；
- 参考的 scheduler hint（`xy_sched_profile` 等）与 DRR 私有 ABI 不适用于本仓库，未移植。

## 验证级别

**主机测试通过；尚未编译、未上机。**

```sh
export PATH=/opt/homebrew/bin:$PATH
python3 haotian-port/cpufreq-turbo/apply_kernel.py work/kernel
python3 haotian-port/cpufreq-turbo/test_apply_kernel.py work/kernel
```

测试用模拟 CPUCP SCMI、TSENS 与调度时钟直接编译真实的 `annibale_cpufreq.c`，覆盖：默认关闭不变、启动档位、3100 MHz／sustained 上限、70/75 °C 与无读数温控、25 s 触摸结束、75 s 自动结束、`cpufreq=2` 只报告。另已在打完补丁的 `.tmp/kernel-ref` 上跑通上游 `tools/tests/test-annibale-cpufreq.py` 与 `tools/tests/test-annibale-perf3.py`。

## 上机验证建议

1. 用带 `cpufreq_boot_turbo=1` 的载荷做单变因实验：

   ```sh
   python3 haotian-port/persist-var/scripts/build_payload.py --workdir WORK --no-verify-inputs \
     --mkpayload haotian-port/persist-var/loader/mkpayload.py --loader-version dsu-batt-ab-03 \
     --kernel kernel-packed --ramdisk ramdisk-combined.apfs --return-after 0 \
     --cmdline-extra cpufreq_boot_turbo=1 --output WORK/payload-boot-turbo.bin
   ```

2. 看日志确认 `cpufreq: boot turbo enabled`、`on at`、`off at`（触摸前 25 s / 触摸后或 75 s），并对照 `cpufreq: domain N in 30 s:` 频率分布与温度；
3. 确认启动时间／SpringBoard 拉起是否改善、无过热降频或 panic、Android `_a` 正常恢复；
4. 通过后再考虑是否把 `cpufreq_boot_turbo=1` 写进正式 cmdline 默认值。
