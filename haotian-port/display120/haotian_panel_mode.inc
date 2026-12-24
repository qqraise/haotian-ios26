/*
 * Xiaomi 15 Pro (haotian) panel mode switch.
 *
 * Android's qcom,mdss_dsi_o2_42_02_0a_dsc_cmd DTB uses the following DCS
 * sequence for wqhd_normal_120hz_index_01. Software pacing does not prove
 * the panel mode. Keep this path opt-in: fb_mode=120 is required, and log
 * the hardware frame count after sending the sequence.
 */

static TUNABLE(uint32_t, gPanelMode, "fb_mode", 0);

/* Read-only timing evidence; never infer refresh from fb_hz alone. */
static void
haotian_panel_timing_snapshot(const char *phase)
{
    static const uint32_t offsets[] = {
        0x000, 0x004, 0x008, 0x00c, 0x060, 0x084, 0x0ac,
        0x26c, 0x280, 0x284, 0x288, 0x28c, 0x294, 0x298, 0x2b4
    };
    for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); i++) {
        IOLog("MiniIOMobileFramebuffer: haotian timing %s INTF1[%03x]=%08x\n",
            phase, offsets[i], flip_rd(FLIP_INTF(1) + offsets[i]));
    }
}

static TUNABLE(uint32_t, gPanelRateTrace, "fb_rate_trace", 0);

/* Read-only command-mode evidence, bounded to one second per sample.
 * INTF frame count reports transport, not direct optical panel refresh.
 * Do not interpret the RD_PTR upper half as frames on this DPU revision
 * until the Android register reference confirms its layout.
 */
static void
haotian_panel_rate_sample(const char *phase)
{
    if (gPanelRateTrace == 0) { return; }
    uint32_t first = dcs_frames(), prev = first;
    uint32_t mdp_first = flip_rd(FLIP_INTF(1) + 0x0a4), mdp_prev = mdp_first;
    uint64_t began = mach_absolute_time(), last = began, now, ns;
    for (unsigned i = 0; i < 8; i++) {
        IOSleep(125);
        uint32_t frame = dcs_frames();
        uint32_t mdp = flip_rd(FLIP_INTF(1) + 0x0a4);
        now = mach_absolute_time();
        absolutetime_to_nanoseconds(now - last, &ns);
        IOLog("MiniIOMobileFramebuffer: haotian rate %s sample %u frames +%u in %llu us; "
            "mdp_a4 +%u rdptr %08x wrptr %08x sync %08x auto %08x dsi_status %08x\n",
            phase, i, frame - prev, ns / NSEC_PER_USEC,
            mdp - mdp_prev,
            flip_rd(FLIP_INTF(1) + 0x298), flip_rd(FLIP_INTF(1) + 0x2b0),
            flip_rd(FLIP_INTF(1) + 0x288), flip_rd(FLIP_INTF(1) + 0x2b4),
            dcs_rd(DSI_STATUS));
        IOLog("MiniIOMobileFramebuffer: haotian rate %s sample %u rdptr_ext %08x "
            "ts_ctrl %08x panel_ts_hi_lo %08x:%08x mdp_ts_hi_lo %08x:%08x\n",
            phase, i, flip_rd(FLIP_INTF(1) + 0x2dc), flip_rd(FLIP_INTF(1) + 0x210),
            flip_rd(FLIP_INTF(1) + 0x218), flip_rd(FLIP_INTF(1) + 0x214),
            flip_rd(FLIP_INTF(1) + 0x220), flip_rd(FLIP_INTF(1) + 0x21c));
        prev = frame;
        mdp_prev = mdp;
        last = now;
    }
    absolutetime_to_nanoseconds(last - began, &ns);
    uint64_t rate = ns ? (uint64_t)(prev - first) * 1000000000000ULL / ns : 0;
    uint64_t mdp_rate = ns ? (uint64_t)(mdp_prev - mdp_first) * 1000000000000ULL / ns : 0;
    IOLog("MiniIOMobileFramebuffer: haotian rate %s total +%u in %llu us = %llu millihertz; "
        "ac_120=%u mdp_a4_millihertz=%llu panel_refresh=unverified\n", phase, prev - first,
        ns / NSEC_PER_USEC, rate, rate >= 114000 && rate <= 126000, mdp_rate);
}

static bool
haotian_panel_mode_120(void)
{
	/* Short packet: LAST | type << 16 | data1 << 8 | data0.
	 * Same embedding as dcs_read's 0x80370002; no LONG bit or payload word.
	 * dcs_send pads the FIFO to a word pair; DMA length remains 4 bytes.
	 */
	static const uint32_t packets[] = {
		0x8015006du, /* DCS 6d 00 */
		0x8015146fu, /* DCS 6f 14 */
		0x80156635u, /* DCS 35 66 */
		0x8015046fu, /* DCS 6f 04 */
		0x80150035u, /* DCS 35 00 */
	};
	uint32_t before, frames;
	uint64_t began, elapsed_ns;

	if (gPanelMode != 120) {
		return true;
	}
	haotian_panel_timing_snapshot("before DCS");
	haotian_panel_rate_sample("before DCS");
	for (unsigned i = 0; i < sizeof(packets) / sizeof(packets[0]); i++) {
		struct dcs_regs b, a;
		dcs_snap(&b);
		const char *why = dcs_send(&packets[i], 1, 4);
		dcs_snap(&a);
		if (why == NULL) {
			why = dcs_problem(&b, &a);
		}
		if (why != NULL) {
			IOLog("MiniIOMobileFramebuffer: panel mode 120: packet %u failed: %s\n", i, why);
			return false;
		}
		IODelay(100);
	}
	IOSleep(20);
	before = dcs_frames();
	began = mach_absolute_time();
	IOSleep(100);
	frames = dcs_frames() - before;
	absolutetime_to_nanoseconds(mach_absolute_time() - began, &elapsed_ns);
	IOLog("MiniIOMobileFramebuffer: panel mode 120: DCS 6d00 sequence sent; INTF1 frames +%u in %llu us\n",
		frames, elapsed_ns / NSEC_PER_USEC);
	haotian_panel_timing_snapshot("after DCS");
	haotian_panel_rate_sample("after DCS");
	if (elapsed_ns != 0) {
		IOLog("MiniIOMobileFramebuffer: haotian measured INTF1 rate %llu millihertz (target 120000)\n",
		    (uint64_t)frames * 1000000000000ULL / elapsed_ns);
	}
	if (frames == 0) {
		IOLog("MiniIOMobileFramebuffer: panel mode 120: INTF1 frames stopped\n");
		return false;
	}
	return true;
}
