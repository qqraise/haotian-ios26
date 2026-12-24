/* Xiaomi 15 Pro / haotian S3910. Opt-in haotiantouch=1 only.
 * Transport, eGPIO claim, power sequence and report layout verified in loader
 * attempts 21-23. No firmware upload, persistent config or flash operations.
 * Physical SPI pins 32..35, AVDD switch114, reset161, IRQ162. SPI mode0.
 */
#include <kern/clock.h>
#include <kern/thread.h>
#include <kern/sched_prim.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <pexpert/pexpert.h>
#include <pexpert/device_tree.h>
#include <sys/annibale_input.h>
#include <sys/annibale_rpmh.h>
#include <sys/systm.h>
#include "syna_gpio.h"
#include "syna_touch_decode.h"
#include "syna_tcm_probe.h"
#include "syna_platform.h"
extern vm_offset_t ml_io_map(vm_offset_t,vm_size_t);
extern vm_offset_t ml_io_map_wcomb(vm_offset_t,vm_size_t);
extern kern_return_t thread_terminate(thread_t);
extern void annibale_tl(const char *,...) __printflike(1,2);
#define say(...) annibale_tl("haotian-syna: " __VA_ARGS__)
#define TLMM_PA 0x0f100000ULL
static vm_offset_t tlmm,rsc,cmd_db;
static uint32_t saved_cfg[7],saved_io[7];
static const unsigned pins[7]={32,33,34,35,114,161,162};
static int pins_owned;
static struct syna_touch_state contacts;
static uint8_t message[SYNA_PROBE_MAX];
static void pause_us(unsigned us) { delay_for_interval(us,NSEC_PER_USEC); }
static uint32_t read32(vm_offset_t addr)
{
    uint32_t v=*(volatile uint32_t *)addr;
    __asm__ volatile("dsb sy" ::: "memory");return v;
}
static void write32(vm_offset_t addr,uint32_t v)
{
    __asm__ volatile("dsb sy\nstr %w0,[%1]\ndsb sy" :: "r"(v),"r"(addr):"memory");
}
static uint32_t gpio_read(unsigned pin,unsigned offset) { return read32(tlmm+pin*0x1000+offset); }
static void gpio_write(unsigned pin,unsigned offset,uint32_t v) { write32(tlmm+pin*0x1000+offset,v); }
static void gpio_set(unsigned pin,unsigned high) { gpio_write(pin,4,high?2:0); }
/* Reuse the bounded loader-tested transaction, serialized with other XNU RPMh
 * clients. It never reuses inherited DDR slot0 or guesses a previous LDO vote.
 */
static uint32_t sy_mm_read(uint64_t addr) { return read32(rsc+(vm_offset_t)(addr-0x16520000ULL)); }
static void sy_mm_write(uint64_t addr,uint32_t v) { write32(rsc+(vm_offset_t)(addr-0x16520000ULL),v); }
/* XNU serializes every RSC client with annibale_rpmh_tcs_lock(). Unlike EFI,
 * this thread must retain scheduler-managed interrupt state: the bounded
 * 100us poll uses delay_for_interval(), which may assert_wait_deadline().
 * Raw DAIF masking here panicked in round25 before the first completion.
 * The shared mutex remains held across submission, polling and restoration.
 */
static uint64_t sy_irq_mask(void) { return 0; }
static void sy_irq_restore(uint64_t token) { (void)token; }
static void sy_wait_us(unsigned us) { pause_us(us); }
#include "syna_power.h"
static int power_on(void)
{
    uint32_t resource=sy_find_ldob12((const uint8_t *)cmd_db,SYNA_DB_SIZE),on[3]={1800,7,1};
    (void)sy_prior_valid; /* No RPMh read requests in this driver. */
    if (resource!=0x40b00) { say("unexpected ldob12 %#x; untouched\n",resource);return 0; }
    for (unsigned i=0;i<7;i++) {saved_cfg[i]=gpio_read(pins[i],0);saved_io[i]=gpio_read(pins[i],4);}
    if (saved_cfg[4]!=1 || saved_cfg[5]!=1 || (saved_io[4]&3) || (saved_io[5]&3)) {
        say("cold reset/AVDD baseline absent; cfg=%#x/%#x io=%#x/%#x; untouched\n",saved_cfg[4],saved_cfg[5],saved_io[4],saved_io[5]);return 0;
    }
    pins_owned=1;
    gpio_set(161,0);gpio_write(161,0,syna_gpio_config(saved_cfg[5],512));
    gpio_write(162,0,syna_gpio_config(saved_cfg[6],0));
    gpio_set(114,1);gpio_write(114,0,syna_gpio_config(saved_cfg[4],512));pause_us(3000);
    annibale_rpmh_tcs_lock();
    int completed=sy_vote(resource,1,on);
    if (sy_retained) {
        /* The helper has not established which of the two free slots finished;
         * retain both conservatively so no shared client overwrites the request. */
        annibale_rpmh_tcs_finish_diagnostic_locked(1,resource);
        annibale_rpmh_tcs_finish_diagnostic_locked(2,resource);
    }
    annibale_rpmh_tcs_unlock();
    say("fixed IOVDD vote completed=%d retained=%d slot=%u (no voltage readback)\n",completed,sy_retained,sy_last_slot);
    if (!completed) return 0;
    pause_us(60000);gpio_set(161,1);pause_us(200000);
    gpio_set(35,1);gpio_set(34,0);gpio_set(33,1);
    for (unsigned i=0;i<4;i++) {
        uint32_t cfg=syna_gpio_config(saved_cfg[i],(2u<<6)|(i?512u:0));
        gpio_write(pins[i],0,cfg);
        if (gpio_read(pins[i],0)!=cfg) {say("GPIO%u claim failed\n",pins[i]);return 0;}
    }
    return 1;
}
static void release_contacts(void)
{
    struct syna_touch_frame empty={0};struct syna_touch_event events[10];uint32_t n;
    if (syna_touch_step(&contacts,&empty,events,10,&n))
        for (uint32_t i=0;i<n;i++) annibale_touch_post(events[i].type,events[i].index,events[i].x,events[i].y);
}
static void power_off(void)
{
    release_contacts();
    if (!pins_owned) return;
    gpio_set(161,0);pause_us(3000);gpio_set(114,0);
    for (unsigned i=0;i<4;i++) {gpio_write(pins[i],4,saved_io[i]&2);gpio_write(pins[i],0,saved_cfg[i]);}
    gpio_write(162,4,saved_io[6]&2);gpio_write(162,0,saved_cfg[6]);
    pins_owned=0;say("stopped: SPI/IRQ restored; reset/AVDD low; unknown prior IOVDD not restored\n");
}
static void transfer(const uint8_t *tx,uint8_t *rx,uint32_t size)
{
    gpio_set(35,0);pause_us(2);
    for (uint32_t i=0;i<size;i++) {
        uint8_t out=tx?tx[i]:255,in=0;
        for (int bit=7;bit>=0;bit--) {
            gpio_set(33,(out>>bit)&1);pause_us(2);gpio_set(34,1);pause_us(2);
            in=(uint8_t)((in<<1)|(gpio_read(32,4)&1));gpio_set(34,0);
        }
        if (rx) rx[i]=in;
    }
    gpio_set(35,1);pause_us(100);
}
static int packet(uint8_t *code,uint32_t *size)
{
    uint8_t header[4],rest[SYNA_PROBE_MAX+3];
    transfer(NULL,header,4);
    if (!syna_header(header,size)) return 0;
    *code=header[1];if (!*size) return 1;
    transfer(NULL,rest,*size+3);
    if (rest[0]!=0xa5 || rest[1]!=3 || rest[*size+2]!=0x5a) return 0;
    memcpy(message,rest+2,*size);return 1;
}
static int command(uint8_t cmd,uint8_t arg,int has_arg,uint32_t *size)
{
    if (!((cmd==2 || cmd==0x20 || cmd==0x25) && !has_arg) &&
        !(cmd==6 && has_arg && arg==0xc0) && !(cmd==5 && has_arg && arg==0x11)) return 0;
    uint8_t tx[4]={cmd,(uint8_t)has_arg,0,arg},code;
    transfer(tx,NULL,3+(unsigned)has_arg);
    for (unsigned i=0;i<50;i++) {
        pause_us(5000);if ((gpio_read(162,4)&1) && i!=49) continue;
        if (!packet(&code,size)) return 0;
        if ((code==1 || (cmd==2 && code==0x10))) return 1;
        if (code>1 && code<0x10 && code!=3) return 0;
    }
    return 0;
}
static int identify(void)
{
    uint8_t code;uint32_t n=0;
    for (unsigned i=0;i<4 && !(gpio_read(162,4)&1);i++) if (!packet(&code,&n)) break;
    if (!command(2,0,0,&n) || !syna_identity(message,n)) {say("invalid S3910 application identity\n");return 0;}
    char part[17];memcpy(part,message+2,16);part[16]=0;say("part %s\n",part);
    if (!command(0x20,0,0,&n) || n<46 || syna_touch_le16(message+2)!=0 ||
        syna_touch_le16(message+32)!=1439 || syna_touch_le16(message+34)!=3199 || syna_touch_le16(message+36)!=10) {
        say("APP_INFO does not match tested panel\n");return 0;
    }
    if (!command(6,0xc0,1,&n) || !command(0x25,0,0,&n) || !syna_touch_config_supported(message,n)) {
        say("report setup/config does not match tested layout\n");return 0;
    }
    return command(5,0x11,1,&n);
}
static void sleep_poll(void)
{
    uint64_t deadline;clock_interval_to_deadline(2,NSEC_PER_MSEC,&deadline);
    assert_wait_deadline((event_t)&contacts,THREAD_UNINT,deadline);thread_block(THREAD_CONTINUE_NULL);
}
static void touch_thread(__unused void *parameter,__unused wait_result_t result)
{
    tlmm=ml_io_map(TLMM_PA,0xc0000);rsc=ml_io_map(0x16520000,0x10000);
    cmd_db=ml_io_map_wcomb(0x81c60000,0x20000);
    if (!tlmm || !rsc || !cmd_db) {say("mapping failed\n");goto done;}
    if (!power_on() || !identify()) {say("initialization failed\n");goto done;}
    say("ready: S3910 1439x3199, max10; posting to annibale-touch\n");
    uint32_t packets=0,bad=0,down=0,move=0,up=0,consecutive_bad=0;
    for (;;) {
        sleep_poll();if (gpio_read(162,4)&1) continue;
        uint8_t code;uint32_t n;
        if (!packet(&code,&n)) {bad++;if (++consecutive_bad>=3) break;continue;}
        if (code==0x10) {say("unexpected controller reset; stopping\n");break;}
        if (code!=0x11) continue;
        struct syna_touch_frame frame;struct syna_touch_event events[10];uint32_t count;
        if (!syna_touch_decode(message,n,&frame) || !syna_touch_step(&contacts,&frame,events,10,&count)) {
            bad++;if (++consecutive_bad>=3) break;continue;
        }
        consecutive_bad=0;packets++;
        for (uint32_t i=0;i<count;i++) {
            struct syna_touch_event *e=&events[i];
            if (e->type==1) down++;else if (e->type==2) move++;else up++;
            annibale_touch_post(e->type,e->index,e->x,e->y);
            if (packets<=8 || (e->type!=2 && down+up<=32)) say("event=%u id=%u x=%u y=%u\n",e->type,e->index,e->x,e->y);
        }
        if (!(packets%256)) say("packets=%u bad=%u down=%u move=%u up=%u mask=%u\n",packets,bad,down,move,up,contacts.last.mask);
    }
    say("transport stopped after repeated errors or reset\n");
done:
    power_off();thread_terminate(current_thread());
}
void haotian_synaptics_init(void)
{
    uint32_t enabled=0,legacy=0;thread_t thread;DTEntry entry;const void *property,*type;unsigned size,type_size;
    if (!PE_parse_boot_argn("haotiantouch",&enabled,sizeof(enabled)) || enabled!=1) return;
    if (PE_parse_boot_argn("touchscreen",&legacy,sizeof(legacy)) && legacy) {say("Goodix requested too; refusing concurrent drivers\n");return;}
    if (SecureDTLookupEntry(NULL,"/arm-io/gic",&entry)!=kSuccess ||
        SecureDTGetProperty(entry,"reg",&property,&size)!=kSuccess || size!=4*sizeof(uint64_t)) return;
    const uint64_t *reg=property;
    if (SecureDTLookupEntry(NULL,"/arm-io",&entry)!=kSuccess ||
        SecureDTGetProperty(entry,"device_type",&type,&type_size)!=kSuccess ||
        !syna_platform_supported(type,type_size,reg,size)) {say("haotian loader DT guard failed; untouched\n");return;}
    if (kernel_thread_start(touch_thread,NULL,&thread)==KERN_SUCCESS) thread_deallocate(thread);
}
