/* Loader /arm-io/reg uses bus-relative addresses, not physical GIC addresses.
 * loader_05_layout_run_kernel.inc subtracts io_base=0x00400000.
 */
static int syna_platform_supported(const void *type,uint32_t type_size,const uint64_t *reg,uint32_t reg_size)
{
    static const char expected[]="haotian";
    return type && reg && type_size==sizeof(expected) && !memcmp(type,expected,sizeof(expected)) &&
        reg_size==4*sizeof(uint64_t) && reg[0]==0x15c00000 && reg[1]==0x10000 &&
        reg[2]==0x15c80000 && reg[3]==0x200000;
}
