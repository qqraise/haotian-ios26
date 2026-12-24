#!/usr/bin/env python3
"""Stage 2: inject haotian's UniXNU board inputs into the kernel tree.

Anchor-replaces the fixed upstream kernel tree only; no modified kernel source
is stored in this repository. Stage 2a adds the board file to bsd/conf/files and
exports the endpoint's config-space access from mhi_pcie.c; it does not link the
128 module objects or call nw_wifi_start (stage 2b).
"""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
BOARD = HERE / "board/unixnu_wifi_board.c"
ABI = HERE / "board/nw_abi.h"
FILES_ANCHOR = "bsd/dev/mhi/mhi_boot.c\t\tstandard\n"
FILES_ENTRY = "bsd/dev/unixnu/unixnu_wifi_board.c\t\tstandard\n"
CONF_ANCHOR = "static uint32_t\nep_conf(unsigned where)\n{\n\treturn rd(conf + (where & ~3u));\n}\n"
CONF_EXTRA = """
uint32_t
mhi_pcie_ep_conf_read(unsigned where)
{
	return ep_conf(where);
}

void
mhi_pcie_ep_conf_write(unsigned where, uint32_t value)
{
	wr(conf + (where & ~3u), value);
}
"""
# S3.1: PCIe LTR(配置空间 0x98 bit10) 与 L1.2 阈值 0x40960000（haotian DTB
# l1-2-th-scale=2, value=0x96）。wifi_ltr boot-arg 门控，缺省 0 不动。
LTR_HELPER_ANCHOR = """void
mhi_pcie_ep_conf_write(unsigned where, uint32_t value)
{
	wr(conf + (where & ~3u), value);
}
"""
LTR_HELPER = """
/* S3.1: RC(dm_core=DBI) 与 EP(conf) 的 LTR 位 + L1.2 阈值；已在 link-up 与 hot_rst 后调用。 */
void
haotian_wifi_ltr_apply(void)
{
	uint32_t ltr = 0;

	(void)PE_parse_boot_argn("wifi_ltr", &ltr, sizeof(ltr));
	if (ltr == 0 || dm_core == 0 || conf == 0) {
		return;
	}
	wr(dm_core + 0x98u, rd(dm_core + 0x98u) | (1u << 10));
	wr(conf + 0x98u, rd(conf + 0x98u) | (1u << 10));
	wr(dm_core + 0x184u, (rd(dm_core + 0x184u) & 0x0000fff0u) | 0x40960000u | (ltr >= 2u ? 0xfu : 0u));
	wr(conf + 0x204u, (rd(conf + 0x204u) & 0x0000fff0u) | 0x40960000u | (ltr >= 2u ? 0xfu : 0u));
}
"""
LTR_CALL_ANCHOR = ('\tprintf("pcie: BAR0 assigned: %#010x %#010x, command %#06x; the root port forwards %#x..%#x\\n", ep_bar0,\n'
                   '\t    ep_bar1, ep_conf(0x04) & 0xffff, base, last);\n'
                   '}\n')
LTR_CALL_NEW = ('\tprintf("pcie: BAR0 assigned: %#010x %#010x, command %#06x; the root port forwards %#x..%#x\\n", ep_bar0,\n'
                '\t    ep_bar1, ep_conf(0x04) & 0xffff, base, last);\n'
                '\thaotian_wifi_ltr_apply();\n'
                '}\n')
HOT_RST_ANCHOR = "\tcard_wr(card_hot_reset_register(), card_rd(card_hot_reset_register()) | 0x10);\n\tms(5);\n"
HOT_RST_NEW = HOT_RST_ANCHOR + "\t{ extern void haotian_wifi_ltr_apply(void); haotian_wifi_ltr_apply(); }\n"

AMSS_ANCHOR = ('\tlast = last == NULL ? name : last + 1;\n'
               '\tif (strcmp(last, "board.bin") == 0) {\n')
AMSS_NEW = ('\tlast = last == NULL ? name : last + 1;\n'
            '\tif (strcmp(last, "amss.bin") == 0) {\n'
            '\t\tfile = "amss20.bin";\n'
            '\t\talt = "amss.bin";\n'
            '\t} else if (strcmp(last, "board.bin") == 0) {\n')
MHI_FW_ANCHOR = ('\twr(smmu + SMMU_SMR(slot), SMR_VALID | stream);\n'
                 '\tprintf("pcie: step 7: stream %#x passes through: match %u -> bank %u\\n", stream, slot, smmu_bank);\n'
                 '\treturn rd(smmu + SMMU_SMR(slot)) == (SMR_VALID | stream);\n'
                 '}\n')
MHI_FW_OLD = """
/* UniXNU step 10: set the PARF BDF-to-SID table and the apps SMMU streams 0x1400/0x1401 to
 * pass-through before the standard MHI host starts. The old hand-written step 7 did this
 * before its BHIe load; without it the endpoint's DMA stream is not mapped. */
bool
mhi_pcie_radio_prepare(const struct mhi_pcie_card *card)
{
\tbool ready;

\tif (card == NULL || card->parf == 0) {
\t\treturn false;
\t}
\tsid_table(card->parf);
\tif (!smmu_open()) {
\t\treturn false;
\t}
\tannibale_apps_smmu_lock();
\tready = smmu_pass(0x1400) && smmu_pass(0x1401);
\tannibale_apps_smmu_unlock();
\tprintf("pcie: step 10: apps SMMU streams 0x1400/0x1401 pass-through: %s\\n",
\t    ready ? "ready" : "failed");
\treturn ready;
}
"""
MHI_FW_EXTRA = """
/* ---- UniXNU step 10: apps SMMU Stage-1 IOVA window over the loader's lowdma ---- */
#define RMT_IOVA_BASE 0x97fff000ULL
#define RMT_PTE_TABLE 3ULL
#define RMT_PTE_ADDR_MASK 0x0000fffffffff000ULL
#define RMT_PTE_NORMAL_WB (3ULL | (1ULL << 6) | (1ULL << 2) | (3ULL << 8) | (1ULL << 10) | (1ULL << 11))
#define RMT_MAX_PT 80

static bool rmt_iova_ready;
static uint64_t rmt_iova_size;
static vm_offset_t rmt_pt_kva[RMT_MAX_PT];
static uint64_t rmt_pt_pa[RMT_MAX_PT];
static int rmt_pt_count;

static void
rmt_dcache_clean(const void *addr, size_t len)
{
\tvm_offset_t cur = (vm_offset_t)addr & ~63UL;
\tvm_offset_t end = ((vm_offset_t)addr + len + 63UL) & ~63UL;

\t__asm__ volatile("dsb sy" ::: "memory");
\tfor (; cur < end; cur += 64UL) {
\t\t__asm__ volatile("dc civac, %0" :: "r"(cur) : "memory");
\t}
\t__asm__ volatile("dsb sy\\nisb" ::: "memory");
}

static vm_offset_t
rmt_pt_alloc(void)
{
\tvm_offset_t kva = 0;
\tuint64_t pa;

\tif (rmt_pt_count >= RMT_MAX_PT) {
\t\treturn 0;
\t}
\tif (kmem_alloc(kernel_map, &kva, 0x1000, KMA_KOBJECT | KMA_ZERO | KMA_DATA,
\t    VM_KERN_MEMORY_BSD) != KERN_SUCCESS) {
\t\treturn 0;
\t}
\tpa = kvtophys(kva);
\tif (pa == 0 || (pa & 0xfffULL) != 0) {
\t\tkmem_free(kernel_map, kva, 0x1000);
\t\treturn 0;
\t}
\trmt_pt_kva[rmt_pt_count] = kva;
\trmt_pt_pa[rmt_pt_count] = pa;
\trmt_pt_count++;
\tbzero((void *)kva, 0x1000);
\treturn kva;
}

static bool
rmt_route_stream(uint16_t stream)
{
\tuint32_t slot = UINT32_MAX;

\tfor (uint32_t i = 0; i < smmu_streams; i++) {
\t\tuint32_t smr = rd(smmu + SMMU_SMR(i));
\t\tuint32_t mask = (smr >> 16) & 0x7fff;

\t\tif (!(smr & SMR_VALID)) {
\t\t\tif (slot == UINT32_MAX) {
\t\t\t\tslot = i;
\t\t\t}
\t\t\tcontinue;
\t\t}
\t\tif (((smr ^ stream) & 0x7fff & ~mask) == 0) {
\t\t\tslot = i;
\t\t\tbreak;
\t\t}
\t}
\tif (slot == UINT32_MAX) {
\t\treturn false;
\t}
\twr(smmu + SMMU_S2CR(slot), (2u << 16) | (3u << 8));
\twr(smmu + SMMU_SMR(slot), SMR_VALID | stream);
\tif (rd(smmu + SMMU_SMR(slot)) != (SMR_VALID | stream)) {
\t\treturn false;
\t}
\treturn true;
}

static bool
rmt_smmu_window(void)
{
\tuint64_t size = dma.size;
\tuint32_t l1_idx = (uint32_t)((RMT_IOVA_BASE >> 30) & 0x1ff);
\tuint32_t l1_end = (uint32_t)(((RMT_IOVA_BASE + size - 1) >> 30) & 0x1ff);
\tuint32_t first_l2 = (uint32_t)((RMT_IOVA_BASE >> 21) & 0x1ff);
\tuint32_t last_l2 = (uint32_t)(((RMT_IOVA_BASE + size - 1) >> 21) & 0x1ff);
\tuint32_t slabs = last_l2 - first_l2 + 1;
\tvm_offset_t l1_kva, l2_kva;
\tuint64_t l1_pa, l2_pa, root_pa;
\tstatic vm_offset_t slab_kva[RMT_MAX_PT];
\tuint32_t stream_slots[2];
\tconst uint16_t streams[2] = { 0x1400, 0x1401 };
\tuint64_t ttbr0;

\tif (smmu == 0 || smmu_bank == 0 || smmu_cb == 0 || size == 0 ||
\t    (size & 0xfffULL) != 0 ||
\t    RMT_IOVA_BASE + size > 0xb0010000ULL ||
\t    l1_idx != l1_end || slabs == 0 || slabs > RMT_MAX_PT - 2 ||
\t    (dma.pa & 0xfffULL) != 0 || dma.pa + size > 0x100000000ULL) {
\t\treturn false;
\t}
\trmt_pt_count = 0;
\tl1_kva = rmt_pt_alloc();
\tl2_kva = rmt_pt_alloc();
\tif (l1_kva == 0 || l2_kva == 0) {
\t\treturn false;
\t}
\tl1_pa = rmt_pt_pa[0];
\tl2_pa = rmt_pt_pa[1];
\troot_pa = l1_pa;
\t((uint64_t *)l1_kva)[l1_idx] = (l2_pa & RMT_PTE_ADDR_MASK) | RMT_PTE_TABLE;
\tfor (uint32_t c = 0; c < slabs; c++) {
\t\tvm_offset_t l3_kva = rmt_pt_alloc();

\t\tif (l3_kva == 0) {
\t\t\treturn false;
\t\t}
\t\tslab_kva[c] = l3_kva;
\t\t((uint64_t *)l2_kva)[first_l2 + c] =
\t\t    (rmt_pt_pa[rmt_pt_count - 1] & RMT_PTE_ADDR_MASK) | RMT_PTE_TABLE;
\t}
\tfor (uint64_t iova = RMT_IOVA_BASE; iova < RMT_IOVA_BASE + size; iova += 0x1000) {
\t\tuint32_t slab = (uint32_t)(((iova >> 21) & 0x1ff) - first_l2);
\t\tuint32_t idx3 = (uint32_t)((iova >> 12) & 0x1ff);
\t\tuint64_t off = iova - RMT_IOVA_BASE;

\t\t((uint64_t *)slab_kva[slab])[idx3] =
\t\t    ((dma.pa + off) & RMT_PTE_ADDR_MASK) | RMT_PTE_NORMAL_WB;
\t}
\tfor (uint32_t c = 0; c < slabs; c++) {
\t\trmt_dcache_clean((const void *)slab_kva[c], 0x1000);
\t}
\trmt_dcache_clean((const void *)l1_kva, 0x1000);
\trmt_dcache_clean((const void *)l2_kva, 0x1000);
\tif (!rmt_route_stream(streams[0]) || !rmt_route_stream(streams[1])) {
\t\treturn false;
\t}
\t/* Find the two allocated match slots for the final S2CR write. */
\tfor (uint32_t k = 0; k < 2; k++) {
\t\tstream_slots[k] = UINT32_MAX;
\t\tfor (uint32_t i = 0; i < smmu_streams; i++) {
\t\t\tuint32_t smr = rd(smmu + SMMU_SMR(i));
\t\t\tif ((smr & SMR_VALID) && (smr & 0x7fff) == streams[k]) {
\t\t\t\tstream_slots[k] = i;
\t\t\t\tbreak;
\t\t\t}
\t\t}
\t\tif (stream_slots[k] == UINT32_MAX) {
\t\t\treturn false;
\t\t}
\t}
\twr(smmu + smmu_cb + 0x00, 0);
\twr(smmu + SMMU_CBA2R(smmu_bank), 1);
\twr(smmu + SMMU_CBAR(smmu_bank), (1u << 16) | (0xfu << 12) | (3u << 8));
\twr(smmu + smmu_cb + 0x10, 0x00038011);
\twr(smmu + smmu_cb + 0x30, 0x00803519);
\tttbr0 = (root_pa & RMT_PTE_ADDR_MASK) | ((uint64_t)smmu_bank << 48);
\twr(smmu + smmu_cb + 0x20, (uint32_t)ttbr0);
\twr(smmu + smmu_cb + 0x24, (uint32_t)(ttbr0 >> 32));
\twr(smmu + smmu_cb + 0x28, 0);
\twr(smmu + smmu_cb + 0x2c, 0);
\twr(smmu + smmu_cb + 0x38, 0xf404ff44);
\twr(smmu + smmu_cb + 0x3c, 0);
\twr(smmu + smmu_cb + 0x58, 0xc00001fe);
\twr(smmu + smmu_cb + 0x610, smmu_bank);
\twr(smmu + smmu_cb + 0x7f0, 0);
\t{
\t\tuint32_t poll;
\t\tfor (poll = 0; poll < 2000; poll++) {
\t\t\tif ((rd(smmu + smmu_cb + 0x7f4) & 1u) == 0) {
\t\t\t\tbreak;
\t\t\t}
\t\t\tdelay_for_interval(2, NSEC_PER_USEC);
\t\t}
\t\tif (poll == 2000) {
\t\t\treturn false;
\t\t}
\t}
\twr(smmu + smmu_cb + 0x00, 0x27);
\tfor (uint32_t k = 0; k < 2; k++) {
\t\twr(smmu + SMMU_S2CR(stream_slots[k]), (3u << 8) | smmu_bank);
\t}
\twr(smmu + smmu_cb + 0x610, smmu_bank);
\twr(smmu + smmu_cb + 0x7f0, 0);
\treturn (rd(smmu + smmu_cb + 0x00) & 1u) != 0;
}

uint64_t
mhi_pcie_radio_iova(uint64_t pa)
{
\tif (rmt_iova_ready && pa >= dma.pa && pa < dma.pa + rmt_iova_size) {
\t\treturn RMT_IOVA_BASE + (pa - dma.pa);
\t}
\treturn pa;
}

uint64_t
mhi_pcie_radio_to_pa(uint64_t bus)
{
\tif (rmt_iova_ready && bus >= RMT_IOVA_BASE && bus < RMT_IOVA_BASE + rmt_iova_size) {
\t\treturn dma.pa + (bus - RMT_IOVA_BASE);
\t}
\treturn bus;
}

/* UniXNU step 10: set the PARF BDF-to-SID table and give the endpoint's streams an
 * apps SMMU Stage-1 window over the loader's lowdma (32-bit IOVA < 0xb0010000), as
 * Android's cnss2 does. The lowdma sink page sits at 0x97fff000 so the board's
 * host-DDR reservation right after it maps to 0x98000000 (128 MiB aligned). */
bool
mhi_pcie_radio_prepare(const struct mhi_pcie_card *card)
{
\tbool ready;

\tif (card == NULL || card->parf == 0) {
\t\treturn false;
\t}
\tsid_table(card->parf);
\tif (!dma_open() || !smmu_open()) {
\t\treturn false;
\t}
\tannibale_apps_smmu_lock();
\tready = rmt_smmu_window();
\tannibale_apps_smmu_unlock();
\tif (ready) {
\t\trmt_iova_size = dma.size;
\t\trmt_iova_ready = true;
\t}
\tprintf("pcie: step 10: apps SMMU stage-1 IOVA %#llx -> lowdma %#llx (%llu MiB): %s\\n",
\t    RMT_IOVA_BASE, dma.pa, (unsigned long long)(dma.size >> 20), ready ? "ready" : "failed");
\treturn ready;
}
"""


# ---- S3.1: annibale_apple80211.c 锚点（UniXNU 路径专用，nw_wifi_country_get 由组件提供） ----
AP_INCLUDE_ANCHOR = "#include <sys/systm.h>\n"
AP_INCLUDE_NEW = ("#include <sys/systm.h>\n#include <pexpert/pexpert.h>\n"
                  "\n/* S3.1: 组件的动态国家码（alpha2），取不到时调用方回退 CN。 */\n"
                  "extern void nw_wifi_country_get(char cc[3]);\n")
AP_ELEMENTS_ANCHOR = "\tuint8_t elements[1024];\n"
AP_ELEMENTS_NEW = "\tuint8_t elements[2048];            /* S3.1: IE 上限 1024 -> 2048（0x8c + 2048 = 0x88c，caller_tag 在其后） */\n"
AP_ASSERT_ANCHOR = "_Static_assert(sizeof(struct apple80211_scan_result) == 1164 &&"
AP_ASSERT_NEW = "_Static_assert(sizeof(struct apple80211_scan_result) == 2188 &&"
AP_SNR_ANCHOR = "static int16_t\nsignal_to_noise(int16_t rssi, int16_t noise)\n"
AP_SNR_NEW = """/* S3.1: RSSI_BOUNDS 阈值缺省 -95（弱 5 GHz 可见），wifi_rssi_min boot-arg 可覆盖（正负皆可）。 */
static int32_t
wifi_rssi_threshold(void)
{
	static int32_t cached;
	static bool read;

	if (!read) {
		uint32_t v = 0;

		cached = -95;
		if (PE_parse_boot_argn("wifi_rssi_min", &v, sizeof(v))) {
			if (v >= 50 && v <= 100) {
				cached = -(int32_t)v;
			} else if ((int32_t)v >= -100 && (int32_t)v <= -50) {
				cached = (int32_t)v;
			}
		}
		read = true;
	}
	return cached;
}

""" + AP_SNR_ANCHOR
AP_RSSI_ANCHOR = "\t\t} answer = { .version = 1, .rssi_min = -100, .rssi_max = 0, .rssi_threshold = -80 };\n"
AP_RSSI_NEW = "\t\t} answer = { .version = 1, .rssi_min = -100, .rssi_max = 0, .rssi_threshold = wifi_rssi_threshold() };\n"
AP_TAG_ANCHOR = ("\tif (request->req_len >= sizeof(*result) && copyin(request->req_data, result, offsetof(struct apple80211_scan_result,\n"
                 "\t    elements)) == 0 && result->elements_length < room) {\n"
                 "\t\troom = result->elements_length;\n"
                 "\t}\n"
                 "\tbzero(result, sizeof(*result));\n")
AP_TAG_NEW = ("\tuint8_t caller_tag[64];\n"
              "\tbool have_tag = false;\n"
              "\n"
              "\tif (request->req_len >= sizeof(*result) && copyin(request->req_data, result, offsetof(struct apple80211_scan_result,\n"
              "\t    elements)) == 0 && result->elements_length < room) {\n"
              "\t\troom = result->elements_length;\n"
              "\t}\n"
              "\t/* S3.1: 调用方在 0x88c 处的 caller_tag[64] 先抄回，写完只覆盖本结构字段，不清它。 */\n"
              "\tif (size >= 0x88c + sizeof(caller_tag) &&\n"
              "\t    copyin(request->req_data + 0x88c, caller_tag, sizeof(caller_tag)) == 0) {\n"
              "\t\thave_tag = true;\n"
              "\t}\n"
              "\tbzero(result, sizeof(*result));\n"
              "\tif (have_tag) {\n"
              "\t\tmemcpy((char *)result + 0x88c, caller_tag, sizeof(caller_tag));\n"
              "\t}\n")
AP_COUNTRY_ANCHOR = ("\tcase 51: {                              /* COUNTRY_CODE */\n"
                     "\t\tstatic const char cc[4] = \"CN\";\n"
                     "\n"
                     "\t\treturn give(request, cc, sizeof(cc));\n"
                     "\t}\n")
AP_COUNTRY_NEW = ("\tcase 51: {                              /* COUNTRY_CODE */\n"
                  "\t\tchar cc[4] = \"CN\";\n"
                  "\n"
                  "\t\tnw_wifi_country_get(cc);\n"
                  "\t\tcc[3] = '\\0';\n"
                  "\t\tif (cc[0] == '\\0' || (cc[0] == 'X' && cc[1] == 'X')) {\n"
                  "\t\t\tcc[0] = 'C';\n"
                  "\t\t\tcc[1] = 'N';\n"
                  "\t\t\tcc[2] = '\\0';\n"
                  "\t\t}\n"
                  "\t\treturn give(request, cc, sizeof(cc));\n"
                  "\t}\n")
AP_SET22_ANCHOR = ("\tcase 22:                                /* leave the network */\n"
                   "\t\treturn annibale_sta_ask_leave();\n")
AP_SET22_NEW = AP_SET22_ANCHOR + (
    "\tcase 29:                                /* DEAUTH(set 形式): 离开当前网络 */\n"
    "\t\treturn annibale_sta_ask_leave();\n"
    "\tcase 90: {                              /* SCANCACHE_CLEAR: 清扫描结果游标 */\n"
    "\t\tlck_mtx_lock(&apple80211_lock);\n"
    "\t\tbzero(result_readers, sizeof(result_readers));\n"
    "\t\tlck_mtx_unlock(&apple80211_lock);\n"
    "\t\treturn 0;\n"
    "\t}\n")


def patch_apple80211(text):
    """S3.1 的 Apple80211 补全；锚点缺失或重复直接报错，改回旧值必败在这里。"""
    text = replace_once(text, AP_INCLUDE_ANCHOR, AP_INCLUDE_NEW)
    text = replace_once(text, AP_ELEMENTS_ANCHOR, AP_ELEMENTS_NEW)
    text = replace_once(text, AP_ASSERT_ANCHOR, AP_ASSERT_NEW)
    text = replace_once(text, AP_SNR_ANCHOR, AP_SNR_NEW)
    text = replace_once(text, AP_RSSI_ANCHOR, AP_RSSI_NEW)
    text = replace_once(text, AP_TAG_ANCHOR, AP_TAG_NEW)
    text = replace_once(text, AP_COUNTRY_ANCHOR, AP_COUNTRY_NEW)
    text = replace_once(text, AP_SET22_ANCHOR, AP_SET22_NEW)
    return text


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"anchor is not unique (count={text.count(old)}): {old[:80]!r}")
    return text.replace(old, new, 1)


def apply_tree(root):
    root = Path(root)
    src = root / "xnu-src/xnu-12377.121.6"
    if not (src / "bsd/conf/files").is_file():
        raise ValueError(f"{src}: xnu26/apply.sh has not been run")

    # The board file lives in xnu/files (reproducible from apply.sh) and in the
    # expanded tree (for local builds).
    for dest in (root / "xnu/files/bsd/dev/unixnu", src / "bsd/dev/unixnu"):
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / "unixnu_wifi_board.c"
        data = BOARD.read_bytes()
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
        abi = dest / "nw_abi.h"
        abi_data = ABI.read_bytes()
        if not abi.exists() or abi.read_bytes() != abi_data:
            abi.write_bytes(abi_data)

    files = src / "bsd/conf/files"
    text = files.read_text()
    if FILES_ENTRY not in text:
        text = replace_once(text, FILES_ANCHOR, FILES_ANCHOR + FILES_ENTRY)
        files.write_text(text)

    for mhi in (root / "xnu/files/bsd/dev/mhi/mhi_pcie.c", src / "bsd/dev/mhi/mhi_pcie.c"):
        text = mhi.read_text()
        changed = False
        if "mhi_pcie_ep_conf_read" not in text:
            text = replace_once(text, CONF_ANCHOR, CONF_ANCHOR + CONF_EXTRA)
            changed = True
        if 'strcmp(last, "amss.bin") == 0' not in text:
            text = replace_once(text, AMSS_ANCHOR, AMSS_NEW)
            changed = True
        if "haotian_wifi_ltr_apply" not in text:
            text = replace_once(text, LTR_HELPER_ANCHOR, LTR_HELPER_ANCHOR + LTR_HELPER)
            changed = True
        if "haotian_wifi_ltr_apply();" not in text:
            text = replace_once(text, LTR_CALL_ANCHOR, LTR_CALL_NEW)
            changed = True
        if changed:
            mhi.write_text(text)
    for fw in (root / "xnu/files/bsd/dev/mhi/mhi_pcie_fw.c",
               src / "bsd/dev/mhi/mhi_pcie_fw.c"):
        text = fw.read_text()
        if "mhi_pcie_radio_prepare" not in text:
            text = replace_once(text, MHI_FW_ANCHOR, MHI_FW_ANCHOR + MHI_FW_EXTRA)
        elif "RMT_IOVA_BASE 0x97fff000" not in text:
            start = text.find("/* ---- UniXNU step 10:")
            if start < 0:
                start = text.find("/* UniXNU step 10:")
            if start < 0:
                raise ValueError("cannot locate existing step-10 SMMU wrapper")
            end = text.find("/* ---- the card", start)
            if end < 0:
                raise ValueError("cannot locate end of step-10 SMMU wrapper")
            text = text[:start] + MHI_FW_EXTRA + "\n" + text[end:]
        if "haotian_wifi_ltr_apply" not in text:
            text = replace_once(text, HOT_RST_ANCHOR, HOT_RST_NEW)
        if "rmt_smmu_window" in text:
            fw.write_text(text)
    for ap in (root / "xnu/files/bsd/dev/annibale/annibale_apple80211.c",
               src / "bsd/dev/annibale/annibale_apple80211.c"):
        text = ap.read_text()
        if "wifi_rssi_threshold" not in text:
            ap.write_text(patch_apple80211(text))
    return src / "bsd/dev/unixnu/unixnu_wifi_board.c"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_board.py <kernel-tree>")
    print("wrote", apply_tree(sys.argv[1]))
