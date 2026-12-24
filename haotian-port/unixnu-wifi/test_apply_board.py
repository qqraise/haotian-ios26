#!/usr/bin/env python3
"""Host test for the stage-2 haotian board inputs (no phone, no kernel rebuild)."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_board  # noqa: E402

ROOT = HERE.parents[1]


def main():
    board = apply_board.BOARD.read_text()
    for anchor in ("struct lx_platform", "struct nw_board", "unixnu_wifi_board_start",
                   "mhi_pcie_radio_registers", "mhi_pcie_radio_file",
                   "mhi_pcie_radio_memory", "mhi_pcie_ep_conf_read",
                   "mhi_pcie_ep_conf_write", "nw_wifi_control_transport_set",
                   "nw_wifi_poll()", "u_dma_free", "0x110e",
                   'PE_parse_boot_argn("wifi_debug"', "nwk_ath12k_debug_mask",
                   "unixnu_wifi_control_send", "u_rddm_poll", "MHI_CB_EE_RDDM", "rddm scan",
                   "mhi_pcie_radio_iova", "mhi_pcie_radio_to_pa",
                   "mhi_pcie_radio_memory(U_HOST_POOL_SIZE", "u_host_mem_va",
                   "U_HOST_POOL_SIZE 0xb05000ULL",
                   'PE_parse_boot_arg_str("wifi_mac"', "wlan_mac.bin",
                   "u_prepare_board_mac", "unixnu_wifi_board_mac",
                   # S3.1 门控 helper（缺省值保持原行为）
                   "haotian_wifi_hw_mode", '"wifi_hwmode"',
                   "haotian_wifi_skip_sta_ps", '"wifi_skip_staps"',
                   "haotian_wifi_vdev_ac", '"wifi_vdev_ac"',
                   "haotian_wifi_passive_clear", '"wifi_passive_clear"',
                   "haotian_wifi_qdss", '"wifi_qdss"'):
        assert anchor in board, f"board source lacks {anchor}"
    # The board must not hand physical windows/cards to the old power-up or
    # firmware paths: mhi_pcie_power_up()/mhi_pcie_firmware() expect mapped
    # addresses and the UniXNU module boots the firmware itself over MHI.
    for forbidden in ("mhi_pcie_power_up(", "mhi_pcie_firmware(", "mhi_pcie_windows",
                      "struct mhi_pcie_card", ".parf = 0x", ".dm_core = 0x", ".conf = 0x"):
        assert forbidden not in board, f"board source still contains {forbidden}"
    assert board.index("nw_wifi_control_transport_set") < \
        board.index("nw_wifi_start(&u_platform, &u_board)"), \
        "control transport must be installed before nw_wifi_start"
    assert "nw_wifi_step()" not in board, \
        "u_poll must not call nw_wifi_step (lx_pump recursion)"
    assert "u_free(p)" not in board, \
        "u_dma_free must not free lowdma mapped VA through u_free/kfree_data"
    assert apply_board.FILES_ANCHOR.strip() == "bsd/dev/mhi/mhi_boot.c\t\tstandard"
    assert "ep_conf(unsigned where)" in apply_board.CONF_ANCHOR
    assert "mhi_pcie_ep_conf_write" in apply_board.CONF_EXTRA
    assert 'last == NULL ? name : last + 1' in apply_board.AMSS_ANCHOR
    assert "amss20.bin" in apply_board.AMSS_NEW
    assert 'strcmp(last, "board.bin") == 0' in apply_board.AMSS_NEW
    for marker in ("sid_table(card->parf)", "mhi_pcie_radio_prepare"):
        assert marker in apply_board.MHI_FW_EXTRA, f"mhi_pcie_fw wrapper lacks {marker}"
    for marker in ("rmt_smmu_window", "RMT_IOVA_BASE", "0x97fff000", "0x98000000",
                   "mhi_pcie_radio_iova", "mhi_pcie_radio_to_pa"):
        assert marker in apply_board.MHI_FW_EXTRA, f"stage-1 SMMU wrapper lacks {marker}"
    assert "smmu_pass(uint16_t stream)" in apply_board.MHI_FW_ANCHOR or \
        "SMR_VALID | stream" in apply_board.MHI_FW_ANCHOR
    # S3.1-3: LTR/L1.2 helper 与调用点、hot_rst 后恢复（wifi_ltr 门控，缺省不动）。
    for marker in ("wifi_ltr", "0x40960000", "dm_core + 0x98u", "conf + 0x98u",
                   "dm_core + 0x184u", "conf + 0x204u", "(1u << 10)"):
        assert marker in apply_board.LTR_HELPER, f"LTR helper lacks {marker}"
    assert "haotian_wifi_ltr_apply();" in apply_board.LTR_CALL_NEW
    assert "BAR0 assigned" in apply_board.LTR_CALL_ANCHOR
    assert "haotian_wifi_ltr_apply();" in apply_board.HOT_RST_NEW
    assert apply_board.HOT_RST_ANCHOR in apply_board.HOT_RST_NEW
    # S3.1-4: annibale_apple80211.c 样本变换（每锚点缺失/二次应用必败）。
    ap_sample = "\n".join((
        apply_board.AP_INCLUDE_ANCHOR, apply_board.AP_ELEMENTS_ANCHOR,
        apply_board.AP_ASSERT_ANCHOR + " offsetof(struct apple80211_scan_result, elements) == 0x8c);\n",
        apply_board.AP_SNR_ANCHOR, apply_board.AP_RSSI_ANCHOR,
        apply_board.AP_TAG_ANCHOR, apply_board.AP_COUNTRY_ANCHOR,
        apply_board.AP_SET22_ANCHOR))
    ap_patched = apply_board.patch_apple80211(ap_sample)
    assert "elements[2048]" in ap_patched and "== 2188" in ap_patched
    assert "wifi_rssi_threshold()" in ap_patched and "cached = -95;" in ap_patched
    assert "0x88c" in ap_patched and "caller_tag" in ap_patched
    assert ap_patched.index("caller_tag") < ap_patched.index("bzero(result, sizeof(*result));") < \
        ap_patched.index("memcpy((char *)result + 0x88c")
    assert "nw_wifi_country_get(cc);" in ap_patched
    assert "case 29:" in ap_patched and "case 90:" in ap_patched
    assert "SCANCACHE_CLEAR" in ap_patched and "bzero(result_readers" in ap_patched
    for bad in (ap_patched,) + tuple(
            ap_sample.replace(anchor, "", 1) for anchor in (
                apply_board.AP_INCLUDE_ANCHOR, apply_board.AP_ELEMENTS_ANCHOR,
                apply_board.AP_ASSERT_ANCHOR, apply_board.AP_SNR_ANCHOR,
                apply_board.AP_RSSI_ANCHOR, apply_board.AP_TAG_ANCHOR,
                apply_board.AP_COUNTRY_ANCHOR, apply_board.AP_SET22_ANCHOR)):
        try:
            apply_board.patch_apple80211(bad)
            raise AssertionError("bad apple80211 sample was accepted")
        except ValueError:
            pass

    # Reverting an anchor must fail: replace_once refuses a missing or duplicated anchor.
    try:
        apply_board.replace_once("nothing here\n", apply_board.FILES_ANCHOR, "x")
        raise AssertionError("missing anchor was accepted")
    except ValueError:
        pass
    try:
        apply_board.replace_once(apply_board.FILES_ANCHOR * 2, apply_board.FILES_ANCHOR, "x")
        raise AssertionError("duplicate anchor was accepted")
    except ValueError:
        pass

    tree = ROOT / ".tmp/local-inputs/hackios-xnu-kernel-local"
    if (tree / "xnu-src/xnu-12377.121.6/bsd/conf/files").is_file():
        target = apply_board.apply_tree(tree)
        assert target.is_file()
        assert apply_board.apply_tree(tree) == target
        fw = tree / "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie_fw.c"
        assert "mhi_pcie_radio_prepare" in fw.read_text()
        assert "smmu_pass(0x1401)" in fw.read_text()
        print("PASS stage-2 board anchors and idempotent apply on real tree")
    else:
        print("PASS stage-2 board anchors (expanded kernel tree not present)")


if __name__ == "__main__":
    main()
