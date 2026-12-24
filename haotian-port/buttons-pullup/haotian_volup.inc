/* Haotian opt-in GPIO6 bias correction.
 * Android runtime: PM8550 SID1 GPIO6, input, normal, VIN1, 30uA pull-up.
 * Loader runtime: the same enabled input, but pull=5 (disabled).
 * Only offset 0x42 is writable here. No PON, regulator, IRQ or supply writes.
 */
static const char *
haotian_volup_write_pull(uint8_t value)
{
	vm_offset_t channel;
	uint64_t start, interval;
	uint32_t status;

	if (!pin.found || !pin.exact || pin.ppid != 0x18d ||
	    pin.owner != ARB_SYSTEM || pin.channel >= APID_MAX) {
		return "no exact EE0-owned GPIO6 channel";
	}
	channel = ml_io_map(ARB_CHNLS_PHYS + 0x1000UL * pin.channel, 0x1000);
	if (!channel) return "GPIO6 write-channel mapping failed";
	nanoseconds_to_absolutetime(READ_TIMEOUT_US * (uint64_t)NSEC_PER_USEC, &interval);
	annibale_spmi_lock();
	start = mach_absolute_time();
	wr(channel + 0x10, value); /* CH_WDATA0, one byte */
	wr(channel + CH_CMD, CMD_OPC(0) | CMD_REG(GPIO_REG_PULL));
	do {
		status = rd(channel + CH_STATUS);
	} while (!(status & STATUS_DONE) && mach_absolute_time() - start < interval);
	annibale_spmi_unlock();
	if (!(status & STATUS_DONE)) return "GPIO6 write timeout";
	if (status & STATUS_DENIED) return "GPIO6 write denied";
	if (status & STATUS_FAILURE) return "GPIO6 write failed";
	if (status & STATUS_DROPPED) return "GPIO6 write dropped";
	return NULL;
}

/* Called after read-only identity/setup collection, before enabling the key. */
static bool
haotian_volup_prepare(uint8_t setup[8], uint8_t *level)
{
	uint32_t enabled = 0;
	uint8_t type[2], expected[8], back[8], restored = 0;
	const char *problem;
	uint32_t version;

	if (!PE_parse_boot_argn("buttons_volup_pullup", &enabled, sizeof(enabled)) || enabled != 1) {
		return true; /* legacy read-only checks still apply */
	}
	version = rd(arb_core + ARB_VERSION);
	if (version < ARB_VERSION_7 || version >= 0x80000000u ||
	    !pin.found || !pin.exact || pin.ppid != 0x18d ||
	    pin.owner != ARB_SYSTEM || pin.channel >= APID_MAX) {
		printf("buttons: haotian volume-up bias refused: identity/ownership/layout\n");
		return false;
	}
	problem = spmi_read(&pin, REG_TYPE, type, 2);
	if (problem || type[0] != GPIO_TYPE || type[1] != GPIO_SUBTYPE_MV_VIN3) {
		printf("buttons: haotian volume-up bias refused: GPIO type/subtype\n");
		return false;
	}
	/* Match the observed input. Do not convert an output, alter VIN or mux. */
	if ((setup[0] & 3) != 0 || (setup[1] & 7) != 1 ||
	    (setup[4] & 0x0f) != 0 || !(setup[6] & 0x80)) {
		printf("buttons: haotian volume-up bias refused: input/VIN/mux/enable\n");
		return false;
	}
	if ((setup[2] & 7) < 4) return true; /* already pulled up; no write */
	if ((setup[2] & 7) != 5) {
		printf("buttons: haotian volume-up bias refused: unexpected pull\n");
		return false;
	}
	memcpy(expected, setup, sizeof(expected));
	expected[2] &= (uint8_t)~7u; /* PMIC_GPIO_PULL_UP_30 = 0 */
	printf("buttons: haotian GPIO6 bias: PPID=0x18d APID=%u reg=0x42 %02x -> %02x (30uA)\n",
	    pin.channel, setup[2], expected[2]);
	problem = haotian_volup_write_pull(expected[2]);
	if (!problem) problem = spmi_read(&pin, GPIO_REG_MODE, back, sizeof(back));
	if (!problem && memcmp(back, expected, sizeof(back))) problem = "GPIO6 setup readback mismatch";
	if (!problem) problem = spmi_read(&pin, REG_RT_STATUS, level, 1);
	if (problem) {
		/* A timeout may have delivered the write. Restore only the same byte. */
		const char *rollback = haotian_volup_write_pull(setup[2]);
		if (!rollback) rollback = spmi_read(&pin, GPIO_REG_PULL, &restored, 1);
		if (!rollback && restored != setup[2]) rollback = "restore readback mismatch";
		printf("buttons: haotian GPIO6 bias failed: %s; original pull restore: %s; volume-up disabled\n",
		    problem, rollback ? rollback : "verified");
		return false;
	}
	memcpy(setup, back, sizeof(back));
	printf("buttons: haotian GPIO6 bias readback verified; level=%s\n",
	    (*level & GPIO_LEVEL) ? "released" : "held (await release)");
	return true;
}
