# 关闭开发版后台 ktrace 主机测试证据（2026-12-24）

- 改动：`haotian-port/ktrace-bg/apply_kernel.py`、`haotian-port/ktrace-bg/test_apply_kernel.py`、`.github/workflows/kernel.yml` 接入
- 目标基线：Apple `xnu-12377.121.6`（`ac9718fb1af618d5ce8678d0dc6e8a58f252216f`）的 `bsd/kern/kern_ktrace.c`
- 参考：`Chiron525/ios-27.2-on-xiaomi15ultra@2c940f80` 的 `native-ktrace-bg-policy.patch` 与 `zzzz-24B119-wave85-ktrace-direct-config.patch`
- 证据级别：**主机测试**（未编译完整内核、未上机）

## 复现命令

在本机用 `raw.githubusercontent.com/apple-oss-distributions/xnu/xnu-12377.121.6/bsd/kern/kern_ktrace.c` 建立 `.tmp/ktrace-fixture` 后：

```sh
export PATH=/opt/homebrew/bin:$PATH
python3 haotian-port/ktrace-bg/apply_kernel.py .tmp/ktrace-fixture
python3 haotian-port/ktrace-bg/apply_kernel.py .tmp/ktrace-fixture   # 幂等
python3 haotian-port/ktrace-bg/test_apply_kernel.py .tmp/ktrace-fixture
```

结果：

```
PASS ktrace background gate: default/0 off, ktrace-bg=1 restores notify and ownership
```

## 额外核对

- 本脚本的输出与直接对 `xnu-12377.121.6` 应用参考两段 patch 的结果 `diff` 为空；
- 将 `ktrace_init_background()` 的保护改回旧行为（保留其余改动）后重跑测试，进程在 `default-init` 断言中止（退出码 1），说明测试能拦住回退。

## 尚未做

- 完整内核编译（`kernel.yml` 已接入该步骤）；
- 实机日志确认（`ktrace: promoting background tool` 消失或 `ktrace-bg=1` 恢复，且无启动回归）。
