/* Bounded TouchComm v1 packet helpers. */
#define SYNA_PROBE_MAX 2048u
static int
syna_header(const uint8_t *h, uint32_t *length)
{
    if (h[0] != 0xa5) return 0;
    *length = (uint32_t)h[2] | (uint32_t)h[3] << 8;
    return *length <= SYNA_PROBE_MAX;
}
static int
syna_identity(const uint8_t *p, uint32_t n)
{
    if (n < 24 || p[0] != 1 || p[1] != 1) return 0;
    for (unsigned i = 2; i < 18; i++) {
        if (p[i] != 0 && (p[i] < 0x20 || p[i] > 0x7e)) return 0;
    }
    return p[2] == 'S' && p[3] == '3' && p[4] == '9' && p[5] == '1' && p[6] == '0';
}
