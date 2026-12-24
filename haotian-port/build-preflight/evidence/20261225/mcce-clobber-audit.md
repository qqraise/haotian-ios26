# `mc_ce_arm64.c` NEON clobber 核查（2026-12-25，只读审计）

- **对象**：`.tmp/kernel-ref/xnu/files/osfmk/minicrypto/mc_ce_arm64.c`（共 694 行，只读，未修改 `.tmp` 任何文件）。
- **方法**：逐个读全部 10 处 `__asm__ volatile`（行 124、148、179、216、253、294、338、420、487、648），
  记录汇编实际使用的向量寄存器、非 KERNEL 分支声明的 clobber、`#ifdef KERNEL` 分支声明的 clobber。
- **证据级别**：`主机测试`（静态审计）。未编译、未上机；下文「建议」须走 `apply_kernel.py` 锚点补丁 + `kernel.yml`
  编译 + SHA 自测向量验证后才可定性。

## 行号纠正

方案给的 `373/425/566/673` 是邻近行，不是 clobber 行：373 是 `aes_cbc_decrypt` 汇编内的 `str q0, [%2]`；
425 是 `pmull64` 汇编内的 `fmov %0, d2`；566 是 `sha256_compress` 的 KERNEL clobber 行本身（首行）；
673 是 `sha512_compress` 汇编之后的一行 C 代码（`h = f;`），与 clobber 无关，真正的 clobber 在 658–662 行。

## 逐函数结论

| 函数（定义行） | asm 行 | 汇编实际用向量寄存器 | 非 KERNEL 分支 clobber | KERNEL 分支现状 | KERNEL 缺声明的向量寄存器 |
|---|---|---|---|---|---|
| `mc_ce_rndr`（116） | 124 | 无（仅 `mrs`/`cset`） | 仅 `"cc"` | 仅 `"cc"`（无 `#ifdef`） | 无，不缺 |
| `mc_ce_aes_encrypt_block`（143） | 148 | `q0, q1` | `v0, v1` | `"cc", "memory"` | `v0, v1` |
| `mc_ce_aes_decrypt_block`（174） | 179 | `q0, q1` | `v0, v1`（另有 `x4`） | `"x4", "cc", "memory"` | `v0, v1` |
| `mc_ce_aes_ecb_encrypt`（211） | 216 | `q0, q1` | `v0, v1` | `"x6", "x7", "cc", "memory"` | `v0, v1` |
| `mc_ce_aes_ecb_decrypt`（248） | 253 | `q0, q1` | `v0, v1` | `"x6", "x7", "cc", "memory"` | `v0, v1` |
| `mc_ce_aes_cbc_encrypt`（289） | 294 | `q0, q1, q2` | `v0, v1, v2` | `"x6", "x7", "cc", "memory"` | `v0, v1, v2` |
| `mc_ce_aes_cbc_decrypt`（333） | 338 | `q0, q1, q2, q3` | `v0, v1, v2, v3` | `"x6", "x7", "cc", "memory"`（375–376 行） | `v0, v1, v2, v3` |
| `mc_ce_pmull64`（417） | 420 | `d0/d1, v2`（即 `v0, v1, v2`） | `v0, v1, v2` | 仅 `"memory"`（429–430 行） | `v0, v1, v2` |
| `mc_ce_sha256_compress`（482） | 487 | `q0, q1, q2–q5, v6, v7, v16, v17, v18` | `v0–v7, v16, v17, v18` | `"x6", "x7", "cc", "memory"`（565–566 行） | `v0–v7, v16, v17, v18`（共 11 个） |
| `mc_ce_sha512_compress`（620） | 648 | `q0, q1, q2, q3, q4` | `v0, v1, v2, v3, v4` | 仅 `"memory"`（658–659 行） | `v0, v1, v2, v3, v4` |

## 对「是否缺 v0..v18」的直接回答

- 没有任何函数使用 `v8–v15` 或 `v19` 以上；「缺 v0..v18」这个说法不精确。
- 准确说法：**9 处向量汇编（`rndr` 除外）在 `#ifdef KERNEL` 下全部缺各自用到的向量寄存器声明**；
  缺的集合恰为该函数非 KERNEL 分支已列出的清单，最大编号是 `sha256_compress` 的 `v18`。
- `mc_ce_pmull64` 与 `mc_ce_sha512_compress` 的 KERNEL 清单还缺 `"cc"`，但两处汇编没有置位条件码的
  指令（`pmull`/`fmov`、`sha512h`/`ldp`/`str` 均不写 NZCV），所以缺 `"cc"` 本身无害，缺向量声明才有害。

## 风险与既有缓解（不要误判为已修好）

- 未声明的向量寄存器，编译器会以为跨 asm 不变、可把调用方 NEON 值留在那里，asm 却直接覆写，
  后果是静默数据损坏。本仓已有实证症状：`AGENTS.md` §5/§6 记本地 CI 核心未补 `v0..v4` clobber 时
  `minicrypto sha384 self-test` panic。
- 既有缓解只覆盖 SHA-512 一条路径：[`unixnu-wifi/apply_minicrypto.py`](../../../unixnu-wifi/apply_minicrypto.py)
  在 `mc_digests.c` 把 `mc_ce_has_sha512()` 调用短路为 `0 &&`，改走标量 `sha512_compress_scalar`。
  它**不修复** AES 五函数、`pmull64`、`sha256_compress` 的 KERNEL clobber；这些路径在内核里是否被走、
  走到时是否触发自测失败，还需单独核对 `mc_digests.c` 的调用门控与自测向量覆盖（本轮未读该文件，不下结论）。
- `#ifdef KERNEL` 分支为何省掉向量声明，源码无注释；「内核编译器不接受 `v0` 式 clobber 名」只是一种
  未验证猜测，禁止当结论。

## 建议（本轮不实施，待主代理排期）

1. **首选补声明**：在 `apply_minicrypto.py` 扩展或新增锚点补丁，把 9 处 `#ifdef KERNEL` 清单补成与非 KERNEL
   分支一致（`rndr` 不动）；`kernel.yml` 云编译是验收点——若内核 clang 拒绝向量 clobber 名，编译会立刻报错，
   再退方案 2。
2. **备选标量回退**：像 SHA-512 那样在 `mc_digests.c` 门控层逐路径短路到标量实现（文件内已有
   `mc_pmull64_scalar`，SHA-256 有标量路径可循，AES 需另找标量入口）。正确性优先，但要测性能代价，
   且改动面盖过方案 1，不作首选。
3. **主机测试**：扩展 `unixnu-wifi/test_apply_minicrypto.py` 做静态锚点断言（每处 KERNEL 清单须含
   该函数用到的全部 `v*`，改回缺声明必败）。Ubuntu runner 是 x86，编不了 ARM CE 汇编，
   真正的自测向量验证只能靠 `kernel.yml` 的 macOS 交叉编译产物在实机走 `sha384 self-test`；
   两级都要留。
4. **验收口径**：补丁合入并过 `kernel.yml` 编译 = `已编译`；实机日志出现 minicrypto 自测通过 =
   `实机日志`；在此之前本问题状态维持「已知缺口，未修」。
