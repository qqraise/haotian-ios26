# 关闭开发版后台 tailspind ktrace（`ktrace-bg`）

## 参考来源

- 项目：`Chiron525/ios-27.2-on-xiaomi15ultra`（Boot 444 / Wave 85）
- 文件：
  - `patches/os-ios-27.2-24B119/native-ktrace-bg-policy.patch`
  - `patches/os-ios-27.2-24B119/zzzz-24B119-wave85-ktrace-direct-config.patch`
- 来源说明：移植自 `breezeczz/UniXNU-caihong`，用于关闭 DEVELOPMENT 内核默认可被 `tailspind` 拉起的后台 ktrace。

后台 ktrace 会占用约 100 MiB 的 kdebug 缓冲，并开启 10 ms 周期的全系统 kperf PET 采样；在开发版内核上随系统运行，属于纯开销。参考项目改为默认拒绝后台模式，只有显式 `ktrace-bg=1` 才恢复，同时不影响前台 ktrace、Instruments、`sample`、`spindump`，`tailspind` 仍拿到干净状态而不自旋。

## 本仓库实现

补丁脚本：[`apply_kernel.py`](apply_kernel.py)，锚点替换 Apple `xnu-12377.121.6` 的 `bsd/kern/kern_ktrace.c`（在 `xnu26/apply.sh` 展开后执行，同时兼容 `xnu/files` 下的副本）。

改动：

- 新增 `native_ktrace_bg_allowed()`：读取 boot-arg `ktrace-bg`，默认 0，并在首次读取后缓存；
- `ktrace_init_background()`：默认只登记后台工具身份，不发送通知、不建立后台 ktrace；
- `ktrace_promote_background()`：默认不改状态、不发起提升，直接释放所有权并回到 OFF；
- `ktrace_configure()`：已登记的后台工具在未开启 `ktrace-bg=1` 时直接返回 `EBUSY`，不能绕过配置 ktrace。

`ktrace-bg=1` 时行为与打补丁前一致。

## 验证

```sh
export PATH=/opt/homebrew/bin:$PATH
# 在已运行 xnu26/apply.sh 的内核树上：
python3 haotian-port/ktrace-bg/apply_kernel.py work/kernel
python3 haotian-port/ktrace-bg/test_apply_kernel.py work/kernel
```

主机测试从真实打过补丁的 `kern_ktrace.c` 抽取四个函数，配合内核桩编译运行，覆盖默认、`ktrace-bg=0`、`ktrace-bg=1` 的初始化/通知/直接配置/提升路径；把任一保护改回旧行为会使测试失败。测试同时验证参考的两段 patch 合入结果与本脚本结果逐字节一致。

证据级别：**主机测试**（尚未编译完整内核、未上机）。证据见 [evidence/20261224/host-test.md](evidence/20261224/host-test.md)。

## 与参考项目的差异

- 直接复用参考的语义和 boot-arg 名 `ktrace-bg`，没有改名；
- 因本仓库基线是 `xnu-12377.121.6`，通过锚点替换落在 `xnu-src/xnu-12377.121.6/bsd/kern/kern_ktrace.c`（CI 在 `xnu26/apply.sh` 之后执行），不提交修改后的 Apple 源码。
