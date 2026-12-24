# Stage 5 M0 只读审计方案（2026-12-25，仅方案未执行）

> **红线（全文最优先）**：M0 全程只读——绝不启动基带、绝不传 `modem=` boot-arg、
> 绝不写任何分区、绝不切槽、绝不把厂商 TA 或固件本体提交进公开仓库。
> `modem=` 的禁用状态（`AGENTS.md` §2、`ANDROID-DRIVERS-20261217.md` §3）维持不变；
> 解禁须在 M0 报告完成后**另行请示用户并取得明确同意**，M0 本身不构成解禁理由。
> **证据级别**：本文件为 `主机测试` 级的方案准备（未取样、未对比、未上机）。

## 1. M0 要回答的问题

禁用 `modem=` 的精确原因有四（DADA 方案 Stage 5）：① SERVREG `.jsn` 保护域表
来自 Redmi K90，未对照 haotian 审计；② 缺 QTEE/RPMB/`qteels 0x0423` 时 MPSS Smart
Transmit 约 213 s 触发 `rtsar_framework.c:3546` 断言崩溃；③ haotian 独有卫星 GPIO 与
射频链路未审计；④ `annibale_ipa_data.inc` 的 IPA 门控仍锁死且无用户态组件。
M0 只做第 ① 项取样与第 ③④ 项的静态盘点，第 ② 项只登记已知崩溃线、不去触发它。
另有已核对的正面事实（不重复测）：内核侧 SMEM/DSM/MPSS/DTB/IPA/IPCC/TCSR 物理地址
已与 `.tmp/haotian.dts` 1:1 一致（见 DADA 方案 Stage 5）。

## 2. 取样步骤（全部只读，产物只落本机 `.tmp/`）

脚本骨架见同目录 `extract_jsn_readonly.py`（默认 `--dry-run` 只打印命令）。

1. **槽位与连接确认**：手机停在 Android `_a` 槽（当前活动槽，见 `AGENTS.md` §6），
   `adb devices` 确认序列号后，用脚本模板只读导出：
   - `modemfirmware_a`（`.jsn` 描述符来源）：`adb exec-out dd if=/dev/block/by-name/modemfirmware_a bs=4M`
     流式落到本机 `.tmp/modem-audit/`，设备端不落文件、不写分区；
   - `modem_a`（备用对照）：同法只读，体量大时只取 `.jsn` 所在镜像段（方法在执行轮次定，先登记）。
2. **`.jsn` 保护域表提取**：在导出的镜像段内定位 `*.jsn` 描述符，解析出
   (service, domain, instance) 三元组表。解析只在本机做，原始镜像与 `.jsn` 本体留在 `.tmp/`，
   **不入库**；入库的只有本审计产出的脱敏差异表（service/domain/instance 是结构信息，
   不是固件本体，提交前仍逐行复核是否含任何厂商字符串与密钥材料）。
3. **LUN5 `persist` 目录核对**：`persist` 分区只读导出后离线解析（或在 Android 下只读 `ls`），
   只回答两件事：`/data/pfm` 是否存在、`/secnvm` 是否存在（含各自顶层文件名单与大小，
   不抄内容进仓）。任一不存在即在差异表记为缺口，禁止为了「补齐」往设备写任何东西。
4. **`qwes` TA 来源盘点**：`qwes`/CPFM 相关 TA 位于 modem 固件侧。M0 只登记
   「来源分区 + 设备内路径 + 大小 + 本机 SHA256 前 8 码」清单，**严禁把 TA 本体拷入仓库**，
   也不为盘点而启动任何 TA。找得到就登记，找不到就写「未定位，需另行途径」并停在登记层。

## 3. 与 K90 表的对比方法

对比对象：`.tmp/kernel-ref/xnu/files/bsd/dev/annibale/annibale_modem_svc.inc` 的
`servreg_pd_table[]`（222–242 行，9 条，注释明言来自 stock Redmi K90 的
`modemfirmware_a.img.gz & modem_a.img.gz` 的 `.jsn`）：

| K90 条目（service → domain, instance） |
|---|
| `tms/servreg` → `msm/modem/root_pd`, 180 |
| `gps/gps_service` → `msm/modem/root_pd`, 180 |
| `tms/servreg` → `msm/modem/oem_pd`, 180 |
| `oempd/srv1` → `msm/modem/oem_pd`, 180 |
| `tms/servreg` → `msm/adsp/root_pd`, 74 |
| `tms/servreg` → `msm/adsp/sensor_pd`, 74 |
| `tms/servreg` → `msm/adsp/audio_pd`, 74 |
| `avs/audio` → `msm/adsp/audio_pd`, 74 |
| `tms/servreg` → `msm/cdsp/root_pd`, 76 |

对比规则：把 haotian `.jsn` 解析表与上表按 (service, domain) 做集合比对，
逐条标四类——**同**（service/domain/instance 全同）、**instance 异**（前两者同、实例号不同）、
**K90 有 haotian 无**（缺口）、**haotian 有 K90 无**（新增保护域）。
差异表存 `haotian-port/modem/evidence/<日期>/jsn-diff-<日期>.md`（只含三元组结构与分类结论）。
**M0 不改 `annibale_modem_svc.inc`**：换表属于 M1，须解禁批准后用 `apply_kernel.py` 锚点做。

## 4. 静态盘点（与取样并行，只读代码）

- 卫星 GPIO 清单（`ANDROID-DRIVERS-20261217.md` §4）：2、14、83、109、125、126、171、177、178、182、214，
  与 modem 服务代码实际引用的 GPIO 集合求交集，交集非空逐项记录用途后停；
- IPA 锁死点：`annibale_ipa_data.inc` 中 `smmu_sid_owned = false` / `gsi_ee_confirmed = false`
  两个门控与调用方，登记为 M2 前置，不在 M0 放行；
- QTEE/RPMB 缺口登记：`qteels 0x0423` 未注册、RPMB listener 未实现，
  及 213 s 崩溃线（`rtsar_framework.c:3546`）仅作 M1 验收门槛引用，M0 不触碰。

## 5. M0 完成判据

1. haotian `.jsn` 三元组表已提取成功并留本机哈希；K90 9 条与 haotian 表的四类差异表产出，
   每条都有结论（无「未处理」悬挂项）；
2. `persist` 的 `/data/pfm` 与 `/secnvm` 两项存在性结论明确；
3. `qwes` TA 来源清单明确（找到：分区/路径/大小/哈希前 8；未找到：写明尝试范围后停）；
4. 全程命令日志留痕：只有 allowlist 内的只读 `dd`/`ls`，零写入、零切槽、零基带启动
   （`extract_jsn_readonly.py --dry-run` 的命令模板即日志底稿）；
5. 差异表与本方案的脱敏复核通过（无固件本体、无 TA、无设备序列号/密钥类字段）。

## 6. 后续门禁（M0 之外，本文件不授权执行）

- **解禁门**：M0 报告呈用户审阅后，用户明确同意才可讨论 `modem=` 解禁；
- M1（`kernel-0107` QTEE/RPMB/`qteels 0x0423`）：UFS 白名单只放 W-LUN `0xC4` 的
  RPMB 协议命令，普通数据 LUN 维持禁写；分步验收为 `modem=1` 过 CPFM Feature `1118`、
  `modem=3`（不开 IPA）跑过 600 s 越过 213 s 崩溃线；
- M2/M3 的 IPA v5.5 数据面与短信/通话 UI 另立方案，不在本文件范围。
