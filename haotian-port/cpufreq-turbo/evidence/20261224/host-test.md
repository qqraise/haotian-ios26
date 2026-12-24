# CPU 启动加速主机测试证据（2026-12-24）

- 改动：`haotian-port/cpufreq-turbo/apply_kernel.py`（新增）、`haotian-port/cpufreq-turbo/test_apply_kernel.py`（新增）、`.github/workflows/kernel.yml` 接入
- 目标基线：`iola1999/hackios-xnu-kernel@3a77e8eb653c7dbd963e6906dda98da72abe9629` 的 `xnu/files/bsd/dev/annibale/annibale_cpufreq.c`
- 参考：`Chiron525/ios-27.2-on-xiaomi15ultra@2c940f80` 的 `package/adreno830/XuanyuanCpuFreq.cpp`（`bootActive`、`bootBoostUntil`、第 641/691 行档位）
- 证据级别：**主机测试**（未编译完整内核、未上机）

## 运行命令与结果

```sh
export PATH=/opt/homebrew/bin:$PATH
python3 haotian-port/cpufreq-turbo/test_apply_kernel.py .tmp/kernel-ref
```

结果：

```
PASS cpufreq boot turbo: opt-in default unchanged, tiers, ceiling/thermal bounds, 25 s / 75 s end rules
```

同一补丁应用到 `.tmp/kernel-ref` 后，上游内核自带测试仍通过：

```
python3 tools/tests/test-annibale-cpufreq.py  -> annibale cpufreq: ok
python3 tools/tests/test-annibale-perf3.py    -> ok test-annibale-perf3 IOGPU RunningBoard control contract
                                                 ok test-annibale-perf3 perfcontrol + cpufreq governor
```

## 覆盖内容

- 未带 `cpufreq_boot_turbo=1`：低负载保持 1017.6 MHz、无设置请求、无 boot turbo 日志；
- 带 `cpufreq_boot_turbo=1`：
  - 低负载首 tick 两簇分别到 1401.6 / 2649.6 MHz；
  - 默认 ceiling（3100 MHz）下高负载封顶 3072 MHz；`cpufreq_mhz=4320` 仍受 sustained 4089.6 MHz 限制；
  - 各档位（busy 450/220/80、350/150/40）按 at-most 选级；
  - 70 °C 逐级降、75 °C 与无有效读数直接降到 1017.6 MHz；
  - 5 s 触摸不会提前结束（25 s 前仍保持启动档位），25 s 后结束并走 200 ms 降频延迟；
  - 27.5 s 触摸立即结束；无触摸时 75 s 自动结束；
  - `cpufreq=2` + `cpufreq_boot_turbo=1` 只报告、不设置。

## 尚未做

- 完整内核编译（`kernel.yml` 已接入，需云端或本地完整环境）；
- 实机载荷与日志验证。
