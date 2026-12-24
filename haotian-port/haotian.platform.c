/*
 * haotian (Xiaomi 15 Pro, SM8750): paste into xnuloader/platform_private.h next to the other
 * platforms and add &platform_haotian to platforms[]. Every value below is measured, not assumed:
 *
 *   GIC      /soc/interrupt-controller@16000000: reg = <0x16000000 0x10000>, redist = <0x16080000 0x200000>,
 *            redistributor-stride = <0x40000>, #redistributor-regions = <1>. Identical to annibale.
 *   PSCI     psci { compatible = "arm,psci-1.0"; method = "smc"; } -> psci_hvc = 0.
 *   cores    core_mpidr matches the DT cpu nodes 0x0..0x500 + 0x10000/0x10100 (8 cores).
 *   small    6 cores with capacity-dmips-mhz 0x700, 2 prime with 0x766 -> bits 0..5.
 *   fb       splash_region = <0xFC800000 0x2B00000> (43 MiB). NOTE: same base as annibale, so
 *            fb_base alone does not tell the two apart -- match on (fb_base, width, height);
 *            haotian is 1440x3200, annibale 1156x2510. See el2-gunyah-strategy.md section 5.
 */
static const struct platform platform_haotian = {
	.name = "haotian", .io_base = 0x00400000, .io_size = 0x3FC00000,
	.gic_dist = 0x16000000, .gic_redist = 0x16080000,
	.gic_redist_size = 0x200000, .gic_redist_stride = 0x40000,
	/*
	 * uart stays 0 on purpose: the console is the GENI uart at 0xa9c000 (115200n8), but its QUP
	 * clock is gated until a driver enables it, and the Android side runs console=ttynull with
	 * that interrupt counting 0 -- the SE is very likely not brought out to a pad. Flip it when
	 * the test point is found.
	 */
	.uart = 0, .psci_hvc = 0, .log_other_cpu = 1,
	.cores = 8, .core_mpidr = {0x0, 0x100, 0x200, 0x300, 0x400, 0x500, 0x10000, 0x10100},
	.small_cores = 0x3f,
	.fb_base = 0xFC800000,
};
