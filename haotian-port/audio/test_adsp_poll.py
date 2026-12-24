#!/usr/bin/env python3
"""主机测试 S1.5 ADSP 250us 轮询与 GPR 锁拆分（结构断言，临时副本）。

用法：test_adsp_poll.py <kernel-tree>
完整 C 编译由 kernel CI 覆盖；本测试只断言锚点唯一变换后的结构与锁序，
并以删行克隆证明回退必败。不修改 .tmp/工作树源文件。
"""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_kernel import transform_adsp  # noqa: E402


def check(text):
    assert "aadsp_last_rx_us" in text, "缺 RX 时刻戳变量"
    assert "aadsp_last_rx_us = now_us();" in text, "缺 RX 时刻戳更新"
    assert "sleep_us(250)" in text, "缺 250us 活跃轮询"
    assert "aadsp_sync_lock" in text, "缺 sync 锁声明"
    assert "lck_mtx_unlock(&aadsp_tx_lock);\n\tuint64_t t0 = now_us();" in text, "等待前未释放 tx 锁"
    assert "lck_mtx_unlock(&aadsp_sync_lock);\n\treturn ok;" in text, "尾路径未释放 sync 锁"
    assert "SCM_PAS_SHUTDOWN" not in text, "严禁引入 SCM_PAS_SHUTDOWN"
    assert "SCM_PAS_AUTH_AND_RESET" in text, "原 PAS 认证路径应保留"
    func = text.index("annibale_adsp_gpr_send")
    sync_at = text.index("lck_mtx_lock(&aadsp_sync_lock)", func)
    tx_at = text.index("lck_mtx_lock(&aadsp_tx_lock)", func)
    assert sync_at < tx_at, "锁序必须为 sync -> tx"
    # 空闲退避保留：仅活跃分支用 250us，其余仍走 5/20ms。
    assert "sleep_ms(glink_gpr_our_cid == 0 ? 5 : 20)" in text


def expect_fail(text, label):
    try:
        check(text)
    except AssertionError:
        return
    raise AssertionError("克隆应失败但通过了: " + label)


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    source = None
    for candidate in (root / "xnu/files/bsd/dev/annibale/annibale_adsp.c" if root else None,
                      Path(".tmp/kernel-ref/xnu/files/bsd/dev/annibale/annibale_adsp.c")):
        if candidate is not None and candidate.exists():
            source = candidate
            break
    assert source is not None, "usage: test_adsp_poll.py <kernel-tree>"
    original = source.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        copied = Path(directory) / "annibale_adsp.c"
        copied.write_text(original, encoding="utf-8")
        transformed = transform_adsp(copied.read_text(encoding="utf-8"))
        check(transformed)
        assert transformed == transform_adsp(transformed), "ADSP 变换应幂等"
        # 反向断言：删掉任一关键行都必须被结构检查拒绝。
        expect_fail(transformed.replace("sleep_us(250)", "sleep_us(1000)"), "250us 被改")
        expect_fail(transformed.replace("aadsp_last_rx_us = now_us();", "/* 时间戳被删 */"), "时间戳被删")
        expect_fail(transformed.replace("\tlck_mtx_unlock(&aadsp_sync_lock);\n\treturn ok;",
                                        "\tlck_mtx_unlock(&aadsp_tx_lock);\n\treturn ok;"), "sync 释放被删")
    print("PASS S1.5 ADSP: 250us 自适应轮询、RX 时刻戳、sync->tx 锁序与等待前释放 tx 均在，删行克隆必败")


if __name__ == "__main__":
    main()
