/* Exact haotian S3910 report layout, captured in attempt 22.
 * Caller supplies uint8_t/uint16_t/uint32_t and memset/memcpy/memcmp.
 * No allocation, MMIO or kernel dependency; reject a changed config.
 */
#ifndef HAOTIAN_SYNA_TOUCH_DECODE_H
#define HAOTIAN_SYNA_TOUCH_DECODE_H
#define SYNA_TOUCH_OBJECTS 10u
#define SYNA_TOUCH_DOWN 1u
#define SYNA_TOUCH_MOVE 2u
#define SYNA_TOUCH_UP 3u
struct syna_touch_point { uint16_t x,y,z; uint8_t classification,width_x,width_y; };
struct syna_touch_frame { uint16_t mask; struct syna_touch_point points[SYNA_TOUCH_OBJECTS]; };
struct syna_touch_state { struct syna_touch_frame last; };
struct syna_touch_event { uint32_t type,index,x,y; };
static int syna_touch_config_supported(const uint8_t *config,uint32_t size)
{
    static const uint8_t prefix[]={0x10,8,0x1b,48,0x18,8,1,6,4,7,4,8,16,9,16,10,16,11,8,12,8,3,0};
    if (!config || size!=128 || memcmp(config,prefix,sizeof(prefix))) return 0;
    for (uint32_t i=sizeof(prefix);i<size;i++) if (config[i]) return 0;
    return 1;
}
static uint16_t syna_touch_le16(const uint8_t *p) { return (uint16_t)((uint16_t)p[0]|(uint16_t)p[1]<<8); }
static int syna_touch_decode(const uint8_t *payload,uint32_t size,struct syna_touch_frame *out)
{
    struct syna_touch_frame next;
    uint16_t seen=0;
    if (!payload || !out || size<8) return 0;
    uint32_t count=payload[7];
    if (count>SYNA_TOUCH_OBJECTS || size!=8+count*9) return 0;
    memset(&next,0,sizeof(next));
    for (uint32_t i=0;i<count;i++) {
        const uint8_t *p=payload+8+i*9;
        uint32_t index=p[0]&15, classification=p[0]>>4;
        uint16_t x=syna_touch_le16(p+1),y=syna_touch_le16(p+3);
        if (index>=SYNA_TOUCH_OBJECTS || classification>2 || x>1439 || y>3199 || (seen&(1u<<index))) return 0;
        seen|=(uint16_t)(1u<<index);
        next.points[index]=(struct syna_touch_point){x,y,syna_touch_le16(p+5),(uint8_t)classification,p[7],p[8]};
        if (classification==1 || classification==2) next.mask|=(uint16_t)(1u<<index);
    }
    *out=next;
    return 1;
}
/* Capacity for all ten events is required before changing state. UP retains the
 * last position, rather than converting a missing object into an UP at 0,0.
 * Coordinates use the existing annibale_touch_post 0..65535 convention.
 */
static int syna_touch_step(struct syna_touch_state *state,const struct syna_touch_frame *frame,
                          struct syna_touch_event *events,uint32_t capacity,uint32_t *count)
{
    if (!state || !frame || !events || !count || capacity<SYNA_TOUCH_OBJECTS || (frame->mask&~1023u)) return 0;
    for (uint32_t i=0;i<SYNA_TOUCH_OBJECTS;i++)
        if ((frame->mask&(1u<<i)) && (frame->points[i].x>1439 || frame->points[i].y>3199)) return 0;
    uint32_t n=0;
    for (uint32_t i=0;i<SYNA_TOUCH_OBJECTS;i++) {
        uint32_t was=state->last.mask&(1u<<i),now=frame->mask&(1u<<i);
        if (!was && !now) continue;
        const struct syna_touch_point *p=now?&frame->points[i]:&state->last.points[i];
        events[n++]=(struct syna_touch_event){now?(was?SYNA_TOUCH_MOVE:SYNA_TOUCH_DOWN):SYNA_TOUCH_UP,
            i,(uint32_t)p->x*65535u/1439u,(uint32_t)p->y*65535u/3199u};
    }
    state->last=*frame;
    *count=n;
    return 1;
}
#endif
