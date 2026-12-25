/* Optional 48 kHz bring-up signal for distortion triage; enters the ordinary
 * guarded PCM path. Four segments of ~0.167 s: T low-frequency, B
 * low-frequency, both quiet, both loud. The low segments probe HPF and
 * bottom-amp behaviour; the 1500 Hz pair compares quiet against full-scale
 * amplitude to expose gain-staging and clipping. */
#ifndef HAOTIAN_TEST_TONE_H
#define HAOTIAN_TEST_TONE_H
#define HT_TONE_RATE 48000u
#define HT_TONE_SEGMENT 8000u
#define HT_TONE_SEGMENTS 4u
#define HT_TONE_FRAMES (HT_TONE_SEGMENTS * HT_TONE_SEGMENT)
#define HT_TONE_FADE 240u
/* Per-segment tone: frequency in Hz, peak amplitude (<=4096) and channel
 * mask (bit0 = T/left, bit1 = B/right). */
struct ht_tone_seg { uint16_t hz; uint16_t amp; uint8_t ch; };
static const struct ht_tone_seg ht_tone_seg_table[HT_TONE_SEGMENTS] = {
    { 150u, 4096u, 1u },   /* T low: HPF / bottom-amp probe */
    { 150u, 4096u, 2u },   /* B low */
    {1500u, 1024u, 3u },   /* both, quiet reference */
    {1500u, 4096u, 3u },   /* both, loud: clipping / volume comparison */
};
static bool ht_tone_frame(uint32_t frame,int16_t out[2]) {
    static const int16_t sine[32]={0,799,1567,2276,2896,3406,3784,4017,
        4096,4017,3784,3406,2896,2276,1567,799,0,-799,-1567,-2276,
        -2896,-3406,-3784,-4017,-4096,-4017,-3784,-3406,-2896,-2276,-1567,-799};
    if (!out) return false;
    out[0]=out[1]=0;
    if (frame>=HT_TONE_FRAMES) return false;
    uint32_t segment=frame/HT_TONE_SEGMENT,local=frame%HT_TONE_SEGMENT;
    uint32_t edge=HT_TONE_SEGMENT-1u-local;
    if (edge>local) edge=local;
    if (edge>HT_TONE_FADE) edge=HT_TONE_FADE;
    const struct ht_tone_seg *s=&ht_tone_seg_table[segment];
    /* Phase index into the 32-point table; max 31999*1500*32 < 2^32. */
    uint32_t ph=frame*(uint32_t)s->hz*32u/HT_TONE_RATE;
    int32_t sample=(int32_t)sine[ph&31u]*(int32_t)s->amp/4096;
    sample=sample*(int32_t)edge/(int32_t)HT_TONE_FADE;
    if (s->ch&1u) out[0]=(int16_t)sample;
    if (s->ch&2u) out[1]=(int16_t)sample;
    return true;
}
#endif