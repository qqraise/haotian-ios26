#!/usr/bin/env python3
"""Apply WCN7860/PEACH (PCI 17cb:110e) support to Ath12kWifi's generated ath12k sources.

Run after Ath12kWifi/tools/prepare.sh on out/ath12k-src:
- ports the reviewed Linux 7.0.14 WCN7860 patch (sensor-wifi/ath12k/0004-wcn7860-peach.patch)
- 纳入单 pdev 监管域补丁 (sensor-wifi/ath12k/0005-single-pdev-regulatory.patch)，上游已含时跳过
- S3.1 的 5 GHz/P21 门控锚点变换（core DBS、hal 热复位寄存器、wmi VHT160/STA PS、
  mac VHT 降级与 UNII-2E 国家码、qmi QDSS etb_lp 回退），默认不改已通过的 WPA2 路径
- adds the matching WiFi-7 PCI id and probe case that the old HakiOS port kept in lx_pci.c
  but UniXNU's standard pci_register_driver path needs in wifi7/pci.c.

No modified upstream source is committed: only patches are applied to generated files.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PATCH_0004 = HERE.parent / "sensor-wifi/ath12k/0004-wcn7860-peach.patch"
# S3.1: 单 pdev 监管域补丁原在 sensor-wifi 的 HakiOS 路径安装，UniXNU 路径漏装，一并纳入。
PATCH_0005 = HERE.parent / "sensor-wifi/ath12k/0005-single-pdev-regulatory.patch"
PATCH_TARGETS = ("core.h", "qmi.c", "qmi.h", "wifi7/hal.c", "wifi7/hw.c")
PCI_TARGET = "wifi7/pci.c"
# S3.1 新增锚点变换涉及的文件（默认行为不变，全部带 boot-arg 门控，见下方各 patch_* 函数）。
S31_TARGETS = ("core.c", "mac.c", "reg.c", "wmi.c", "wifi7/hal_qcc2072.c")
ALL_TARGETS = (*PATCH_TARGETS, PCI_TARGET, *S31_TARGETS)

PCI_ID_ANCHOR = "\t{ PCI_VDEVICE(QCOM, QCC2072_DEVICE_ID) },\n\t{}\n};"
PCI_ID_NEW = ("\t{ PCI_VDEVICE(QCOM, QCC2072_DEVICE_ID) },\n"
              "\t{ PCI_VDEVICE(QCOM, ATH12K_PCI_DEVICE_ID_WCN7860) },\n"
              "\t{}\n};")
PCI_CASE_ANCHOR = """\tcase QCC2072_DEVICE_ID:
\t\tab->id.bdf_search = ATH12K_BDF_SEARCH_BUS_AND_BOARD;
\t\tab_pci->msi_config = &ath12k_wifi7_msi_config[0];
\t\tab->static_window_map = false;
\t\tab_pci->pci_ops = &ath12k_wifi7_pci_ops_wcn7850;
\t\tab_pci->window_reg_addr = WINDOW_REG_ADDRESS_QCC2072;
\t\tab->target_mem_mode = ATH12K_QMI_MEMORY_MODE_DEFAULT;
\t\t/* there is only one version till now */
\t\tab->hw_rev = ATH12K_HW_QCC2072_HW10;
\t\tbreak;
"""
PCI_CASE_NEW = PCI_CASE_ANCHOR + """\tcase ATH12K_PCI_DEVICE_ID_WCN7860:
\t\tab->id.bdf_search = ATH12K_BDF_SEARCH_BUS_AND_BOARD;
\t\tab_pci->msi_config = &ath12k_wifi7_msi_config[0];
\t\tab->static_window_map = false;
\t\tab_pci->pci_ops = &ath12k_wifi7_pci_ops_wcn7850;
\t\tab_pci->window_reg_addr = WINDOW_REG_ADDRESS_QCC2072;
\t\tab->target_mem_mode = ATH12K_QMI_MEMORY_MODE_DEFAULT;
\t\tab->hw_rev = ATH12K_HW_WCN7860_HW20;
\t\tbreak;
"""
MARKERS = {
    "core.h": ("ATH12K_HW_WCN7860_HW20", "ATH12K_PCI_DEVICE_ID_WCN7860"),
    "qmi.c": ("phy_ucode20.elf", "tmel_peach_20.elf", "qdss_trace_config_v2.cfg",
              "nw_on_demand_mem_valid = nw_on_demand_ddr",
              "nw_host_cap_ei", "host cap ddr_range 0x98000000+0x18010000",
              "nw_qdss_etb_lp_fallback"),
    "wifi7/hal.c": ("ATH12K_HW_WCN7860_HW20",),
    "wifi7/hw.c": ("wcn7860 hw2.0", "WCN7860/hw2.0"),
    "wifi7/pci.c": ("ATH12K_PCI_DEVICE_ID_WCN7860", "ATH12K_HW_WCN7860_HW20"),
    # S3.1 新增点
    "core.c": ("haotian_wifi_hw_mode",),
    "mac.c": ("haotian_wifi_vdev_ac", "haotian_wifi_passive_clear", "5470"),
    "reg.c": ("cap.band[NL80211_BAND_2GHZ]", "cap.band[NL80211_BAND_5GHZ]"),
    "wmi.c": ("pdev_idx = reg_info->phy_id", "haotian_wifi_skip_sta_ps",
              "MODE_11AC_VHT160"),
    "wifi7/hal_qcc2072.c": ("0x1e40304",),
}


def replace_once(text, old, new):
    count = text.count(old)
    if count != 1:
        raise ValueError(f"anchor is not unique (count={count}): {old[:70]!r}")
    return text.replace(old, new, 1)


def materialize(path):
    """patch edits regular files; unlink the prepare.sh symlink first."""
    if path.is_symlink():
        data = path.read_bytes()
        path.unlink()
        path.write_bytes(data)


def patch_pci(text):
    text = replace_once(text, PCI_ID_ANCHOR, PCI_ID_NEW)
    text = replace_once(text, PCI_CASE_ANCHOR, PCI_CASE_NEW)
    return text


QMI_ONDEMAND_ANCHOR = ("\treq.nw_on_demand_mem_valid = 1;\n"
                       "\treq.nw_on_demand_mem = 1;\n")
QMI_ONDEMAND_NEW = ("\t/* Offer on-demand host memory only when the firmware's PHY capability\n"
                    "\t * reply takes it (TLV 0x17); this WCN7860 firmware reports 0. */\n"
                    "\treq.nw_on_demand_mem_valid = nw_on_demand_ddr ? 1 : 0;\n"
                    "\treq.nw_on_demand_mem = nw_on_demand_ddr ? 1 : 0;\n")
QMI_PHYLOG_ANCHOR = ('\tath12k_dbg(ab, ATH12K_DBG_QMI, "phy capability: host memory on demand %u\\n", '
                     'nw_on_demand_ddr);\n')
QMI_PHYLOG_NEW = ('\tath12k_dbg(ab, ATH12K_DBG_QMI,\n'
                  '\t\t   "phy capability: host memory on demand valid %u value %u\\n",\n'
                  '\t\t   resp.nw_on_demand_ddr_valid, resp.nw_on_demand_ddr);\n')
QMI_MEMLOG_ANCHOR = ('\t\t\tath12k_dbg(ab, ATH12K_DBG_QMI,\n'
                     '\t\t\t\t   "qmi req mem_seg[%d] %pad %u %u\\n", i,\n'
                     '\t\t\t\t   &ab->qmi.target_mem[i].paddr,\n'
                     '\t\t\t\t   ab->qmi.target_mem[i].size,\n'
                     '\t\t\t\t   ab->qmi.target_mem[i].type);\n')
QMI_MEMLOG_NEW = ('\t\t\tath12k_dbg(ab, ATH12K_DBG_QMI,\n'
                  '\t\t\t\t   "qmi req mem_seg[%d] %llx %u %u\\n", i,\n'
                  '\t\t\t\t   (unsigned long long)ab->qmi.target_mem[i].paddr,\n'
                  '\t\t\t\t   ab->qmi.target_mem[i].size,\n'
                  '\t\t\t\t   ab->qmi.target_mem[i].type);\n')
QMI_LOADLOG_ANCHOR = ('\tath12k_dbg(ab, ATH12K_DBG_QMI, "qmi loaded %s size %zu addr %pad\\n",\n'
                      '\t\t   filename, fw->size, &mem->paddr);\n')
QMI_LOADLOG_NEW = ('\tath12k_dbg(ab, ATH12K_DBG_QMI, "qmi loaded %s size %zu addr %llx\\n",\n'
                   '\t\t   filename, fw->size, (unsigned long long)mem->paddr);\n')
QMI_HOSTCAP_ANCHOR = "int ath12k_qmi_host_cap_send(struct ath12k_base *ab)\n{"
QMI_HOSTCAP_NEW = """/* Android cnss2's SMMU window on haotian: our apps-SMMU window
 * (0x98000000 + 128 MiB) is inside it. ath12k's host capability EI leaves the
 * ddr_range members undescribed, so use a copy that has their EI attached. */
static const struct qmi_elem_info nw_ddr_range_ei[] = {
\t{ .data_type = QMI_UNSIGNED_8_BYTE, .elem_len = 1, .elem_size = sizeof(u64), .array_type = NO_ARRAY,
\t  .offset = offsetof(struct qmi_wlanfw_host_ddr_range, start) },
\t{ .data_type = QMI_UNSIGNED_8_BYTE, .elem_len = 1, .elem_size = sizeof(u64), .array_type = NO_ARRAY,
\t  .offset = offsetof(struct qmi_wlanfw_host_ddr_range, size) },
\t{ .data_type = QMI_EOTI, .array_type = NO_ARRAY, .tlv_type = QMI_COMMON_TLV_TYPE },
};

static const struct qmi_elem_info *
nw_host_cap_ei(void)
{
\tstatic struct qmi_elem_info ei[sizeof(qmi_wlanfw_host_cap_req_msg_v01_ei) /
\t\tsizeof(qmi_wlanfw_host_cap_req_msg_v01_ei[0])];
\tstatic bool ready;

\tif (!ready) {
\t\tmemcpy(ei, qmi_wlanfw_host_cap_req_msg_v01_ei, sizeof(ei));
\t\tfor (size_t i = 0; i < sizeof(ei) / sizeof(ei[0]); i++) {
\t\t\tif (ei[i].data_type == QMI_STRUCT &&
\t\t\t    ei[i].offset == offsetof(struct qmi_wlanfw_host_cap_req_msg_v01,
\t\t\t\t\t\t     ddr_range)) {
\t\t\t\tei[i].ei_array = nw_ddr_range_ei;
\t\t\t}
\t\t}
\t\tready = true;
\t}
\treturn ei;
}

int ath12k_qmi_host_cap_send(struct ath12k_base *ab)
{"""
QMI_DDRRANGE_ANCHOR = ("\treq.nw_on_demand_mem_valid = nw_on_demand_ddr ? 1 : 0;\n"
                       "\treq.nw_on_demand_mem = nw_on_demand_ddr ? 1 : 0;\n")
QMI_DDRRANGE_NEW = QMI_DDRRANGE_ANCHOR + """
\t/* The firmware's memory-map setup expects host DDR inside this window
\t * (and maps ETMREMOTE inside it). */
\treq.ddr_range_valid = 1;
\treq.ddr_range[0].start = 0x98000000ULL;
\treq.ddr_range[0].size = 0x18010000ULL;
\tath12k_dbg(ab, ATH12K_DBG_QMI, "host cap ddr_range 0x98000000+0x18010000\\n");
"""
QMI_HOSTCAP_CALL_ANCHOR = (
    "\tret = qmi_send_request(&ab->qmi.handle, NULL, &txn,\n"
    "\t\t\t       QMI_WLANFW_HOST_CAP_REQ_V01,\n"
    "\t\t\t       QMI_WLANFW_HOST_CAP_REQ_MSG_V01_MAX_LEN,\n"
    "\t\t\t       qmi_wlanfw_host_cap_req_msg_v01_ei, &req);\n")
QMI_HOSTCAP_CALL_NEW = (
    "\tret = qmi_send_request(&ab->qmi.handle, NULL, &txn,\n"
    "\t\t\t       QMI_WLANFW_HOST_CAP_REQ_V01,\n"
    "\t\t\t       QMI_WLANFW_HOST_CAP_REQ_MSG_V01_MAX_LEN,\n"
    "\t\t\t       nw_host_cap_ei(), &req);\n")


def patch_qmi_policy(text):
    text = replace_once(text, QMI_ONDEMAND_ANCHOR, QMI_ONDEMAND_NEW)
    text = replace_once(text, QMI_PHYLOG_ANCHOR, QMI_PHYLOG_NEW)
    text = replace_once(text, QMI_MEMLOG_ANCHOR, QMI_MEMLOG_NEW)
    text = replace_once(text, QMI_LOADLOG_ANCHOR, QMI_LOADLOG_NEW)
    text = replace_once(text, QMI_HOSTCAP_ANCHOR, QMI_HOSTCAP_NEW)
    text = replace_once(text, QMI_DDRRANGE_ANCHOR, QMI_DDRRANGE_NEW)
    text = replace_once(text, QMI_HOSTCAP_CALL_ANCHOR, QMI_HOSTCAP_CALL_NEW)
    return text


# ---- S3.1: 5 GHz / P21 补全（全部 boot-arg 门控，默认行为与已通过的 WPA2-PSK 路径一致） ----
#  helper 实现在 unixnu_wifi_board.c：haotian_wifi_hw_mode / _skip_sta_ps /
#  _vdev_ac / _passive_clear / _qdss。各 helper 缺省值即「不改行为」。

HAL_QCC2072_ANCHOR = ".gcc_gcc_pcie_hot_rst = 0x1e65304,"
HAL_QCC2072_NEW = ".gcc_gcc_pcie_hot_rst = 0x1e40304,\t/* peach GCC at 0x1e40000 */"


def patch_hal_qcc2072(text):
    """Peach v2 的 GCC 热复位寄存器在 0x1e40000 基址处，与 QCC2072 的 0x1e65xxx 不同。"""
    return replace_once(text, HAL_QCC2072_ANCHOR, HAL_QCC2072_NEW)


CORE_DBS_ANCHOR = "\t\tret = ath12k_wmi_set_hw_mode(ab, WMI_HOST_HW_MODE_DBS);\n"
CORE_DBS_NEW = ("\t\t{ extern int haotian_wifi_hw_mode(void); int m = haotian_wifi_hw_mode();\n"
                "\t\tret = m == 0 ? 0 : ath12k_wmi_set_hw_mode(ab, WMI_HOST_HW_MODE_DBS); }\n")


def patch_core_dbs(text):
    """DBS 跳过门控：无 boot-arg 时 helper 返回 1，走原 DBS 调用不变；
    wifi_hwmode=0 时跳过（Peach v2 的 bd 只宣告 hw_mode 0/5，DBS 可能被拒）。"""
    return replace_once(text, CORE_DBS_ANCHOR, CORE_DBS_NEW)


WMI_PS_MODE_ANCHOR = ("int ath12k_wmi_pdev_set_ps_mode(struct ath12k *ar, int vdev_id, u32 enable)\n"
                      "{\n\tstruct ath12k_wmi_pdev *wmi = ar->wmi;\n")
WMI_PS_MODE_NEW = WMI_PS_MODE_ANCHOR + ("\t{ extern int haotian_wifi_skip_sta_ps(void); "
                                       "if (haotian_wifi_skip_sta_ps()) return 0; }\n")
WMI_STA_PS_ANCHOR = ("int ath12k_wmi_set_sta_ps_param(struct ath12k *ar, u32 vdev_id,\n"
                     "\t\t\t\tu32 param, u32 param_value)\n"
                     "{\n\tstruct ath12k_wmi_pdev *wmi = ar->wmi;\n")
WMI_STA_PS_NEW = WMI_STA_PS_ANCHOR + ("\t{ extern int haotian_wifi_skip_sta_ps(void); "
                                     "if (haotian_wifi_skip_sta_ps()) return 0; }\n")
WMI_HE160_ANCHOR = "arg->mode == MODE_11AX_HE160)"


def _patch_wmi_channel_mode(text):
    """put_wmi_channel 里把 HE160 的带宽判定扩到 VHT160（仅函数内锚点）。"""
    if "MODE_11AC_VHT160" in text:
        return text
    start = text.index("put_wmi_channel")
    end = text.index("\n}\n", start)
    segment = text[start:end]
    if segment.count(WMI_HE160_ANCHOR) != 1:
        raise ValueError(f"wmi.c: HE160 anchor not unique in put_wmi_channel "
                         f"(count={segment.count(WMI_HE160_ANCHOR)})")
    segment = segment.replace(WMI_HE160_ANCHOR,
                              "arg->mode == MODE_11AX_HE160 ||\n\t\t   arg->mode == MODE_11AC_VHT160)", 1)
    return text[:start] + segment + text[end:]


def patch_wmi(text):
    text = _patch_wmi_channel_mode(text)
    text = replace_once(text, WMI_PS_MODE_ANCHOR, WMI_PS_MODE_NEW)
    text = replace_once(text, WMI_STA_PS_ANCHOR, WMI_STA_PS_NEW)
    return text


MAC_VDEV_FN = "ath12k_mac_vdev_start_restart("
MAC_MIN_POWER_ANCHOR = "\targ.min_power = 0;\n"
MAC_PASSIVE_ANCHOR = "\targ.passive |= !!(chandef->chan->flags & IEEE80211_CHAN_NO_IR);\n"
# wifi_vdev_ac：默认 helper 返回 99（不降级）；=1 时 5 GHz 的 EHT 降 VHT，=2 时降 HE，
# =0 时仅 QCC2072 硬件版本降级（与 dada 的 haotian_wifi_vdev_ac 语义一致）。
MAC_VDEV_AC_BLOCK = (
    "\t{ extern int haotian_wifi_vdev_ac(void); int vac = haotian_wifi_vdev_ac();\n"
    "\t  if (chandef->chan->band == NL80211_BAND_5GHZ && vac != 99) {\n"
    "\t\tif (vac == 2) {\n"
    "\t\t\tif (arg.mode == MODE_11BE_EHT160) arg.mode = MODE_11AX_HE160;\n"
    "\t\t\telse if (arg.mode == MODE_11BE_EHT80) arg.mode = MODE_11AX_HE80;\n"
    "\t\t\telse if (arg.mode == MODE_11BE_EHT40) arg.mode = MODE_11AX_HE40;\n"
    "\t\t\telse if (arg.mode == MODE_11BE_EHT20) arg.mode = MODE_11AX_HE20;\n"
    "\t\t} else if (vac == 1 || (vac == 0 && ab->hw_rev == ATH12K_HW_QCC2072_HW10)) {\n"
    "\t\t\tif (arg.mode == MODE_11BE_EHT160) arg.mode = MODE_11AC_VHT160;\n"
    "\t\t\telse if (arg.mode == MODE_11BE_EHT80) arg.mode = MODE_11AC_VHT80;\n"
    "\t\t\telse if (arg.mode == MODE_11BE_EHT40) arg.mode = MODE_11AC_VHT40;\n"
    "\t\t\telse if (arg.mode == MODE_11BE_EHT20) arg.mode = MODE_11AC_VHT20;\n"
    "\t\t}\n"
    "\t  } }\n")
# wifi_passive_clear：默认关；开时 STA 清 passive/radar，并在 UNII-2E 频段把国家码切到 US
# （CN 监管域下 5470-5725 MHz 不可用，与 dada 的做法一致）。
MAC_PASSIVE_BLOCK = (
    "\tif (ahvif->vdev_type == WMI_VDEV_TYPE_STA &&\n"
    "\t    ({ extern int haotian_wifi_passive_clear(void); haotian_wifi_passive_clear(); })) {\n"
    "\t\targ.passive = 0;\n"
    "\t\targ.chan_radar = 0;\n"
    "\t\tif (chandef->chan->center_freq >= 5470 && chandef->chan->center_freq <= 5725 &&\n"
    "\t\t    test_bit(WMI_TLV_SERVICE_REG_CC_EXT_EVENT_SUPPORT, ab->wmi_ab.svc_map) &&\n"
    "\t\t    (ar->alpha2[0] != 'U' || ar->alpha2[1] != 'S')) {\n"
    "\t\t\tstruct wmi_set_current_country_arg cc_arg = {};\n"
    "\n"
    "\t\t\tath12k_info(ab, \"5 GHz U-NII-2E (%u MHz) outside CN regd: switching country to US\\n\", chandef->chan->center_freq);\n"
    "\t\t\tmemcpy(&cc_arg.alpha2, \"US\", 2);\n"
    "\t\t\tmemcpy(&ar->alpha2, \"US\", 2);\n"
    "\t\t\tath12k_mac_11d_scan_stop(ar);\n"
    "\t\t\tar->regdom_set_by_user = true;\n"
    "\t\t\treinit_completion(&ar->regd_update_completed);\n"
    "\t\t\tif (ath12k_wmi_send_set_current_country_cmd(ar, &cc_arg) == 0) {\n"
    "\t\t\t\twait_for_completion_timeout(&ar->regd_update_completed, msecs_to_jiffies(500));\n"
    "\t\t\t\tath12k_reg_update_chan_list(ar, false);\n"
    "\t\t\t}\n"
    "\t\t}\n"
    "\t}\n")


def patch_mac(text):
    """只在 ath12k_mac_vdev_start_restart 函数体内替换两处锚点。"""
    start = text.index(MAC_VDEV_FN)
    end = text.index("\n}\n", start)
    segment = text[start:end]
    if segment.count(MAC_MIN_POWER_ANCHOR) != 1:
        raise ValueError(f"mac.c: min_power anchor not unique in vdev_start_restart "
                         f"(count={segment.count(MAC_MIN_POWER_ANCHOR)})")
    if segment.count(MAC_PASSIVE_ANCHOR) != 1:
        raise ValueError(f"mac.c: passive anchor not unique in vdev_start_restart "
                         f"(count={segment.count(MAC_PASSIVE_ANCHOR)})")
    segment = segment.replace(MAC_MIN_POWER_ANCHOR, MAC_VDEV_AC_BLOCK + MAC_MIN_POWER_ANCHOR, 1)
    segment = segment.replace(MAC_PASSIVE_ANCHOR, MAC_PASSIVE_ANCHOR + MAC_PASSIVE_BLOCK, 1)
    return text[:start] + segment + text[end:]


# qmi.c QDSS：0004 已在固件文件缺失时直接返回；S3.1 增加内置 etb_lp 回退（wifi_qdss 门控）。
QMI_QDSS_VARS_ANCHOR = (
    "\tstruct qmi_wlanfw_qdss_trace_config_download_req_msg_v01 *req;\n"
    "\tstruct qmi_wlanfw_qdss_trace_config_download_resp_msg_v01 resp = {};\n"
    "\tconst struct firmware *fw;\n"
    "\tconst u8 *tmp;\n")
QMI_QDSS_VARS_NEW = QMI_QDSS_VARS_ANCHOR + "\tconst u8 *cfg_data;\n\tsize_t cfg_size;\n"
QMI_QDSS_MISSING_ANCHOR = (
    "\tfw = ath12k_core_firmware_request(ab, \"qdss_trace_config_v2.cfg\");\n"
    "\tif (IS_ERR(fw)) {\n"
    "\t\tath12k_warn(ab, \"qmi qdss config missing: %ld\\n\", PTR_ERR(fw));\n"
    "\t\treturn 0;\n"
    "\t}\n")
QMI_QDSS_MISSING_NEW = (
    "\tfw = ath12k_core_firmware_request(ab, \"qdss_trace_config_v2.cfg\");\n"
    "\tif (IS_ERR(fw)) {\n"
    "\t\tstatic const char nw_qdss_etb_lp_fallback[] =\n"
    "\t\t\t\"seq_start;\\nseq_type:mem_req;\\nsink:etb_lp,0x1,0x1000;\\nsw_pwr_mask:0x35;\\nseq_end;\\n\";\n"
    "\t\textern int haotian_wifi_qdss(void);\n"
    "\n"
    "\t\tath12k_warn(ab, \"qmi qdss config missing: %ld\\n\", PTR_ERR(fw));\n"
    "\t\tif (!haotian_wifi_qdss())\n"
    "\t\t\treturn 0;\n"
    "\t\tfw = NULL;\n"
    "\t\tcfg_data = (const u8 *)nw_qdss_etb_lp_fallback;\n"
    "\t\tcfg_size = sizeof(nw_qdss_etb_lp_fallback) - 1;\n"
    "\t\tath12k_warn(ab, \"qmi qdss: using built-in etb_lp fallback (%zu bytes)\\n\", cfg_size);\n"
    "\t} else {\n"
    "\t\tcfg_data = fw->data;\n"
    "\t\tcfg_size = fw->size;\n"
    "\t}\n")
QMI_QDSS_USE_ANCHOR = (
    "\ttmp = fw->data;\n"
    "\tremaining = fw->size;\n"
    "\tath12k_dbg(ab, ATH12K_DBG_QMI, \"qmi qdss config len %zu\\n\", fw->size);\n")
QMI_QDSS_USE_NEW = (
    "\ttmp = cfg_data;\n"
    "\tremaining = cfg_size;\n"
    "\tath12k_dbg(ab, ATH12K_DBG_QMI, \"qmi qdss config len %zu\\n\", cfg_size);\n")


def patch_qmi_qdss_fallback(text):
    """固件 QDSS 配置缺失时可选内置 etb_lp 回退（wifi_qdss=1，默认关，保持原返回 0 行为）。"""
    text = replace_once(text, QMI_QDSS_VARS_ANCHOR, QMI_QDSS_VARS_NEW)
    text = replace_once(text, QMI_QDSS_MISSING_ANCHOR, QMI_QDSS_MISSING_NEW)
    text = replace_once(text, QMI_QDSS_USE_ANCHOR, QMI_QDSS_USE_NEW)
    return text


REG_0005_MARKERS = ("cap.band[NL80211_BAND_2GHZ]", "pdev_idx = reg_info->phy_id")


def apply_tree(tree, patch=PATCH_0004, patch_0005=PATCH_0005):
    tree = Path(tree).resolve()
    if not (tree / "core.h").is_file() or not (tree / PCI_TARGET).is_file():
        raise ValueError(f"{tree}: not an Ath12kWifi prepared out/ath12k-src tree")
    if not patch.is_file():
        raise ValueError(f"missing WCN7860 patch: {patch}")
    if not patch_0005.is_file():
        raise ValueError(f"missing single-pdev regulatory patch: {patch_0005}")
    if "ATH12K_HW_WCN7860_HW20" in (tree / "core.h").read_text():
        raise ValueError(f"{tree}: WCN7860 patch already applied")

    inputs = {}
    for name in ALL_TARGETS:
        target = tree / name
        inputs[name] = hashlib.sha256(target.read_bytes()).hexdigest()
        materialize(target)

    subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i", str(patch)],
                   cwd=tree, check=True, stdout=subprocess.DEVNULL)
    # 0005 若已在上游组件中（两处标记都在）则跳过，否则精确补丁（fuzz=0 不合即报错，不硬套）。
    reg_text = (tree / "reg.c").read_text()
    wmi_text = (tree / "wmi.c").read_text()
    applied_0005 = all(m in reg_text + wmi_text for m in REG_0005_MARKERS)
    if not applied_0005:
        subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i", str(patch_0005)],
                       cwd=tree, check=True, stdout=subprocess.DEVNULL)
    pci = tree / PCI_TARGET
    pci.write_text(patch_pci(pci.read_text()))
    qmi = tree / "qmi.c"
    qmi.write_text(patch_qmi_qdss_fallback(patch_qmi_policy(qmi.read_text())))
    core = tree / "core.c"
    core.write_text(patch_core_dbs(core.read_text()))
    hal = tree / "wifi7/hal_qcc2072.c"
    hal.write_text(patch_hal_qcc2072(hal.read_text()))
    wmi = tree / "wmi.c"
    wmi.write_text(patch_wmi(wmi.read_text()))
    mac = tree / "mac.c"
    mac.write_text(patch_mac(mac.read_text()))

    for name, markers in MARKERS.items():
        text = (tree / name).read_text()
        for marker in markers:
            if marker not in text:
                raise ValueError(f"{name}: missing marker {marker!r} after WCN7860 patch")
    record = {
        "wcn7860_patch": str(patch),
        "wcn7860_patch_sha256": hashlib.sha256(patch.read_bytes()).hexdigest(),
        "single_pdev_regulatory_patch": str(patch_0005),
        "single_pdev_regulatory_patch_sha256": hashlib.sha256(patch_0005.read_bytes()).hexdigest(),
        "single_pdev_regulatory_skipped_already_applied": applied_0005,
        "apply_peach_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "files": {name: {"input_sha256": inputs[name],
                         "output_sha256": hashlib.sha256((tree / name).read_bytes()).hexdigest()}
                  for name in ALL_TARGETS},
    }
    (tree.parent / "ath12k-peach.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tree", type=Path, help="Ath12kWifi/out/ath12k-src after prepare.sh")
    a = ap.parse_args()
    record = apply_tree(a.tree)
    print(json.dumps({"wcn7860_patch_sha256": record["wcn7860_patch_sha256"],
                      "files": list(record["files"])}, indent=2))


if __name__ == "__main__":
    main()
