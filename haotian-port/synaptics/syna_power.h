/* haotian: DT-proven CMD_DB and Apps RSC DRV2. Only ldob12 information/votes. */
#define SYNA_DB_SIZE 0x20000u
static uint16_t sy_u16(const uint8_t *p) { return (uint16_t)(p[0] | (uint16_t)p[1]<<8); }
static uint32_t sy_u32(const uint8_t *p) { return p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24; }
static uint32_t sy_find_ldob12(const uint8_t *db, uint32_t size)
{
    static const uint8_t id[8]={'l','d','o','b','1','2',0,0};
    uint32_t found=0;
    if (size<144 || sy_u32(db+4)!=0x0c0330db) return 0;
    for (unsigned s=0;s<8;s++) {
        const uint8_t *slave=db+8+s*16;
        uint32_t off=sy_u16(slave+2), count=sy_u16(slave+6);
        if (!sy_u16(slave)) continue;
        if (count>512 || off>size-144 || count>(size-144-off)/24) return 0;
        for (unsigned i=0;i<count;i++) {
            const uint8_t *entry=db+144+off+i*24;
            if (memcmp(entry,id,8)) continue;
            uint32_t addr=sy_u32(entry+16);
            if (found || (addr&15) || ((addr>>16)&7)!=4) return 0;
            found=addr;
        }
    }
    return found;
}
#define SY_RSC 0x16520000ULL
#define SY_TCS(s) (0xd00u+0x2a0u*(s))
#define SY_TRIGGER (1u<<24)
#define SY_ACTIVE (1u<<16)
static int sy_retained;
static uint32_t sy_last_status[3],sy_last_response[3],sy_last_slot;

/* IO/IRQ/wait callbacks are supplied by EFI or the host harness. */
static int sy_transaction(uint32_t resource, int write, uint32_t values[3], unsigned first, unsigned count)
{
    if (first>2 || !count || count>3-first || (!write && count!=1) ||
        sy_retained || !resource || (resource&15) || ((resource>>16)&7)!=4 ||
        (write && (values[0]>1800 || values[1]>7 || values[2]>1))) return 0;
    uint64_t irqmask=sy_irq_mask();
    uint32_t version=sy_mm_read(SY_RSC), slot=3, bit=0, base=0;
    if (((version>>16)&255)!=3) goto refuse;
    uint32_t irqenable=sy_mm_read(SY_RSC+0xd00), irqstatus=sy_mm_read(SY_RSC+0xd04);
    if (irqenable==0xffffffff || irqstatus==0xffffffff) goto refuse;
    for (unsigned s=0;s<3;s++) {
        uint32_t t=SY_TCS(s), ctl=sy_mm_read(SY_RSC+t+0x24);
        uint32_t en=sy_mm_read(SY_RSC+t+0x2c), status=sy_mm_read(SY_RSC+t+0x28);
        if (ctl==0xffffffff || en==0xffffffff || status==0xffffffff || (en&~255u)) goto refuse;
        for (unsigned c=0;c<8;c++) {
            if (!(en&(1u<<c))) continue;
            uint32_t addr=sy_mm_read(SY_RSC+t+0x38+24*c);
            if ((addr&~15u)==resource) goto refuse;
        }
        /* Never reuse firmware's DDR slot zero. */
        if (s && status==1 && !(ctl&SY_TRIGGER) && !en && !(irqstatus&(1u<<s))) slot=s;
    }
    if (slot==3) goto refuse;
    base=SY_TCS(slot);bit=1u<<slot;
    uint32_t oldctl=sy_mm_read(SY_RSC+base+0x24), oldwait=sy_mm_read(SY_RSC+base+0x20);
    uint32_t saved[3][3];
    for (unsigned c=0;c<3;c++) for (unsigned r=0;r<3;r++)
        saved[c][r]=sy_mm_read(SY_RSC+base+0x34+24*c+4*r);
    sy_mm_write(SY_RSC+base+0x24,oldctl&~(SY_ACTIVE|SY_TRIGGER));
    const unsigned offsets[3]={0,8,4}; /* voltage, mode, enable */
    for (unsigned c=0;c<count;c++) {
        sy_mm_write(SY_RSC+base+0x34+24*c,8u|256u|(write?65536u:0u));
        sy_mm_write(SY_RSC+base+0x38+24*c,resource+offsets[first+c]);
        if (write) sy_mm_write(SY_RSC+base+0x3c+24*c,values[first+c]);
    }
    uint32_t enabled=(1u<<count)-1;
    sy_mm_write(SY_RSC+base+0x20,enabled);
    sy_mm_write(SY_RSC+base+0x2c,enabled);
    sy_mm_write(SY_RSC+0xd00,irqenable|bit);
    sy_mm_write(SY_RSC+base+0x24,(oldctl&~SY_TRIGGER)|SY_ACTIVE);
    sy_mm_write(SY_RSC+base+0x24,(oldctl&~SY_TRIGGER)|SY_ACTIVE|SY_TRIGGER);
    for (unsigned poll=0;poll<2000;poll++) {
        if ((sy_mm_read(SY_RSC+0xd04)&bit) && sy_mm_read(SY_RSC+base+0x28)==1) {
            sy_last_slot=slot;
            int complete=1;
            for (unsigned c=0;c<count;c++) {
                uint32_t status=sy_mm_read(SY_RSC+base+0x40+24*c);
                sy_last_status[first+c]=status;
                sy_last_response[first+c]=sy_mm_read(SY_RSC+base+0x44+24*c);
                if ((status&0x10100u)!=0x10100u) complete=0;
                if (!write) values[first+c]=sy_last_response[first+c];
            }
            sy_mm_write(SY_RSC+base+0x24,oldctl&~(SY_TRIGGER|SY_ACTIVE));
            sy_mm_write(SY_RSC+base+0x2c,0);
            sy_mm_write(SY_RSC+base+0x20,oldwait);
            for (unsigned c=0;c<3;c++) for (unsigned r=0;r<3;r++)
                sy_mm_write(SY_RSC+base+0x34+24*c+4*r,saved[c][r]);
            sy_mm_write(SY_RSC+0xd08,bit);
            sy_mm_write(SY_RSC+0xd00,irqenable);
            sy_mm_write(SY_RSC+base+0x24,oldctl);
            sy_irq_restore(irqmask);
            return complete;
        }
        sy_wait_us(100);
    }
    /* Never reuse or overwrite an unconfirmed in-flight request. Keep its IRQ masked. */
    sy_retained=1;
    sy_mm_write(SY_RSC+0xd00,irqenable&~bit);
refuse:
    sy_irq_restore(irqmask);
    return 0;
}
/* Linux rpmh_read submits one command and consumes command zero's response. */
static int sy_vote(uint32_t resource, int write, uint32_t values[3])
{
    memset(sy_last_status,0,sizeof(sy_last_status));
    memset(sy_last_response,0,sizeof(sy_last_response));
    if (write) return sy_transaction(resource,1,values,0,3);
    for (unsigned i=0;i<3;i++) if (!sy_transaction(resource,0,values,i,1)) return 0;
    return 1;
}
static int sy_prior_valid(const uint32_t v[3])
{
    return v[0]<=1800 && v[1]<=7 && v[2]<=1;
}
