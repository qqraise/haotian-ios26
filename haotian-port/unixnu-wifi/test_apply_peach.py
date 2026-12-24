#!/usr/bin/env python3
"""Host test for the WCN7860/PEACH component patch (no phone, no kernel tree)."""
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_peach  # noqa: E402

ROOT = HERE.parents[1]


def main():
    assert apply_peach.PATCH_0004.is_file()
    # S3.1-1: 0005 单 pdev 补丁必须存在且含两处标记（改回旧值必败）。
    assert apply_peach.PATCH_0005.is_file()
    patch_0005 = apply_peach.PATCH_0005.read_text()
    for marker in ("cap.band[NL80211_BAND_2GHZ]", "cap.band[NL80211_BAND_5GHZ]",
                   "single_pdev_only", "pdev_idx = reg_info->phy_id"):
        assert marker in patch_0005, f"0005 patch lacks {marker}"
    patch_text = apply_peach.PATCH_0004.read_text()
    for marker in ("ATH12K_HW_WCN7860_HW20", "ATH12K_PCI_DEVICE_ID_WCN7860",
                   "tmel_peach_20.elf", "phy_ucode20.elf", "qdss_trace_config_v2.cfg",
                   "wcn7860 hw2.0"):
        assert marker in patch_text, f"0004 patch lacks {marker}"

    # The WiFi-7 PCI additions must apply from exact anchors and reject a
    # missing or duplicated anchor (reverting the upstream context fails).
    sample = ("\t{ PCI_VDEVICE(QCOM, QCC2072_DEVICE_ID) },\n\t{}\n};\n"
              + apply_peach.PCI_CASE_ANCHOR)
    patched = apply_peach.patch_pci(sample)
    assert "ATH12K_PCI_DEVICE_ID_WCN7860" in patched
    assert "case ATH12K_PCI_DEVICE_ID_WCN7860:" in patched
    assert "ATH12K_HW_WCN7860_HW20" in patched
    for bad in (sample.replace("QCC2072_DEVICE_ID", "OTHER_ID"), sample * 2):
        try:
            apply_peach.patch_pci(bad)
            raise AssertionError("bad PCI anchor was accepted")
        except ValueError:
            pass
    qmi_sample = (apply_peach.QMI_ONDEMAND_ANCHOR + apply_peach.QMI_PHYLOG_ANCHOR +
                  apply_peach.QMI_MEMLOG_ANCHOR + apply_peach.QMI_LOADLOG_ANCHOR +
                  apply_peach.QMI_HOSTCAP_ANCHOR + "\n" +
                  apply_peach.QMI_HOSTCAP_CALL_ANCHOR)
    qmi_patched = apply_peach.patch_qmi_policy(qmi_sample)
    assert "nw_on_demand_ddr ? 1 : 0" in qmi_patched
    assert "host memory on demand valid %u value %u" in qmi_patched
    assert "%llx %u %u" in qmi_patched
    assert "qmi loaded %s size %zu addr %llx" in qmi_patched
    assert "nw_host_cap_ei" in qmi_patched
    assert "ddr_range[0].start = 0x98000000ULL" in qmi_patched
    assert "ddr_range[0].size = 0x18010000ULL" in qmi_patched
    for anchor in (apply_peach.QMI_ONDEMAND_ANCHOR, apply_peach.QMI_PHYLOG_ANCHOR,
                   apply_peach.QMI_MEMLOG_ANCHOR, apply_peach.QMI_LOADLOG_ANCHOR,
                   apply_peach.QMI_HOSTCAP_ANCHOR,
                   apply_peach.QMI_HOSTCAP_CALL_ANCHOR):
        for bad in (qmi_sample.replace(anchor, "", 1), qmi_sample + anchor):
            try:
                apply_peach.patch_qmi_policy(bad)
                raise AssertionError("bad QMI anchor was accepted")
            except ValueError:
                pass

    # S3.1-2: 五项门控锚点变换（样本精确匹配；缺失/重复锚点必败，改回旧值同样必败）。
    hal_sample = "\t.hw_rev = 1,\n" + apply_peach.HAL_QCC2072_ANCHOR + "\n"
    assert "0x1e40304" in apply_peach.patch_hal_qcc2072(hal_sample)
    assert "0x1e65304" not in apply_peach.patch_hal_qcc2072(hal_sample)
    for bad in (hal_sample.replace(apply_peach.HAL_QCC2072_ANCHOR, "", 1), hal_sample + hal_sample):
        try:
            apply_peach.patch_hal_qcc2072(bad)
            raise AssertionError("bad hal_qcc2072 anchor was accepted")
        except ValueError:
            pass
    core_sample = apply_peach.CORE_DBS_ANCHOR
    core_patched = apply_peach.patch_core_dbs(core_sample)
    assert "haotian_wifi_hw_mode" in core_patched and "m == 0 ? 0 :" in core_patched
    assert "ath12k_wmi_set_hw_mode(ab, WMI_HOST_HW_MODE_DBS)" in core_patched  # 默认仍走原调用
    for bad in ("", core_sample * 2):
        try:
            apply_peach.patch_core_dbs(bad)
            raise AssertionError("bad core DBS anchor was accepted")
        except ValueError:
            pass
    wmi_sample = ("static int put_wmi_channel(struct ath12k *ar, void *arg)\n"
                  "{\n\tif (arg->mode == MODE_11AX_HE160) {\n\t\treturn 1;\n\t}\n\treturn 0;\n}\n"
                  + apply_peach.WMI_PS_MODE_ANCHOR + "\treturn 0;\n}\n"
                  + apply_peach.WMI_STA_PS_ANCHOR + "\treturn 0;\n}\n")
    wmi_patched = apply_peach.patch_wmi(wmi_sample)
    assert "MODE_11AC_VHT160" in wmi_patched
    assert wmi_patched.count("haotian_wifi_skip_sta_ps") == 4  # 两处函数，每处声明+调用各一次
    for bad in (wmi_sample.replace(apply_peach.WMI_PS_MODE_ANCHOR, "", 1),
                wmi_sample.replace("put_wmi_channel", "other_fn", 1)):
        try:
            apply_peach.patch_wmi(bad)
            raise AssertionError("bad wmi anchor was accepted")
        except ValueError:
            pass
    mac_sample = ("int ath12k_mac_vdev_start_restart(struct ath12k *ar, void *ahvif, void *chandef)\n"
                  "{\n\targ.min_power = 0;\n"
                  + apply_peach.MAC_PASSIVE_ANCHOR + "\treturn 0;\n}\n")
    mac_patched = apply_peach.patch_mac(mac_sample)
    assert "haotian_wifi_vdev_ac" in mac_patched and "MODE_11AC_VHT160" in mac_patched
    assert "haotian_wifi_passive_clear" in mac_patched
    assert "arg.passive = 0;" in mac_patched and "arg.chan_radar = 0;" in mac_patched
    assert "5470" in mac_patched and "5725" in mac_patched and '"US"' in mac_patched
    assert mac_patched.index("haotian_wifi_vdev_ac") < mac_patched.index("arg.min_power = 0;")
    for bad in (mac_sample.replace(apply_peach.MAC_MIN_POWER_ANCHOR, "", 1),
                mac_sample.replace(apply_peach.MAC_MIN_POWER_ANCHOR,
                                   apply_peach.MAC_MIN_POWER_ANCHOR * 2, 1)):
        try:
            apply_peach.patch_mac(bad)
            raise AssertionError("bad mac anchor was accepted")
        except ValueError:
            pass
    qdss_sample = (apply_peach.QMI_QDSS_VARS_ANCHOR + apply_peach.QMI_QDSS_MISSING_ANCHOR +
                   apply_peach.QMI_QDSS_USE_ANCHOR)
    qdss_patched = apply_peach.patch_qmi_qdss_fallback(qdss_sample)
    assert "sink:etb_lp,0x1,0x1000;" in qdss_patched and "sw_pwr_mask:0x35;" in qdss_patched
    assert "haotian_wifi_qdss" in qdss_patched and "cfg_data = fw->data;" in qdss_patched
    assert "if (!haotian_wifi_qdss())" in qdss_patched  # 默认关：保持原返回 0 行为
    for anchor in (apply_peach.QMI_QDSS_VARS_ANCHOR, apply_peach.QMI_QDSS_MISSING_ANCHOR,
                   apply_peach.QMI_QDSS_USE_ANCHOR):
        for bad in (qdss_sample.replace(anchor, "", 1), qdss_sample + anchor):
            try:
                apply_peach.patch_qmi_qdss_fallback(bad)
                raise AssertionError("bad qmi qdss anchor was accepted")
            except ValueError:
                pass

    # If the prepared checkout exists, apply on a scratch copy and check markers.
    src = ROOT / ".tmp/local-inputs/Ath12kWifi/out/ath12k-src"
    if (src / "core.h").is_file() and "ATH12K_HW_WCN7860_HW20" not in (src / "core.h").read_text():
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp) / "ath12k-src"
            (tree / "wifi7").mkdir(parents=True)
            for name in apply_peach.ALL_TARGETS:
                shutil.copyfile(src / name, tree / name)
            record = apply_peach.apply_tree(tree)
            assert set(record["files"]) == set(apply_peach.ALL_TARGETS)
            pci = (tree / apply_peach.PCI_TARGET).read_text()
            assert "ATH12K_PCI_DEVICE_ID_WCN7860" in pci and "ATH12K_HW_WCN7860_HW20" in pci
            assert "haotian_wifi_hw_mode" in (tree / "core.c").read_text()
            assert "0x1e40304" in (tree / "wifi7/hal_qcc2072.c").read_text()
            assert "haotian_wifi_skip_sta_ps" in (tree / "wmi.c").read_text()
            assert "haotian_wifi_vdev_ac" in (tree / "mac.c").read_text()
            qmi = (tree / "qmi.c").read_text()
            assert "nw_qdss_etb_lp_fallback" in qmi
            assert "nw_on_demand_mem_valid = nw_on_demand_ddr" in qmi
            assert "host memory on demand valid %u value %u" in qmi
            assert "nw_host_cap_ei" in qmi
            assert "ddr_range[0].size = 0x18010000ULL" in qmi
            try:
                apply_peach.apply_tree(tree)
                raise AssertionError("already-patched tree was accepted")
            except ValueError:
                pass
        print("PASS WCN7860/PEACH patch anchors and scratch apply")
    else:
        print("PASS WCN7860/PEACH patch anchors (prepared checkout not present)")


if __name__ == "__main__":
    main()
