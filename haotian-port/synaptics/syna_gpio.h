/* SM8750 TLMM: preserve non-mux fields and claim eGPIO for APPS.
 * MiCode dada-v-oss afb5a488a44e7e980b2ef7b4c145703cfcb7aac5:
 * pinctrl-sun.c egpio_present=11, egpio_enable=12; pinctrl-msm.c set_mux.
 * Caller must save CFG and the writable OUT latch before changing any pin.
 */
static uint32_t syna_gpio_config(uint32_t previous, uint32_t fields)
{
    uint32_t result = (previous & ~0x3ffu) | (fields & 0x3ffu);
    if (previous & (1u << 11)) result |= 1u << 12;
    return result;
}
