# 工程闭环：借 annibale `k90auto` 的方法，不借它的机器假设（2026-12-24）

参考：`.tmp/ref-annibale/tools/k90auto/README.md`（v0.3.4，commit `1cdd9218`）与
`haotian-port/upstream-flows.md`。本文只定义工程闭环；上机策略、loader 修改和分区固化不在阶段 0 执行。

## 1. 已确认的工程差距

1. **崩溃即丢日志**：haotian 当前 loader 的 `getvar result` 在运行期阻塞，内核 wedge 时主机拿不到环缓冲最后一段；annibale 的 loader 运行期继续服务 USB（`running` 状态、`oem log`／`get_staged`、watchdog／`oem stop`）。这是排障速度的最大瓶颈。
2. **整包重传**：haotian 每轮重打并上传整份 payload；annibale 的 `oem dsu patch` 只传变化片。**当前规则禁止我们执行 `oem dsu patch`**，任何新差分通道要先设计、先主机测试、再获同意。
3. **构建产物只留 `.tmp/`**：B4 内核 `95da499c` 等换机器即丢；本地 Apple Silicon clang 构建另需 `mc_ce_arm64.c` clobber 修补，此前只在文档／状态里口耳相传。
4. **证据格式分散**：各主题 `evidence/日期/` 各有文档，缺统一 manifest、单变因记录与停止条件模板。

## 2. 借用的方法（映射到 haotian）

| annibale `k90auto` 方法 | 具体做法 | haotian 的对应物（不得照搬项已标出） |
|---|---|---|
| 每轮 `manifest.json` | 记录内核／载荷／辅助盘／启动卷的大小、SHA256 与启动参数；启动前核对实际启动参数 | 记录 loader、payload、内核 packed、RAM 盘、bootstrap、DSU 指纹、手机侧固件来源（只记 SHA256，不含私有内容） |
| 运行期日志快照 | 定时取 loader 日志环并按提交／时间归档 | **我们当前只能在内核返回后取日志**；先按现有 `boot_autolock_monitor.py` 采样与 `oem log`／`get_staged` 归档；loader 异步化另立实验 |
| 健康摘要 | `summary.py` 汇总 panic、帧率、温度、CPU 档位、渲染错误、崩溃记录 | 首版先汇总：是否 `android_restored: true`、PMIC 复位记录、panic 数、关键子系统 ready 行、PCM／网络／HID 计数；格式见 §4 |
| 证据目录 | 输入件可追踪、日志与截图按轮归档，不提交私有内容 | 沿用 `haotian-port/<主题>/evidence/<日期>/`；summary 一页式；日志脱敏 |
| 安全收尾 | `oem stop`、状态机、`returned`／`hung`、看门狗；异常不盲目重启 | 用现有 `boot_autolock_monitor.py` 的 `--seconds`／`--fingerprint` 与 `oem stop`；缺应答先取 PMIC PON 记录再按 `ROOTCAUSE-20261217.md` 判断；**不实现／不调用 `set_active a` 等 K90 槽位命令** |
| 干净克隆构建 | 从固定上游提交＋脚本＋测试重建，不依赖手工改过的工作树 | 锚点脚本＋逐项主机测试＋`.github/workflows/kernel.yml`；每个修补先有能因锚点漂移／回退旧值而失败的测试 |

**明确不可照搬的 k90auto 假定**：Android 在 `_b`、loader 在 `boot_a`、固定 `set_active a`、
`getvar boot-menu`／`oem recovery`／`oem hang` 等 K90 loader 语义、K90 的 `MEMSIZE`／GPU 档位表／
`kernel.json` 路径、`oem dsu patch` 直接对 K90 分区布局的操作。haotian 当前 Android 活动槽为 `_a`，
loader 经 `fastboot boot` 临时启动，功能检查以 haotian 自己的 loader `dsu-batt-ab-03` 语义为准。

## 3. 阶段 0 已落地（本轮）

### 3.1 `mc_ce_arm64.c` clobber＋标量回退正式化

- `haotian-port/unixnu-wifi/apply_minicrypto.py`
  - `mc_digests.c`：锚点 `sha512_compress()` 的 KERNEL CE 分支，加 `0 &&` 使其走已验证的 `sha512_compress_scalar()`。
  - `mc_ce_arm64.c`：锚点 `mc_ce_sha512_compress()` 的 `#ifdef KERNEL ... : "memory" ... #else ... "v0".."v4" #endif` 块，替换为 KERNEL／非 KERNEL 统一 `"v0", "v1", "v2", "v3", "v4", "memory"`，并保留注释标记。这样 Apple Silicon clang 不再跨 asm 复用向量寄存器。
  - 同时处理 `xnu/files/...` 与 `xnu-src/xnu-12377.121.6/...` 两份文件；先读完并校验所有锚点，全部成立后才写盘；已有标记时幂等跳过。
- `haotian-port/unixnu-wifi/test_apply_minicrypto.py`
  - 常量与锚点唯一性、fixture 双树应用、重复／缺失锚点失败；
  - 回退旧值会失败（断言旧 `#ifdef KERNEL` 块／旧 `"memory"` clobber 不存在，且 `v0..v4` clobber 恰出现一次）；
  - CE 锚点漂移时断言 `mc_digests.c` 不被半写；重复应用幂等；
  - 内核树存在时的真实树幂等附加测试（不存在时打印 `kernel tree not present`）。
- `.github/workflows/kernel.yml`：在 `xnu26/apply.sh` 之后先跑主机测试，再应用脚本；步骤名更新。
- 验证结论：`主机测试`（fixture＋真实片段临时副本＋幂等＋锚点失败）；替换后的 `mc_ce_arm64.c` 通过 `clang -fsyntax-only -target arm64-apple-darwin -O2`（`已编译` 仅语法层，完整内核待云端 CI）。

### 3.2 既有 Open PR（不在本轮合并）

| PR | 分支／提交 | 内容 | 状态 |
|---|---|---|---|
| #1 | `cpufreq-boot-turbo`／`5bf321c` | 可选 `cpufreq_boot_turbo=1`（仅 `cpufreq=1`，默认关闭） | 主机测试通过；未上机；待审 |
| #2 | `ktrace-bg`／`bb3c650` | 默认拒绝 DEVELOPMENT 内核后台 `tailspind` ktrace，`ktrace-bg=1` 恢复 | 主机测试通过；未编译／未上机；待审 |

## 4. 统一证据模板（阶段 1 起使用）

每一轮上机在 `haotian-port/<主题>/evidence/<YYYYMMDD>/<轮次>.md` 写：

```markdown
# <主题> <轮次>（日期）
结论级别：主机测试 / 已编译 / 实机日志 / 用户确认
单一变因：<本轮只改的一项>
输入件（SHA256 前 8 或完整）：
- loader / payload / packed kernel / RAM disk / bootstrap / DSU fingerprint
- 手机侧固件来源（只记档名与 SHA256，不记私有内容）
结果：<关键日志行、计数、退出状态>
停止条件：<何时 oem stop；是否出现保护停止／发热／异常>
残留：
```

并在主题目录维护简短 `INDEX`／README 表；完成标准两级分开：`实机日志` 与 `用户确认` 不得混写。

## 5. 后续工程闭环（阶段 1，需另开分支）

| 编号 | 工作 | 验收／停止条件 |
|---|---|---|
| E1 | 产物 manifest 与可复现构建：把 B4 内核构建输入（固定上游 commit、补丁脚本、工具链）与 B 系列 RAM 盘构建参数写进可重复脚本／CI 记录；云端触发 `kernel.yml` 并记录 packed kernel SHA | 干净 clone 能复现同一 SHA 或解释非确定性；主机测试通过 |
| E2 | 统一主机健康摘要脚本：从现有 monitor 日志与 `oem log` 生成一页式摘要（panic、PMIC 复位、android_restored、关键 ready、计数器） | fixture 日志测试；不要求 loader 改造 |
| E3 | loader 运行期日志／状态机（非阻塞 `result`、ring 快照、`oem stop`／watchdog） | **需先在独立方案中定义状态机与安全边界，并获用户同意后再改 loader**；主机模拟测试先过；当前阶段 0 不做 |

`oem dsu patch` 差分上传与真实分区固化排在工程后期，分别需要 loader 能力与用户对 `/data` 缩容的明确同意，
不属于阶段 1 默认范围。
